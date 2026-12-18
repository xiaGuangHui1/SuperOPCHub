"""Private, bounded search experiments. Never changes live ranking or search hints."""
import argparse
import fcntl
import hashlib
import json
import logging
import os
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import BaseModel, Field
from services.evolve import lab

# Two distinct public probes per family. No user text enters the designer or the searcher.
PROBES = {
    "contest": [
        ("黑客松路演伙伴", "hackathon winner pitch personal portfolio about me",
         r"黑客松|hackathon", r"路演|答辩|\bpitch(?:ed|ing|es)?\b|demo day"),
        ("创业比赛路演伙伴", "startup pitch competition winner my portfolio",
         r"创业(?:大赛|比赛|竞赛)|startup|entrepreneurship", r"路演|答辩|\bpitch(?:ed|ing|es)?\b|demo day"),
    ],
    "design": [
        ("品牌设计师", "品牌设计师 作品集", r"品牌|brand", r"标志|视觉识别|identity|logo"),
        ("包装设计师", "包装设计师 作品集", r"包装|packaging", r"设计|design"),
    ],
    "developer": [
        ("小程序开发者", "小程序 开发者 作品", r"小程序|mini.program", r"上线|发布|开发|built|released"),
        ("独立网站开发者", "独立开发者 网站 作品集", r"网站|web", r"开发|部署|上线|built|deployed"),
    ],
}
ANCHORS = {
    "contest": ("黑客松", "创业大赛"),
    "design": ("品牌设计", "包装设计"),
    "developer": ("小程序", "网站开发"),
}
PERSON = re.compile(r"我(?:的|参与|负责|开发|设计|参加)|关于我|个人作品集|\b(?:my|about me|i am|i built|i designed|i won|i pitched)\b", re.I)
MEDIA = re.compile(r"记者报道|新闻中心|通讯员|press release|all rights reserved by news", re.I)
EXPERIENCE = re.compile(r"参赛|获奖|参加|入围|\b(?:winner|won|finalist|competed|participated|wins)\b", re.I)
NEG = re.compile(r"从未|未参加|没有参加|计划参加|即将参加|欢迎报名|从没|never |did not ", re.I)
DAY = 86400
LOG = logging.getLogger(__name__)


def family(text):
    for key, pattern in [
        ("contest", r"黑客松|创业大赛|创业比赛|hackathon|pitch competition"),
        ("design", r"品牌设计|包装设计|视觉设计|brand designer"),
        ("developer", r"小程序开发|网站开发|独立开发者|web developer"),
    ]:
        if re.search(pattern, text, re.I):
            return key


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS discovery_signals(
        receipt TEXT PRIMARY KEY, family TEXT, issue TEXT, ts INTEGER)""")


def observe(receipt, target, items):
    """Only final stream results, including pool fallback. No local first-pass duplicates, queries, URLs or model traces."""
    try:
        key = family(target)
        if not receipt or not key:
            return
        issue = "empty" if not items else "weak"
        if any(c.get("verdict") == "match" and c.get("pages_read", 0) > 0
               and c.get("facts") and not c.get("gaps")
               and not any(k.get("status") == "unknown" for k in c.get("checks", []))
               for c in items):
            issue = "ok"
        with lab.database() as db:
            schema(db)
            db.execute("INSERT OR IGNORE INTO discovery_signals VALUES(?,?,?,?)",
                       (receipt, key, issue, int(time.time())))
    except Exception:
        LOG.warning("discovery signal unavailable")


def signals(now):
    with lab.database() as db:
        schema(db)
        db.execute("DELETE FROM discovery_signals WHERE ts<?", (now - 30 * DAY,))
        rows = db.execute("""SELECT s.family, s.receipt, s.issue, s.ts, v.reason, v.ts
            FROM discovery_signals s LEFT JOIN votes v ON s.receipt=v.id
            WHERE s.ts>=?""", (now - 7 * DAY,)).fetchall()
    events = {}
    for key, receipt, issue, ts, reason, vote_time in rows:
        if key not in PROBES:
            continue
        event = events.setdefault((key, receipt), [issue, ts, set()])
        if reason:
            event[2].add(reason)
            event[1] = max(event[1], vote_time)
    groups = {}
    for (key, _), (issue, ts, votes) in events.items():
        if "match" in votes:
            continue
        label = next((v for v in ("extract", "ranking", "tag") if v in votes), issue)
        if label != "ok":
            group = groups.setdefault(key, {"issues": Counter(), "last": 0})
            group["issues"][label] += 1
            group["last"] = max(group["last"], ts)
    return groups


class Proposal(BaseModel):
    queries: list[Annotated[str, Field(pattern=r"^[a-zA-Z一-鿿 ]{3,64}$")]] = Field(min_length=2, max_length=2)


def propose(key, issues, past):
    from services.llm import structured_completion
    inputs = {"结果各列": ["完整", "部分", "未读到"], "公开测试题与基线": [p[:2] for p in PROBES[key]], "失败分布": issues,
              "此前实验": [{"改写": p["proposal"]["queries"], "结果": p["scores"]} for p in past[-3:]]}
    return structured_completion([
        {"role": "system", "content": (
            "研究怎样通过公开个人网站找到合作伙伴。empty 是无结果，weak 和 extract 是缺证据，"
            "ranking 是不相关，tag 是分类错误。结合失败分布和历史结果，提出一种新的检索词改写假设。"
            "只生成检索词，不解释失败原因。queries 按两道题顺序各给一条不超过英文64字符或中文30字的中或英文短搜索词，"
            "寻找当事人的作品和亲身经历，避开赛事新闻、目录和培训。必须保留对应赛道或专业主题。只用汉字、英文字母和空格，"
            "不含人名、域名或联系方式。不要照搬基线及失败改写。")},
        {"role": "user", "content": json.dumps(inputs, ensure_ascii=False)},
    ], Proposal, max_tokens=500, max_retries=1)


def validate(key, plan, past):
    queries = [" ".join(q.split()) for q in plan.queries]
    for i, q in enumerate(queries):
        if not re.search(PROBES[key][i][2], q, re.I):
            queries[i] = ANCHORS[key][i] + " " + q
    forbidden = {p[1].casefold() for p in PROBES[key]}
    forbidden.update(q.casefold() for p in past for q in p["proposal"]["queries"])
    if len(set(q.casefold() for q in queries)) != 2 or any(
        not re.fullmatch(r"[a-zA-Z一-鿿 ]{3,64}", q) or sum(2 if ord(c)>127 else 1 for c in q) > 72 or q.casefold() in forbidden for q in queries
    ):
        raise ValueError("invalid or repeated probe")
    return {"queries": queries}


def score(key, probe, body):
    """Frozen proxy, independent of proposal. Never counts news or a snippet as proof."""
    if not PERSON.search(body) or MEDIA.search(body):
        return 0
    lines = [s for s in re.split(r"[。！？;；\n]|\.\s", body) if not NEG.search(s)]
    related = [s for s in lines if re.search(probe[2], s, re.I)]
    if not related:
        return 0
    if key == "contest" and not any(EXPERIENCE.search(s) for s in related):
        return 0
    return 2 if any(re.search(probe[3], s, re.I) for s in related) else 1


def experiment(key, proposal, search, read):
    pairs, cache = [], {}
    for i, probe in enumerate(PROBES[key]):
        pair = {}
        # Equal top-three windows. Alternate which arm runs first.
        arms = [("baseline", probe[1]), ("candidate", proposal["queries"][i])]
        for arm, query in arms[::1 if i == 0 else -1]:
            links = {}
            for hit in search(query, k=3)[:3]:
                url = urlsplit(hit.url)
                if url.scheme in ("https", "http") and url.hostname and not url.username and not url.password:
                    links.setdefault(url.hostname.removeprefix("www."), url._replace(query="", fragment="").geturl())
            pending = [url for url in links.values() if url not in cache]
            with ThreadPoolExecutor(max_workers=3) as workers:
                cache.update(zip(pending, workers.map(read, pending)))
            sites = []
            for host, url in links.items():
                page = cache[url]
                body = page.text if page.ok else ""
                sites.append({"host": host, "read": bool(body), "level": score(key, probe, body)})
            pair[arm] = {"query": query, "sites": sites,
                         "full": sum(s["level"] == 2 for s in sites),
                         "partial": sum(s["level"] == 1 for s in sites),
                         "unread": sum(not s["read"] for s in sites)}
        pairs.append(pair)
    return pairs


def decision(pairs):
    gains = [p["candidate"]["full"] - p["baseline"]["full"] for p in pairs]
    if any(a["unread"] for p in pairs for a in p.values()):
        return "incomplete"
    if min(gains) < 0 or any(
        g == 0 and p["candidate"]["partial"] < p["baseline"]["partial"]
        for p, g in zip(pairs, gains)
    ):
        return "regression"
    if min(gains) > 0 and all(p["baseline"]["sites"] for p in pairs):
        return "review"
    return "insufficient"


def live(key, proposal):
    import config  # noqa: F401 - load provider settings before importing websearch
    from services.search import readsite, websearch
    searcher = websearch.make_searcher()
    # Baidu's ordinary search expands an empty result. Disable that unequal extra request.
    search = searcher._search_once if isinstance(searcher, websearch.BaiduSearcher) else searcher.search
    return experiment(key, proposal, search, readsite.read_site)


def write(path, text):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


LABELS = {"review": "申请人工复核，未上线", "insufficient": "改善证据不足",
          "regression": "至少一道题退步", "incomplete": "读站不全，暂不下结论"}
REASONS = {"retry": "复测上一轮未通过的假设", "weak": "结果缺证据", "empty": "无候选", "ranking": "不相关",
           "tag": "类别错误", "extract": "反馈缺证据", "benchmark": "主动基准实验"}


def diagnosis(past):
    if not past:
        return "该类别尚无可比较的历史实验。"
    scores = past[-1]["scores"]
    lines = []
    for arm, label in [("baseline", "基线"), ("candidate", "新方案")]:
        full, partial, unread = (sum(p[arm][i] for p in scores) for i in range(3))
        lines.append(f"{label}有 {full} 条完整线索、{partial} 条部分线索，读取失败 {unread} 次")
    return "上一轮两道题合计，" + "。".join(lines) + "。"


def markdown(r):
    lines = ["# 公开网站检索实验 " + r["day"], "", LABELS[r["status"]], "",
             "触发原因 " + "、".join(f"{REASONS[k]} {n} 次" for k,n in r["issues"].items()),
             "", "## 对照目标", "", r.get("diagnosis", "未记录上一轮计数。"), "",
             "检验下列新检索词能否让两道题都获得更多具备两项线索的网站。", "",
             "|公开测试题|方案|检索词|两项都有|部分线索|读取失败|", "|---|---|---|---|---|---|"]
    for probe, pair in zip(PROBES[r["family"]], r["pairs"]):
        for key, name in [("baseline", "基线"), ("candidate", "新方案")]:
            a = pair[key]
            lines.append(f"|{probe[0]}|{name}|{a['query']}|{a['full']}|{a['partial']}|{a['unread']}|")
    lines += ["", "每条检索词取前三项。两道题均增加完整线索且读取无失败，才申请人工复核。",
              "只检测公开正文中的文字线索，不能证明合作意愿、能力或真实业务收益。", "", "## 核对原站", ""]
    for pair in r["pairs"]:
        for arm in pair.values():
            for site in arm["sites"]:
                label = ["无足够依据", "部分线索", "两项线索"][site["level"]] if site["read"] else "读取失败"
                lines.append(f"- {arm['query']} · {site['host']} · {label}")
    return "\n".join(lines) + "\n"


def run(root, benchmark=None, *, now=None, designer=propose, evaluate=live):
    now = int(time.time()) if now is None else now
    day = datetime.fromtimestamp(now, lab.ZONE).date().isoformat()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        groups = signals(now)
        if (root / "PAUSE").exists() or (root.parent / "PAUSE").exists():
            return "paused"
        folder = root / day
        if folder.exists():
            return "daily-limit"
        history = [json.loads(f.read_text()) for f in sorted(root.glob("????-??-??/report.json"))]
        # Optional cold start from a previous offline comparison, with no pages or user text.
        seed = root / "seed.json"
        if seed.is_file():
            history.insert(0, json.loads(seed.read_text()))
        # A failed round can trigger its own successor, even without new traffic.
        # Three attempts per family per week, including invalid plans and timeouts.
        attempts = [json.loads(f.read_text()) for f in sorted(root.glob("????-??-??/start.json"))]
        if seed.is_file():
            attempts.append(history[0])
        for name in PROBES:
            recent = [h for h in history if h["family"] == name and h["ts"] > now - 7 * DAY]
            if (recent and recent[-1]["status"] != "review"
                    and any("retry" not in h["issues"] for h in recent)):
                groups.setdefault(name, {"issues": {"retry": 1}, "last": now})
        choices = []
        for key, group in groups.items():
            past = [h for h in history if h["family"] == key]
            if past and past[-1]["status"] == "review" and not (root / past[-1]["day"] / "closed").exists():
                continue
            if sum(a["family"] == key and a["ts"] > now - 7 * DAY for a in attempts) >= 3:
                continue
            choices.append((sum(group["issues"].values()), key))
        if benchmark and sum(a["family"] == benchmark and a["ts"] > now - 7 * DAY for a in attempts) >= 3:
            return "weekly-limit"
        if not benchmark and not choices:
            return "idle"
        key = benchmark or max(choices)[1]
        issues = {"benchmark": 1} if benchmark else dict(groups[key]["issues"])
        past = [h for h in history if h["family"] == key]
        folder.mkdir(mode=0o700)
        record = dict(day=day, ts=now, family=key, issues=issues, diagnosis=diagnosis(past))
        write(folder / "start.json", json.dumps(record))
        try:
            plan = validate(key, designer(key, issues, past), past)
            write(folder / "proposal.json", json.dumps(plan, ensure_ascii=False))
            pairs = evaluate(key, plan)
            scores = [{k: [a["full"], a["partial"], a["unread"]] for k,a in p.items()} for p in pairs]
            record.update(proposal=plan, pairs=pairs, scores=scores, status=decision(pairs))
            payload = json.dumps(record, ensure_ascii=False, indent=2)
            write(folder / "复盘.md", markdown(record))
            write(folder / "report.json", payload)
            if record["status"] == "review":
                request = {"action": "manual_review_only", "family": key, "day": day,
                           "sha256": hashlib.sha256(payload.encode()).hexdigest(), "proposal": plan}
                write(folder / "review-request.json", json.dumps(request, ensure_ascii=False, indent=2))
            return record["status"]
        except Exception as exc:
            write(folder / "error.json", json.dumps({"error": type(exc).__name__}))
            raise


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--benchmark", choices=PROBES)
    parser.add_argument("--out", type=Path, default=lab.DATA / "discovery")
    args = parser.parse_args()
    try:
        print(run(args.out, args.benchmark))
    except Exception as error:
        raise SystemExit("discovery stopped: " + type(error).__name__) from None
