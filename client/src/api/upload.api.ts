/*
 * 知识库上传相关 API —— 包含入库事件 SSE 流类型定义
 */

export type TaskStatus = "queued" | "running" | "success" | "failed" | "cancelled";

export type FileParseStatus = "pending" | "processing" | "indexed" | "failed";

export interface IngestionTask {
  taskId: string;
  status: TaskStatus;
  progress?: number;
  chunkCount?: number;
  errorMessage?: string;
}

export interface IngestionFile {
  id: string;
  fileName: string;
  parseStatus: FileParseStatus;
  pageCount?: number;
  chunkCount?: number;
}

export interface KnowledgeChunk {
  id: string;
  chunkIndex: number;
  contentPreview: string;
  articleNumber?: string;
  chapter?: string;
  section?: string;
  pageNumber?: number;
}

export interface PaginationMeta {
  page: number;
  pageSize: number;
  totalPages: number;
  totalItems: number;
}

export interface KnowledgeFileDetail {
  id: string;
  fileName: string;
  parseStatus: FileParseStatus;
  pageCount?: number;
  chunkCount: number;
  uploadedAt: string;
  indexedAt?: string;
  chunks: KnowledgeChunk[];
  pagination: PaginationMeta;
}

export interface IngestionStreamEvent {
  type: string;
  file?: IngestionFile;
  task?: IngestionTask;
}

/* ─── 配置（避免循环依赖，不用 import from uploadConfig） ── */

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const _importMeta = import.meta as any;
const API_BASE_URL =
  (_importMeta?.env?.VITE_API_BASE_URL)
    ? _importMeta.env.VITE_API_BASE_URL
    : "http://localhost:3001/v1";

/* ─── 合同文件列表 ──────────────────────────────────────────── */

export interface KnowledgeFileInfo {
  id: string;
  fileName: string;
  parseStatus: FileParseStatus;
  pageCount?: number;
  chunkCount?: number;
  uploadedAt?: string;
  fileSizeBytes?: number;
}

export async function getKnowledgeFiles(
  userId: string,
  options: { docType?: string; limit?: number; page?: number } = {},
): Promise<{ items: KnowledgeFileInfo[]; total?: number }> {
  const params = new URLSearchParams({
    user_id: userId,
    doc_type: options.docType ?? "contract",
    filter: "all",
    page: String(options.page ?? 1),
    page_size: String(options.limit ?? 100),
  });
  const res = await fetch(`${API_BASE_URL}/knowledge/files?${params}`);
  if (!res.ok) {
    throw new Error(`获取合同列表失败: ${res.status}`);
  }
  const data = await res.json();
  const items: KnowledgeFileInfo[] = Array.isArray(data.files)
    ? data.files
    : Array.isArray(data.rows)
      ? data.rows
      : Array.isArray(data.items) ? data.items : [];
  return { items, total: Number(data.total ?? items.length) };
}

/* ─── 搜索 ─────────────────────────────────────────────────── */

export interface SearchResult {
  fileId?: string;
  fileName?: string;
  lawName?: string;
  articleNumber?: string;
  chapter?: string;
  snippet: string;
  score: number;
}

export async function searchKnowledgeBase(
  query: string,
  limit: number,
  userId: string,
): Promise<{ results: SearchResult[]; isEmpty?: boolean }> {
  const params = new URLSearchParams({
    q: query,
    limit: String(limit),
    user_id: userId,
  });
  const res = await fetch(`${API_BASE_URL}/knowledge/search?${params}`);
  if (!res.ok) {
    return { results: [], isEmpty: true };
  }
  const data = await res.json();
  return {
    results: Array.isArray(data.results) ? data.results : Array.isArray(data.hits) ? data.hits : [],
    isEmpty: data.isEmpty ?? false,
  };
}

/* ─── SSE 事件源 ────────────────────────────────────────────── */

export function createKnowledgeBaseEventSource(userId: string): EventSource {
  const url = `${API_BASE_URL}/ingestion/events?user_id=${encodeURIComponent(userId)}`;
  return new EventSource(url);
}
