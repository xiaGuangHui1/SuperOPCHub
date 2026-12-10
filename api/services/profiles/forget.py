"""删除通道 —— 任何一个人说「把我删掉」，必须能删干净、留痕迹。

为什么单独做成一个命令，而不是手动删文件：

  商用项目里，删除不是「顺手 rm」，而是一次**有义务、可审计**的操作：
    1. 删干净：档案、索引、抓取文本、原始 HTML、标签，一处不留
    2. 留痕迹：谁在什么时候因为什么被删（removed.json），不存被删内容本身
    3. 不再收录：加入 removed 名单，后续抓取和索引都要跳过

用法（在 api/ 目录）：

    PYTHONPATH=. .venv/bin/python -m services.profiles.forget --host example.com            # 干跑，看会删什么
    PYTHONPATH=. .venv/bin/python -m services.profiles.forget --host example.com --apply    # 真删
    PYTHONPATH=. .venv/bin/python -m services.profiles.forget --host example.com --apply --reason "本人邮件要求删除"
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
PROFILE_DIR = DATA_DIR / "profiles"
TEXT_DIR = DATA_DIR / "text"
HTML_DIR = DATA_DIR / "raw_html"
AGG = DATA_DIR / "profiles.json"
TAGS = DATA_DIR / "tags.json"
REMOVED = DATA_DIR / "removed.json"
DB = DATA_DIR / "local_index.db"


def _load(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def plan(host: str) -> List[str]:
    """列出这个 host 会动到的所有东西（干跑要看的就是这张表）。"""
    targets = []
    fp = PROFILE_DIR / f"{host}.json"
    if fp.exists():
        targets.append(str(fp))
    for p in (TEXT_DIR / f"{host}.txt", HTML_DIR / f"{host}.html"):
        if p.exists():
            targets.append(str(p))
    agg = _load(AGG, {}) or {}
    if host in agg:
        targets.append(f"{AGG}（移除 {host} 这条）")
    tags = _load(TAGS, {}) or {}
    if host in tags:
        targets.append(f"{TAGS}（移除 {host} 这条）")
    if DB.exists():
        con = sqlite3.connect(DB)
        try:
            n = con.execute("SELECT count(*) FROM docs WHERE host=?", (host,)).fetchone()[0]
        finally:
            con.close()
        if n:
            targets.append(f"{DB}（删除 {n} 条索引）")
    return targets


def apply(host: str, reason: str) -> None:
    removed = _load(REMOVED, {}) or {}
    removed[host] = {"at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "reason": reason}
    # ⚠️ 只留「何时、为何」，不留内容 —— 删除记录本身也不该成为第二份档案
    REMOVED.write_text(json.dumps(removed, ensure_ascii=False, indent=1), encoding="utf-8")

    for p in (PROFILE_DIR / f"{host}.json", TEXT_DIR / f"{host}.txt", HTML_DIR / f"{host}.html"):
        if p.exists():
            p.unlink()

    for path in (AGG, TAGS):
        data = _load(path, {})
        if isinstance(data, dict) and host in data:
            data.pop(host, None)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    if DB.exists():
        con = sqlite3.connect(DB)
        try:
            rid = con.execute("SELECT rowid FROM docs WHERE host=?", (host,)).fetchone()
            if rid:
                con.execute("DELETE FROM docs_fts WHERE rowid=?", (rid[0],))
                con.execute("DELETE FROM docs WHERE rowid=?", (rid[0],))
            con.commit()
        finally:
            con.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--reason", default="本人要求删除")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    host = args.host.strip().lower().removeprefix("www.")
    targets = plan(host)
    if not targets:
        print(f"{host}：档案、文本、索引里都没有，无需处理")
        return

    print(f"将处理 {host}：")
    for t in targets:
        print("  -", t)
    if not args.apply:
        print("\n（干跑，没有删除。加 --apply 执行）")
        return

    apply(host, args.reason)
    print(f"\n已删除 {host}，原因记录在 {REMOVED}")


if __name__ == "__main__":
    main()
