/**
 * 「给 Agent 用」——MCP 接入弹窗。
 *
 * 为什么网站要放这个：
 *   我们自己把它当「一个会找人的同行」，别的 agent 也得知道它在哪。
 *   不给入口，MCP 就只是我们后端的私房接口。
 *
 * 交互只做三件事：亮地址、给可复制的配置、说清边界（不报价、不承诺、不代联系）。
 */

import { useEffect, useState } from "react";
import { FaCopy, FaTimes, FaCheck } from "react-icons/fa";
import { MCP_CONFIG, MCP_TOOLS, MCP_URL } from "@/lib/mcp";

function CopyBtn({ text, label }: { text: string; label: string }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setDone(true);
      setTimeout(() => setDone(false), 1600);
    } catch {
      // 剪贴板被拒时退回选中
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      setDone(true);
      setTimeout(() => setDone(false), 1600);
    }
  };
  return (
    <button
      type="button"
      onClick={() => void copy()}
      className="shrink-0 inline-flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg border border-gray-200 text-gray-600 hover:border-blue-300 hover:text-blue-600 transition-colors"
    >
      {done ? <FaCheck className="w-3 h-3" /> : <FaCopy className="w-3 h-3" />}
      {done ? "已复制" : label}
    </button>
  );
}

export function McpDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[60] flex items-end sm:items-center justify-center bg-black/40 p-0 sm:p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="mcp-title"
    >
      <div
        className="w-full sm:max-w-lg bg-white rounded-t-2xl sm:rounded-2xl shadow-2xl p-5 sm:p-6 max-h-[90vh] overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 mb-1">
          <h3 id="mcp-title" className="text-lg font-bold text-gray-900">给 Agent 用</h3>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭"
            className="text-gray-400 hover:text-gray-600"
          >
            <FaTimes className="w-4 h-4" />
          </button>
        </div>
        <p className="text-sm text-gray-500 leading-relaxed mb-4">
          SuperOPCHub 是一个 MCP 服务。任何支持 MCP 的客户端（Claude Desktop、Cursor、其他 Agent）
          填上这个地址，就能直接让它去找人。
        </p>

        <div className="mb-4">
          <p className="text-xs font-semibold text-gray-500 mb-1.5">接口地址</p>
          <div className="flex items-center gap-2 bg-gray-50 border border-gray-200 rounded-lg px-3 py-2">
            <code className="text-xs text-gray-700 break-all flex-1">{MCP_URL}</code>
            <CopyBtn text={MCP_URL} label="复制" />
          </div>
        </div>

        <div className="mb-4">
          <div className="flex items-center justify-between mb-1.5">
            <p className="text-xs font-semibold text-gray-500">客户端配置</p>
            <CopyBtn text={MCP_CONFIG} label="复制配置" />
          </div>
          <pre className="text-[11px] leading-relaxed bg-gray-900 text-gray-100 rounded-lg p-3 overflow-x-auto">
{MCP_CONFIG}
          </pre>
        </div>

        <div className="mb-4">
          <p className="text-xs font-semibold text-gray-500 mb-1.5">三个工具</p>
          <ul className="space-y-1.5">
            {MCP_TOOLS.map((t) => (
              <li key={t.name} className="text-xs text-gray-600 leading-relaxed">
                <code className="text-gray-900 bg-gray-100 px-1 rounded">{t.name}</code>
                <span className="ml-1.5">{t.desc}</span>
              </li>
            ))}
          </ul>
        </div>

        <p className="text-[11px] text-gray-400 leading-relaxed border-t border-gray-100 pt-3">
          边界：只回答公开信息，只给事实和原文片段，不给匹配度分数；不报价、不承诺工期、不代联系。
        </p>
      </div>
    </div>
  );
}
