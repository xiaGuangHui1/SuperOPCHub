/**
 * 下架 / 拒绝收录 接口客户端。
 *
 * 对应后端 POST /api/takedown（services/profiles/takedown.py）。
 */

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export interface TakedownResult {
  ok: boolean;
  status: "invalid" | "already_removed" | "blacklisted" | "pending";
  host?: string;
  message: string;
}

export async function submitTakedown(payload: {
  url: string;
  email?: string;
  reason?: string;
}): Promise<TakedownResult> {
  const res = await fetch(`${API_BASE}/api/takedown`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    let detail = `请求失败（${res.status}）`;
    try {
      const data = await res.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json();
}
