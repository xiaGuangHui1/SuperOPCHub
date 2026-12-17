/**
 * 登录拦截卡片 —— 未登录时在认证相关页面显示。
 */
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";

export function LoginGate({ message = "登录后才能认证" }: { message?: string }) {
  return (
    <div className="bg-card rounded-2xl shadow-sm border border-border p-6 text-center">
      <p className="text-base font-semibold text-foreground mb-1.5">{message}</p>
      <p className="text-xs text-muted-foreground leading-relaxed mb-5">先登录或注册账号，再来认证你的网站。</p>
      <div className="flex gap-2">
        <Link to="/login" className="flex-1">
          <Button className="w-full hub-cta">去登录</Button>
        </Link>
        <Link to="/register" className="flex-1">
          <Button variant="outline" className="w-full">
            去注册
          </Button>
        </Link>
      </div>
    </div>
  );
}
