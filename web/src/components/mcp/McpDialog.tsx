/**
 * 「给 Agent 用」——MCP 接入弹窗。
 *
 * 为什么网站要放这个：
 *   我们自己把它当「一个会找人的同行」，别的 agent 也得知道它在哪。
 *   不给入口，MCP 就只是我们后端的私房接口。
 *
 * 交互只做三件事：亮地址、给可复制的配置、说清边界（不报价、不承诺、不代联系）。
 */

import { useState } from "react";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { FaCopy, FaCheck } from "react-icons/fa";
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
      className="shrink-0 inline-flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg border border-border text-secondary-foreground hover:border-indigo-400/30 hover:text-primary transition-colors"
    >
      {done ? <FaCheck className="w-3 h-3" /> : <FaCopy className="w-3 h-3" />}
      {done ? "已复制" : label}
    </button>
  );
}

export function McpDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onOpenChange={next => { if (!next) onClose(); }}>
      <DialogContent className="max-h-[88svh] overflow-y-auto w-[min(92vw,540px)] rounded-2xl sm:rounded-2xl bg-card block">
        <DialogTitle className="mb-2">MCP 接入</DialogTitle>
        <DialogDescription className="mb-5 leading-relaxed">
          在支持远程 MCP 的客户端添加下方地址，让你的 AI 助手通过 SuperOPCHub 查找合作伙伴。
        </DialogDescription>

        <div className="mb-4">
          <p className="text-xs font-semibold text-muted-foreground mb-1.5">接口地址</p>
          <div className="flex items-center gap-2 bg-secondary border border-border rounded-lg px-3 py-2">
            <code className="text-xs text-foreground break-all flex-1">{MCP_URL}</code>
            <CopyBtn text={MCP_URL} label="复制" />
          </div>
        </div>

        <div className="mb-4">
          <div className="flex items-center justify-between mb-1.5">
            <p className="text-xs font-semibold text-muted-foreground">客户端配置</p>
            <CopyBtn text={MCP_CONFIG} label="复制配置" />
          </div>
          <pre className="text-xs leading-relaxed bg-background text-foreground rounded-lg p-3 overflow-x-auto whitespace-pre-wrap break-all">
{MCP_CONFIG}
          </pre>
        </div>

        <div className="mb-4">
          <p className="text-xs font-semibold text-muted-foreground mb-1.5">三个工具</p>
          <ul className="space-y-1.5">
            {MCP_TOOLS.map((t) => (
              <li key={t.name} className="text-xs text-secondary-foreground leading-relaxed">
                <code className="text-foreground bg-secondary px-1 rounded">{t.name}</code>
                <span className="ml-1.5">{t.desc}</span>
              </li>
            ))}
          </ul>
        </div>

        <p className="text-xs text-muted-foreground leading-relaxed border-t border-border pt-3">
          工具只返回公开信息和原文片段。报价、工期和联系事宜由双方自行沟通。
        </p>
      </DialogContent>
    </Dialog>
  );
}
