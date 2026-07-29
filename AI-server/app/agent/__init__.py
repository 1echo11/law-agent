"""Agent 模块——基于 LangGraph Plan-and-Execute Agent 的法律问答智能代理。

对外暴露：
- stream_agent_chat_events: Agent 模式流式聊天服务（供 main.py 路由调用）
- get_plan_agent: 获取 Plan-and-Execute Agent 实例
- get_all_tools: 获取所有可用工具
"""

from app.agent.service import stream_agent_chat_events

__all__ = ["stream_agent_chat_events"]
