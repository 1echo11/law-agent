"""Query 改写模块——在向量检索前对用户原始问题进行改写，提升召回率。

支持的策略：
- HyDE (Hypothetical Document Embeddings)：用 LLM 生成假设答案文档，
  再对该假设文档做 embedding 检索。适合语义偏移大、检索词不明确的法律场景。
- Decompose：把复杂问题拆解为多个子问题，并行检索后合并。

所有策略均支持通过环境变量 `QUERY_REWRITE_STRATEGY` 配置，
也支持 `QUERY_REWRITE_ENABLED=false` 完全关闭。
"""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from typing import Any

from app.chat.llm import create_chat_llm_sync
from app.chat.prompts import (
    build_decompose_prompt,
    build_hyde_prompt,
    build_step_back_prompt,
)
from app.config import settings
logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────
# 抽象基类
# ─────────────────────────────────────────────────────────────────


class QueryRewriter(ABC):
    """Query 改写策略的抽象基类。"""

    @abstractmethod
    def rewrite(self, query: str) -> RewriteResult:
        """对原始 query 进行改写，返回改写结果。"""
        ...


class RewriteResult:
    """Query 改写结果的容器。"""

    def __init__(
        self,
        original_query: str,
        rewritten_queries: list[str],
        strategy: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.original_query = original_query
        self.rewritten_queries = rewritten_queries
        self.strategy = strategy
        self.metadata = metadata or {}

    @property
    def primary_query(self) -> str:
        """主检索 query，优先使用改写后的 query。"""
        if self.rewritten_queries:
            return self.rewritten_queries[0]
        return self.original_query


# ─────────────────────────────────────────────────────────────────
# HyDE Strategy
# ─────────────────────────────────────────────────────────────────


class HyDERewriter(QueryRewriter):
    """HyDE（Hypothetical Document Embeddings）策略。

    核心思想：
    1. 用 LLM 根据用户问题生成一段"假设能回答该问题的法律文档"
    2. 对这段假设文档做 embedding
    3. 在向量库中检索最相似的真实文档 chunk

    为什么 HyDE 在法律场景特别有效：
    - 用户问题往往是口语化描述（如"公司能开除怀孕员工吗"）
    - 知识库是法条原文（如"《劳动合同法》第四十二条"）
    - 语义存在较大偏移，直接检索召回率低
    - HyDE 生成的假设文档语义密度高，更接近真实法条的语言风格
    """

    def rewrite(self, query: str) -> RewriteResult:
        import time
        t0 = time.perf_counter()
        llm = create_chat_llm_sync()
        messages = build_hyde_prompt(query)

        response = llm.invoke(messages)
        hypothetical_doc: str = ""
        if hasattr(response, "content") and response.content:
            hypothetical_doc = response.content
        else:
            hypothetical_doc = str(response)

        hypothetical_doc = hypothetical_doc.strip()[:500]
        ms = (time.perf_counter() - t0) * 1000
        logger.info("[HyDE.rewrite] 完成 | 耗时=%.0fms", ms)
        return RewriteResult(
            original_query=query,
            rewritten_queries=[hypothetical_doc],
            strategy="hyde",
            metadata={"hypothetical_doc": hypothetical_doc},
        )


# ─────────────────────────────────────────────────────────────────
# Decompose Strategy
# ─────────────────────────────────────────────────────────────────


class DecomposeRewriter(QueryRewriter):
    """Query Decomposition（问题分解）策略。

    核心思想：
    1. 用 LLM 将复杂问题拆解为 2-4 个独立子问题
    2. 每个子问题独立检索
    3. 合并所有检索结果

    适用场景：
    - 多条件复合查询（"同时满足A和B条件时..."）
    - 需要多个法律条款联合回答的问题
    - "什么是X，X有什么法律规定？"这类需要多角度检索的问题
    """

    def rewrite(self, query: str) -> RewriteResult:
        import time
        t0 = time.perf_counter()
        llm = create_chat_llm_sync()
        messages = build_decompose_prompt(query)

        response = llm.invoke(messages)
        raw_text: str = ""
        if hasattr(response, "content") and response.content:
            raw_text = response.content
        else:
            raw_text = str(response)

        sub_questions: list[str] = []
        try:
            parsed = json.loads(raw_text)
            if isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, dict):
                        sq = item.get("sub_question") or item.get("sub_q") or item.get("question")
                        if sq:
                            sub_questions.append(sq)
        except json.JSONDecodeError:
            logger.warning("[Decompose.rewrite] JSON解析失败 | raw: %s", raw_text[:100])
            sub_questions = [query]

        if not sub_questions:
            sub_questions = [query]

        ms = (time.perf_counter() - t0) * 1000
        logger.info("[Decompose.rewrite] 完成 | 耗时=%.0fms | 子问题=%d", ms, len(sub_questions))
        return RewriteResult(
            original_query=query,
            rewritten_queries=sub_questions,
            strategy="decompose",
            metadata={"sub_questions": sub_questions, "raw_llm_response": raw_text[:500]},
        )


# ─────────────────────────────────────────────────────────────────
# Step-back Strategy
# ─────────────────────────────────────────────────────────────────


class StepBackRewriter(QueryRewriter):
    """Step-back（退后一步提问）策略。

    核心思想：
    1. 先让 LLM 提炼出问题的本质法律概念（step-back question）
    2. 同时生成 2-3 个相关的扩展检索方向
    3. 原始 query + 扩展 query 一起检索

    适用场景：
    - 问题涉及具体细节但概念边界模糊时
    - 需要先理解上位概念才能准确定位法条的场景
    """

    def rewrite(self, query: str) -> RewriteResult:
        import time
        t0 = time.perf_counter()
        llm = create_chat_llm_sync()
        messages = build_step_back_prompt(query)

        response = llm.invoke(messages)
        raw_text: str = ""
        if hasattr(response, "content") and response.content:
            raw_text = response.content
        else:
            raw_text = str(response)

        step_back_q = query
        related_queries: list[str] = [query]

        try:
            parsed = json.loads(raw_text)
            if isinstance(parsed, dict):
                step_back_q = parsed.get("step_back", query)
                related_queries = parsed.get("related_queries", [query])
                if not isinstance(related_queries, list):
                    related_queries = [query]
                related_queries = [query, step_back_q] + related_queries[:2]
        except json.JSONDecodeError:
            logger.warning("[StepBack.rewrite] JSON解析失败",)
            related_queries = [query]

        seen: set[str] = set()
        unique_queries: list[str] = []
        for q in related_queries:
            if q and q not in seen:
                seen.add(q)
                unique_queries.append(q)

        ms = (time.perf_counter() - t0) * 1000
        logger.info("[StepBack.rewrite] 完成 | 耗时=%.0fms | queries=%d", ms, len(unique_queries))
        return RewriteResult(
            original_query=query,
            rewritten_queries=unique_queries,
            strategy="step_back",
            metadata={"step_back_q": step_back_q, "raw_llm_response": raw_text[:500]},
        )


# ─────────────────────────────────────────────────────────────────
# Factory
# ─────────────────────────────────────────────────────────────────

def create_rewriter() -> QueryRewriter | None:
    """根据配置创建对应的 QueryRewriter 实例。

    Returns:
        已启用则返回对应策略的 Rewriter；已禁用则返回 None。
    """

    if not settings.query_rewrite_enabled:
        logger.info("Query 改写已禁用（QUERY_REWRITE_ENABLED=false）")
        return None

    strategy = settings.query_rewrite_strategy
    if strategy == "hyde":
        return HyDERewriter()
    if strategy == "decompose":
        return DecomposeRewriter()

    # step_back 已从推荐选项中移除，对法律问答场景价值有限，保留类定义以备后用
    logger.warning(
        "Step-back 策略已不推荐使用，请使用 hyde（默认）或 decompose。跳过 Query 改写。"
    )
    return None
