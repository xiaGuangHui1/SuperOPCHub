import { Navigate, RouteObject } from "react-router-dom";
import { Layout } from "./layout";
import Home from "./pages/Home";
import MySite from "./pages/MySite";
import OPCDetail from "./pages/OPCDetail";
import Record from "./pages/Record";
import Build from "./pages/Build";
import Me from "./pages/Me";
import Certified from "./pages/Certified";
import Login from "./pages/Login";
import Register from "./pages/Register";
// 2026-12-10：Together（开源项目墙）页面保留在 pages/Together.tsx，但不再挂路由。
import PublicProfile from "./pages/PublicProfile";
import Optout from "./pages/Optout";
import IndexInfo from "./pages/IndexInfo";

// ⚠️ 2026-10-13 摘掉两条路由：/square（广场）、/discovery（发现）。
//    原因：那两页的内容是**硬编码的假数据**（广场 4 条假动态、发现写着"8520 人"，
//    而池子里实际只有 1 条）。假数据比没有这一页更糟 —— 见 `Home` 的说明。
//    页面文件保留在 src/pages/ 下（没删），想恢复把路由加回来即可。

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { path: "/", element: <Home /> },
      // ⚠️ 2026-12-10：/together（开源项目墙）不再挂路由 —— 底部 tab 已摘，
      //    开源地址改成右上角外链。页面文件保留在 pages/Together.tsx，想恢复就加回这一行。
      // { path: "/together", element: <Together /> },
      // 公开资料页 —— 徽章点进来的地方。**不显示底部导航**（showNav 里没它）
      { path: "/p/:id", element: <PublicProfile /> },
      { path: "/my-site", element: <MySite /> },
      { path: "/opc/:id", element: <OPCDetail /> },
      { path: "/record", element: <Record /> },
      { path: "/build", element: <Build /> },
      { path: "/me", element: <Me /> },
      { path: "/about", lazy: () => import("./pages/About") },
      { path: "/evolution.html", element: <Navigate to="/about#feedback" replace /> },
      { path: "/certified", element: <Certified /> },
      { path: "/login", element: <Login /> },
      { path: "/register", element: <Register /> },
      // 下架入口 + 收录说明（2026-12-17）：找人搜索引擎的合规标配
      { path: "/optout", element: <Optout /> },
      { path: "/index-info", element: <IndexInfo /> },
      { path: "*", element: <Home /> },
    ],
  },
];
