/*
 * HTTP 基础工具
 */

const BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${url}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options?.headers ?? {}),
    },
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(error.detail ?? `HTTP ${response.status}`);
  }

  return response.json() as Promise<T>;
}

export async function postJson<T, R>(url: string, body: T, options?: RequestInit): Promise<R> {
  return fetchJson<R>(url, {
    method: "POST",
    body: JSON.stringify(body),
    ...options,
  });
}
