import { Outlet, useLocation } from "react-router-dom";
import { Link } from "react-router-dom";
import { FaHome, FaCode, FaLink } from "react-icons/fa";

export function Layout() {
  const location = useLocation();
  // ⚠️ 2026-10-13：摘掉 /square（广场）和 /discovery（发现）——
  //    那两页是硬编码假数据（"8520 人"，池子里实际 1 条）。
  // ⚠️ 2026-10-15：/profile（「我的」个人中心）换成 /my-site。
  //    个人中心要登录、资料还不进搜索池，是个空壳页 —— 同一个判据。
  // ⚠️ 2026-10-15：加 /together（同行）。它和首页是**两个平行入口**，不是上下游：
  //    首页 = 我有问题，找人解决（一次性、查询）
  //    同行 = 我在做事，找人一起（持续、公开）
  // ⚠️ 2026-10-15：摘掉「建站」tab —— 建站改成从「我的」里进。
  //    理由：底部只留**三个产品的真实动作**（找人 / 一起做事 / 我），
  //    而「建站」和「登记」本来就是一条线上的两步：
  //        没站 → 建站   有站 → 登记
  //    ——两步都属于「我的」，不该各占一个位置。
  //    ⚠️ 因此 /build 不在 showNav 里，Build 页自己要给返回入口。
  // ⚠️ 2026-10-17：底部「登记」tab 直接指向 `/record`（登记表单）——
  //    之前指向 `/my-site`（登记状态页），要点两次才到表单。
  //    `/my-site` 现在从 `/record` 页里的「已登记过？」链进去。
  const showNav = ["/", "/together", "/my-site", "/record"].includes(location.pathname);

  const isActive = (path: string) => {
    return location.pathname === path;
  };

  return (
    <div className="flex flex-col min-h-screen">
      <main className="flex-1">
        <Outlet />
      </main>
      {showNav && (
        <nav className="fixed bottom-0 left-0 right-0 bg-white border-t border-gray-200 z-50 safe-area-bottom">
          <div className="max-w-7xl mx-auto flex items-center justify-around h-16">
            <Link
              to="/"
              className={`flex flex-col items-center justify-center w-full h-full space-y-1 ${
                isActive("/") ? "text-blue-500" : "text-gray-500"
              }`}
            >
              <FaHome className="w-6 h-6" />
              <span className="text-xs font-medium">首页</span>
            </Link>

            <Link
              to="/together"
              className={`flex flex-col items-center justify-center w-full h-full space-y-1 ${
                isActive("/together") ? "text-blue-500" : "text-gray-500"
              }`}
            >
              <FaCode className="w-6 h-6" />
              <span className="text-xs font-medium">开源</span>
            </Link>

            <Link
              to="/record"
              className={`flex flex-col items-center justify-center w-full h-full space-y-1 ${
                isActive("/record") || isActive("/my-site") ? "text-blue-500" : "text-gray-500"
              }`}
            >
              <FaLink className="w-6 h-6" />
              <span className="text-xs font-medium">友链</span>
            </Link>
          </div>
        </nav>
      )}
    </div>
  );
}
