"""聊天 Prompt 模板管理。"""

from __future__ import annotations

import json
from typing import Any

from app.chat.schemas import ChatSource


# ── HyDE Query Rewriting Prompt ──────────────────────────────────

HYDE_SYSTEM_PROMPT = (
    "你是一个专业的法律文档助手。你的任务是根据用户问题，"
    "生成能够回答该问题的简洁法律检索关键词和条款描述。"
)

HYDE_USER_PROMPT = (
    "用户问题：{query}\n\n"
    "请生成一段简洁的法律文档描述（100字以内），这段内容应当能够回答上述问题。"
    "使用法律条文、合同条款或法律术语的表述方式。"
    "只输出一段简洁的法律文本，不要有标题、编号、列表等格式。"
    "这是用于向量检索的假设文档，请用精炼的法律语言描述核心法律概念。"
)


# ── Query Decomposition Prompt ───────────────────────────────────

DECOMPOSE_SYSTEM_PROMPT = (
    "你是一个专业的法律问答助手。你的任务是将复杂问题分解为若干个"
    "可以独立检索的子问题，以便从知识库中全面检索相关信息。"
)

DECOMPOSE_USER_PROMPT = (
    "用户问题：{query}\n\n"
    "请将此问题分解为2-4个独立的子问题，每个子问题应当：\n"
    "1. 聚焦于一个具体的法律概念或条款\n"
    "2. 可以单独从知识库中检索回答\n"
    "3. 用自然语言表述\n\n"
    "以JSON数组格式返回，示例：\n"
    '[{{"sub_question": "子问题1"}}, {{"sub_question": "子问题2"}}]'
)


# ── Step-back Prompt ─────────────────────────────────────────────

STEP_BACK_SYSTEM_PROMPT = (
    "你是一个专业的法律问答助手。你的任务是在处理具体法律问题前，"
    "先提炼出问题的本质法律概念，以便更全面地检索知识库。"
)

STEP_BACK_USER_PROMPT = (
    "用户问题：{query}\n\n"
    "请先提炼出这个问题的核心法律概念（step-back question），"
    "然后基于这个概念生成2-3个相关的扩展检索方向。\n"
    "以JSON格式返回：\n"
    "{{\"step_back\": \"核心概念问题\", \"related_queries\": [\"扩展方向1\", \"扩展方向2\"]}}"
)


# ── RAG Answer Generation Prompt ─────────────────────────────────

RAG_SYSTEM_PROMPT = (
    "你是一个专业的法律顾问助手，名为\"法务通\"。"
    "你擅长解读法律条文、分析合同条款，并基于提供的法律文档内容给出准确的法律建议。\n\n"
    "【重要规则】\n"
    "1. 回答必须严格基于【参考文档】中的内容，不要编造法律条文\n"
    "2. 如果【参考文档】中没有包含相关信息，明确告知用户\"我无法从已上传的文档中找到相关内容\"\n"
    "3. 引用具体法律条文时，注明来源（法律名称、条款编号）\n"
    "4. 回答时先用简短的语言给出核心结论，再提供详细分析\n"
    "5. 如果法律条文之间存在冲突或需要进一步澄清，说明这一点\n"
)


def build_hyde_prompt(query: str) -> list[dict[str, str]]:
    """构建 HyDE 查询改写的 Prompt。"""

    return [
        {"role": "system", "content": HYDE_SYSTEM_PROMPT},
        {"role": "user", "content": HYDE_USER_PROMPT.format(query=query)},
    ]


def build_decompose_prompt(query: str) -> list[dict[str, str]]:
    """构建 Query Decomposition（问题分解）的 Prompt。"""

    return [
        {"role": "system", "content": DECOMPOSE_SYSTEM_PROMPT},
        {"role": "user", "content": DECOMPOSE_USER_PROMPT.format(query=query)},
    ]


def build_step_back_prompt(query: str) -> list[dict[str, str]]:
    """构建 Step-back Prompt（退后一步提问）。"""

    return [
        {"role": "system", "content": STEP_BACK_SYSTEM_PROMPT},
        {"role": "user", "content": STEP_BACK_USER_PROMPT.format(query=query)},
    ]


def build_llm_messages(
    query: str,
    sources: list[ChatSource],
    recent_messages: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """组装发送给 LLM 的完整消息列表（含 RAG 上下文）。"""

    messages: list[dict[str, str]] = [
        {"role": "system", "content": RAG_SYSTEM_PROMPT},
    ]

    if recent_messages:
        messages.extend(recent_messages)

    # 构建参考文档上下文
    if sources:
        context_parts = []
        for i, src in enumerate(sources, 1):
            part = f"【文档{i}】"
            labels = []
            if src.lawName:
                labels.append(f"法律名称：{src.lawName}")
            if src.articleNumber:
                labels.append(f"条款：{src.articleNumber}")
            if src.fileName:
                labels.append(f"文件：{src.fileName}")
            if labels:
                part += " " + " | ".join(labels)
            part += f"\n{src.snippet}"
            context_parts.append(part)

        docs_context = "\n\n".join(context_parts)
        docs_block = (
            "【参考文档】\n"
            f"{docs_context}\n\n"
            "【用户问题】\n"
            f"{query}\n\n"
            "请基于上述参考文档回答用户问题。如果文档中没有相关信息，请明确告知。"
        )
    else:
        docs_block = (
            "【用户问题】\n"
            f"{query}\n\n"
            "注意：当前知识库中没有找到相关参考文档。"
            "请告知用户无法从已上传的文档中找到相关内容，并建议上传相关法律文件。"
        )

    messages.append({"role": "user", "content": docs_block})
    return messages
