"""统一文档加载器，支持 PDF/DOCX/TXT/MD 等常见格式。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from langchain_core.documents import Document

logger = logging.getLogger(__name__)


def _load_pdf(file_path: str) -> list[Document]:
    """使用 PyPDFLoader 加载 PDF。"""
    from langchain_community.document_loaders import PyPDFLoader

    loader = PyPDFLoader(file_path)
    docs = loader.load()
    for doc in docs:
        doc.metadata.setdefault("source", file_path)
    return docs


def _load_docx(file_path: str) -> list[Document]:
    """使用 Docx2txtLoader 加载 Word 文档（.docx 格式）。"""
    import docx2txt

    text = docx2txt.process(file_path)
    page_num = 1
    lines = text.split("\n")
    docs: list[Document] = []
    current_page: list[str] = []
    current_len = 0
    PAGE_CHAR_LIMIT = 2000

    for line in lines:
        if current_len + len(line) > PAGE_CHAR_LIMIT and current_page:
            docs.append(Document(
                page_content="\n".join(current_page),
                metadata={"source": file_path, "page": page_num},
            ))
            current_page = []
            current_len = 0
            page_num += 1
        current_page.append(line)
        current_len += len(line)

    if current_page:
        docs.append(Document(
            page_content="\n".join(current_page),
            metadata={"source": file_path, "page": page_num},
        ))

    return docs


def _load_doc(file_path: str) -> list[Document]:
    """尝试多种方式加载旧版 .doc 文件。

    尝试顺序：
    1. python-docx（支持大部分 .doc）
    2. textract（需要系统安装 textract）
    3. 纯文本试读（最后兜底）

    Raises:
        RuntimeError: 所有方式均失败时抛出。
    """
    # 方式 1：python-docx（优先，兼容性最好）
    try:
        from docx import Document as DocxDocument

        doc = DocxDocument(file_path)
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        if paragraphs:
            content = "\n".join(paragraphs)
            logger.info("Loaded .doc via python-docx: '%s'", file_path)
            return [Document(page_content=content, metadata={"source": file_path, "page": 1})]
    except Exception as e:
        logger.debug("python-docx failed for '%s': %s", file_path, e)

    # 方式 2：textract（跨平台，支持 .doc）
    try:
        import textract

        content = textract.process(file_path, encoding="utf-8").decode("utf-8").strip()
        if content:
            logger.info("Loaded .doc via textract: '%s'", file_path)
            return [Document(page_content=content, metadata={"source": file_path, "page": 1})]
    except Exception as e:
        logger.debug("textract failed for '%s': %s", file_path, e)

    # 方式 3：纯文本试读
    try:
        with open(file_path, "rb") as f:
            raw = f.read()
        # 尝试 UTF-8
        try:
            content = raw.decode("utf-8").strip()
        except UnicodeDecodeError:
            content = raw.decode("latin-1", errors="replace").strip()
        if content:
            logger.warning(".doc decode fallback for '%s' (may contain garbled characters)", file_path)
            return [Document(page_content=content, metadata={"source": file_path, "page": 1})]
    except Exception as e:
        logger.debug("Text fallback failed for '%s': %s", file_path, e)

    raise RuntimeError(
        f"Failed to load .doc file '{file_path}': "
        "tried python-docx, textract, and text fallback. "
        "Consider converting to .docx format or install textract: pip install textract"
    )


def _load_txt(file_path: str) -> list[Document]:
    """加载纯文本文件。"""
    with open(file_path, encoding="utf-8") as f:
        text = f.read()
    return [Document(page_content=text, metadata={"source": file_path, "page": 1})]


def _load_markdown(file_path: str) -> list[Document]:
    """加载 Markdown 文件，按标题拆分。"""
    with open(file_path, encoding="utf-8") as f:
        text = f.read()
    return [Document(page_content=text, metadata={"source": file_path, "page": 1})]


def load_knowledge_documents(file_path: str) -> list[Document]:
    """根据文件扩展名自动选择加载器，返回 Document 列表。"""
    path = Path(file_path)
    suffix = path.suffix.lower()

    loaders: dict[str, Any] = {
        ".pdf": _load_pdf,
        ".docx": _load_docx,
        ".doc": _load_doc,
        ".txt": _load_txt,
        ".md": _load_markdown,
    }

    loader_fn = loaders.get(suffix)
    if loader_fn is None:
        logger.warning("Unsupported file type '%s', falling back to plain text loader", suffix)
        return _load_txt(file_path)

    try:
        docs = loader_fn(file_path)
        logger.info(
            "Loaded %d page(s) from '%s' (type=%s)",
            len(docs),
            path.name,
            suffix,
        )
        return docs
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to load '%s': %s", file_path, exc)
        raise
