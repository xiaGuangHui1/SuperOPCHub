#!/usr/bin/env node
/**
 * 把本地后端的公开数据导出成静态 JSON —— 给线上的 Vercel 用。
 *
 * 为什么需要它：
 *   线上一是没有后端；二是**不该有**。
 *   公开的东西（谁登记了、有哪些项目）本来就是"给人看的"，
 *   做成静态文件最省事：免费、0 运维、不会被刷。
 *
 * ⚠️ **只导出该给外面看的字段** ——
 *   · 只挑 `verified` 的人（抓来的那 1551 条不上）
 *   · 只走 `public_profile()` 的字段（**不含 verify_token**）
 *
 * 用法：pnpm export     （在 web/ 下跑）
 *      然后 pnpm build，public/data/ 会被原样拷进 dist/
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB_DIR = path.resolve(__dirname, "..");
const API_DATA = path.resolve(WEB_DIR, "..", "api", "data");
const OUT_DIR = path.resolve(WEB_DIR, "public", "data");

const INTENT_INTEREST = "interest";
const INTENT_BUSINESS = "business";

/**
 * ⚠️ **Vercel 构建时跑不到这个脚本的"正常形态"** ——
 *    Vercel 只拿 `web/` 目录，`api/data/` 在它的上一级 → 不存在。
 *    那时【保留 `public/data/*.json` 不动】—— 那几个文件是**进仓库**的，
 *    就是线上该用的那份。
 *
 *    ⚠️ **绝不能「读不到就导出空数组」** —— 那会静默把线上数据清空。
 *       这类"看起来成功了、其实清空了"的失败，比报错难查一百倍。
 *
 * 所以导出只在【本地、后端数据在】的时候跑：
 *     本地验证完一个人 → pnpm export → commit → Vercel 部署
 */
const RECORDS_FILE = path.join(API_DATA, "records.json");
const PROJECTS_FILE = path.join(API_DATA, "projects.json");

if (!fs.existsSync(RECORDS_FILE) && !fs.existsSync(PROJECTS_FILE)) {
  console.log(
    "⚠️  找不到 api/data/ —— 保留现有的 public/data/（Vercel 构建时的正常情况）",
  );
  process.exit(0);
}

function readJson(file) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf-8"));
  } catch {
    return [];
  }
}

/** 和后端 `records_db.normalize_intents()` 保持一致 —— 默认永远是 interest */
function normalizeIntents(raw) {
  if (!raw) return [INTENT_INTEREST];
  if (typeof raw === "string") raw = [raw];
  const cleaned = raw.filter((i) => i === INTENT_INTEREST || i === INTENT_BUSINESS);
  if (cleaned.includes(INTENT_BUSINESS) && !cleaned.includes(INTENT_INTEREST)) {
    cleaned.push(INTENT_INTEREST);
  }
  return cleaned.length ? cleaned : [INTENT_INTEREST];
}

/** 和后端 `records_db.public_profile()` 保持一致 —— **这个函数是一道门** */
function publicProfile(r) {
  return {
    id: r.id,
    url: r.url,
    name: r.name || "",
    looking_for: r.looking_for || "",
    intents: normalizeIntents(r.intents),
    /** ⭐ 从他站上读的邮箱 —— 回答「联系谁」 */
    emails: r.emails || [],
    verified: Boolean(r.verified),
    verified_at: r.verified_at || null,
  };
}

fs.mkdirSync(OUT_DIR, { recursive: true });

// ── 人 ──────────────────────────────────────────────
const records = readJson(RECORDS_FILE);
const people = records.filter((r) => r.verified).map(publicProfile);
fs.writeFileSync(
  path.join(OUT_DIR, "people.json"),
  JSON.stringify(people, null, 2),
  "utf-8",
);

// ── 项目 ────────────────────────────────────────────
const projects = readJson(PROJECTS_FILE);
fs.writeFileSync(
  path.join(OUT_DIR, "projects.json"),
  JSON.stringify(projects, null, 2),
  "utf-8",
);

// ── 报告 ────────────────────────────────────────────
console.log("导出到 web/public/data/");
console.log(`  people.json    ${people.length} 人（已过滤掉未验证的 ${records.length - people.length} 条）`);
console.log(`  projects.json  ${projects.length} 个项目`);

// ⚠️ 保险：确认没有把校验码带出去
const leaked = JSON.stringify(people).includes("verify_token");
if (leaked) {
  console.error("✗ 导出结果里出现了 verify_token —— 中止");
  process.exit(1);
}
console.log("  ✓ 没有 verify_token");
