import { useEffect, useState, type KeyboardEvent } from "react";
import { getKnowledgeFiles } from "../../api/upload.api";
import type { KnowledgeFileInfo } from "../../api/upload.api";
import { getOrCreateUserId } from "../../workservice/uploadWorkservice";
import MaterialIcon from "../common/MaterialIcon";

type ChatComposerProps = {
  draft: string;
  isLoading: boolean;
  chatMode: "normal" | "professional" | "contract";
  contractFileId?: string;
  useAgentMode: boolean;
  onDraftChange: (value: string) => void;
  onSubmit: () => void | Promise<void>;
  onModeChange: (mode: "normal" | "professional" | "contract") => void;
  onContractChange: (fileId: string | undefined) => void;
  onAgentModeChange: (useAgent: boolean) => void;
};

const ChatComposer = ({
  draft,
  isLoading,
  chatMode,
  contractFileId,
  useAgentMode,
  onDraftChange,
  onSubmit,
  onModeChange,
  onContractChange,
  onAgentModeChange,
}: ChatComposerProps) => {
  const [contracts, setContracts] = useState<KnowledgeFileInfo[]>([]);

  useEffect(() => {
    getKnowledgeFiles(getOrCreateUserId(), { docType: "contract", limit: 100 })
      .then((res) => setContracts(res.items.filter((f) => f.parseStatus === "indexed")))
      .catch(() => {});
  }, []);

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void onSubmit();
    }
  };

  const selectedContract = contracts.find((c) => c.id === contractFileId);

  return (
    <div className="pointer-events-none absolute bottom-0 left-0 right-0 bg-gradient-to-t from-white via-white to-transparent p-8">
      <div className="pointer-events-auto mx-auto max-w-3xl">
        {/* 咨询模式切换（Agent 模式下隐藏，由 Agent 自主决定策略） */}
        <div className="mb-3 flex flex-col items-center gap-2">
          <div className="flex justify-center gap-2">
            {!useAgentMode && (
              <>
                <button
                  onClick={() => onModeChange("normal")}
                  className={`rounded-full px-4 py-1.5 text-xs font-semibold transition-all ${
                    chatMode === "normal"
                      ? "bg-blue-600 text-white shadow-sm"
                      : "bg-slate-100 text-slate-500 hover:bg-slate-200"
                  }`}
                >
                  <span className="flex items-center gap-1">
                    <MaterialIcon name="chat" className="!text-[14px]" />
                    普通咨询
                  </span>
                </button>
                <button
                  onClick={() => onModeChange("professional")}
                  className={`rounded-full px-4 py-1.5 text-xs font-semibold transition-all ${
                    chatMode === "professional"
                      ? "bg-indigo-600 text-white shadow-sm"
                      : "bg-slate-100 text-slate-500 hover:bg-slate-200"
                  }`}
                >
                  <span className="flex items-center gap-1">
                    <MaterialIcon name="gavel" className="!text-[14px]" />
                    专业分析
                  </span>
                </button>
              </>
            )}
            <button
              onClick={() => {
                // 不再自动切换 mode，改为只切换合同选择器
                if (!contractFileId && contracts.length > 0) {
                  // 如果有合同且未选中，默认选中第一个
                  onContractChange(contracts[0].id);
                }
              }}
              className={`rounded-full px-4 py-1.5 text-xs font-semibold transition-all ${
                contractFileId
                  ? "bg-emerald-600 text-white shadow-sm"
                  : "bg-slate-100 text-slate-500 hover:bg-slate-200"
              }`}
              title="选中合同作为参考上下文（可与 normal/professional 模式组合）"
            >
              <span className="flex items-center gap-1">
                <MaterialIcon name="assignment" className="!text-[14px]" />
                合同
              </span>
            </button>
            {/* Agent 智能模式切换 */}
            <button
              onClick={() => onAgentModeChange(!useAgentMode)}
              className={`rounded-full px-4 py-1.5 text-xs font-semibold transition-all ${
                useAgentMode
                  ? "bg-violet-600 text-white shadow-sm"
                  : "bg-slate-100 text-slate-500 hover:bg-slate-200"
              }`}
              title="开启后由 AI Agent 自主决定检索策略，支持多步推理"
            >
              <span className="flex items-center gap-1">
                <MaterialIcon name="psychology" className="!text-[14px]" />
                Agent
              </span>
            </button>
          </div>
          {/* 合同选择器：始终可在有合同时选择（与 mode 按钮解耦） */}
          {contracts.length > 0 && (
            <div className="flex items-center gap-2">
              <select
                value={contractFileId || ""}
                onChange={(e) => {
                  const fileId = e.target.value || undefined;
                  onContractChange(fileId);
                  // 不再自动切换 mode，用户可以自由选择 normal/professional
                  // contractFileId 会作为上下文传递给后端
                }}
                className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 outline-none transition-colors hover:border-slate-300 focus:border-emerald-300 focus:ring-1 focus:ring-emerald-200"
              >
                <option value="">全部知识库</option>
                {contracts.map((c) => (
                  <option key={c.id} value={c.id}>{c.fileName}</option>
                ))}
              </select>
              {selectedContract && (
                <span className="flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-600">
                  <MaterialIcon name="assignment" className="!text-[13px]" />
                  {selectedContract.fileName}
                </span>
              )}
            </div>
          )}
          {contracts.length === 0 && (
            <span className="text-[11px] text-slate-400">暂无已入库的合同文件</span>
          )}
        </div>

        <div className="relative flex items-center rounded-xl border border-slate-200 bg-white p-1.5 pl-4 shadow-sm transition-all focus-within:ring-1 focus-within:ring-black">

          <textarea
            rows={1}
            value={draft}
            maxLength={2000}
            onChange={(event) => onDraftChange(event.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={
              useAgentMode
                ? "Agent 模式：请输入您的法律问题..."
                : contractFileId
                  ? `针对「${selectedContract?.fileName || "合同"}」提问...`
                  : chatMode === "contract"
                    ? "请先选择合同文件..."
                    : chatMode === "professional"
                      ? "请输入需要分析的法律问题..."
                      : "请输入您的法律问题..."
            }
            className="no-scrollbar h-[42px] flex-1 resize-none border-none bg-transparent px-0 py-2.5 text-sm focus:ring-0"
          />
          <button
            onClick={() => void onSubmit()}
            disabled={!draft.trim() || isLoading}
            className="flex items-center justify-center rounded-lg bg-black p-2 text-white transition-transform active:scale-95 disabled:cursor-not-allowed disabled:bg-slate-300"
          >
            <MaterialIcon name="send" className="!text-[18px]" />
          </button>
        </div>
        <div className="mt-4 flex justify-center gap-6 opacity-40">
          <span className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-widest text-slate-600">
            RAG 法律知识库
          </span>
          {useAgentMode && (
            <span className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-widest text-violet-500">
              Agent 智能模式
            </span>
          )}
          <span className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-widest text-slate-600">
            多轮对话上下文
          </span>
        </div>
      </div>
    </div>
  );
};

export default ChatComposer;
