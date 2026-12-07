/**
 * 需求卡 —— AI 在对话里发来的一条消息：「我理解你要找的是……」
 *
 * 设计要点（设计稿 §3）：
 *  - **不弹"这是谁的站？"这种问句**，让推理结果本身去体现理解
 *  - 卡上的字段**直接可改** —— 用户看卡时自然会纠正，不用另开"编辑"模式
 *  - 「依据」里的原话由后端回填，**不是 AI 生成的** —— 所以它永远是真的
 *
 * ⚠️ 这是"对话里的一条消息"，不是独立页面：不居中外层、不套白卡壳。
 */

import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { FaTimes, FaPlus, FaArrowRight, FaCheck } from "react-icons/fa";
import { hostOf } from "./ResultCards";
import type { DemandCard as DemandCardType } from "@/lib/search";

interface DemandCardViewProps {
  card: DemandCardType;
  /** 确认之后变成只读，不再能改 */
  confirmed: boolean;
  /** 搜索中 */
  busy: boolean;
  onChange: (card: DemandCardType) => void;
  onConfirm: (card: DemandCardType) => void;
}

export function DemandCardView({ card, confirmed, busy, onChange, onConfirm }: DemandCardViewProps) {
  const [newKeyword, setNewKeyword] = useState("");

  const removeKeyword = (kw: string) =>
    onChange({ ...card, keywords: card.keywords.filter((k) => k !== kw) });

  const addKeyword = () => {
    const kw = newKeyword.trim();
    if (!kw || card.keywords.includes(kw) || card.keywords.length >= 8) return;
    onChange({ ...card, keywords: [...card.keywords, kw] });
    setNewKeyword("");
  };

  // ── 已确认：收成一行，别再占地方 ──────────────────
  if (confirmed) {
    return (
      <div className="bg-white rounded-xl border border-gray-200 p-3.5">
        <p className="text-xs text-gray-500 mb-1">按这个去找的：</p>
        <p className="text-sm text-gray-800 font-medium leading-relaxed">{card.target}</p>
        <p className="mt-2 text-[11px] text-green-600 flex items-center gap-1">
          <FaCheck className="w-2.5 h-2.5" />
          已确认
        </p>
      </div>
    );
  }

  // ── 待确认：摊开，可改 ────────────────────────────
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-3.5">
      <p className="text-xs text-gray-500 mb-2">我理解你要找的是：</p>

      <Textarea
        value={card.target}
        onChange={(e) => onChange({ ...card, target: e.target.value })}
        rows={2}
        disabled={busy}
        className="text-sm font-semibold text-gray-800 leading-relaxed resize-none border-gray-200 focus-visible:ring-blue-500 mb-3"
        placeholder="比如：一个能一起做 AI 产品的后端"
      />

      {/* 关键词：可删可加 */}
      <div className="flex flex-wrap items-center gap-1.5 mb-3">
        {card.keywords.map((kw) => (
          <Badge
            key={kw}
            variant="secondary"
            className="gap-1 pl-2 pr-1 py-0.5 text-[11px] bg-blue-50 text-blue-700 hover:bg-blue-100"
          >
            {kw}
            <button
              type="button"
              onClick={() => removeKeyword(kw)}
              disabled={busy}
              aria-label={`删掉标签 ${kw}`}
              className="rounded-full p-0.5 hover:bg-blue-200 transition-colors"
            >
              <FaTimes className="w-2 h-2" />
            </button>
          </Badge>
        ))}
        <div className="flex items-center gap-0.5">
          <input
            value={newKeyword}
            onChange={(e) => setNewKeyword(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                addKeyword();
              }
            }}
            disabled={busy}
            placeholder="加一个"
            className="w-16 px-1.5 py-0.5 text-[11px] border border-dashed border-gray-300 rounded focus:outline-none focus:border-blue-400"
          />
          <button
            type="button"
            onClick={addKeyword}
            disabled={busy}
            aria-label="加这个标签"
            className="p-0.5 text-gray-400 hover:text-blue-500 transition-colors"
          >
            <FaPlus className="w-2 h-2" />
          </button>
        </div>
      </div>

      {/* 约束：任务定义 —— 必须 / 优先 / 不要 / 待核实 */}
      {(() => {
        const groups = [
          { label: "必须", items: card.must ?? [], cls: "text-red-600" },
          { label: "优先", items: card.prefer ?? [], cls: "text-blue-600" },
          { label: "不要", items: card.exclude ?? [], cls: "text-gray-500" },
          { label: "待核实", items: card.verify ?? [], cls: "text-amber-600" },
        ].filter((g) => g.items.length > 0);
        if (!groups.length && !card.search_hints?.length) return null;
        return (
          <div className="mb-3 rounded-lg border border-dashed border-gray-200 px-3 py-2 space-y-1">
            <p className="text-[11px] font-semibold text-gray-500">搜索约束</p>
            {groups.map((g) => (
              <p key={g.label} className="text-xs leading-relaxed">
                <span className={`${g.cls} font-medium`}>{g.label}：</span>
                <span className="text-gray-700">
                  {g.items.map((c, i) => (
                    <span key={i}>
                      {c.value}
                      {!c.checkable && <span className="text-amber-500">（无法核实）</span>}
                      {i < g.items.length - 1 ? "；" : ""}
                    </span>
                  ))}
                </span>
              </p>
            ))}
            {!!card.search_hints?.length && (
              <p className="text-xs leading-relaxed">
                <span className="text-gray-500 font-medium">换词用：</span>
                <span className="text-gray-600">{card.search_hints.join(" / ")}</span>
              </p>
            )}
          </div>
        );
      })()}

      {/* 依据 —— ⭐ 原话由后端回填（AI 编不了）；站上的内容是 AI 读的 */}
      <div className="bg-gray-50 rounded-lg px-3 py-2 mb-3 space-y-1">
        <p className="text-[11px] font-semibold text-gray-500">依据</p>

        {card.evidence_from_text && (
          <p className="text-xs text-gray-600 leading-relaxed">
            · 你说的：「{card.evidence_from_text}」
          </p>
        )}

        {card.evidence_from_site &&
          (card.evidence_from_site.read_ok ? (
            <div className="text-xs text-gray-600 leading-relaxed">
              <p>
                · 你贴的站：
                <span className="text-gray-500">{hostOf(card.evidence_from_site.url)}</span>
              </p>
              <div className="pl-3 text-gray-500 space-y-0.5 mt-0.5">
                {card.evidence_from_site.reading && <p>· {card.evidence_from_site.reading}</p>}
                {card.evidence_from_site.signals.map((s, i) => (
                  <p key={i}>· {s}</p>
                ))}
              </div>
            </div>
          ) : (
            <p className="text-xs text-amber-600 leading-relaxed">
              · 你贴的站：<span className="text-gray-500">{hostOf(card.evidence_from_site.url)}</span>
              <br />
              <span className="pl-3">
                ⚠️ 读不到：{card.evidence_from_site.error}
                {card.evidence_from_text ? "（这张卡是按你说的话出的）" : ""}
              </span>
            </p>
          ))}
      </div>

      <p className="text-[11px] text-amber-600 mb-3">⚠️ 我猜的对吗？不对你直接改上面。</p>

      <Button
        onClick={() => onConfirm(card)}
        disabled={busy || !card.target.trim()}
        size="sm"
        className="w-full bg-blue-500 hover:bg-blue-600 text-white gap-1.5"
      >
        {busy ? "正在找……" : "对，去找吧"}
        {!busy && <FaArrowRight className="w-2.5 h-2.5" />}
      </Button>
    </div>
  );
}
