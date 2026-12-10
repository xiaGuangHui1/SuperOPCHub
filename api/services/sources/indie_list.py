"""名单导入：把公开的「中国独立开发者」列表，转成可用的 OPC 档案。

为什么从这份名单开始：
    「有产品的一人公司」比「接单的个人站」好找得多——他们本来就把产品挂在公开列表里。
    列表里每条都带开发者名、GitHub、产品地址和一句话描述，等于现成的 972 份半成品档案。

做什么：
    1. 拉列表 → 解析成 {开发者, GitHub, 产品[]}
    2. 逐个抓产品页/个人站 → 抽联系方式、服务/定价信号
    3. 输出 data/sources/opc_indie.json，字段与 person_profiles 对齐，供后续入库

判据（与 discover.py 同一套）：
    有产品 ≠ 能接单。这里先只打「有产品」标签；「可接单」要看到服务页、报价或接单字样才算。

用法（在 api/ 目录）：

    PYTHONPATH=. .venv/bin/python -m services.sources.indie_list --limit 40
    PYTHONPATH=. .venv/bin/python -m services.sources.indie_list --out data/sources/opc_indie.json
"""

from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List
from urllib.parse import urlparse

import httpx
import subprocess

from services.sources.discover import SIGNALS, UA, _text_of

#: 这些域名是平台/商店，不是个人站 —— 遇到就改用 GitHub 上留下的个人主页
PLATFORM_HOSTS = re.compile(
    r"(afdian|apps\.apple|play\.google|github\.com|gitee|steam|itch\.io|taobao|tmall|"
    r"xiaohongshu|weixin|youtube|bilibili|douyin|zhihu|juejin|csdn|producthunt|"
    r"vercel\.app|netlify\.app|pages\.dev|cloudflare|notion\.so|feishu|yuque)", re.I)

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
LIST_URL = "https://raw.githubusercontent.com/1c7/chinese-independent-developer/master/README.md"


def fetch_list() -> List[Dict]:
    with httpx.Client(timeout=25, follow_redirects=True, headers={"User-Agent": UA}) as c:
        r = c.get(LIST_URL)
    r.raise_for_status()

    devs: List[Dict] = []
    cur: Dict | None = None
    for line in r.text.splitlines():
        h = re.match(r"^####\s*(.+?)\s*-\s*\[[Gg]it[Hh]ub\]\((https?://github\.com/[^)]+)\)", line)
        if h:
            cur = {"name": h.group(1).strip(), "github": h.group(2).strip(), "projects": []}
            devs.append(cur)
            continue
        m = re.match(r"^\s*[*-]\s*.*?\[([^\]]+)\]\((https?://[^)]+)\)(.*)$", line)
        if m and cur and "github.com" not in m.group(2):
            cur["projects"].append({
                "title": m.group(1).strip(),
                "url": m.group(2).strip(),
                "desc": m.group(3).strip(" ：:")[:200],
            })
    return [d for d in devs if d["projects"]]


def _gh_token() -> str:
    try:
        return subprocess.check_output(["gh", "auth", "token"], text=True, timeout=8).strip()
    except Exception:
        return ""


_GH_HDR: Dict[str, str] = {}


def gh_user(login: str) -> Dict:
    """GitHub 公开资料：blog/name/bio/location —— 个人站和公开邮箱常在这里。"""
    if not _GH_HDR:
        tok = _gh_token()
        _GH_HDR.update({"User-Agent": UA, **({"Authorization": f"Bearer {tok}"} if tok else {})})
    try:
        with httpx.Client(timeout=10, headers=_GH_HDR) as c:
            r = c.get(f"https://api.github.com/users/{login}")
        return r.json() if r.status_code == 200 else {}
    except Exception:
        return {}


def scan_site(url: str) -> Dict:
    """抓一个产品页：拿标题、联系方式、服务/接单信号。"""
    pu = urlparse(url)
    base = f"{pu.scheme or 'https'}://{pu.netloc}"
    pages = []
    with httpx.Client(timeout=12, follow_redirects=True, headers={"User-Agent": UA}) as c:
        for path in dict.fromkeys((pu.path or "/", "/", "/about", "/contact", "/pricing")):
            try:
                r = c.get(base + path)
                if r.status_code == 200:
                    pages.append(r.text[:300000])
            except Exception:
                continue
            time.sleep(0.2)

    text = " ".join(_text_of(h) for h in pages)
    title = ""
    if pages:
        m = re.search(r"<title[^>]*>(.*?)</title>", pages[0], re.S)
        title = (m.group(1).strip()[:60] if m else "")
    hits = [k for k, p in SIGNALS.items() if re.search(p, text, re.I)]
    emails = list(dict.fromkeys(
        e for e in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]{2,}", text)
        if not re.search(r"(png|jpg|gif|sentry|example)", e, re.I)
    ))[:2]
    return {
        "title": title,
        "ok": bool(pages),
        "signals": hits,
        "emails": emails,
        # 「能接单」的证据门槛比发现脚本更严：要看到服务页/报价类信号
        "take_orders": bool({"接单", "承接"} & set(hits)) or ({"服务", "报价"} <= set(hits)),
    }


def build(limit: int = 0) -> List[Dict]:
    devs = fetch_list()
    if limit:
        devs = devs[:limit]
    out: List[Dict] = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {}
        for d in devs:
            login = d["github"].rstrip("/").split("/")[-1]
            gh = gh_user(login)
            blog = (gh.get("blog") or "").strip()
            if blog and not blog.startswith("http"):
                blog = "https://" + blog
            # 优先用 GitHub 上留的个人主页；没有就用第一个非平台的商品/项目页
            pick = None
            if blog and not PLATFORM_HOSTS.search(blog):
                pick = {"title": "个人主页", "url": blog, "desc": (gh.get("bio") or "")[:200]}
            if not pick:
                for proj in d["projects"]:
                    if not PLATFORM_HOSTS.search(proj["url"]):
                        pick = proj
                        break
            if not pick:
                out.append({
                    "host": "", "name": d["name"], "github": d["github"], "site": "",
                    "product": d["projects"][0]["title"], "desc": d["projects"][0]["desc"],
                    "signals": [], "emails": [], "has_product": True, "take_orders": False,
                    "reachable": False, "note": "只有平台页，等抓 GitHub README 或社媒",
                })
                continue
            futs[ex.submit(scan_site, pick["url"])] = (d, pick)
        for f in as_completed(futs):
            d, p = futs[f]
            try:
                scan = f.result()
            except Exception as e:
                scan = {"ok": False, "error": type(e).__name__, "signals": [], "emails": [], "take_orders": False, "title": ""}
            out.append({
                "host": (urlparse(p["url"]).hostname or "").lower().removeprefix("www."),
                "name": d["name"],
                "github": d["github"],
                "site": p["url"],
                "product": p["title"],
                "desc": p["desc"],
                "signals": scan["signals"],
                "emails": scan["emails"],
                "has_product": True,
                "take_orders": scan["take_orders"],
                "reachable": scan["ok"],
            })
    out.sort(key=lambda r: (not r["take_orders"], not r["reachable"], r["host"]))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="导入独立开发者名单，产出 OPC 档案")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 个开发者（试跑用）")
    ap.add_argument("--out", default=str(DATA_DIR / "sources" / "opc_indie.json"))
    args = ap.parse_args()

    rows = build(args.limit)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1))

    ok = sum(1 for r in rows if r["reachable"])
    mail = sum(1 for r in rows if r["emails"])
    orders = sum(1 for r in rows if r["take_orders"])
    print(f"开发者 {len(rows)} 个 → {out}")
    print(f"  站点可达 {ok}，有邮箱 {mail}，可接单 {orders}")


if __name__ == "__main__":
    main()
