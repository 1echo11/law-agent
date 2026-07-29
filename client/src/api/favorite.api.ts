/*
 * 收藏 API
 */

export interface FavoriteArticle {
  id: string;
  lawName: string;
  articleNumber?: string;
  chapter?: string;
  snippet: string;
  sourceFileId?: string;
  createdAt?: string;
}

export async function addFavorite(userId: string, payload: {
  lawName: string;
  articleNumber?: string;
  chapter?: string;
  snippet: string;
  sourceFileId?: string;
}): Promise<void> {
  const apiBaseUrl = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:3001/v1";
  const res = await fetch(`${apiBaseUrl}/favorites`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, ...payload }),
  });
  if (!res.ok) {
    throw new Error(`添加收藏失败: ${res.status}`);
  }
}

export async function getFavorites(userId: string): Promise<FavoriteArticle[]> {
  const apiBaseUrl = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:3001/v1";
  const res = await fetch(`${apiBaseUrl}/favorites?user_id=${encodeURIComponent(userId)}`);
  if (!res.ok) {
    throw new Error(`获取收藏失败: ${res.status}`);
  }
  const data = await res.json();
  return Array.isArray(data) ? data : Array.isArray(data.favorites) ? data.favorites : [];
}

export async function removeFavorite(userId: string, lawName: string, articleNumber?: string): Promise<void> {
  const apiBaseUrl = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:3001/v1";
  const params = new URLSearchParams({ user_id: userId, law_name: lawName });
  if (articleNumber) params.set("article_number", articleNumber);
  const res = await fetch(`${apiBaseUrl}/favorites?${params}`, { method: "DELETE" });
  if (!res.ok) {
    throw new Error(`删除收藏失败: ${res.status}`);
  }
}
