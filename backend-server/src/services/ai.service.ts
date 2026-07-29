import { createApiError } from "../common/errors";

const AI_SERVICE_BASE_URL = process.env.AI_SERVICE_BASE_URL || "http://127.0.0.1:8000";
const AI_SERVICE_TIMEOUT_MS = Number(process.env.AI_SERVICE_TIMEOUT_MS || 12000);
const ingestionEndpoint = process.env.AI_INGESTION_ENDPOINT || `${AI_SERVICE_BASE_URL}/ingestion/jobs`;
const vectorDeleteEndpoint = process.env.AI_VECTOR_DELETE_ENDPOINT || `${AI_SERVICE_BASE_URL}/vectors/files`;
const aiServiceSharedSecret = process.env.AI_SERVICE_SHARED_SECRET || "";

function createAiServiceHeaders(extraHeaders?: Record<string, string>) {
  const headers: Record<string, string> = {
    ...(extraHeaders || {}),
  };

  if (aiServiceSharedSecret) {
    headers["x-ai-service-secret"] = aiServiceSharedSecret;
  }

  return headers;
}

/**
 * 异步派发向量化任务到 AI 服务。
 * @param payload 向量化任务参数。
 * @returns 无返回值。
 */
export async function dispatchIngestionTask(payload: {
  taskId: string;
  fileId: string;
  userId: string;
  fileName: string;
  fileExt: string;
  fileSizeBytes: number;
  contentMd5: string;
  storagePath: string;
  absoluteFilePath: string;
  parseVersion: number;
  docType?: string;
}) {
  if (!ingestionEndpoint) {
    return;
  }

  try {
    const headers: Record<string, string> = {
      ...createAiServiceHeaders(),
      "Content-Type": "application/json",
    };

    await fetch(ingestionEndpoint, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
  } catch {
    // Ignore dispatch failure here; worker can retry from pending tasks.
  }
}

/**
 * 删除某个文件在 AI 向量服务中的全部向量分块。
 * @param fileId 文件 ID。
 * @returns 无返回值。
 */
export async function deleteFileVectors(fileId: string) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), AI_SERVICE_TIMEOUT_MS);

  try {
    const headers = createAiServiceHeaders();

    const response = await fetch(`${vectorDeleteEndpoint}/${encodeURIComponent(fileId)}`, {
      method: "DELETE",
      headers,
      signal: controller.signal,
    });

    if (!response.ok) {
      throw createApiError(502, "AI_SERVICE_ERROR", `AI service returned ${response.status}`);
    }
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") {
      throw createApiError(504, "AI_SERVICE_TIMEOUT", "AI service timeout");
    }

    if ((error as { code?: string })?.code) {
      throw error;
    }

    throw createApiError(502, "AI_SERVICE_UNAVAILABLE", "AI service unavailable");
  } finally {
    clearTimeout(timer);
  }
}

/**
 * 在知识库中搜索法条。
 * @param query 搜索关键词。
 * @param limit 返回数量上限。
 * @returns 搜索结果。
 */
export async function searchKnowledgeBase(query: string, limit: number = 10, userId?: string) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), AI_SERVICE_TIMEOUT_MS);

  try {
    let url = `${AI_SERVICE_BASE_URL}/search?q=${encodeURIComponent(query)}&limit=${limit}`;
    if (userId) {
      url += `&user_id=${encodeURIComponent(userId)}`;
    }
    const response = await fetch(url, {
      method: "GET",
      headers: createAiServiceHeaders(),
      signal: controller.signal,
    });

    if (!response.ok) {
      throw createApiError(502, "AI_SERVICE_ERROR", `AI service returned ${response.status}`);
    }

    return await response.json();
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") {
      throw createApiError(504, "AI_SERVICE_TIMEOUT", "AI search timeout");
    }
    if ((error as { code?: string })?.code) {
      throw error;
    }
    throw createApiError(502, "AI_SERVICE_UNAVAILABLE", "AI service unavailable");
  } finally {
    clearTimeout(timer);
  }
}
