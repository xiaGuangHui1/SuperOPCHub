"""反馈采集与规则库。

两个文件，职责分开：
  feedback.jsonl   原始事件（只追加，永不改写 —— 它是证据，不是结论）
  lessons.json     已生效的规则（查询时被读取，可以随时清空/回滚）
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
FEEDBACK = DATA_DIR / "feedback.jsonl"
LESSONS = DATA_DIR / "lessons.json"
PENDING = DATA_DIR / "lessons_pending.json"

# 归因分类：出问题时，究竟是哪一环坏了
ATTRIBUTION = {
    "recall": "召回不到 —— 池子里确实没有这个人",
    "ranking": "召回有、排错了 —— 对的人在后排或没进前几条",
    "tag": "标签错 —— 行业/备案/是否有 Agent 打错了",
    "extract": "抽取错 —— 站上有内容但没读出来",
    "parse": "理解错 —— 把用户的话解析歪了",
    "unknown": "说不清",
}

_DEFAULT_LESSONS = {
    "synonyms": {},        # {"私活": ["接单", "外包"]}
    "blocked_hosts": [],   # 明确不对的站，查询时直接剔除
    "muted_hosts": {},     # {"host": "2026-12-07"} 暂时降权，有到期时间
    "stopwords": [],       # 额外停用词（用户反复搜到噪音的词）
    "updated_at": "",
}


def record(payload: Dict[str, Any]) -> Dict[str, Any]:
    """落一条反馈事件。只追加，不改写。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    evt = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "query": (payload.get("query") or "").strip()[:200],
        "mode": payload.get("mode") or "local",
        "ok": bool(payload.get("ok")),
        "host": (payload.get("host") or "").strip()[:120],
        "wanted": (payload.get("wanted") or "").strip()[:300],
        "reason": (payload.get("reason") or "").strip()[:300],
        "attribution": payload.get("attribution") or "",
        "results": (payload.get("results") or [])[:20],
    }
    with FEEDBACK.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(evt, ensure_ascii=False) + "\n")
    return evt


def load_lessons() -> Dict[str, Any]:
    if not LESSONS.exists():
        return dict(_DEFAULT_LESSONS)
    try:
        data = json.loads(LESSONS.read_text(encoding="utf-8"))
    except Exception:
        return dict(_DEFAULT_LESSONS)
    out = dict(_DEFAULT_LESSONS)
    out.update({k: v for k, v in data.items() if k in _DEFAULT_LESSONS})
    return out


def save_lessons(lessons: Dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    lessons = dict(lessons)
    lessons["updated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    LESSONS.write_text(json.dumps(lessons, ensure_ascii=False, indent=1), encoding="utf-8")


def save_pending(items: List[Dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PENDING.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def iter_events():
    if not FEEDBACK.exists():
        return
    with FEEDBACK.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


def summary() -> Dict[str, Any]:
    events = list(iter_events())
    total = len(events)
    good = sum(1 for e in events if e.get("ok"))
    bad = total - good
    by_attr: Dict[str, int] = {}
    for e in events:
        if not e.get("ok"):
            a = e.get("attribution") or "unknown"
            by_attr[a] = by_attr.get(a, 0) + 1
    lessons = load_lessons()
    return {
        "total": total,
        "good": good,
        "bad": bad,
        "good_rate": round(good / total, 3) if total else None,
        "by_attribution": by_attr,
        "lessons": {
            "synonyms": len(lessons.get("synonyms") or {}),
            "blocked_hosts": len(lessons.get("blocked_hosts") or []),
            "updated_at": lessons.get("updated_at"),
        },
    }
