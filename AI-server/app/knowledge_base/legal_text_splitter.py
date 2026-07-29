"""法律文档专用切块器和通用结构化切块器。"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Protocol

from langchain_core.documents import Document

logger = logging.getLogger(__name__)


# ─── 通用结构化文档切分器 ────────────────────────────────────────────────

# 标题正则（markdown 风格 + 纯数字编号）
_HEADING_RE = re.compile(
    r"^(#{1,6}\s+.+|"        # markdown 标题 # ## ###
    r"^\d+(?:\.\d+)*\s+.+|"  # 数字编号 1. 1.1 1.1.1
    r"^[A-Z][^.!?。！？]{0,40}$)"  # 全大写独立行（常见于合同章节名）
    , re.MULTILINE
)
_LIST_ITEM_RE = re.compile(r"^[\-*\u2022\u00b7]\s+|^\d+\.\s+", re.MULTILINE)


class _TextSplitter(Protocol):
    """切分协议，供结构化切分器内部使用。"""

    def split(self, text: str) -> list[str]:
        ...


class _ParagraphSplitter(_TextSplitter):
    def __init__(self, min_para_len: int = 20) -> None:
        self._min_len = min_para_len

    def split(self, text: str) -> list[str]:
        paras = re.split(r"\n{2,}", text)
        return [p.strip() for p in paras if len(p.strip()) >= self._min_len]


class _SentenceSplitter(_TextSplitter):
    def split(self, text: str) -> list[str]:
        # 中文优先按句号/问号/感叹号切分，英文按 .?! 切分
        parts = re.split(r"(?<=[。！？.?!])\s*", text)
        return [s.strip() for s in parts if s.strip()]


def split_structured_documents(
    documents: list[Document],
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[Document]:
    """结构感知切分：优先按标题/段落边界切分，尽量保留语义结构。

    适用：合同、报告、说明书、协议等非法律结构化文档。
    策略：
    1. 按标题分割成若干 section
    2. 每个 section 内部按段落/句子递归切块
    3. 相邻短 section 合并
    4. 超长 section 内部贪心合并
    """

    if not documents:
        return []

    # 拼接所有文档
    full_text = "\n".join(doc.page_content for doc in documents)

    # 步骤1：按标题切分成 sections
    sections: list[dict] = []  # {title, text, page}
    current_title = ""
    current_lines: list[str] = []
    current_page: int | None = None

    def _flush_section() -> None:
        nonlocal current_title, current_lines, current_page
        if current_lines:
            sections.append({
                "title": current_title or "正文",
                "text": "\n".join(current_lines).strip(),
                "page": current_page,
            })
            current_lines = []
            current_title = ""

    for line in full_text.splitlines():
        stripped = line.strip()
        if not stripped:
            current_lines.append(line)
            continue
        if _HEADING_RE.match(stripped):
            _flush_section()
            current_title = stripped
        else:
            if not current_title and not current_lines:
                # 第一个无标题段落，尝试当标题
                if len(stripped) < 80 and not stripped.endswith(("。", ".", "，", ",")):
                    current_title = stripped
                    continue
            current_lines.append(line)

    _flush_section()

    # 步骤2：按 section 粒度生成 chunks
    para_splitter = _ParagraphSplitter()
    sent_splitter = _SentenceSplitter()
    chunks: list[Document] = []

    for sec in sections:
        sec_text = sec["text"]
        sec_title = sec["title"]
        sec_page = sec["page"]

        # 短 section（< chunk_size * 0.8）：直接保留，与下一 section 合并判断
        if len(sec_text) <= int(chunk_size * 0.8):
            chunks.append(Document(
                page_content=sec_text,
                metadata={"section_title": sec_title, "page_number": sec_page},
            ))
            continue

        # 长 section：内部按段落/句子切块，再贪心合并
        units: list[str] = []

        # 先用段落切分
        paras = para_splitter.split(sec_text)
        if len("".join(paras)) > chunk_size and any(len(p) < 50 for p in paras):
            # 段落太碎，用句子切分
            text_to_split = sec_text
            units = sent_splitter.split(text_to_split)
        else:
            units = paras

        # 贪心合并到 ~chunk_size
        current = ""
        for unit in units:
            if len(current) + len(unit) + 1 <= chunk_size:
                current = (current + "\n" + unit).strip()
            else:
                if current:
                    chunks.append(Document(
                        page_content=current,
                        metadata={"section_title": sec_title, "page_number": sec_page},
                    ))
                # overlap
                if chunk_overlap > 0 and len(current) > chunk_overlap:
                    current = current[-chunk_overlap:] + "\n" + unit
                else:
                    current = unit

        if current.strip():
            chunks.append(Document(
                page_content=current.strip(),
                metadata={"section_title": sec_title, "page_number": sec_page},
            ))

    logger.info("Structured split: %d sections → %d chunks", len(sections), len(chunks))
    return chunks




# ─── 层级正则 ────────────────────────────────────────────────────────────
#  条（第X条）
_ARTICLE_RE = re.compile(r"第[一二三四五六七八九十百千零\d]+条")
#  款（条后的自然段，无编号但有缩进或括号）
_ITEM_RE = re.compile(r"^（[一二三四五六七八九十]+）", re.MULTILINE)
#  项（带括号的编号段落）
_SUBITEM_RE = re.compile(r"^\d+\.", re.MULTILINE)
#  章
_CHAPTER_RE = re.compile(r"^第[一二三四五六七八九十百千零\d]+章", re.MULTILINE)
#  节
_SECTION_RE = re.compile(r"^第[一二三四五六七八九十百千零\d]+节", re.MULTILINE)

# 法律名称提取：匹配"中华人民共和国XXX法"或开头的法律标题行
_LAW_NAME_RE = re.compile(r"(?:中华人民共和国)?[一-鿿]{2,}(?:法|条例|规定|办法|准则|通则|解释)")


def extract_law_name(documents: list[Document], filename: str = "") -> str:
    """从文档首页或文件名中提取法律名称。"""

    first_page = documents[0].page_content if documents else ""
    for line in first_page.split("\n")[:10]:
        line = line.strip()
        match = _LAW_NAME_RE.search(line)
        if match:
            return match.group(0)

    if filename:
        name_match = _LAW_NAME_RE.search(filename)
        if name_match:
            return name_match.group(0)
        clean = re.sub(r"\.\w+$", "", filename).strip()
        if clean:
            return clean

    return "未知法律"


@dataclass
class _ArticleChunk:
    """单条法条的中间表示，支持条>款>项>目多级结构。"""

    article_number: str
    text: str
    chapter: str = ""
    section: str = ""
    items: list[str] = field(default_factory=list)  # 款列表（括号编号段落）
    sub_items: list[str] = field(default_factory=list)  # 项列表（数字编号段落）
    page_number: int | None = None

    def all_texts(self) -> list[str]:
        """返回条+款+项所有文本片段，供切分决策用。"""
        parts = [self.text]
        parts.extend(self.items)
        parts.extend(self.sub_items)
        return parts

    def rebuild_text(self) -> str:
        """将多级结构重组为完整条文文本。"""
        lines = [self.text]
        for item in self.items:
            lines.append(item)
        for sub in self.sub_items:
            lines.append(sub)
        return "\n".join(lines)



def split_legal_documents_parent_child(
    documents: list[Document],
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> tuple[list[Document], dict[str, Document]]:
    """将法律文档切分为 Parent-Child 双层 chunks。

    Args:
        documents: 原始文档页面
        chunk_size: 子块（款/项）最大 token 数
        chunk_overlap: 子块 overlap 字符数

    Returns:
        child_chunks: 所有 child chunks（作为向量库检索单元，携带 parent_id）
        parent_map: {parent_uuid: parent_document}，用于检索后替换全文
    """
    import uuid

    if not documents:
        return [], {}

    full_text = ""
    page_offsets: list[tuple[int, int]] = []

    for doc in documents:
        page_num = doc.metadata.get("page")
        page_num = int(page_num) if isinstance(page_num, int) else None
        page_offsets.append((len(full_text), page_num))
        full_text += doc.page_content + "\n"

    articles = _extract_articles(full_text, page_offsets)
    if not articles:
        logger.warning("Parent-child split: no articles found, falling back to flat")
        flat = split_structured_documents(documents, chunk_size, chunk_overlap)
        return flat, {}

    child_chunks: list[Document] = []
    parent_map: dict[str, Document] = {}

    for article in articles:
        article_text = article.rebuild_text()
        parent_uuid = str(uuid.uuid4())

        # 构建 parent metadata
        parent_meta = {
            "article_number": article.article_number,
            "chapter": article.chapter,
            "section": article.section,
            "page_number": article.page_number,
            "chunk_role": "parent",
        }

        parent_doc = Document(
            id=parent_uuid,
            page_content=article_text,
            metadata=dict(parent_meta),
        )
        parent_map[parent_uuid] = parent_doc

        # 每条法律条款 = 一个 child chunk，无论多长不再拆分款/项
        child_meta = dict(parent_meta)
        child_meta["chunk_role"] = "child"
        child_meta["parent_id"] = parent_uuid
        child_meta["child_index"] = 0
        child_chunks.append(Document(
            id=str(uuid.uuid4()),
            page_content=article_text,
            metadata=child_meta,
        ))

    logger.info(
        "Parent-child split: %d articles → %d parents, %d child chunks",
        len(articles), len(parent_map), len(child_chunks),
    )
    return child_chunks, parent_map


def _extract_articles(
    full_text: str,
    page_offsets: list[tuple[int, int]],
) -> list[_ArticleChunk]:
    """从全文中按"第X条"切分出所有法条，并提取款/项结构。"""

    articles: list[_ArticleChunk] = []

    # 章节/节上下文
    chapter_spans: list[tuple[int, str]] = [
        (m.start(), m.group(0).strip()) for m in _CHAPTER_RE.finditer(full_text)
    ]
    section_spans: list[tuple[int, str]] = [
        (m.start(), m.group(0).strip()) for m in _SECTION_RE.finditer(full_text)
    ]

    article_matches = list(_ARTICLE_RE.finditer(full_text))
    if not article_matches:
        return articles

    def _find_context(pos: int) -> tuple[str, str]:
        ch, sec = "", ""
        for start, name in chapter_spans:
            if start < pos:
                ch = name
            else:
                break
        for start, name in section_spans:
            if start < pos:
                sec = name
            else:
                break
        return ch, sec

    def _find_page(pos: int) -> int | None:
        page = None
        for offset, pnum in page_offsets:
            if offset <= pos:
                page = pnum
            else:
                break
        return page

    for i, match in enumerate(article_matches):
        art_start = match.start()
        art_end = article_matches[i + 1].start() if i + 1 < len(article_matches) else len(full_text)

        # 找到条文标题行结束位置（条文编号到正文之间的换行）
        art_header_end = full_text.find("\n", art_start + len(match.group(0)))
        if art_header_end == -1 or art_header_end > art_end:
            art_header_end = art_start + len(match.group(0))
        else:
            art_header_end += 1  # include newline

        # 条文正文（不含标题行），提取款/项后从正文中移除以避免重复
        body_text = full_text[art_header_end:art_end]
        chapter, section = _find_context(art_start)
        page_num = _find_page(art_start)

        # 提取款（（一）（二）...）
        items: list[str] = []
        for m in _ITEM_RE.finditer(body_text):
            end = body_text.find("\n", m.end())
            items.append(body_text[m.start():end if end != -1 else len(body_text)].strip())

        # 提取项（1. 2. ...）
        sub_items: list[str] = []
        for m in _SUBITEM_RE.finditer(body_text):
            end = body_text.find("\n", m.end())
            sub_items.append(body_text[m.start():end if end != -1 else len(body_text)].strip())

        # 从正文中移除已提取的款/项，保持 article.text 不含款/项内容
        # 从后往前删除，避免位置偏移
        cleaned_body = body_text
        for m in reversed(list(_ITEM_RE.finditer(body_text))):
            cleaned_body = cleaned_body[:m.start()] + cleaned_body[m.end():]
        for m in reversed(list(_SUBITEM_RE.finditer(body_text))):
            cleaned_body = cleaned_body[:m.start()] + cleaned_body[m.end():]
        body_text_clean = "\n".join(line.strip() for line in cleaned_body.splitlines() if line.strip())

        articles.append(_ArticleChunk(
            article_number=match.group(0).strip(),
            text=body_text_clean,
            chapter=chapter,
            section=section,
            items=items,
            sub_items=sub_items,
            page_number=page_num,
        ))

    logger.info("Extracted %d articles from legal document", len(articles))
    return articles

