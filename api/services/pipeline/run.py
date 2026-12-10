"""数据流水线：种子 → 抓取 → 打标 → 抽档案 → 入库 → 建索引。

一条命令，把「把网上的一个站变成可被搜到的人」这件事跑完：

    PYTHONPATH=. .venv/bin/python -m services.pipeline.run --limit 50

每一步都可以单独跑（各自都有 CLI），这里只是把它们按顺序串起来，
并且做到「重复跑是安全的」：

  · 抓取    只抓还没抓到正文的（--only-unfetched）
  · 抽档案  只抽还没抽过的（--only-new）
  · 入库    按 host 幂等 upsert
  · 建索引  从 Postgres 读，全量重建（1786 条只要几秒）

用法：
    --limit N        本轮抓取/抽取多少个站（默认 50）
    --skip-fetch     只做后面的步骤（比如只想重抽档案）
    --skip-extract   跳过模型抽取（省钱，只跑抓取+打标）
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

API_DIR = Path(__file__).resolve().parent.parent.parent


def run_step(name: str, module: str, *args: str, timeout: int = 3600) -> bool:
    """跑一个步骤，返回是否成功。失败不抛异常 —— 流水线要能继续并说清哪步坏了。"""
    print(f"\n▶ {name}")
    env = dict(os.environ, PYTHONPATH=str(API_DIR))
    cmd = [sys.executable, "-u", "-m", module, *args]
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, cwd=API_DIR, env=env, timeout=timeout,
                           capture_output=True, text=True)
        out = (p.stdout or "").strip().splitlines()
        for line in out[-6:]:          # 只回显尾部几行，别把日志全刷出来
            print("   ", line)
        if p.returncode != 0:
            tail = (p.stderr or "").strip().splitlines()[-3:]
            for line in tail:
                print("   !", line)
            print(f"   ✗ {name} 失败（退出码 {p.returncode}）")
            return False
        print(f"   ✓ {name}（{time.monotonic() - t0:.0f}s）")
        return True
    except subprocess.TimeoutExpired:
        print(f"   ✗ {name} 超时（>{timeout}s）")
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--skip-fetch", action="store_true")
    ap.add_argument("--skip-extract", action="store_true")
    args = ap.parse_args()

    print(f"流水线开始：本轮 {args.limit} 个站；目录 {API_DIR}")
    results: list[tuple[str, bool]] = []

    if not (API_DIR / "data" / "seeds.json").exists():
        results.append(("生成种子", run_step("生成种子", "services.crawl.seed")))

    if not args.skip_fetch:
        results.append((
            "抓取正文",
            run_step("抓取正文", "services.crawl.fetch",
                     "--limit", str(args.limit), "--workers", "8", "--only-unfetched"),
        ))

    results.append(("规则打标", run_step("规则打标", "services.tagging.tagger", "--apply")))
    results.append(("整理档案", run_step("整理档案", "services.profiles.builder")))

    if not args.skip_extract:
        results.append((
            "模型抽档案",
            run_step("模型抽档案", "services.profiles.extract_llm",
                     "--limit", str(args.limit), "--only-new", "--apply"),
        ))

    results.append(("写入 Postgres", run_step("写入 Postgres", "services.profiles.import_pg")))
    results.append(("重建索引", run_step("重建索引", "services.local_search.indexer")))

    print("\n" + "=" * 46)
    print("流水线结果")
    print("=" * 46)
    for name, ok in results:
        print(f"  {'✓' if ok else '✗'} {name}")
    failed = [n for n, ok in results if not ok]
    if failed:
        print(f"\n未完成：{failed}")
        print("提示：抓取失败通常是网络；入库失败先看 DATABASE_URL")
    else:
        print("\n全部完成。现在搜一下试试：")
        print("  PYTHONPATH=. .venv/bin/python -c \"from services.local_search.query import search; "
              "print(search('律师', size=3)['total'])\"")


if __name__ == "__main__":
    main()
