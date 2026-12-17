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
import { Button } from "@/components/ui/button";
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
      ? "bg-green-50 text-green-700 border-green-200"
      : kind === "公司"
        ? "bg-gray-100 text-gray-600 border-gray-200"
        : "bg-amber-50 text-amber-700 border-amber-200";
  return (
    <span className={`shrink-0 text-[10px] px-1.5 py-0.5 rounded border ${style}`}>
      {kind}
    </span>
  );
}

function VerdictBadge({ verdict }: { verdict?: string }) {
  if (!verdict || verdict === "match") {
    return (
      <span className="shrink-0 text-[10px] px-1.5 py-0.5 rounded border bg-green-50 text-green-700 border-green-200">
        符合
      </span>
    );
  }
  if (verdict === "uncertain") {
    return (
      <span className="shrink-0 text-[10px] px-1.5 py-0.5 rounded border bg-amber-50 text-amber-700 border-amber-200">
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
  if (state === "done") return <p className="text-xs text-teal-700">已记录，谢谢反馈</p>;
  async function vote(attribution: string) {
    setState("sending");
    try {
      await sendFeedback({ trace_id: traceId, actor: browserKey(), host, ok: attribution === "match", attribution });
      setState("done");
    } catch {
      setState("error");
    }
  }
  return <div className="mt-3 flex flex-wrap gap-3 text-xs text-gray-600" aria-live="polite">
    {state === "error" && <span>未提交，请重试或重新搜索</span>}
    {Object.entries({ match: "符合需求", ranking: "不相关", extract: "证据不足", tag: "分类错误" }).map(([key, label]) =>
      <button type="button" className="hover:underline hover:text-teal-700" disabled={state === "sending"}
        key={key} onClick={() => vote(key)}>{label}</button>)}
    <a href="/evolution.html" className="underline">反馈用途</a>
  </div>;
}

function CandidateCard({ c, index, traceId }: { c: Candidate; index: number; traceId?: string }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: index * 0.06 }}
      className="bg-white rounded-2xl shadow-lg border border-gray-100 p-4 sm:p-5 flex flex-col"
    >
      <div className="mb-3">
        <div className="flex items-center gap-1.5 flex-wrap">
          <h4 className="font-bold text-gray-900 text-base sm:text-lg">{c.name || "（没写名字）"}</h4>
          <VerdictBadge verdict={c.verdict} />
          <KindBadge kind={c.kind} />
        </div>
        {c.role && <p className="text-xs sm:text-sm text-gray-500">{c.role}</p>}
      </div>

      {c.facts.length > 0 && (
        <div className="mb-3">
          <p className="text-xs font-semibold text-gray-500 mb-1.5">他做过什么</p>
          <ul className="space-y-1">
            {c.facts.map((f, i) => (
              <li
                key={i}
                // 长 URL / 长串会顶破卡片：允许任意处断行，并且最多三行
                className="text-xs sm:text-sm text-gray-700 leading-relaxed line-clamp-3 [overflow-wrap:anywhere]"
              >
                · {f}
              </li>
            ))}
          </ul>
        </div>
      )}

      {c.match_reason && (
        <div className="bg-blue-50 rounded-lg p-2.5 mb-4">
          <p className="text-xs text-blue-800 leading-relaxed">{c.match_reason}</p>
        </div>
      )}

      {c.verdict === "uncertain" && c.gaps && c.gaps.length > 0 && (
        <div className="bg-amber-50 border border-amber-200 rounded-lg p-2.5 mb-4">
          <p className="text-[11px] font-semibold text-amber-700 mb-1">还缺这些证据</p>
          <ul className="space-y-0.5">
            {c.gaps.map((g, i) => (
              <li key={i} className="text-[11px] text-amber-800 leading-relaxed">
                · {g}
              </li>
            ))}
          </ul>
        </div>
      )}

      {c.contact && c.contact.length > 0 && (
        <div className="mb-3">
          <p className="text-xs font-semibold text-gray-500 mb-1">联系他</p>
          {c.contact.map((e) => (
            <a
              key={e}
              href={`mailto:${e}`}
              className="block text-xs text-blue-600 hover:underline break-all"
            >
              {e}
            </a>
          ))}
        </div>
      )}

      <FeedbackRow host={c.id} traceId={traceId} />

      {/* ⭐ 出口 —— 没有它，这张卡就是死的 */}
      <div className="mt-auto">
        {c.url ? (
          <a href={c.url} target="_blank" rel="noopener noreferrer" className="block">
            <Button
              variant="outline"
              className="w-full gap-2 text-sm border-blue-200 text-blue-600 hover:bg-blue-50"
            >
              去他的站看看 · {hostOf(c.url)}
              <FaExternalLinkAlt className="w-2.5 h-2.5" />
            </Button>
          </a>
        ) : (
          <p className="text-xs text-gray-400 text-center py-2">（这个人没留网址）</p>
        )}
      </div>
    </motion.div>
  );
}

export function ResultCards({ data }: { data: MatchResponse }) {
  const { candidates, note, notice, trace, source } = data;
  const matchCount = candidates.filter((c) => !c.verdict || c.verdict === "match").length;
  const uncertainCount = candidates.length - matchCount;

  return (
    <div className="w-full max-w-5xl mx-auto mt-6 sm:mt-8 px-2 sm:px-6">
      {/* Agent 的轨迹 —— 默认收起，想看得见"它是怎么找的"再展开 */}
      {trace && trace.length > 0 && (
        <details className="mb-4 rounded-xl border border-gray-200 bg-white px-4 py-3">
          <summary className="text-xs text-gray-500 cursor-pointer select-none">
            AI 怎么找的（{trace.length} 步 · 搜索源：
            {source === "web" ? "全网" : "池内"}）
          </summary>
          <ul className="mt-2 space-y-1">
            {trace.map((t, i) => (
              <li key={i} className="text-xs text-gray-600 leading-relaxed">
                {t}
              </li>
            ))}
          </ul>
        </details>
      )}

      {candidates.length === 0 ? (
        <div className="bg-white rounded-2xl shadow-lg border border-gray-100 p-6 sm:p-8 text-center">
          <p className="text-base sm:text-lg font-semibold text-gray-700 mb-2">
            池子里没有这样的人
          </p>
          {note && (
            <p className="text-xs sm:text-sm text-gray-500 leading-relaxed max-w-xl mx-auto">
              {note}
            </p>
          )}
          <p className="text-xs text-gray-400 mt-4">
            在对话框里换一种说法，或者放宽一点条件，再说一次。
          </p>
        </div>
      ) : (
        <>
          <div className="text-center mb-4 sm:mb-6">
            <h3 className="text-lg sm:text-xl font-bold text-gray-900 mb-2">
              找到 {candidates.length} 个人
            </h3>
            <p className="text-xs text-gray-500 mb-1">
              {matchCount} 人符合
              {uncertainCount > 0 ? ` · ${uncertainCount} 人证据不足（可以问一句再决定）` : ""}
            </p>
            {notice && <p className="text-gray-500 text-xs sm:text-sm">{notice}</p>}
            {note && <p className="text-gray-400 text-xs mt-1.5 max-w-2xl mx-auto">{note}</p>}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-6">
            {candidates.map((c, i) => (
              <CandidateCard key={(data.trace_id ?? "") + c.id} c={c} index={i} traceId={data.trace_id} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
