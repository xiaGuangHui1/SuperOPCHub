#!/usr/bin/env python3
"""补全候选池：读站 → 抽 role / 一句话简介 / 技能 → 回写 records.json。

为什么需要这个：
    池子里 1551 条，只有 25 条有 role，description 中位数 35 字。
    检索（向量 + 关键词）都吃这些字段 —— 字段是空的，检索再强也捞不出来。

用法（在 api/ 目录下）：

    # 试跑 5 条，只看结果不写盘
    PYTHONPATH=. .venv/bin/python -m scripts.enrich_pool --limit 5 --dry-run

    # 跑 50 条并写盘（自动备份 records.json）
    PYTHONPATH=. .venv/bin/python -m scripts.enrich_pool --limit 50

    # 只处理缺 role 的
    PYTHONPATH=. .venv/bin/python -m scripts.enrich_pool --only-missing-role --limit 100

⚠️ 读站有失败率（实测 ~56% 成功），失败的**保持原样**，不写空值。
"""
import argparse
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from services.llm import structured_completion
from services.search import readsite


class SiteFacts(BaseModel):
    """从一个人的站上抽出来的事实。**只许写站上有的。**"""
    name: str = Field(default="", description="站主名字或站名，优先用真名/昵称")
    kind: str = Field(default="", description="个人 / 工作室 / 公司 / 判断不了")
    role: str = Field(default="", description="他的角色，2-8 字，如「独立摄影师」「后端开发」")
    summary: str = Field(default="", description="一句话：他是谁、在做什么，不超过 40 字")
    skills: list[str] = Field(default_factory=list, description="他明确写到的技能/领域，2-6 个")


PROMPT = """下面是一个人的个人网站正文（可能夹着导航、页脚等杂讯）。
请只根据**站上真实写到的内容**，判断：

1. `name`：站主的名字或站名（真名 / 昵称优先）。
2. `kind`：这是个人站、工作室、还是公司官网？
3. `role`：这个人的角色（2-8 个字），例如「独立摄影师」「全栈开发」「产品设计师」。
4. `summary`：一句话说他/她是谁、在做什么，不超过 40 字。
5. `skills`：他明确提到的技能或领域，2-6 个短词。

⚠️ 站上没写的，一律留空，**不许猜、不许补**。
"""


def enrich_one(record: dict) -> Optional[SiteFacts]:
    url = (record.get("url") or "").strip()
    if not url:
        return None
    read = readsite.read_site(url)
    if not read.ok or not (read.text or "").strip():
        return None
    payload = f"网址：{read.url}\n标题：{read.title or '（无）'}\n\n正文：\n{read.text[:4000]}"
    try:
        facts = structured_completion(
            messages=[
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": payload},
            ],
            response_model=SiteFacts,
            temperature=0,
            max_retries=1,
        )
    except Exception:
        return None
    return facts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only-missing-role", action="store_true")
    ap.add_argument("--file", default="data/records.json")
    args = ap.parse_args()

    path = Path(__file__).resolve().parent.parent / args.file
    records = json.loads(path.read_text(encoding="utf-8"))

    todo = records
    if args.only_missing_role:
        todo = [r for r in records if not (r.get("role") or "").strip()]
    # 先挑描述最短的 —— 它们最需要补
    todo = sorted(todo, key=lambda r: len(r.get("description") or ""))[: args.limit]

    print(f"待补 {len(todo)} 条（池子共 {len(records)} 条）")
    ok = 0
    for i, r in enumerate(todo, 1):
        t0 = time.monotonic()
        facts = enrich_one(r)
        took = time.monotonic() - t0
        if not facts or not (facts.role or facts.summary):
            print(f"[{i}/{len(todo)}] ✗ {r.get('url','')[:40]} 读不到/没抽出来（{took:.1f}s）")
            continue
        ok += 1
        print(
            f"[{i}/{len(todo)}] ✓ {facts.role} ｜ {facts.summary}"
            f"（{took:.1f}s, 原描述 {len(r.get('description') or '')} 字）"
        )
        if not args.dry_run:
            r["role"] = facts.role.strip()
            if facts.summary.strip():
                r["description"] = f"{facts.summary.strip()} {(r.get('description') or '').strip()}".strip()[:800]
            if facts.skills:
                merged = {s.strip() for s in (r.get("skills") or "").split(",") if s.strip()}
                merged.update(s.strip() for s in facts.skills if s.strip())
                r["skills"] = ", ".join(sorted(merged))

    print(f"\n成功 {ok}/{len(todo)}")
    if args.dry_run:
        print("（dry-run，未写盘）")
        return
    backup = path.with_suffix(f".bak-{time.strftime('%Y%m%d-%H%M%S')}.json")
    shutil.copy2(path, backup)
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写盘；备份在 {backup.name}")


if __name__ == "__main__":
    sys.exit(main())
