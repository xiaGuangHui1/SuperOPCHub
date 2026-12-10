/**
 * 搜索对话 —— 就是原来那个聊天框，只是 AI 能发"富消息"。
 *
 * ⚠️ 为什么是新建文件而不是改 ChatInterface：
 *    原版要保原样（`generated/ChatInterface.tsx` 原地不动），
 *    和当初建 `build/BuildChat.tsx` 是同一个做法。
 *
 * 分工（和原版 ChatInterface 一致）：
 *   - **需求卡**：AI 在对话里发来的一条消息（可改、可确认）
 *   - **结果**：不在对话里，通过 `onResults` 交给首页，渲染在**对话框下方**
 */

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { FaLink, FaPaperclip, FaPaperPlane, FaRobot, FaSpinner } from "react-icons/fa";
import { motion } from "framer-motion";
import { DemandCardView } from "./DemandCard";
import { McpDialog } from "@/components/mcp/McpDialog";
import {
  fetchDemandCard,
  searchLocal,
  uploadAttachment,
  searchMatchesAgentStream,
  type DemandCard,
  type MatchResponse,
} from "@/lib/search";

type Msg =
  | { id: string; role: "user" | "assistant"; kind: "text"; text: string }
  | { id: string; role: "assistant"; kind: "card"; card: DemandCard; confirmed: boolean }
  | { id: string; role: "assistant"; kind: "steps"; lines: string[] };

interface SearchChatProps {
  /** 搜索出结果时回调（交给首页渲染在对话框下方）；新一轮开始时回调 null 清旧结果 */
  onResults: (data: MatchResponse | null) => void;
}

let seq = 0;
const uid = () => `m${Date.now()}_${seq++}`;

const SUGGESTIONS = [
  "帮我找一个能接小程序外包的前端",
  "找一个懂财税、能长期合作的",
  "找一个能一起接单的后端",
];

export function SearchChat({ onResults }: SearchChatProps) {
  const [messages, setMessages] = useState<Msg[]>([]);
  const [inputValue, setInputValue] = useState("");
  const [busy, setBusy] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [hint, setHint] = useState("");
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
        setHint("剪贴板里没有链接 —— 直接按 Cmd+V 粘进来也可以");
      }
    } catch {
      setHint("浏览器不允许读剪贴板 —— 直接按 Cmd+V 粘进来即可");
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

  // 消息变高（需求卡）时要跟到底部，否则新内容在视野外
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, busy]);

  const errMsg = (e: unknown): Msg => ({
    id: uid(),
    role: "assistant",
    kind: "text",
    text: e instanceof Error ? `抱歉，${e.message}` : "抱歉，服务暂时不可用，请稍后再试。",
  });

  /** 用户发一句话 → AI 回一张需求卡 */
  const handleSend = async () => {
    const text = inputValue.trim();
    if (!text || busy) return;

    onResults(null); // 新一轮开始，先清掉上一次的结果
    push({ id: uid(), role: "user", kind: "text", text });
    setInputValue("");
    setBusy(true);
    try {
      const card = await fetchDemandCard(text);
      push({ id: uid(), role: "assistant", kind: "card", card, confirmed: false });
    } catch (e) {
      push(errMsg(e));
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
    if (busy) return;
    setMessages((prev) =>
      prev.map((m) => (m.id === msgId && m.kind === "card" ? { ...m, card, confirmed: true } : m)),
    );
    setBusy(true);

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

      let data: MatchResponse | null = null;
      if (q) {
        try {
          const local = await searchLocal(q, 8);
          appendStep(`[本地索引] 「${q}」→ ${local.candidates.length} 条（${local.note ? "无命中" : "命中"}）`);
          if (local.candidates.length > 0) data = local;
        } catch {
          appendStep("[本地索引] 不可用，跳过");
        }
      }

      // 本地不够 → 回落到全网搜索（会走外部额度，可能报「服务不可用」）
      if (!data) {
        appendStep("[全网搜索] 本地没凑够，去外部搜一次…");
        data = await searchMatchesAgentStream(card, appendStep);
        data.query = data.query || card.target;
      }
      onResults(data);
      push({
        id: uid(),
        role: "assistant",
        kind: "text",
        text:
          data.candidates.length > 0
            ? `找到了 ${data.candidates.length} 个人，在下面 👇`
            : "这次没找到符合的人 👇",
      });
    } catch (e) {
      push(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="w-full max-w-3xl mx-auto">
      <div className="bg-white rounded-2xl shadow-xl border border-gray-100 overflow-hidden">
        <div
          ref={scrollRef}
          className="h-[400px] sm:h-[500px] overflow-y-auto p-4 sm:p-6 space-y-3 sm:space-y-4"
        >
          {messages.length === 0 ? (
            <div className="h-full flex items-center justify-center text-gray-400">
              <div className="text-center space-y-3">
                <p className="text-[16px] sm:text-[18px]">搜人 —— 说一句话，或者粘一个网址</p>
                <div className="flex flex-wrap gap-2 justify-center max-w-2xl">
                  {SUGGESTIONS.map((s) => (
                    <div
                      key={s}
                      className="px-4 py-2.5 border-2 border-blue-200 rounded-xl text-blue-600 font-medium cursor-pointer hover:bg-blue-50 hover:border-blue-300 hover:shadow-md transition-all duration-200 text-center min-w-[140px] text-sm"
                      onClick={() => setInputValue(s)}
                    >
                      {s}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <>
              {messages.map((m) => {
                // ── 需求卡：占满整行，不套窄气泡 ──
                if (m.kind === "card") {
                  return (
                    <motion.div
                      key={m.id}
                      initial={{ opacity: 0, y: 20 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ duration: 0.3 }}
                      className="w-full"
                    >
                      <DemandCardView
                        card={m.card}
                        confirmed={m.confirmed}
                        busy={busy}
                        onChange={(c) => handleCardChange(m.id, c)}
                        onConfirm={(c) => void handleConfirm(m.id, c)}
                      />
                    </motion.div>
                  );
                }
                // ── 搜索进度：一步一行，实时追加（让用户看见工具在干活）──
                if (m.kind === "steps") {
                  return (
                    <motion.div
                      key={m.id}
                      initial={{ opacity: 0, y: 20 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ duration: 0.3 }}
                      className="w-full"
                    >
                      <div className="bg-gray-50 border border-gray-200 rounded-xl px-3 py-2.5 space-y-1">
                        <p className="text-[11px] font-semibold text-gray-500 flex items-center gap-1.5">
                          {busy && (
                            <span className="inline-block w-1.5 h-1.5 rounded-full bg-green-500 animate-pulse" />
                          )}
                          {busy ? "正在找…" : `搜索过程（${m.lines.length} 步）`}
                        </p>
                        {m.lines.length === 0 ? (
                          <p className="text-[11px] text-gray-400">准备中…</p>
                        ) : (
                          m.lines.map((line, i) => (
                            <p
                              key={i}
                              className="text-[11px] text-gray-600 leading-relaxed font-mono break-all"
                            >
                              {line}
                            </p>
                          ))
                        )}
                      </div>
                    </motion.div>
                  );
                }
                // ── 普通文字消息：和原版一模一样的气泡 ──
                return (
                  <motion.div
                    key={m.id}
                    initial={{ opacity: 0, y: 20 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.3 }}
                    className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}
                  >
                    <div
                      className={`max-w-[85%] sm:max-w-[80%] px-3 sm:px-4 py-2 sm:py-3 rounded-2xl ${
                        m.role === "user"
                          ? "bg-blue-500 text-white rounded-br-md"
                          : "bg-gray-100 text-gray-900 rounded-bl-md"
                      }`}
                    >
                      <p className="text-xs sm:text-sm leading-relaxed">{m.text}</p>
                    </div>
                  </motion.div>
                );
              })}

              {busy && (
                <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex justify-start">
                  <div className="bg-gray-100 px-4 py-3 rounded-2xl rounded-bl-md">
                    <div className="flex gap-1">
                      <div className="w-2 h-2 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
                      <div className="w-2 h-2 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
                      <div className="w-2 h-2 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
                    </div>
                  </div>
                </motion.div>
              )}
            </>
          )}
        </div>

        <div className="border-t border-gray-100 p-3 sm:p-4 bg-gray-50">
          <div className="flex flex-col gap-2 sm:flex-row sm:flex-nowrap sm:items-end sm:gap-3">
            <input
              ref={fileRef}
              type="file"
              accept=".txt,.md,.csv,.json,.pdf,.doc,.docx,.png,.jpg,.jpeg"
              className="hidden"
              onChange={(e) => void handleFile(e)}
            />

            {/* 手机第一行：输入框 + 发送（小飞机在输入框右边） */}
            <div className="flex w-full items-end gap-2 sm:contents">
              <textarea
                ref={inputRef}
                rows={1}
                value={inputValue}
                onChange={(e) => setInputValue(e.target.value)}
                onKeyDown={(e) => {
                  // Enter 发送，Shift+Enter 换行 —— 多行输入必须区分这两个
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void handleSend();
                  }
                }}
                disabled={busy}
                placeholder="搜人：说一句话，或者直接粘一个网址……"
                className="w-full min-w-0 flex-1 h-11 max-h-11 sm:h-12 sm:max-h-12 sm:order-3 resize-none leading-relaxed px-3 sm:px-4 py-2 sm:py-3 text-sm sm:text-base border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent disabled:opacity-60 overflow-y-auto"
              />
              <Button
                onClick={() => void handleSend()}
                disabled={!inputValue.trim() || busy}
                className="shrink-0 h-11 w-12 px-0 sm:h-12 sm:w-auto sm:px-6 py-2 sm:py-3 sm:order-4 bg-blue-500 hover:bg-blue-600 text-white rounded-xl transition-all duration-200 hover:scale-105 disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:scale-100"
              >
                <FaPaperPlane className="w-4 h-4" />
              </Button>
            </div>

            {/* 手机第二行：附件 / 链接 / MCP */}
            <div className="flex items-center gap-2 sm:contents">
              <button
                type="button"
                onClick={() => fileRef.current?.click()}
                disabled={busy || uploading}
                title="上传需求文档（txt / md / pdf）"
                className="shrink-0 w-10 h-10 sm:w-11 sm:h-11 sm:order-1 rounded-xl border border-gray-200 bg-white text-gray-500 hover:text-blue-500 hover:border-blue-300 flex items-center justify-center transition-colors disabled:opacity-50"
              >
                {uploading ? <FaSpinner className="w-4 h-4 animate-spin" /> : <FaPaperclip className="w-4 h-4" />}
              </button>
              <button
                type="button"
                onClick={() => void handlePasteLink()}
                disabled={busy}
                title="插入剪贴板里的网址"
                className="shrink-0 w-10 h-10 sm:w-11 sm:h-11 sm:order-2 rounded-xl border border-gray-200 bg-white text-gray-500 hover:text-blue-500 hover:border-blue-300 flex items-center justify-center transition-colors disabled:opacity-50"
              >
                <FaLink className="w-4 h-4" />
              </button>
              {/* 2026-12-10：MCP 入口放在小飞机右边 —— 搜人的地方，顺手就能交给 agent。 */}
              <button
                type="button"
                onClick={() => setMcpOpen(true)}
                aria-label="给 Agent 用（MCP）"
                title="给 Agent 用"
                className="shrink-0 w-10 h-10 sm:w-11 sm:h-11 sm:order-5 rounded-xl border border-gray-200 bg-white text-gray-500 hover:text-blue-500 hover:border-blue-300 flex items-center justify-center transition-colors"
              >
                <FaRobot className="w-4 h-4" />
              </button>
            </div>
          </div>
          {hint && <p className="mt-2 text-[11px] text-gray-500">{hint}</p>}
        </div>
      </div>
      <McpDialog open={mcpOpen} onClose={() => setMcpOpen(false)} />
    </div>
  );
}
