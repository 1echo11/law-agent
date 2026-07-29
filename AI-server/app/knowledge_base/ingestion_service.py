"""实现知识库文件的解析、切块、向量化和状态回调流程。"""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from pathlib import Path

from langchain_core.documents import Document

from app.config import settings
from app.knowledge_base.document_loader import load_knowledge_documents
from app.knowledge_base.ingestion_callback_client import KnowledgeIngestionCallbackClient
from app.knowledge_base.legal_text_splitter import (
    extract_law_name,
    split_legal_documents_parent_child,
    split_structured_documents,
)
from app.knowledge_base.schemas import IngestionCallbackPayload, IngestionChunkSyncPayload, IngestionJob
from app.knowledge_base.vector_store import KnowledgeVectorStore, get_vector_store

logger = logging.getLogger(__name__)


_whitespace_re = re.compile(r"\s+")


def _normalize_text(value: str) -> str:
    """压缩连续空白字符，生成更紧凑的文本预览。"""

    return _whitespace_re.sub(" ", value).strip()


def _build_preview(value: str, limit: int = 240) -> str:
    """为 Node 侧元数据生成简短的分块摘要。"""

    normalized = _normalize_text(value)
    return normalized[:limit] if normalized else "(empty chunk)"


async def process_knowledge_ingestion_job(job: IngestionJob) -> None:
    """执行单个知识库文件的完整入库流程。"""

    callback_client = KnowledgeIngestionCallbackClient()
    knowledge_vector_store = get_vector_store()

    try:
        # 先通知上游任务已经开始执行，便于前端尽快进入处理中状态。
        await callback_client.send_status(
            IngestionCallbackPayload(
                taskId=job.taskId,
                fileId=job.fileId,
                status="running",
                progress=5,
            )
        )

        file_path = Path(job.absoluteFilePath)
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        # 文件存在后再推进进度，避免上游误以为解析已经开始。
        await callback_client.send_status(
            IngestionCallbackPayload(
                taskId=job.taskId,
                fileId=job.fileId,
                status="running",
                progress=15,
            )
        )

        documents = load_knowledge_documents(str(file_path))

        # 根据入库时指定的 docType 选择切分策略
        law_name: str | None = None
        split_documents: list[Document] | None = None
        parent_map: dict = {}

        if job.docType == "law":
            # 法律文档：使用 Parent-Child 双层切分
            child_docs, parent_map = split_legal_documents_parent_child(
                documents,
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
            )
            if child_docs:
                split_documents = child_docs
                law_name = extract_law_name(documents, job.fileName)

        if split_documents is None:
            split_documents = split_structured_documents(
                documents,
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
            )

        # 先上报预计分块数，让 Node 侧可以同步更新任务统计信息。
        await callback_client.send_status(
            IngestionCallbackPayload(
                taskId=job.taskId,
                fileId=job.fileId,
                status="running",
                progress=45,
                chunkCount=len(split_documents),
            )
        )

        knowledge_vector_store.delete_file_chunks(job.fileId)

        chunk_documents: list[Document] = []
        ids: list[str] = []
        chunk_payloads = []
        # 记录 child chunks 用于后续 Node 侧同步
        child_count = 0

        for chunk_index, document in enumerate(split_documents):
            text = document.page_content.strip()
            if not text:
                continue

            # 优先使用切分函数生成的 ID，否则生成新的
            vector_id = document.id or str(uuid.uuid4())
            chunk_hash = hashlib.md5(text.encode("utf-8")).hexdigest()
            page_number = document.metadata.get("page_number")
            page_number = int(page_number) if isinstance(page_number, int) else None
            preview = _build_preview(text)

            ids.append(vector_id)

            # 基础 metadata
            chunk_metadata: dict = {
                "user_id": job.userId,
                "file_id": job.fileId,
                "task_id": job.taskId,
                "chunk_index": chunk_index,
                "page_number": page_number,
                "file_name": job.fileName,
                "content_md5": job.contentMd5,
                "doc_type": job.docType or "law",
            }

            # 法律文档追加法律元数据
            if law_name:
                chunk_metadata["law_name"] = law_name
                chunk_metadata["article_number"] = document.metadata.get("article_number", "")
                chunk_metadata["chapter"] = document.metadata.get("chapter", "")
                chunk_metadata["section"] = document.metadata.get("section", "")
                chunk_metadata["chunk_role"] = document.metadata.get("chunk_role", "flat")
                chunk_metadata["parent_id"] = document.metadata.get("parent_id", "")
                chunk_metadata["child_index"] = document.metadata.get("child_index", 0)

            chunk_documents.append(
                Document(
                    id=vector_id,
                    page_content=text,
                    metadata=chunk_metadata,
                )
            )
            chunk_payloads.append({
                "chunkIndex": chunk_index,
                "vectorId": vector_id,
                "chunkHash": chunk_hash,
                "contentPreview": preview,
                "pageNumber": page_number,
                "chunkRole": chunk_metadata.get("chunk_role", "flat"),
                "parentId": chunk_metadata.get("parent_id") or None,
            })

            # 只统计 child chunks（用于回调进度）
            if chunk_metadata.get("chunk_role") == "child":
                child_count += 1

        # 向量写入前再次推进进度，区分“已切块”和“已落库”两个阶段。
        await callback_client.send_status(
            IngestionCallbackPayload(
                taskId=job.taskId,
                fileId=job.fileId,
                status="running",
                progress=70,
                chunkCount=len(split_documents),
            )
        )

        # 收集所有待入库的 documents（法律库：child + parent；合同库：flat）
        all_documents = list(chunk_documents)
        all_ids = list(ids)

        if law_name and parent_map:
            # 法律文档：将 parent chunks 也入库（用于检索后替换为完整条文）
            for parent_uuid, parent_doc in parent_map.items():
                parent_text = parent_doc.page_content.strip()
                if not parent_text:
                    continue
                parent_meta: dict = {
                    "user_id": job.userId,
                    "file_id": job.fileId,
                    "task_id": job.taskId,
                    "chunk_index": -1,
                    "page_number": parent_doc.metadata.get("page_number"),
                    "file_name": job.fileName,
                    "content_md5": hashlib.md5(parent_text.encode("utf-8")).hexdigest(),
                    "doc_type": job.docType or "law",
                    "law_name": law_name,
                    "article_number": parent_doc.metadata.get("article_number", ""),
                    "chapter": parent_doc.metadata.get("chapter", ""),
                    "section": parent_doc.metadata.get("section", ""),
                    "chunk_role": "parent",
                }
                all_documents.append(Document(
                    id=parent_uuid,
                    page_content=parent_text,
                    metadata=parent_meta,
                ))
                all_ids.append(parent_uuid)
                # parent chunks 不同步到 Node（Node 只管理 child chunks 的展示和引用）

        knowledge_vector_store.add_chunks(documents=all_documents, ids=all_ids)

        # 入库成功，使 BM25 pickle 失效，下次请求触发 lazy rebuild
        from app.chat.hybrid_search import BM25Retriever
        BM25Retriever.invalidate()

        # 向量落库成功后，再同步 Node 侧需要展示和检索的分块元信息。
        try:
            await callback_client.sync_chunks(
                IngestionChunkSyncPayload(
                    taskId=job.taskId,
                    fileId=job.fileId,
                    userId=job.userId,
                    collectionName=settings.chroma_collection_name,
                    parseVersion=job.parseVersion,
                    chunks=chunk_payloads,
                )
            )
        except Exception as sync_error:  # noqa: BLE001
            # 回调失败时回滚已写入的向量，避免数据不一致。
            logger.error("sync_chunks failed for file %s, rolling back vectors: %s", job.fileId, sync_error)
            knowledge_vector_store.delete_file_chunks(job.fileId)
            raise

        await callback_client.send_status(
            IngestionCallbackPayload(
                taskId=job.taskId,
                fileId=job.fileId,
                status="success",
                progress=100,
                chunkCount=len(chunk_payloads),
            )
        )
    except Exception as error:  # noqa: BLE001
        logger.error("Ingestion job failed for file %s: %s", job.fileId, error)
        # 任意阶段失败都统一回传失败状态，避免上游任务卡在 running。
        try:
            await callback_client.send_status(
                IngestionCallbackPayload(
                    taskId=job.taskId,
                    fileId=job.fileId,
                    status="failed",
                    progress=0,
                    errorMessage=str(error),
                )
            )
        except Exception:  # noqa: BLE001
            logger.error("Failed to send failure callback for file %s", job.fileId)
