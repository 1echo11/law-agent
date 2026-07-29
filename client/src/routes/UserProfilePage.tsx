import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { ChatSession } from "../api";
import { getFavorites, removeFavorite, type FavoriteArticle } from "../api/favorite.api";
import { loadChatSessions } from "../workservice/chatWorkservice";
import { getOrCreateUserId } from "../workservice/uploadWorkservice";
import MaterialIcon from "../components/common/MaterialIcon";

type TabKey = "history" | "favorites";

const UserProfilePage = () => {
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = useState<TabKey>("history");
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [favorites, setFavorites] = useState<FavoriteArticle[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    async function loadData() {
      setIsLoading(true);
      try {
        if (activeTab === "history") {
          const data = await loadChatSessions();
          if (!cancelled) setSessions(data);
        } else {
          const data = await getFavorites(getOrCreateUserId());
          if (!cancelled) setFavorites(data);
        }
      } catch {
        // ignore
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    }

    void loadData();
    return () => { cancelled = true; };
  }, [activeTab]);

  async function handleRemoveFavorite(fav: FavoriteArticle) {
    try {
      await removeFavorite(getOrCreateUserId(), fav.lawName, fav.articleNumber);
      setFavorites((current) => current.filter((f) => f.id !== fav.id));
    } catch {
      // ignore
    }
  }

  function formatDate(isoDate: string) {
    const date = new Date(isoDate);
    return date.toLocaleDateString("zh-CN", { month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }

  const tabClass = (tab: TabKey) =>
    `px-4 py-2 text-sm font-semibold transition-colors ${
      activeTab === tab
        ? "border-b-2 border-black text-black"
        : "text-slate-400 hover:text-slate-600"
    }`;

  return (
    <section className="min-h-[calc(100vh-4rem)] px-6 pb-24 pt-4 md:px-10 md:pb-10 md:pt-4">
      <div className="mx-auto max-w-3xl">
        <h1 className="font-headline mb-6 text-2xl font-bold tracking-tight text-black">我的档案</h1>

        {/* Tab 切换 */}
        <div className="mb-6 flex gap-4 border-b border-slate-100">
          <button className={tabClass("history")} onClick={() => setActiveTab("history")}>
            <span className="flex items-center gap-1.5">
              <MaterialIcon name="history" className="!text-[18px]" />
              咨询历史
            </span>
          </button>
          <button className={tabClass("favorites")} onClick={() => setActiveTab("favorites")}>
            <span className="flex items-center gap-1.5">
              <MaterialIcon name="bookmark" className="!text-[18px]" />
              收藏法条
            </span>
          </button>
        </div>

        {isLoading && (
          <div className="py-16 text-center text-sm text-slate-400">正在加载...</div>
        )}

        {/* 咨询历史 */}
        {!isLoading && activeTab === "history" && (
          <div className="space-y-2">
            {sessions.length === 0 ? (
              <div className="py-16 text-center text-sm text-slate-400">暂无咨询记录</div>
            ) : (
              sessions.map((session) => (
                <button
                  key={session.id}
                  onClick={() => navigate("/chat")}
                  className="flex w-full items-center gap-3 rounded-lg px-4 py-3 text-left transition-colors hover:bg-slate-50"
                >
                  <MaterialIcon name="description" className="!text-slate-300" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-slate-800">{session.title || "新对话"}</p>
                    <p className="text-[11px] text-slate-400">{formatDate(session.createdAt)} · {session.messageCount} 条消息</p>
                  </div>
                  <MaterialIcon name="chevron_right" className="!text-slate-300" />
                </button>
              ))
            )}
          </div>
        )}

        {/* 收藏法条 */}
        {!isLoading && activeTab === "favorites" && (
          <div className="space-y-3">
            {favorites.length === 0 ? (
              <div className="py-16 text-center">
                <MaterialIcon name="bookmark_border" className="!text-4xl text-slate-200" />
                <p className="mt-2 text-sm text-slate-400">暂无收藏的法条</p>
                <p className="text-[11px] text-slate-300">在聊天中点击引用法条旁的收藏按钮即可添加</p>
              </div>
            ) : (
              favorites.map((fav) => (
                <div key={fav.id} className="rounded-xl border border-slate-100 bg-white p-4 shadow-sm">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2">
                      <MaterialIcon name="gavel" className="!text-[16px] text-blue-500" />
                      <span className="text-sm font-semibold text-slate-800">
                        《{fav.lawName}》{fav.chapter ? ` ${fav.chapter}` : ""}{fav.articleNumber ? ` ${fav.articleNumber}` : ""}
                      </span>
                    </div>
                    <button
                      onClick={() => void handleRemoveFavorite(fav)}
                      className="rounded-lg p-1.5 text-slate-300 transition-colors hover:bg-rose-50 hover:text-rose-500"
                      title="取消收藏"
                    >
                      <MaterialIcon name="bookmark_remove" className="!text-[18px]" />
                    </button>
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-slate-500">{fav.snippet}</p>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </section>
  );
};

export default UserProfilePage;
