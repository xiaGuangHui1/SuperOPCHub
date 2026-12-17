/**
 * 账号前端客户端 —— 邮箱 + 密码（对应后端 /api/auth/*）。
 * token 存在 localStorage（没有登录时什么都不存）。
 */

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
const TOKEN_KEY = "opc_auth_token_v1";

export interface AuthUser {
  id: string;
  /** 平台唯一 ID（给人看的，形如 OPC-3F7A2B） */
  uid?: string;
  email: string;
  created_at?: string;
}

export function getToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

function saveToken(token: string) {
  try {
    localStorage.setItem(TOKEN_KEY, token);
  } catch {
    /* 存不了就算了 */
  }
}

function clearToken() {
  try {
    localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* 同上 */
  }
}

async function readError(res: Response): Promise<string> {
  try {
    const d = await res.json();
    if (d && d.detail) return typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail);
  } catch {
    /* ignore */
  }
  return `请求失败（${res.status}）`;
}

async function doAuth(path: "register" | "login", email: string, password: string): Promise<AuthUser> {
  const res = await fetch(`${API_BASE}/api/auth/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) throw new Error(await readError(res));
  const data = (await res.json()) as { token: string; user: AuthUser };
  saveToken(data.token);
  return data.user;
}

export const authRegister = (email: string, password: string) => doAuth("register", email, password);
export const authLogin = (email: string, password: string) => doAuth("login", email, password);

export async function authMe(): Promise<AuthUser | null> {
  const token = getToken();
  if (!token) return null;
  try {
    const res = await fetch(`${API_BASE}/api/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) {
      clearToken();
      return null;
    }
    const data = (await res.json()) as { user: AuthUser };
    return data.user;
  } catch {
    return null;
  }
}

export async function authLogout(): Promise<void> {
  const token = getToken();
  clearToken();
  if (!token) return;
  try {
    await fetch(`${API_BASE}/api/auth/logout`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
  } catch {
    /* ignore */
  }
}
