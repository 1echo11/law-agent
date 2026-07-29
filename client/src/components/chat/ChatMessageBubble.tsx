import { useState } from "react";
import type { ChatMessage } from "../../api";
import ChatMarkdown from "./ChatMarkdown";
import CitationChips from "./CitationChips";
import MaterialIcon from "../common/MaterialIcon";

type ChatMessageBubbleProps = {
  message: ChatMessage;
};

const ACTION_LABELS: Record<string, string> = {
  search_legal_kb: "查法律知识库",
  search_user_contract: "查用户合同",
  generate_answer: "生成答案",
};

const ChatMessageBubble = ({ message }: ChatMessageBubbleProps) => {
  const isAssistant = message.role === "assistant";
  const [thinkingExpanded, setThinkingExpanded] = useState(true);

  return (
    <div className={isAssistant ? "space-y-4" : "flex flex-col items-end space-y-4"}>
      <div className="flex items-center gap-2">
        <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
          {isAssistant
            ? message.agentMode ? "AI Agent" : "法律顾问"
            : "法律咨询"}
        </span>
        {isAssistant && message.agentMode && (
          <span className="flex items-center gap-0.5 rounded-full bg-violet-50 px-2 py-0.5 text-[10px] font-semibold text-violet-600">
            <MaterialIcon name="psychology" className="!text-[11px]" />
            Agent
          </span>
        )}
      </div>

      {/* Agent 思考过程（可折叠） */}
      {isAssistant && message.agentThinking && message.agentThinking.length > 0 && (
        <div className="w-full rounded-xl border border-violet-100 bg-violet-50/50 p-4 text-xs">
          <button
            onClick={() => setThinkingExpanded((v) => !v)}
            className="mb-3 flex w-full items-center justify-between text-violet-700"
          >
            <span className="flex items-center gap-1.5 font-semibold">
              <MaterialIcon name="auto_awesome" className="!text-[13px]" />
              AI 思考过程
              <span className="text-violet-400 font-normal">
                ({message.agentThinking.length} 步)
              </span>
            </span>
            <MaterialIcon
              name={thinkingExpanded ? "expand_less" : "expand_more"}
              className="!text-[16px]"
            />
          </button>

          {thinkingExpanded && (
            <div className="space-y-3">
              {message.agentThinking.map((step, i) => (
                <div key={i} className="rounded-lg bg-white/60 p-3">
                  {/* Thought */}
                  {step.thought && (
                    <div className="mb-2">
                      <span className="mb-1 flex items-center gap-1 font-bold text-violet-600">
                        <span className="flex h-4 w-4 items-center justify-center rounded bg-violet-600 text-white">
                          {i + 1}
                        </span>
                        思考
                      </span>
                      <p className="mt-1 whitespace-pre-wrap leading-relaxed text-slate-700">
                        {step.thought}
                      </p>
                    </div>
                  )}

                  {/* Action */}
                  {step.actionName && (
                    <div className="mb-2">
                      <span className="flex items-center gap-1 font-bold text-blue-600">
                        <MaterialIcon name="bolt" className="!text-[12px]" />
                        调用 {ACTION_LABELS[step.actionName] ?? step.actionName}
                      </span>
                      {step.actionInput && (
                        <code className="mt-1 block whitespace-pre-wrap rounded bg-blue-50 px-2 py-1 text-[11px] text-blue-700">
                          {step.actionInput}
                        </code>
                      )}
                    </div>
                  )}

                  {/* Observation */}
                  {step.observation && (
                    <div>
                      <span className="flex items-center gap-1 font-bold text-emerald-600">
                        <MaterialIcon name="visibility" className="!text-[12px]" />
                        观察结果
                      </span>
                      <p className="mt-1 max-h-32 overflow-y-auto whitespace-pre-wrap leading-relaxed text-emerald-700">
                        {step.observation}
                      </p>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 消息正文 */}
      <div
        className={isAssistant
          ? ""
          : "max-w-xl rounded-2xl border border-slate-100 bg-slate-50 px-6 py-4 text-sm text-slate-800 shadow-sm"
        }
      >
        {isAssistant ? <ChatMarkdown content={message.content} /> : message.content}
      </div>

      {/* 引用来源 */}
      {isAssistant && message.sources?.length ? <CitationChips sources={message.sources} /> : null}
    </div>
  );
};

export default ChatMessageBubble;
