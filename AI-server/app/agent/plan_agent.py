"""Plan-and-Execute Agent 实现——基于 LangGraph StateGraph 的两步模式。

核心流程（Plan-and-Execute）：
1. Planner 节点：LLM 先一次性规划好全部步骤（输出 JSON 格式的计划）
2. Executor 节点：串行执行每个计划步骤，收集结果
3. Answer 节点：基于所有执行结果生成最终答案

优势 vs ReAct：
- 不反复决策，执行路线在开始时就确定
- 避免同一步骤被调用多次
- 步骤清晰可预测，便于流式展示

State 流转：
  START → planner → executor → (executor) → answer → END
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, TypedDict

from typing_extensions import Annotated

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel
    from langgraph.graph import CompiledStateGraph

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────
# 配置
# ─────────────────────────────────────────────────────────────────


@dataclass
class AgentConfig:
    """Agent 行为配置。"""

    enabled: bool = True
    max_steps: int = 5
    temperature: float = 0.3


# ─────────────────────────────────────────────────────────────────
# State 定义
# ─────────────────────────────────────────────────────────────────


class PlanExecuteState(TypedDict, total=False):
    """Plan-and-Execute 的状态。"""

    question: str
    user_id: str
    contract_file_id: str | None
    chat_history: str

    plan: str | None
    plan_steps: list[dict[str, Any]] | None

    current_step_index: int
    step_results: list[dict[str, Any]]

    answer: str | None
    error: str | None


# ─────────────────────────────────────────────────────────────────
# Plan 解析工具
# ─────────────────────────────────────────────────────────────────


def _parse_plan_steps(plan_text: str) -> list[dict[str, Any]]:
    """从 Planner 输出中解析出结构化步骤列表。

    期望格式：JSON 数组，每个元素包含 tool / reason / args
    """
    try:
        match = re.search(r"\[.*\]", plan_text, re.DOTALL)
        if match:
            steps = json.loads(match.group())
            return [
                {
                    "tool": s.get("tool", "unknown"),
                    "reason": s.get("reason", ""),
                    "args": s.get("args", {}),
                }
                for s in steps
                if isinstance(s, dict) and s.get("tool")
            ]
    except Exception:
        pass

    return []


# ─────────────────────────────────────────────────────────────────
# Planner 节点
# ─────────────────────────────────────────────────────────────────


def _build_planner_prompt(question: str, chat_history: str) -> str:
    return f"""你是一个法律问答规划器。用户的问题是：

问题：{question}

历史对话（可参考）：
{chat_history or "（无）"}

请规划回答这个问题需要执行的步骤。
你必须输出一个 JSON 数组，每个元素代表一个步骤，格式如下：
[
  {{
    "tool": "search_legal_kb",           // 工具名称
    "reason": "需要查找相关法律规定",     // 为什么执行此步骤
    "args": {{"query": "检索词"}}         // 工具参数
  }},
  ...
]

可用工具：
1. search_legal_kb(query: str) —— 查法律知识库，返回相关法条
2. search_user_contract(query: str, user_id: str, contract_file_id?: str) —— 查用户合同
3. generate_answer(question: str, reference_documents: str, conversation_history?: str) —— 生成答案

规划原则：
- 先查合同（如问题涉及个人权益）再查法律，最后生成答案
- 只规划必要的步骤，不要多余
- 步骤不超过 {5} 个
- reference_documents 用「步骤X的结果」格式引用前面步骤的输出
- 直接输出 JSON，不要有前缀说明文字"""


def _planner_node(state: PlanExecuteState) -> PlanExecuteState:
    """Planner 节点：LLM 一次性规划所有步骤。"""
    from langchain_core.messages import HumanMessage

    llm = _get_planner_llm()
    prompt = _build_planner_prompt(state["question"], state.get("chat_history", ""))

    response = llm.invoke([HumanMessage(content=prompt)])
    plan_text = response.content if hasattr(response, "content") else str(response)

    steps = _parse_plan_steps(plan_text)
    if not steps:
        steps = [
            {
                "tool": "search_legal_kb",
                "reason": "检索相关法律条文",
                "args": {"query": state["question"]},
            },
        ]

    logger.info(
        "[Planner] plan=%s | steps=%d",
        plan_text[:120].replace("\n", " "),
        len(steps),
    )

    return {
        "plan": plan_text,
        "plan_steps": steps,
        "current_step_index": 0,
        "step_results": [],
    }


# ─────────────────────────────────────────────────────────────────
# Executor 节点（循环执行计划步骤）
# ─────────────────────────────────────────────────────────────────


def _execute_tool(
    tool_name: str,
    args: dict[str, Any],
    state: PlanExecuteState,
) -> str:
    """根据工具名执行对应的搜索或生成操作。"""
    if tool_name == "search_legal_kb":
        from app.agent.tools import search_legal_kb
        query = args.get("query", state["question"])
        return search_legal_kb.invoke({"query": query})

    elif tool_name == "search_user_contract":
        from app.agent.tools import search_user_contract
        query = args.get("query", state["question"])
        user_id = args.get("user_id", state["user_id"])
        contract_file_id = args.get("contract_file_id") or state.get("contract_file_id")
        return search_user_contract.invoke({
            "query": query,
            "user_id": user_id,
            "contract_file_id": contract_file_id,
        })

    elif tool_name == "generate_answer":
        from app.agent.tools import generate_answer
        question = args.get("question", state["question"])
        ref_docs = args.get("reference_documents", "")
        history = args.get("conversation_history") or state.get("chat_history", "")
        return generate_answer.invoke({
            "question": question,
            "reference_documents": ref_docs,
            "conversation_history": history,
        })

    return f"未知工具：{tool_name}"


def _executor_node(state: PlanExecuteState) -> PlanExecuteState:
    """Executor 节点：执行当前计划步骤，收集结果。"""
    steps = state.get("plan_steps") or []
    idx = state.get("current_step_index", 0)
    results = list(state.get("step_results") or [])

    if idx >= len(steps):
        return {"step_results": results}

    step = steps[idx]
    tool_name = step.get("tool", "unknown")
    reason = step.get("reason", "")
    args = step.get("args", {})

    logger.info(
        "[Executor] step %d/%d | tool=%s | reason=%s",
        idx + 1, len(steps), tool_name, reason[:60],
    )

    try:
        observation = _execute_tool(tool_name, args, state)
    except Exception as e:
        logger.error("[Executor] step %d error: %s", idx, e)
        observation = f"执行出错：{e}"

    results.append({
        "step_index": idx,
        "tool": tool_name,
        "reason": reason,
        "args": args,
        "observation": observation,
    })

    return {
        "current_step_index": idx + 1,
        "step_results": results,
    }


def _should_execute_next(state: PlanExecuteState) -> str:
    """决定下一步：还有步骤就继续执行，都执行完了就生成答案。"""
    steps = state.get("plan_steps") or []
    idx = state.get("current_step_index", 0)
    if idx < len(steps):
        return "executor"
    return "answer"


# ─────────────────────────────────────────────────────────────────
# Answer 节点
# ─────────────────────────────────────────────────────────────────


def _build_reference_documents(step_results: list[dict[str, Any]]) -> str:
    """将执行结果拼接为参考文档字符串。"""
    if not step_results:
        return ""

    parts = []
    for r in step_results:
        if r["tool"] in ("search_legal_kb", "search_user_contract"):
            parts.append(f"【步骤{r['step_index'] + 1}：{r['tool']} 的结果】\n{r['observation']}")
    return "\n\n".join(parts)


def _answer_node(state: PlanExecuteState) -> PlanExecuteState:
    """Answer 节点：基于所有执行结果生成最终答案。"""
    step_results = state.get("step_results") or []

    ref_docs = _build_reference_documents(step_results)

    if not ref_docs:
        return {"answer": "未找到相关参考信息。"}

    try:
        from app.agent.tools import generate_answer
        answer = generate_answer.invoke({
            "question": state["question"],
            "reference_documents": ref_docs,
            "conversation_history": state.get("chat_history", ""),
        })
    except Exception as e:
        logger.error("[Answer] generate error: %s", e)
        answer = f"生成答案时出错：{e}"

    logger.info("[Answer] answer_len=%d", len(answer))
    return {"answer": answer}


# ─────────────────────────────────────────────────────────────────
# Planner LLM（独立，轻量 prompt，不需要 tools）
# ─────────────────────────────────────────────────────────────────


_planner_llm: "BaseChatModel | None" = None


def _get_planner_llm() -> "BaseChatModel":
    global _planner_llm
    if _planner_llm is None:
        from app.chat.llm import create_chat_llm_sync
        _planner_llm = create_chat_llm_sync(temperature=0.1)
    return _planner_llm


# ─────────────────────────────────────────────────────────────────
# PlanExecuteLegalAgent 主类
# ─────────────────────────────────────────────────────────────────


class PlanExecuteLegalAgent:
    """Plan-and-Execute 模式的 法律问答 Agent。

    流程：Planner（规划全部步骤）→ Executor（串行执行）→ Answer（生成答案）

    对外提供：
    - `run()`: 同步运行，返回 (answer, plan_steps, step_results)
    - `stream()`: 流式运行，yield 每个阶段的事件（plan / step / answer）
    """

    def __init__(
        self,
        llm: "BaseChatModel",
        config: AgentConfig | None = None,
    ) -> None:
        from langgraph.checkpoint.memory import MemorySaver
        from langgraph.graph import END, StateGraph

        self._llm = llm
        self._config = config or AgentConfig()

        graph = StateGraph(PlanExecuteState)

        graph.add_node("planner", _planner_node)
        graph.add_node("executor", _executor_node)
        graph.add_node("answer", _answer_node)

        graph.set_entry_point("planner")
        graph.add_edge("planner", "executor")
        graph.add_conditional_edges("executor", _should_execute_next, {
            "executor": "executor",
            "answer": "answer",
        })
        graph.add_edge("answer", END)

        self._graph: "CompiledStateGraph" = graph.compile(
            checkpointer=MemorySaver(),
            debug=False,
        )

        logger.info("PlanExecuteLegalAgent initialized | max_steps=%d", self._config.max_steps)

    def run(
        self,
        query: str,
        user_id: str,
        contract_file_id: str | None = None,
        recent_messages: list[dict[str, str]] | None = None,
    ) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
        """同步运行，返回 (answer, plan_steps, step_results)。"""
        state = self._build_initial_state(query, user_id, contract_file_id, recent_messages)
        result = self._graph.invoke(state, self._make_config())
        return (
            result.get("answer") or "",
            result.get("plan_steps") or [],
            result.get("step_results") or [],
        )

    def stream(
        self,
        query: str,
        user_id: str,
        contract_file_id: str | None = None,
        recent_messages: list[dict[str, str]] | None = None,
    ):
        """流式运行 Agent，yield 每个阶段的事件。

        事件类型：
        - plan: 规划阶段完成，包含完整计划文本
        - step: 执行了某个计划步骤，包含 tool/reason/observation
        - done: 全部完成，包含 answer / plan_steps / step_results
        """
        state = self._build_initial_state(query, user_id, contract_file_id, recent_messages)
        request_thread_id = str(uuid.uuid4())
        config = {"configurable": {"thread_id": request_thread_id}}

        try:
            for chunk in self._graph.stream(state, config):
                for node_name, node_data in chunk.items():
                    if node_name == "planner":
                        yield {
                            "event": "plan",
                            "plan": node_data.get("plan"),
                            "plan_steps": node_data.get("plan_steps"),
                        }

                    elif node_name == "executor":
                        idx = node_data.get("current_step_index", 0)
                        results = node_data.get("step_results") or []
                        if results:
                            last = results[-1]
                            yield {
                                "event": "step",
                                "step_index": last.get("step_index"),
                                "tool": last.get("tool"),
                                "reason": last.get("reason"),
                                "observation": last.get("observation"),
                            }

                    elif node_name == "answer":
                        yield {
                            "event": "done",
                            "answer": node_data.get("answer"),
                            "plan_steps": node_data.get("plan_steps"),
                            "step_results": node_data.get("step_results"),
                        }

        except Exception as e:
            logger.error("[PlanAgent] stream error: %s", e)
            raise

    # ── 内部辅助 ─────────────────────────────────────────────────

    def _build_initial_state(
        self,
        query: str,
        user_id: str,
        contract_file_id: str | None,
        recent_messages: list[dict[str, str]] | None,
    ) -> PlanExecuteState:
        history_str = ""
        if recent_messages:
            lines = []
            for msg in recent_messages[-6:]:
                role = "用户" if msg.get("role") == "user" else "助手"
                lines.append(f"{role}：{msg.get('content', '')[:200]}")
            history_str = "\n".join(lines)

        return PlanExecuteState(
            question=query,
            user_id=user_id,
            contract_file_id=contract_file_id,
            chat_history=history_str,
            plan=None,
            plan_steps=None,
            current_step_index=0,
            step_results=[],
            answer=None,
            error=None,
        )

    def _make_config(self, thread_id: str | None = None) -> dict:
        tid = thread_id or str(uuid.uuid4())
        return {"configurable": {"thread_id": tid}}


# ─────────────────────────────────────────────────────────────────
# Agent 工厂（延迟初始化，单例）
# ─────────────────────────────────────────────────────────────────


_plan_agent_instance: PlanExecuteLegalAgent | None = None


def get_plan_agent(
    max_steps: int | None = None,
) -> PlanExecuteLegalAgent:
    """获取 Plan-and-Execute Agent 单例（延迟初始化）。"""
    global _plan_agent_instance

    if _plan_agent_instance is not None:
        return _plan_agent_instance

    from app.agent.tools import get_all_tools
    from app.chat.llm import create_chat_llm_sync

    llm = create_chat_llm_sync(temperature=0.3)
    get_all_tools()

    config = AgentConfig(
        enabled=True,
        max_steps=max_steps or 5,
        temperature=0.3,
    )

    _plan_agent_instance = PlanExecuteLegalAgent(llm=llm, config=config)
    return _plan_agent_instance


def reset_plan_agent() -> None:
    """重置 Plan Agent 单例（用于开发调试时重新加载）。"""
    global _plan_agent_instance
    _plan_agent_instance = None
    logger.info("Plan Agent 单例已重置")
