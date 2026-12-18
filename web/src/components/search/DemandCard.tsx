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

import { onsite } from "@/lib/evidence";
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
  onRevise: () => void;
  onConfirm: (card: DemandCardType) => void;
}

export function DemandCardView({ card, confirmed, busy, onChange, onRevise, onConfirm }: DemandCardViewProps) {
  const [newKeyword, setNewKeyword] = useState("");

  const field = onsite(card);
  const city = card.service_city?.trim() ?? "";
  const invalidCity = !!city && !/^[一-鿿]{2,12}$/.test(city);
  const setCity = (value: string) => onChange({...card, service_city:value});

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
      <div className="bg-card rounded-xl border border-border p-4 sm:p-6">
        <p className="text-xs text-muted-foreground mb-1">按这个去找的：</p>
        <p className="text-sm text-foreground font-medium leading-relaxed">{card.target}{field && city && " · 到场城市 " + city}</p>
        <p className="mt-2 text-xs text-green-300 flex items-center gap-1">
          <FaCheck className="w-2.5 h-2.5" />
          已确认
          <button type="button" className="ml-3 text-primary underline" disabled={busy} onClick={onRevise}>
            理解有误？修改需求
          </button>
        </p>
      </div>
    );
  }

  // ── 待确认：摊开，可改 ────────────────────────────
  return (
    <div className="hub-demand bg-card rounded-xl border border-border p-4 sm:p-6">
      <p className="text-lg font-semibold mb-4">确认找人需求</p>

      <Textarea
        aria-label="要找的人" value={card.target}
        onChange={(e) => onChange({ ...card, target: e.target.value })}
        rows={2}
        disabled={busy}
        className="text-sm font-semibold text-foreground leading-relaxed resize-none border-border focus-visible:ring-ring mb-3"
        placeholder="比如：一个能一起做 AI 产品的后端"
      />

      {field && <fieldset className="rounded-xl border border-border p-3 mb-4 space-y-2" disabled={busy}>
        <legend className="text-sm font-medium px-1">需要到哪个城市现场服务？</legend>
        <p className="text-xs text-muted-foreground">常住地或公司地址仅供参考。请选择本次项目地点，也可以直接填写。</p>
        {card.requester_sites?.map((site,i) => site.city_hint && site.city_quote &&
          <button key={i} type="button" aria-pressed={city === site.city_hint}
            className="block text-left text-xs rounded-lg bg-secondary p-2 w-full hover:text-primary"
            onClick={() => setCity(site.city_hint!)}>
            <span className="text-primary font-semibold">使用{site.city_hint}</span> · {site.role}网站 {site.host}
            <span className="block mt-1 text-muted-foreground">{site.city_quote}</span>
          </button>)}
        <div className="flex gap-2 items-center">
          <input aria-label="服务城市" placeholder="城市，例如上海" maxLength={12} value={card.service_city ?? ""}
            className="w-full min-w-0 bg-transparent border border-border rounded-lg px-3 py-2 text-sm"
            onChange={e => setCity(e.target.value)} />
          <button type="button" onClick={() => setCity("")} aria-pressed={card.service_city === ""}
            className="whitespace-nowrap text-xs text-primary p-2">{card.service_city === "" ? "已选不限" : "不限城市"}</button>
        </div>
        <p className="text-xs text-muted-foreground">{invalidCity ? "请只填写中文城市名，不需要详细地址。" :
          city ? "优先查找能到" + city + "服务的候选，请核对上方需求中的地点。" :
          card.service_city === "" ? "不额外限制城市。" : "请填写城市或选择不限城市。"}</p>
      </fieldset>}

      {/* 关键词：可删可加 */}
      <div className="flex flex-wrap items-center gap-1.5 mb-3">
        {card.keywords.map((kw) => (
          <Badge
            key={kw}
            variant="secondary"
            className="gap-1 pl-2 pr-1 py-0.5 text-xs bg-accent text-primary hover:bg-accent"
          >
            {kw}
            <button
              type="button"
              onClick={() => removeKeyword(kw)}
              disabled={busy}
              aria-label={`删掉标签 ${kw}`}
              className="rounded-full p-0.5 hover:bg-accent transition-colors"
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
              if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                e.preventDefault();
                addKeyword();
              }
            }}
            disabled={busy}
            aria-label="新关键词" placeholder="加标签"
            className="w-20 bg-background px-2 py-2 text-xs border border-dashed border-border rounded focus:outline-none focus:border-blue-400"
          />
          <button
            type="button"
            onClick={addKeyword}
            disabled={busy}
            aria-label="加这个标签"
            className="p-0.5 text-muted-foreground hover:text-primary transition-colors"
          >
            <FaPlus className="w-2 h-2" />
          </button>
        </div>
      </div>

      {/* 约束：任务定义 —— 必须 / 优先 / 不要 / 待核实 */}
      {(() => {
        const groups = [
          { label: "必须", items: card.must ?? [], cls: "text-red-300" },
          { label: "优先", items: card.prefer ?? [], cls: "text-primary" },
          { label: "不要", items: card.exclude ?? [], cls: "text-muted-foreground" },
          { label: "待核实", items: card.verify ?? [], cls: "text-amber-300" },
        ].filter((g) => g.items.length > 0);
        if (!groups.length && !card.search_hints?.length) return null;
        return (
          <div className="mb-3 rounded-lg border border-dashed border-border px-3 py-2 space-y-1">
            <p className="text-xs font-semibold text-muted-foreground">筛选条件</p>
            {groups.map((g) => (
              <p key={g.label} className="text-xs leading-relaxed">
                <span className={`${g.cls} font-medium`}>{g.label}：</span>
                <span className="text-foreground">
                  {g.items.map((c, i) => (
                    <span key={i}>
                      {c.value}
                      {!c.checkable && <span className="text-amber-300">（无法核实）</span>}
                      {i < g.items.length - 1 ? "；" : ""}
                    </span>
                  ))}
                </span>
              </p>
            ))}
            {!!card.search_hints?.length && (
              <p className="text-xs leading-relaxed">
                <span className="text-muted-foreground font-medium">相关词：</span>
                <span className="text-secondary-foreground">{card.search_hints.join(" / ")}</span>
              </p>
            )}
          </div>
        );
      })()}

      {/* 依据 —— ⭐ 原话由后端回填（AI 编不了）；站上的内容是 AI 读的 */}
      <div className="bg-secondary rounded-lg px-3 py-2 mb-3 space-y-1">
        <p className="text-xs font-semibold text-muted-foreground">依据</p>

        {!!card.requester_sites?.length && (
          <div className="text-sm space-y-2 pb-2">
            <p>{card.requester_note}</p>
            {card.requester_sites.map((s,i) => (
              <div key={i} className="text-xs leading-relaxed break-words">
                <span className="text-primary">{s.role} · {s.host}</span>
                <p>{s.error || (s.excerpt ? "「"+s.excerpt+"」" : "未提取到相关依据")}</p>
              </div>
            ))}
            <p className="text-xs text-muted-foreground">搜索只使用已确认的需求、关键词和服务城市。请在确认前删除不希望用于检索的信息。</p>
          </div>
        )}
        {card.evidence_from_text && (
          <p className="text-xs text-secondary-foreground leading-relaxed">
            · 你说的：「{card.evidence_from_text}」
          </p>
        )}

        {card.evidence_from_site &&
          (card.evidence_from_site.read_ok ? (
            <div className="text-xs text-secondary-foreground leading-relaxed">
              <p>
                · 你贴的站：
                <span className="text-muted-foreground">{hostOf(card.evidence_from_site.url)}</span>
              </p>
              <div className="pl-3 text-muted-foreground space-y-0.5 mt-0.5">
                {card.evidence_from_site.reading && <p>· {card.evidence_from_site.reading}</p>}
                {card.evidence_from_site.signals.map((s, i) => (
                  <p key={i}>· {s}</p>
                ))}
              </div>
            </div>
          ) : (
            <p className="text-xs text-amber-300 leading-relaxed">
              · 你贴的站：<span className="text-muted-foreground">{hostOf(card.evidence_from_site.url)}</span>
              <br />
              <span className="pl-3">
                暂时无法读取，{card.evidence_from_site.error}
                {card.evidence_from_text ? "（这张卡是按你说的话出的）" : ""}
              </span>
            </p>
          ))}
      </div>

      <p className="text-sm text-muted-foreground mb-3">搜索前可以修改需求和关键词。</p>

      <Button
        onClick={() => onConfirm(card)}
        disabled={busy || !card.target.trim() || (field && (invalidCity || (!city && card.service_city !== "")))}
        size="sm"
        className="w-full hub-cta gap-1.5"
      >
        {busy ? "正在找……" : "确认并搜索"}
        {!busy && <FaArrowRight className="w-2.5 h-2.5" />}
      </Button>
    </div>
  );
}
