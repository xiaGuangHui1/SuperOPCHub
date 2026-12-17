/**
 * 验证引导 —— 「复制一段提示词给你的 AI，让它把徽章代码加到网站；然后回来点验证」。
 * 登记表单和「我的站」两处都用它，所以单独抽出来。
 *
 * ⭐ 那段代码既是【验证标记】，也是【徽章】—— 对外可见，而且带外链。
 *    所以它一个动作就解决了：可信 / 防冒名 / 加权 / 撤下（删掉代码 = 自动下线）。
 *
 * 排版按「完全不懂代码的小白」来：
 *   ① 复制一段提示词 → 发给自己搭站 / 部署网站的 AI 工具（提示词里写清楚了要改什么、代码有什么用）
 *   ② 等网站更新
 *   ③ 回来点验证
 * 会改代码的人：折叠在最后，自己展开看代码 / 复制代码。
 */

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { FaCheckCircle, FaCopy, FaRedo } from "react-icons/fa";

interface VerifyGuideProps {
  snippet: string;
  busy: boolean;
  error: string;
  onVerify: () => void;
}

export function VerifyGuide({ snippet, busy, error, onVerify }: VerifyGuideProps) {
  const [copied, setCopied] = useState(false);
  const [copiedPrompt, setCopiedPrompt] = useState(false);

  // ⚠️ 预览前先做个形状检查 —— snippet 是后端拼的，但过了一遍网络，
  //    只渲染看起来是 <a ...> 的片段（不是就没有预览，宁可不显示）。
  const safeToPreview = snippet.trimStart().startsWith("<a ") && !snippet.includes("<script");

  const promptText =
    `请帮我在这个网站上做一个改动，并重新部署上线：\n` +
    `把下面这段「SuperOPCHub 认证徽章」代码，加到网站每一页的页脚最下面。\n\n` +
    `这段代码有两个作用：\n` +
    `1. 在网站页脚显示一个「已通过SuperOPCHub 认证」的小徽章；\n` +
    `2. 给网站带来一条外链，做 SEO 加权。\n\n` +
    `代码（原样粘贴，不要改）：\n${snippet}`;

  const copyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(promptText);
      setCopiedPrompt(true);
      setTimeout(() => setCopiedPrompt(false), 2500);
    } catch {
      setCopiedPrompt(false);
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(snippet);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* ① 复制提示词，发给 AI */}
      <div>
        <p className="text-sm font-semibold text-foreground mb-1.5">
          1、复制下面这段提示词，发给你搭建和部署网站的 AI 工具
        </p>
        <p className="text-xs text-muted-foreground leading-relaxed mb-2">
          这段代码的作用：
          <br />
          ① 在网站页脚显示一个「已通过SuperOPCHub 认证」的小徽章；
          <br />
          ② 给网站带来一条外链，做 SEO 加权。
        </p>

        {/* 提示词全文（直接看得见） */}
        <div className="rounded-lg border border-indigo-400/30 bg-accent/40 p-3 mb-2">
          <pre className="text-xs text-secondary-foreground whitespace-pre-wrap break-all leading-relaxed max-h-52 overflow-y-auto">
            {promptText}
          </pre>
        </div>

        <Button
          type="button"
          onClick={() => void copyPrompt()}
          className="w-full h-10 hub-cta gap-2"
        >
          {copiedPrompt ? (
            <><FaCheckCircle className="w-4 h-4" /> 已复制，去发给你的 AI 工具</>
          ) : (
            <><FaCopy className="w-4 h-4" /> 复制这段提示词，发给 AI 工具</>
          )}
        </Button>
      </div>

      {/* ② 等网站更新 + 回来验证 */}
      <div>
        <p className="text-sm font-semibold text-foreground mb-1.5">2、等 AI 帮你改好、网站更新，回来点「验证」</p>
        <p className="text-xs text-muted-foreground leading-relaxed mb-3">
          一般 1~2 分钟生效：用 Vercel / GitHub Pages 的会自动更新；自己服务器的，按平时的方式重新部署一次。
        </p>
        <Button
          onClick={onVerify}
          disabled={busy}
          className="w-full hub-cta gap-2"
        >
          {busy ? "正在检查你的网站……" : <><FaRedo className="w-3 h-3" /> 我加好了，验证一下</>}
        </Button>
        {error && (
          <p className="text-xs text-amber-300 mt-2 leading-relaxed">⚠️ {error}</p>
        )}
      </div>

      {/* 会改代码的人：自己展开 */}
      <details>
        <summary className="text-xs text-muted-foreground cursor-pointer select-none">
          自己会改代码？展开看代码和预览
        </summary>
        <div className="mt-3 space-y-3">
          {safeToPreview && (
            <div className="space-y-1.5">
              <p className="text-xs text-muted-foreground">加上去长这样：</p>
              <div
                className="rounded-lg bg-card border border-border px-3 py-2.5"
                dangerouslySetInnerHTML={{ __html: snippet }}
              />
              <div
                className="rounded-lg bg-slate-900 px-3 py-2.5 text-slate-200"
                dangerouslySetInnerHTML={{ __html: snippet }}
              />
              <p className="text-xs text-muted-foreground">
                上：浅色站 / 下：深色站 —— 同一段代码，会自动跟着变
              </p>
            </div>
          )}
          <pre className="bg-background text-foreground text-xs leading-relaxed rounded-lg p-3 overflow-x-auto whitespace-pre-wrap break-all">
            {snippet}
          </pre>
          <Button
            type="button"
            variant="outline"
            onClick={() => void copy()}
            className="gap-1.5 h-8 text-xs px-3"
          >
            {copied ? (
              <FaCheckCircle className="w-3.5 h-3.5 text-green-300" />
            ) : (
              <FaCopy className="w-3.5 h-3.5" />
            )}
            {copied ? "已复制" : "只复制代码"}
          </Button>
        </div>
      </details>
    </div>
  );
}
