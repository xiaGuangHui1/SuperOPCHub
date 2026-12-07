"""把手上所有来源的站点，合成一张去重的种子表。

用法（在 api/ 目录）：
    PYTHONPATH=. .venv/bin/python -m services.crawl.seed

输入：
  data/records.json         主池（1571 条，来自博客目录抓取 + 少量登记）
  data/raw/*.csv             四个候选清单（589 行）

输出：
  data/seeds.json           去重后的种子表，给 fetch.py 用

⚠️ 为什么按 host 去重而不是按 URL：
   同一个人的首页 / about / 文章页会拆成多条，按 URL 去重等于没去重。
   爬虫一次也只抓一个站，host 才是「一个站」的最小单位。
"""

from __future__ import annotations

import csv
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
RAW_DIR = DATA_DIR / "raw"
OUT = DATA_DIR / "seeds.json"

# 明显不是「个人站」的域名：平台内页、聚合站、社交
BLOCK_HOSTS = {
    "zhihu.com", "www.zhihu.com", "juejin.cn", "csdn.net", "blog.csdn.net",
    "jianshu.com", "cnblogs.com", "segmentfault.com", "bilibili.com",
    "xiaohongshu.com", "douyin.com", "weibo.com", "github.com", "gitee.com",
    "mp.weixin.qq.com", "medium.com", "youtube.com", "twitter.com", "x.com",
}


def norm_host(value: str) -> str:
    """把各种写法的网址洗成一个 host（去掉 www.、协议、路径）。"""
    v = (value or "").strip().lower()
    if not v:
        return ""
    if "://" not in v:
        v = "http://" + v
    host = urlparse(v).hostname or ""
    host = host.removeprefix("www.")
    # 去掉明显不是域名的（IP、空串、带空格）
    if not host or " " in host or re.fullmatch(r"[\d.]+", host):
        return ""
    return host


def norm_url(value: str) -> str:
    v = (value or "").strip()
    if not v:
        return ""
    if "://" not in v:
        v = "http://" + v
    return v


def blocked(host: str) -> bool:
    return any(host == b or host.endswith("." + b) for b in BLOCK_HOSTS)


def load_records() -> List[Dict[str, Any]]:
    path = DATA_DIR / "records.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def load_csv_rows() -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    if not RAW_DIR.exists():
        return rows
    for f in sorted(RAW_DIR.glob("*.csv")):
        try:
            with f.open(encoding="utf-8-sig", errors="ignore") as fh:
                for r in csv.DictReader(fh):
                    r["_file"] = f.name
                    rows.append(r)
        except Exception:
            continue
    return rows


def main() -> None:
    seeds: Dict[str, Dict[str, Any]] = {}
    now = datetime.now().strftime("%Y-%m-%d")

    # ── 来源一：主池 ─────────────────────────────────────────
    recs = load_records()
    for r in recs:
        host = norm_host(r.get("url") or "")
        if not host or blocked(host):
            continue
        s = seeds.setdefault(host, {
            "host": host,
            "url": norm_url(r.get("url") or ""),
            "name": (r.get("name") or "").strip(),
            "sources": [],
            "industry": "",
            "role": (r.get("role") or "").strip(),
            "skills": (r.get("skills") or "").strip(),
            "status": "unfetched",
            "added_at": now,
        })
        s["sources"].append("records.json")
        if not s["name"] and r.get("name"):
            s["name"] = r["name"].strip()

    # ── 来源二：四个候选清单 ──────────────────────────────────
    csv_only = 0
    for row in load_csv_rows():
        raw_url = (row.get("规范化主机") or row.get("网站/具体页面")
                   or row.get("已出现的网址/具体页面") or "")
        host = norm_host(raw_url)
        if not host or blocked(host):
            continue
        is_new = host not in seeds
        s = seeds.setdefault(host, {
            "host": host,
            "url": norm_url(raw_url),
            "name": (row.get("名称或站名") or row.get("姓名或品牌") or row.get("姓名/品牌") or "").strip(),
            "sources": [],
            "industry": "",
            "role": "",
            "skills": "",
            "status": "unfetched",
            "added_at": now,
        })
        s["sources"].append(row.get("_file", "csv"))
        # CSV 里的「来源标签 / 主品类」先当行业线索存着，等打标时再归一
        if not s["industry"]:
            s["industry"] = (row.get("来源标签或页面方向") or row.get("主品类") or "").strip()[:40]
        if is_new:
            csv_only += 1

    out = sorted(seeds.values(), key=lambda x: x["host"])
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"主池记录 {len(recs)} 条")
    print(f"清单合计去重后种子 {len(out)} 个")
    print(f"  其中只出现在清单里（池子里没有）{csv_only} 个")
    print(f"已写入 {OUT}")


if __name__ == "__main__":
    main()
