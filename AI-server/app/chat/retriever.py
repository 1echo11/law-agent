"""封装聊天业务中的知识库检索与来源整理，支持法律+合同合并检索。

检索流程（Advanced RAG，四层优化）：
1. [Query层] Query Rewriting：HyDE / Decompose 改写原始问题
2. [检索层] 混合检索：向量检索（Dense）+ BM25 关键词检索（Sparse）→ RRF 融合
   （可通过 HYBRID_SEARCH_ENABLED 关闭，仅用向量检索）
3. [检索层] Re-ranking：用 Cross-Encoder 对候选集重排序
4. 去重 + 来源整理：合并法律库和用户合同库，去重后返回

各层均可通过环境变量独立开关：
- QUERY_REWRITE_ENABLED / QUERY_REWRITE_STRATEGY
- HYBRID_SEARCH_ENABLED / HYBRID_BM25_ENABLED
- RERANK_ENABLED / RERANK_MODEL / RERANK_TOP_N
"""

from __future__ import annotations

import logging

from langchain_core.documents import Document

from app.chat.hybrid_search import hybrid_search
from app.chat.query_rewriter import create_rewriter
from app.chat.schemas import ChatRequest, ChatSource
from app.config import settings

logger = logging.getLogger(__name__)


def _documents_to_sources(matches: list[tuple[Document, float]]) -> list[ChatSource]:
    """将检索结果转换为 ChatSource 列表。

    法律文档支持 Parent-Child Upsert：返回 parent 完整条文，
    child_text 记录具体命中的款/项片段供参考。
    """

    logger.debug(
        "[_documents_to_sources] 入参 matches=%d", len(matches),
    )
    sources: list[ChatSource] = []
    for document, score in matches:
        metadata = document.metadata or {}
        raw_page_number = metadata.get("page_number")
        raw_chunk_index = metadata.get("chunk_index")
        law_name = metadata.get("law_name")
        file_id = metadata.get("file_id")

        child_text = metadata.get("child_text")
        parent_text = document.page_content.strip().replace("\n", " ")

        if child_text and law_name:
            snippet = parent_text
        else:
            snippet = parent_text

        snippet_limit = 480 if law_name else 240

        src = ChatSource(
            fileId=str(file_id or "") or None,
            fileName=str(metadata.get("file_name") or "") or None,
            pageNumber=raw_page_number if isinstance(raw_page_number, int) else None,
            chunkIndex=raw_chunk_index if isinstance(raw_chunk_index, int) else None,
            snippet=snippet[:snippet_limit] if snippet else "(empty chunk)",
            lawName=str(law_name) if law_name else None,
            articleNumber=str(metadata.get("article_number")) if metadata.get("article_number") else None,
            chapter=str(metadata.get("chapter")) if metadata.get("chapter") else None,
        )
        sources.append(src)

        logger.debug(
            "[_documents_to_sources] source #%d | law=%s | article=%s | file_id=%s | score=%.4f | snippet='%s'",
            len(sources), law_name or "-",
            metadata.get("article_number", "-"),
            str(file_id or "")[:20],
            score,
            snippet[:40] if snippet else "(empty)",
        )

    logger.info("[_documents_to_sources] 转换完成 | matches=%d → sources=%d", len(matches), len(sources))
    return sources


def _deduplicate(sources: list[ChatSource]) -> list[ChatSource]:
    """按 (fileId, pageNumber, chunkIndex, snippet) 去重。"""

    deduped: list[ChatSource] = []
    seen: set[tuple[str | None, int | None, int | None, str]] = set()
    for source in sources:
        key = (source.fileId, source.pageNumber, source.chunkIndex, source.snippet)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(source)
    return deduped


def build_chat_sources(payload: ChatRequest) -> list[ChatSource]:
    """合并检索法律知识库（共享）和用户合同（私有），去重后返回。"""

    import time
    total_start = time.perf_counter()

    rewriter = create_rewriter()
    effective_query = payload.query
    rewritten_queries: list[str] = [payload.query]

    # ── Step 1: Query Rewriting ────────────────────────────────
    rewrite_strategy = "none"
    rewrite_ms = 0
    if rewriter is not None:
        rewrite_start = time.perf_counter()
        rewrite_result = rewriter.rewrite(payload.query)
        rewrite_ms = (time.perf_counter() - rewrite_start) * 1000
        rewritten_queries = rewrite_result.rewritten_queries
        effective_query = rewrite_result.primary_query
        rewrite_strategy = rewrite_result.strategy

        payload.metadata["query_rewrite"] = {
            "strategy": rewrite_strategy,
            "original_query": rewrite_result.original_query,
            "rewritten_queries": rewritten_queries,
        }

        logger.info("[build_chat_sources] Query改写 | 耗时=%.0fms | strategy=%s", rewrite_ms, rewrite_strategy)
    else:
        logger.info("[build_chat_sources] Query改写跳过")

    # ── Step 2: 检索 ─────────────────────────────────────────
    law_sources: list[ChatSource] = []
    contract_sources: list[ChatSource] = []

    retrieve_start = time.perf_counter()
    if rewrite_strategy == "hyde":
        _law, _contract = _hybrid_retrieve_for_query(
            effective_query, payload.userId, payload.contractFileId, mode=payload.mode,
        )
        law_sources.extend(_law)
        contract_sources.extend(_contract)

        # 降级回退：HyDE 改写后检索为空，用原始 query 再试一次
        if not law_sources and not contract_sources:
            logger.warning("[build_chat_sources] HyDE检索为空，降级原始query")
            _law2, _contract2 = _hybrid_retrieve_for_query(
                payload.query, payload.userId, payload.contractFileId, mode=payload.mode,
            )
            law_sources.extend(_law2)
            contract_sources.extend(_contract2)

    elif len(rewritten_queries) > 1:
        law_sources, contract_sources = _multi_query_retrieve(
            rewritten_queries,
            payload.userId,
            payload.contractFileId,
            mode=payload.mode,
        )

    else:
        _law, _contract = _hybrid_retrieve_for_query(
            payload.query, payload.userId, payload.contractFileId, mode=payload.mode,
        )
        law_sources.extend(_law)
        contract_sources.extend(_contract)

    retrieve_ms = (time.perf_counter() - retrieve_start) * 1000

    # ── Step 3: 去重 + 合并 ───────────────────────────────────
    deduped_law = _deduplicate(law_sources)
    deduped_contract = _deduplicate(contract_sources)

    total_ms = (time.perf_counter() - total_start) * 1000
    logger.info(
        "[build_chat_sources] 完成 | 改写=%.0fms | 检索=%.0fms | law=%d | contract=%d",
        rewrite_ms, retrieve_ms, len(deduped_law), len(deduped_contract),
    )

    all_sources = deduped_law + deduped_contract

    # 记录最终来源列表
    for i, src in enumerate(all_sources, 1):
        logger.debug(
            "[build_chat_sources] 来源#%d | law=%s | article=%s | snippet='%s'",
            i,
            src.lawName or "-",
            src.articleNumber or "-",
            (src.snippet or "")[:60],
        )

    if not all_sources:
        logger.warning("[build_chat_sources] 检索为空 | query='%s'", payload.query[:60])

    # 记录检索元数据
    payload.metadata["retrieval"] = {
        "hybrid_search": settings.hybrid_search_enabled,
        "bm25_enabled": settings.hybrid_bm25_enabled,
        "rerank_enabled": settings.rerank_enabled,
        "rerank_model": settings.rerank_model,
    }

    return all_sources


def _hybrid_retrieve_for_query(
    query: str,
    user_id: str,
    contract_file_id: str | None,
    mode: str = "normal",
) -> tuple[list[ChatSource], list[ChatSource]]:
    """对单个 query 执行混合检索 + 重排序，返回法律库和合同库结果。"""

    import logging, time
    _logger = logging.getLogger(__name__)
    start = time.perf_counter()

    law_sources: list[ChatSource] = []
    contract_sources: list[ChatSource] = []

    # ── 法律库检索（始终执行）────────────────────────────────────────
    if mode in ("normal", "professional"):
        law_matches = hybrid_search(
            query=query,
            doc_type="law",
            score_threshold=settings.chat_retrieval_score_threshold,
        )
        law_sources = _documents_to_sources(law_matches)

    # ── 合同库检索（仅当指定了 contractFileId 时执行）────────────────
    if contract_file_id:
        contract_matches = hybrid_search(
            query=query,
            user_id=user_id,
            doc_type="contract",
            file_id=contract_file_id,
            score_threshold=settings.chat_retrieval_score_threshold,
        )
        contract_sources = _documents_to_sources(contract_matches)

    ms = (time.perf_counter() - start) * 1000
    _logger.debug("[_hybrid_retrieve] 完成 | 耗时=%.0fms | law=%d | contract=%d", ms, len(law_sources), len(contract_sources))

    return law_sources, contract_sources


def _multi_query_retrieve(
    rewritten_queries: list[str],
    user_id: str,
    contract_file_id: str | None,
    mode: str = "normal",
) -> tuple[list[ChatSource], list[ChatSource]]:
    """Decompose 多 query 检索：用 RRF 融合跨 query 排名。

    检索范围：
    - 始终检索法律库（normal/professional）
    - 如果指定了 contractFileId，同时检索该合同作为上下文参考
    """

    import logging
    _logger = logging.getLogger(__name__)

    _logger.info(
        "[_multi_query] mode=%s | 子问题数=%d | user_id='%s' | file_id=%s",
        mode, len(rewritten_queries), user_id, contract_file_id,
    )

    all_law: list[tuple[Document, float, int]] = []
    all_contract: list[tuple[Document, float, int]] = []

    for rank, q in enumerate(rewritten_queries, start=1):
        _logger.info("[_multi_query] 子问题 #%d | query='%s'", rank, q[:60])

        # 法律库检索（始终执行）
        if mode in ("normal", "professional"):
            law_m = hybrid_search(
                query=q,
                doc_type="law",
                score_threshold=settings.chat_retrieval_score_threshold,
            )
            for doc, score in law_m:
                all_law.append((doc, score, rank))
            _logger.info("[_multi_query] 子问题 #%d 法律结果: %d 个", rank, len(law_m))

        # 合同库检索（仅当指定了 contractFileId 时）
        if contract_file_id:
            contract_m = hybrid_search(
                query=q,
                user_id=user_id,
                doc_type="contract",
                file_id=contract_file_id,
                score_threshold=settings.chat_retrieval_score_threshold,
            )
            for doc, score in contract_m:
                all_contract.append((doc, score, rank))
            _logger.info("[_multi_query] 子问题 #%d 合同结果: %d 个", rank, len(contract_m))

    # RRF 融合：k=60 平滑参数
    law_sources = _rrf_fuse_and_convert(all_law)
    contract_sources = _rrf_fuse_and_convert(all_contract)

    logger.info(
        "[_multi_query] RRF 融合完成 | 子问题数=%d → law:%d / contract:%d unique sources",
        len(rewritten_queries), len(law_sources), len(contract_sources),
    )
    return law_sources, contract_sources


def _rrf_fuse_and_convert(
    results: list[tuple[Document, float, int]],
) -> list[ChatSource]:
    """对同一库（法律或合同）的多 query 结果做 RRF 融合，转为 ChatSource。"""
    if not results:
        return []

    k = 60
    # {content_key: (doc, best_score, best_rank)}
    score_map: dict[str, tuple[Document, float, int]] = {}

    for doc, raw_score, query_rank in results:
        key = doc.page_content[:120]
        rrf_score = 1.0 / (k + query_rank)
        if key not in score_map:
            score_map[key] = (doc, rrf_score, query_rank)
        else:
            _, existing_rrf, existing_rank = score_map[key]
            score_map[key] = (doc, existing_rrf + rrf_score, min(existing_rank, query_rank))

    # 按 RRF 累计分数降序
    sorted_results = sorted(score_map.values(), key=lambda x: x[1], reverse=True)
    return [_doc_to_source(doc) for doc, _, _ in sorted_results]


def _doc_to_source(doc: Document) -> ChatSource:
    """将 Document 转为 ChatSource。"""
    metadata = doc.metadata or {}
    raw_page = metadata.get("page_number")
    raw_chunk = metadata.get("chunk_index")
    snippet = doc.page_content.strip().replace("\n", " ")
    is_law = bool(metadata.get("law_name"))
    snippet_limit = 480 if is_law else 240

    return ChatSource(
        fileId=str(metadata.get("file_id") or "") or None,
        fileName=str(metadata.get("file_name") or "") or None,
        pageNumber=raw_page if isinstance(raw_page, int) else None,
        chunkIndex=raw_chunk if isinstance(raw_chunk, int) else None,
        snippet=snippet[:snippet_limit] if snippet else "(empty chunk)",
        lawName=str(metadata.get("law_name")) if metadata.get("law_name") else None,
        articleNumber=str(metadata.get("article_number")) if metadata.get("article_number") else None,
        chapter=str(metadata.get("chapter")) if metadata.get("chapter") else None,
    )
