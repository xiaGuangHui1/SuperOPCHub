/**
 * 登录页 —— 邮箱 + 密码（对应后端 /api/auth/login）。
 * 抄自 adlerian 的 Login/Register 结构。
 */

import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { authLogin } from "@/lib/auth";

export default function Login() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!email || !email.includes("@")) {
      setErr("请输入有效的邮箱地址");
      return;
    }
    if (!password) {
      setErr("请输入密码");
      return;
    }
    setLoading(true);
    try {
      await authLogin(email.trim(), password);
      navigate("/me", { replace: true });
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "登录失败，请稍后再试");
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <PageMeta title="登录 - SuperOPCHub" description="登录你的 SuperOPCHub 账号" />
      <div className="hub-page hub-auth pb-16">
        <Header />
        <main className="pt-24 px-4">
          <div className="max-w-md mx-auto">
            <div className="hub-pass">
              <div className="text-center mb-8">
                <img src="/orbits.svg" width="48" height="48" alt="" className="mx-auto mb-5" />
                <h1 className="text-2xl font-bold text-foreground">欢迎回来</h1>
                <p className="text-sm text-muted-foreground mt-1">登录你的 SuperOPCHub 账号</p>
              </div>

              {err && (
                <div className="mb-4 p-3 bg-red-400/10 text-red-300 text-sm rounded-lg">{err}</div>
              )}

              <form onSubmit={(e) => void submit(e)} className="space-y-4">
                <div>
                  <label htmlFor="email" className="block text-sm text-secondary-foreground mb-1">邮箱</label>
                  <Input id="email"
                    type="email"
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="your@email.com"
                    required
                  />
                </div>
                <div>
                  <label htmlFor="password" className="block text-sm text-secondary-foreground mb-1">密码</label>
                  <Input id="password"
                    type="password"
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="输入密码"
                    required
                  />
                </div>
                <Button
                  type="submit"
                  disabled={loading}
                  className="w-full hub-cta"
                >
                  {loading ? "登录中..." : "登录"}
                </Button>
              </form>

              <p className="text-sm text-muted-foreground text-center mt-6">
                还没有账号？{" "}
                <Link to="/register" className="text-primary font-medium hover:underline">
                  去注册
                </Link>
              </p>
            </div>
          </div>
        </main>
      </div>
    </>
  );
}
