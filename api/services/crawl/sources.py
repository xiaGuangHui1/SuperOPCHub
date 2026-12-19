"""Discover professional directories. Never write unreviewed profiles to the live index."""
import fcntl
import http.client
import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from services.crawl import grow, directory, structure

FIELDS = {
    "墙绘": ("找墙绘画师", "墙绘画师 平台", r"墙绘|壁画|墙体彩绘|画师"),
    "摄影": ("摄影师 约拍平台", "找摄影师 约拍", r"摄影师|摄影作品|摄影服务"),
    "设计": ("设计师列表 室内设计师", "找设计师 设计师列表", r"设计师|设计作品|品牌设计"),
}
# Public examples used as a comparison when the provider returns too few directories.
SEEDS = {"设计": "https://www.shejiben.com/zsj/designer/", "摄影": "https://p.aiyaopai.com/"}
PREFIX = r"grapher|painter|designer|designers|photographer|photographers|artist|artists|member|user|people|profile|space|u|sjs|shejishi|zuozhe|author"
ROUTE = re.compile(rf"/((?:[a-z]{{2,12}}/)?(?:{PREFIX}))/([a-z0-9_-]{{1,48}}?)(\.html?)?/?",re.I)
BAD = {"login","register","index","list","search","all","new","hot","detail","edit","settings","home","about"}
NETWORK = (OSError, http.client.HTTPException, UnicodeError, ValueError)


def safe(url):
    try:
        site = grow.origin(url)
        p = urlsplit(url)
        if not site or p.query or p.fragment or not re.fullmatch(r"/[a-zA-Z0-9._/-]{0,120}",p.path or "/"):
            return None
        if (".." in p.path or "//" in p.path or grow.PRIVATE.search(p.path)
                or re.search(r"/(logout|login|admin|api|account|delete|download|register)(/|\.|$)",p.path,re.I)):
            return None
        return site[1].rstrip("/") + (p.path or "/")
    except ValueError:
        return None


def groups(url, html, labels=None):
    page = grow.Page()
    page.feed(html)
    page.close()
    paths = defaultdict(dict)
    for href,label in page.links:
        try:
            link = urlsplit(urljoin(url,href))
        except ValueError:
            continue
        if (link.scheme not in ("http","https") or link.netloc.lower()!=urlsplit(url).netloc.lower()
                or link.query or link.fragment):
            continue
        if structure.SKIP.search(link.path.rsplit("/",1)[0]):
            continue
        match = ROUTE.fullmatch(link.path)
        if match:
            if match[2].lower() in BAD or (grow.PRIVATE.search(match[2]) and not match[2].isdigit()):
                continue
            template = "/" + match[1] + "/{id}" + (match[3] or "")
            identifier = match[2].lower()
        else:
            proposed = structure.infer(link.path,label)
            if not proposed:
                continue
            template,identifier = proposed
        if labels is not None and label:
            labels[link.path].append(label)
        paths[template].setdefault(identifier,link.path)
    return sorted(((t,list(p.values())) for t,p in paths.items() if len(p)>=3),
                  key=lambda item:-len(item[1]))


def evidence(html, field):
    page = grow.Page()
    page.feed(html)
    page.close()
    body = " ".join(page.parts)
    if (grow.EXCLUDE.search(body) or not re.search(FIELDS[field][2],page.title+" "+body)
            or not re.search(r"个人简介|个人介绍|关于我|关于画师|擅长|从业|个人资料|个人主页|所在地",body)
            or not re.search(r"作品|案例|项目经验",body)):
        return ""
    return re.sub(r"\s+","",page.title).casefold()[:120]


def inspect(url, field, stats, request, sleep, stop, banned):
    base = grow.origin(url)[1]
    def fetch(path):
        if stop():
            raise grow.Skip("budget")
        stats["attempts"] += 1
        return request(base,path,stats)
    code,_,text = fetch("/robots.txt")
    if code not in (200,404,410) or (code==200 and ("<html" in text.lower() or "�" in text)):
        raise grow.Skip("robots_unavailable")
    rules = RobotFileParser()
    rules.parse(text.splitlines() if code == 200 else [])
    rate = rules.request_rate(grow.BOT)
    delay = max(1,rules.crawl_delay(grow.BOT) or 0,rate.seconds/rate.requests if rate else 0)
    if delay>8:
        raise grow.Skip("delay")

    def read(path):
        full = base.rstrip("/") + path
        if (not rules.can_fetch(grow.BOT,full) or directory.key(full) in banned
                or grow.origin(full)[0]+path in banned):
            raise grow.Skip("optout")
        sleep(delay)
        code,kind,html = fetch(path)
        if code!=200 or kind not in ("text/html","application/xhtml+xml") or "�" in html:
            raise grow.Skip("unavailable")
        return html

    labels = defaultdict(list)
    paths = groups(url,read(urlsplit(url).path),labels)
    if not paths:
        return {"state":"no_pattern"}
    template,profiles = paths[0]
    inferred = not ROUTE.fullmatch(profiles[0])
    result = dict(template=template,links=len(profiles),state="weak",distinct=0,
                  route="learned" if inferred else "known")
    baseline, samples = [], []
    rule = {}
    # One unusable training page may be skipped. Never replace a validation failure.
    excluded = 0
    for path in profiles[:5]:
        try:
            html = read(path)
            features = structure.features(html,labels[path],FIELDS[field][2],base.rstrip("/")+path)
            if len(samples)<2 and not features and len(profiles)>=5 and not excluded:
                excluded += 1
                continue
            baseline.append(evidence(html,field))
            samples.append(features)
        except grow.Skip as exc:
            result["state"]=str(exc)
            return result
        if len(samples)==2:
            rule = structure.fit(samples)
            if not rule or len(profiles)<4:
                break
        if len(samples)==4:
            break
    result["skipped_training"]=excluded
    result["distinct"]=len(set(filter(None,baseline[:2])))
    study = structure.evaluate(rule,samples,baseline)
    result["study"] = study
    if study["state"]=="manual_review":
        result["state"]="review"
    elif not inferred and result["distinct"]==2 and study["state"]!="drift":
        result["state"]="review"
    return result


def run(data,now=None,search=grow.discover,request=grow.get,sleep=time.sleep,examples=None):
    now = now or datetime.now(grow.ZONE)
    root = data/"sources"
    root.mkdir(mode=0o700,exist_ok=True)
    def paused():
        return any(p.exists() for p in (root/"PAUSE",data/"PAUSE",data/"growth"/"PAUSE"))
    with (root/".lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        folder = root/now.date().isoformat()
        if paused() or folder.exists():
            return "paused" if paused() else "daily-limit"
        folder.mkdir(mode=0o700)
        start = time.monotonic()
        stats,rows,seen = Counter(),[],set()
        known = {directory.HOST}
        for past in sorted(root.glob("*/report.json"))[-7:]:
            known.update(row["host"] for row in json.loads(past.read_text())["rows"]
                         if row["state"]=="review")
        def stop():
            return paused() or stats["attempts"]>=24 or time.monotonic()-start>165
        for field, variants in FIELDS.items():
            if stop():
                break
            stats["queries"]+=1
            try:
                urls=search(variants[now.date().toordinal()%2])
            except Exception:
                stats["search_errors"]+=1
                urls=[]
            stats["raw_hits"] += len(urls)
            if not urls:
                stats["empty_queries"] += 1
            count=0
            candidates=[]
            for raw in urls[:10]:
                url=safe(raw)
                if not url:
                    stats["invalid_url"]+=1
                    continue
                host=grow.origin(url)[0]
                if host in known:
                    stats["known"]+=1
                    continue
                # Individual portfolios are not directories. Inspect their public homepage.
                if ROUTE.fullmatch(urlsplit(url).path):
                    url=grow.origin(url)[1]
                candidates.append(url)
            candidates.sort(key=lambda u: not re.search(r"designer|list|sheji|photograph|painter|artist",urlsplit(u).path,re.I))
            seed=(examples or {}).get(field)
            sources=[(url,"search") for url in candidates]
            if seed and seed not in candidates and not any(grow.origin(u)[0]==grow.origin(seed)[0] for u in candidates):
                sources.insert(1,(seed,"example"))
            for raw,provenance in sources:
                if count>=2 or stop():
                    break
                url=safe(raw)
                if not url:
                    continue
                host=grow.origin(url)[0]
                banned=grow.blocked(data)
                if host in seen or host in known or host in banned:
                    continue
                seen.add(host)
                count+=1
                try:
                    result=inspect(url,field,stats,request,sleep,stop,banned)
                except grow.Skip as exc:
                    result={"state":str(exc)}
                except NETWORK:
                    result={"state":"network"}
                rows.append(dict(field=field,host=host,source=provenance,**result))
        stats["review"]=sum(row["state"]=="review" for row in rows)
        stats["domains"]=len(rows)
        stats["discovered"]=sum(row["state"]=="review" and row["source"]=="search" for row in rows)
        result=dict(stats=stats,rows=rows)
        lines = ["# 专业目录发现 · "+folder.name,"",
                 "目录与提取规则分别复核。仅规则通过两页独立验证才提交规则建议，未自动入库。",
                 "",f"搜索 {stats['queries']} 次，搜索异常 {stats['search_errors']} 次，检查 {len(rows)} 个来源，待复核 {stats['review']} 个。",""]
        lines.append(f"原始搜索结果 {stats['raw_hits']} 条，空查询 {stats['empty_queries']} 次，已知来源 {stats['known']} 条，网址被筛除 {stats['invalid_url']} 条。")
        lines.append(f"来自搜索发现的待复核目录 {stats['discovered']} 个。预设对照单列。")
        for row in rows:
            origin = "搜索发现" if row["source"] == "search" else "预设对照"
            lines.append(f"- {origin} · {row['field']} · {row['host']} · {row['state']} · {row.get('template','')} "
                         f"链接 {row.get('links',0)} 个，独立样本 {row.get('distinct',0)} 个")
        pending = []
        for row in rows:
            study = row.get("study")
            if not study:
                continue
            lines += ["", "## " + row["host"] + " · " + study["state"],
                      "路径类型 " + row["route"] + "，训练页 2 个，验证页 " + str(study["holdout"]) + " 个。",
                      f"跳过的不可用训练页 {row['skipped_training']} 个。",
                      "字段特征 " + json.dumps(study["rule"],ensure_ascii=False),
                      f"旧规则命中 {study['baseline']} 页，新规则结构一致 {study['passed']} 页。两者不代表真实匹配率。",
                      "缺失或重复 " + json.dumps(study.get("misses",{}))]
            if study["state"]=="manual_review":
                pending.append(row)
        if pending:
            (folder/"structure-review.json").write_text(json.dumps(
                {"action":"manual_review_only","proposals":pending},ensure_ascii=False,indent=2))
        (folder/"复盘.md").write_text("\n".join(lines)+"\n")
        (folder/"report.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
        return result


if __name__=="__main__":
    os.umask(0o077)
    print(json.dumps(run(grow.indexer.DATA_DIR,examples=SEEDS),ensure_ascii=False))
