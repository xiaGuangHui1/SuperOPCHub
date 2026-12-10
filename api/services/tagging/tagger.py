"""规则打标：行业 / 备案主体 / 站上有没有 AI 对话入口。

为什么先规则再模型：
  这三列是**查询的过滤条件**，错一条就会筛掉一批好人。
  规则可解释、可复核、零成本；跑完先看命中率和误判样例，再决定要不要补模型。

输入：
  data/raw_html/<host>.html   首页原始 HTML（fetch.py 存的）—— 备案号、客服组件都在这里
  data/text/<host>.txt         抽出的正文 —— 行业判断用
  data/seeds.json              name / skills / industry 线索

输出：
  data/tags.json               {host: {filing, has_agent, industry, evidence, confidence}}

用法（在 api/ 目录）：
  PYTHONPATH=. .venv/bin/python -m services.tagging.tagger           # 干跑，只看分布
  PYTHONPATH=. .venv/bin/python -m services.tagging.tagger --apply   # 写 tags.json
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
HTML_DIR = DATA_DIR / "raw_html"
TEXT_DIR = DATA_DIR / "text"
SEEDS = DATA_DIR / "seeds.json"
TAGS = DATA_DIR / "tags.json"

# ── 行业词表：顺序即优先级，命中数相同时取靠前的 ────────────────────────
INDUSTRY_RULES: List[Tuple[str, List[str]]] = [
    ("设计", ["设计", "ui", "ux", "品牌视觉", "平面", "插画", "视觉", "logo", "排版"]),
    ("摄影", ["摄影", "拍照", "约拍", "写真", "镜头", "出片"]),
    ("开发", ["前端", "后端", "全栈", "开发", "编程", "程序员", "代码", "python", "java",
             "react", "vue", "小程序", "app", "架构", "github"]),
    ("写作", ["写作", "撰稿", "文案", "随笔", "小说", "专栏", "书评", "翻译"]),
    ("营销", ["营销", "增长", "运营", "推广", "投放", "seo", "私域", "品牌策划"]),
    ("财税法律", ["财税", "会计", "税务", "律师", "法律", "合同", "审计"]),
    ("教育", ["课程", "教学", "培训", "讲师", "辅导", "老师"]),
    ("手作", ["手作", "手工", "陶艺", "木作", "编织", "皮具"]),
    ("音乐", ["音乐", "编曲", "作曲", "乐队", "吉他", "钢琴"]),
]

ICP_RE = re.compile(r"([\u4e00-\u9fff]{1,10})ICP备(\d{6,})号(?:-(\d+))?", re.I)
#: 备案号后面 30 字内如果出现这些词，判为公司
COMPANY_WORDS = ("公司", "有限", "集团", "科技", "工作室", "文化传播", "事务所")

#: 站上有这些 = 有对话入口（客服/AI 助手都算）
AGENT_MARKERS = [
    "intercom", "crisp.chat", "tawk.to", "livechat", "zendesk", "chatwoot",
    "tidio", "美洽", "meiqia", "53kf", "udesk", "环信", "智齿", "七鱼",
    "ai助手", "ai 助手", "智能客服", "在线客服", "在线咨询", "问问ai", "chatbot",
]


def _visible_around(html: str, idx: int, span: int = 60) -> str:
    seg = html[max(0, idx - span): idx + span]
    seg = re.sub(r"<[^>]+>", " ", seg)
    return re.sub(r"\s+", " ", seg).strip()


def tag_filing(html: str) -> Tuple[str, str, float]:
    """备案主体：个人 / company / unknown。返回 (结论, 证据, 置信度)。"""
    if not html:
        return ("unknown", "", 0.0)
    m = ICP_RE.search(html)
    if not m:
        # 有些站页脚只写「个人备案」没写号
        if "个人备案" in html:
            return ("personal", "页脚写「个人备案」", 0.55)
        return ("unknown", "没有备案号（可能未备案或境外主机）", 0.0)
    after = _visible_around(html, m.end(), 40)
    evidence = f"{m.group(1)}ICP备{m.group(2)}号" + (f"-{m.group(3)}" if m.group(3) else "")
    if any(w in after for w in COMPANY_WORDS):
        return ("company", f"{evidence} … {after[:30]}", 0.85)
    return ("personal", f"{evidence}（后面没有公司名）", 0.6)


def tag_agent(html: str) -> Tuple[str, str, float]:
    """站上有没有对话入口。"""
    if not html:
        return ("unknown", "", 0.0)
    low = html.lower()
    for mk in AGENT_MARKERS:
        if mk in low:
            return ("yes", f"页面出现「{mk}」", 0.8)
    return ("no", "首页没有对话组件或 AI 助手字样", 0.6)


def tag_industry(text: str, skills: str) -> Tuple[str, str, float]:
    blob = f"{skills or ''} {text or ''}".lower()
    if not blob.strip():
        return ("", "", 0.0)
    best, best_hits = "", 0
    for name, words in INDUSTRY_RULES:
        hits = sum(1 for w in words if w in blob)
        if hits > best_hits:
            best, best_hits = name, hits
    if not best:
        return ("", "", 0.0)
    return (best, f"命中 {best_hits} 个行业词", min(0.9, 0.3 + 0.2 * best_hits))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    seeds = json.loads(SEEDS.read_text(encoding="utf-8")) if SEEDS.exists() else []
    skill_by_host = {s["host"]: s.get("skills") or "" for s in seeds}

    tags: Dict[str, Dict[str, Any]] = {}
    hosts = [p.stem for p in sorted(HTML_DIR.glob("*.html"))] if HTML_DIR.exists() else []

    for host in hosts:
        html = (HTML_DIR / f"{host}.html").read_text(encoding="utf-8", errors="ignore")
        text = ""
        tp = TEXT_DIR / f"{host}.txt"
        if tp.exists():
            text = tp.read_text(encoding="utf-8", errors="ignore")[:20000]
        filing, f_ev, f_c = tag_filing(html)
        agent, a_ev, a_c = tag_agent(html)
        ind, i_ev, i_c = tag_industry(text, skill_by_host.get(host, ""))
        tags[host] = {
            "filing": filing, "has_agent": agent, "industry": ind,
            "evidence": {"filing": f_ev, "agent": a_ev, "industry": i_ev},
            "confidence": {"filing": f_c, "agent": a_c, "industry": i_c},
        }

    if not tags:
        print("没有 raw_html 可打标 —— 先跑 services.crawl.fetch")
        return

    print(f"打标 {len(tags)} 个站\n")
    for field in ("filing", "has_agent", "industry"):
        c = Counter(t[field] or "（空）" for t in tags.values())
        print(f"{field:10} {dict(c.most_common())}")

    print("\n样例（前 5 个）：")
    for h in list(tags)[:5]:
        t = tags[h]
        print(f"  {h:28} filing={t['filing']:9} agent={t['has_agent']:7} industry={t['industry'] or '-':6}")
        if t["evidence"]["filing"]:
            print(f"      备案证据：{t['evidence']['filing'][:70]}")

    if args.apply:
        TAGS.write_text(json.dumps(tags, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n已写入 {TAGS}")
    else:
        print("\n（干跑，没有写文件。加 --apply 生效）")


if __name__ == "__main__":
    main()
