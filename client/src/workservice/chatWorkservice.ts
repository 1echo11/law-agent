/*
 * 聊天相关的工作服务层——封装与 AI Server 的 HTTP 交互
 */

import type { ChatMessage, ChatSession } from "../api/chat.api";

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:3001/v1";

function getUserId(): string {
  let uid = localStorage.getItem("user_id");
  if (!uid) {
    uid = crypto.randomUUID();
    localStorage.setItem("user_id", uid);
  }
  return uid;
}

// ─── 会话管理 ───────────────────────────────────────────────────

export async function loadChatSessions(): Promise<ChatSession[]> {
  const userId = getUserId();
  const res = await fetch(`${BASE_URL}/chat/sessions?user_id=${userId}`);
  if (!res.ok) return [];
  const data = await res.json();
  return (data.sessions ?? []) as ChatSession[];
}

export async function loadSessionMessages(sessionId: string): Promise<ChatMessage[]> {
  const res = await fetch(`${BASE_URL}/chat/sessions/${sessionId}/messages`);
  if (!res.ok) return [];
  const data = await res.json();
  return (data.messages ?? []) as ChatMessage[];
}

export async function removeChatSession(sessionId: string): Promise<void> {
  const userId = getUserId();
  const res = await fetch(
    `${BASE_URL}/chat/sessions/${sessionId}?user_id=${encodeURIComponent(userId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) {
    throw new Error(`删除会话失败: ${res.status}`);
  }
}

export async function removeChatSessions(sessionIds: string[]): Promise<void> {
  const userId = getUserId();
  await Promise.all(
    sessionIds.map((id) =>
      fetch(`${BASE_URL}/chat/sessions/${id}?user_id=${encodeURIComponent(userId)}`, {
        method: "DELETE",
      }).then((r) => {
        if (!r.ok) throw new Error(`删除会话失败: ${r.status}`);
      }),
    ),
  );
}

export async function createChatSessionFromUserMessage(
  content: string,
): Promise<ChatSession> {
  const userId = getUserId();
  const res = await fetch(`${BASE_URL}/chat/sessions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ userId, title: content.slice(0, 50) }),
  });
  if (!res.ok) {
    throw new Error(`创建会话失败: ${res.status}`);
  }
  const data = await res.json();
  return data as ChatSession;
}

// ─── 消息持久化 ─────────────────────────────────────────────────

export type SaveMessagePayload = {
  sessionId: string;
  role: "user" | "assistant";
  content: string;
  sources?: ChatMessage["sources"];
};

export async function saveChatMessage(payload: SaveMessagePayload): Promise<void> {
  const body: Record<string, unknown> = {
    sessionId: payload.sessionId,
    role: payload.role,
    content: payload.content,
  };
  if (payload.role === "assistant" && payload.sources && payload.sources.length > 0) {
    body.sources = payload.sources;
  }
  const res = await fetch(`${BASE_URL}/chat/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    console.error(`[chatWorkservice] 保存消息失败: ${res.status} ${res.statusText}`);
  }
}
