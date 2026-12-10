"""发现：从公开搜索接口找「明确接单」的个人站，并逐站核实。

两条腿：
  1. 发现（discover）—— 关键词矩阵 × 搜索 API，产出候选域名
  2. 核实（verify）—— 逐站抓首页 + 服务页，按信号打分，抽证据句和公开邮箱

设计取舍：
  · 只用官方/正规搜索接口（Google CSE / Brave），不碰爬搜索引擎结果页——那既违规也活不长
  · 搜索结果是「候选」，不是「结论」：必须过核实这一关，否则池子会被平台和教程灌满
  · 核实只读公开页面，遵守 robots，按域名限速；拿不到就留空，不猜

用法（在 api/ 目录）：

    # 发现：需要 SEARCH_PROVIDER + SEARCH_API_KEY（Google 还需要 SEARCH_CX）
    PYTHONPATH=. .venv/bin/python -m services.sources.discover --provider google --out data/sources/harvest.json

    # 核实：对候选逐个评分
    PYTHONPATH=. .venv/bin/python -m services.sources.discover --verify data/sources/harvest.json \
        --out data/sources/harvest-verified.json

    # 只跑核实、看已知样本的得分（校准阈值用）
    PYTHONPATH=. .venv/bin/python -m services.sources.discover --verify known.json --min-score 3
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"

UA = "SuperOPCHubBot/0.1 (+https://github.com/xiaGuangHui1/SuperOPCHub; polite crawler)"
TIMEOUT = 12.0

#: 关键词矩阵：句式 × 服务类型。故意拆开，避免长句被搜索引擎拆散
QUERY_PATTERNS = [
    "承接{thing} 个人",
    "{thing}定制 报价 案例",
    "独立开发者 {thing}",
    "{thing}外包 个人 接单",
]
THINGS = [
    "小程序开发", "网站开发", "后台管理系统", "前端开发", "全栈开发",
    "AI 应用开发", "自动化脚本", "数据采集", "企业官网", "APP 开发",
]

#: 这些域名的页面是平台/媒体/文库，不是个人站
BLOCK_DOMAINS = re.compile(
    r"(v2ex|zhihu|csdn|juejin|cnblogs|baidu\.|sohu|weixin|xiaohongshu|douyin|bilibili|"
    r"58\.com|zbj\.com|proginn|epwk|tasker|upwork|fiverr|freelancer|linkedin|github\.com|"
    r"gitee|toutiao|jianshu|dcloud|zhaopin|wikipedia|apps\.microsoft|php\.cn|itmop|"
    r"hostbbs|douban|nextdoor|wix\.com|contra\.com|workspace\.ru)",
    re.I,
)

#: 服务页的常见路径 —— 有这些页面，接单概率高得多
SERVICE_PATHS = (
    "/services", "/service", "/pricing", "/price", "/work", "/works",
    "/portfolio", "/projects", "/cases", "/about", "/about-me", "/cooperation", "/contact",
)

SIGNALS = {
    "接单": r"接单|可接单|接活|接私活|可以接|在线接",
    # 「承接」必须跟在具体业务后面，避免文章里「平台承接」这类泛用
    "承接": r"承接[^。]{0,12}(开发|项目|定制|网站|小程序|软件|设计|系统)|定制开发|外包开发|按项目报价",
    "服务": r"服务范围|业务范围|提供服务|我的服务|技术服务|服务项目|我能做什么|服务内容",
    "报价": r"报价方案|报价表|起步价|元起|¥\s?\d|价格区间|按项目报价|按里程碑",
    "案例": r"作品集|客户案例|项目案例|portfolio",
    "联系": r"微信|邮箱|联系我|contact|@[\w-]+\.[\w.]+",
}


def build_queries() -> List[str]:
    out: List[str] = []
    for thing in THINGS:
        for pat in QUERY_PATTERNS:
            out.append(pat.format(thing=thing))
    return out


# ---------------------------------------------------------------- 发现

def _google(q: str, key: str, cx: str, num: int = 10) -> List[str]:
    """Google Custom Search JSON API：每天 100 次免费。"""
    url = "https://www.googleapis.com/customsearch/v1"
    params = {"key": key, "cx": cx, "q": q, "num": min(num, 10), "hl": "zh-CN", "gl": "cn"}
    with httpx.Client(timeout=TIMEOUT) as c:
        r = c.get(url, params=params)
    r.raise_for_status()
    return [it.get("link", "") for it in (r.json().get("items") or [])]


def _brave(q: str, key: str, num: int = 10) -> List[str]:
    """Brave Search API：每月 2000 次免费。"""
    url = "https://api.search.brave.com/res/v1/web/search"
    headers = {"X-Subscription-Token": key, "Accept": "application/json"}
    with httpx.Client(timeout=TIMEOUT) as c:
        r = c.get(url, params={"q": q, "count": num, "country": "cn", "search_lang": "zh-hans"}, headers=headers)
    r.raise_for_status()
    return [it.get("url", "") for it in ((r.json().get("web") or {}).get("results") or [])]


def _serper(q: str, key: str, num: int = 10) -> List[str]:
    """Serper：Google 结果的代理服务，免费额度 2500 次。

    ⚠️ 它属于「代理抓 Google」的路子，条款上是灰色地带。
       只建议用来做一次性探索、验证产出；长期跑请换官方 Google CSE 或 Brave。
    """
    url = "https://google.serper.dev/search"
    headers = {"X-API-KEY": key, "Content-Type": "application/json"}
    with httpx.Client(timeout=TIMEOUT) as c:
        r = c.post(url, headers=headers, json={"q": q, "num": num, "gl": "cn", "hl": "zh-cn"})
    r.raise_for_status()
    return [it.get("link", "") for it in (r.json().get("organic") or [])]


def _host(u: str) -> str:
    return (urlparse(u).hostname or "").lower().removeprefix("www.")


def discover(provider: str, key: str, cx: str, limit_queries: int = 0) -> Dict[str, Dict]:
    queries = build_queries()
    if limit_queries:
        queries = queries[:limit_queries]

    found: Dict[str, Dict] = {}
    for i, q in enumerate(queries, 1):
        try:
            if provider == "google":
                links = _google(q, key, cx)
            elif provider == "serper":
                links = _serper(q, key)
            else:
                links = _brave(q, key)
        except Exception as e:  # 单条查询失败不该毁掉整批
            print(f"  [{i}/{len(queries)}] {q} → {type(e).__name__}")
            continue
        added = 0
        for u in links:
            d = _host(u)
            if not d or BLOCK_DOMAINS.search(d) or BLOCK_DOMAINS.search(u):
                continue
            if d not in found:
                found[d] = {"url": u, "queries": []}
                added += 1
            found[d]["queries"].append(q)
        print(f"  [{i}/{len(queries)}] {q} → {len(links)} 条，新增 {added} 个域名")
        time.sleep(1.0)  # 对接口客气一点
    return found


# ---------------------------------------------------------------- 核实

def _robots_ok(client: httpx.Client, base: str) -> bool:
    try:
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(base.rstrip("/") + "/robots.txt")
        r = client.get(rp.url, timeout=6)
        rp.parse(r.text.splitlines())
        return rp.can_fetch(UA, base)
    except Exception:
        return True  # 读不到 robots 时按「可以」处理，但下面仍限速


def _text_of(html: str) -> str:
    t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t)


def verify_one(item: Tuple[str, Dict]) -> Dict:
    host, info = item
    url = info["url"]
    pu = urlparse(url)
    base = f"{pu.scheme or 'https'}://{pu.netloc or host}"
    pages: List[Tuple[str, str]] = []
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True, headers={"User-Agent": UA}) as c:
        if not _robots_ok(c, base):
            return {"host": host, "url": url, "skipped": "robots", "score": -1, "signals": [], "evidence": [], "emails": []}
        own = urlparse(url).path or "/"
        for path in dict.fromkeys(("/", own) + SERVICE_PATHS):
            for attempt in range(2):
                try:
                    r = c.get(base + path)
                    if r.status_code == 200:
                        pages.append((path, r.text[:400000]))
                    break
                except Exception:
                    if attempt == 1:
                        break
                    time.sleep(0.6)
            time.sleep(0.25)  # 同站限速

    hits: List[str] = []
    evidence: List[str] = []
    emails: List[str] = []
    hit_paths: List[str] = []
    for path, html in pages:
        hit_paths.append(path)
        text = _text_of(html)
        for name, pat in SIGNALS.items():
            if name not in hits and re.search(pat, text, re.I):
                hits.append(name)
                m = re.search(rf"[^。\n]{{0,40}}(?:{pat})[^。\n]{{0,60}}", text, re.I)
                if m:
                    evidence.append(m.group(0).strip()[:120])
        emails += re.findall(r"[\w.+-]+@[\w-]+\.[\w.]{2,}", text)
        if len(hits) >= 6 and emails:
            break

    emails = list(dict.fromkeys(e for e in emails if not re.search(r"(png|jpg|gif|example|sentry|wixpress)", e, re.I)))[:3]
    # 判定：必须有联系方式 + 至少两类非联系信号 + 至少一条「接单/承接」的强信号
    hard = bool({"接单", "承接"} & set(hits)) or ({"服务", "报价"} <= set(hits))
    qualified = ("联系" in hits) and len(set(hits) - {"联系"}) >= 2 and hard
    return {
        "host": host,
        "url": url,
        "score": len(hits),
        "qualified": qualified,
        "signals": hits,
        "evidence": evidence[:4],
        "emails": emails,
        "service_pages": [p for p in hit_paths if p != "/"],
    }


def verify_all(found: Dict[str, Dict], min_score: int = 3, workers: int = 4) -> List[Dict]:
    results: List[Dict] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(verify_one, it): it[0] for it in found.items()}
        for f in as_completed(futs):
            try:
                results.append(f.result())
            except Exception as e:
                results.append({"host": futs[f], "score": -1, "error": type(e).__name__})
    results.sort(key=lambda r: -r.get("score", -1))
    return [r for r in results if r.get("qualified") and r.get("score", -1) >= min_score]


def main() -> None:
    ap = argparse.ArgumentParser(description="发现 + 核实「明确接单」的个人站")
    ap.add_argument("--provider", choices=["google", "brave", "serper"], default=os.getenv("SEARCH_PROVIDER", "google"))
    ap.add_argument("--limit-queries", type=int, default=0, help="只跑前 N 条查询（试额度用）")
    ap.add_argument("--out", default=str(DATA_DIR / "sources" / "harvest.json"))
    ap.add_argument("--verify", metavar="FILE", help="核实模式：读候选文件，不调用搜索接口")
    ap.add_argument("--min-score", type=int, default=3, help="核实通过的最低信号数（满分 6）")
    args = ap.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if args.verify:
        found = json.loads(Path(args.verify).read_text())
        print(f"核实 {len(found)} 个候选（阈值 {args.min_score}/6）…")
        results = verify_all(found, min_score=args.min_score)
        out_path.write_text(json.dumps(results, ensure_ascii=False, indent=1))
        print(f"通过 {len(results)} 个 → {out_path}")
        for r in results[:20]:
            print(f"  {r['score']}/6  {r['host']:28} {','.join(r['signals'])}")
        return

    key = os.getenv("SEARCH_API_KEY", "")
    cx = os.getenv("SEARCH_CX", "")
    if not key or (args.provider == "google" and not cx):
        raise SystemExit(
            "缺少搜索接口凭据。\n"
            "  Google：SEARCH_API_KEY + SEARCH_CX\n"
            "  Brave ：SEARCH_API_KEY\n"
            "把它们写进 api/.env（不进仓库），然后重跑。"
        )
    found = discover(args.provider, key, cx, args.limit_queries)
    out_path.write_text(json.dumps(found, ensure_ascii=False, indent=1))
    print(f"发现 {len(found)} 个候选域名 → {out_path}")


if __name__ == "__main__":
    main()
