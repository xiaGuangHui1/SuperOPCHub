#!/usr/bin/env python3
"""把一批公开站点加进候选池（扩源，不是补字段）。

和 `enrich_pool.py` 的分工：
    enrich_pool  给**已有记录**补 role/简介（存量激活）
    add_sites    往池子里**加新的人**（增量扩充）

用法（在 api/ 目录下）：

    PYTHONPATH=. .venv/bin/python -m scripts.add_sites --dry-run
    PYTHONPATH=. .venv/bin/python -m scripts.add_sites
    PYTHONPATH=. .venv/bin/python -m scripts.add_sites --file scripts/sites_seed.txt

⚠️ 只加**公开可访问的个人/工作室站**，且站上写了联系方式。
   抓来的记录本人可能不知道自己在池子里 —— 这类只能用于本地自测，不对外。
"""
import argparse
import json
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path

from db.records import url_key
from scripts.enrich_pool import enrich_one


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="scripts/sites_seed.txt")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    root = Path(__file__).resolve().parent.parent
    data_path = root / "data" / "records.json"
    seed_path = root / args.file

    records = json.loads(data_path.read_text(encoding="utf-8"))
    known = {url_key(r.get("url") or "") for r in records}

    urls = []
    for line in seed_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            urls.append(line)

    print(f"种子 {len(urls)} 个；池子现有 {len(records)} 条")
    added = skipped = failed = 0
    for i, url in enumerate(urls, 1):
        key = url_key(url)
        if key in known:
            print(f"[{i}/{len(urls)}] ↷ 已在池中 {url}")
            skipped += 1
            continue
        t0 = time.monotonic()
        facts = enrich_one({"url": url})
        took = time.monotonic() - t0
        if not facts or not (facts.role or facts.summary):
            print(f"[{i}/{len(urls)}] ✗ 读不到/抽不出来 {url}（{took:.1f}s）")
            failed += 1
            continue

        added += 1
        known.add(key)
        print(
            f"[{i}/{len(urls)}] ✓ {facts.name or '（无名字）'} · {facts.role}"
            f" ｜ {facts.summary}（{took:.1f}s）"
        )
        if args.dry_run:
            continue
        records.append(
            {
                "id": str(uuid.uuid4()),
                "name": (facts.name or "").strip() or url,
                "url": url,
                "role": (facts.role or "").strip(),
                "description": (facts.summary or "").strip(),
                "skills": ", ".join(s.strip() for s in (facts.skills or []) if s.strip()),
                "github": "",
                "avatar_url": "None",
                "is_available": "True",
                "kind": (facts.kind or "").strip(),
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "_source": "人工补充（公开服务型个人站）",
            }
        )

    print(f"\n新增 {added} · 跳过 {skipped} · 失败 {failed}")
    if args.dry_run:
        print("（dry-run，未写盘）")
        return
    if not added:
        print("没有新增，不写盘。")
        return
    backup = data_path.with_suffix(f".bak-{time.strftime('%Y%m%d-%H%M%S')}.json")
    shutil.copy2(data_path, backup)
    data_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写盘；备份在 {backup.name}")


if __name__ == "__main__":
    main()
