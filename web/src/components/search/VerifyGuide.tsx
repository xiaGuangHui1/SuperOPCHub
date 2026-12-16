/**
 * 验证引导 —— 「把这段代码加到你的网站，然后回来点验证」。
 * 登记表单和「我的站」两处都用它，所以单独抽出来。
 *
 * ⭐ 那段代码既是【验证标记】，也是【徽章】—— 对外可见，而且带外链。
 *    所以它一个动作就解决了：可信 / 防冒名 / 加权 / 撤下（删掉代码 = 自动下线）。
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

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(snippet);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // 剪贴板被拒（权限/非 https）—— 让他手动选，别假装复制成功了
      setCopied(false);
    }
  };

  // 不会改代码的用户：一键复制一段「指挥 AI」的话（含代码作用说明）
  const promptText =
    `请帮我在这个网站上做一个改动，并重新部署上线：\n` +
    `把下面这段「SuperOPCHub 登记徽章」代码，加到网站每一页的页脚最下面。\n\n` +
    `这段代码有两个作用：\n` +
    `1. 在网站页脚显示一个「已在 SuperOPCHub 登记」的小徽章；\n` +
    `2. 给网站带来一条外链，做 SEO 加权。\n\n` +
    `代码（原样粘贴，不要改）：\n${snippet}`;

  const copyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(promptText);
      setCopiedPrompt(true);
      setTimeout(() => setCopiedPrompt(false), 2000);
    } catch {
      setCopiedPrompt(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* ① 复制代码，加到网站 */}
      <div>
        <p className="text-sm font-semibold text-gray-800 mb-1.5">
          ① 把这段代码加到你的网站上
        </p>
        <p className="text-xs text-gray-500 leading-relaxed mb-3">
          贴到<strong className="text-gray-700">网站每一页的页脚</strong>最下面（或「关于」页）就行。
          这段代码同时也是一个「已在 SuperOPCHub 登记」的小徽章。
        </p>

        {/* ⭐ 预览 —— 光给代码，站主不知道自己挂的是什么。
            浅底 / 深底各看一遍（徽章用的是中性色 + 继承文字色，两边都自然）。
            ⚠️ dangerouslySetInnerHTML：snippet 是**后端自己拼的**（不是用户输入），
               而且下面做了一次形状检查，只渲染像 <a ...> 的片段。 */}
        {safeToPreview && (
          <div className="mb-3 space-y-1.5">
            <p className="text-[10px] text-gray-400">加上去长这样：</p>
            <div
              className="rounded-lg bg-white border border-gray-100 px-3 py-2.5"
              dangerouslySetInnerHTML={{ __html: snippet }}
            />
            <div
              className="rounded-lg bg-slate-900 px-3 py-2.5 text-slate-200"
              dangerouslySetInnerHTML={{ __html: snippet }}
            />
            <p className="text-[10px] text-gray-400">
              上：浅色站 / 下：深色站 —— 同一段代码，会自动跟着变
            </p>
          </div>
        )}

        {/* 代码 */}
        <pre className="bg-gray-900 text-gray-100 text-[11px] leading-relaxed rounded-lg p-3 overflow-x-auto whitespace-pre-wrap break-all">
          {snippet}
        </pre>
        <div className="flex flex-wrap items-center gap-2 mt-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => void copy()}
            className="gap-1.5 h-8 text-xs px-3"
          >
            {copied ? (
              <FaCheckCircle className="w-3.5 h-3.5 text-green-500" />
            ) : (
              <FaCopy className="w-3.5 h-3.5" />
            )}
            {copied ? "已复制" : "复制代码"}
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => void copyPrompt()}
            className="gap-1.5 h-8 text-xs px-3"
          >
            {copiedPrompt ? (
              <FaCheckCircle className="w-3.5 h-3.5 text-green-500" />
            ) : (
              <FaCopy className="w-3.5 h-3.5" />
            )}
            {copiedPrompt ? "已复制" : "复制给 AI 的话"}
          </Button>
        </div>
        <p className="text-[11px] text-gray-400 mt-1.5 leading-relaxed">
          不会改代码？点「复制给 AI 的话」，发给你搭建和部署网站的 AI 工具，它直接帮你加好。
        </p>
        <details className="mt-2">
          <summary className="text-[11px] text-gray-400 cursor-pointer select-none">
            看看「复制给 AI 的话」里写了什么
          </summary>
          <pre className="mt-1.5 bg-gray-50 border border-gray-100 rounded-lg p-2.5 text-[11px] text-gray-500 whitespace-pre-wrap break-all leading-relaxed">
            {promptText}
          </pre>
        </details>
      </div>

      {/* ② 上线 */}
      <div>
        <p className="text-sm font-semibold text-gray-800 mb-1.5">② 保存，等网站更新</p>
        <p className="text-xs text-gray-500 leading-relaxed">
          改完保存就好：用 Vercel / GitHub Pages 的一般 1~2 分钟自动生效；
          自己服务器的，按平时的方式重新部署一次。
        </p>
      </div>

      {/* ③ 验证 */}
      <div>
        <p className="text-sm font-semibold text-gray-800 mb-1.5">③ 回来点「验证」</p>
        <Button
          onClick={onVerify}
          disabled={busy}
          className="w-full bg-blue-500 hover:bg-blue-600 text-white gap-2"
        >
          {busy ? "正在检查你的网站……" : <><FaRedo className="w-3 h-3" /> 我加好了，验证一下</>}
        </Button>
        {error && (
          <p className="text-xs text-amber-600 mt-2 leading-relaxed">⚠️ {error}</p>
        )}
      </div>
    </div>
  );
}
