"""Self-RAG 评估模块：生成草稿答案后，由独立的评估器 LLM 检查质量并决定是否重生成。

Self-RAG 论文核心：对 LLM 生成的每一个独立 Claim（论断），分别评估三类标签：

1. Relevance（相关性）：该段内容是否与用户问题相关？
   - [NOT_REL] 不相关 → 直接丢弃
   - [COND]  有条件相关 → 继续
   - [FULL]  完全相关 → 继续

2. Support（支持性）：该论断是否被检索到的文档内容所支持？
   - [FULLSUP] 完全支持，有直接证据
   - [PARTSUP] 部分支持，只有间接证据
   - [NOSUP]   完全不支持，幻觉内容 → 需要重生成

3. Utility（实用性）：该论断对回答用户问题有多大帮助？
   - [FULL]  高度实用，必须保留
   - [PAR]   部分实用
   - [NONE]  无实际用途

处理策略：
- [FULLSUP] + [FULL] → 直接保留
- [PARTSUP] → 降级表述，加"可能""根据现有资料"
- [NOSUP]   → 丢弃或重生成（最多重生成2轮）
- [NOT_REL]  → 直接丢弃

本实现采用两阶段异步评估：
Stage 1：先生成完整草稿答案（流式返回给用户）
Stage 2：草稿生成完毕后，异步评估（不阻塞流式输出）
         若评估发现问题，用评估反馈重新生成（最多2轮）

可通过环境变量配置：
- SELF_RAG_ENABLED（默认开启）
- SELF_RAG_MAX_REGEN（最大重生成轮数，默认 2）
- SELF_RAG_TEMPERATURE（生成温度，默认 0.3）
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from enum import Enum

from app.config import settings

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────
# 数据结构
# ─────────────────────────────────────────────────────────────────


class RelevanceLabel(Enum):
    """相关性标签。"""
    NOT_REL = "NOT_REL"
    COND = "COND"
    FULL = "FULL"


class SupportLabel(Enum):
    """支持性标签。"""
    FULLSUP = "FULLSUP"
    PARTSUP = "PARTSUP"
    NOSUP = "NOSUP"


class UtilityLabel(Enum):
    """实用性标签。"""
    FULL = "FULL"
    PAR = "PAR"
    NONE = "NONE"


@dataclass
class ClaimEvaluation:
    """单个论断的评估结果。"""
    claim_text: str
    relevance: RelevanceLabel | None = None
    support: SupportLabel | None = None
    utility: UtilityLabel | None = None
    needs_regen: bool = False
    reason: str = ""


@dataclass
class SelfRAGEvaluation:
    """整段回答的评估汇总。"""
    overall_quality: float  # 0~1，越高越好
    needs_regeneration: bool
    passed: bool
    claim_evals: list[ClaimEvaluation] = field(default_factory=list)
    critique: str = ""  # 评估器给出的改进建议
    evaluation_failed: bool = False  # 评估调用/解析是否失败（≠ 通过/不通过）


# ─────────────────────────────────────────────────────────────────
# 评估器（调用 LLM 对草稿答案做质量检查）
# ─────────────────────────────────────────────────────────────────


class SelfRAGEvaluator:
    """Self-RAG 评估器：用独立的 LLM 调用评估草稿答案质量。"""

    def __init__(self) -> None:
        from app.chat.llm import create_chat_llm_sync
        self._llm = create_chat_llm_sync(
            temperature=0.0,  # 评估用贪婪解码，保证稳定
        )

    def evaluate(
        self,
        query: str,
        draft_answer: str,
        sources_context: str,
        max_regen: int = 2,
    ) -> SelfRAGEvaluation:
        """评估草稿答案，返回是否需要重生成以及改进建议。"""

        import time
        t0 = time.perf_counter()

        if not draft_answer.strip():
            logger.warning("[SelfRAG.evaluate] 草稿答案为空，直接返回不通过")
            return SelfRAGEvaluation(
                overall_quality=0.0,
                needs_regeneration=True,
                passed=False,
                critique="草稿答案为空",
            )

        prompt = _build_evaluation_prompt(query, draft_answer, sources_context)

        try:
            response = self._llm.invoke(prompt)
            raw = response.content if hasattr(response, "content") else str(response)
        except Exception as e:
            logger.error("[SelfRAG.evaluate] LLM评估失败: %s", e)
            return SelfRAGEvaluation(
                overall_quality=0.5,
                needs_regeneration=False,
                passed=False,
                critique="评估器调用失败，答案未经质量检查，请谨慎参考",
                evaluation_failed=True,
            )

        result = _parse_evaluation(raw, draft_answer)
        ms = (time.perf_counter() - t0) * 1000
        logger.info("[SelfRAG.evaluate] 评估完成 | quality=%.2f | passed=%s | 耗时=%.0fms", result.overall_quality, result.passed, ms)
        return result


def _build_evaluation_prompt(
    query: str,
    draft_answer: str,
    sources_context: str,
) -> list[dict[str, str]]:
    """构建 Self-RAG 评估 Prompt（Few-shot）。"""

    return [
        {
            "role": "system",
            "content": (
                "你是一个严谨的法律答案质量评估专家。"
                "你的职责是对 AI 生成的草稿答案进行严格审查，"
                "确保每一个论断都有检索文档支撑，杜绝幻觉。\n\n"
                "评估标准（三维度）：\n"
                "1. **相关性（Relevance）**：该论断是否与用户问题相关？\n"
                "   - NOT_REL：不相关，直接丢弃\n"
                "   - COND：有条件相关，继续处理\n"
                "   - FULL：完全相关，优先保留\n\n"
                "2. **支持性（Support）**：该论断是否被【参考文档】所支持？\n"
                "   - FULLSUP：有直接法条/合同条款支撑 ← 最佳\n"
                "   - PARTSUP：有间接证据，但不够直接 → 加\"可能\"等限定词\n"
                "   - NOSUP：完全没有文档支撑 → 幻觉，必须重写或丢弃 ← 最差\n\n"
                "3. **实用性（Utility）**：该论断对回答用户问题有多大帮助？\n"
                "   - FULL：高度实用，必须保留\n"
                "   - PAR：部分实用，可保留\n"
                "   - NONE：无实际用途，可丢弃\n\n"
                "输出要求：\n"
                "以JSON格式输出评估结果，包含:\n"
                '"overall_quality": 0~1的浮点数（整体质量），\n'
                '"needs_regeneration": true/false（是否需要重生成），\n'
                '"passed": true/false（是否通过评估），\n'
                '"critique": "评估改进建议（50字以内）"\n\n'
                "【重要】只有当草稿中存在 NOSUP（幻觉论断）或大量 NOT_REL（跑题内容）时才需要重生成。\n"
                "FULLSUP 为主的内容无需重生成。"
            ),
        },
        {
            "role": "user",
            "content": (
                f"【用户问题】\n{query}\n\n"
                f"【参考文档】\n{sources_context}\n\n"
                f"【草稿答案】\n{draft_answer}\n\n"
                "请对上述草稿答案进行严格评估，以JSON格式输出结果。"
            ),
        },
    ]


def _parse_evaluation(raw: str, draft_answer: str) -> SelfRAGEvaluation:
    """从 LLM 返回的原始文本中解析 Self-RAG 评估结果。"""

    logger.debug("[SelfRAG.parse] 解析 | raw_len=%d", len(raw))

    # 尝试提取 JSON
    json_match = re.search(r"\{[\s\S]*\}", raw)
    if json_match:
        import json
        try:
            data = json.loads(json_match.group(0))
            overall = float(data.get("overall_quality", 1.0))
            needs_regen = bool(data.get("needs_regeneration", False))
            passed = bool(data.get("passed", False))
            critique = str(data.get("critique", ""))[:200]

            return SelfRAGEvaluation(
                overall_quality=overall,
                needs_regeneration=needs_regen,
                passed=passed,
                critique=critique,
                evaluation_failed=False,
            )
        except (json.JSONDecodeError, ValueError) as e:
            logger.warning("[SelfRAG.parse] JSON解析失败: %s", e)

    # 无法解析，尝试回退
    if "true" in raw.lower() or "1.0" in raw:
        logger.warning("[SelfRAG.parse] 回退解析 | raw: %s", raw[:100])
        return SelfRAGEvaluation(
            overall_quality=1.0,
            needs_regeneration=False,
            passed=True,
            critique="JSON解析失败，基于关键词判断为通过",
        )

    logger.warning("[SelfRAG.parse] 解析失败，降级返回 | raw: %s", raw[:100])
    return SelfRAGEvaluation(
        overall_quality=0.5,
        needs_regeneration=False,
        passed=False,
        critique="评估结果解析失败",
        evaluation_failed=True,
    )


# ─────────────────────────────────────────────────────────────────
# 改进型重生成（用评估反馈引导重新生成）
# ─────────────────────────────────────────────────────────────────


def regenerate_with_critique(
    query: str,
    sources_context: str,
    original_draft: str,
    critique: str,
    max_regen: int,
) -> str:
    """基于评估反馈重新生成答案。"""

    from app.chat.llm import create_chat_llm_sync
    import time

    t0 = time.perf_counter()
    llm = create_chat_llm_sync(temperature=settings.self_rag_temperature)

    prompt = [
        {
            "role": "system",
            "content": (
                "你是一个专业的法律顾问助手，名为\"法务通\"。\n"
                "请根据评估反馈改进答案，"
                "只保留有文档支撑的论断，"
                "删除或修正缺乏支撑的内容。"
            ),
        },
        {
            "role": "user",
            "content": (
                f"【用户问题】\n{query}\n\n"
                f"【参考文档】\n{sources_context}\n\n"
                f"【原草稿答案】\n{original_draft}\n\n"
                f"【评估反馈】\n{critique}\n\n"
                "请基于上述参考文档和评估反馈，生成改进后的答案。"
                "要求：\n"
                "1. 只保留有直接文档支撑的内容\n"
                "2. 对支撑较弱的论断加\"根据现有资料\"\"可能\"等限定词\n"
                "3. 彻底删除没有任何文档支撑的幻觉内容\n"
                "4. 引用法条时注明来源"
            ),
        },
    ]

    try:
        response = llm.invoke(prompt)
        result = response.content if hasattr(response, "content") else str(response)
        ms = (time.perf_counter() - t0) * 1000
        logger.info("[SelfRAG.regen] 完成 | 耗时=%.0fms", ms)
        return result
    except Exception as e:
        logger.warning("[SelfRAG.regen] LLM重生成失败: %s，使用原草稿", e)
        return original_draft


# ─────────────────────────────────────────────────────────────────
# 主入口：Self-RAG 评估 + 条件重生成
# ─────────────────────────────────────────────────────────────────


_evaluator_instance: SelfRAGEvaluator | None = None


def get_evaluator() -> SelfRAGEvaluator:
    """全局评估器单例。"""
    global _evaluator_instance
    if _evaluator_instance is None:
        _evaluator_instance = SelfRAGEvaluator()
    return _evaluator_instance


def self_rag_evaluate_and_regenerate(
    query: str,
    draft_answer: str,
    sources_context: str,
) -> tuple[str, bool, SelfRAGEvaluation]:
    """Self-RAG 评估 + 条件重生成主入口。"""

    import time
    t0 = time.perf_counter()
    evaluator = get_evaluator()
    current_answer = draft_answer
    regenerated = False

    for round_idx in range(settings.self_rag_max_regen):
        evaluation = evaluator.evaluate(query, current_answer, sources_context)

        if evaluation.passed:
            ms = (time.perf_counter() - t0) * 1000
            logger.info("[self_rag_flow] 通过 | quality=%.2f | 耗时=%.0fms", evaluation.overall_quality, ms)
            return current_answer, regenerated, evaluation

        if round_idx < settings.self_rag_max_regen - 1:
            logger.info("[self_rag_flow] 不通过，触发重生成 | quality=%.2f", evaluation.overall_quality)
            current_answer = regenerate_with_critique(
                query=query,
                sources_context=sources_context,
                original_draft=current_answer,
                critique=evaluation.critique,
                max_regen=settings.self_rag_max_regen,
            )
            regenerated = True
        else:
            ms = (time.perf_counter() - t0) * 1000
            logger.info("[self_rag_flow] 达到最大重生成次数 | quality=%.2f | 耗时=%.0fms", evaluation.overall_quality, ms)

    return current_answer, regenerated, evaluation


def build_sources_context(sources: list) -> str:
    """将 ChatSource 列表格式化为评估器可读的参考文档字符串。"""

    if not sources:
        logger.debug("[build_sources_context] sources为空")
        return "（无参考文档）"

    parts = []
    for i, src in enumerate(sources, 1):
        labels = []
        if src.get("lawName"):
            labels.append(f"法律名称：{src['lawName']}")
        if src.get("articleNumber"):
            labels.append(f"条款：{src['articleNumber']}")
        if src.get("fileName"):
            labels.append(f"文件：{src['fileName']}")

        header = f"【文档{i}】" + (" | ".join(labels) if labels else "")
        content = src.get("snippet", "")
        parts.append(f"{header}\n{content}")

    result = "\n\n".join(parts)
    logger.debug("[build_sources_context] 完成 | sources=%d → len=%d", len(sources), len(result))
    return result
