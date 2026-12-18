/**
 * 搜索链的 API 客户端
 *
 * 「一个输入框 → 需求卡 → 用户确认 → 搜池子 → 结果卡（带出口）」
 * 设计稿：~/私人/思考/项目/SuperOPCHub-搜索设计-v1.md
 */

import { getToken } from "./auth";

export type SiteChoice = { record_id: string; role: string };

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

/** 从用户粘的网址里读到的东西。⚠️ 读不到也是合法结果（read_ok=false）。 */
export interface SiteEvidence {
  url: string;
  title: string;
  /** AI 怎么理解这个站（是谁的、在做什么） */
  reading: string;
  /** 从站里摘到的事实 */
  signals: string[];
  read_ok: boolean;
  /** 读不到时的原因 */
  error: string;
}

/** 需求卡上的一条约束（任务定义） */
export interface Constraint {
  /** 作用维度：role / skill / location / budget / entity / evidence */
  field: string;
  value: string;
  kind: "must" | "prefer" | "exclude" | "verify";
  /** 用户原话里的依据 */
  evidence?: string;
  /** 能不能在站/池子里验证；false 表示只能当追问 */
  checkable: boolean;
}

/** 需求卡。用户确认 / 改过之后才拿去搜。 */
export interface DemandCard {
  service_city?: string;
  requester_sites?: { city_hint?: string; city_quote?: string; host: string; role: string; excerpt: string; error: string }[];
  requester_note?: string;
  /** 一句话：他在找一个什么样的人 */
  target: string;
  /** 可增删的标签 */
  keywords: string[];
  /** 硬条件（最多 3 条） */
  must?: Constraint[];
  /** 加分项 */
  prefer?: Constraint[];
  /** 明确不要的 */
  exclude?: Constraint[];
  /** 需要核实才能确认的 */
  verify?: Constraint[];
  /** 信息不足时的追问 */
  ask?: string[];
  /** 「人的标记」检索词：把甲方词翻译成当事人自己会写的词 */
  search_hints?: string[];
  /** 用户原话（后端回填，不是 AI 写的；只贴了网址时为空串） */
  evidence_from_text: string;
  /** 他粘了网址时才有 */
  evidence_from_site: SiteEvidence | null;
}

/** 结果卡。⚠️ 故意没有分数字段 —— 只给事实。 */
export interface Candidate {
  pages_read?: number;
  receipt?: string;
  origin?: MatchResponse["source"];
  id: string;
  name: string;
  role: string;
  /** 出口 */
  url: string;
  /** 事实，不是评价 */
  facts: string[];
  /** 他哪里对上了这张卡 */
  match_reason: string;
  /** 这条是「个人」还是「公司」还是「不确定」—— 只标注，不删除 */
  kind?: string;
  /** 从他站上公开读到的邮箱（读不到就是空数组，不编） */
  contact?: string[];
  /** 三态判决：符合 / 证据不足 / 不符合（reject 一般不会出现在结果里） */
  verdict?: "match" | "uncertain" | "reject";
  /** 逐条硬条件的判定 */
  checks?: { constraint: string; status: "yes" | "unknown" | "no"; evidence: string }[];
  /** verdict=uncertain 时，具体缺什么证据 */
  gaps?: string[];
  /** 抓取/入库时间（本地索引结果带，用来标「抓取于 …」） */
  updatedAt?: string;
}

export interface MatchResponse {
  trace_id?: string;
  candidates: Candidate[];
  /** 一个都没匹配上时的说明 */
  note: string;
  /** 那句免责：我没评价他们，你自己判断 */
  notice: string;
  /**
   * 用的是哪个池子。
   * `prod` = 只搜验证过的（上线该用这个）
   * `test` = 含抓来的（**只该在本地**）→ 界面上会显示一条横幅
   */
  pool: "prod" | "test";
  /** Agent 每一步做了什么（只有 /api/search/agent 会返回） */
  trace?: string[];
  /** 搜索源：local=本地索引 / pool=池内召回 / web=全网搜索 */
  source?: "local" | "pool" | "web";
  /** 这一轮的用户查询（反馈时带上，用于自进化归因） */
  query?: string;
}

/** FastAPI 的错误体是 {"detail": "..."}，取出来给用户看 */
async function readError(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (data?.detail) return String(data.detail);
  } catch {
    /* 不是 JSON，走下面的兜底 */
  }
  return `服务出错（${res.status}）`;
}

/**
 * 一句话（**可以带一个网址**）→ 需求卡。
 *
 * 选站时只传记录 ID 和角色，未选时由后端识别输入中的网址。
 * ⚠️ 后端这一步不落库。
 */
export async function fetchDemandCard(text: string, sites: SiteChoice[] = []): Promise<DemandCard> {
  const headers: Record<string,string> = { "Content-Type": "application/json" };
  if (sites.length) {
    const token = getToken();
    if (!token) throw new Error("请先登录后再选择网站");
    headers.Authorization = "Bearer " + token;
  }
  const res = await fetch(`${API_BASE}/api/search/demand`, {
    method: "POST",
    headers,
    body: JSON.stringify(sites.length ? { text, sites } : { text }),
  });
  if (!res.ok) throw new Error(await readError(res));
  const data = await res.json();
  // An empty server default is not an explicit choice to search nationwide.
  const card = data.card as DemandCard;
  if (!card.service_city) delete card.service_city;
  return card;
}

/** 用户确认过的需求卡 → 候选卡 */
export async function searchMatches(card: DemandCard): Promise<MatchResponse> {
  const res = await fetch(`${API_BASE}/api/search/match`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ card }),
  });
  if (!res.ok) throw new Error(await readError(res));
  return (await res.json()) as MatchResponse;
}

/**
 * 需求卡 → **Agent 自己去搜、去读、去判断** → 候选卡。
 *
 * 和 `searchMatches` 的区别：
 *   - searchMatches：池子全量塞给模型，一次精排（池子一大就塞不进去）
 *   - searchMatchesAgent：先召回、再读站、再判断，模型决定"看什么"
 *
 * 返回里多一个 `trace`：Agent 每一步做了什么，界面上可以展开看。
 */
export async function searchMatchesAgent(card: DemandCard): Promise<MatchResponse> {
  const res = await fetch(`${API_BASE}/api/search/agent`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ card }),
  });
  if (!res.ok) throw new Error(await readError(res));
  return (await res.json()) as MatchResponse;
}

/**
 * 同 `searchMatchesAgent`，但**每一步实时回调** `onStep`。
 *
 * 后端是 SSE（`text/event-stream`），事件有三种：
 *   {type:"step",   text}   —— 第 N 步做了什么，立刻推给界面
 *   {type:"result", data}   —— 最终结果（和 /api/search/agent 的响应一样）
 *   {type:"error",  message}
 *
 * 为什么要它：一次搜索 20~30 秒，只转圈的话用户不知道它在干活。
 */
export async function searchMatchesAgentStream(
  card: DemandCard,
  onStep: (text: string) => void,
): Promise<MatchResponse> {
  const res = await fetch(`${API_BASE}/api/search/agent/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ card }),
  });
  if (!res.ok || !res.body) throw new Error(await readError(res));

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let result: MatchResponse | null = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });

    // SSE：事件之间用空行分隔
    const chunks = buf.split("\n\n");
    buf = chunks.pop() ?? "";
    for (const chunk of chunks) {
      const line = chunk.trim();
      if (!line.startsWith("data:")) continue;
      let payload: { type: string; text?: string; data?: MatchResponse; message?: string };
      try {
        payload = JSON.parse(line.slice(5).trim());
      } catch {
        continue;
      }
      if (payload.type === "step" && payload.text) onStep(payload.text);
      else if (payload.type === "result" && payload.data) result = payload.data;
      else if (payload.type === "error") throw new Error(payload.message ?? "搜索失败");
    }
  }

  if (!result) throw new Error("搜索没有返回结果");
  return result;
}


/** 本地索引（自研搜索）返回的一条 */
interface LocalHit {
  host: string;
  url: string;
  name: string;
  role: string;
  skills: string;
  industry: string;
  filing: string;
  has_agent: string;
  status: string;
  snippet: string;
  summary?: string;
  emails?: string[];
  score: number | null;
  updated_at?: string;
}

/**
 * 本地索引检索 —— 走我们自己的 `/api/search/local`。
 *
 * ⚠️ 和 `searchMatchesAgentStream` 的分工：
 *   先查本地（毫秒级、不花钱）；本地不够才去全网（慢、要额度）。
 *   这就是「画像缓存优先」的第一版。
 */
/**
 * 把「摘要 + 片段」整理成两行事实。
 *
 * 实测踩的坑：片段是「摘要 + 正文」拼出来的，卡片上会看到同一句话连着出现两遍，
 * 第二遍后面还拖着导航文字（「关于我 - xxx's Blog Run git clone https://…」）。
 * 所以：片段里如果已经包含摘要，就把摘要那一段剪掉，剩下的太短就整条不要。
 */
function factsOf(summary?: string, snippet?: string): string[] {
  const a = (summary || "").trim();
  let b = (snippet || "").trim();
  if (a && b) {
    if (b.startsWith(a)) b = b.slice(a.length);
    else if (b.includes(a)) b = b.replace(a, " ");
  }
  b = b.replace(/^[\s·，。、,.:：\-–—|]+/, "").replace(/\s+/g, " ").trim();
  return [a, b.length >= 8 ? b : ""].filter(Boolean).slice(0, 2);
}

export async function searchLocal(q: string, size = 8): Promise<MatchResponse> {
  const params = new URLSearchParams({ q, size: String(size) });
  const res = await fetch(`${API_BASE}/api/search/local?${params}`);
  if (!res.ok) throw new Error(await readError(res));
  const data = await res.json();
  const items: LocalHit[] = data.items ?? [];

  const candidates: Candidate[] = items.map((it) => ({
    id: it.host,
    name: it.name || it.host,
    role: it.role || "",
    url: it.url,
    // ⭐ 两段分开：第一行是「他是谁」（档案摘要），第二行是「命中的原文片段」。
    //    之前只给片段，客户看到的常常是一句技术笔记（「…读取密钥…」），不像证据。
    facts: factsOf(it.summary, it.snippet),
    match_reason: "",
    kind: it.filing === "company" ? "公司" : it.filing === "personal" ? "个人" : "",
    // ⭐ 像搜索引擎一样只展示公开网页摘要 + 原站链接：**不把邮箱抽到卡片上**
    //    （甲方自己点进原站去联系，平台不代连、不导流联系方式）
    contact: [],
    updatedAt: it.updated_at || "",
  }));

  return {
    candidates,
    note: candidates.length
      ? ""
      : "没有找到相关的人，可以换个说法，或者去全网搜一次。",
    notice: "内容来自公开网页，平台只做索引，以原站为准；沟通和交易由双方自行负责。",
    pool: "test",
    source: "local",
    trace_id: data.trace_id,
    query: q,
  };
}


/** 反馈：一条结果对不对。这是自进化唯一的输入。 */
export interface FeedbackPayload {
  trace_id?: string;
  actor?: string;
  query?: string;
  host?: string;
  ok: boolean;
  wanted?: string;
  reason?: string;
  /** recall / ranking / tag / extract / parse / unknown */
  attribution?: string;
  mode?: string;
  results?: string[];
}

export async function sendFeedback(p: FeedbackPayload): Promise<void> {
  const response = await fetch(`${API_BASE}/api/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(p),
  });
  if (!response.ok) throw new Error(await readError(response));
}


/** 上传一份需求材料，拿回抽好的纯文本（塞进输入框）。 */
export interface UploadResult {
  ok: boolean;
  filename: string;
  chars: number;
  text: string;
  note: string;
}

export async function uploadAttachment(file: File): Promise<UploadResult> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_BASE}/api/upload`, { method: "POST", body: form });
  if (!res.ok) throw new Error(await readError(res));
  return (await res.json()) as UploadResult;
}
