/*
 * 聊天 API —— SSE 流式调用（原有 RAG + 新增 Agent 模式）
 */

export interface AgentThinkingStep {
  thought?: string;
  actionName?: string;
  actionInput?: string;
  observation?: string;
}

export interface ChatMessage {
  id: string;
  sessionId: string;
  role: "user" | "assistant";
  content: string;
  createdAt: string;
  sources?: ChatSource[];
  agentMode?: boolean;
  agentThinking?: AgentThinkingStep[];
}

export interface ChatSource {
  fileId?: string;
  fileName?: string;
  pageNumber?: number;
  chunkIndex?: number;
  snippet: string;
  lawName?: string;
  articleNumber?: string;
  chapter?: string;
}

/** ChatMessageSource = ChatSource（别名，供 CitationChips 等组件使用） */
export type ChatMessageSource = ChatSource;

export interface ChatSession {
  id: string;
  userId: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  messageCount: number;
}

// ─── Agent 思考过程数据结构 ───────────────────────────────────────

export interface AgentThought {
  type: "agent.thought";
  thought: string;
}

export interface AgentAction {
  type: "agent.action";
  action_name: string;
  action_input: string;
}

export interface AgentObservation {
  type: "agent.observation";
  observation: string;
}

export interface AgentSources {
  type: "agent.sources";
  sources: ChatSource[];
}

export type AgentEvent =
  | { type: "agent.thought"; thought: string }
  | { type: "agent.action"; action_name: string; action_input: string }
  | { type: "agent.observation"; observation: string }
  | { type: "agent.answer.started" }
  | { type: "agent.answer.delta"; delta: string }
  | { type: "agent.sources"; sources: ChatSource[] }
  | { type: "agent.answer.completed"; message: string; agent_regenerated?: boolean; agent_regen_round?: number }
  | { type: "agent.failed"; code: string; message: string };

// ─── SSE 事件解析 ────────────────────────────────────────────────

function parseSSELine(line: string): { event?: string; data?: string } {
  if (line.startsWith("event:")) {
    return { event: line.slice(6).trim() };
  }
  if (line.startsWith("data:")) {
    return { data: line.slice(5).trim() };
  }
  return {};
}

async function* parseSSEStream(reader: ReadableStreamDefaultReader<Uint8Array>) {
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";

    for (const line of lines) {
      if (!line.trim()) continue;

      const { event, data } = parseSSELine(line);
      if (data) {
        yield { event: event ?? null, data };
      }
    }
  }

  if (buffer.trim()) {
    const { event, data } = parseSSELine(buffer);
    if (data) {
      yield { event: event ?? null, data };
    }
  }
}

// ─── 原有 RAG 事件类型 ────────────────────────────────────────────

export type ChatEvent =
  | { type: "message.started"; userMessage?: ChatMessage }
  | { type: "message.delta"; delta: string }
  | { type: "message.sources"; sources: ChatSource[] }
  | { type: "message.completed"; assistantMessage: ChatMessage }
  | { type: "message.failed"; code?: string; message: string }
  | { type: "message.corrected"; message: string };

// ─── 发送聊天消息（RAG 或 Agent 模式）───────────────────────────

export type ChatMode = "normal" | "professional" | "contract";

/**
 * 发送聊天消息（流式 SSE）。
 *
 * @param sessionId         会话 ID
 * @param content           用户当前消息内容
 * @param recentMessages    最近对话历史（供 AI 理解上下文），最多 20 条
 * @param onEvent           SSE 事件回调
 * @param mode              检索模式（normal / professional / contract）
 * @param contractFileId     指定合同文件 ID（仅 contract 模式生效）
 * @param useAgentMode      是否使用 Agent 模式
 */
export async function sendChatMessage(
  sessionId: string,
  content: string,
  recentMessages: Array<{ role: string; content: string }>,
  onEvent: (event: ChatEvent | AgentEvent) => void,
  mode: ChatMode = "normal",
  contractFileId?: string,
  useAgentMode = false,
) {
  const userId = localStorage.getItem("user_id") ?? "anonymous";

  const body = {
    query: content,
    sessionId,
    userId,
    mode,
    contractFileId,
    recentMessages,
    metadata: {},
  };

  const endpoint = useAgentMode ? "/agent/chat/stream" : "/chat/stream";
  const response = await fetch(`http://localhost:8000${endpoint}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    throw new Error(`请求失败: ${response.status} ${response.statusText}`);
  }

  if (!response.body) {
    throw new Error("响应没有 body");
  }

  const reader = response.body.getReader();

  try {
    for await (const { event, data } of parseSSEStream(reader)) {
      const parsed = JSON.parse(data) as Record<string, unknown>;

      if (event === "agent.thought" || event === "agent.action" || event === "agent.observation" ||
          event === "agent.answer.started" || event === "agent.answer.delta" || event === "agent.sources" ||
          event === "agent.answer.completed" || event === "agent.failed") {
        onEvent(parsed as AgentEvent);
      } else {
        onEvent(parsed as ChatEvent);
      }
    }
  } finally {
    reader.releaseLock();
  }
}
