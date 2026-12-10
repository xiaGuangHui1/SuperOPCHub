"""人的档案 —— 每个站点一份「本体」。

为什么叫本体而不是缓存：
    缓存是「省一次请求」，本体是「读完就能判断这个人」。
    所以档案里存的不只是正文，而是：他是谁、能干什么、证据在哪、怎么联系、
    什么时候核验的、被否过几次。

一个站一份文件：data/profiles/<host>.json
聚合一份：data/profiles.json（indexer 读它建索引）

为什么必须有：
    没有档案，每次查询都要重新搜 + 重新读站（20 秒起，还要吃外部额度）；
    有了档案，第二次遇到同一个人是毫秒级，而且他的标签、证据、联系方式是
    跨查询复用的 —— 用得越久，档案越厚，搜索越准。
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
PROFILE_DIR = DATA_DIR / "profiles"
AGG = DATA_DIR / "profiles.json"
SEEDS = DATA_DIR / "seeds.json"
TAGS = DATA_DIR / "tags.json"
TEXT_DIR = DATA_DIR / "text"
HTML_DIR = DATA_DIR / "raw_html"

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]{2,}")
GITHUB_RE = re.compile(r"(?:github\.com/)([\w.-]{2,40})")
#: 自称做服务/接活的信号 —— 决定「能不能接订单」
# ⚠️ 「外包」「合作」太泛：实测会把「我毕业进了一家外包公司」这种叙事当成接单
SERVICE_WORDS = ["接单", "承接", "接私活", "可接", "报价", "定制服务", "联系我合作", "商务合作"]
#: 句子里出现这些词，说明是在讲过去的故事，不是现在的服务说明
STORY_WORDS = ("那时候", "小时候", "曾经", "大学时", "毕业后", "当时", "记得")


def _load(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _clean(text: str, limit: int = 400) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    return t[:limit]


def _pick_summary(text: str) -> str:
    """找一段像「自我介绍」的文字：优先含「我是/我做/关于」，其次取开头。"""
    if not text:
        return ""
    paras = [p.strip() for p in re.split(r"\n{1,}", text) if len(p.strip()) > 30]
    # 优先找真正的自述句
    for p in paras:
        if any(k in p for k in ("我是", "我叫", "我做", "我在", "关于我", "独立开发者", "自由职业", "目前在做")):
            return _clean(p, 300)
    # 退一步：找带「我」且像说明文的段落（不是散文/日记）
    for p in paras:
        if "我" in p and not any(k in p for k in STORY_WORDS):
            return _clean(p, 260)
    return _clean(paras[0] if paras else text, 200)


def _services_signal(text: str) -> Optional[str]:
    """找「我在接活」的表述。命中句里如果带叙事词，跳过 —— 那多半是旧故事。"""
    for w in SERVICE_WORDS:
        start = 0
        while True:
            i = (text or "").find(w, start)
            if i < 0:
                break
            seg = text[max(0, i - 40): i + 50]
            if not any(k in seg for k in STORY_WORDS):
                return _clean(seg, 90)
            start = i + len(w)
    return None


def build_one(host: str, seed: Dict[str, Any], tag: Dict[str, Any], text: str) -> Dict[str, Any]:
    now = datetime.now().strftime("%Y-%m-%d")
    name = (seed.get("name") or "").strip()
    summary = _pick_summary(text)
    emails = sorted(set(EMAIL_RE.findall(text or "")))[:3]
    gh = GITHUB_RE.search(text or "")
    service = _services_signal(text or "")

    evidence: List[Dict[str, str]] = []
    if summary:
        evidence.append({"quote": summary, "source": seed.get("url") or f"https://{host}/", "type": "自我介绍"})
    if service:
        evidence.append({"quote": service, "source": seed.get("url") or f"https://{host}/", "type": "接单信号"})

    return {
        "host": host,
        "name": name or host,
        "url": seed.get("url") or f"https://{host}/",
        "kind": tag.get("filing") or "unknown",          # personal / company / unknown
        "industry": tag.get("industry") or seed.get("industry") or "",
        "has_agent": tag.get("has_agent") or "unknown",
        "summary": summary,
        "services": service or "",                        # 有没有明确接单
        "skills": [s.strip() for s in (seed.get("skills") or "").split(",") if s.strip()][:8],
        "contacts": {"emails": emails, "github": gh.group(1) if gh else ""},
        "evidence": evidence,
        "text_len": len(text or ""),
        "first_seen": now,
        "last_verified": now if text else "",
        "version": 1,
        "status": "profiled" if text else "seed",
        "denied": 0,
    }


def main() -> None:
    seeds = {s["host"]: s for s in (_load(SEEDS, []) or [])}
    tags = _load(TAGS, {}) or {}
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    hosts = sorted(set(seeds) | set(tags))
    agg: Dict[str, Dict[str, Any]] = {}
    built = 0

    for host in hosts:
        tp = TEXT_DIR / f"{host}.txt"
        text = tp.read_text(encoding="utf-8", errors="ignore")[:20000] if tp.exists() else ""
        prof = build_one(host, seeds.get(host, {}), tags.get(host, {}), text)
        # 已存在的档案：保留 first_seen，版本 +1（本体要有历史感）
        fp = PROFILE_DIR / f"{host}.json"
        if fp.exists():
            try:
                old = json.loads(fp.read_text(encoding="utf-8"))
                prof["first_seen"] = old.get("first_seen") or prof["first_seen"]
                prof["version"] = int(old.get("version") or 1) + 1
                # ⚠️ 新抽取为空时保留旧值 —— 否则 contacts.py 辛苦补的邮箱
                #    会在下一次 builder 里被冲掉
                for k in ("summary", "skills"):
                    if not prof.get(k) and old.get(k):
                        prof[k] = old[k]
                oc, nc = (old.get("contacts") or {}), (prof.get("contacts") or {})
                if not nc.get("emails") and oc.get("emails"):
                    nc["emails"] = oc["emails"]
                if not nc.get("github") and oc.get("github"):
                    nc["github"] = oc["github"]
                prof["contacts"] = nc
                if not prof.get("confidence") and old.get("confidence"):
                    prof["confidence"] = old["confidence"]
            except Exception:
                pass
        fp.write_text(json.dumps(prof, ensure_ascii=False, indent=1), encoding="utf-8")
        agg[host] = prof
        built += 1

    AGG.write_text(json.dumps(agg, ensure_ascii=False, indent=1), encoding="utf-8")
    profiled = sum(1 for p in agg.values() if p["status"] == "profiled")
    with_email = sum(1 for p in agg.values() if p["contacts"]["emails"])
    with_gh = sum(1 for p in agg.values() if p["contacts"]["github"])
    with_service = sum(1 for p in agg.values() if p["services"])
    print(f"档案 {built} 份（其中已读正文 {profiled} 份）")
    print(f"  有邮箱 {with_email} | 有 GitHub {with_gh} | 有接单信号 {with_service}")
    print(f"  单份目录：{PROFILE_DIR}")
    print(f"  聚合：{AGG}")


if __name__ == "__main__":
    main()
