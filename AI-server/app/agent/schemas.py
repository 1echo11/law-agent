"""Agent 模块对外暴露的数据结构。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AgentChatRequest(BaseModel):
    """Node 发给 Agent 模式流式聊天的请求体。

    与原有 ChatRequest 完全兼容，额外字段用于 Agent 特定行为控制。
    """

    query: str = Field(min_length=1)
    sessionId: str | None = None
    userId: str
    recentMessages: list[dict[str, str]] = Field(default_factory=list)
    mode: Literal["normal", "professional"] = "normal"
    contractFileId: str | None = None
    metadata: dict[str, object] = Field(default_factory=dict)


class AgentStreamEvent(BaseModel):
    """Agent 模式的统一流事件（兼容原有 ChatStreamEvent）。"""

    type: Literal[
        "agent.thought",
        "agent.action",
        "agent.observation",
        "agent.thinking.completed",
        "agent.answer.started",
        "agent.answer.delta",
        "agent.sources",
        "agent.answer.completed",
        "agent.failed",
    ]
    thought: str | None = None
    action_name: str | None = None
    action_input: str | None = None
    observation: str | None = None
    delta: str | None = None
    sources: list[dict] = Field(default_factory=list)
    message: str | None = None
    code: str | None = None
    agent_regenerated: bool | None = None
    agent_regen_round: int | None = None
