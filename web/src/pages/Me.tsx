/**
 * 个人中心 —— 「我」这条线的家。
 *
 * 未登录：账号卡片（登录 / 注册 → /login /register）
 * 已登录：账号资料卡（头像 = 已认证网站的 logo，多个从左往右排列）→
 *         我的认证（可能多个网站）→ 建站教程 → 认证墙入口
 */

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { FaArrowRight, FaCheckCircle, FaHammer, FaPlus } from "react-icons/fa";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { Button } from "@/components/ui/button";
import { authLogout, authMe, type AuthUser } from "@/lib/auth";
import { fetchMyRecords, type MyRecordItem } from "@/lib/api";
import type { MySiteRecord } from "@/lib/mySite";

/** 一条认证记录的站点 logo：优先验证时读到的 icon，没有就退回到域名下的 favicon.ico */
function siteLogo(rec: MySiteRecord): string {
  if (rec.logo) return rec.logo;
  try {
    const raw = rec.url.includes("://") ? rec.url : "https://" + rec.url;
    return new URL(raw).origin + "/favicon.ico";
  } catch {
    return "";
  }
}

function AccountCard({
  user,
  onUser,
  loading,
  logos,
}: {
  user: AuthUser | null;
  onUser: (u: AuthUser | null) => void;
  loading: boolean;
  logos: string[];
}) {
  const logout = async () => {
    await authLogout();
    onUser(null);
  };

  if (loading) return <p role="status">正在读取账号…</p>;
  if (!user) return (
    <section className="hub-pass text-center">
      <img className="mx-auto mb-6" width="54" height="54" src="/orbits.svg" alt="" />
      <h1 className="mb-3 text-3xl font-semibold">个人中心</h1>
      <p className="text-muted-foreground leading-7 text-sm mb-7">登录后可认证个人网站，管理公开资料。<br />还没有网站？从<Link to="/build" className="text-primary hover:underline">建站教程</Link>开始。</p>
      <Link to="/login" className="hub-cta">登录</Link>
      <Link className="hub-outline mt-3" to="/register">创建账号</Link>
    </section>
  );

  return (
    <div className="bg-card rounded-2xl shadow-sm border border-border p-6 mb-4">

        <div className="flex flex-col gap-2">
          {/* 头像 = 已认证网站的 logo（多个从左往右排列），放左上角 */}
          <div className="flex gap-1.5">
            {logos.length > 0 ? (
              logos.map((src, i) => (
                <img
                  key={i}
                  src={src}
                  alt=""
                  className="w-10 h-10 rounded-xl object-cover border border-border bg-secondary shadow-sm"
                  onError={(e) => {
                    e.currentTarget.style.display = "none";
                  }}
                />
              ))
            ) : (
              <div className="w-10 h-10 rounded-xl hub-avatar flex items-center justify-center text-white font-bold">
                {(user.email[0] || "U").toUpperCase()}
              </div>
            )}
          </div>
          <div className="min-w-0">
            {/* 邮箱这行：邮箱在左，退出登录在右，同一行齐平 */}
            <div className="flex items-center justify-between gap-3">
              <p className="text-sm font-semibold text-foreground truncate">{user.email}</p>
              <button
                type="button"
                onClick={() => void logout()}
                className="text-xs text-muted-foreground hover:text-secondary-foreground underline flex-shrink-0"
              >
                退出登录
              </button>
            </div>
            {user.uid && (
              <p className="text-xs text-muted-foreground mt-0.5">
                平台 ID：<span className="font-mono font-semibold text-foreground">{user.uid}</span>
              </p>
            )}
            {user.created_at && (
              <p className="text-xs text-muted-foreground mt-0.5">
                加入于 {user.created_at.replace("T", " ")}
              </p>
            )}
          </div>
        </div>
    </div>
  );
}

function CertificationCard({
  items,
  loading,
}: {
  items: MyRecordItem[] | null;
  loading: boolean;
}) {
  if (loading) return null;

  if (!items || !items.length) {
    return (
      <div className="bg-card rounded-2xl border border-border shadow-sm p-5 mb-4">
        <div className="flex items-center gap-2 mb-1.5">
          <span className="w-9 h-9 rounded-xl hub-avatar flex items-center justify-center text-white flex-shrink-0">
            <FaPlus className="w-3.5 h-3.5" />
          </span>
          <p className="text-sm font-semibold text-foreground">我的认证</p>
        </div>
        <p className="text-xs text-muted-foreground leading-relaxed mb-4">
          你还没有认证网站 —— 认证后，需要你的人就能搜到你。
        </p>
        <Link to="/record">
          <Button className="w-full gap-1.5 hub-cta text-sm">
            <FaPlus className="w-3 h-3 flex-shrink-0" />
            我要认证
          </Button>
        </Link>
      </div>
    );
  }

  return (
    <div className="bg-card rounded-2xl border border-border shadow-sm p-5 mb-4">
      <div className="flex items-center justify-between mb-3">
        <p className="text-sm font-semibold text-foreground">我的认证</p>
        <span className="text-xs text-muted-foreground">共 {items.length} 个网站</span>
      </div>
      <div className="space-y-2 mb-4">
        {items.map((it) => (
          <div key={it.record.id} className="flex items-center justify-between gap-2">
            <span className="text-xs text-foreground truncate">{it.record.name || it.record.url}</span>
            {it.record.verified ? (
              <span className="text-xs text-green-300 flex-shrink-0 inline-flex items-center gap-1">
                <FaCheckCircle className="w-2.5 h-2.5" />已通过
              </span>
            ) : (
              <span className="text-xs text-amber-300 flex-shrink-0">待验证</span>
            )}
          </div>
        ))}
      </div>
      <div className="flex gap-2">
        <Link to="/my-site" className="flex-1">
          <Button variant="outline" className="w-full text-sm">
            管理我的认证
          </Button>
        </Link>
        <Link to="/record" className="flex-1">
          <Button className="w-full gap-1.5 hub-cta text-sm">
            <FaPlus className="w-3 h-3 flex-shrink-0" /> 认证新网站
          </Button>
        </Link>
      </div>
    </div>
  );
}

export default function Me() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [items, setItems] = useState<MyRecordItem[] | null>(null);

  useEffect(() => {
    authMe()
      .then(setUser)
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!user) {
      setItems(null);
      return;
    }
    fetchMyRecords()
      .then(setItems)
      .catch(() => setItems([]));
  }, [user]);

  const logos = (items || [])
    .filter((it) => it.record.verified)
    .map((it) => siteLogo(it.record))
    .filter(Boolean);

  return (
    <>
      <PageMeta title="个人中心 - Super OPC Hub" description="账号 · 认证 · 建站教程" />
      <div className="hub-page pb-24">
        <Header />
        <main className="pt-20 px-4 sm:px-6">
          <div className="max-w-2xl mx-auto">
            {user && <h1 className="text-3xl font-semibold mb-6">个人中心</h1>}
            <AccountCard user={user} onUser={setUser} loading={loading} logos={logos} />

            {user && (
              <>
                <Link
                  to="/build"
                  className="block bg-card rounded-2xl shadow-sm border border-border p-5 mb-4 hover:border-indigo-400/30 transition-colors"
                >
                  <div className="flex items-center gap-3">
                    <span className="w-10 h-10 rounded-xl hub-avatar flex items-center justify-center text-white flex-shrink-0">
                      <FaHammer className="w-4 h-4" />
                    </span>
                    <div className="flex-1 min-w-0">
                      <p className="font-semibold text-foreground">还没有自己的网站？带你搭建一个</p>
                      <p className="text-xs text-muted-foreground">从域名、备案到上线，一步一步带你做出自己的网站</p>
                    </div>
                    <FaArrowRight className="w-3 h-3 text-muted-foreground flex-shrink-0" />
                  </div>
                </Link>

                <CertificationCard items={items} loading={items === null} />
              </>
            )}
          </div>
        </main>
      </div>
    </>
  );
}
