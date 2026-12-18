"""切词：喂给 FTS5 的文本，以及用户查询，都用同一套规则。

⚠️ 为什么不在 SQLite 里用 unicode61：
   FTS5 自带的 unicode61 不认识中文词，「独立开发者」会被当成一个整串，
   搜「开发者」就命中不了。所以先在 Python 侧用 jieba 切好，
   再以空格分隔存进 FTS，等于「借 jieba 的分词 + 用 FTS5 的 BM25」。
"""

from __future__ import annotations

import re
from typing import List

try:  # jieba 是可选依赖：没装就退化成「单字 + 双字」，仍能搜，只是词边界差些
    import jieba

    jieba.setLogLevel(60)  # 别在服务日志里刷「Building prefix dict…」
    # 领域词：这些词被 jieba 切碎会直接毁掉召回（「小程序」→「小/程序」）
    for w in (
        "黑客松", "创业比赛", "路演", "小程序", "独立开发者", "独立开发", "全栈", "接单", "作品集", "个人网站",
        "个人主页", "关于我", "备案", "开源", "外包", "自由职业", "插画", "约拍",
        "私活", "前端开发", "后端开发", "全栈开发", "落地页", "官网站",
    ):
        jieba.add_word(w)
    _HAS_JIEBA = True
except Exception:  # pragma: no cover
    _HAS_JIEBA = False

# 领域同义词：中文词 ↔ 站上常用的英文/缩写写法。
# 不是拍脑袋：实测「钱包 开发」命中 0，因为站主写的是 wallet；
# 「智能合约」只命中 1 个，因为多数人写的是 solidity。
# 这些是稳定的领域对应关系，不进 lessons.json（那本是反馈学出来的，混在一起会分不清来源）。
DOMAIN_SYNONYMS = {
    "钱包": ["wallet"],
    "区块链": ["blockchain"],
    "以太坊": ["ethereum", "eth"],
    "智能合约": ["solidity", "contract"],
    "合约": ["contract", "solidity"],
    "去中心化": ["decentralized", "web3"],
    "公链": ["blockchain", "layer1"],
    "合约审计": ["audit", "auditing"],
    "浏览器插件": ["extension", "chrome"],
    "小程序": ["miniprogram", "wechat"],
    "前端": ["frontend", "front-end"],
    "后端": ["backend", "back-end"],
    "设计": ["design"],
    "摄影": ["photography", "photo"],
}

# 停用词：检索里没有区分度，进了索引只会拉低精度
STOP = {
    # 虚词
    "的", "了", "是", "在", "和", "与", "有", "我", "他", "她", "它", "们",
    "一位", "一个", "什么", "怎么", "可以", "这个", "那个", "我们", "你们", "自己",
    "这", "那", "就", "也", "都", "还", "很", "最", "更", "又", "并", "而",
    # 需求句里的高频动词/语气词 —— 它们出现在每句话里，做检索词没有区分度
    "会", "做", "要", "找", "想", "能", "帮", "给", "让", "把", "被", "得",
    "需要", "帮我", "请问", "有没有", "一些", "一下", "的人", "个人",
    # 岗位/通用词：几乎每个技术站都有，命中所有人等于没筛
    "开发", "工程师", "程序员", "技术", "工作", "项目", "公司", "团队",
    "需求", "服务", "岗位", "人员", "相关", "方向", "经验", "岗位",
    "the", "a", "an", "and", "or", "of", "to", "in", "for",
}

#: 单字是否保留：只有整句很短（像「画」「猫」这种一词查询）时才留
_MIN_TEXT_FOR_DROP = 3

_ASCII = re.compile(r"[a-zA-Z0-9+#.\-_]{2,}")


def _ascii_terms(text: str) -> List[str]:
    return [m.group(0).lower() for m in _ASCII.finditer(text or "")]


# Mirror canonical terms on both sides, including English identifiers inside repo names.
TOPICS = {
    "黑客松": r"黑客松|创客马拉松|(?<![a-z])hackathons?(?![a-z])",
    "创业比赛": r"创业(?:比赛|大赛|竞赛)|startup (?:pitch )?(?:competition|contest)",
    "小程序": r"小程序|mini[ -]?programs?\b",
    "品牌设计": r"品牌设计|brand design\b",
    "路演": r"路演|\bpitch(?:ed|ing|es)?\b|demo day",
}


def topics(text: str) -> List[str]:
    return [name for name, pattern in TOPICS.items() if re.search(pattern, text, re.I)]


def terms(text: str) -> List[str]:
    """把一段文本切成检索词。中文按词，英文/数字按整串。"""
    if not text:
        return []
    text = text.strip()
    out: List[str] = topics(text)
    if re.search(r"黑客(?!松)", text):
        out.append("黑客")

    if _HAS_JIEBA:
        for t in jieba.cut(text):
            t = t.strip().lower()
            if len(t) < 2 or t in STOP:
                # 单字只在很短的一句里保留（「画」「猫」）；长句里的单字全是噪音
                if len(t) == 1 and len(text) <= _MIN_TEXT_FOR_DROP and not re.match(r"[\W_]", t):
                    out.append(t)
                continue
            out.append(t)
    else:
        # 退化方案：连续中文取 1-gram + 2-gram
        text = text.replace("黑客松", " ")
        for seg in re.findall(r"[一-鿿]+|[a-zA-Z0-9+#.\-_]{2,}", text):
            if re.match(r"[一-鿿]", seg):
                out.extend(list(seg))
                out.extend(seg[i : i + 2] for i in range(len(seg) - 1))
            else:
                out.append(seg.lower())

    out.extend(_ascii_terms(text))
    # 去重但保留顺序（查询里重复词没有意义）
    seen = set()
    uniq = []
    for t in out:
        if t and t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq


def to_index_text(*parts: str) -> str:
    """索引侧：多段文本合成一条空格分隔的词串。"""
    bag: List[str] = []
    for p in parts:
        bag.extend(terms(p or ""))
    return " ".join(bag)


def to_query(text: str) -> str:
    """查询侧：切词后用 AND 组合。

    ⚠️ 用 AND 而不是 OR：搜「前端 杭州」时，只要前端的不要。
       代价是召回偏窄 —— 所以上层要允许「零结果时降级成 OR 再搜一次」。
    """
    ts = terms(text)
    if not ts:
        return ""
    return " AND ".join(f'"{t}"' for t in ts)


def to_query_or(text: str) -> str:
    """OR 兜底：只用最长的几个词。

    ⚠️ 全量 OR 等于没过滤 —— 实测「会做小程序的前端」OR 之后命中 1564 条，
       因为「的」「会」把所有人都匹配上了。留 4 个最长的词，噪音立刻小一个量级。
    """
    ts = [t for t in terms(text) if len(t) >= 2]
    ts.sort(key=len, reverse=True)
    ts = ts[:4]
    if not ts:
        return ""
    return " OR ".join(f'"{t}"' for t in ts)
