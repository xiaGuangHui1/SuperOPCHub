"""抓取：把种子站点的正文抓下来，落成可索引的文本。

设计参考 Marginalia 的 crawling-process，但只保留三条对「一个人维护」重要的：
  1. 按域名限速（别把一个站打挂，也别被封 IP）
  2. 失败两次就退避（死站不反复烧时间）
  3. 原始页留档（出问题能回看，抽取规则改了能重跑）

产物：
  data/raw_html/<host>.html   原始页（只留最新一份）
  data/text/<host>.txt        抽出来的正文（indexer 直接读）
  data/dead_sites.json        打不开的站（累加，带时间）

用法（在 api/ 目录）：

    PYTHONPATH=. .venv/bin/python -m services.crawl.fetch --limit 200
    PYTHONPATH=. .venv/bin/python -m services.crawl.fetch --limit 50 --workers 4
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
HTML_DIR = DATA_DIR / "raw_html"
TEXT_DIR = DATA_DIR / "text"
SEEDS = DATA_DIR / "seeds.json"
DEAD = DATA_DIR / "dead_sites.json"

# ⚠️ HTTP 请求头只能是 ASCII —— 之前把中文写进 UA，直接 UnicodeEncodeError
UA = "SuperOPCHubBot/0.1 (+https://github.com/xiaGuangHui1/SuperOPCHub; polite crawler)"
MAX_BYTES = 2 * 1024 * 1024      # 单页最多读 2MB，防止遇到大文件
TIMEOUT = 10.0                   # 单次请求超时（15s 太宽容：坏站会把并发放干）
ATTEMPTS = 2                     # 失败重试次数（含首次）
RETRY_BACKOFF = 0.8              # 退避秒数

#: 站上哪些页面值得读：首页 + 关于/项目/作品这类「自我介绍页」
CANDIDATE_PATHS = ("/", "/about", "/contact")  # contact 页专门用来捞邮箱


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


class Robots:
    """按域名缓存 robots.txt，避免每个 URL 都去拉一次。"""

    def __init__(self) -> None:
        self._cache: Dict[str, Optional[urllib.robotparser.RobotFileParser]] = {}

    def allowed(self, url: str, client: httpx.Client) -> bool:
        host = _host(url)
        if host not in self._cache:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = client.get(f"https://{host}/robots.txt", timeout=6.0, follow_redirects=True)
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except Exception:
                rp.parse([])
            self._cache[host] = rp
        rp = self._cache[host]
        try:
            return True if rp is None else rp.can_fetch(UA, url)
        except Exception:
            return True


def extract_text(html: str) -> str:
    """正文抽取：优先 trafilatura，失败退回朴素去标签。"""
    try:
        out = trafilatura.extract(
            html,
            include_comments=False,
            include_tables=True,
            favor_precision=True,
        )
        if out and len(out.strip()) > 40:
            return out.strip()
    except Exception:
        pass
    # 兜底：去掉脚本/样式，压掉标签
    body = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", body)
    text = re.sub(r"\s+", " ", text)
    return text.strip()[:20000]


def fetch_site(seed: Dict, robots: Robots, host_delay: float) -> Tuple[str, str, str]:
    """抓一个站。返回 (host, 结果, 说明)；结果 ∈ ok / empty / failed / blocked。"""
    host = seed.get("host") or _host(seed.get("url") or "")
    url = seed.get("url") or f"https://{host}/"
    if not host:
        return ("", "failed", "没有 host")

    chunks: List[str] = []
    ok_any = False

    with httpx.Client(
        headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"},
        timeout=TIMEOUT,
        follow_redirects=True,
    ) as client:
        # 只读 2-4 个页面：首页优先，其余看站内有没有
        for path in CANDIDATE_PATHS:
            target = urljoin(url, path)
            if not robots.allowed(target, client):
                if path == "/":
                    return (host, "blocked", "robots 不允许")
                continue
            for attempt in range(ATTEMPTS):
                try:
                    r = client.get(target)
                    if r.status_code >= 400:
                        break
                    if len(r.content) > MAX_BYTES:
                        break
                    text = extract_text(r.text)
                    if text:
                        chunks.append(text)
                        ok_any = True
                        if path == "/":
                            # 首页就存原始 HTML，其他页不存（省空间）
                            HTML_DIR.mkdir(parents=True, exist_ok=True)
                            (HTML_DIR / f"{host}.html").write_text(r.text[:MAX_BYTES], encoding="utf-8")
                    break
                except Exception:
                    if attempt + 1 < ATTEMPTS:
                        time.sleep(RETRY_BACKOFF)
            time.sleep(host_delay)  # 同一个站的两个页面之间也停一下

    if not ok_any:
        return (host, "failed", "打不开或没有正文")

    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    body = "\n\n".join(dict.fromkeys(chunks))  # 去重保序
    (TEXT_DIR / f"{host}.txt").write_text(body, encoding="utf-8")

    if len(body) < 120:
        return (host, "empty", f"正文太短（{len(body)} 字）")
    return (host, "ok", f"{len(body)} 字")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=200, help="本次抓多少个站")
    ap.add_argument("--workers", type=int, default=8, help="并发数")
    ap.add_argument("--host-delay", type=float, default=0.8, help="同站两次请求之间等几秒")
    ap.add_argument("--only-unfetched", action="store_true", help="跳过已经有正文的站")
    args = ap.parse_args()

    if not SEEDS.exists():
        print("没有 data/seeds.json，先跑 services.crawl.seed")
        return

    seeds = json.loads(SEEDS.read_text(encoding="utf-8"))
    # ⚠️ 删除通道：本人要求删掉的站，不再抓
    removed = {}
    rp = DATA_DIR / "removed.json"
    if rp.exists():
        try:
            removed = json.loads(rp.read_text(encoding="utf-8")) or {}
        except Exception:
            removed = {}
    if removed:
        seeds = [s for s in seeds if s.get("host") not in removed]
    # 已知死站不再浪费超时：dead_sites.json 里的直接跳过
    try:
        dead_known = json.loads(DEAD.read_text(encoding="utf-8")) if DEAD.exists() else {}
    except Exception:
        dead_known = {}
    if dead_known:
        before = len(seeds)
        seeds = [s for s in seeds if s.get("host") not in dead_known]
        if before != len(seeds):
            print(f"跳过已知死站 {before - len(seeds)} 个")

    if args.only_unfetched:
        seeds = [s for s in seeds if not (TEXT_DIR / f"{s['host']}.txt").exists()]
    seeds = seeds[: args.limit]
    print(f"本次 {len(seeds)} 个站，并发 {args.workers}，同站间隔 {args.host_delay}s\n")

    robots = Robots()
    stats = {"ok": 0, "empty": 0, "failed": 0, "blocked": 0}
    dead: Dict[str, str] = {}
    t0 = time.monotonic()

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(fetch_site, s, robots, args.host_delay): s for s in seeds}
        for n, fut in enumerate(as_completed(futures), 1):
            host, status, note = fut.result()
            stats[status] = stats.get(status, 0) + 1
            if status == "failed" and host:
                dead[host] = datetime.now().strftime("%Y-%m-%d")
            print(f"[{n}/{len(seeds)}] {status:7} {host:32} {note}")

    elapsed = time.monotonic() - t0
    print(f"\n完成：{stats} | 用时 {elapsed:.0f}s | 平均 {elapsed/max(1,len(seeds)):.1f}s/站")

    if dead:
        try:
            old = json.loads(DEAD.read_text(encoding="utf-8")) if DEAD.exists() else {}
            old = old if isinstance(old, dict) else {}
        except Exception:
            old = {}
        old.update(dead)
        DEAD.write_text(json.dumps(old, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"新增死站 {len(dead)} 个 → {DEAD}")

    print("\n下一步：重跑索引把新正文吃进去")
    print("  PYTHONPATH=. .venv/bin/python -m services.local_search.indexer")


if __name__ == "__main__":
    main()
