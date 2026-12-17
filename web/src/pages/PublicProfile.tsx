/**
 * 公开资料页 —— 徽章点进来的地方（`/p/<id>`）。
 *
 * ⚠️ 这是【公开页】，不是 app 内页：
 *    · **不显示底部导航**（`layout.tsx` 的 showNav 里没有 `/p/…`）
 *    · 不用登录
 *    · 数据里**没有 `verify_token`** —— 后端 `public_profile()` 那层就挡掉了
 *
 * ⭐ 它同时是**获客入口**：
 *    访客是「从某个人的站上点徽章过来的」，看完这一页的最自然反应是
 *    「我也想被找到」——所以底部留了登记入口。
 *    （和 guanghuixia.com 那条判据同源：访客看完，想不想也做一个？）
 */

import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { FaCheckCircle, FaExternalLinkAlt, FaArrowRight, FaClock, FaArrowLeft } from "react-icons/fa";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { Button } from "@/components/ui/button";
import { fetchPublicProfile } from "@/lib/api";
import { getToken } from "@/lib/auth";
import { hostOf } from "@/components/search/ResultCards";
import type { PublicProfile as PublicProfileType } from "@/lib/mySite";

function Shell({ children }: { children: React.ReactNode }) {
  const navigate = useNavigate();
  // 返回 —— 左上角（卡片外面、主体之前、靠左），和 /record、/my-site、/build 的返回同一位置。
  // 从网站墙 / 别人站上的徽章点进来，navigate(-1) 正好回到来的地方；
  // 直接打开（没有上一页）时退回首页，别让按钮点了没反应。
  const handleBack = () => {
    if (window.history.length > 1) navigate(-1);
    else navigate("/");
  };
  return (
    <>
      <div className="hub-page pb-16">
        <Header />
        <main className="pt-20 px-4 sm:px-6">
          <div className="max-w-2xl mx-auto">
            <div className="mb-3">
              <button
                type="button"
                onClick={handleBack}
                className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-primary transition-colors"
              >
                <FaArrowLeft className="w-2.5 h-2.5" />
                返回
              </button>
            </div>
            {children}
          </div>
        </main>
      </div>
    </>
  );
}

/** 复制按钮 —— 中国用户不一定有邮件客户端，点了能复制最实在 */
function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        } catch {
          /* 剪贴板被拒 —— 不假装成功 */
        }
      }}
      className="text-xs text-primary hover:text-primary border border-indigo-400/30 rounded px-1.5 py-0.5 flex-shrink-0 transition-colors"
    >
      {copied ? "已复制" : "复制"}
    </button>
  );
}

/** 底部那个「我也想被找到」—— 公开页的获客口 */
function JoinCta() {
  // 没登录 → 去登录页；已登录 → 直接去认证
  const to = getToken() ? "/record" : "/login";
  return (
    <div className="mt-6 bg-card rounded-2xl border border-border shadow-lg p-5 text-center">
      <p className="text-sm text-secondary-foreground mb-3">
        这是 <strong className="text-foreground">SuperOPCHub</strong> 上的资料页 ——
        <br />
        一个让「需要你的人」搜到你的地方。
      </p>
      <Link to={to}>
        <Button variant="outline" className="gap-2 border-indigo-400/30 text-primary hover:bg-accent">
          我也想被找到 <FaArrowRight className="w-3 h-3" />
        </Button>
      </Link>
    </div>
  );
}

export default function PublicProfile() {
  const { id = "" } = useParams();
  const [p, setP] = useState<PublicProfileType | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!id) {
      setError("地址不对");
      setLoading(false);
      return;
    }
    fetchPublicProfile(id)
      .then(setP)
      .catch((e) => setError(e instanceof Error ? e.message : "读不到这一页"))
      .finally(() => setLoading(false));
  }, [id]);

  if (loading) {
    return (
      <Shell>
        <p className="text-center text-sm text-muted-foreground py-16">正在读…</p>
      </Shell>
    );
  }

  if (error || !p) {
    return (
      <Shell>
        <PageMeta title="找不到这个人 - Super OPC Hub" description="资料页" />
        <div className="bg-card rounded-2xl shadow-lg border border-border p-8 text-center">
          <p className="font-semibold text-foreground mb-1.5">找不到这一页</p>
          <p className="text-sm text-muted-foreground">{error || "没有这个人"}</p>
        </div>
        <JoinCta />
      </Shell>
    );
  }

  const title = p.name || hostOf(p.url);

  return (
    <Shell>
      <PageMeta
        title={`${title} - Super OPC Hub`}
        description={p.looking_for || "个人资料页"}
      />

      <div className="bg-card rounded-2xl shadow-sm border border-border p-6 sm:p-8">
        {/* 头：名字 + 验证标记 */}
        <div className="flex items-start justify-between gap-3 mb-2">
          <h1 className="font-bold text-foreground text-xl sm:text-2xl leading-snug min-w-0">
            {title}
          </h1>
          {p.verified ? (
            <span className="flex items-center gap-1 text-xs text-green-300 flex-shrink-0 mt-1.5">
              <FaCheckCircle className="w-3 h-3" />
              已验证
            </span>
          ) : (
            <span className="flex items-center gap-1 text-xs text-amber-300 flex-shrink-0 mt-1.5">
              <FaClock className="w-3 h-3" />
              自述
            </span>
          )}
        </div>

        {p.url && (
          <a
            href={p.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 text-sm text-primary hover:underline mb-6 break-all"
          >
            {hostOf(p.url)}
            <FaExternalLinkAlt className="w-2.5 h-2.5 flex-shrink-0" />
          </a>
        )}

        {/* 他自己写的那句 —— 这一页最有价值的东西 */}
        {p.looking_for ? (
          <div className="bg-secondary rounded-xl p-4 mb-4">
            <p className="text-xs font-semibold text-muted-foreground mb-1.5">
              他希望别人为了什么找到他
            </p>
            <p className="text-sm sm:text-base text-foreground leading-relaxed">
              「{p.looking_for}」
            </p>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground mb-4">（他还没写「希望别人为了什么找到他」）</p>
        )}

        {/* ⭐ 联系他 —— 这一页最该被看见的东西。
            ⚠️ 邮箱是从他【自己的站上】读的，不是他填的。
               验证通过 = 站是他的 = 站上写的就是他的。 */}
        <div className="border-2 border-indigo-400/30 bg-accent/40 rounded-xl p-4 mb-4">
          <p className="text-xs font-semibold text-primary mb-2">联系他</p>
          {p.emails?.length ? (
            <div className="space-y-2">
              {p.emails.map((e) => (
                <div key={e} className="flex items-center gap-2">
                  <a
                    href={`mailto:${e}`}
                    className="text-sm sm:text-base font-medium text-primary hover:underline break-all"
                  >
                    {e}
                  </a>
                  <CopyButton text={e} />
                </div>
              ))}
              <p className="text-xs text-primary/60 leading-relaxed">
                这个邮箱是从他自己网站的页面上读到的（不是他填给我们的）。
              </p>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground leading-relaxed">
              他没在自己站上留邮箱 —— 去他的站上找找联系方式。
            </p>
          )}
        </div>

        {/* 出口 —— 去他的站 */}
        {p.url && (
          <a href={p.url} target="_blank" rel="noopener noreferrer" className="block">
            <Button variant="outline" className="w-full gap-2 border-indigo-400/30 text-primary hover:bg-accent">
              去他的站看看 <FaExternalLinkAlt className="w-3 h-3" />
            </Button>
          </a>
        )}

        <p className="text-xs text-muted-foreground mt-4 leading-relaxed">
          {p.verified
            ? "他往自己的网站页脚挂了我们的登记代码，所以这个站确实是他的。"
            : "这个人还没验证 —— 我们只知道这个地址是他填的。"}
          <br />
          我们没有评价他，上面是他的资料和网站地址。
        </p>
      </div>

      <JoinCta />
    </Shell>
  );
}
