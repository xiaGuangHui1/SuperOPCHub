"""搜索 Agent —— 需求卡 →（搜索 / 读站 / 结束）循环 → 候选卡。

和 `rank.py` 的区别一句话：
  - `rank.py`：池子**全量**塞给模型，一次精排。代码决定"看什么"。
  - `agent.py`：模型**自己决定**搜什么、读哪个、什么时候停。模型决定"看什么"。

⚠️ 这一版先用**池内向量召回**当搜索工具（不需要外部搜索 API），
   目的是先把循环 / 预算 / 白名单跑通；换成真搜索时只换 `Searcher` 实现。

设计稿：~/私人/思考/项目/SuperOPCHub-搜索设计-v1.md
"""

import re
import time
from typing import Any, Callable, Dict, List, Optional, Protocol, Tuple
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from models.schemas import CandidateCard, DemandCardOut
from services.embedding import cosine_similarity, embed_texts
from services.llm import structured_completion
from services.search import deadsites, github_profile, prompts, readsite

class AgentUnavailable(RuntimeError):
    """模型服务不可用（余额不足 / 鉴权失败 / 持续报错）。

    ⚠️ 这跟「没找到合适的人」是两件完全不同的事：
       「没找到」是正常结果，要如实告诉用户；
       「服务不可用」是我们自己的问题，绝不能伪装成「没找到」——
       否则用户会以为全网真没人，评估数字也会变成假信号。
    """


# ── 预算：必须定死，否则模型能一直转 ──────────────────────────────
MAX_SEARCHES = 4
MAX_READS = 6
MAX_STEPS = 8

#: 每条简介给模型看的截断长度。
#: ⚠️ 抓来的正文开头常是导航/菜单，太短会让模型误判成「没有正文」——
#:    实测 300 字时它直接说「仅有标签无正文」。800 和 rank.py 对齐。
SNIPPET_CHARS = 800


class AgentStep(BaseModel):
    """Agent 每一步的决策。**只允许三种动作**，多一个都不给。"""

    action: str = Field(description="必须是 search / read / finish 之一")
    query: str = Field(default="", description="action=search 时填：要搜什么")
    url: str = Field(default="", description="action=read 时填：要读哪个网址")
    reason: str = Field(default="", description="为什么这么做，一句话")


class SearchHit(BaseModel):
    """搜索工具返回的一条候选。"""

    id: str = ""
    name: str = ""
    role: str = ""
    url: str = ""
    snippet: str = ""


class Searcher(Protocol):
    """搜索工具接口。换成 Web 搜索时只需实现这个。"""

    def search(self, query: str, k: int = 5) -> List[SearchHit]: ...


class PoolSearcher:
    """在现有候选池里做向量召回。

    ⚠️ 召回只负责**缩小范围**，判断仍然交给模型（和 rank.py 的立场一致）。
    """

    def __init__(self, records: List[Dict[str, Any]], k: int = 5):
        # ⚠️ 跳过已知打不开的站 —— 召回一个点开是 404 的人，等于没找
        dead = deadsites.load_dead()
        if dead:
            records = [r for r in records if (r.get("url") or "") not in dead]
        self.records = records
        self.k = k
        self._vectors: Optional[List[List[float]]] = None
        self._texts: List[str] = []

    def _record_text(self, r: Dict[str, Any]) -> str:
        # ⚠️ 这里**故意不放 skills**：skills 是「编程/技术/开源」这类高度重叠的短标签，
        #    进向量文本会让所有人变得更像，区分度反而下降（实测严格角色召回 13→9）。
        #    skills 只喂给 _keyword_hits —— 那里它才是优势（原词命中）。
        parts = [
            r.get("name") or "",
            r.get("role") or "",
            r.get("looking_for") or "",
            (r.get("description") or "")[:800],
        ]
        return " ".join(p for p in parts if p).strip()

    def _ensure_vectors(self) -> None:
        if self._vectors is not None:
            return
        self._texts = [self._record_text(r) for r in self.records]
        self._vectors = embed_texts(self._texts) if self._texts else []

    def _to_hit(self, r: Dict[str, Any]) -> SearchHit:
        body = (r.get("looking_for") or r.get("description") or "").strip()
        # 抓来的正文里全是换行和重复空白，压一压能多塞点有效信息
        body = re.sub(r"\s+", " ", body)
        return SearchHit(
            id=str(r.get("id") or ""),
            name=r.get("name") or "",
            role=r.get("role") or "",
            url=r.get("url") or "",
            snippet=body[:SNIPPET_CHARS],
        )

    def _vector_hits(self, query: str, k: int) -> List[SearchHit]:
        """稠密向量召回：擅长"意思相近"，但对长查询会被稀释。"""
        self._ensure_vectors()
        qv = embed_texts([query])[0]
        scored = [
            (cosine_similarity(qv, vec), i) for i, vec in enumerate(self._vectors)
        ]
        scored.sort(reverse=True)
        return [self._to_hit(self.records[i]) for score, i in scored[:k] if score > 0]

    def _keyword_hits(self, query: str, k: int) -> List[SearchHit]:
        """关键词召回：擅长"原词命中"，正好接住检索提示里的长串词。

        ⚠️ 这是混合检索的第二路。实测：把「产品摄影 作品集 独立摄影师」整串丢给
           向量会被稀释，但拆成词去做子串匹配，命中率明显更高。
        """
        # ⚠️ 提示词里的检索词多是长串（「产品摄影」「独立摄影师」），
        #    直接拿去子串匹配几乎命中不了 —— 池子里的标签写的是「摄影」「设计」这种短词。
        #    所以拆成 2-gram：产品摄影 → 产品 / 品摄 / 摄影。
        raw = [t for t in re.split(r"[\s，,、/]+", (query or "").lower()) if t]
        terms = set()
        for t in raw:
            if len(t) <= 2:
                terms.add(t)
            else:
                for i in range(len(t) - 1):
                    terms.add(t[i : i + 2])
        terms = [t for t in terms if t]
        if not terms:
            return []
        scored: List[tuple] = []
        for r in self.records:
            role = (r.get("role") or "").lower()
            skills = (r.get("skills") or "").lower()
            text = (
                f"{role} {skills} {r.get('name') or ''} "
                f"{(r.get('description') or '')[:800]}"
            ).lower()
            s = sum(1 for t in terms if t in text)
            if role and any(t in role for t in terms):
                s += 2          # 角色字段命中，权重最高
            elif skills and any(t in skills for t in terms):
                s += 1          # 标签命中，次之
            if s > 0:
                scored.append((s, r))
        scored.sort(key=lambda x: -x[0])
        return [self._to_hit(r) for _, r in scored[:k]]

    def search(self, query: str, k: int = 5) -> List[SearchHit]:
        """混合检索：向量 + 关键词，用 RRF（倒数排名融合）合并。

        - 向量：懂同义词，但长查询会被稀释
        - 关键词：不懂同义词，但原词命中极准
        两路各取 2k，按 RRF 合并后取前 k。
        """
        if not self.records:
            return []
        vec = self._vector_hits(query, k * 2)
        kw = self._keyword_hits(query, k * 2)

        def _key(h: SearchHit) -> str:
            return h.id or h.url or h.name

        # ⚠️ 用线性归一化而不是 RRF：RRF 里两路名次同分时会被向量"挤掉"，
        #    而实测向量的 top 全是通用博客 —— 关键词命中才是我们要的。
        #    权重 0.6 关键词 / 0.4 向量：先保证原词命中，再用语义补充。
        n = max(k * 2, 1)
        scores: Dict[str, float] = {}
        pool: Dict[str, SearchHit] = {}
        for rank, h in enumerate(kw):
            kk = _key(h)
            scores[kk] = scores.get(kk, 0.0) + 0.6 * (n - rank) / n
            pool[kk] = h
        for rank, h in enumerate(vec):
            kk = _key(h)
            scores[kk] = scores.get(kk, 0.0) + 0.4 * (n - rank) / n
            pool.setdefault(kk, h)

        ordered = sorted(scores.items(), key=lambda x: -x[1])[:k]
        return [pool[kk] for kk, _ in ordered]


SYSTEM_PROMPT = """你是一个「帮人找人」的搜索助手。

**你的目标是找到「能接这件事、能合规合作的人或团队」**——独立开发者、自由职业者、个人工作室、小规模服务公司都算。

⚠️ **唯一的门槛是他能不能接这件事**，身份（个人 / 公司）只做标注，不参与筛选：
   拿不准就保留，交给结果的 `kind` 字段标「个人 / 公司 / 不确定」。
   只有用户**明确说"只要个人"**时，才跳过公司站。

你手上有两个工具：
1. search(query) —— 搜索候选池 / 全网，返回网页标题、网址、摘要
2. read(url) —— 打开一个网址，读它的内容

每一步只能做一件事，必须从这三种里选：
- search：继续搜（换关键词、换说法）
- read：打开搜索结果里的某个网址，读更多细节
- finish：信息够了，结束

【搜索词必须是短的（硬限制）】
百度对搜索词有硬限制：**最多 36 个汉字**，超了会被直接截断 —— 后面的词全部丢失。
- 每次只写 **4~8 个词**，别堆长句
- **不要用一串 `-site:` 排除**：它很占字符，排在后面的会被截掉，白写
- 靠下面这些「人的标记」来筛人，而不是靠排除

【用「人的标记」，不要用「公司语言」】
好的写法（实测有效）：
- 小程序 独立开发者 关于我
- 个人博客 小程序 作品集
- 独立开发者 前端 我的项目
- 自由职业 剪辑 作品集
- 鸿蒙 开发者 博客 关于我
- 技术写作 程序员 约稿

**别搜**：XX开发公司、XX外包、招聘、价格、多少钱、教程

【怎么判断一条结果值不值得看】
- 个人域名 / 个人博客，页面里有「关于我」「我是谁」「我的经历」 → **优先读**
- 个人工作室 / 小公司，服务列表里写了他能接什么 → **也可以读，最后标 kind=公司**
- 反例（直接跳过）：招聘信息、教程聚合站、问答平台、纯资讯站

【规则（必须遵守）】
- 只有 search 结果里出现过的网址才能 read，**不许自己编网址**
- 已经搜过的关键词不要重复搜
- **换词时优先用【检索提示】里的词** —— 那些是「当事人自己会写的词」，比甲方口吻更容易命中
- **搜到 2 条以上看着相关的结果，至少读 2 个再下结论** —— 只读一个就说"没有"，最容易错过人
- 预算有限：最多 {max_search} 次搜索、{max_read} 次读站、{max_steps} 步
- 信息足够判断「谁合适」时就 finish
- **如果确实找不到人，就如实 finish 并说明原因 —— 不要编，不要硬凑**
"""


def _public_query(query: str) -> str:
    query = re.sub(r"(?i)https?://\S+|www\.\S+|[\w.+-]+@[\w.-]+|\+?\d(?:[ -]?\d){7,}", " ", query)
    return " ".join(query.split())[:180]


def _format_card(card: DemandCardOut) -> str:
    kw = "、".join(card.keywords) if card.keywords else "（无）"
    lines = [
        f"要找的人：{card.target}",
        f"关键词：{kw}",
    ]

    def _line(items, label):
        """把一类约束渲染成一行；没有就整行不出现。"""
        if not items:
            return None
        parts = []
        for c in items:
            flag = "" if getattr(c, "checkable", True) else "（无法验证）"
            parts.append(f"{c.value}{flag}")
        return f"{label}：" + "；".join(parts)

    for items, label in (
        (card.must, "必须满足"),
        (card.prefer, "优先考虑"),
        (card.exclude, "不要"),
        (card.verify, "需要核实"),
    ):
        rendered = _line(items, label)
        if rendered:
            lines.append(rendered)

    if card.service_city:
        lines.append(f"用户确认服务城市为{card.service_city}，每轮优先搜当地可到场的服务方。")
    if card.search_hints:
        lines.append("检索提示（换词时优先用这些）：" + " / ".join(card.search_hints))

    lines.append(f"他的原话：{card.evidence_from_text or '（无）'}")
    return "\n".join(lines)


def _format_history(lines: List[str]) -> str:
    return "\n".join(lines) if lines else "（还没有任何动作）"


class _Trace(list):
    """轨迹列表：每次 append 顺手回调一次，前端就能实时看到"工具在干活"。

    继承了 list，所以 `trace.append(...)` / `len(trace)` / 直接返回当 JSON 都照常工作。
    """

    def __init__(self, on_event: Optional[Callable[[dict], None]] = None):
        super().__init__()
        self._on_event = on_event

    def append(self, item: str) -> None:  # type: ignore[override]
        super().append(item)
        if self._on_event:
            try:
                self._on_event({"type": "step", "text": item})
            except Exception:
                pass          # 回调坏了不能影响 agent 本身


def _same_site_allowed(url: str, allowed: set) -> bool:
    """同站子页放行。

    ⚠️ 白名单防的是「模型凭空编一个不存在的网址」，不是「多看一眼本站」。
       搜索结果通常只给首页，而人的自我介绍往往写在 /about、/projects 上。
       把这些子页拒掉，等于明明找到了人，却读不到他是谁。
    """
    host = urlparse(url).netloc.lower()
    if not host:
        return False
    for a in allowed:
        if urlparse(a).netloc.lower() == host:
            return True
    return False


def run(
    card: DemandCardOut,
    searcher: Searcher,
    max_searches: int = MAX_SEARCHES,
    max_reads: int = MAX_READS,
    max_steps: int = MAX_STEPS,
    max_seconds: float = 90.0,
    on_event: Optional[Callable[[dict], None]] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """跑一次搜索 Agent。

    返回 `(命中的记录列表, 轨迹)`。
    轨迹每行是一步，给前端展示 / 排查用 —— **模型为什么这么走，要看得见**。

    `on_event`：流式回调。每写一条轨迹就回调一次 `{"type": "step", "text": ...}`，
    前端据此在对话框里实时显示"工具在干活"。

    ══════════════════════════════════════════════════════════════════
    这个函数的骨架 = ReAct（思考 → 行动 → 观察 的循环）
    ══════════════════════════════════════════════════════════════════

        准备状态（第 192-207 行）   ← 历史、白名单、计数器、计时器
                    ↓
        ┌────────────────────────────────────────────┐
    ┌──→│ ① 检查预算：步数 / 时间（第 209-213 行）      │
    │   │ ② 拼这次要问模型的文字（第 214-223 行）      │
    │   │ ③ 让模型做决定：search / read / finish      │
    │   │    （第 226-235 行）                        │
    │   │ ④ 把决定的字符串洗成标准形态（第 240 行）    │
    │   └────────────────────────────────────────────┘
    │                   ↓
    │        ┌──── 模型说要做什么？────┐
    │        ↓            ↓           ↓
    │     finish       search       read        其它（拼错了）
    │        ↓            ↓           ↓           ↓
    │     直接收工    搜一次并      读一个站    记一笔
    │        │        把结果写      并抓画像    继续转
    │        │        进 history       │
    │        │            ↓           ↓
    └────────┴────────────┴───────────┘
                        ↓
            收尾：只推荐真正读过的站（第 368-405 行）

    ⚠️ 关键点：模型**不执行**任何工具，它只输出"想干什么"这个决定。
       真正动手的是这个函数里的代码（调 searcher / readsite）。
       模型能碰到的，只有第 214-223 行拼出来的那段文字，
       以及第 261/322 行之后写回 history 的观察结果。
    """
    # ── 状态分成两类：给模型看的 / 只给自己看的 ──────────────────
    #
    # 【第一类】给模型看的：会拼进下一轮的 prompt 里。
    #   模型没有记忆 —— 它每一轮都是从零开始读这些文字，
    #   所以"它记得刚才搜过什么"，全靠下面这两个变量。
    history: List[str] = []          # 模型读的：每一步做了什么 + 看到了什么
    trace = _Trace(on_event)         # 人读的：简版流水，同时实时推给前端

    # 【第二类】程序自己记的：模型看不到，但决定了它"被允许做什么"。
    #   这些才是"护栏"—— 光靠提示词是拦不住模型的。
    hits_by_id: Dict[str, SearchHit] = {}       # 搜到过的所有候选（按 id 去重）
    allowed_urls: set = set()        # ⚠️ 白名单：read 只能读这里面的网址
    reads_done: Dict[str, str] = {}             # 读过哪些站 → 读到的内容（防重复读）
    emails_by_url: Dict[str, List[str]] = {}    # ⭐ 读站时顺手抓到的公开联系方式
    profiles_by_url: Dict[str, str] = {}        # ⭐ 读到的结构化画像，交给精排用
    failed_urls: set = set()                    # 试过但打不开的站
    github_seen: set = set()                    # 已经读过 GitHub 的人，别重复读

    # ── 计数器：每真正执行一次动作就 +1，用来卡预算 ──────────────
    searches = reads = rate_limited = 0
    provider = getattr(searcher, "provider", "")
    failures = 0
    if provider:
        card = card.model_copy(update={"evidence_from_text": "", "evidence_from_site": None})
        suffix = "（首选来源未配置）" if searcher.fallback else ""
        trace.append(f"[实时检索] 使用{provider}{suffix}")
        if card.service_city:
            from services.search import onsite
            if onsite.MURAL.search(card.target):
                return onsite.retrieve(card, searcher, trace, max_searches, max_reads, max_seconds)
    elif hasattr(searcher, "records"):
        trace.append("[站内检索] 未接通外部搜索，仅查询站内资料")
    decision_failures = 0   # 模型决策失败次数 —— 失败一次不等于整次查询作废
    read_fails = 0          # 连续读站失败次数 —— 池子里的站很多是抓来的、早挂了
    started = time.monotonic()   # 秒表开始；后面所有耗时都用它减

    # 提示词里要写"最多搜几次/读几次"，把数字注入进去（第 160 行有 {max_search} 等占位符）
    system = SYSTEM_PROMPT.format(
        max_search=max_searches, max_read=max_reads, max_steps=max_steps
    )

    # ═══ 主循环：整个 Agent 就是这 8 次（或更少）轮转 ═══════════════
    # range(1, 9) → 1,2,3,4,5,6,7,8
    for step_no in range(1, max_steps + 1):
        # ⚠️ 总时长兜底：一个慢站就能把整次查询拖死（读站最坏 15 秒）
        #    这是"秒数预算"，和"步数预算"是两回事：步数够但时间不够时，以时间优先。
        if time.monotonic() - started > max_seconds:
            trace.append(f"第 {step_no} 步：[结束] 超过 {int(max_seconds)} 秒总预算，收尾")
            break
        # ── ② 每一轮重新拼「这次要给模型看的全部文字」 ──────────────
        #   模型没有记忆，所以每一轮都必须把下面三样完整塞给它：
        #     1) 原始需求（它随时可能忘）
        #     2) 已经做过什么（防止重复搜同一个词）
        #     3) 已经读到什么（这是它做判断的依据）
        #   注意 x[:400]：已读内容只截 400 字 —— 上下文有上限，全塞会爆。
        user = (
            f"【需求卡】\n{_format_card(card)}\n\n"
            f"【已做过的动作】\n{_format_history(history)}\n\n"
            f"【已读到的内容】\n"
            + (
                "\n".join(f"- {u}: {t[:400]}" for u, t in reads_done.items())
                or "（还没读过任何网址）"
            )
            + f"\n\n现在做第 {step_no} 步的决定。"
        )

        # ── ③ 让模型做决定 ─────────────────────────────────────────
        #   system = 角色设定 + 规则（每轮都一样，一般会被缓存）
        #   user   = 这一轮的具体情况（上面 ② 拼出来的）
        #
        #   response_model=AgentStep 是这段代码的关键：
        #     它要求模型必须返回 AgentStep 那个结构（action/query/url/reason），
        #     而不是一段自由文本 —— 所以后面不需要用正则去"猜"。
        #   temperature=0  → 每次都选最可能的那个答案，结果稳定、可复现
        #   max_tokens=512 → 决策就该是一句话 + 几个字段，写长了说明跑偏了
        #   max_retries=1  → 格式不对重试一次；再不对就认栽（不然 8 步 × 多次重试会拖死）
        try:
            step = structured_completion(
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                response_model=AgentStep,
                temperature=0,
                max_tokens=512,
                max_retries=1,
            )
        except Exception as e:
            # 模型调用失败（余额 / 鉴权 / 超时 / 返回不合法）。
            #
            # ⚠️ 这里的处理分两种，区别很重要：
            #    ① 账号级错误（402 余额不足、401 鉴权失败）
            #       → 重试多少次都一样，而且此时还没有任何进展，
            #         必须抛出 AgentUnavailable，让上层如实告诉用户"服务不可用"，
            #         绝不能悄悄返回 0 张卡，把我们的故障说成"全网没有这个人"。
            #    ② 偶发失败（超时 / 单次格式不对）
            #       → 用需求卡自己的关键词补搜一次，让循环继续，别让一次抖动废掉整次查询。
            decision_failures += 1
            err = f"{type(e).__name__}: {e}"
            fatal = any(
                k in err for k in ("402", "401", "Insufficient Balance", "Unauthorized", "无效的令牌")
            )
            if fatal and not (hits_by_id or reads_done):
                raise AgentUnavailable(err) from e

            fallback_q = " ".join([k for k in (card.keywords or []) if k][:3]) or (card.target or "")
            if provider:
                fallback_q = _public_query(fallback_q)
            if decision_failures <= 2 and searches < max_searches and fallback_q:
                searches += 1
                try:
                    hits = searcher.search(fallback_q)
                except Exception:
                    failures += 1
                    trace.append(f"第 {step_no} 步：[降级搜索] 服务异常")
                    continue
                for h in hits:
                    if h.id:
                        hits_by_id.setdefault(h.id, h)
                    if h.url:
                        allowed_urls.add(h.url)
                history.append(
                    f"（第 {step_no} 步：模型决策失败 {err}；已用需求关键词补搜「{fallback_q}」→ {len(hits)} 条）"
                )
                trace.append(f"第 {step_no} 步：[降级搜索] {fallback_q} → {len(hits)} 条（决策失败兜底）")
                continue

            trace.append(f"第 {step_no} 步：决策失败（{type(e).__name__}），提前结束")
            # 到这儿说明：要么失败次数超了，要么预算没了。
            # 如果还是零进展，那用户拿到的「没有找到」就是假的 —— 必须报错。
            if not (hits_by_id or reads_done):
                raise AgentUnavailable(err) from e
            break

        # ── ④ 归一化：把模型给的字符串洗成标准形态，再判断 ──────────
        #   (step.action or "")  → 万一模型没填（None），换成空字符串，免得崩
        #   .strip()             → 去掉首尾空格："search " → "search"
        #   .lower()             → 统一小写："Search" → "search"
        #   洗完才能用 == 精确比较，否则得为每种写法各写一个分支。
        action = (step.action or "").strip().lower()
        reason = (step.reason or "").strip()
        cost = f"（{time.monotonic() - started:.1f}s）"   # 这一步累计耗时，便于查"为什么慢"

        # ── 分支一：结束 ───────────────────────────────────────
        #   模型说"信息够了"就停。它自己不产出最终答案 ——
        #   最终的候选卡是下面第 368 行之后用**真实读到的数据**拼的。
        if action == "finish":
            trace.append(f"第 {step_no} 步：[结束] {reason}{cost}")
            break

        # ── 分支二：搜索 ───────────────────────────────────────
        if action == "search":
            # 预算用完 → 不 break，而是 continue：
            #   把"你没预算了"写进 history，下一轮模型看到后就会改去 read 或 finish。
            #   这比直接掐断好 —— 掐断的话模型不知道发生了什么，结果质量会掉。
            if searches >= max_searches:
                history.append(f"（第 {step_no} 步：搜索预算已用完，不能再搜）")
                trace.append(f"第 {step_no} 步：[搜索] 预算已用完，跳过")
                continue
            # 模型说要搜但没给词 → 忽略这一步（同样把情况告诉它）
            query = (step.query or "").strip()
            if provider:
                query = _public_query(query)
            if not query:
                history.append(f"（第 {step_no} 步：没有给搜索词，忽略）")
                continue
            searches += 1          # 只有真正要执行才计数
            try:
                hits = searcher.search(query)
            except Exception as e:
                # 搜索 API 挂了 / 没配 key / 限流 —— 记一笔，别让整个 agent 崩掉
                failures += 1
                msg = "服务暂时不可用"
                history.append(f"（第 {step_no} 步：搜索失败 {msg}）")
                trace.append(f"第 {step_no} 步：[搜索] 失败 {msg}{cost}")
                # ⚠️ 429 是配额/限流，再撞也是白撞 —— 连续两次就收工，别烧光步数
                if "429" in str(e):
                    rate_limited += 1
                    if rate_limited >= 2:
                        trace.append(f"第 {step_no} 步：[结束] 搜索接口限流，提前收尾")
                        # ⚠️ 一次都没搜成 = 我们的额度问题，不是「全网没人」。
                        #    必须报出来，否则用户会以为真的找不到。
                        if not hits_by_id and not reads_done:
                            raise AgentUnavailable(
                                "搜索接口限流 429（额度用尽或频率过高）"
                            ) from e
                        break
                continue
            # 搜索结果要登记两件事：
            #   1) hits_by_id —— 记住所有见过的候选（最后收尾时用）
            #   2) allowed_urls —— ⭐ 把网址加进白名单：只有这里面的网址才允许 read。
            #      这就是"模型不许自己编网址"那道门的**开门口**。
            for h in hits:
                if h.id:
                    hits_by_id.setdefault(h.id, h)     # setdefault：已有就不覆盖
                if h.url:
                    allowed_urls.add(h.url)

            # 下面这段是"观察结果"：把搜索结果渲染成文字写回 history，
            # 下一轮模型读到的就是它 —— 这就是 ReAct 里的 Observation。
            hit_lines = [f"第 {step_no} 步 搜索「{query}」→ {len(hits)} 条："]
            for h in hits:
                hit_lines.append(
                    f"  - id={h.id} {h.name}（{h.role or '未写角色'}）"
                    f"网址：{h.url or '（无）'}"
                    f"\n    正文节选（抓取原文，开头可能夹导航）："
                    f"\n{h.snippet or '（无正文）'}"
                )
            history.append("\n".join(hit_lines))
            trace.append(f"第 {step_no} 步：[搜索] {query} → {len(hits)} 条{cost}")
            continue           # 这一轮到此为止，回到循环开头做下一步

        # ── 分支三：读站 ───────────────────────────────────────
        if action == "read":
            if reads >= max_reads:
                history.append(f"（第 {step_no} 步：读站预算已用完）")
                trace.append(f"第 {step_no} 步：[读站] 预算已用完，跳过")
                continue
            url = (step.url or "").strip()
            if not url:
                history.append(f"（第 {step_no} 步：没有给网址，忽略）")
                continue
            # ⚠️ 白名单检查 —— 整个 Agent 最重要的一道护栏：
            #   模型只看得到搜索结果里的网址，但它是"生成"出来的文本，
            #   完全可能凭空编一个（比如编个别人家的 /about）。
            #   规则：搜索结果里的网址放行；**同一个站**的子页也放行
            #   （人把介绍写在 /about、/projects 上，不让读就等于没找到）；
            #   除此之外一律拒绝。
            if url not in allowed_urls and not _same_site_allowed(url, allowed_urls):
                # ⚠️ 不许模型自己编网址 —— 这是防跑偏的第一道门
                history.append(f"（第 {step_no} 步：{url} 不在搜索结果里，拒绝读取）")
                trace.append(f"第 {step_no} 步：[读站] 拒绝非搜索结果网址 {url}")
                continue
            if url in reads_done:
                history.append(f"（第 {step_no} 步：{url} 已经读过了）")
                continue
            # ⚠️ 连续挂两次就别读了 —— 池子里的站很多是抓来的陈年地址，
            #    再读只会把 60 秒预算烧光，不如直接收尾。
            if read_fails >= 2:
                history.append(
                    f"（第 {step_no} 步：已连续 {read_fails} 次读站失败，"
                    f"这些站多半挂了，不要再读 —— 直接 finish 并说明）"
                )
                trace.append(
                    f"第 {step_no} 步：[读站] 跳过（连续失败 {read_fails} 次）{cost}"
                )
                continue
            reads += 1
            # ⭐ 用「结构化画像」而不是压平的全文 —— 标题/定位/关于/小标题比正文有用
            profile = readsite.read_profile(url)
            if profile.emails:
                emails_by_url[url] = profile.emails
            if profile.ok:
                read_fails = 0
                deadsites.mark_alive(url)      # 之前挂过、这次活了

                summary = profile.to_text()
                # ⭐ 站上挂了 GitHub 就顺手读一下 —— star / 语言 / 提交时间比自我评价诚实
                for link in (profile.links + profile.external_links)[:30]:
                    lu = link.get("url") or ""
                    if "github.com/" not in lu:
                        continue
                    login = github_profile.parse_github(lu)
                    if not login or login in github_seen:
                        continue
                    github_seen.add(login)
                    gh = github_profile.read_github(login)
                    if gh.ok:
                        summary += "\n\n" + gh.to_text()
                        trace.append(f"第 {step_no} 步：[GitHub] 顺带读了 {gh.login}{cost}")
                    break
                reads_done[url] = summary
                profiles_by_url[url] = summary
                # 同站子页面（/about /projects …）也放行 —— 白名单防的是"编网址"，
                # 不是"顺着站内链接多看一眼"
                host = urlparse(url).hostname or ""
                for link in profile.links[:12]:
                    lu = link.get("url") or ""
                    if lu and (urlparse(lu).hostname or "") == host:
                        allowed_urls.add(lu)
                history.append(f"第 {step_no} 步 读「{url}」→\n{summary}")
                trace.append(f"第 {step_no} 步：[读站] {url} 成功（结构化画像）{cost}")
            else:
                read_fails += 1
                failed_urls.add(url)
                deadsites.mark_dead(url)       # 记下来，以后别再召回
                reads_done[url] = ""
                history.append(f"第 {step_no} 步 读「{url}」失败：{profile.error}")
                trace.append(f"第 {step_no} 步：[读站] {url} 失败：{profile.error}{cost}")
            continue

        # ── 兜底：模型给了三种之外的动作 ────────────────────────
        #   正常不该走到这里 —— 因为 AgentStep.action 只是个普通字符串（第 39 行），
        #   类型系统并不强制它必须是 search/read/finish。
        #   记一笔并继续，而不是崩掉：浪费一步，但不影响后面的轮次。
        history.append(f"（第 {step_no} 步：非法动作「{action}」，只能是 search/read/finish）")
        trace.append(f"第 {step_no} 步：[非法动作] {action}")

    # ═══ 循环结束，开始收尾（这一步只做事后筛选，不再调模型）═══
    # 按命中顺序返回记录。Web 搜索没有 records，就用 SearchHit 现场拼一条。
    if provider:
        elapsed = time.monotonic() - started
        trace.append(f"[实时检索] {provider}请求 {searcher.requests} 次，失败查询 {failures} 次，"
                     f"去重后 {len(hits_by_id)} 条，检索与读站用时 {elapsed:.1f} 秒")
        if searches == failures or (failures and not hits_by_id):
            raise AgentUnavailable("未获得有效的外部检索响应")
    by_id = {str(r.get("id")): r for r in getattr(searcher, "records", [])}
    # 这里是「三道过滤」，从左到右越来越严：
    #   全部搜到的 → 去掉打不开的 → 只留真正读过正文的
    #
    # ⚠️ 读过但打不开的站，别推荐给人 —— 卡片点过去是 404，比没有更糟
    usable = {i: h for i, h in hits_by_id.items() if h.url not in failed_urls}
    if usable:
        hits_by_id = usable

    # ⚠️ 只推荐**真正读过**的站。
    #    「标签写着前端」不是证据 —— 那种卡用户点进去会发现对不上。
    #    如果一个人都没读到，才退回全部（并如实说明）。
    profiled = {i: h for i, h in hits_by_id.items() if h.url in profiles_by_url}
    if profiled:
        dropped = len(hits_by_id) - len(profiled)
        if dropped > 0:
            trace.append(f"[收尾] 有 {dropped} 条只有标签、没读到正文，不推荐")
        hits_by_id = profiled

    ordered: List[Dict[str, Any]] = []
    # ⭐ 每个站实际读了几页 —— 「先搜索再 AI」里，读了几页就是证据强度的一部分
    pages_by_host: Dict[str, int] = {}
    for u in reads_done:
        host = urlparse(u).netloc.lower()
        pages_by_host[host] = pages_by_host.get(host, 0) + 1
    for i, h in hits_by_id.items():
        src = by_id.get(i)
        if src is None:
            r: Dict[str, Any] = {
                "id": h.id,
                "name": h.name,
                "role": h.role,
                "url": h.url,
                "description": h.snippet,
                "looking_for": None,
            }
        else:
            r = dict(src)          # 别污染池子里的原始记录
        if h.url in emails_by_url:
            r["emails"] = emails_by_url[h.url]
        if h.url in profiles_by_url:
            # ⭐ 交给 rank：读过的站用「结构化画像」判断，别再用抓来的噪声正文
            r["profile"] = profiles_by_url[h.url]
        r["pages_read"] = pages_by_host.get(urlparse(h.url).netloc.lower(), 0)
        ordered.append(r)
    return ordered, trace
