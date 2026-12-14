import { useState } from "react";
import { FaWeixin, FaTimes } from "react-icons/fa";

/**
 * 右下角「联系客服」悬浮按钮。
 * 点击弹出微信二维码，扫码添加。
 * 位置避开底部导航（h-16 = 64px），所以 bottom 用 6rem。
 */
export function ContactFab() {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label="联系客服"
        className="fixed right-4 bottom-24 z-[60] flex items-center gap-2 rounded-full bg-emerald-600 px-4 py-3 text-sm font-medium text-white shadow-lg shadow-emerald-600/30 transition hover:bg-emerald-700 active:scale-95"
      >
        <FaWeixin className="h-5 w-5" />
        <span>联系客服</span>
      </button>

      {open && (
        <div
          className="fixed inset-0 z-[70] flex items-center justify-center bg-black/50 p-4"
          onClick={() => setOpen(false)}
        >
          <div
            className="relative w-full max-w-sm rounded-2xl bg-white p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="关闭"
              className="absolute right-3 top-3 rounded-full p-1.5 text-gray-400 transition hover:bg-gray-100 hover:text-gray-600"
            >
              <FaTimes className="h-4 w-4" />
            </button>
            <h3 className="mb-1 text-center text-base font-semibold text-gray-900">
              联系客服
            </h3>
            <p className="mb-4 text-center text-xs text-gray-500">
              微信扫码添加，备注你的需求
            </p>
            <img
              src="/wechat-qr.png"
              alt="微信二维码"
              className="mx-auto max-h-[60vh] w-full max-w-[260px] rounded-xl border border-gray-100 object-contain"
            />
          </div>
        </div>
      )}
    </>
  );
}
