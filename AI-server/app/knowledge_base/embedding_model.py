"""封装知识库向量化模型的创建逻辑，支持本地模型和 API 两种模式。"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.embeddings import Embeddings

from app.config import settings

logger = logging.getLogger(__name__)


_embedding_instance: Embeddings | None = None


def get_embedding_model() -> Embeddings:
    """返回全局单例 embedding 模型，避免每次请求重复加载。"""
    global _embedding_instance
    if _embedding_instance is None:
        provider = settings.embedding_provider.lower()
        if provider == "local":
            _embedding_instance = _create_local_embedding()
        elif provider == "zhipu":
            _embedding_instance = _create_zhipu_embedding()
        elif provider == "openai_compatible":
            _embedding_instance = _create_openai_compatible_embedding()
        else:
            raise RuntimeError(f"Unknown EMBEDDING_PROVIDER: {provider!r}. Use 'local', 'zhipu', or 'openai_compatible'.")
    return _embedding_instance


class LocalBgeEmbeddings(Embeddings):
    """使用 sentence-transformers 加载本地 BGE-M3 模型的 Embedding 实现。"""

    def __init__(self, model_path: str) -> None:
        from sentence_transformers import SentenceTransformer

        logger.info("Loading local embedding model from: %s", model_path)
        self._model = SentenceTransformer(model_path)
        dim = self._model.get_embedding_dimension()
        logger.info("Local embedding model loaded successfully (dim=%d)", dim)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        embeddings = self._model.encode(texts, normalize_embeddings=True)
        return embeddings.tolist()

    def embed_query(self, text: str) -> list[float]:
        embedding = self._model.encode([text], normalize_embeddings=True)
        return embedding[0].tolist()


def create_embedding_model() -> Embeddings:
    """根据配置创建知识库文档向量化阶段使用的嵌入模型。

    支持三种 provider：
    - "local": 本地 sentence-transformers 模型（默认 BGE-M3）
    - "zhipu": 智谱 AI Embedding API
    - "openai_compatible": 任何 OpenAI 兼容的 Embedding API

    注意：内部已通过 get_embedding_model() 实现单例，此函数保留向后兼容。
    """
    return get_embedding_model()


def _create_local_embedding() -> LocalBgeEmbeddings:
    if not settings.local_embedding_model_path:
        raise RuntimeError("LOCAL_EMBEDDING_MODEL_PATH is required when EMBEDDING_PROVIDER=local")
    return LocalBgeEmbeddings(settings.local_embedding_model_path)


def _create_zhipu_embedding() -> Any:
    from langchain_community.embeddings import ZhipuAIEmbeddings

    if not settings.zhipu_api_key:
        raise RuntimeError("ZHIPUAI_API_KEY is required when EMBEDDING_PROVIDER=zhipu")
    return ZhipuAIEmbeddings(model="embedding-3", api_key=settings.zhipu_api_key)


def _create_openai_compatible_embedding() -> Any:
    from langchain_openai import OpenAIEmbeddings

    if not settings.embedding_api_key:
        raise RuntimeError("EMBEDDING_API_KEY is required when EMBEDDING_PROVIDER=openai_compatible")
    return OpenAIEmbeddings(
        model=settings.embedding_api_model or "text-embedding-3-small",
        api_key=settings.embedding_api_key,
        base_url=settings.embedding_api_base_url or None,
    )
