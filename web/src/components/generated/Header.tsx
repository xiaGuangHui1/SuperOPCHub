import { Link } from "react-router-dom";
import { FaGithub } from "react-icons/fa";

export function Header() {
  return (
    <header className="fixed top-0 left-0 right-0 z-50 bg-white/80 backdrop-blur-md border-b border-gray-100">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 h-14 sm:h-16 flex items-center justify-between">
        <Link to="/" className="flex items-center gap-2 sm:gap-4">
          {/* ⚠️ 2026-10-19：原来是个 `bg-gradient-to-br from-blue-500` 的方块 +
              `<span>OPC</span>` 文字。换成品牌图（`public/logo.png`）——
              图本身就是蓝底白字标，所以外框不再要 `bg-*`：
              两个蓝叠在一起会有色差，还会把图压扁。 */}
          <img
            src="/logo.png"
            srcSet="/logo.png 1x, /logo@2x.png 2x"
            alt="Super OPC Hub"
            className="w-8 h-8 sm:w-10 sm:h-10 rounded-lg sm:rounded-xl shadow-lg flex-shrink-0 object-cover"
          />
          <h1 className="text-lg sm:text-2xl font-bold text-gray-900">Super OPC Hub</h1>
        </Link>
        <div className="flex items-center gap-3">
          {/* 2026-12-10：底部「开源」tab 摘掉后，开源地址收到右上角一个外链。
              指向公开仓库（AGPL），新标签打开，不打断正在找人的甲方。 */}
          <a
            href="https://github.com/xiaGuangHui1/SuperOPCHub"
            target="_blank"
            rel="noopener noreferrer"
            aria-label="开源代码（GitHub）"
            className="flex items-center gap-2 text-sm sm:text-base text-gray-500 hover:text-gray-900 transition-colors"
          >
            <FaGithub className="w-5 h-5 sm:w-6 sm:h-6" />
            <span className="hidden sm:inline">开源</span>
          </a>
          {/* ⚠️ 2026-10-15 摘掉右上角的「网站备案」链接。
              那个入口是**模拟备案**的遗留 —— 课程现在直接带学员走**真实备案**，
              模拟备案没有用途了。登记入口统一收在底部 tab「我的站」，
              不再在 Header 里放第二个叫法。 */}
        </div>
      </div>
    </header>
  );
}
