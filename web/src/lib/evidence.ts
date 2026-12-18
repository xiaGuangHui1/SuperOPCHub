import type { Candidate, DemandCard, MatchResponse } from "./search";

const event = /黑客松|创客马拉松|创业(?:大赛|比赛|竞赛)|创新创业大赛|hackathon|startup (?:competition|contest)/i;
const pitch = /路演|答辩|pitch(?:ing)?|demo day/i;
const participation = /(?:我(?:们)?|本人|本团队|作为选手|带队|组队).{0,18}(?:参加|参与|参赛|入围|夺冠|获奖|拿下|赢得)|我的参赛作品|荣获.{0,24}(?:奖|名)|\b(?:I|we) (?:competed|participated|won|built|took part)\b/i;
const presentation = /(?:我(?:们)?|本人|负责|主讲|完成|带队).{0,16}(?:路演|答辩)|\b(?:I|we) (?:pitched|presented)\b/i;
const negative = /没有|从未|未负责|没负责|未获奖|并未|不曾|尚未|未能|不参加|未做|不做|不提供|不擅长|教学|教程|没[有能]?参加|未曾|未参赛|未参加|未参与|没做过|未做过|不负责|计划|准备|即将|打算|希望|招募|报名|欢迎|never|did not|didn't|will |plan to/i;
const enoughSites = 2;
const normalize = (s:string) => s.toLowerCase().replace(/[【】]/g, "").trim();

function isContest(goal: string) {
  return event.test(goal) && /参赛|参加|搭档|队友|组队|伙伴|选手|经历|经验/.test(goal);
}

// Only use the reviewed search fields. Keep event types separate for narrower requests.
export function expansionCard(card: DemandCard): DemandCard {
  const goal = [card.target, ...card.keywords].join(" ");
  if (!isContest(goal)) return card;
  const hints: string[] = [];
  const wantsPitch = pitch.test(goal);
  if (/黑客松|创客马拉松|hackathon/i.test(goal)) {
    hints.push("黑客松 参赛记录 个人博客 关于我",
      wantsPitch ? "hackathon winner pitch personal portfolio about me" : "hackathon winner personal portfolio about me",
      "独立开发者 黑客松 获奖 我的博客");
  }
  if (/创业(?:大赛|比赛|竞赛)|startup (?:competition|contest)/i.test(goal)) {
    hints.push(wantsPitch ? "startup pitch competition winner my portfolio" : "创业大赛 参赛作品 个人博客");
  }
  return {...card, search_hints: [...new Set([...hints, ...(card.search_hints ?? [])])].slice(0, 6)};
}

function assess(card: DemandCard, c: Candidate, local: boolean): Candidate | null {
  if (c.verdict === "reject") return null;
  const facts = c.facts.map(normalize).filter(Boolean);
  const clauses = facts.flatMap(f => f.split(/[。！？!\n；;]/)).filter(s => !negative.test(s));
  const goal = [card.target, ...card.keywords].join(" ");
  const gaps = [...(c.gaps ?? [])];
  const clues: string[] = [];
  const contest = isContest(goal);
  if (contest) {
    const entered = clauses.some(s => event.test(s) && participation.test(s));
    const portfolio = clauses.some(s => /(?:黑客松获奖者|hackathon winner)/i.test(s)) &&
      clauses.some(s => /参赛项目|参赛作品|my projects|my submission/i.test(s));
    if (entered || portfolio) clues.push("参赛经历");
    else gaps.push("未见本人或团队实际参赛的描述");
    if (pitch.test(goal)) {
      if (clauses.some(s => pitch.test(s) && presentation.test(s))) clues.push("路演或答辩经历");
      else if (!gaps.some(g => pitch.test(g))) gaps.push("未见本人承担路演或答辩的描述");
    }
    if (!clues.length && !facts.some(f => event.test(f) || pitch.test(f))) return null;
  } else if (local) {
    const terms = [...new Set(card.keywords.map(normalize))].filter(k => k.length >= 2);
    // Nested terms, e.g. “设计” and “品牌设计”, count as one clue.
    const distinct = terms.filter(k => !terms.some(t => t !== k && t.includes(k)));
    const hits = distinct.filter(k => clauses.some(s => s.includes(k)));
    if (!hits.length) {
      if (!event.test(goal) || !facts.some(f => event.test(f))) return null;
      gaps.push("仅见赛事主题，尚需核实具体经历");
    }
    clues.push(...hits);
    if (hits.length < 2 || hits.length * 2 < distinct.length)
      gaps.push("公开片段仅覆盖部分检索词，还需核对相关作品或经历");
  }
  if (local) {
    for (const rule of card.must ?? []) {
      if (!rule.checkable || !clauses.some(s => s.includes(normalize(rule.value))))
        gaps.push("待核实要求 · " + rule.value);
    }
    if (card.exclude?.length) gaps.push("需进一步核实排除条件");
  }
  if (!local) {
    for (const check of c.checks ?? []) {
      if (check.status === "unknown" && !(pitch.test(check.constraint) && gaps.some(g => pitch.test(g)))) gaps.push("待核实要求 · " + check.constraint);
    }
  }
  if (!local && c.pages_read === 0) gaps.push("本轮未读到原站正文，需打开网站核对");
  if (!facts.length) gaps.push("缺少可核对的公开片段");
  const uncertain = gaps.length > 0 || (!local && c.verdict !== "match");
  return {
    ...c, verdict: uncertain ? "uncertain" : "match", gaps: [...new Set(gaps)],
    match_reason: local || contest ? (clues.length ? "公开片段提及 " + clues.join("、") : "仅见相关话题，经历待核实") : c.match_reason,
  };
}

function site(c: Candidate) {
  try {
    const url = new URL(c.url);
    const host = url.hostname.replace(/^www\./, "");
    const account = url.pathname.split("/")[1];
    if (host === "github.com" && account) return host + "/" + account.toLowerCase();
    return host || c.id;
  }
  catch { return c.id.toLowerCase().replace(/^www\./, ""); }
}

function merge(...groups: Candidate[][]) {
  const sites = new Map<string, Candidate>();
  for (const c of groups.flat()) {
    const key = site(c);
    if (!sites.has(key) || (sites.get(key)?.verdict !== "match" && c.verdict === "match")) sites.set(key, c);
  }
  return [...sites.values()].sort((a,b) => Number(b.verdict === "match") - Number(a.verdict === "match"));
}

function review(card: DemandCard, result: MatchResponse, local: boolean) {
  return result.candidates.flatMap(c => {
    const checked = assess(card, c, local);
    return checked ? [{...checked, receipt: result.trace_id, origin: result.source}] : [];
  });
}

export async function findWithEvidence(
  card: DemandCard,
  local: MatchResponse | null,
  expand: () => Promise<MatchResponse>,
  step: (s: string) => void,
): Promise<MatchResponse> {
  const candidates = local ? merge(review(card, local, true)) : [];
  const strong = candidates.filter(c => c.verdict === "match").length;
  if (local) step(`[证据核对] 本地 ${local.candidates.length} 条，${strong} 个网站有较充分的线索，${candidates.length - strong} 个待核实。`);
  if (local && strong >= enoughSites) return {...local, candidates};
  step("[补充搜索] 本地证据不足，继续查找公开资料…");
  let extra: MatchResponse;
  try {
    extra = await expand();
  } catch (error) {
    if (!local || !candidates.length) throw error;
    step("[补充搜索] 服务暂时不可用，保留本地线索。");
    return {...local, candidates, note: "补充搜索失败，仅展示本地线索。"};
  }
  const more = review(card, extra, false);
  const combined = merge(more, candidates);
  const pool = extra.source === "pool" ? "全网服务不可用，本次补查了站内资料。" : "";
  step(`[证据核对] ${extra.source === "pool" ? "站内" : "补充搜索"}保留 ${more.length} 条，合并去重后共 ${combined.length} 个网站。`);
  return {...extra, trace_id: undefined, candidates: combined,
    note: [pool, combined.length ? (!more.length ? "补查未获得新证据，仅展示本地线索。" : "") :
      "没有找到有足够相关公开线索的网站。"].filter(Boolean).join("")};
}
