"""混合检索 + Re-ranking 模块，实现向量检索与 BM25 关键词检索的融合及重排序。

检索链路（三层）：
1. 并行查询：向量检索（Dense）+ BM25 关键词检索（Sparse）
2. RRF 融合：将两种检索结果合并，生成 Top-K 候选集
3. Re-ranking：用 Cross-Encoder 对候选集重排，输出最终 Top-N

关键技术：
- BM25：基于词频的稀疏检索，对精确法律条款匹配效果极佳
- RRF（Reciprocal Rank Fusion）：排名融合，不依赖分数归一化
- Cross-Encoder：语义重排序，考虑 query 与 doc 的交互特征

可通过环境变量配置：
- HYBRID_SEARCH_ENABLED（默认开启）
- BM25_TOP_K（BM25 候选数，默认 20）
- DENSE_TOP_K（向量候选数，默认 20）
- RERANK_ENABLED（默认开启）
- RERANK_MODEL（默认 BAAI/bge-reranker-v2-m3）
- RERANK_TOP_N（最终返回数，默认 5）

缓存策略（RETRIEVAL_CACHE_ENABLED=true 时启用）：
- L1：进程内 LRU 内存缓存（默认 500 条，TTL 内有效）
- L2：Redis 缓存（可选，需配置 REDIS_URL）
- 缓存键：query × user_id × doc_type × file_id × strategy 的 SHA256 前 32 位
- 命中后直接跳过 embedding + 混合检索 + 重排序全链路
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.documents import Document

from app.chat.retrieval_cache import get_retrieval_cache
from app.config import settings

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────
# 数据结构
# ─────────────────────────────────────────────────────────────────


@dataclass
class RetrievedChunk:
    """单条检索结果，携带文档信息和分数。"""

    document: Document
    vector_score: float | None = None
    bm25_score: float | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None

    def __hash__(self) -> int:
        return hash(self.document.page_content[:80])

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, RetrievedChunk):
            return False
        return self.document.page_content[:80] == other.document.page_content[:80]


# ─────────────────────────────────────────────────────────────────
# BM25 检索器（基于 rank_bm25）
# ─────────────────────────────────────────────────────────────────


class BM25Retriever:
    """轻量级 BM25 检索器，基于 rank_bm25 库。

    采用持久化索引 + lazy rebuild 模式：
    - 启动时直接加载 pickle 文件，跳过全量分词建索引（解决冷启动）
    - 入库后 pickle 删除，下次请求触发 lazy rebuild 并重新持久化
    - 适合中小规模知识库（万级 chunks 以内），法律场景足够。
    """

    _CACHE_SUBDIR = ".bm25_cache"
    _PICKLE_NAME = "bm25_index.pkl"

    def __init__(self) -> None:
        self._bm25: Any | None = None
        self._corpus: list[str] = []
        self._doc_map: list[Document] = []
        self._initialized = False
        self._cache_path = self._resolve_cache_path()
        self._chunks_count: int = -1  # 记录建索引时的 Chroma chunk 总数，用于脏检测

        # 启动时尝试直接加载 pickle，命中则跳过冷启动
        self._try_load_pickle()

    def _resolve_cache_path(self) -> Path:
        """BM25 pickle 文件存放路径（与 Chroma 持久化目录同级的隐藏子目录）。"""
        base = Path(settings.chroma_persist_directory).resolve()
        cache_dir = base.parent / self._CACHE_SUBDIR
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir / self._PICKLE_NAME

    def _try_load_pickle(self) -> bool:
        """尝试从磁盘加载已序列化的 BM25 索引。

        Returns:
            True  if 加载成功，self._bm25 / self._corpus / self._doc_map 已填充
            False if 加载失败（文件不存在或损坏），保持未初始化状态
        """
        pkl = self._cache_path
        if not pkl.exists():
            logger.info("BM25: pickle 不存在，跳过冷启动加载")
            return False

        try:
            import pickle
            with pkl.open("rb") as f:
                data = pickle.load(f)

            self._bm25 = data["bm25"]
            self._corpus = data["corpus"]
            self._doc_map = data["doc_map"]
            self._chunks_count = data.get("chunks_count", -1)
            self._initialized = True

            logger.info(
                "BM25: 从 pickle 加载索引成功 | chunks=%d | file=%s",
                len(self._corpus), pkl,
            )
            return True

        except Exception as e:
            logger.warning("BM25: pickle 加载失败，将触发 rebuild: %s", e)
            return False

    def _save_pickle(self) -> None:
        """将当前内存中的 BM25 索引序列化到磁盘。"""
        import pickle

        data = {
            "bm25": self._bm25,
            "corpus": self._corpus,
            "doc_map": self._doc_map,
            "chunks_count": self._chunks_count,
        }
        with self._cache_path.open("wb") as f:
            pickle.dump(data, f, protocol=pickle.HIGHEST_PROTOCOL)

        logger.info("BM25: 索引已持久化到 %s", self._cache_path)

    @staticmethod
    def invalidate() -> None:
        """删除 pickle 文件，使下次请求触发 rebuild。

        供 ingestion_service 在入库成功后调用。
        """
        cache = BM25Retriever._resolve_cache_path_static()
        if cache.exists():
            cache.unlink(missing_ok=True)
            logger.info("BM25: pickle 已失效，索引将在下次请求时 rebuild")

    @staticmethod
    def _resolve_cache_path_static() -> Path:
        base = Path(settings.chroma_persist_directory).resolve()
        return base.parent / BM25Retriever._CACHE_SUBDIR / BM25Retriever._PICKLE_NAME

    def _ensure_indexed(self) -> None:
        """确保索引已构建。

        启动时 pickle 命中 → 直接就绪，跳过。
        pickle 不存在或已过期（Chroma chunk 总数变化）→ 同步重建并持久化。
        """

        if self._initialized:
            logger.debug("[BM25._ensure_indexed] 已就绪（pickle 命中）")
            return

        from app.knowledge_base.vector_store import get_vector_store
        from rank_bm25 import BM25Okapi
        import jieba

        store = get_vector_store()
        all_docs = store.get_all_chunks()
        current_count = len(all_docs)

        logger.info("[BM25._ensure_indexed] Chroma 全量 chunks: %d", current_count)

        # 脏检测：pickle 加载成功但 chunk 总数变了，说明有新文件入库，必须 rebuild
        if self._chunks_count > 0 and current_count != self._chunks_count:
            logger.info(
                "[BM25._ensure_indexed] chunk 数量变化（%d → %d），触发 rebuild",
                self._chunks_count, current_count,
            )
            self._initialized = False
            self._chunks_count = -1

        if self._initialized:
            return

        logger.info("[BM25._ensure_indexed] 正在从 Chroma 加载全量 chunks 构建索引...")

        self._corpus = [doc.page_content.strip() for doc in all_docs]
        self._doc_map = all_docs
        self._chunks_count = current_count

        tokenized_corpus = [jieba.lcut(text) for text in self._corpus]
        self._bm25 = BM25Okapi(tokenized_corpus)
        self._initialized = True

        self._save_pickle()
        logger.info("[BM25._ensure_indexed] 索引构建完成，共 %d 个 chunks", len(self._corpus))

    def search(
        self,
        query: str,
        top_k: int = 20,
        filters: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        """对 query 执行 BM25 检索，返回按相关性降序排列的 chunks。"""

        self._ensure_indexed()

        import jieba
        tokenized_query = jieba.lcut(query)

        logger.debug("[BM25.search] 分词结果 | tokens=%s", tokenized_query[:20])

        assert self._bm25 is not None
        scores = self._bm25.get_scores(tokenized_query)

        # 按分数降序排列，取 top_k
        scored_docs = sorted(
            zip(scores, self._corpus, self._doc_map),
            key=lambda x: x[0],
            reverse=True,
        )

        chunks: list[RetrievedChunk] = []
        for score, _, doc in scored_docs[:top_k]:
            # 应用过滤条件
            if filters:
                if not self._doc_matches_filters(doc, filters):
                    continue

            chunks.append(RetrievedChunk(
                document=doc,
                bm25_score=float(score),
            ))

        # 记录 top3 命中文档
        for i, chunk in enumerate(chunks[:3], 1):
            logger.debug(
                "[BM25.search] rank=%d | score=%.4f | doc_id=%s | preview='%s'",
                i,
                chunk.bm25_score,
                chunk.document.metadata.get("chunk_id", "unknown")[:30],
                chunk.document.page_content[:60],
            )

        logger.info("[BM25.search] 返回 %d 个结果", len(chunks))
        return chunks

    @staticmethod
    def _doc_matches_filters(doc: Document, filters: dict[str, Any]) -> bool:
        """检查文档元数据是否满足过滤条件。"""

        meta = doc.metadata or {}
        for key, value in filters.items():
            if meta.get(key) != value:
                return False
        return True


# ─────────────────────────────────────────────────────────────────
# RRF 融合
# ─────────────────────────────────────────────────────────────────


def rrf_fuse(
    vector_results: list[RetrievedChunk],
    bm25_results: list[RetrievedChunk],
    k: int = 60,
    top_k: int = 20,
) -> list[RetrievedChunk]:
    """RRF（Reciprocal Rank Fusion）融合向量检索和 BM25 检索结果。"""

    score_map: dict[str, RetrievedChunk] = {}

    # 向量检索排名
    for rank, chunk in enumerate(vector_results, start=1):
        key = chunk.document.page_content[:80]
        if key not in score_map:
            score_map[key] = chunk
        rrf = 1 / (k + rank)
        if score_map[key].rrf_score is None:
            score_map[key].rrf_score = rrf
        else:
            score_map[key].rrf_score = score_map[key].rrf_score + rrf  # type: ignore[assignment]

    # BM25 排名
    for rank, chunk in enumerate(bm25_results, start=1):
        key = chunk.document.page_content[:80]
        if key not in score_map:
            score_map[key] = chunk
        rrf = 1 / (k + rank)
        if score_map[key].rrf_score is None:
            score_map[key].rrf_score = rrf
        else:
            score_map[key].rrf_score = score_map[key].rrf_score + rrf  # type: ignore[assignment]

    # 按 RRF 分数降序，取 top_k
    fused = sorted(
        score_map.values(),
        key=lambda c: c.rrf_score or 0,
        reverse=True,
    )

    logger.debug("[RRF.fuse] vector=%d | bm25=%d | fused=%d → top%d", len(vector_results), len(bm25_results), len(fused), top_k)
    return fused[:top_k]


# ─────────────────────────────────────────────────────────────────
# Re-ranking（Cross-Encoder）
# ─────────────────────────────────────────────────────────────────


class CrossEncoderReranker:
    """基于 Cross-Encoder 的语义重排序。

    原理：不同于向量检索的"分别编码 + 相似度"，
    Cross-Encoder 将 [query, document] 一起输入 encoder，
    直接预测相关性分数，能捕捉 query 与 doc 的交互特征。

    使用 BAAI/bge-reranker-v2-m3（国产高性能重排序模型），
    支持中英文，在法律场景下效果优于纯向量检索排序。
    """

    def __init__(self, model_name: str | None = None) -> None:
        self._model_name = model_name or settings.rerank_model
        self._model: Any | None = None
        self._initialized = False

    def _ensure_model(self) -> None:
        if self._initialized:
            return

        from sentence_transformers import CrossEncoder

        model_path = settings.local_rerank_model_path
        display_name = model_path if model_path else self._model_name

        import time
        t0 = time.perf_counter()
        if model_path:
            self._model = CrossEncoder(model_path, max_length=512)
        else:
            self._model = CrossEncoder(self._model_name, max_length=512)

        self._initialized = True
        ms = (time.perf_counter() - t0) * 1000
        logger.debug("Cross-Encoder模型加载 | %.0fms", ms)

    def rerank(
        self,
        query: str,
        candidates: list[RetrievedChunk],
        top_n: int = 5,
    ) -> list[RetrievedChunk]:
        """对候选 chunks 执行重排序，返回 top_n 条。"""

        import time
        start = time.perf_counter()

        self._ensure_model()

        if not candidates:
            return []

        if len(candidates) == 1:
            candidates[0].rerank_score = 1.0
            return candidates[:top_n]

        # 构造 [query, doc] pairs
        pairs = [
            (query, chunk.document.page_content) for chunk in candidates
        ]

        assert self._model is not None
        scores = self._model.predict(pairs, show_progress_bar=False)

        for chunk, score in zip(candidates, scores, strict=True):
            chunk.rerank_score = float(score)

        # 按 rerank_score 降序
        reranked = sorted(
            candidates,
            key=lambda c: c.rerank_score or 0,
            reverse=True,
        )

        ms = (time.perf_counter() - start) * 1000
        logger.info(
            "[CrossEncoder.rerank] 完成 | candidates=%d → top%d | 耗时=%.0fms",
            len(candidates), top_n, ms,
        )
        return reranked[:top_n]

        return reranked[:top_n]


# ─────────────────────────────────────────────────────────────────
# 入口函数：混合检索 + 重排序
# ─────────────────────────────────────────────────────────────────


_bm25_instance: BM25Retriever | None = None
_reranker_instance: CrossEncoderReranker | None = None


def get_bm25_retriever() -> BM25Retriever:
    """全局 BM25 单例。"""
    global _bm25_instance
    if _bm25_instance is None:
        _bm25_retriever = BM25Retriever()
        _bm25_instance = _bm25_retriever
    return _bm25_instance


def get_reranker() -> CrossEncoderReranker:
    """全局 Re-ranker 单例。"""
    global _reranker_instance
    if _reranker_instance is None:
        _reranker_instance = CrossEncoderReranker()
    return _reranker_instance


def _parent_child_upsert(
    chunks: list[RetrievedChunk],
    store,
) -> list[RetrievedChunk]:
    """法律文档 Parent-Child Upsert：child 检索命中后替换为 parent 完整条文。"""
    if not chunks:
        return chunks

    parent_ids: list[str] = []
    seen_parents: set[str] = set()
    for chunk in chunks:
        pid = chunk.document.metadata.get("parent_id")
        if pid and pid not in seen_parents:
            seen_parents.add(pid)
            parent_ids.append(pid)

    if not parent_ids:
        return chunks

    parent_docs = store.get_documents_by_ids(parent_ids)
    best_per_parent: dict[str, RetrievedChunk] = {}
    for chunk in chunks:
        pid = chunk.document.metadata.get("parent_id")
        if not pid:
            continue
        score = chunk.rerank_score or chunk.rrf_score or 0.0
        if pid not in best_per_parent or score > (best_per_parent[pid].rerank_score or 0.0):
            best_per_parent[pid] = chunk

    result: list[RetrievedChunk] = []
    for chunk in chunks:
        pid = chunk.document.metadata.get("parent_id")
        if pid and pid in parent_docs:
            parent = parent_docs[pid]
            upserted = RetrievedChunk(
                document=Document(
                    page_content=parent.page_content,
                    metadata={
                        **dict(parent.metadata or {}),
                        "child_score": chunk.rerank_score or chunk.rrf_score or 0.0,
                        "child_index": chunk.document.metadata.get("child_index", 0),
                        "child_text": chunk.document.page_content,
                    },
                ),
                vector_score=chunk.vector_score,
                bm25_score=chunk.bm25_score,
                rrf_score=chunk.rrf_score,
                rerank_score=chunk.rerank_score,
            )
            result.append(upserted)
        else:
            result.append(chunk)

    seen: set[str] = set()
    deduped: list[RetrievedChunk] = []
    for chunk in result:
        pid = chunk.document.metadata.get("parent_id", "")
        if pid:
            if pid in seen:
                continue
            seen.add(pid)
        deduped.append(chunk)

    logger.debug("[ParentChild.Upsert] 完成 | chunks=%d → deduped=%d", len(result), len(deduped))
    return deduped


def _serialize_chunk(doc: Document, score: float) -> dict:
    """将 Document + score 序列化为可缓存的 dict。"""
    return {
        "page_content": doc.page_content,
        "metadata": doc.metadata,
        "score": score,
    }


def _deserialize_chunk(item: dict) -> tuple[Document, float]:
    """从 dict 反序列化为 (Document, score)。"""
    doc = Document(page_content=item["page_content"], metadata=item.get("metadata") or {})
    return doc, float(item["score"])


def hybrid_search(
    query: str,
    user_id: str = "",
    doc_type: str | None = None,
    file_id: str | None = None,
    dense_top_k: int | None = None,
    bm25_top_k: int | None = None,
    rerank_top_n: int | None = None,
    score_threshold: float = 0.0,
) -> list[tuple[Document, float]]:
    """混合检索入口：向量 + BM25 → RRF 融合 → Re-rank → 返回。"""

    import time
    total_start = time.perf_counter()

    logger.info("[hybrid_search] 检索开始 | doc_type=%s", doc_type)

    # ── Step 0: 缓存查找 ─────────────────────────────────────────
    final_n = rerank_top_n or settings.chat_retrieval_top_k
    cache = get_retrieval_cache()
    rewrite_strat = settings.query_rewrite_strategy
    strategy_key = f"rerank_{final_n}_rewrite_{rewrite_strat}"
    cached = cache.get(query, user_id, doc_type, file_id, strategy_key)
    if cached is not None:
        ms = (time.perf_counter() - total_start) * 1000
        logger.info("[hybrid_search] [CACHE] 命中 | count=%d | 耗时=%.0fms", len(cached), ms)
        return [_deserialize_chunk(item) for item in cached]

    dense_k = dense_top_k or settings.hybrid_dense_top_k
    bm25_k = bm25_top_k or settings.hybrid_bm25_top_k

    # 构建过滤条件
    filters: dict[str, Any] = {}
    if user_id:
        filters["user_id"] = user_id
    if doc_type:
        filters["doc_type"] = doc_type
    if file_id:
        filters["file_id"] = file_id

    # ── Step 1: 向量检索 ─────────────────────────────────────────
    vec_start = time.perf_counter()
    from app.knowledge_base.vector_store import get_vector_store
    store = get_vector_store()

    vector_chunks: list[RetrievedChunk] = []
    try:
        raw_results = store.retrieve_chunks(
            query=query,
            user_id=user_id,
            top_k=dense_k,
            score_threshold=score_threshold,
            doc_type=doc_type,
            file_id=file_id,
        )
        # 法律文档：只保留 child chunks
        if doc_type == "law":
            raw_results = [
                (doc, score) for doc, score in raw_results
                if doc.metadata.get("chunk_role") != "parent"
            ]
        vector_chunks = [
            RetrievedChunk(document=doc, vector_score=float(score))
            for doc, score in raw_results
        ]
    except Exception as e:
        logger.error("[hybrid_search] [STEP-1] 向量检索异常: %s", e)

    vec_ms = (time.perf_counter() - vec_start) * 1000
    if vector_chunks:
        logger.debug("[hybrid_search] 向量检索 | count=%d | 耗时=%.0fms", len(vector_chunks), vec_ms)

    # ── Step 2: BM25 ────────────────────────────────────────────
    bm25_start = time.perf_counter()
    bm25_chunks: list[RetrievedChunk] = []
    try:
        if settings.hybrid_search_enabled and settings.hybrid_bm25_enabled:
            bm25_retriever = get_bm25_retriever()
            bm25_results = bm25_retriever.search(
                query=query,
                top_k=bm25_k,
                filters=filters if filters else None,
            )
            # 法律文档：只保留 child chunks
            if doc_type == "law":
                bm25_results = [
                    c for c in bm25_results
                    if c.document.metadata.get("chunk_role") != "parent"
                ]
            bm25_chunks = bm25_results
    except Exception as e:
        logger.error("[hybrid_search] [STEP-2] BM25异常: %s", e)

    bm25_ms = (time.perf_counter() - bm25_start) * 1000
    if bm25_chunks:
        logger.debug("[hybrid_search] BM25检索 | count=%d | 耗时=%.0fms", len(bm25_chunks), bm25_ms)

    # ── Step 3: RRF 融合 ─────────────────────────────────────────
    rrf_start = time.perf_counter()
    if not settings.hybrid_search_enabled:
        fused_chunks = vector_chunks[:settings.hybrid_rrf_top_k]
    elif not vector_chunks and not bm25_chunks:
        logger.warning("[hybrid_search] 两路检索均为空")
        return []
    elif vector_chunks and bm25_chunks:
        fused_chunks = rrf_fuse(vector_chunks, bm25_chunks, k=60, top_k=settings.hybrid_rrf_top_k)
    elif vector_chunks:
        fused_chunks = vector_chunks[:settings.hybrid_rrf_top_k]
    else:
        fused_chunks = bm25_chunks[:settings.hybrid_rrf_top_k]

    rrf_ms = (time.perf_counter() - rrf_start) * 1000
    logger.debug("[hybrid_search] RRF融合 | candidates=%d | 耗时=%.0fms", len(fused_chunks), rrf_ms)

    # ── Step 4: Re-ranking ──────────────────────────────────────
    rerank_start = time.perf_counter()
    if settings.rerank_enabled and len(fused_chunks) > 1:
        reranker = get_reranker()
        final_chunks = reranker.rerank(
            query=query,
            candidates=fused_chunks,
            top_n=final_n,
        )
    else:
        final_chunks = fused_chunks[:final_n]

    rerank_ms = (time.perf_counter() - rerank_start) * 1000
    logger.debug("[hybrid_search] Re-ranking | count=%d | 耗时=%.0fms", len(final_chunks), rerank_ms)

    # ── Step 4.5: Parent-Child Upsert（法律文档）────────────────
    pc_start = time.perf_counter()
    if doc_type == "law":
        final_chunks = _parent_child_upsert(final_chunks, store)
    pc_ms = (time.perf_counter() - pc_start) * 1000

    results: list[tuple[Document, float]] = [
        (chunk.document, chunk.rerank_score or chunk.rrf_score or 0.0)
        for chunk in final_chunks
    ]

    # ── Step 5: 写入缓存 ─────────────────────────────────────────
    if results:
        write_key = f"rerank_{final_n}_rewrite_{settings.query_rewrite_strategy}"
        serialized = [_serialize_chunk(doc, score) for doc, score in results]
        cache.set(query, user_id, doc_type, file_id, write_key, serialized)

    total_ms = (time.perf_counter() - total_start) * 1000
    logger.info("[hybrid_search] 完成 | count=%d | 耗时=%.0fms", len(results), total_ms)
    return results
