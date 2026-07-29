/*
 * 知识库上传与文件管理服务层——封装与 Node backend 的 HTTP 交互
 */

import { uploadConfig } from "./uploadConfig";

/* ─── 用户身份 ─────────────────────────────────────────────── */

export function getOrCreateUserId(): string {
  let uid = localStorage.getItem("user_id");
  if (!uid) {
    uid = crypto.randomUUID();
    localStorage.setItem("user_id", uid);
  }
  return uid;
}

/* ─── 类型定义 ─────────────────────────────────────────────── */

export type KnowledgeBaseFilter = "all" | "pending" | "processing" | "failed" | "indexed";

export type UploadLibraryRowStatus = "待入库" | "处理中" | "已入库" | "失败";
export type StatusTone = "success" | "warning" | "error";

export interface UploadLibraryRow {
  id: string;
  name: string;
  size: string;
  added: string;
  status: UploadLibraryRowStatus;
  statusTone: StatusTone;
  rawStatus: "pending" | "processing" | "indexed" | "failed";
  icon: string;
  canDispatch: boolean;
  canOffload: boolean;
  canDelete: boolean;
}

export interface PaginationMeta {
  page: number;
  pageSize: number;
  totalPages: number;
  totalItems: number;
}

export interface KnowledgeBaseRowsResponse {
  rows: UploadLibraryRow[];
  pagination: PaginationMeta;
}

export type FileParseStatus = "pending" | "processing" | "indexed" | "failed";

export interface KnowledgeChunk {
  id: string;
  chunkIndex: number;
  contentPreview: string;
  articleNumber?: string;
  chapter?: string;
  section?: string;
  pageNumber?: number;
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

/* ─── 工具函数 ─────────────────────────────────────────────── */

function apiBaseUrl() {
  return uploadConfig.apiBaseUrl;
}

function fileIcon(name: string): string {
  const lower = name.toLowerCase();
  if (lower.endsWith(".pdf")) return "picture_as_pdf";
  if (lower.endsWith(".docx") || lower.endsWith(".doc")) return "description";
  if (lower.endsWith(".txt")) return "article";
  return "insert_drive_file";
}

function parseRowStatus(raw: string): { status: UploadLibraryRowStatus; tone: StatusTone } {
  switch (raw) {
    case "indexed":  return { status: "已入库", tone: "success" };
    case "processing": return { status: "处理中", tone: "warning" };
    case "failed":   return { status: "失败", tone: "error" };
    default:         return { status: "待入库", tone: "error" };
  }
}

function rowFromRaw(raw: Record<string, unknown>, filter: KnowledgeBaseFilter): UploadLibraryRow | null {
  const rawStatus = (raw.parseStatus ?? raw.status ?? "pending") as string;
  const { status, tone } = parseRowStatus(rawStatus);

  const canDispatch = rawStatus === "pending" || rawStatus === "failed";
  const canOffload  = rawStatus === "indexed";
  const canDelete   = rawStatus !== "processing";

  if (filter !== "all" && rawStatus !== filter) {
    return null;
  }

  return {
    id: String(raw.id ?? ""),
    name: String(raw.fileName ?? raw.name ?? ""),
    size: formatBytes(Number(raw.fileSizeBytes ?? 0)),
    added: formatDate(String(raw.uploadedAt ?? raw.createdAt ?? "")),
    status,
    statusTone: tone,
    rawStatus: rawStatus as UploadLibraryRow["rawStatus"],
    icon: fileIcon(String(raw.fileName ?? "")),
    canDispatch,
    canOffload,
    canDelete,
  };
}

function formatBytes(bytes: number): string {
  if (bytes === 0) return "0 B";
  const k = 1024;
  const sizes = ["B", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return `${(bytes / Math.pow(k, i)).toFixed(1)} ${sizes[i]}`;
}

function formatDate(iso: string): string {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" });
}

/* ─── 知识库文件列表 ───────────────────────────────────────── */

export async function fetchKnowledgeBaseRows(
  filter: KnowledgeBaseFilter,
  page: number,
  pageSize: number,
  docType: "law" | "contract" = "law",
): Promise<KnowledgeBaseRowsResponse> {
  const userId = getOrCreateUserId();
  const params = new URLSearchParams({
    user_id: userId,
    doc_type: docType,
    filter,
    page: String(page),
    page_size: String(pageSize),
  });

  const res = await fetch(`${apiBaseUrl()}/knowledge/files?${params}`);
  if (!res.ok) {
    throw new Error(`获取文件列表失败: ${res.status}`);
  }

  const data = await res.json();
  const allRows: unknown[] = Array.isArray(data.files) ? data.files : Array.isArray(data.rows) ? data.rows : [];
  const totalItems = Number(data.total ?? data.pagination?.totalItems ?? allRows.length);
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));

  const rows: UploadLibraryRow[] = [];
  for (const item of allRows) {
    const row = rowFromRaw(item as Record<string, unknown>, filter);
    if (row) rows.push(row);
  }

  return {
    rows,
    pagination: {
      page,
      pageSize,
      totalPages,
      totalItems,
    },
  };
}

/* ─── 文件详情 ─────────────────────────────────────────────── */

export async function fetchKnowledgeFileDetailById(
  fileId: string,
  options: { page?: number; limit?: number } = {},
): Promise<KnowledgeFileDetail> {
  const userId = getOrCreateUserId();
  const { page = 1, limit = 4 } = options;
  const params = new URLSearchParams({ page: String(page), limit: String(limit), user_id: userId });
  const res = await fetch(`${apiBaseUrl()}/knowledge/files/${fileId}?${params}`);
  if (!res.ok) {
    throw new Error(`获取文件详情失败: ${res.status}`);
  }
  const data = await res.json();
  return {
    id: String(data.id ?? fileId),
    fileName: String(data.fileName ?? ""),
    parseStatus: (data.parseStatus ?? data.status ?? "pending") as FileParseStatus,
    pageCount: Number(data.pageCount ?? data.page_count),
    chunkCount: Number(data.chunkCount ?? data.chunk_count ?? 0),
    uploadedAt: String(data.uploadedAt ?? data.uploaded_at ?? ""),
    indexedAt: data.indexedAt ?? data.indexed_at ? String(data.indexedAt ?? data.indexed_at) : undefined,
    chunks: (data.chunks ?? []).map((c: Record<string, unknown>) => ({
      id: String(c.id ?? ""),
      chunkIndex: Number(c.chunkIndex ?? c.chunk_index ?? 0),
      contentPreview: String(c.contentPreview ?? c.content_preview ?? ""),
      articleNumber: c.articleNumber ?? c.article_number ?? undefined,
      chapter: c.chapter ?? undefined,
      section: c.section ?? undefined,
      pageNumber: c.pageNumber ?? c.page_number ?? undefined,
    })),
    pagination: {
      page: Number(data.pagination?.page ?? page),
      pageSize: Number(data.pagination?.pageSize ?? data.pagination?.page_size ?? limit),
      totalPages: Number(data.pagination?.totalPages ?? data.pagination?.total_pages ?? 1),
      totalItems: Number(data.pagination?.totalItems ?? data.pagination?.total_items ?? 0),
    },
  };
}

/* ─── 文件操作 ─────────────────────────────────────────────── */

export async function requestPendingFileIngestion(fileId: string): Promise<void> {
  const userId = getOrCreateUserId();
  const res = await fetch(`${apiBaseUrl()}/ingestion/jobs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ file_id: fileId, user_id: userId }),
  });
  if (!res.ok) {
    throw new Error(`入库请求失败: ${res.status}`);
  }
}

export async function requestIndexedFileOffload(fileId: string): Promise<void> {
  const userId = getOrCreateUserId();
  const res = await fetch(`${apiBaseUrl()}/knowledge/files/${fileId}/offload?user_id=${encodeURIComponent(userId)}`, {
    method: "POST",
  });
  if (!res.ok) {
    throw new Error(`出库请求失败: ${res.status}`);
  }
}

export async function requestKnowledgeFileDeletion(fileId: string): Promise<void> {
  const userId = getOrCreateUserId();
  const res = await fetch(`${apiBaseUrl()}/knowledge/files/${fileId}?user_id=${encodeURIComponent(userId)}`, {
    method: "DELETE",
  });
  if (!res.ok) {
    throw new Error(`删除文件失败: ${res.status}`);
  }
}

/* ─── 分片上传 ─────────────────────────────────────────────── */

export interface UploadCallbacks {
  onUploadingProgress?: (percent: number) => void;
  onPhaseChange?: (phase: string) => void;
}

export async function uploadFileToKnowledgeBase(
  file: File,
  callbacks: UploadCallbacks,
  docType: "law" | "contract" = "law",
): Promise<{ alreadyExists: boolean; fileId: string }> {
  callbacks.onPhaseChange?.("hashing");
  callbacks.onUploadingProgress?.(0);

  const arrayBuffer = await file.arrayBuffer();
  const totalBytes = arrayBuffer.byteLength;
  const chunkSize = uploadConfig.chunkSizeBytes;
  const isSmallFile = totalBytes <= uploadConfig.smallFileThresholdBytes;

  callbacks.onPhaseChange?.("uploading");
  callbacks.onUploadingProgress?.(5);

  const userId = getOrCreateUserId();

  if (isSmallFile) {
    callbacks.onUploadingProgress?.(30);
    const form = new FormData();
    form.append("file", file);
    form.append("user_id", userId);
    form.append("doc_type", docType);

    const res = await fetch(`${apiBaseUrl()}/knowledge/upload`, {
      method: "POST",
      body: form,
    });

    if (!res.ok) {
      throw new Error(`上传失败: ${res.status}`);
    }

    callbacks.onUploadingProgress?.(100);
    callbacks.onPhaseChange?.("done");

    const data = await res.json();
    return {
      alreadyExists: Boolean(data.already_exists ?? data.alreadyExists),
      fileId: String(data.file_id ?? data.fileId ?? data.id ?? ""),
    };
  }

  callbacks.onUploadingProgress?.(10);

  const initRes = await fetch(`${apiBaseUrl()}/upload/init`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      file_name: file.name,
      file_size_bytes: totalBytes,
      user_id: userId,
      doc_type: docType,
    }),
  });

  if (!initRes.ok) {
    throw new Error(`初始化上传失败: ${initRes.status}`);
  }

  const initData = await initRes.json();
  const uploadId = String(initData.upload_id ?? initData.uploadId);

  const totalChunks = Math.ceil(totalBytes / chunkSize);
  const uploadedHashes: string[] = [];

  for (let i = 0; i < totalChunks; i++) {
    const start = i * chunkSize;
    const end = Math.min(start + chunkSize, totalBytes);
    const chunk = arrayBuffer.slice(start, end);

    const chunkForm = new FormData();
    chunkForm.append("chunk", new Blob([chunk]));
    chunkForm.append("upload_id", uploadId);
    chunkForm.append("part_number", String(i + 1));

    const MAX_RETRIES = uploadConfig.chunkRetryLimit;
    let attempt = 0;
    let partRes: Response | null = null;
    let partError: Error | null = null;

    while (attempt < MAX_RETRIES) {
      try {
        partRes = await fetch(`${apiBaseUrl()}/upload/part`, {
          method: "POST",
          body: chunkForm,
        });
        if (partRes.ok) break;
      } catch (e) {
        partError = e instanceof Error ? e : new Error(String(e));
      }
      attempt++;
      if (attempt < MAX_RETRIES) {
        await new Promise((r) => setTimeout(r, 1000 * attempt));
      }
    }

    if (!partRes || !partRes.ok) {
      throw new Error(partError?.message ?? `分片 ${i + 1} 上传失败`);
    }

    const partData = await partRes.json();
    uploadedHashes.push(String(partData.etag ?? partData.hash ?? `chunk-${i}`));

    const progress = 10 + Math.round(((i + 1) / totalChunks) * 85);
    callbacks.onUploadingProgress?.(progress);
  }

  callbacks.onPhaseChange?.("finalizing");

  const completeRes = await fetch(`${apiBaseUrl()}/upload/complete`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      upload_id: uploadId,
      parts: uploadedHashes.map((hash, idx) => ({ part_number: idx + 1, etag: hash })),
      user_id: userId,
      doc_type: docType,
    }),
  });

  if (!completeRes.ok) {
    throw new Error(`完成上传失败: ${completeRes.status}`);
  }

  callbacks.onUploadingProgress?.(100);
  callbacks.onPhaseChange?.("done");

  const completeData = await completeRes.json();
  return {
    alreadyExists: Boolean(completeData.already_exists ?? completeData.alreadyExists),
    fileId: String(completeData.file_id ?? completeData.fileId ?? completeData.id ?? uploadId),
  };
}
