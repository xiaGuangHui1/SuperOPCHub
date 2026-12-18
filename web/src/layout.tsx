import { BadgeCheck, BookOpen, CircleUserRound, Search } from "lucide-react";
import { Outlet, Link, useLocation } from "react-router-dom";
import { MotionConfig } from "framer-motion";
import { useEffect } from "react";
import { ContactFab } from "./components/ContactFab";

const tabs = [
  { path: "/", label: "供需搜索", Icon: Search },
  { path: "/certified", label: "认证站点", Icon: BadgeCheck },
  { path: "/about", label: "产品介绍", Icon: BookOpen },
  { path: "/me", label: "个人中心", Icon: CircleUserRound },
];

export function Layout() {
  const { pathname, hash } = useLocation();
  const showTabs = ["/", "/record", "/certified", "/about", "/my-site", "/me", "/build"].includes(pathname);
  useEffect(() => {
    const target = hash ? document.getElementById(hash.slice(1)) : null;
    if (target) target.scrollIntoView({ block: "start" });
    else window.scrollTo(0, 0);
  }, [pathname, hash]);

  return (
    <MotionConfig reducedMotion="user">
      <div className={showTabs ? "hub-shell with-tabs" : "hub-shell"}>
        <div className="hub-content"><Outlet /></div>
        <footer className="hub-footer">
          <a href="https://beian.miit.gov.cn/" target="_blank" rel="noopener noreferrer">沪ICP备2026067394号</a>
          <div>
            <Link to="/index-info">收录说明</Link>
            <Link to="/optout">申请下架</Link>
            {!showTabs && <Link to="/about" className="hub-about-mobile">产品介绍</Link>}
          </div>
          <ContactFab />
        </footer>
        {showTabs && (
          <nav className="hub-mobile" aria-label="移动导航">
            {tabs.map(({ path, label, Icon }) => {
              const active = pathname === path || (path === "/me" && ["/my-site", "/build", "/record"].includes(pathname));
              return <Link key={path} to={path} aria-current={active ? "page" : undefined}>
                <Icon size={20} aria-hidden />{label}
              </Link>;
            })}
          </nav>
        )}
      </div>
    </MotionConfig>
  );
}
