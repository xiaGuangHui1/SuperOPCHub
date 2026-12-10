/**
 * 验证引导 —— 「把这段代码挂到你网站页脚，然后回来点验证」。
 *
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

  return (
    <div className="space-y-5">
      {/* ① 挂代码 */}
      <div>
        <p className="text-sm font-semibold text-gray-800 mb-1.5">
          ① 把这段挂到你自己的站上
        </p>
        <p className="text-xs text-gray-500 mb-3">
          让你的 AI 帮你加就行 —— 就跟你说「把这行加进页脚（或关于页）」。
        </p>

        {/* ⭐ 预览 —— 光给代码，站主不知道自己挂的是什么。
            浅底 / 深底各看一遍（徽章用的是中性色 + 继承文字色，两边都自然）。
            ⚠️ dangerouslySetInnerHTML：snippet 是**后端自己拼的**（不是用户输入），
               而且下面做了一次形状检查，只渲染像 <a ...> 的片段。 */}
        {safeToPreview && (
          <div className="mb-3 space-y-1.5">
            <p className="text-[10px] text-gray-400">挂上去长这样：</p>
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
        <div className="relative">
          <pre className="bg-gray-900 text-gray-100 text-[11px] leading-relaxed rounded-lg p-3 pr-11 overflow-x-auto whitespace-pre-wrap break-all">
            {snippet}
          </pre>
          <button
            type="button"
            onClick={() => void copy()}
            aria-label="复制这段代码"
            className="absolute top-2 right-2 p-1.5 rounded-md bg-white/10 hover:bg-white/20 text-gray-200 transition-colors"
          >
            {copied ? <FaCheckCircle className="w-3.5 h-3.5 text-green-400" /> : <FaCopy className="w-3.5 h-3.5" />}
          </button>
        </div>
        {copied && <p className="text-[11px] text-green-600 mt-1">已复制</p>}
      </div>

      {/* ② 部署 */}
      <div>
        <p className="text-sm font-semibold text-gray-800 mb-1.5">② 部署</p>
        <p className="text-xs text-gray-500">跟你平时上线一样，重新部署一次。</p>
      </div>

      {/* ③ 验证 */}
      <div>
        <p className="text-sm font-semibold text-gray-800 mb-1.5">③ 回来点这里</p>
        <Button
          onClick={onVerify}
          disabled={busy}
          className="w-full bg-blue-500 hover:bg-blue-600 text-white gap-2"
        >
          {busy ? "正在抓你的网站……" : <><FaRedo className="w-3 h-3" /> 我加好了，验证一下</>}
        </Button>
        {error && (
          <p className="text-xs text-amber-600 mt-2 leading-relaxed">⚠️ {error}</p>
        )}
      </div>
    </div>
  );
}
