import { useState } from "react";
import type { ChatMessageSource } from "../../api";
import { addFavorite } from "../../api/favorite.api";
import { getOrCreateUserId } from "../../workservice/uploadWorkservice";
import MaterialIcon from "../common/MaterialIcon";

type CitationChipsProps = {
  sources: ChatMessageSource[];
};

function formatLegalSource(source: ChatMessageSource, index: number): string {
  if (source.lawName) {
    let label = `《${source.lawName}》`;
    if (source.chapter) label += ` ${source.chapter}`;
    if (source.articleNumber) label += ` ${source.articleNumber}`;
    return label;
  }
  const name = source.fileName || `来源 ${index + 1}`;
  if (typeof source.pageNumber === "number") return `${name} 第${source.pageNumber}页`;
  return name;
}

const CitationChips = ({ sources }: CitationChipsProps) => {
  const [expandedIndex, setExpandedIndex] = useState<number | null>(null);
  const [favoritedKeys, setFavoritedKeys] = useState<Set<string>>(new Set());

  if (!sources.length) return null;

  async function handleFavorite(source: ChatMessageSource) {
    if (!source.lawName) return;
    const key = `${source.lawName}-${source.articleNumber || ""}`;
    try {
      await addFavorite(getOrCreateUserId(), {
        lawName: source.lawName,
        articleNumber: source.articleNumber || undefined,
        chapter: source.chapter || undefined,
        snippet: source.snippet || "",
        sourceFileId: source.fileId || undefined,
      });
      setFavoritedKeys((prev) => new Set(prev).add(key));
    } catch {
      // 网络或服务端错误时不做任何状态变更，用户可重试
    }
  }

  return (
    <div className="flex flex-wrap gap-2">
      {sources.map((source, index) => {
        const label = formatLegalSource(source, index);
        const isExpanded = expandedIndex === index;
        const isLegal = !!source.lawName;
        const favKey = `${source.lawName}-${source.articleNumber || ""}`;
        const isFavorited = favoritedKeys.has(favKey);

        return (
          <span key={`${source.fileId || source.fileName || "source"}-${index}`} className="inline-flex flex-col">
            <div className="flex items-center gap-1">
              <button
                onClick={() => setExpandedIndex(isExpanded ? null : index)}
                className={`flex items-center gap-1 rounded px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                  isLegal
                    ? "bg-blue-50 text-blue-700 hover:bg-blue-100"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                <MaterialIcon name={isLegal ? "gavel" : "description"} className="!text-[14px]" />
                {label}
                {source.snippet && (
                  <MaterialIcon
                    name={isExpanded ? "expand_less" : "expand_more"}
                    className="!text-[14px] opacity-50"
                  />
                )}
              </button>
              {isLegal && (
                <button
                  onClick={() => void handleFavorite(source)}
                  className={`rounded p-1 transition-colors ${
                    isFavorited
                      ? "text-amber-500"
                      : "text-slate-300 hover:text-amber-500"
                  }`}
                  title={isFavorited ? "已收藏" : "收藏此法条"}
                >
                  <MaterialIcon name={isFavorited ? "bookmark" : "bookmark_border"} className="!text-[16px]" filled={isFavorited} />
                </button>
              )}
            </div>
            {isExpanded && source.snippet && (
              <div className="mt-1 max-w-md rounded-lg border border-slate-200 bg-white p-3 text-xs leading-relaxed text-slate-600 shadow-sm">
                {source.snippet}
              </div>
            )}
          </span>
        );
      })}
    </div>
  );
};

export default CitationChips;
