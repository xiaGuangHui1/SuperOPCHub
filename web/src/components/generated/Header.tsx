import { CircleUserRound, Github } from "lucide-react";
import { Link, NavLink, useLocation } from "react-router-dom";

export function Header() {
  const { pathname } = useLocation();
  const account = ["/me", "/record", "/my-site", "/build", "/login", "/register"].includes(pathname);
  return (
    <header className="hub-top">
      <Link to="/" className="hub-logo" aria-label="SuperOPCHub 首页">
        <img width="38" height="38" src="/orbits.svg" alt="" />
        <span>SuperOPCHub</span>
      </Link>
      <nav className="hub-tabs" aria-label="主导航">
        <NavLink to="/" end>供需搜索</NavLink>
        <NavLink to="/certified">认证站点</NavLink>
        <NavLink to="/about">产品介绍</NavLink>
      </nav>
      <div className="hub-links">
        <a href="https://github.com/xiaGuangHui1/SuperOPCHub" target="_blank"
          rel="noopener noreferrer" aria-label="查看 GitHub 开源代码" className="hub-code">
          <Github size={20} aria-hidden /><span>GitHub</span>
        </a>
        <Link to="/me" className="hub-account" data-active={account}>
          <CircleUserRound size={18} aria-hidden />个人中心
        </Link>
      </div>
    </header>
  );
}
