/**
 * 我的认证 —— 列出当前账号名下所有认证记录（一个账号可以有多个网站）。
 */

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { FaCheckCircle, FaClock, FaExternalLinkAlt, FaPlus } from "react-icons/fa";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { Button } from "@/components/ui/button";
import { LoginGate } from "@/components/common/LoginGate";
import { VerifyGuide } from "@/components/search/VerifyGuide";
import { authMe } from "@/lib/auth";
import { fetchMyRecords, verifyRecord, type MyRecordItem } from "@/lib/api";

export default function MySite() {
  const [authState, setAuthState] = useState<"loading" | "in" | "out">("loading");
  const [items, setItems] = useState<MyRecordItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [openId, setOpenId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [errs, setErrs] = useState<Record<string, string>>({});

  useEffect(() => {
    authMe().then((u) => {
      if (!u) {
        setAuthState("out");
        setLoading(false);
        return;
      }
      setAuthState("in");
      fetchMyRecords()
        .then(setItems)
        .catch(() => setItems([]))
        .finally(() => setLoading(false));
    });
  }, []);

  const verify = async (id: string) => {
    setBusyId(id);
    setErrs((prev) => ({ ...prev, [id]: "" }));
    try {
      const res = await verifyRecord(id);
      setItems((prev) =>
        prev.map((it) => (it.record.id === id ? { ...it, record: res.record } : it)),
      );
    } catch (e) {
      setErrs((prev) => ({
        ...prev,
        [id]: e instanceof Error ? e.message : "验证失败，稍后再试",
      }));
    } finally {
      setBusyId(null);
    }
  };

  if (authState === "loading" || loading) return null;

  if (authState === "out") {
    return (
      <>
        <PageMeta title="我的认证 - Super OPC Hub" description="登录后才能查看我的认证" />
        <div className="hub-page pb-24">
          <Header />
          <main className="pt-20 px-4 sm:px-6">
            <div className="max-w-2xl mx-auto">
              <LoginGate message="登录后才能查看我的认证" />
            </div>
          </main>
        </div>
      </>
    );
  }

  return (
    <>
      <PageMeta title="我的认证 - Super OPC Hub" description="我的认证" />
      <div className="hub-page pb-24">
        <Header />
        <main className="pt-20 px-4 sm:px-6">
          <div className="max-w-2xl mx-auto">
            <h2 className="text-2xl sm:text-3xl font-bold text-foreground mb-2 text-center">我的认证</h2>
            <p className="text-muted-foreground text-center mb-6">你的站，在这儿被人搜到</p>

            <div className="mb-3 flex items-center justify-between">
              <Link
                to="/me"
                className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-primary transition-colors"
              >
                ← 返回个人中心
              </Link>
              {items.length > 0 && (
                <Link to="/record">
                  <Button className="h-8 text-xs gap-1 hub-cta px-3">
                    <FaPlus className="w-2.5 h-2.5" /> 认证新网站
                  </Button>
                </Link>
              )}
            </div>

            {items.length === 0 ? (
              <div className="bg-card rounded-2xl shadow-sm border border-border p-6">
                <p className="font-semibold text-foreground mb-1.5">你还没认证</p>
                <p className="text-sm text-muted-foreground leading-relaxed mb-5">
                  填两个框、挂一段代码，你的站就进池子了。
                  <br />
                  别人搜人时，搜到的是<strong className="text-foreground">你自己写的你</strong>。
                </p>
                <Link to="/record">
                  <Button className="w-full hub-cta gap-2">
                    去认证
                  </Button>
                </Link>
              </div>
            ) : (
              items.map((it) => {
                const rec = it.record;
                const open = openId === rec.id;
                return (
                  <div key={rec.id} className="bg-card rounded-2xl shadow-sm border border-border p-5 mb-4">
                    <div className="flex items-start justify-between gap-3 mb-1.5">
                      <h3 className="font-bold text-foreground text-base truncate min-w-0">
                        {rec.name || rec.url}
                      </h3>
                      {rec.verified ? (
                        <span className="flex items-center gap-1 text-xs text-green-300 flex-shrink-0">
                          <FaCheckCircle className="w-3 h-3" /> 已通过认证
                        </span>
                      ) : (
                        <span className="flex items-center gap-1 text-xs text-amber-300 flex-shrink-0">
                          <FaClock className="w-3 h-3" /> 待验证
                        </span>
                      )}
                    </div>
                    {rec.url && (
                      <a
                        href={rec.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 text-xs text-primary hover:underline break-all"
                      >
                        {rec.url} <FaExternalLinkAlt className="w-2 h-2 flex-shrink-0" />
                      </a>
                    )}
                    {rec.looking_for && (
                      <p className="text-xs text-muted-foreground leading-relaxed mt-2">「{rec.looking_for}」</p>
                    )}

                    <div className="flex flex-wrap gap-2 mt-4">
                      {rec.verified ? (
                        <>
                          <Link to={`/p/${rec.id}`}>
                            <Button variant="outline" className="text-xs h-8">
                              查看资料页
                            </Button>
                          </Link>
                          <Link to={`/record?edit=${rec.id}`}>
                            <Button variant="outline" className="text-xs h-8">
                              改一改
                            </Button>
                          </Link>
                        </>
                      ) : (
                        <Button
                          className="text-xs h-8 hub-cta"
                          onClick={() => setOpenId(open ? null : rec.id)}
                        >
                          {open ? "收起验证步骤" : "继续验证"}
                        </Button>
                      )}
                    </div>

                    {!rec.verified && open && (
                      <div className="border-t border-border mt-4 pt-4">
                        <VerifyGuide
                          snippet={it.snippet}
                          busy={busyId === rec.id}
                          error={errs[rec.id] || ""}
                          onVerify={() => void verify(rec.id)}
                        />
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </main>
      </div>
    </>
  );
}
