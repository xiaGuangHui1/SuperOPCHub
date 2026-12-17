/**
 * 「我的站」的本地记忆 + 登记记录的类型。
 *
 * ⚠️ 存在浏览器本地（localStorage）—— **没有登录，没有账号系统**。
 *    这是有意的：登记不该要求注册。乙方只是想被找到，不是想用这个产品。
 *    代价：换浏览器 / 清缓存就没了，得重新登记。
 *
 * ⚠️ 本地只记 `id`，**状态以服务端为准**（`GET /api/records/{id}`）——
 *    因为验证状态会变（提交时 verified=false，挂码验证后才 true）。
 *
 * 所有访问都包在 try 里 —— localStorage 在隐私模式或被禁时会**抛异常**。
 */

export const MY_SITE_KEY = "my_site_v1";

/**
 * 他愿意以什么目的被联系（第 3 层的一种写法）。
 *
 *   "interest"  只接受非商业交流（一起玩 / 交流 / 同好）—— **默认**
 *   "business"  也接受商业合作（要能签约开票 → 需要工商资质）
 *
 * ⚠️ 默认是 `["interest"]`，最保守的那个 ——
 *    「接受商业合作」是个额外声明，没勾的人不该被默认成"可以谈生意"。
 */
export type Intent = "interest" | "business";

/** 一条登记记录（对应后端 `db/records.py` 的形状）。 */
export interface MySiteRecord {
  id: string;
  url: string;
  /** 他写的：你现在在想做什么（第 3 层，站上读不到） */
  looking_for: string;
  /** 愿意以什么目的被联系 */
  intents: Intent[];
  /** 挂码验证通过了没 */
  verified: boolean;
  /** 要挂到网站页脚的校验码 */
  verify_token: string;
  verified_at: string | null;
  /** 站名 —— 验证时从站点 <title> 读回来的，他不用填 */
  name: string;
  /** 站点 icon（验证时从 <link rel="icon"> 读回来的；旧的记录可能没有） */
  logo?: string;
  /** 从他站上读到的邮箱（验证时抓的）—— 回答「联系谁」 */
  emails?: string[];
  created_at: string;
  updated_at?: string;
  _source?: string;
  /** 要挂到页脚的那段代码 —— 服务端拼好给的，前端不自己拼 */
  snippet?: string;
}

/** 只存 id —— 状态去服务端拿，免得本地这份过期。 */
export function readMySiteId(): string {
  try {
    return localStorage.getItem(MY_SITE_KEY) || "";
  } catch {
    return "";
  }
}

/**
 * **公开**资料页 `/p/<id>` 能看到的字段。
 *
 * ⚠️ 和 `MySiteRecord` 是**两个东西**，别混：
 *    `MySiteRecord`  给站主自己看（含 `verify_token`，他要拿那个去挂码）
 *    `PublicProfile` 给外面看（**没有 verify_token**，后端那层就挡掉了）
 */
export interface PublicProfile {
  id: string;
  url: string;
  name: string;
  looking_for: string;
  /** 愿意以什么目的被联系 */
  intents: Intent[];
  /**
   * ⭐ 从他**自己的站上**读到的邮箱 —— 回答「联系谁」。
   *
   * ⚠️ 不是他填的（填的可能是假的）。验证通过 = 站是他的 = 站上写的就是他的。
   * 可能为空（站上没留邮箱 / Cloudflare 混淆了）。
   */
  emails: string[];
  verified: boolean;
  verified_at: string | null;
}

export function saveMySiteId(id: string): void {
  try {
    localStorage.setItem(MY_SITE_KEY, id);
  } catch {
    /* 存不了就算，不打断流程 */
  }
}

export function clearMySite(): void {
  try {
    localStorage.removeItem(MY_SITE_KEY);
  } catch {
    /* 同上 */
  }
}
