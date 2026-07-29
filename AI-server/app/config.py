"""应用全局配置，从 .env 文件加载所有环境变量。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

_loaded = load_dotenv()


class _Settings:
    """所有配置项的只读属性集合。"""

    # ── Embedding ────────────────────────────────────────────────
    @property
    def embedding_provider(self) -> str:
        return os.getenv("EMBEDDING_PROVIDER", "local").strip().lower()

    @property
    def local_embedding_model_path(self) -> str:
        return os.getenv("LOCAL_EMBEDDING_MODEL_PATH", "").strip()

    @property
    def zhipu_api_key(self) -> str:
        return os.getenv("ZHIPUAI_API_KEY", "").strip()

    @property
    def embedding_api_key(self) -> str:
        return os.getenv("EMBEDDING_API_KEY", "").strip()

    @property
    def embedding_api_base_url(self) -> str | None:
        val = os.getenv("EMBEDDING_API_BASE_URL", "").strip()
        return val or None

    @property
    def embedding_api_model(self) -> str | None:
        val = os.getenv("EMBEDDING_API_MODEL", "").strip()
        return val or None

    # ── Chat LLM ──────────────────────────────────────────────────
    @property
    def openai_api_key(self) -> str:
        return os.getenv("OPENAI_API_KEY", "").strip()

    @property
    def openai_base_url(self) -> str:
        return os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()

    @property
    def chat_model(self) -> str:
        return os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini").strip()

    # ── Chroma ────────────────────────────────────────────────────
    @property
    def chroma_persist_directory(self) -> str:
        val = os.getenv("CHROMA_PERSIST_DIRECTORY", "").strip()
        if val:
            return val
        # 默认存 AI-server/ai_chroma（相对于项目根目录）
        root = Path(__file__).resolve().parents[2]
        return str(root / "ai_chroma")

    @property
    def chroma_collection_name(self) -> str:
        return os.getenv("CHROMA_COLLECTION_NAME", "knowledge_chunks").strip()

    # ── Ingestion ─────────────────────────────────────────────────
    @property
    def chunk_size(self) -> int:
        return self.ingest_chunk_size

    @property
    def chunk_overlap(self) -> int:
        return self.ingest_chunk_overlap

    @property
    def ingest_chunk_size(self) -> int:
        return int(os.getenv("INGEST_CHUNK_SIZE", "800").strip())

    @property
    def ingest_chunk_overlap(self) -> int:
        return int(os.getenv("INGEST_CHUNK_OVERLAP", "120").strip())

    @property
    def embedding_batch_size(self) -> int:
        return int(os.getenv("EMBEDDING_BATCH_SIZE", "64").strip())

    # ── Chat retrieval ────────────────────────────────────────────
    @property
    def chat_retrieval_top_k(self) -> int:
        return int(os.getenv("CHAT_RETRIEVAL_TOP_K", "5").strip())

    @property
    def chat_retrieval_score_threshold(self) -> float:
        return float(os.getenv("CHAT_RETRIEVAL_SCORE_THRESHOLD", "0.35").strip())

    @property
    def chat_context_message_limit(self) -> int:
        return int(os.getenv("CHAT_CONTEXT_MESSAGE_LIMIT", "12").strip())

    # ── Server ────────────────────────────────────────────────────
    @property
    def host(self) -> str:
        return os.getenv("HOST", "127.0.0.1").strip()

    @property
    def port(self) -> int:
        return int(os.getenv("PORT", "8000").strip())

    @property
    def node_base_url(self) -> str:
        return os.getenv("NODE_BASE_URL", "http://127.0.0.1:3001/v1").strip()

    @property
    def node_callback_timeout_seconds(self) -> int:
        return int(os.getenv("NODE_CALLBACK_TIMEOUT_SECONDS", "30").strip())

    @property
    def ai_service_shared_secret(self) -> str:
        return os.getenv("AI_SERVICE_SHARED_SECRET", "").strip()

    # ── Query rewriting ──────────────────────────────────────────
    @property
    def query_rewrite_enabled(self) -> bool:
        val = os.getenv("QUERY_REWRITE_ENABLED", "true").strip().lower()
        return val in ("true", "1", "yes")

    @property
    def query_rewrite_strategy(self) -> Literal["hyde", "decompose", "step_back"]:
        val = os.getenv("QUERY_REWRITE_STRATEGY", "hyde").strip().lower()
        if val not in ("hyde", "decompose", "step_back"):
            return "hyde"
        return val  # type: ignore[return-value]

    # ── Hybrid Search ────────────────────────────────────────────
    @property
    def hybrid_search_enabled(self) -> bool:
        val = os.getenv("HYBRID_SEARCH_ENABLED", "true").strip().lower()
        return val in ("true", "1", "yes")

    @property
    def hybrid_bm25_enabled(self) -> bool:
        val = os.getenv("HYBRID_BM25_ENABLED", "true").strip().lower()
        return val in ("true", "1", "yes")

    @property
    def hybrid_dense_top_k(self) -> int:
        return int(os.getenv("HYBRID_DENSE_TOP_K", "20").strip())

    @property
    def hybrid_bm25_top_k(self) -> int:
        return int(os.getenv("HYBRID_BM25_TOP_K", "20").strip())

    @property
    def hybrid_rrf_top_k(self) -> int:
        return int(os.getenv("HYBRID_RRF_TOP_K", "20").strip())

    # ── Re-ranking ──────────────────────────────────────────────
    @property
    def rerank_enabled(self) -> bool:
        val = os.getenv("RERANK_ENABLED", "true").strip().lower()
        return val in ("true", "1", "yes")

    @property
    def rerank_model(self) -> str:
        return os.getenv("RERANK_MODEL", "BAAI/bge-reranker-v2-m3").strip()

    @property
    def local_rerank_model_path(self) -> str | None:
        val = os.getenv("LOCAL_RERANK_MODEL_PATH", "").strip()
        return val or None

    @property
    def rerank_top_n(self) -> int:
        return int(os.getenv("RERANK_TOP_N", "5").strip())

    # ── Self-RAG（生成层质量控制）───────────────────────────────
    @property
    def self_rag_enabled(self) -> bool:
        val = os.getenv("SELF_RAG_ENABLED", "true").strip().lower()
        return val in ("true", "1", "yes")

    @property
    def self_rag_max_regen(self) -> int:
        return int(os.getenv("SELF_RAG_MAX_REGEN", "2").strip())

    @property
    def self_rag_temperature(self) -> float:
        return float(os.getenv("SELF_RAG_TEMPERATURE", "0.3").strip())

    # ── LLM 采样参数 ──────────────────────────────────────────────
    @property
    def llm_temperature(self) -> float:
        return float(os.getenv("LLM_TEMPERATURE", "0.3").strip())

    @property
    def llm_sampling_strategy(self) -> str:
        """采样策略：top_p（推荐）或 top_k。"""
        val = os.getenv("LLM_SAMPLING_STRATEGY", "top_p").strip().lower()
        return val if val in ("top_p", "top_k") else "top_p"

    @property
    def llm_top_p(self) -> float | None:
        """top_p 值（仅当 sampling_strategy=top_p 时生效）。"""
        val = os.getenv("LLM_TOP_P", "0.85").strip()
        return float(val) if val.lower() != "none" else None

    @property
    def llm_top_k(self) -> int | None:
        """top_k 值（仅当 sampling_strategy=top_k 时生效）。"""
        val = os.getenv("LLM_TOP_K", "40").strip()
        return int(val) if val.lower() != "none" else None

    # ── 检索缓存 ──────────────────────────────────────────────
    @property
    def retrieval_cache_enabled(self) -> bool:
        val = os.getenv("RETRIEVAL_CACHE_ENABLED", "true").strip().lower()
        return val in ("true", "1", "yes")

    @property
    def retrieval_cache_ttl_seconds(self) -> int:
        return int(os.getenv("RETRIEVAL_CACHE_TTL_SECONDS", "300").strip())

    @property
    def redis_url(self) -> str | None:
        val = os.getenv("REDIS_URL", "").strip()
        return val or None

    @property
    def retrieval_cache_l1_max_size(self) -> int:
        return int(os.getenv("RETRIEVAL_CACHE_L1_MAX_SIZE", "500").strip())

    # ── Security / Callback ──────────────────────────────────────
    @property
    def ai_service_secret(self) -> str:
        return os.getenv("AI_SERVICE_SHARED_SECRET", "").strip()

    @property
    def callback_timeout_seconds(self) -> int:
        return int(os.getenv("NODE_CALLBACK_TIMEOUT_SECONDS", "30").strip())


settings = _Settings()
