import type { Dispatch, SetStateAction } from "react";
import type { AgentThinkingStep, ChatMessage, ChatSession } from "../api";
import { sendChatMessage } from "../api/chat.api";
import {
  createChatSessionFromUserMessage,
  saveChatMessage,
} from "../workservice/chatWorkservice";

type UseChatSubmitParams = {
  activeSessionId: string | null;
  draft: string;
  isLoading: boolean;
  chatMode: "normal" | "professional" | "contract";
  contractFileId?: string;
  useAgentMode: boolean;
  onSessionCreated?: (sessionId: string) => void;
  setActiveSessionId: Dispatch<SetStateAction<string | null>>;
  setSessions: Dispatch<SetStateAction<ChatSession[]>>;
  setMessages: Dispatch<SetStateAction<ChatMessage[]>>;
  setDraft: Dispatch<SetStateAction<string>>;
  setIsLoading: Dispatch<SetStateAction<boolean>>;
  setErrorMessage: Dispatch<SetStateAction<string | null>>;
};

export function useChatSubmit({
  activeSessionId,
  draft,
  isLoading,
  chatMode,
  contractFileId,
  useAgentMode,
  onSessionCreated,
  setActiveSessionId,
  setSessions,
  setMessages,
  setDraft,
  setIsLoading,
  setErrorMessage,
}: UseChatSubmitParams) {
  async function handleSubmit(overrideContent?: string) {
    const content = (overrideContent ?? draft).trim();
    if (!content || isLoading) {
      return;
    }

    const userMsgId = crypto.randomUUID();
    const assistantMsgId = crypto.randomUUID();

    try {
      let sessionId = activeSessionId;
      if (!sessionId) {
        const session = await createChatSessionFromUserMessage(content);
        setSessions((current) => [session, ...current]);
        onSessionCreated?.(session.id);
        setActiveSessionId(session.id);
        sessionId = session.id;
      }

      setDraft("");
      setIsLoading(true);
      setErrorMessage(null);

      // 乐观插入两条消息
      const userMsg: ChatMessage = {
        id: userMsgId,
        sessionId,
        role: "user",
        content,
        createdAt: new Date().toISOString(),
        sources: [],
      };
      const assistantMsg: ChatMessage = {
        id: assistantMsgId,
        sessionId,
        role: "assistant",
        content: "",
        createdAt: new Date().toISOString(),
        sources: [],
        agentMode: useAgentMode,
        agentThinking: [],
      };

      setMessages((current) => {
        // 取历史消息传给 AI（上次提交前的消息）
        const recentHistory = current.map((m) => ({
          role: m.role,
          content: m.content,
        }));
        void recentHistory; // 在回调里用，capture 到闭包
        return [...current, userMsg, assistantMsg];
      });

      let answerBuffer = "";
      let assistantSources: ChatMessage["sources"] = [];
      let thinkingSteps: AgentThinkingStep[] = [];
      let currentThinkingStep: AgentThinkingStep = {};

      // 等 SSE 流结束
      await new Promise<void>((resolve) => {
        function onEvent(event: Parameters<Parameters<typeof sendChatMessage>[3]>[0]) {
          if (useAgentMode) {
            if (event.type === "agent.action") {
              if (Object.keys(currentThinkingStep).length > 0) {
                thinkingSteps.push(currentThinkingStep);
              }
              currentThinkingStep = {
                actionName: event.action_name,
                actionInput: event.action_input,
              };
              return;
            }
            if (event.type === "agent.observation") {
              currentThinkingStep.observation = event.observation;
              return;
            }
            if (event.type === "agent.answer.started") {
              if (Object.keys(currentThinkingStep).length > 0) {
                thinkingSteps.push(currentThinkingStep);
                currentThinkingStep = {};
              }
              return;
            }
            if (event.type === "agent.sources") {
              assistantSources = event.sources as ChatMessage["sources"];
              return;
            }
            if (event.type === "agent.answer.delta") {
              answerBuffer += event.delta;
              setMessages((current) =>
                current.map((item) =>
                  item.id === assistantMsgId
                    ? { ...item, content: answerBuffer, agentThinking: [...thinkingSteps] }
                    : item,
                ),
              );
              return;
            }
            if (event.type === "agent.answer.completed") {
              setMessages((current) =>
                current.map((item) =>
                  item.id === assistantMsgId
                    ? { ...item, content: event.message, agentThinking: [...thinkingSteps] }
                    : item,
                ),
              );
              setSessions((current) =>
                current.map((item) =>
                  item.id === sessionId
                    ? { ...item, messageCount: item.messageCount + 2 }
                    : item,
                ),
              );
              resolve();
              return;
            }
            if (event.type === "agent.failed") {
              setMessages((current) =>
                current.filter(
                  (item) => item.id !== userMsgId && item.id !== assistantMsgId,
                ),
              );
              setErrorMessage(event.message || "Agent 处理失败");
              resolve();
              return;
            }
          } else {
            if (event.type === "message.delta") {
              answerBuffer += event.delta;
              setMessages((current) =>
                current.map((item) =>
                  item.id === assistantMsgId
                    ? { ...item, content: `${item.content}${event.delta}` }
                    : item,
                ),
              );
              return;
            }
            if (event.type === "message.sources") {
              assistantSources = event.sources as ChatMessage["sources"];
              setMessages((current) =>
                current.map((item) =>
                  item.id === assistantMsgId ? { ...item, sources: event.sources } : item,
                ),
              );
              return;
            }
            if (event.type === "message.completed") {
              resolve();
              return;
            }
            if (event.type === "message.failed") {
              setMessages((current) =>
                current.filter(
                  (item) => item.id !== userMsgId && item.id !== assistantMsgId,
                ),
              );
              setErrorMessage(event.message || "生成回答失败");
              resolve();
              return;
            }
          }
        }

        // 获取提交前的历史消息
        setMessages((current) => {
          const history = current
            .filter((m) => m.id !== userMsgId && m.id !== assistantMsgId)
            .map((m) => ({ role: m.role, content: m.content }));

          void sendChatMessage(
            sessionId!,
            content,
            history,
            onEvent,
            chatMode,
            contractFileId,
            useAgentMode,
          ).then(resolve);

          return current;
        });
      });

      setIsLoading(false);

      // 持久化到数据库（即使失败也尝试保存）
      await Promise.all([
        saveChatMessage({ sessionId: sessionId!, role: "user", content }),
        saveChatMessage({
          sessionId: sessionId!,
          role: "assistant",
          content: answerBuffer,
          sources: assistantSources,
        }),
      ]);
    } catch (error) {
      setMessages((current) =>
        current.filter(
          (item) => item.id !== userMsgId && item.id !== assistantMsgId,
        ),
      );
      setErrorMessage(
        error instanceof Error ? error.message : "生成回答失败",
      );
      setIsLoading(false);
    }
  }

  return { handleSubmit };
}
