/**
 * 注册页 —— 邮箱 + 密码 + 确认密码（对应后端 /api/auth/register）。
 * 抄自 adlerian 的 Register：邮箱校验、密码 ≥6 位、两次密码一致。
 */

import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { authRegister } from "@/lib/auth";

export default function Register() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!email || !email.includes("@")) {
      setErr("请输入有效的邮箱地址");
      return;
    }
    if (password.length < 6) {
      setErr("密码至少需要 6 个字符");
      return;
    }
    if (password !== confirmPassword) {
      setErr("两次输入的密码不一致");
      return;
    }
    setLoading(true);
    try {
      await authRegister(email.trim(), password);
      navigate("/me", { replace: true });
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "注册失败，请稍后再试");
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <PageMeta title="注册 - SuperOPCHub" description="注册 SuperOPCHub 账号" />
      <div className="hub-page hub-auth pb-16">
        <Header />
        <main className="pt-24 px-4">
          <div className="max-w-md mx-auto">
            <div className="hub-pass">
              <div className="text-center mb-8">
                <img src="/orbits.svg" width="48" height="48" alt="" className="mx-auto mb-5" />
                <h1 className="text-2xl font-bold text-foreground">创建账号</h1>
                <p className="text-sm text-muted-foreground mt-1">加入 SuperOPCHub，认证你的网站</p>
              </div>

              {err && (
                <div className="mb-4 p-3 bg-red-400/10 text-red-300 text-sm rounded-lg">{err}</div>
              )}

              <form onSubmit={(e) => void submit(e)} className="space-y-4">
                <div>
                  <label htmlFor="email" className="block text-sm text-secondary-foreground mb-1">邮箱地址</label>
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
                  <label htmlFor="password" className="block text-sm text-secondary-foreground mb-1">设置密码</label>
                  <Input id="password"
                    type="password"
                    autoComplete="new-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="至少 6 个字符"
                    minLength={6}
                    required
                  />
                </div>
                <div>
                  <label htmlFor="confirm" className="block text-sm text-secondary-foreground mb-1">确认密码</label>
                  <Input id="confirm"
                    type="password"
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="再次输入密码"
                    required
                  />
                </div>
                <Button
                  type="submit"
                  disabled={loading}
                  className="w-full hub-cta"
                >
                  {loading ? "注册中..." : "注册"}
                </Button>
              </form>

              <p className="text-sm text-muted-foreground text-center mt-6">
                已有账号？{" "}
                <Link to="/login" className="text-primary font-medium hover:underline">
                  去登录
                </Link>
              </p>
            </div>
          </div>
        </main>
      </div>
    </>
  );
}
