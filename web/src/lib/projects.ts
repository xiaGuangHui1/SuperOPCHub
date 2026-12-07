/**
 * 「同行」—— 项目墙的 API 客户端。
 *
 * 和「登记」是两件事：
 *   登记 = 关于【人】（这个站是谁的，他愿意被找到）
 *   项目 = 关于【事】（在做什么、卡在哪、谁愿意一起）
 */

import { fetchReadOnly } from "./api";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export interface Project {
  id: string;
  name: string;
  /** 这是什么（是什么 + 在做什么） */
  what: string;
  /** 现在到哪了（进展 + 下一步） */
  where: string;
  /** ⭐ 卡在哪 —— 最值钱的一栏，第 3 层，公网搜不到 */
  stuck: string;
  /** 怎么加入 */
  join: string;
  /** 参与人 */
  by: string;
  /** 项目主页 / 我的站 */
  url: string;
  /**
   * 代码仓库 —— 「想了解这个项目的人」该去的地方。
   *
   * ⚠️ 如果填了但仓库是私有的，**比不填更糟**（点进去 404 = 不可信）。
   */
  repo: string;
  /**
   * ⭐ 从他那个链接上读到的邮箱 —— 回答「怎么联系他」。
   * ⚠️ 不是他填的（发项目时后端从他给的链接上抓的）。
   * 可能为空（站上没留邮箱）。
   */
  emails: string[];
  created_at: string;
}

/**
 * 提交时传什么。
 *
 * ⚠️ **不含 `emails`** —— 那个是后端从 `url` 上抓的，不是用户填的。
 */
export type ProjectSubmit = Omit<Project, "id" | "created_at" | "emails">;

async function readError(res: Response): Promise<string> {
  try {
    const data = await res.json();
    // FastAPI 的校验错误是数组，取第一条的 msg
    if (Array.isArray(data?.detail)) {
      return data.detail[0]?.msg ? String(data.detail[0].msg) : "提交的内容不完整";
    }
    if (data?.detail) return String(data.detail);
  } catch {
    /* 不是 JSON，走兜底 */
  }
  return `服务出错（${res.status}）`;
}

export async function fetchProjects(): Promise<Project[]> {
  // 先调后端；失败就读静态文件（线上没有后端）
  return fetchReadOnly<Project[]>("/api/projects", "/data/projects.json");
}

export async function createProject(p: ProjectSubmit): Promise<Project> {
  const res = await fetch(`${API_BASE}/api/projects`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(p),
  });
  if (!res.ok) throw new Error(await readError(res));
  return (await res.json()) as Project;
}
