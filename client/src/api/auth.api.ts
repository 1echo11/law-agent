/*
 * 认证 API（占位实现，auth 未在本项目中启用）
 */

export interface AuthUser {
  id: string;
  username: string;
  email?: string;
}

export interface AuthResult {
  token: string;
  user: AuthUser;
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:3001/v1";

export async function login(username: string, password: string): Promise<AuthResult> {
  const res = await fetch(`${API_BASE_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) throw new Error(`登录失败: ${res.status}`);
  return res.json() as Promise<AuthResult>;
}

export async function register(username: string, email: string, password: string): Promise<AuthResult> {
  const res = await fetch(`${API_BASE_URL}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, email, password }),
  });
  if (!res.ok) throw new Error(`注册失败: ${res.status}`);
  return res.json() as Promise<AuthResult>;
}

export async function getMe(): Promise<AuthUser> {
  const token = localStorage.getItem("rag.token");
  const res = await fetch(`${API_BASE_URL}/auth/me`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error(`获取用户信息失败: ${res.status}`);
  return res.json() as Promise<AuthUser>;
}
