"""Pydantic 数据模型 —— 请求/响应 schema"""

from __future__ import annotations
from typing import Any, List, Literal, Optional
from pydantic import BaseModel, Field
from datetime import datetime


# ─── 请求模型 ───────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str = Field(..., description="'user' 或 'assistant'")
    content: str = Field(..., description="消息内容")


class ExtractionWithReply(BaseModel):
    """合并版结构化输出：一次 LLM 调用同时提取需求画像 + 生成 AI 回复"""
    project_type: str = ""
    description: str = ""
    industry: str = ""
    skills_required: List[str] = Field(default_factory=list)
    timeline: str = ""
    project_scope: str = ""
    collaboration_mode: str = ""
    service_expectations: str = ""
    target_users: str = ""
    constraints: str = ""
    budget_min: Optional[float] = None
    budget_max: Optional[float] = None
    assistant_message: str = Field(..., description="给用户的 AI 回复文本")


class ChatRequest(BaseModel):
    session_id: str = Field(..., description="会话 ID")
    messages: List[ChatMessage] = Field(..., description="对话历史（包括最新消息）")
    user_id: Optional[str] = Field(None, description="用户 ID（可选）")


class MatchRequest(BaseModel):
    session_id: str = Field(..., description="会话 ID")
    user_id: Optional[str] = Field(None, description="用户 ID")


# ─── 响应模型 ───────────────────────────────────────────

class DemandProfileOut(BaseModel):
    session_id: str
    project_type: str = ""
    project_scope: str = Field(default="", description="项目规模/范围，如'两个页面''完整小程序'等")
    budget_min: Optional[float] = None
    budget_max: Optional[float] = None
    timeline: str = ""
    skills_required: List[str] = Field(default_factory=list)
    target_users: str = Field(default="", description="目标用户群体")
    constraints: str = Field(default="", description="特殊约束或要求")
    description: str = ""
    # 「找人」维度新增字段
    collaboration_mode: str = Field(default="", description="协作方式：远程/线下/混合")
    industry: str = Field(default="", description="行业领域，如'电商''教育''金融'")
    service_expectations: str = Field(default="", description="对 OPC 的核心期望，如'经验丰富''响应快''性价比高'")
    is_complete: bool = False
    missing_fields: List[str] = Field(default_factory=list)


class OPCMatch(BaseModel):
    id: str
    name: str
    avatar_url: Optional[str]
    role: str
    description: Optional[str]
    skills: List[str] = Field(default_factory=list)
    match_rate: float = Field(..., description="匹配度 0-100")
    match_reasons: List[str] = Field(default_factory=list, description="匹配理由")
    is_available: bool = True


class ChatResponse(BaseModel):
    session_id: str
    assistant_message: str = Field(..., description="AI 回复内容")
    demand_profile: Optional[DemandProfileOut] = Field(None, description="需求画像（有更新时返回）")
    matches: List[OPCMatch] = Field(default_factory=list, description="匹配结果（需求完整时返回）")
    is_matching_complete: bool = False


class MatchResponse(BaseModel):
    session_id: str
    demand_profile: DemandProfileOut
    matches: List[OPCMatch]


# ─── V2 响应模型（增强版匹配）───────────────────────

class DemandDimension(BaseModel):
    """单个推理维度（含置信度）"""
    value: Any = Field(default="")
    confidence: float = 0.0
    sources: List[str] = Field(default_factory=list)
    verified: bool = False


DemandDimension.model_rebuild()


class BudgetDimension(BaseModel):
    """预算推理维度（value 为 {min, max} 字典）"""
    value: dict = Field(default_factory=lambda: {"min": None, "max": None})
    confidence: float = 0.0
    sources: List[str] = Field(default_factory=list)
    verified: bool = False


class EnhancedDemandProfileOut(BaseModel):
    """增强版需求画像（V2 API 返回）"""
    session_id: str
    primary_need: DemandDimension = Field(default_factory=lambda: DemandDimension(value=""))
    domain: DemandDimension = Field(default_factory=lambda: DemandDimension(value=""))
    required_skills: DemandDimension = Field(default_factory=lambda: DemandDimension(value=[]))
    complexity: DemandDimension = Field(default_factory=lambda: DemandDimension(value="medium"))
    estimated_budget_range: BudgetDimension = Field(default_factory=BudgetDimension)
    timeline: DemandDimension = Field(default_factory=lambda: DemandDimension(value=""))
    overall_confidence: float = 0.0
    exit_reason: str = ""
    low_confidence_dims: List[str] = Field(default_factory=list)
    ux_message: str = ""


class MatchDetailOut(BaseModel):
    """匹配分项得分"""
    semantic_similarity: float = 0.0
    skill_match: float = 0.0
    experience_match: float = 0.0
    reputation_score: float = 0.0
    response_score: float = 0.0
    budget_match: float = 0.0
    confidence_penalty: float = 0.0
    final_score: float = 0.0


class EnhancedOPCMatch(BaseModel):
    """增强版匹配结果"""
    opc_id: str
    name: str
    avatar_url: Optional[str] = None
    role: str = ""
    description: str = ""
    skills: List[str] = Field(default_factory=list)
    match_score: float = 0.0
    match_reasons: List[str] = Field(default_factory=list)
    match_detail: Optional[MatchDetailOut] = None
    is_available: bool = True


class ChatResponseV2(BaseModel):
    """V2 对话响应：增强需求画像 + 多维匹配结果"""
    session_id: str
    assistant_message: str = ""
    demand_profile: Optional[EnhancedDemandProfileOut] = None
    matches: List[EnhancedOPCMatch] = Field(default_factory=list)
    is_matching_complete: bool = False


# ═══ 建站陪跑（/api/build/*）═══

class BuildChatRequest(BaseModel):
    """建站陪跑的问答请求。历史由前端传入，后端无状态。"""
    session_id: str = Field(..., description="会话 ID，如 build_dns")
    step_id: str = Field(..., description="steps.json 里的步骤 id")
    messages: List[ChatMessage] = Field(..., description="对话历史（含最新一条）")


class BuildChatResponse(BaseModel):
    session_id: str
    step_id: str
    assistant_message: str


# ═══ 搜索链（/api/search/*）═══
#
# 「一个输入框 → 需求卡 → 用户确认 → 搜池子 → 结果卡（带出口）」
# 设计稿：~/私人/思考/项目/SuperOPCHub-搜索设计-v1.md
#
# ⚠️ 和旧的 DemandProfileOut 是两套东西：那套是"接活"语境（预算/工期/协作方式），
#    这套只要"你要找一个什么样的人"。**不要复用旧模型，会带进一堆用不上的字段。**

class Constraint(BaseModel):
    """需求卡上的一条约束（第 19 节：任务定义）。

    四种类型：
      must    硬条件，不满足直接淘汰
      prefer  加分项，不满足只降权
      exclude 明确不要
      verify  需要核实才能确认 —— **核实不了时标「证据不足」，不直接淘汰**
    """
    field: str = Field(
        default="", description="作用维度：role / skill / location / budget / entity / evidence"
    )
    value: str = Field(default="", description="具体内容，如「摄影」「北京」")
    kind: Literal["must", "prefer", "exclude", "verify"] = "must"
    evidence: str = Field(default="", description="用户原话里对应的依据（可空）")
    checkable: bool = Field(
        default=True, description="能不能在站/池子里验证；不能验证的只能当追问"
    )


class DemandCard(BaseModel):
    """LLM 产出的需求卡（只用一句话时）。

    ⚠️ 故意**不含"依据"** —— 依据由代码回填用户原话，不让 LLM 生成（它会编）。
    """
    target: str = Field(default="", description="一句话：他在找一个什么样的人")
    keywords: List[str] = Field(default_factory=list, description="3-6 个可增删的标签")
    must: List[Constraint] = Field(default_factory=list, description="硬条件，最多 3 条且不同维度")
    prefer: List[Constraint] = Field(default_factory=list, description="加分项")
    exclude: List[Constraint] = Field(default_factory=list, description="明确不要的")
    verify: List[Constraint] = Field(default_factory=list, description="需要核实才能确认的")
    ask: List[str] = Field(default_factory=list, description="信息不足时该追问的问题，0-2 条")
    search_hints: List[str] = Field(
        default_factory=list,
        description="2-4 个检索词，用「人的标记」写法（作品集/关于我/独立开发者），不要用甲方口吻",
    )


class DemandCardFromSite(BaseModel):
    """LLM 产出的需求卡（说话了 + 粘了网址时）。"""
    target: str = Field(default="", description="一句话：他在找一个什么样的人")
    keywords: List[str] = Field(default_factory=list, description="3-6 个可增删的标签")
    must: List[Constraint] = Field(default_factory=list)
    prefer: List[Constraint] = Field(default_factory=list)
    exclude: List[Constraint] = Field(default_factory=list)
    verify: List[Constraint] = Field(default_factory=list)
    ask: List[str] = Field(default_factory=list)
    search_hints: List[str] = Field(default_factory=list)
    reading: str = Field(default="", description="一句话：我怎么理解这个站（是谁的、在做什么）")
    signals: List[str] = Field(default_factory=list, description="从站里摘到的事实，2-4 条")


class SiteEvidence(BaseModel):
    """从用户粘的网址里读到的东西。**读不到也是合法结果**（read_ok=False）。"""
    url: str = ""
    title: str = ""
    reading: str = Field(default="", description="AI 怎么理解这个站")
    signals: List[str] = Field(default_factory=list, description="从站里摘到的事实")
    read_ok: bool = True
    error: str = Field(default="", description="读不到时的原因（给用户看，别吞）")


class SiteChoice(BaseModel):
    record_id: str = Field(min_length=1, max_length=80)
    role: Literal["个人", "公司", "产品", "其他"] = "其他"


class RequesterEvidence(BaseModel):
    city_hint: str = ""
    city_quote: str = ""
    host: str
    role: str
    excerpt: str = ""
    error: str = ""


class DemandCardOut(BaseModel):
    """给用户看的需求卡。**用户确认或改过这张卡之后，才拿去搜。**"""
    requester_sites: List[RequesterEvidence] = Field(default_factory=list)
    requester_note: str = ""
    service_city: str = Field(default="", pattern=r"^(?:[一-鿿]{2,12})?$")
    target: str = ""
    keywords: List[str] = Field(default_factory=list)
    # ── 约束（第 19 节）：任务定义，驱动搜索词、停止条件、验收 ──
    must: List[Constraint] = Field(default_factory=list)
    prefer: List[Constraint] = Field(default_factory=list)
    exclude: List[Constraint] = Field(default_factory=list)
    verify: List[Constraint] = Field(default_factory=list)
    ask: List[str] = Field(default_factory=list)
    search_hints: List[str] = Field(default_factory=list)
    evidence_from_text: str = Field(
        default="", description="用户原话（代码回填，不由 LLM 生成）"
    )
    evidence_from_site: Optional[SiteEvidence] = Field(
        default=None, description="他粘了网址时才有"
    )


class SearchDemandRequest(BaseModel):
    sites: List[SiteChoice] = Field(default_factory=list, max_length=3)
    text: str = Field(..., description="用户输入的一句话")


class SearchDemandResponse(BaseModel):
    card: DemandCardOut


class SearchMatchRequest(BaseModel):
    card: DemandCardOut = Field(..., description="用户确认 / 修改过的需求卡")


class EvidenceItem(BaseModel):
    """一条可点开验证的原文证据。

    ⚠️ 这是「先搜索、再 AI、交给用户判断」的落点：
       我们只负责把站上**原句**摘出来并给出处，判断留给用户。
    """

    quote: str = Field(description="站上原文（截取，不改写）")
    source_url: str = Field(default="", description="这句话出自哪一页")
    kind: str = Field(default="", description="角色 / 作品 / 联系方式 / 经历")


class CandidateCard(BaseModel):
    """结果卡。

    ⚠️ **故意没有 match_rate / score 字段** —— 旧卡上那个"匹配度 87%"是假精度
       （`(hits/total)*100` + 地板 15 分）。**只给事实，不给分数。**
    """
    id: str
    name: str = ""
    role: str = ""
    url: str = Field(default="", description="出口：他的站")
    facts: List[str] = Field(default_factory=list, description="事实，不是评价")
    match_reason: str = Field(default="", description="他哪里对上了这张卡")
    kind: str = Field(
        default="",
        description="这条是「个人」还是「公司」还是「不确定」—— 只标注，不删除，让人自己判断",
    )
    contact: List[str] = Field(
        default_factory=list,
        description="从他站上公开读到的联系方式（邮箱）。读不到就是空 —— 不编",
    )
    verdict: Literal["match", "uncertain", "reject"] = Field(
        default="match",
        description="match=符合 / uncertain=证据不足 / reject=不符合（M2 三态）",
    )
    checks: List[ConstraintCheck] = Field(
        default_factory=list, description="逐条硬条件的判定"
    )
    gaps: List[str] = Field(
        default_factory=list, description="证据不足时具体缺什么"
    )
    evidence: List[EvidenceItem] = Field(
        default_factory=list,
        description="原文证据（原句 + 出处）—— 用户自己判断用，不是我们的结论",
    )
    pages_read: int = Field(
        default=0, description="我们实际读了这个站几页（证据厚度的硬指标）"
    )
    evidence_strength: str = Field(
        default="",
        description="强 / 中 / 弱 —— 按页数、联系方式、作品条数用规则算，不是模型打分",
    )


class SearchMatchResponse(BaseModel):
    candidates: List[CandidateCard] = Field(default_factory=list)
    note: str = Field(default="", description="一个都没匹配上时的说明")
    notice: str = Field(default="", description="那句免责：我没评价他们，你自己判断")
    pool: str = Field(
        default="prod",
        description="用的是哪个池子：prod=只搜验证过的 / test=含抓来的（**只该在本地**）",
    )
    trace: List[str] = Field(
        default_factory=list, description="Agent 每一步做了什么（只有 /search/agent 会返回）"
    )
    source: str = Field(
        default="pool", description="搜索源：pool=池内召回 / web=全网搜索"
    )


class ConstraintCheck(BaseModel):
    """一条约束的判定结果（M2：三态）。"""
    constraint: str = Field(default="", description="被判定的约束，如「写过程序」「在北京」")
    status: Literal["yes", "unknown", "no"] = "unknown"
    evidence: str = Field(default="", description="站上哪句话支撑；没写就填「站上未提及」")


class RankedItem(BaseModel):
    """LLM 精排的单条输出"""
    id: str
    match_reason: str = ""
    facts: List[str] = Field(default_factory=list)
    kind: str = Field(default="", description="个人 / 公司 / 不确定（只标注，不参与筛选）")
    verdict: Literal["match", "uncertain", "reject"] = Field(
        default="match",
        description="match=满足全部硬条件 / uncertain=有硬条件查不到证据 / reject=有反证",
    )
    checks: List[ConstraintCheck] = Field(
        default_factory=list, description="逐条硬条件的判定"
    )
    gaps: List[str] = Field(
        default_factory=list, description="verdict=uncertain 时，具体缺什么证据"
    )


class RankResult(BaseModel):
    """LLM 精排的整体输出。ranked 可以为空 —— 那是"池子里真没有"，不是失败。"""
    ranked: List[RankedItem] = Field(default_factory=list)
    note: str = ""

