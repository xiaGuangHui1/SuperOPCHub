import { expansionCard, findWithEvidence } from "@/lib/evidence";
import { useEffect, useRef, useState } from "react";
import { ArrowUp, ArrowUpRight, Braces, BriefcaseBusiness, Cable, Link2, LoaderCircle, Paperclip, PenTool, Plus, ScanSearch, WandSparkles } from "lucide-react";
import { RequesterSites } from "./RequesterSites";
import { DemandCardView } from "./DemandCard";
import { McpDialog } from "@/components/mcp/McpDialog";
import {
  fetchDemandCard,
  searchLocal,
  uploadAttachment,
  searchMatchesAgentStream,
  type DemandCard,
  type SiteChoice,
  type MatchResponse,
} from "@/lib/search";

type Msg =
  | { id: string; role: "user" | "assistant"; kind: "text"; text: string }
  | { id: string; role: "assistant"; kind: "card"; card: DemandCard; confirmed: boolean }
  | { id: string; role: "assistant"; kind: "steps"; lines: string[] };

interface SearchChatProps {
  initialQuery?: string;
  /** 搜索出结果时回调（交给首页渲染在对话框下方）；新一轮开始时回调 null 清旧结果 */
  onResults: (data: MatchResponse | null) => void;
}

let seq = 0;
const uid = () => `m${Date.now()}_${seq++}`;

const SUGGESTIONS = [
  { icon: Braces, label: "小程序开发", query: "我想给咖啡店做一个预约小程序，找能独立开发并上线的人" },
  { icon: PenTool, label: "品牌设计", query: "找一位做过科技品牌的设计师，帮我设计标志和官网视觉" },
  { icon: WandSparkles, label: "AI 应用", query: "找做过 AI 知识库的工程师，把产品文档接到客服助手里" },
  { icon: BriefcaseBusiness, label: "财税顾问", query: "我刚注册了一人公司，想找能长期合作的财税顾问" },
];

export function SearchChat({ onResults, initialQuery = "" }: SearchChatProps) {
  const [messages, setMessages] = useState<Msg[]>([]);
  const [inputValue, setInputValue] = useState(initialQuery);
  const [busy, setBusy] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [hint, setHint] = useState("");
  const [sites, setSites] = useState<SiteChoice[]>([]);
  const [mcpOpen, setMcpOpen] = useState(false);

  /** 上传附件 → 后端抽成文本 → 塞进输入框。
   *  ⚠️ 不让用户自己复制粘贴 PDF 内容：抽正文这件事服务端做更准，
   *     而且原文件会留档，出问题能回看。 */
  const handleFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (!f) return;
    setUploading(true);
    setHint("");
    try {
      const r = await uploadAttachment(f);
      if (r.text) {
        setInputValue((v) => (v ? `${v}\n\n` : "") + r.text);
        setHint(`已读入 ${r.filename}（${r.chars} 字），确认后点发送`);
      } else {
        setHint(r.note || "这个文件里没读到文字");
      }
    } catch (err) {
      setHint(err instanceof Error ? err.message : "上传失败");
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  /** 粘贴链接：优先读剪贴板；不允许读时退化为手动粘贴。 */
  const handlePasteLink = async () => {
    try {
      const t = (await navigator.clipboard.readText()).trim();
      if (/^https?:\/\//i.test(t)) {
        setInputValue((v) => (v ? `${v} ${t}` : t));
        setHint("已插入剪贴板里的链接");
      } else {
        setHint("剪贴板里没有链接，请手动粘贴网址。");
      }
    } catch {
      setHint("暂时无法读取剪贴板，请把网址粘贴到输入框。");
    }
  };

  // 输入框随内容长高（最多 6 行，再多就内部滚动）。
  // ⚠️ 之前是单行 <input>：长文本横向滚动，用户只能看见末尾几个字。
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 144)}px`;
  }, [inputValue]);

  const push = (m: Msg) => setMessages((prev) => [...prev, m]);

  // 新卡片在文档中完整展开。编辑关键词时保留用户的阅读位置。
  const latest = messages[messages.length - 1];
  const latestId = latest?.id;
  const isCard = latest?.kind === "card";
  const stepCount = latest?.kind === "steps" ? latest.lines.length : 0;
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    if (isCard) {
      el.querySelector(".hub-demand:last-child")?.scrollIntoView({ block: "nearest" });
    } else {
      el.scrollTop = el.scrollHeight;
    }
  }, [latestId, isCard, stepCount, busy]);

  const errMsg = (e: unknown): Msg => ({
    id: uid(),
    role: "assistant",
    kind: "text",
    text: e instanceof Error && !(e instanceof TypeError) ? e.message : "暂时无法连接搜索服务，请稍后重试。",
  });

  /** 用户发一句话 → AI 回一张需求卡 */
  const handleSend = async () => {
    const text = inputValue.trim();
    if (!text || busy || uploading) return;
    setHint("");

    onResults(null); // 新一轮开始，先清掉上一次的结果
    push({ id: uid(), role: "user", kind: "text", text });
    setInputValue("");
    setBusy(true);
    try {
      const card = await fetchDemandCard(text, sites);
      setSites([]);
      push({ id: uid(), role: "assistant", kind: "card", card, confirmed: false });
    } catch (e) {
      push(errMsg(e));
      setInputValue(text);
    } finally {
      setBusy(false);
    }
  };

  /** 卡上改了字：把那条消息就地更新 */
  const handleCardChange = (msgId: string, card: DemandCard) =>
    setMessages((prev) =>
      prev.map((m) => (m.id === msgId && m.kind === "card" ? { ...m, card } : m)),
    );

  /** 用户点了「对，去找吧」→ 卡收起来，边搜边把每一步显示出来 */
  const handleConfirm = async (msgId: string, card: DemandCard) => {
    if (busy || uploading) return;
    onResults(null);
    setMessages((prev) =>
      prev.map((m) => (m.id === msgId && m.kind === "card" ? { ...m, card, confirmed: true } : m)),
    );
    setBusy(true);

    // Only the reviewed fields leave a contextual demand card.
    if (card.requester_sites?.length) {
      card = {target:card.target, keywords:card.keywords, evidence_from_text:"", evidence_from_site:null};
    }

    // ⭐ 先插一条"进度"消息，后面每来一步就往里加一行
    const stepsId = uid();
    push({ id: stepsId, role: "assistant", kind: "steps", lines: [] });

    const appendStep = (text: string) =>
      setMessages((prev) =>
        prev.map((m) =>
          m.id === stepsId && m.kind === "steps" ? { ...m, lines: [...m.lines, text] } : m,
        ),
      );

    try {
      // ⭐ 画像缓存优先：先查本地索引（毫秒级、不花外部额度）
      const q = [card.target, ...(card.keywords || []), ...(card.search_hints || [])]
        .filter(Boolean)
        .join(" ")
        .trim();

      let local: MatchResponse | null = null;
      if (q) {
        try {
          local = await searchLocal(q, 8);
        } catch {
          appendStep("[本地索引] 暂时不可用。");
        }
      }

      const data = await findWithEvidence(card, local,
        () => searchMatchesAgentStream(expansionCard(card), appendStep), appendStep);
      data.query ||= card.target;
      onResults(data);
      push({
        id: uid(),
        role: "assistant",
        kind: "text",
        text:
          data.candidates.length > 0
            ? `找到 ${data.candidates.length} 个候选网站，详情见下方。`
            : "暂时没有找到匹配的站点，可以换个条件再试。",
      });
    } catch (e) {
      setMessages((prev) => prev.map(m => m.id === msgId && m.kind === "card" ? { ...m, confirmed: false } : m));
      push(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const started = messages.length > 0;

  function reset() {
    setSites([]);
    setInputValue("");
    setMessages([]);
    setHint("");
    onResults(null);
    window.scrollTo(0, 0);
    inputRef.current?.focus({ preventScroll: true });
  }

  return (
    <section className={started ? "hub-stage in-session" : "hub-stage"} aria-label="搜索合作伙伴">
      <div className="hub-art" aria-hidden="true" />
      <div className="hub-center">
        {!started ? (
          <div className="hub-intro">
            <div className="hub-kicker">
              <span className="hub-frequency" aria-hidden="true">
                {[5, 11, 19, 10, 15, 7].map(h => <i key={h} style={{ height: h }} />)}
              </span>
              超级个体搜索引擎
            </div>
            <h1>全球供需<span>AI搜索索引</span></h1>
            <p>说说你想做的事，<br className="hub-break" />AI 从个人网站和公开作品中帮你寻找伙伴。</p>
          </div>
        ) : (
          <>
            <div className="hub-session-head">
              <h1><ScanSearch size={22} aria-hidden />找合作伙伴</h1>
              <button type="button" onClick={reset} disabled={busy || uploading}>
                <Plus size={16} aria-hidden />新搜索
              </button>
            </div>
            <div className="hub-thread" ref={scrollRef} role="log" aria-label="搜索对话">
              {messages.map((m, i) => {
                if (m.kind === "card") {
                  return <DemandCardView key={m.id} card={m.card} confirmed={m.confirmed}
                    busy={busy || uploading}
                    onChange={(card) => handleCardChange(m.id, card)}
                    onRevise={() => {
                      onResults(null);
                      push({id: uid(), role: "assistant", kind: "card", card: m.card, confirmed: false});
                    }}
                    onConfirm={(card) => void handleConfirm(m.id, card)}
                  />;
                }
                if (m.kind === "steps") {
                  const running = busy && i === messages.length - 1;
                  return <details key={m.id} className="hub-steps" open={running}>
                    <summary>{running ? "正在查找" : "搜索过程"} · {m.lines.length} 步</summary>
                    {m.lines.map((line, n) => <p key={n}>{line}</p>)}
                  </details>;
                }
                return <p className={"hub-message " + m.role} key={m.id}>{m.text}</p>;
              })}
              {busy && <p role="status" className="hub-busy">
                <LoaderCircle size={16} className="animate-spin" aria-hidden />
                {messages[messages.length - 1]?.kind === "steps" ? "正在核对站点信息…" : sites.length ? "正在读取所选网站，整理需求…" : "正在整理需求…"}
              </p>}
            </div>
          </>
        )}

        <form className="hub-composer" onSubmit={e => { e.preventDefault(); void handleSend(); }}>
          <textarea ref={inputRef} value={inputValue} rows={2} disabled={busy}
            aria-label="描述你的需求或粘贴网址"
            placeholder={started ? "修改需求，或发起新的搜索…" : "描述你的需求，或粘贴一个网址…"}
            onChange={e => setInputValue(e.target.value)}
            onKeyDown={e => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                e.preventDefault();
                void handleSend();
              }
            }}
          />
          <div className="hub-tools">
            <input type="file" accept=".txt,.md,.csv,.json,.pdf,.doc,.docx,.png,.jpg,.jpeg"
              hidden ref={fileRef} onChange={e => void handleFile(e)} />
            <button type="button" title="上传需求文档" aria-label="上传需求文档"
              disabled={busy || uploading} onClick={() => fileRef.current?.click()}>
              {uploading ? <LoaderCircle size={19} className="animate-spin" /> : <Paperclip size={19} />}
            </button>
            <button type="button" title="粘贴网址" aria-label="粘贴网址"
              disabled={busy || uploading} onClick={() => void handlePasteLink()}>
              <Link2 size={20} />
            </button>
            <RequesterSites value={sites} change={setSites} disabled={busy || uploading} />
            <span className="hub-divider" />
            <button type="button" title="让 Agent 使用搜索" onClick={() => setMcpOpen(true)}
              aria-haspopup="dialog" className="hub-mcp">
              <Cable size={17} aria-hidden /><span>MCP 接入</span>
            </button>
            <button type="submit" className="hub-send" disabled={!inputValue.trim() || busy || uploading}
              aria-label="发送需求" title="发送需求">
              {busy || uploading ? <LoaderCircle className="animate-spin" size={21} /> : <ArrowUp size={23} strokeWidth={2.2} />}
            </button>
          </div>
          {hint && <p role="status" className="hub-hint">{hint}</p>}
        </form>

        {!started && <div className="hub-suggestions" aria-label="试试这些需求">
          {SUGGESTIONS.map(({ icon: Icon, label, query }) =>
            <button type="button" key={label} onClick={() => {
              setInputValue(query);
              setHint("");
              inputRef.current?.focus();
            }}>
              <Icon size={16} aria-hidden />{label}<ArrowUpRight className="suggest-arrow" size={14} aria-hidden />
            </button>
          )}
        </div>}
      </div>
      <McpDialog open={mcpOpen} onClose={() => setMcpOpen(false)} />
    </section>
  );
}
