import { useState } from "react";
import { FaWeixin, FaTimes } from "react-icons/fa";

/**
 * 右下角「联系客服」：按钮 + 上方小浮层，不走全屏遮罩。
 */
export function ContactFab() {
  const [open, setOpen] = useState(false);

  return (
    <div className="fixed right-4 bottom-24 z-[60] flex flex-col items-end gap-3">
      {open && (
        <div className="w-[260px] rounded-2xl border border-gray-200 bg-white p-3 shadow-xl">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-sm font-semibold text-gray-900">联系客服</span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="关闭"
              className="rounded-full p-1 text-gray-400 transition hover:bg-gray-100 hover:text-gray-600"
            >
              <FaTimes className="h-3.5 w-3.5" />
            </button>
          </div>
          <img
            src="/wechat-qr.png"
            alt="微信二维码"
            className="mx-auto max-h-[320px] w-full rounded-lg object-contain"
          />
          <p className="mt-2 text-center text-[11px] leading-snug text-gray-500">
            微信扫码添加，备注你的需求
          </p>
        </div>
      )}

      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label="联系客服"
        className="flex items-center gap-2 rounded-full bg-emerald-600 px-4 py-3 text-sm font-medium text-white shadow-lg shadow-emerald-600/30 transition hover:bg-emerald-700 active:scale-95"
      >
        <FaWeixin className="h-5 w-5" />
        <span>联系客服</span>
      </button>
    </div>
  );
}
