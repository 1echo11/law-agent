"""LLM 客户端初始化，支持多种 provider。

默认采样参数（法律场景推荐）：
- temperature = 0.3：低随机性，保证法律术语准确
- 采样策略 = top_p（默认）：Nucleus 采样，动态选择累积概率 85% 的 token 集合
  （优于固定 top-k，因为法律术语出现频率低但关键，top-k 容易截断）

可通过 .env 配置：
- LLM_SAMPLING_STRATEGY: top_p（推荐）或 top_k
- LLM_TEMPERATURE:  0.2~0.4，法律场景推荐 0.3
- LLM_TOP_P:         0.8~0.95，top_p 策略下生效
- LLM_TOP_K:         固定值，top_k 策略下生效（已废弃，仅作兼容保留）
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_openai import ChatOpenAI

from app.config import settings

logger = logging.getLogger(__name__)

_chat_client: ChatOpenAI | None = None
_embedding_client: Any | None = None


def create_chat_llm(**kwargs: Any) -> ChatOpenAI:
    """创建聊天 LLM 客户端（单例模式）。

    根据 LLM_SAMPLING_STRATEGY 自动应用 top_p 或 top_k。
    """

    global _chat_client
    if _chat_client is None:
        chat_kwargs: dict[str, Any] = dict(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            model=settings.chat_model,
            streaming=True,
            temperature=kwargs.pop("temperature", settings.llm_temperature),
            top_p=kwargs.pop("top_p", settings.llm_top_p),
        )
        logger.info(
            "Chat LLM initialized: model=%s, temperature=%.2f, top_p=%s",
            settings.chat_model, settings.llm_temperature, settings.llm_top_p,
        )

        chat_kwargs.update(kwargs)
        _chat_client = ChatOpenAI(**chat_kwargs)
    return _chat_client


def create_chat_llm_sync(**kwargs: Any) -> ChatOpenAI:
    """创建同步（无流式）聊天 LLM 客户端，用于 Query 改写等不需要流的场景。

    评估器调用使用 temperature=0.0（贪婪解码），保证评估结果稳定。
    """

    return ChatOpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        model=settings.chat_model,
        streaming=False,
        temperature=kwargs.pop("temperature", 0.0),
        **kwargs,
    )
