/**
 * Super OPC Hub API 客户端
 *
 * 连接到后端 FastAPI 服务，提供对话和匹配接口。
 */

import { supabase } from "./supabase";
import { getToken } from "./auth";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface DemandData {
  session_id: string;
  project_type: string;
  budget_min: number | null;
  budget_max: number | null;
  timeline: string;
  skills_required: string[];
  description: string;
  collaboration_mode: string;
  industry: string;
  service_expectations: string;
  is_complete: boolean;
  missing_fields: string[];
}

export interface MatchResult {
  id: string;
  name: string;
  avatar_url: string | null;
  role: string;
  description: string | null;
  skills: string[];
  match_rate: number;
  match_reasons: string[];
  is_available: boolean;
}

export interface ChatResponse {
  session_id: string;
  assistant_message: string;
  demand_profile: DemandData | null;
  matches: MatchResult[];
  is_matching_complete: boolean;
}

async function getAuthHeaders(): Promise<Record<string, string>> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };

  try {
    const { data } = await supabase.auth.getSession();
    if (data.session?.access_token) {
      headers["Authorization"] = `Bearer ${data.session.access_token}`;
    }
  } catch {
    // 未登录时不附加 token
  }

  return headers;
}

export async function sendChatMessage(
  sessionId: string,
  messages: ChatMessage[],
  userId?: string,
): Promise<ChatResponse> {
  const headers = await getAuthHeaders();

  const response = await fetch(`${API_BASE}/api/chat-v2`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      session_id: sessionId,
      messages,
      user_id: userId,
    }),
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`API error ${response.status}: ${errorText}`);
  }

  return response.json() as Promise<ChatResponse>;
}

/**
 * 登记 + 验证。
 *
 * 字段说明见后端 `db/records.py`：
 * 只有两个字段 —— 地址 + 「你现在在想做什么」。
 * 其余（名称/角色/技能/GitHub）站上都能读，不重复收。
 */
export interface RegisterSubmit {
  url: string;
  looking_for: string;
  /** 愿意以什么目的被联系 —— 默认 `["interest"]` */
  intents: import("./mySite").Intent[];
}

export interface RegisterResponse {
  record: import("./mySite").MySiteRecord;
  /** 要挂到他网站页脚的那段代码 */
  snippet: string;
}

/** 提交登记（**还没验证**）→ 拿到那段要挂的代码（要登录；记录绑定到当前账号） */
export async function submitRecord(record: RegisterSubmit): Promise<RegisterResponse> {
  const token = getToken();
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const response = await fetch(`${API_BASE}/api/records`, {
    method: "POST",
    headers,
    body: JSON.stringify(record),
  });
  if (!response.ok) {
    throw new Error(await readErrorDetail(response));
  }
  return (await response.json()) as RegisterResponse;
}

export interface MyRecordItem {
  record: import("./mySite").MySiteRecord;
  snippet: string;
}

/** 当前账号名下的所有认证记录（一个账号可以有多个网站） */
export async function fetchMyRecords(): Promise<MyRecordItem[]> {
  const token = getToken();
  const response = await fetch(`${API_BASE}/api/me/records`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok) {
    throw new Error(await readErrorDetail(response));
  }
  const data = (await response.json()) as { records: MyRecordItem[] };
  return data.records || [];
}

/** 挂好代码之后点验证：我们抓他的站，看那段代码在不在 */
export async function verifyRecord(id: string): Promise<{ record: import("./mySite").MySiteRecord }> {
  const response = await fetch(`${API_BASE}/api/records/verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id }),
  });
  if (!response.ok) {
    throw new Error(await readErrorDetail(response));
  }
  return (await response.json()) as { record: import("./mySite").MySiteRecord };
}

/** 按 id 读一条登记（「我的」靠它刷新验证状态）—— **含 verify_token**，只给站主自己 */
export async function fetchRecord(id: string): Promise<import("./mySite").MySiteRecord> {
  const response = await fetch(`${API_BASE}/api/records/${id}`);
  if (!response.ok) {
    throw new Error(await readErrorDetail(response));
  }
  return (await response.json()) as import("./mySite").MySiteRecord;
}

/**
 * 读**公开**资料页 `/p/<id>` —— 徽章点进来的地方。**不用登录。**
 *
 * ⚠️ 数据里**没有 verify_token**（后端那层挡掉了）。
 * ⚠️ 线上没有后端 → 从静态的 `data/people.json` 里找。
 */
export async function fetchPublicProfile(id: string): Promise<import("./mySite").PublicProfile> {
  return fetchReadOnly<import("./mySite").PublicProfile>(
    `/api/p/${id}`,
    "/data/people.json",
    (data) => {
      // ⚠️ 两种形状：后端 `/api/p/{id}` 返回**单个对象**；
      //    静态 `people.json` 是**全量数组**（要从数组里按 id 找）。
      //    以前这里只按数组处理 → API 成功时 list.find 抛 TypeError →
      //    被 catch 吞掉落进静态兜底 → 静态文件不在 → "Unexpected token '<'"。
      if (Array.isArray(data)) {
        const found = (data as import("./mySite").PublicProfile[]).find((p) => p.id === id);
        if (!found) throw new Error("没有这个人");
        return found;
      }
      return data as import("./mySite").PublicProfile;
    },
  );
}

/**
 * 网站墙 —— **只列已验证的**（后端 `/api/wall` 就只给这些）。
 *
 * ⚠️ 抓来的那些**不在里面** —— 他们不知道自己在池子里。
 * ⚠️ 线上没有后端 → 读静态的 `data/people.json`。
 */
export async function fetchWall(): Promise<import("./mySite").PublicProfile[]> {
  return fetchReadOnly<import("./mySite").PublicProfile[]>("/api/wall", "/data/people.json");
}

/** FastAPI 的错误体是 {"detail": "..."}，取出来给用户看 */
async function readErrorDetail(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (data?.detail) return String(data.detail);
  } catch {
    /* 不是 JSON，走兜底 */
  }
  return `服务出错（${res.status}）`;
}

/**
 * **只读数据**：先调后端，失败就读静态文件。
 *
 *     本地   后端在   →  实时数据
 *     线上   没有后端  →  静态数据（由 `pnpm export` 从 api/data/ 导出的）
 *
 * ⚠️ 故意**不用环境变量判断** —— 试一下就知道。
 *    环境变量会忘（上线时没设 = 悄悄走错分支），而"连不上"是个事实。
 *
 * ⚠️ 只有【只读】用这个。写操作（登记/发项目/搜索）没有静态兜底 ——
 *    那些本来就得有后端。
 */
export async function fetchReadOnly<T>(
  apiPath: string,
  staticPath: string,
  pick?: (data: unknown) => T,
): Promise<T> {
  try {
    const res = await fetch(`${API_BASE}${apiPath}`);
    if (res.ok) {
      const data = await res.json();
      return (pick ? pick(data) : data) as T;
    }
    // 后端明确答复了 4xx + JSON（如 404「没有这个人」）—— 这是答案，不再兜底
    if (
      res.status >= 400 &&
      res.status < 500 &&
      (res.headers.get("content-type") || "").includes("json")
    ) {
      return Promise.reject(new Error(await readErrorDetail(res)));
    }
  } catch {
    /* 连不上后端 / 响应不是 JSON → 走静态 */
  }

  const res = await fetch(staticPath);
  if (!res.ok) throw new Error("读不到数据");
  let data: unknown;
  try {
    data = await res.json();
  } catch {
    // 静态文件不在时，nginx 的 try_files 会兜底回 index.html（200 + text/html）——
    // 别把 "Unexpected token '<'" 这种原始报错甩给用户
    throw new Error("读不到数据");
  }
  return (pick ? pick(data) : data) as T;
}
