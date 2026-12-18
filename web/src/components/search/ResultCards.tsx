/**
 * 结果区 —— 放在**对话框下方**（原来的 OPCMatchCard 就在这个位置）。
 *
 * 设计稿 §5 的两条硬规矩：
 *  - **只给事实，不给分数**（旧卡上那个"匹配度 87%"是假精度）
 *  - **必须能点出去**（去他的站）—— 没有它，"中介"这个词就不成立
 *
 * ⚠️ 和「需求卡」不同：需求卡是对话里的一条消息；**结果在对话外面**。
 */

import { useState } from "react";
import { Link } from "react-router-dom";

import { sendFeedback } from "@/lib/search";
import { FaExternalLinkAlt } from "react-icons/fa";
import { motion } from "framer-motion";
import type { Candidate, MatchResponse } from "@/lib/search";

/** 从 url 里取一个好看的域名 */
export function hostOf(url: string): string {
  try {
    return new URL(url).host.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function KindBadge({ kind }: { kind?: string }) {
  if (!kind) return null;
  const style =
    kind === "个人"
      ? "bg-green-400/10 text-green-300 border-green-400/20"
      : kind === "公司"
        ? "bg-secondary text-secondary-foreground border-border"
        : "bg-amber-400/10 text-amber-300 border-amber-400/20";
  return (
    <span className={`shrink-0 text-xs px-1.5 py-0.5 rounded border ${style}`}>
      {kind}
    </span>
  );
}

function VerdictBadge({ verdict }: { verdict?: string }) {
  if (!verdict) return null;
  if (verdict === "match") {
    return (
      <span className="shrink-0 text-xs px-1.5 py-0.5 rounded border bg-green-400/10 text-green-300 border-green-400/20">
        有相关证据
      </span>
    );
  }
  if (verdict === "uncertain") {
    return (
      <span className="shrink-0 text-xs px-1.5 py-0.5 rounded border bg-amber-400/10 text-amber-300 border-amber-400/20">
        证据不足
      </span>
    );
  }
  return null;
}

/**
 * 一条结果对不对 —— 自进化的唯一输入。
 *
 * ⚠️ 只让用户点一次：反复点会污染归因（同一个站被同一句话否十次，
 *    在统计里和「十个不同的人都觉得它不对」长得一样）。
 */
function browserKey() {
  const key = "soh-feedback-id";
  const id = localStorage.getItem(key) || crypto.randomUUID();
  localStorage.setItem(key, id);
  return id;
}

function FeedbackRow({ host, traceId }: { host: string; traceId?: string }) {
  const [state, setState] = useState("ready");
  if (!traceId) return null;
  if (state === "done") return <p className="text-xs text-primary">已记录，谢谢反馈</p>;
  async function vote(attribution: string) {
    setState("sending");
    try {
      await sendFeedback({ trace_id: traceId, actor: browserKey(), host, ok: attribution === "match", attribution });
      setState("done");
    } catch {
      setState("error");
    }
  }
  return <div className="mt-3 flex flex-wrap gap-3 text-xs text-secondary-foreground" aria-live="polite">
    {state === "error" && <span>未提交，请重试或重新搜索</span>}
    {Object.entries({ match: "符合需求", ranking: "不相关", extract: "证据不足", tag: "分类错误" }).map(([key, label]) =>
      <button type="button" className="hover:underline hover:text-primary" disabled={state === "sending"}
        key={key} onClick={() => vote(key)}>{label}</button>)}
    <Link to="/about#feedback" target="_blank" rel="noopener" className="underline">反馈用途</Link>
  </div>;
}

function CandidateCard({ c, index, traceId }: { c: Candidate; index: number; traceId?: string }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: Math.min(index, 5) * 0.06 }}
      className="hub-result bg-card rounded-2xl border border-border p-5 sm:p-6 flex flex-col"
    >
      <div className="mb-3">
        <div className="flex items-center gap-1.5 flex-wrap">
          <h4 className="font-bold text-foreground text-base sm:text-lg">{c.name || "未提供名称"}</h4>
          <VerdictBadge verdict={c.verdict} />
          <KindBadge kind={c.kind} />
        </div>
        {c.role && <p className="text-xs sm:text-sm text-muted-foreground">{c.role}</p>}
      </div>

      {c.facts.length > 0 && (
        <div className="mb-3">
          <p className="text-xs font-semibold text-muted-foreground mb-1.5">作品与经历</p>
          <ul className="space-y-1">
            {c.facts.map((f, i) => (
              <li
                key={i}
                // 长 URL / 长串会顶破卡片：允许任意处断行，并且最多三行
                className="text-xs sm:text-sm text-foreground leading-relaxed line-clamp-3 [overflow-wrap:anywhere]"
              >
                · {f}
              </li>
            ))}
          </ul>
        </div>
      )}

      {c.match_reason && (
        <div className="bg-accent rounded-lg p-2.5 mb-4">
          <p className="text-sm text-primary leading-relaxed">{c.match_reason}</p>
        </div>
      )}

      {c.verdict === "uncertain" && c.gaps && c.gaps.length > 0 && (
        <div className="bg-amber-400/10 border border-amber-400/20 rounded-lg p-2.5 mb-4">
          <p className="text-xs font-semibold text-amber-300 mb-1">还缺这些证据</p>
          <ul className="space-y-0.5">
            {c.gaps.map((g, i) => (
              <li key={i} className="text-xs text-amber-300 leading-relaxed">
                · {g}
              </li>
            ))}
          </ul>
        </div>
      )}

      <FeedbackRow host={c.id} traceId={traceId} />

      {/* 来源标注 —— 像搜索引擎一样标出这条信息从哪来、什么时候抓的 */}
      {c.url && (
        <p className="mt-3 mb-2 text-xs text-muted-foreground [overflow-wrap:anywhere]">
          {c.origin === "local" ? "本地索引" : c.origin === "web" ? "全网搜索" : "站内资料"} · {hostOf(c.url)}
          {c.updatedAt ? ` · 索引记录于 ${c.updatedAt.slice(0, 10)}` : ""}
        </p>
      )}

      {/* ⭐ 出口 —— 没有它，这张卡就是死的 */}
      <div className="mt-auto">
        {c.url ? (
          <a href={c.url} target="_blank" rel="noopener noreferrer" className="hub-outline">
              访问网站
              <FaExternalLinkAlt className="w-2.5 h-2.5" />
          </a>
        ) : (
          <p className="text-xs text-muted-foreground text-center py-2">（这个人没留网址）</p>
        )}
      </div>
    </motion.div>
  );
}

export function ResultCards({ data }: { data: MatchResponse }) {
  const { candidates, note, notice, trace, source } = data;
  const judged = candidates.filter((c) => c.verdict === "match" || c.verdict === "uncertain");
  const matchCount = candidates.filter((c) => c.verdict === "match").length;
  const uncertainCount = judged.length - matchCount;

  return (
    <div className="w-full max-w-5xl mx-auto mt-6 sm:mt-8 px-2 sm:px-6">
      {/* Agent 的轨迹 —— 默认收起，想看得见"它是怎么找的"再展开 */}
      {trace && trace.length > 0 && (
        <details className="mb-4 rounded-xl border border-border bg-card px-4 py-3">
          <summary className="text-xs text-muted-foreground cursor-pointer select-none">
            AI 怎么找的（{trace.length} 步 · 搜索源：
            {source === "web" ? "全网" : "池内"}）
          </summary>
          <ul className="mt-2 space-y-1">
            {trace.map((t, i) => (
              <li key={i} className="text-xs text-secondary-foreground leading-relaxed">
                {t}
              </li>
            ))}
          </ul>
        </details>
      )}

      {candidates.length === 0 ? (
        <div className="bg-card rounded-2xl shadow-lg border border-border p-6 sm:p-8 text-center">
          <p className="text-base sm:text-lg font-semibold text-foreground mb-2">
            没有找到相关的人
          </p>
          {note && (
            <p className="text-xs sm:text-sm text-muted-foreground leading-relaxed max-w-xl mx-auto">
              {note}
            </p>
          )}
          <p className="text-xs text-muted-foreground mt-4">
            在对话框里换一种说法，或者放宽一点条件，再说一次。
          </p>
        </div>
      ) : (
        <>
          <div className="text-center mb-4 sm:mb-6">
            <h3 className="text-lg sm:text-xl font-bold text-foreground mb-2">
              找到 {candidates.length} 个候选网站
            </h3>
            {judged.length > 0 && (
              <p className="text-xs text-muted-foreground mb-1">
                {matchCount} 个有相关证据
                {uncertainCount > 0 ? ` · ${uncertainCount} 个待核实` : ""}
              </p>
            )}
            {notice && <p className="text-muted-foreground text-xs sm:text-sm">{notice}</p>}
            {note && <p className="text-muted-foreground text-xs mt-1.5 max-w-2xl mx-auto">{note}</p>}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-6">
            {candidates.map((c, i) => (
              <CandidateCard key={(c.receipt ?? data.trace_id ?? "") + c.id} c={c} index={i} traceId={c.receipt ?? data.trace_id} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
