"""封装知识库 Chroma 向量库读写操作。"""

from __future__ import annotations

from pathlib import Path

from langchain_core.documents import Document
from langchain_chroma import Chroma

from app.config import settings
from app.knowledge_base.embedding_model import create_embedding_model


class KnowledgeVectorStore:
    """负责知识库文件分块向量的删除和批量写入。"""

    def __init__(self) -> None:
        """初始化知识库入库流程使用的 Chroma collection。"""

        Path(settings.chroma_persist_directory).mkdir(parents=True, exist_ok=True)
        self._store = Chroma(
            collection_name=settings.chroma_collection_name,
            embedding_function=create_embedding_model(),
            persist_directory=settings.chroma_persist_directory,
            tenant="default_tenant",
            database="default_database",
        )
        self._embedding_batch_size = settings.embedding_batch_size

    def delete_file_chunks(self, file_id: str) -> None:
        """在重新索引前，先清理该知识库文件已有的所有向量。"""

        self._store.delete(where={"file_id": file_id})

    def add_chunks(
        self,
        documents: list[Document],
        ids: list[str],
    ) -> None:
        """将知识库文本分块及其元数据批量写入向量库。"""

        if not documents:
            return

        # 嵌入请求按批次提交，避免单次写入过大导致超时或内存抖动。
        for start in range(0, len(documents), self._embedding_batch_size):
            end = start + self._embedding_batch_size
            self._store.add_documents(
                documents=documents[start:end],
                ids=ids[start:end],
            )

    def count_chunks(self) -> int:
        """返回知识库中的分块总数。"""

        return self._store._collection.count()

    def get_all_chunks(self) -> list[Document]:
        """返回知识库中的全量 chunks，用于 BM25 索引构建。"""

        result = self._store.get(include=["documents", "metadatas"])
        docs: list[Document] = []
        result_docs = result.documents if hasattr(result, "documents") else (result.get("documents") or [])
        result_metas = result.metadatas if hasattr(result, "metadatas") else (result.get("metadatas") or [])
        for i, text in enumerate(result_docs):
            meta = result_metas[i] if result_metas else {}
            docs.append(Document(page_content=text, metadata=meta))
        return docs

    def retrieve_chunks(
        self,
        query: str,
        user_id: str = "",
        top_k: int = 5,
        score_threshold: float = 0.35,
        doc_type: str | None = None,
        file_id: str | None = None,
    ) -> list[tuple[Document, float]]:
        """检索最相关的知识库分块，支持按 doc_type、user_id、file_id 过滤。"""

        where_filter = None
        conditions = []

        if doc_type:
            conditions.append({"doc_type": doc_type})
        if user_id:
            conditions.append({"user_id": user_id})
        if file_id:
            conditions.append({"file_id": file_id})

        if len(conditions) == 1:
            where_filter = conditions[0]
        elif len(conditions) > 1:
            where_filter = {"$and": conditions}

        kwargs: dict = {
            "query": query,
            "k": top_k,
            "score_threshold": score_threshold,
        }
        if where_filter:
            kwargs["filter"] = where_filter

        try:
            return self._store.similarity_search_with_relevance_scores(**kwargs)
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.warning("向量检索失败，降级返回空结果: %s", e)
            return []

    def get_documents_by_ids(
        self,
        ids: list[str],
    ) -> dict[str, Document]:
        """根据向量 ID 批量拉取文档，用于 Parent-Child 检索中获取 parent 全文。"""
        if not ids:
            return {}
        try:
            result = self._store.get(ids=ids, include=["documents", "metadatas"])
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.warning("批量获取文档失败，降级返回空: %s", e)
            return {}
        docs: dict[str, Document] = {}
        result_ids = result.ids if hasattr(result, "ids") else (result.get("ids") or [])
        result_docs = result.documents if hasattr(result, "documents") else (result.get("documents") or [])
        result_metas = result.metadatas if hasattr(result, "metadatas") else (result.get("metadatas") or [])
        for i, doc_id in enumerate(result_ids):
            text = result_docs[i] if result_docs else ""
            meta = result_metas[i] if result_metas else {}
            docs[str(doc_id)] = Document(id=str(doc_id), page_content=text, metadata=meta)
        return docs


_instance: KnowledgeVectorStore | None = None


def get_vector_store() -> KnowledgeVectorStore:
    """返回全局共享的 KnowledgeVectorStore 单例，避免重复加载 embedding 模型。"""

    global _instance
    if _instance is None:
        _instance = KnowledgeVectorStore()
    return _instance
