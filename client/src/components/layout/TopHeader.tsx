import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { searchKnowledgeBase, type SearchResult } from "../../api";
import { getOrCreateUserId } from "../../workservice/uploadWorkservice";
import MaterialIcon from "../common/MaterialIcon";

type TopHeaderProps = {
  active: "chat" | "knowledge" | "contracts" | "profile";
};

const TopHeader = ({ active }: TopHeaderProps) => {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const [showDropdown, setShowDropdown] = useState(false);
  const [isEmpty, setIsEmpty] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout>>();

  const navClass = (isActive: boolean) =>
    isActive
      ? "text-black font-semibold text-sm border-b-2 border-black h-16 flex items-center"
      : "text-slate-400 font-medium text-sm hover:text-black transition-colors h-16 flex items-center";

  const doSearch = useCallback(async (q: string) => {
    if (!q.trim()) {
      setResults([]);
      setShowDropdown(false);
      return;
    }
    setIsSearching(true);
    try {
      const response = await searchKnowledgeBase(q.trim(), 8, getOrCreateUserId());
      setResults(response.results);
      setIsEmpty(response.isEmpty === true);
      setShowDropdown(true);
    } catch {
      setResults([]);
      setIsEmpty(false);
    } finally {
      setIsSearching(false);
    }
  }, []);

  useEffect(() => {
    clearTimeout(debounceRef.current);
    if (!query.trim()) {
      setResults([]);
      setShowDropdown(false);
      return;
    }
    debounceRef.current = setTimeout(() => {
      void doSearch(query);
    }, 300);
    return () => clearTimeout(debounceRef.current);
  }, [query, doSearch]);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setShowDropdown(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  function formatResultLabel(result: SearchResult): string {
    if (result.lawName) {
      let label = `《${result.lawName}》`;
      if (result.chapter) label += ` ${result.chapter}`;
      if (result.articleNumber) label += ` ${result.articleNumber}`;
      return label;
    }
    return result.fileName || "未知来源";
  }

  return (
    <header className="fixed top-0 z-50 flex h-16 w-full items-center justify-between border-b border-slate-100 bg-white/80 px-8 backdrop-blur-md">
      <div className="flex items-center gap-12">
        <span className="font-headline text-lg font-bold tracking-tight text-black">法律助手</span>
        <nav className="hidden h-full items-center gap-8 md:flex">
          <button
            type="button"
            onClick={() => navigate("/chat")}
            className={navClass(active === "chat")}
          >
            法律咨询
          </button>
          <button
            type="button"
            onClick={() => navigate("/knowledge-base")}
            className={navClass(active === "knowledge")}
          >
            法律知识库
          </button>
          <button
            type="button"
            onClick={() => navigate("/contracts")}
            className={navClass(active === "contracts")}
          >
            合同管理
          </button>
        </nav>
      </div>
      <div className="relative hidden items-center gap-4 lg:flex" ref={dropdownRef}>
        <div className="relative">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onFocus={() => { if (results.length) setShowDropdown(true); }}
            placeholder="搜索法条..."
            className="w-56 rounded-lg border border-slate-200 bg-slate-50 px-4 py-1.5 pr-8 text-sm outline-none transition-all focus:border-blue-300 focus:ring-1 focus:ring-blue-200"
          />
          <span className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400">
            {isSearching ? (
              <MaterialIcon name="progress_activity" className="toast-spin !text-[18px]" />
            ) : (
              <MaterialIcon name="search" className="!text-[18px]" />
            )}
          </span>
        </div>

        {showDropdown && results.length > 0 && (
          <div className="absolute right-0 top-full mt-2 max-h-96 w-96 overflow-y-auto rounded-xl border border-slate-200 bg-white shadow-lg">
            <div className="p-2">
              <p className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                找到 {results.length} 条相关法条
              </p>
              {results.map((result, index) => (
                <button
                  key={`${result.fileId || "r"}-${index}`}
                  onClick={() => {
                    setShowDropdown(false);
                    setQuery("");
                    navigate(`/chat`);
                  }}
                  className="w-full rounded-lg px-3 py-2.5 text-left transition-colors hover:bg-blue-50"
                >
                  <div className="flex items-center gap-2">
                    <MaterialIcon name={result.lawName ? "gavel" : "description"} className="!text-[16px] text-blue-500" />
                    <span className="text-xs font-semibold text-slate-800">
                      {formatResultLabel(result)}
                    </span>
                    <span className="ml-auto text-[10px] text-slate-400">
                      相似度 {(result.score * 100).toFixed(0)}%
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 pl-6 text-[11px] leading-relaxed text-slate-500">
                    {result.snippet}
                  </p>
                </button>
              ))}
            </div>
          </div>
        )}

        {showDropdown && query.trim() && results.length === 0 && !isSearching && (
          <div className="absolute right-0 top-full mt-2 w-72 rounded-xl border border-slate-200 bg-white p-4 text-center shadow-lg">
            {isEmpty ? (
              <>
                <MaterialIcon name="folder_off" className="!text-3xl text-amber-300" />
                <p className="mt-2 text-xs font-semibold text-slate-700">知识库为空</p>
                <p className="text-[10px] text-slate-400">请先在法律知识库页面上传法律文件</p>
              </>
            ) : (
              <>
                <MaterialIcon name="search_off" className="!text-3xl text-slate-300" />
                <p className="mt-2 text-xs text-slate-500">未找到相关法条</p>
                <p className="text-[10px] text-slate-400">尝试换个关键词搜索</p>
              </>
            )}
          </div>
        )}
      </div>
    </header>
  );
};

export default TopHeader;
