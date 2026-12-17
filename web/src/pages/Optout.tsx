/**
 * 不想被收录？ —— 站主的下架 / 拒绝收录入口。
 *
 * 法律依据：《个人信息保护法》第 27 条 —— 处理已公开的个人信息，
 * 个人明确拒绝的，必须停止。
 *
 * 这里**不是**删掉他的网站，而是把他从 SuperOPCHub 的搜索结果里移除，
 * 并记入不收录名单，以后抓取和索引都会跳过。
 */

import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { FaArrowLeft } from "react-icons/fa";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { submitTakedown, type TakedownResult } from "@/lib/takedown";

export default function Optout() {
  const navigate = useNavigate();
  const goBack = () => {
    if (window.history.length > 1) navigate(-1);
    else navigate("/");
  };
  const [url, setUrl] = useState("");
  const [email, setEmail] = useState("");
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<TakedownResult | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!url.trim()) {
      setError("请先填上你的网站网址");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const r = await submitTakedown({
        url: url.trim(),
        email: email.trim(),
        reason: reason.trim(),
      });
      setResult(r);
    } catch (err) {
      setError(err instanceof Error ? err.message : "提交失败，请稍后再试");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <PageMeta
        title="不想被收录 - Super OPC Hub"
        description="如果你不希望自己的网站出现在 Super OPC Hub 的搜索结果中，可以在这里申请下架。"
      />
      <div className="hub-page pb-24">
        <Header />
        <main className="pt-20 px-4 sm:px-6">
          <div className="max-w-xl mx-auto">
            <div className="mb-4 -ml-2">
              <Button
                variant="ghost"
                onClick={goBack}
                className="gap-2 text-secondary-foreground hover:bg-secondary hover:text-foreground"
              >
                <FaArrowLeft className="w-3.5 h-3.5" />
                返回
              </Button>
            </div>
            <h1 className="text-2xl font-bold text-foreground mb-2">不想被收录？</h1>
            <p className="text-sm text-secondary-foreground leading-relaxed mb-6">
              Super OPC Hub 像一个「找人的搜索引擎」：只收录公开可访问的个人网站、
              作品集和接单页，展示标题、摘要和原链接，不抓取登录后的私密内容。
              如果你的网站不想出现在搜索结果里，填一下下面的表单。
            </p>

            <div className="bg-card border border-border rounded-xl p-5 mb-6 text-sm text-secondary-foreground leading-relaxed">
              <div className="font-medium text-foreground mb-2">我们会做什么</div>
              <ul className="list-disc pl-5 space-y-1">
                <li>把你网站的档案、抓取的正文和搜索索引全部删除</li>
                <li>把域名记入「不收录名单」，以后抓取和索引都会跳过它</li>
                <li>
                  不会影响你自己的网站本身 —— 只是从我们的搜索结果里移除
                </li>
              </ul>
            </div>

            {result ? (
              <div
                className={`rounded-xl p-5 text-sm leading-relaxed ${
                  result.ok
                    ? "bg-green-400/10 border border-green-400/20 text-green-300"
                    : "bg-red-400/10 border border-red-400/20 text-red-300"
                }`}
              >
                <div className="font-medium mb-1">
                  {result.status === "pending"
                    ? "申请已提交"
                    : result.status === "already_removed"
                      ? "已经不在收录范围内"
                      : result.status === "blacklisted"
                        ? "已记入不收录名单"
                        : "网址格式不对"}
                </div>
                <div>{result.message}</div>
                {result.host && (
                  <div className="mt-2 text-xs opacity-70">网站：{result.host}</div>
                )}
                {result.status === "invalid" && (
                  <Button
                    variant="outline"
                    className="mt-4"
                    onClick={() => setResult(null)}
                  >
                    重新填写
                  </Button>
                )}
              </div>
            ) : (
              <form onSubmit={onSubmit} className="bg-card border border-border rounded-xl p-5 space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="optout-url">网站网址 *</Label>
                  <Input
                    id="optout-url"
                    placeholder="例如：example.com 或 https://example.com"
                    value={url}
                    onChange={(e) => setUrl(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="optout-email">联系邮箱（选填）</Label>
                  <Input
                    id="optout-email"
                    type="email"
                    placeholder="方便我们核实和处理结果时联系你"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="optout-reason">理由（选填）</Label>
                  <Textarea
                    id="optout-reason"
                    placeholder="例如：不希望被公开检索到 / 已经关站 / 信息过时了"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    rows={3}
                  />
                </div>
                {error && <div className="text-sm text-red-300">{error}</div>}
                <Button type="submit" disabled={submitting} className="w-full">
                  {submitting ? "提交中…" : "提交下架申请"}
                </Button>
                <p className="text-xs text-muted-foreground leading-relaxed">
                  如果网站本来就不在我们的收录范围内，提交后会直接记入不收录名单；
                  如果已经被收录，我们会在核实后尽快处理（通常 1-2 个工作日）。
                </p>
              </form>
            )}

            <div className="mt-6 text-sm text-muted-foreground">
              想先了解我们收录了哪些内容、怎么拒绝收录？看
              <Link to="/index-info" className="text-primary hover:underline mx-1">
                收录说明
              </Link>
            </div>
          </div>
        </main>
      </div>
    </>
  );
}
