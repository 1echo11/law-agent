import { useLayoutEffect, useRef } from "react";
import type { ChatMessage } from "../../api";
import { questionCategories } from "../../data/mockData";
import MaterialIcon from "../common/MaterialIcon";
import ChatMessageBubble from "./ChatMessageBubble";

type ChatMessageListProps = {
  messages: ChatMessage[];
  errorMessage: string | null;
  isLoading: boolean;
  onQuickQuestion?: (text: string) => void;
};

const ChatMessageList = ({ messages, errorMessage, isLoading, onQuickQuestion }: ChatMessageListProps) => {
  const scrollContainerRef = useRef<HTMLElement | null>(null);
  const bottomAnchorRef = useRef<HTMLDivElement | null>(null);

  useLayoutEffect(() => {
    const scrollContainer = scrollContainerRef.current;
    const bottomAnchor = bottomAnchorRef.current;

    if (!scrollContainer || !bottomAnchor) {
      return;
    }

    scrollContainer.scrollTop = scrollContainer.scrollHeight;
  }, [isLoading, messages]);

  return (
    <section ref={scrollContainerRef} className="no-scrollbar flex-1 overflow-y-auto pb-32 pt-8">
      <div className="mx-auto max-w-3xl space-y-10 px-6 md:px-12">
        {!messages.length ? (
          <div className="space-y-6 pt-8">
            <div className="space-y-2 text-center">
              <h2 className="text-2xl font-bold text-black">法律助手</h2>
              <p className="text-sm text-slate-500">
                基于知识库中的法律法规，为您提供专业的法律分析和建议
              </p>
            </div>

            <div className="grid grid-cols-1 gap-4 pt-4 sm:grid-cols-2">
              {questionCategories.map((category) => (
                <div
                  key={category.title}
                  className="rounded-xl border border-slate-100 bg-white p-4 shadow-sm"
                >
                  <div className="mb-3 flex items-center gap-2">
                    <MaterialIcon name={category.icon} className="text-blue-500" />
                    <span className="text-sm font-semibold text-slate-800">{category.title}</span>
                  </div>
                  <div className="space-y-1.5">
                    {category.questions.map((q) => (
                      <button
                        key={q.text}
                        onClick={() => onQuickQuestion?.(q.text)}
                        className="w-full rounded-lg px-3 py-2 text-left text-xs text-slate-600 transition-colors hover:bg-blue-50 hover:text-blue-700"
                      >
                        {q.text}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="space-y-8">
            {messages.map((message) => (
              <ChatMessageBubble key={message.id} message={message} />
            ))}
          </div>
        )}
        {errorMessage ? (
          <div className="rounded-2xl border border-rose-100 bg-rose-50 px-5 py-4 text-sm text-rose-700">
            {errorMessage}
          </div>
        ) : null}
        {isLoading ? (
          <div className="flex items-center gap-2 text-sm text-slate-400">
            <MaterialIcon name="hourglass_top" className="toast-spin !text-base" />
            正在生成回答...
          </div>
        ) : null}
        <div ref={bottomAnchorRef} aria-hidden="true" />
      </div>
    </section>
  );
};

export default ChatMessageList;
