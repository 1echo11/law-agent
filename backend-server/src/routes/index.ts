import { Router } from "express";
import { upload } from "../middleware/upload";
import * as fileService from "../services/file.service";
import type { FileParseStatus, TaskStatus } from "../services/file.service";
import * as aiService from "../services/ai.service";
import * as chatService from "../services/chat.service";
import { createApiError } from "../common/errors";
import { streamFileEvents } from "../services/file.service";

const router = Router();

/* ─── AI-service callbacks (called by AI-server) ─────────── */

const aiRouter = Router();

aiRouter.post("/ingestion/callback", async (req, res, next) => {
  try {
    const { taskId, fileId, status, progress, chunkCount, errorMessage } = req.body;
    const result = await fileService.handleIngestionCallback({
      taskId: String(taskId),
      fileId: fileId ? String(fileId) : undefined,
      status: String(status) as TaskStatus,
      progress: progress !== undefined ? Number(progress) : undefined,
      chunkCount: chunkCount !== undefined ? Number(chunkCount) : undefined,
      errorMessage: errorMessage !== undefined ? String(errorMessage) : undefined,
    });
    res.json(result);
  } catch (err) {
    next(err);
  }
});

aiRouter.post("/ingestion/chunks", async (req, res, next) => {
  try {
    const { taskId, fileId, userId, collectionName, parseVersion, chunks } = req.body;
    const result = await fileService.syncIngestionChunks({
      taskId: String(taskId),
      fileId: String(fileId),
      userId: String(userId),
      collectionName: String(collectionName),
      parseVersion: parseVersion !== undefined ? Number(parseVersion) : 1,
      chunks,
    });
    res.json(result);
  } catch (err) {
    next(err);
  }
});

router.use("/ai", aiRouter);

/* ─── 健康检查 ────────────────────────────────────────────── */
// (已由 app.ts 统一处理 /health)

/* ─── 文件上传 ───────────────────────────────────────────── */

router.post("/knowledge/upload", upload.single("file"), async (req, res, next) => {
  try {
    if (!req.file) {
      throw createApiError(400, "VALIDATION_ERROR", "No file provided");
    }
    const userId = String(req.body.user_id ?? "");
    const docType = req.body.doc_type || "law";
    const result = await fileService.uploadFile({
      userId,
      file: req.file,
      docType: String(docType),
    });
    res.status(201).json(result);
  } catch (err) {
    next(err);
  }
});

/* ─── 文件列表 ────────────────────────────────────────────── */

router.get("/knowledge/files", async (req, res, next) => {
  try {
    const userId = String(req.query.user_id || "");
    const docType = req.query.doc_type as string | undefined;
    const rawFilter = req.query.filter as string | undefined;
    const parseStatus = rawFilter && rawFilter !== "all" ? (rawFilter as FileParseStatus) : undefined;
    const page = Math.max(1, Number(req.query.page ?? 1));
    const limit = Math.min(100, Math.max(1, Number(req.query.page_size ?? 50)));

    const result = await fileService.getFiles({
      userId,
      docType: docType ? String(docType) : undefined,
      parseStatus,
      page,
      limit,
    });

    res.json({
      files: result.items,
      total: result.pagination.totalItems,
      page: result.pagination.page,
      pageSize: result.pagination.limit,
      totalPages: result.pagination.totalPages,
    });
  } catch (err) {
    next(err);
  }
});

/* ─── 文件详情 ────────────────────────────────────────────── */

router.get("/knowledge/files/:fileId", async (req, res, next) => {
  try {
    const userId = String(req.query.user_id || "");
    const page = Math.max(1, Number(req.query.page ?? 1));
    const limit = Math.min(100, Math.max(1, Number(req.query.limit ?? 20)));

    const result = await fileService.getFileDetail({
      userId,
      fileId: req.params.fileId,
      page,
      limit,
    });

    res.json(result);
  } catch (err) {
    next(err);
  }
});

/* ─── 删除文件 ────────────────────────────────────────────── */

router.delete("/knowledge/files/:fileId", async (req, res, next) => {
  try {
    const userId = String(req.query.user_id || "");
    const result = await fileService.deleteKnowledgeFile({
      userId,
      fileId: req.params.fileId,
    });
    res.json(result);
  } catch (err) {
    next(err);
  }
});

/* ─── 文件出库 ────────────────────────────────────────────── */

router.post("/knowledge/files/:fileId/offload", async (req, res, next) => {
  try {
    const userId = String(req.query.user_id || (req.body?.user_id ?? ""));
    const result = await fileService.offloadIndexedFile({
      userId,
      fileId: req.params.fileId,
    });
    res.json(result);
  } catch (err) {
    next(err);
  }
});

/* ─── 知识库搜索 ─────────────────────────────────────────── */

router.get("/knowledge/search", async (req, res, next) => {
  try {
    const q = String(req.query.q || "");
    const limit = Math.min(50, Math.max(1, Number(req.query.limit ?? 10)));
    const userId = String(req.query.user_id || "");
    const result = await aiService.searchKnowledgeBase(q, limit, userId);
    res.json(result);
  } catch (err) {
    next(err);
  }
});

/* ─── 分片上传初始化 ─────────────────────────────────────── */

router.post("/upload/init", async (req, res, next) => {
  try {
    const { upload_id, file_name, file_size_bytes, user_id, doc_type } = req.body;
    const result = await fileService.initChunkUpload({
      uploadId: String(upload_id),
      userId: String(user_id || ""),
      fileName: String(file_name),
      fileSizeBytes: Number(file_size_bytes),
      totalChunks: Math.ceil(Number(file_size_bytes) / (Number(process.env.VITE_UPLOAD_CHUNK_SIZE_BYTES) || 4 * 1024 * 1024)),
    });
    res.json(result);
  } catch (err) {
    next(err);
  }
});

/* ─── 分片上传 ───────────────────────────────────────────── */

router.post("/upload/part", upload.single("chunk"), async (req, res, next) => {
  try {
    if (!req.file) {
      throw createApiError(400, "VALIDATION_ERROR", "No chunk file provided");
    }
    const chunkIndex = Number(req.body.part_number) - 1;
    const result = await fileService.uploadChunk({
      uploadId: String(req.body.upload_id),
      chunkIndex,
      file: req.file,
    });
    res.json(result);
  } catch (err) {
    next(err);
  }
});

/* ─── 分片上传完成 ───────────────────────────────────────── */

router.post("/upload/complete", async (req, res, next) => {
  try {
    const { upload_id, parts, user_id, doc_type } = req.body;
    void parts;
    void user_id;
    void doc_type;
    const result = await fileService.completeChunkUpload(String(upload_id));
    res.json(result);
  } catch (err) {
    next(err);
  }
});

/* ─── 入库任务派发 ────────────────────────────────────────── */

router.post("/ingestion/jobs", async (req, res, next) => {
  try {
    const userId = String(req.body.user_id ?? "");
    const fileId = String(req.body.file_id || "");
    const result = await fileService.dispatchPendingFileIngestion({ userId, fileId });
    res.status(202).json(result);
  } catch (err) {
    next(err);
  }
});

/* ─── 入库任务查询 ────────────────────────────────────────── */

router.get("/ingestion/jobs/:taskId", async (req, res, next) => {
  try {
    const result = await fileService.getTask(req.params.taskId);
    res.json(result);
  } catch (err) {
    next(err);
  }
});

/* ─── SSE 入库事件流 ──────────────────────────────────────── */

router.get("/ingestion/events", (req, res) => {
  const userId = String(req.query.user_id || "");
  streamFileEvents(userId, res);
});

/* ─── 聊天会话管理 ──────────────────────────────────────── */

router.get("/chat/sessions", async (req, res, next) => {
  try {
    const userId = String(req.query.user_id || "");
    const result = await chatService.getChatSessions({ userId, limit: 100 });
    res.json({ sessions: result });
  } catch (err) {
    next(err);
  }
});

router.post("/chat/sessions", async (req, res, next) => {
  try {
    const { userId, title } = req.body as { userId?: string; title?: string };
    if (!userId) {
      throw createApiError(400, "VALIDATION_ERROR", "userId is required");
    }
    const result = await chatService.createChatSession({ userId, title });
    res.status(201).json(result);
  } catch (err) {
    next(err);
  }
});

router.get("/chat/sessions/:sessionId/messages", async (req, res, next) => {
  try {
    const sessionId = req.params.sessionId;
    const result = await chatService.getChatMessages({ sessionId, limit: 200 });
    res.json({ messages: result });
  } catch (err) {
    next(err);
  }
});

router.delete("/chat/sessions/:sessionId", async (req, res, next) => {
  try {
    const sessionId = req.params.sessionId;
    const userId = String(req.query.user_id || req.body?.user_id || "");
    if (!userId) {
      throw createApiError(400, "VALIDATION_ERROR", "userId is required");
    }
    await chatService.deleteChatSession({ sessionId, userId });
    res.json({ status: "deleted" });
  } catch (err) {
    next(err);
  }
});

/* ─── 保存聊天消息（user 或 assistant） ─────────────────────── */

router.post("/chat/messages", async (req, res, next) => {
  try {
    const { sessionId, role, content, sources } = req.body as {
      sessionId?: string;
      role?: "user" | "assistant";
      content?: string;
      sources?: Array<{
        fileId?: string;
        fileName?: string;
        pageNumber?: number | null;
        chunkIndex?: number | null;
        snippet?: string;
      }>;
    };
    if (!sessionId) {
      throw createApiError(400, "VALIDATION_ERROR", "sessionId is required");
    }
    if (!role || !["user", "assistant"].includes(role)) {
      throw createApiError(400, "VALIDATION_ERROR", "role must be 'user' or 'assistant'");
    }
    if (!content) {
      throw createApiError(400, "VALIDATION_ERROR", "content is required");
    }

    if (role === "assistant" && sources && sources.length > 0) {
      const result = await chatService.createAssistantMessage({
        sessionId,
        content,
        sources,
      });
      res.status(201).json(result);
    } else {
      const result = await chatService.createChatMessage({ sessionId, role, content });
      res.status(201).json(result);
    }
  } catch (err) {
    next(err);
  }
});

export default router;
