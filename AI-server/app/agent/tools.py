"""Agent 可调用的工具集——将现有业务模块以 LangChain Tool 形式暴露。

每个 Tool 都直接复用已有代码（hybrid_search、prompts、llm），不复制逻辑。

Tool 列表（当前版本）：
1. search_legal_kb   —— 查法律知识库（hyDE + 混合检索 + 重排）
2. search_user_contract —— 查用户合同库（同上，但限定合同文档）
3. generate_answer   —— 基于给定参考文档生成最终答案

架构说明：
- Plan-and-Execute Agent 通过规划器决定调用顺序，执行器串行调用 Tool
- Tool 返回 Observation 给 Agent，Agent 据此决定下一步
- 三个 Tool 覆盖了"查法律"+"查合同"+"生成答案"三步，
  规划器可以自主选择调用顺序和次数（如先查合同发现不够再查法律）
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel

from langchain_core.callbacks import CallbackManagerForToolRun
from langchain_core.documents import Document
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool

from app.chat.hybrid_search import hybrid_search
from app.chat.prompts import build_llm_messages
from app.chat.schemas import ChatSource
from app.config import settings

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────
# 内部辅助函数
# ─────────────────────────────────────────────────────────────────


def _docs_to_sources(
    matches: list[tuple[Document, float]],
) -> list[ChatSource]:
    """将 hybrid_search 的返回结果转成 ChatSource 列表。"""
    sources: list[ChatSource] = []
    for doc, _score in matches:
        meta = doc.metadata or {}
        snippet = doc.page_content.strip().replace("\n", " ")
        law_name = meta.get("law_name")
        sources.append(
            ChatSource(
                fileId=str(meta.get("file_id") or "") or None,
                fileName=str(meta.get("file_name") or "") or None,
                pageNumber=meta.get("page_number") if isinstance(meta.get("page_number"), int) else None,
                chunkIndex=meta.get("chunk_index") if isinstance(meta.get("chunk_index"), int) else None,
                snippet=snippet[:480] if law_name else snippet[:240],
                lawName=str(law_name) if law_name else None,
                articleNumber=str(meta.get("article_number")) if meta.get("article_number") else None,
                chapter=str(meta.get("chapter")) if meta.get("chapter") else None,
            )
        )
    return sources


def _format_sources_for_llm(sources: list[ChatSource]) -> str:
    """将 ChatSource 列表格式化为 LLM 可读的参考文档字符串。"""
    if not sources:
        return "（未找到相关参考文档）"

    parts = []
    for i, src in enumerate(sources, 1):
        labels = []
        if src.lawName:
            labels.append(f"法律名称：{src.lawName}")
        if src.articleNumber:
            labels.append(f"条款：{src.articleNumber}")
        if src.fileName:
            labels.append(f"文件：{src.fileName}")
        header = f"【文档{i}】" + (" | ".join(labels) if labels else "")
        parts.append(f"{header}\n{src.snippet}")

    return "\n\n".join(parts)


def _format_sources_for_agent(sources: list[ChatSource]) -> str:
    """将 ChatSource 列表格式化为 Agent 工具返回的字符串（供 Observation）。"""
    if not sources:
        return "未找到相关参考文档。"

    lines = []
    for i, src in enumerate(sources, 1):
        meta_parts = []
        if src.lawName:
            meta_parts.append(f"法律：{src.lawName}")
        if src.articleNumber:
            meta_parts.append(f"条款：{src.articleNumber}")
        if src.fileName:
            meta_parts.append(f"文件：{src.fileName}")
        meta_str = " | ".join(meta_parts) if meta_parts else "（未分类）"
        lines.append(f"{i}. [{meta_str}] {src.snippet[:200]}...")

    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────
# Tool Schemas（必须在 @tool 装饰器之前定义）
# ─────────────────────────────────────────────────────────────────


class _LegalKBSchema(BaseModel):
    """search_legal_kb 的参数 schema（供 LangChain 工具调用验证）。"""

    query: str


class _ContractKBSchema(BaseModel):
    """search_user_contract 的参数 schema。"""

    query: str
    user_id: str
    contract_file_id: str | None = None


class _GenerateAnswerSchema(BaseModel):
    """generate_answer 的参数 schema。"""

    question: str
    reference_documents: str
    conversation_history: str | None = None


# ─────────────────────────────────────────────────────────────────
# Tool 1: 查法律知识库
# ─────────────────────────────────────────────────────────────────


@tool(args_schema=_LegalKBSchema)
def search_legal_kb(
    query: str,
    run_manager: CallbackManagerForToolRun | None = None,
) -> str:
    """查法律知识库。

    适用场景：用户问题涉及法律条文、法规、法定权利义务、处罚规定等法律知识。
    例如："试用期多久合法？"、"公司能随意降薪吗？"、"工伤怎么认定？"

    参数：
        query: 用户问题的核心检索词，建议提取法律关键词。
               例如用户问"怀孕被辞退怎么办"，query 填"孕期劳动关系解除 劳动法"
               而非完整口语化问题。

    返回：相关法条和规定。如果返回"未找到"，说明知识库中无相关内容。
    """
    try:
        matches = hybrid_search(
            query=query,
            doc_type="law",
            score_threshold=settings.chat_retrieval_score_threshold,
        )
        sources = _docs_to_sources(matches)

        logger.info(
            "[Tool: search_legal_kb] query='%s' | results=%d",
            query[:60], len(sources),
        )

        observation = _format_sources_for_agent(sources)
        return observation if observation else "未找到相关法律条文。"

    except Exception as e:
        logger.error("[Tool: search_legal_kb] error: %s", e)
        return f"检索法律知识库时出错：{e}"


# ─────────────────────────────────────────────────────────────────
# Tool 2: 查用户合同库
# ─────────────────────────────────────────────────────────────────


@tool(args_schema=_ContractKBSchema)
def search_user_contract(
    query: str,
    user_id: str,
    contract_file_id: str | None = None,
    run_manager: CallbackManagerForToolRun | None = None,
) -> str:
    """查用户个人合同文档。

    适用场景：用户问题涉及自己的合同内容、协议条款、个人权益等。
    例如："我的合同里关于保密条款怎么写的？"、"我去年有没有加班费记录？"

    注意：此工具只能查到该用户上传的合同文档，无法查到通用法律条文。

    参数：
        query: 合同相关的检索词。
        user_id: 用户的唯一标识（必填）。
        contract_file_id: 可选，指定具体合同文件 ID，不填则查该用户所有合同。
    """
    try:
        matches = hybrid_search(
            query=query,
            user_id=user_id,
            doc_type="contract",
            file_id=contract_file_id,
            score_threshold=settings.chat_retrieval_score_threshold,
        )
        sources = _docs_to_sources(matches)

        logger.info(
            "[Tool: search_user_contract] query='%s' | user_id=%s | results=%d",
            query[:60], user_id, len(sources),
        )

        observation = _format_sources_for_agent(sources)
        return observation if observation else "未在您的合同中找到相关内容。"

    except Exception as e:
        logger.error("[Tool: search_user_contract] error: %s", e)
        return f"检索合同文档时出错：{e}"


# ─────────────────────────────────────────────────────────────────
# Tool 3: 基于参考文档生成答案
# ─────────────────────────────────────────────────────────────────


@tool(args_schema=_GenerateAnswerSchema)
def generate_answer(
    question: str,
    reference_documents: str,
    conversation_history: str | None = None,
    run_manager: CallbackManagerForToolRun | None = None,
) -> str:
    """基于参考文档生成最终回答。

    这是最后一个工具——当 Agent 认为已收集到足够参考信息后，
    调用此工具生成结构化、可引用的答案。

    适用时机：
    - 已经通过 search_legal_kb 和/或 search_user_contract 获取到了足够参考文档
    - Agent 决定不再继续检索，可以直接生成答案了

    参数：
        question: 用户原始问题（不带修改的原始表述）。
        reference_documents: 从知识库检索到的参考文档内容。
                            通常是 search_legal_kb 和/或 search_user_contract 的返回值拼接。
        conversation_history: 可选，历史对话摘要，用于保持上下文连贯性。
    """
    try:
        from app.chat.llm import create_chat_llm_sync
        from app.chat.prompts import build_llm_messages

        client = create_chat_llm_sync(temperature=settings.llm_temperature)

        history_dicts: list[dict[str, str]] = []
        if conversation_history:
            history_dicts = [{"role": "user", "content": conversation_history}]

        messages = build_llm_messages(
            query=question,
            sources=[
                ChatSource(snippet=ref.strip())
                for ref in reference_documents.split("\n\n")
                if ref.strip()
            ],
            recent_messages=history_dicts,
        )

        response = client.invoke(messages)
        answer = response.content if hasattr(response, "content") else str(response)

        logger.info(
            "[Tool: generate_answer] question='%s' | answer_len=%d",
            question[:60], len(answer),
        )
        return answer

    except Exception as e:
        logger.error("[Tool: generate_answer] error: %s", e)
        return f"生成答案时出错：{e}"


# ─────────────────────────────────────────────────────────────────
# Tool 集合导出
# ─────────────────────────────────────────────────────────────────


def get_all_tools() -> list[BaseTool]:
    """返回所有可用工具列表，供 Agent 初始化使用。"""
    return [search_legal_kb, search_user_contract, generate_answer]
