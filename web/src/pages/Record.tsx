/**
 * 登记 —— 乙方入口。**一屏走完，不跳页。**
 *
 * 流程：填 → 提交（原地展开验证引导）→ 挂码 → 验证（原地变成"好了"）
 *
 * ⚠️ **字段只有两个**（原来是 6 个）：
 *    必填  url           凭证 + 出口
 *    可选  looking_for   「你希望别人为了什么找到你？」—— 第 3 层，**站上读不到，只有他自己知道**
 *                        ⚠️ 措辞是故意的：「你想做什么」是内在愿望（示弱，没人写在自己站上）；
 *                           「希望别人为了什么找到你」是对外的自我介绍（可以写）。
 *
 *    原来的名称 / 角色 / 介绍 / 技能 / GitHub 全删了 —— 站上都能读；
 *    名字这类东西我们**验证时顺手读回来**（从站点 <title>），不用他填。
 *    联系方式**也不收** —— 收了也可能是假的（登记别人的站 + 填自己的联系方式）。
 *    验证通过 = 站是他的 = 站上写的联系方式就是他的，让甲方自己去他站上找。
 *
 * ⚠️ 那段代码里的 token 是**提交时后端生成的**，所以代码块只能"提交后原地展开"，
 *    不能一开始就摆出来。
 */

import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Link, useSearchParams } from "react-router-dom";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { fetchRecord, submitRecord, verifyRecord } from "@/lib/api";
import { readMySiteId, saveMySiteId } from "@/lib/mySite";
import { VerifyGuide } from "@/components/search/VerifyGuide";
import { LoginGate } from "@/components/common/LoginGate";
import { authMe } from "@/lib/auth";
import { FaCheckCircle, FaArrowRight } from "react-icons/fa";

export default function Record() {
  const [url, setUrl] = useState("");
  const [lookingFor, setLookingFor] = useState("");

  /** 表单直接展开（「我要认证」入口在个人中心里，这一页进来就是表单）。 */
  const [open, setOpen] = useState(true);

  const [submitted, setSubmitted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");

  const [snippet, setSnippet] = useState("");
  const [recordId, setRecordId] = useState("");
  const [verifying, setVerifying] = useState(false);
  const [verifyError, setVerifyError] = useState("");
  const [verified, setVerified] = useState(false);

  /** 没登录不能认证 */
  const [authState, setAuthState] = useState<"loading" | "in" | "out">("loading");
  useEffect(() => {
    authMe().then((u) => setAuthState(u ? "in" : "out"));
  }, []);

  /**
   * 从「我的站 → 改一改（重新加一次）」过来（?edit=1）：
   * 直接展开表单，并把上次填的 url / 那句话带回来 ——
   * 不然点完「重加」看到的还是初始页（以为没跳过去）。
   */
  const [searchParams] = useSearchParams();
  useEffect(() => {
    const edit = searchParams.get("edit");
    if (!edit) return;
    setOpen(true);
    const id = edit === "1" ? readMySiteId() : edit;
    if (!id) return;
    fetchRecord(id)
      .then((rec) => {
        setUrl(rec.url || "");
        setLookingFor(rec.looking_for || "");
      })
      .catch(() => {
        /* 读不到旧记录 —— 就给张空表，让他重新填 */
      });
  }, [searchParams]);

  /** 提交 → 原地展开验证引导 */
  const handleSubmit = async () => {
    if (!url.trim()) {
      setSubmitError("网站 URL 必填");
      return;
    }
    setSubmitting(true);
    setSubmitError("");
    try {
      const res = await submitRecord({
        url: url.trim(),
        looking_for: lookingFor.trim(),
        intents: ["interest", "business"],
      });
      saveMySiteId(res.record.id); // 本地只记 id —— 状态以服务端为准
      setRecordId(res.record.id);
      setSnippet(res.snippet);
      setSubmitted(true);
    } catch (e) {
      setSubmitError(e instanceof Error ? e.message : "提交失败，稍后再试");
    } finally {
      setSubmitting(false);
    }
  };

  /** 挂码之后 → 抓一次确认 */
  const handleVerify = async () => {
    setVerifying(true);
    setVerifyError("");
    try {
      await verifyRecord(recordId);
      setVerified(true);
    } catch (e) {
      setVerifyError(e instanceof Error ? e.message : "验证失败，稍后再试");
    } finally {
      setVerifying(false);
    }
  };

  /** 想改上面那两栏 */
  const handleEdit = () => {
    setSubmitted(false);
    setVerifyError("");
  };

  if (authState === "loading") return null;

  if (authState === "out") {
    return (
      <>
        <PageMeta title="认证 - Super OPC Hub" description="登录后才能认证你的网站" />
        <div className="hub-page pb-24">
          <Header />
          <main className="pt-20 px-4 sm:px-6">
            <div className="max-w-2xl mx-auto">
              <LoginGate />
            </div>
          </main>
        </div>
      </>
    );
  }

  return (
    <>
      <PageMeta
        title="认证 - Super OPC Hub"
        description="认证你的网站，让别人能找到你"
      />
      <div className="hub-page pb-24">
        <Header />
        <main className="pt-20 px-4 sm:px-6">
          <div className="max-w-2xl mx-auto">
            {(open || submitted) && (
            <>
            <AnimatePresence mode="popLayout" initial={false}>
            {/* ── 第一张卡片：表单（提交后消失，弹出第二张） ───────────── */}
            {!submitted && (
            <motion.div
              key="form-card"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.985 }}
              transition={{ duration: 0.16, ease: "easeOut" }}
            >
            <div className="bg-card rounded-2xl shadow-sm border border-border p-6 space-y-5 mb-6">
              {/* ── ① 两栏 ────────────────────────────── */}
              <div className="grid gap-2">
                <Label htmlFor="url">你的网站 *</Label>
                <Input
                  id="url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  disabled={submitted || submitting}
                  placeholder="https://example.com"
                />
              </div>

              <div className="grid gap-2">
                <Label htmlFor="looking_for">你希望别人为了什么找到你？</Label>
                <Textarea
                  id="looking_for"
                  value={lookingFor}
                  onChange={(e) => setLookingFor(e.target.value)}
                  disabled={submitted || submitting}
                  rows={3}
                  placeholder="比如：我做小程序外包 / 我在找一个能长期合作的后端"
                />
                <p className="text-xs text-muted-foreground leading-relaxed">
                  这一句会显示在你的资料页上 —— 别人点你的站进来，第一眼看到的就是它。
                  <br />
                  （名字、技能这些不用填，我们会从你的站上读。）
                </p>
              </div>

              {submitError && <p className="text-red-300 text-sm">{submitError}</p>}
              <Button
                className="w-full hub-cta"
                onClick={() => void handleSubmit()}
                disabled={submitting}
              >
                {submitting ? "提交中…" : "提交"}
              </Button>
              <p className="text-xs text-muted-foreground leading-relaxed">
                提交之后还要做一步：把这段挂到你自己的站上 ——
                放页脚或关于页最好，哪儿顺手放哪儿。
                <br />
                你的资料会出现在搜索结果里 —— 想下线，把那段代码删掉就行。
              </p>
            </div>
            </motion.div>
            )}

            {/* ── 第二张卡片：验证引导（提交后） ───────────── */}
            {submitted && (
              <motion.div
                key="verify-card"
                initial={{ opacity: 0, y: 16 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, scale: 0.985 }}
                transition={{ duration: 0.26, ease: "easeOut" }}
              >
              <div className="bg-card rounded-2xl shadow-sm border border-border p-6 mb-6">
                {verified ? (
                  <div className="text-center py-2">
                    <FaCheckCircle className="w-8 h-8 text-green-300 mx-auto mb-3" />
                    <p className="text-green-300 font-medium">好了，你的站进池子了</p>
                    <p className="text-xs text-muted-foreground mt-1.5 mb-5">
                      别人搜人时能搜到你 —— 想下线，把页脚那段代码删掉就行。
                    </p>
                    <Link to="/my-site">
                      <Button className="hub-cta gap-2">
                        看看我的认证 <FaArrowRight className="w-3 h-3" />
                      </Button>
                    </Link>
                  </div>
                ) : (
                  <>
                    <p className="text-sm text-secondary-foreground mb-4 leading-relaxed">
                      还差最后一步：<strong className="text-foreground">证明这个网站是你的</strong>。
                      <br />
                      按下面 2 步做，大约 2 分钟。通过后，别人搜到你时这份资料才算数。
                    </p>
                    <VerifyGuide
                      snippet={snippet}
                      busy={verifying}
                      error={verifyError}
                      onVerify={() => void handleVerify()}
                    />
                    <div className="text-center mt-4">
                      <button
                        type="button"
                        onClick={handleEdit}
                        className="text-xs text-muted-foreground hover:text-secondary-foreground underline"
                      >
                        ← 改一下上面那两栏
                      </button>
                    </div>
                  </>
                )}
              </div>
              </motion.div>
            )}
            </AnimatePresence>
            </>
            )}
          </div>
        </main>
      </div>
    </>
  );
}
