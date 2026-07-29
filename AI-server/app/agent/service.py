"""Agent 模式流式聊天服务——基于 Plan-and-Execute Agent 的智能问答服务。

核心流程（Plan-and-Execute）：
1. plan         —— LLM 一次性规划全部步骤（显示计划列表）
2. step         —— 串行执行每个计划步骤（显示工具调用和结果）
3. thinking.completed —— 思考阶段完成
4. answer.started/delta —— 流式输出答案
5. sources      —— 来源引用
6. answer.completed —— 完成

与原有接口完全兼容：
- 路由：/agent/chat/stream（新） vs /chat/stream（旧）
- 请求体格式：AgentChatRequest 与 ChatRequest 字段兼容
- 返回事件格式：AgentStreamEvent 覆盖 ChatStreamEvent 全部字段
"""

from __future__ import annotations

import json
import logging
import queue
import threading
from collections.abc import Iterable
from typing import Any

from app.agent.plan_agent import get_plan_agent
from app.agent.schemas import AgentChatRequest, AgentStreamEvent
from app.chat.schemas import ChatSource

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────
# SSE 工具
# ─────────────────────────────────────────────────────────────────


def _sse(event: str, payload: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


# ─────────────────────────────────────────────────────────────────
# 来源提取（从 step_results 中提取 tool 返回的来源信息）
# ─────────────────────────────────────────────────────────────────


def _extract_sources_from_steps(steps: list[dict[str, Any]]) -> list[ChatSource]:
    """从执行步骤结果中提取检索来源。"""
    import re

    sources: list[ChatSource] = []
    seen_keys: set[str] = set()

    for step in steps:
        tool = step.get("tool", "")
        obs: str = step.get("observation", "")

        if tool not in ("search_legal_kb", "search_user_contract"):
            continue

        lines = obs.split("\n")
        for line in lines:
            line = line.strip()
            if not line or line.startswith("##"):
                continue

            match = re.match(r"^\d+\.\s*\[(.*?)\]\s*(.*)", line)
            if not match:
                continue

            meta_str, snippet = match.group(1), match.group(2).strip()
            key = snippet[:100]
            if key in seen_keys:
                continue
            seen_keys.add(key)

            law_name = None
            article_number = None
            file_name = None

            for part in meta_str.split("|"):
                part = part.strip()
                if "法律：" in part:
                    law_name = part.split("法律：")[1].strip()
                elif "条款：" in part:
                    article_number = part.split("条款：")[1].strip()
                elif "文件：" in part:
                    file_name = part.split("文件：")[1].strip()

            is_law = bool(law_name)
            sources.append(
                ChatSource(
                    fileName=file_name,
                    snippet=snippet[:480] if is_law else snippet[:240],
                    lawName=law_name,
                    articleNumber=article_number,
                )
            )

    return sources


# ─────────────────────────────────────────────────────────────────
# 流式答案生成（调用 LLM 流式输出最终答案）
# ─────────────────────────────────────────────────────────────────


def _stream_answer(
    query: str,
    agent_output: str,
    sources: list[ChatSource],
) -> Iterable[str]:
    """对 Agent 的原始输出做流式 LLM 润色，然后 SSE 发送。"""
    from app.chat.llm import create_chat_llm

    client = create_chat_llm(temperature=0.3)

    messages = [
        {
            "role": "system",
            "content": (
                "你是一个专业的法律顾问助手。请对下面的回答进行润色，"
                "使其更加流畅、专业、格式清晰。"
                "如果回答已经很好，直接原样返回（不要添加\"下面是润色后的答案\"等前缀）。"
                "只修改表述，不删除实质内容，不添加幻觉信息。"
            ),
        },
        {"role": "user", "content": agent_output},
    ]

    for chunk in client.stream(messages):
        content: str = ""
        if isinstance(chunk.content, str):
            content = chunk.content
        elif isinstance(chunk.content, list):
            for item in chunk.content:
                if isinstance(item, dict):
                    content += item.get("text", "")
        if content:
            yield content


# ─────────────────────────────────────────────────────────────────
# 主入口
# ─────────────────────────────────────────────────────────────────


def stream_agent_chat_events(
    payload: AgentChatRequest,
    include_thoughts: bool = True,
) -> Iterable[str]:
    """Plan-and-Execute Agent 模式流式聊天事件生成器。

    使用双线程实现：
    - 子线程：运行 agent.stream()，实时推送 plan / step 事件
    - 主线程：收集事件，实时 yield 给前端
    """

    event_queue: queue.Queue = queue.Queue()

    yield _sse(
        "agent.thought",
        AgentStreamEvent(
            type="agent.thought",
            thought="正在分析问题并制定执行计划...",
        ).model_dump(),
    )

    try:
        agent = get_plan_agent()

        collected_steps: list[dict[str, Any]] = []
        plan_steps: list[dict[str, Any]] = []
        raw_output: str = ""

        def run_agent():
            try:
                for event in agent.stream(
                    query=payload.query,
                    user_id=payload.userId,
                    contract_file_id=payload.contractFileId,
                    recent_messages=payload.recentMessages or None,
                ):
                    event_queue.put(event)
                event_queue.put({"event": "agent_done"})
            except Exception as e:
                logger.error("[PlanAgent] stream thread error: %s", e)
                event_queue.put({"event": "error", "message": str(e)})
                event_queue.put({"event": "agent_done"})

        thread = threading.Thread(target=run_agent, daemon=True)
        thread.start()

        while True:
            try:
                event = event_queue.get(timeout=60)
            except queue.Empty:
                logger.warning("[PlanAgent] stream timeout")
                break

            evt_type = event.get("event", "")

            if evt_type == "agent_done":
                break

            if evt_type == "error":
                raise Exception(event.get("message", "unknown error"))

            if evt_type == "plan" and include_thoughts:
                plan_text = event.get("plan") or ""
                plan_steps = event.get("plan_steps") or []

                yield _sse(
                    "agent.action",
                    AgentStreamEvent(
                        type="agent.action",
                        thought=plan_text,
                        action_name="planner",
                    ).model_dump(),
                )

            elif evt_type == "step" and include_thoughts:
                step = {
                    "tool": event.get("tool", ""),
                    "tool_input": str(event.get("args", {}))[:200],
                    "observation": event.get("observation", ""),
                }
                collected_steps.append(step)

                yield _sse(
                    "agent.action",
                    AgentStreamEvent(
                        type="agent.action",
                        thought=event.get("reason", ""),
                        action_name=event.get("tool", ""),
                        action_input=str(event.get("args", {}))[:200],
                    ).model_dump(),
                )

                yield _sse(
                    "agent.observation",
                    AgentStreamEvent(
                        type="agent.observation",
                        observation=event.get("observation", "")[:800],
                    ).model_dump(),
                )

            elif evt_type == "done":
                raw_output = event.get("answer") or ""

        thread.join(timeout=5)

        # 思考阶段完成，发分隔事件
        yield _sse(
            "agent.thinking.completed",
            AgentStreamEvent(type="agent.thinking.completed").model_dump(),
        )

        sources = _extract_sources_from_steps(collected_steps)

        if sources:
            yield _sse(
                "agent.sources",
                AgentStreamEvent(
                    type="agent.sources",
                    sources=[s.model_dump() for s in sources],
                ).model_dump(),
            )

        if not raw_output:
            raw_output = "未生成答案。"

        yield _sse(
            "agent.answer.started",
            AgentStreamEvent(type="agent.answer.started").model_dump(),
        )

        answer_tokens: list[str] = []
        for token in _stream_answer(payload.query, raw_output, sources):
            answer_tokens.append(token)
            yield _sse(
                "agent.answer.delta",
                AgentStreamEvent(type="agent.answer.delta", delta=token).model_dump(),
            )

        final_answer = "".join(answer_tokens)

        # Self-RAG：仅专业咨询模式启用
        enable_self_rag = payload.mode == "professional"
        regenerated = False
        regen_round = 0
        final_answer_to_use = final_answer

        if enable_self_rag:
            try:
                from app.chat.self_rag import (
                    SelfRAGEvaluator,
                    build_sources_context,
                    regenerate_with_critique,
                )
                from app.config import settings as rag_settings

                sources_ctx = build_sources_context([s.model_dump() for s in sources])
                evaluator = SelfRAGEvaluator()
                evaluation = evaluator.evaluate(payload.query, final_answer, sources_ctx)

                if not evaluation.passed:
                    logger.info(
                        "[Agent Self-RAG] 答案未通过 | quality=%.2f | critique='%s'",
                        evaluation.overall_quality, evaluation.critique,
                    )
                    for regen_round in range(rag_settings.self_rag_max_regen):
                        new_answer = regenerate_with_critique(
                            query=payload.query,
                            sources_context=sources_ctx,
                            original_draft=final_answer_to_use,
                            critique=evaluation.critique,
                            max_regen=rag_settings.self_rag_max_regen,
                        )
                        if new_answer != final_answer_to_use:
                            regenerated = True
                            regen_round = regen_round + 1
                            final_answer_to_use = new_answer
                            break
                else:
                    logger.info(
                        "[Agent Self-RAG] 答案通过 | quality=%.2f",
                        evaluation.overall_quality,
                    )

            except Exception as e:
                logger.warning("[Agent Self-RAG] 评估失败（不影响返回）: %s", e)

        yield _sse(
            "agent.answer.completed",
            AgentStreamEvent(
                type="agent.answer.completed",
                message=final_answer_to_use,
                agent_regenerated=regenerated if enable_self_rag else None,
                agent_regen_round=regen_round if regenerated else None,
            ).model_dump(),
        )

    except Exception as error:
        logger.error("[PlanAgent] 流式聊天出错: %s", error)
        yield _sse(
            "agent.failed",
            AgentStreamEvent(
                type="agent.failed",
                code="AGENT_CHAT_FAILED",
                message=str(error),
            ).model_dump(),
        )
