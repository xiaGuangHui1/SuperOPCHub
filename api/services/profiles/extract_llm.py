"""用模型从正文里抽档案 —— 商用标准：每条都要有原文引用，抽不准就留空。

为什么不用规则了：
    规则分不清「自述」和「散文/页脚/论证」。实测 187 份正文里，
    摘要有一半是噪音（月饼散文、Typecho 页脚、论证段落）。

商用的三条硬要求：
    1. 每条结论必须能从原文找到对应句子（quote），复核时能对得上
    2. 拿不准就写 unknown / 空数组，不许猜 —— 猜出来的档案比没有更危险
    3. 联系方式只收**公开的商务联系方式**（邮箱 / GitHub / 主页上的联系页），
       不收手机号、不留私人社交账号

用法（在 api/ 目录）：
    PYTHONPATH=. .venv/bin/python -m services.profiles.extract_llm --limit 10
    PYTHONPATH=. .venv/bin/python -m services.profiles.extract_llm --limit 200 --apply
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from services.llm import structured_completion

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
TEXT_DIR = DATA_DIR / "text"
PROFILE_DIR = DATA_DIR / "profiles"
AGG = DATA_DIR / "profiles.json"

MAX_CHARS = 6000   # 正文太长会稀释判断；6k 字符够覆盖「关于我 + 服务 + 作品」


class Extract(BaseModel):
    """从一个人的站上能读到的东西。空字符串 = 站上没写，不是没抽到。"""

    name: str = Field(default="", description="站点主人自称的名字/昵称，没有就空")
    kind: str = Field(default="unknown", description="personal / company / unknown")
    industry: str = Field(
        default="",
        description="设计 / 开发 / 摄影 / 写作 / 营销 / 财税法律 / 教育 / 手作 / 音乐 / 其他 / 空",
    )
    summary: str = Field(default="", description="一句话说清他是谁、做什么（40 字内）")
    skills: List[str] = Field(default_factory=list, description="不超过 6 个技能词")
    services: List[str] = Field(
        default_factory=list,
        description="明确的服务声明（接单/报价/可合作）的原文句子，最多 3 条；没有就空",
    )
    emails: List[str] = Field(default_factory=list, description="站上公开的邮箱，最多 2 个")
    github: str = Field(default="", description="站上出现的 GitHub 用户名，没有就空")
    evidence: List[str] = Field(
        default_factory=list, description="支撑上面结论的原文句子，逐字摘，最多 4 条"
    )
    confidence: float = Field(default=0.0, description="0-1：读完这些原文，你有多确定这份档案是对的")


SYSTEM = """你在给一家做「找人」服务的公司整理人物档案。输入是一个个人网站上的正文。

只做一件事：**把站上写了的、能被原文证实的信息，抽成字段。** 不许推断、不许补充常识。

规则（违反任何一条，这份档案都不能用）：
1. 每条结论都要能在输入里找到对应句子；找不到就留空
2. summary 只写站主**说自己的**（我是谁、我做什么）。散文、日记、技术教程、页脚版权都不算
3. kind：自称「我/个人博客/关于我」→ personal；自称「我们/本公司/团队/提供…服务」→ company；看不出来 → unknown
4. services 只收**明确的服务声明**（「提供 X 服务」「承接 Y」「报价见…」「可接 Z」）。
   「承接办公 AI 这样的趋势」「定制服务器」这种论证或菜单项不算
5. emails 只收页面上公开的邮箱；手机号、微信号不要
6. 输入里如果大半是导航、版权、无关文章，就返回空字段并把 confidence 压到 0.3 以下
"""


def _text(host: str) -> str:
    p = TEXT_DIR / f"{host}.txt"
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8", errors="ignore")[:MAX_CHARS]


def extract_one(host: str) -> Optional[Extract]:
    text = _text(host)
    if len(text) < 80:
        return None
    try:
        return structured_completion(
            messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"站点：{host}\n\n正文：\n{text}"},
            ],
            response_model=Extract,
            temperature=0,
            max_tokens=900,
            max_retries=1,
        )
    except Exception as e:
        print(f"  ! {host} 抽取失败：{type(e).__name__}: {str(e)[:80]}")
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--apply", action="store_true", help="写回 profiles/")
    ap.add_argument("--only-new", action="store_true",
                    help="跳过已经抽过的（confidence>0），供流水线反复调用")
    args = ap.parse_args()

    if not AGG.exists():
        print("没有 profiles.json，先跑 services.profiles.builder")
        return
    agg: Dict[str, Dict[str, Any]] = json.loads(AGG.read_text(encoding="utf-8"))

    hosts = [h for h, p in agg.items() if p.get("status") == "profiled"]
    if args.only_new:
        # ⚠️ 流水线每天都会跑，不能把已抽过的再烧一次钱
        hosts = [h for h in hosts if float(agg[h].get("confidence") or 0) <= 0]
    hosts = hosts[: args.limit]
    print(f"用模型重抽 {len(hosts)} 份档案（只处理已读到正文的）\n")

    t0 = time.monotonic()
    ok = 0
    for i, host in enumerate(hosts, 1):
        res = extract_one(host)
        if res is None:
            continue
        ok += 1

        prof = agg.get(host, {})
        changes = {
            "name": res.name or prof.get("name") or host,
            "kind": res.kind,
            "industry": res.industry,
            "summary": res.summary,
            "skills": res.skills,
            "services": res.services,
            "contacts": {"emails": res.emails, "github": res.github},
            "evidence": [{"quote": q, "source": prof.get("url", ""), "type": "原文"} for q in res.evidence],
            "confidence": res.confidence,
            "last_verified": datetime.now().strftime("%Y-%m-%d"),
            "version": int(prof.get("version") or 1) + 1,
        }
        prof.update(changes)
        agg[host] = prof

        print(f"[{i}/{len(hosts)}] {host}")
        print(f"    summary: {res.summary[:70] or '（空）'}")
        if res.services:
            print(f"    接单: {' / '.join(s[:40] for s in res.services[:2])}")
        if res.emails or res.github:
            print(f"    联系: {res.emails} {res.github}")
        print(f"    kind={res.kind} industry={res.industry or '-'} 置信度={res.confidence}")

    elapsed = time.monotonic() - t0
    print(f"\n完成 {ok} 份，用时 {elapsed:.0f}s，平均 {elapsed/max(1,ok):.1f}s/份")

    if args.apply:
        AGG.write_text(json.dumps(agg, ensure_ascii=False, indent=1), encoding="utf-8")
        for host, prof in agg.items():
            fp = PROFILE_DIR / f"{host}.json"
            if fp.exists() or prof.get("status") == "profiled":
                fp.write_text(json.dumps(prof, ensure_ascii=False, indent=1), encoding="utf-8")
        print("已写回 profiles.json 与单份档案")
    else:
        print("（干跑，没有写文件。加 --apply 生效）")


if __name__ == "__main__":
    main()
