"""封装聊天业务中的 RAG 检索、Prompt 组装与流式输出。

流式输出流程（基于 Self-RAG 两阶段生成）：
1. 检索：Query Rewriting → 混合检索 → Re-ranking
2. 草稿生成：流式返回 LLM 生成内容（message.delta）
3. 草稿评估：Self-RAG 评估器检查质量（流式完成后进行）
4. 条件重生成：若评估不通过，用反馈重新生成并流式输出纠正内容（message.corrected）
5. 完成：返回质量分数和评估反馈（message.completed）
"""

from __future__ import annotations

import json
from collections.abc import Iterable

from app.chat.llm import create_chat_llm
from app.chat.prompts import build_llm_messages
from app.chat.retriever import build_chat_sources
from app.chat.schemas import ChatRequest, ChatStreamEvent, ChatSource
from app.chat.self_rag import build_sources_context, self_rag_evaluate_and_regenerate
from app.config import settings


def _sse(event: str, payload: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _coerce_chunk_text(content: object) -> str:
    """将 LangChain/OpenAI 返回的 chunk 内容统一转成可流式输出的纯文本。"""

    if content is None:
        return ""

    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
                continue

            if isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
                    continue

                nested_text = item.get("content")
                if isinstance(nested_text, str):
                    parts.append(nested_text)

        return "".join(parts)

    return str(content)


def _stream_answer(client, messages: list[dict[str, str]]) -> Iterable[str]:
    """执行流式 LLM 调用，yeild 每块 token。"""
    response = client.stream(messages)

    for chunk in response:
        content = _coerce_chunk_text(chunk.content)
        if content:
            yield content


def stream_chat_events(payload: ChatRequest) -> Iterable[str]:
    """将检索增强聊天响应格式化为 SSE 事件流（含 Self-RAG 评估）。"""

    import logging, time
    _logger = logging.getLogger(__name__)

    total_start = time.perf_counter()
    _logger.info("[stream_chat] 会话开始")

    yield _sse("message.started", ChatStreamEvent(type="message.started").model_dump())

    try:
        # ── Step 1: 检索 ───────────────────────────────────────────
        retrieval_start = time.perf_counter()
        sources = build_chat_sources(payload)
        retrieval_ms = (time.perf_counter() - retrieval_start) * 1000
        _logger.info("[stream_chat] 检索完成 | count=%d | 耗时=%.0fms", len(sources), retrieval_ms)

        # ── Step 2: 构建 Prompt ──────────────────────────────────
        client = create_chat_llm()
        history_dicts: list[dict[str, str]] = [
            {"role": msg.role, "content": msg.content}
            for msg in (payload.recentMessages or [])
        ]
        messages = build_llm_messages(
            query=payload.query,
            sources=sources,
            recent_messages=history_dicts,
        )

        # ── Step 3: 流式生成草稿 ──────────────────────────────────
        llm_start = time.perf_counter()
        draft_chunks: list[str] = []
        for token in _stream_answer(client, messages):
            draft_chunks.append(token)
            yield _sse(
                "message.delta",
                ChatStreamEvent(type="message.delta", delta=token).model_dump(exclude_none=True),
            )

        draft_answer = "".join(draft_chunks)
        llm_ms = (time.perf_counter() - llm_start) * 1000

        # ── Step 4: Self-RAG 评估 ──────────────────────────────────
        quality_score: float = 1.0
        regenerated = False
        final_answer = draft_answer
        critique = ""
        evaluation_failed = False
        selfrag_ms = 0

        if settings.self_rag_enabled and payload.mode == "professional":
            selfrag_start = time.perf_counter()
            sources_ctx = build_sources_context(
                [{"lawName": s.lawName, "articleNumber": s.articleNumber,
                  "fileName": s.fileName, "snippet": s.snippet} for s in sources]
            )

            final_answer, regenerated, evaluation = self_rag_evaluate_and_regenerate(
                query=payload.query,
                draft_answer=draft_answer,
                sources_context=sources_ctx,
            )
            quality_score = evaluation.overall_quality
            critique = evaluation.critique
            evaluation_failed = evaluation.evaluation_failed
            selfrag_ms = (time.perf_counter() - selfrag_start) * 1000

            if regenerated and final_answer != draft_answer:
                corrected_part = final_answer[len(draft_answer):].strip()
                if corrected_part:
                    yield _sse(
                        "message.corrected",
                        ChatStreamEvent(
                            type="message.corrected",
                            message=corrected_part,
                            self_rag_quality=quality_score,
                            self_rag_regenerated=True,
                            self_rag_critique=critique,
                            self_rag_evaluation_failed=evaluation_failed,
                        ).model_dump(exclude_none=True),
                    )

        # ── Step 5: 返回来源 + 完成 ───────────────────────────────
        yield _sse(
            "message.sources",
            ChatStreamEvent(type="message.sources", sources=sources).model_dump(exclude_none=True),
        )
        yield _sse(
            "message.completed",
            ChatStreamEvent(
                type="message.completed",
                self_rag_quality=quality_score if settings.self_rag_enabled else None,
                self_rag_regenerated=regenerated if settings.self_rag_enabled else None,
                self_rag_critique=critique if settings.self_rag_enabled else None,
                self_rag_evaluation_failed=evaluation_failed if settings.self_rag_enabled else None,
            ).model_dump(exclude_none=True),
        )

        total_ms = (time.perf_counter() - total_start) * 1000
        _logger.info(
            "[stream_chat] 完成 | total=%.0fms | retrieval=%.0fms | llm=%.0fms | sources=%d | quality=%.2f",
            total_ms, retrieval_ms, llm_ms, len(sources), quality_score,
        )

    except Exception as error:
        _logger.error("[stream_chat] 会话异常: %s", error, exc_info=True)
        yield _sse(
            "message.failed",
            ChatStreamEvent(
                type="message.failed",
                code="AI_CHAT_FAILED",
                message=str(error),
            ).model_dump(exclude_none=True),
        )
