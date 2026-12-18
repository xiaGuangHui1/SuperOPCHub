import type { Candidate, DemandCard, MatchResponse } from "./search";

const event = /黑客松|创客马拉松|创业(?:大赛|比赛|竞赛)|创新创业大赛|hackathon|startup (?:competition|contest)/i;
const pitch = /路演|答辩|pitch(?:ing)?|demo day/i;
const participation = /(?:我(?:们)?|本人|本团队|作为选手|带队|组队).{0,18}(?:参加|参与|参赛|入围|夺冠|获奖|拿下|赢得)|我的参赛作品|荣获.{0,24}(?:奖|名)|\b(?:I|we) (?:competed|participated|won|built|took part)\b/i;
const presentation = /(?:我(?:们)?|本人|负责|主讲|完成|带队).{0,16}(?:路演|答辩)|\b(?:I|we) (?:pitched|presented)\b/i;
const negative = /没有|从未|未负责|没负责|未获奖|并未|不曾|尚未|未能|不参加|未做|不做|不提供|不擅长|教学|教程|没[有能]?参加|未曾|未参赛|未参加|未参与|没做过|未做过|不负责|计划|准备|即将|打算|希望|招募|报名|欢迎|never|did not|didn't|will |plan to/i;
const enoughSites = 2;
const mural = /墙绘|壁画|墙体彩绘|手绘墙|墙画|墙面彩绘/;

export function onsite(card: DemandCard) {
  return mural.test(card.target) || /上门|到场|现场施工|现场拍摄|装修施工|婚礼跟拍|家政保洁/.test(card.target);
}

export function confirmedSearch(card: DemandCard): DemandCard {
  const city = onsite(card) ? card.service_city?.trim() : "";
  const reviewed: DemandCard = card.requester_sites?.length
    ? {target:card.target, keywords:card.keywords, evidence_from_text:"", evidence_from_site:null}
    : {...card};
  delete reviewed.service_city;
  if (!city) return reviewed;
  return {...reviewed, service_city: city,
    search_hints: [city + " " + card.keywords.slice(0, 2).join(" "), ...(reviewed.search_hints ?? [])].slice(0, 6)};
}

function serviceEvidence(city: string, facts: string[]) {
  // A location in a portfolio or a directory menu does not establish availability.
  const place = city.replace(/市$/, "").replace(/[.*+?^$()|[\]\\]/g, "\\$&");
  if (!place) return false;
  const area = new RegExp("(?:主页所在地为|常驻|常住|现居|位于|坐标|服务范围|服务区域|承接|可到|可赴|覆盖|总部|地址|本店在)[在为：: ]{0,3}" + place +
    "|" + place + "市?(?:本地|可上门|上门服务|地区接单|地区施工|接单)");
  return facts.some(f => f.split(/[。！；\n]/).some(s =>
    area.test(s) && !/不接|不在|不去|不提供|暂停|曾经|原址|项目位于|案例|客户|工程位于|不承接|暂不|无法|不能/.test(s)));
}
// Summaries may paraphrase the provider. Never upgrade the backend verdict from this signal.
function locality(city: string, facts: string[]) {
  const place = city.replace(/市$/, "");
  const lines = facts.flatMap(f => f.split(/[。！；\n]/)).filter(s =>
    s.includes(place) && !/不接|暂停|不在|不去|不提供|不承接|暂不|无法|不能|不含|除外|不覆盖|不服务/.test(s));
  if (serviceEvidence(city, lines)) return 3;
  if (lines.some(s => /服务范围|服务区域|服务覆盖|上门范围/.test(s) && !/案例|客户|未知|未说明|未提/.test(s))) return 2;
  if (lines.some(s => /公司|工作室|画师|团队/.test(s) && !/案例|客户|工程位于|项目位于/.test(s))) return 1;
  return 0;
}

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
  } else if (local && mural.test(goal) && facts.some(f => f.includes("墙绘画师 · 主页所在地为"))) {
    const place = facts.find(f => f.includes("主页所在地为"))?.split("主页所在地为")[1]?.split("·")[0].trim();
    if (card.service_city && !place?.includes(card.service_city.replace(/市$/, ""))) return null;
    clues.push("画师主页及作品记录");
    gaps.push("主页所在地仅供参考，需核实接单意愿、服务区域和档期");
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
  if (card.service_city && onsite(card)) {
    if (mural.test(goal) && !facts.some(f => mural.test(f))) return null;
    const level = locality(card.service_city, facts);
    if (level === 2) gaps.push("服务范围描述提及" + card.service_city + "，请打开原站核对具体区域");
    if (level === 1) gaps.push("名称或介绍提及" + card.service_city + "，尚无明确的当地接单依据");
    if (level < 3)
      gaps.push("需确认是否能到" + card.service_city + "现场服务");
  }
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
    const painter = host === "wallchina.cn" && url.pathname.match(/^\/painter\/(\d+)\.html$/i);
    if (painter) return host + "/painter/" + painter[1];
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
  const minimum = card.service_city ? 3 : enoughSites;
  if (local && strong >= minimum) return {...local, candidates};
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
  const city = card.service_city;
  let notice = "";
  if (city) {
    const level = (c: Candidate) => locality(city, c.facts);
    combined.sort((a,b) => level(b) - level(a));
    const n = combined.filter(c => level(c) >= 2).length;
    const mentions = combined.filter(c => level(c) === 1).length;
    notice = "服务城市 · " + city + "。有当地或服务范围线索的候选 " + n + " 个，实际到场和档期需确认。";
    if (mentions) notice += "另有 " + mentions + " 个仅在名称或介绍中提到该城市。";
    if (n < minimum) notice += "当地线索不足，可修改城市或扩大范围。";
  }
  const pool = extra.source === "pool" ? "全网服务不可用，本次补查了站内资料。" : "";
  step(`[证据核对] ${extra.source === "pool" ? "站内" : "补充搜索"}保留 ${more.length} 条，合并去重后共 ${combined.length} 个网站。`);
  return {...extra, trace_id: undefined, candidates: combined,
    note: [pool, notice, combined.length ? (!more.length ? "补查未获得新证据，仅展示本地线索。" : "") :
      "没有找到有足够相关公开线索的网站。"].filter(Boolean).join("")};
}
