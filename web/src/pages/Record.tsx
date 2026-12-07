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

import { useState } from "react";
import { Link } from "react-router-dom";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { submitRecord, verifyRecord } from "@/lib/api";
import { saveMySiteId } from "@/lib/mySite";
import { VerifyGuide } from "@/components/search/VerifyGuide";
import { SiteWall } from "@/components/wall/SiteWall";
import { FaCheckCircle, FaArrowRight, FaArrowLeft, FaPlus, FaHammer, FaGlobe } from "react-icons/fa";

export default function Record() {
  const [url, setUrl] = useState("");
  const [lookingFor, setLookingFor] = useState("");
  /**
   * ⭐ **默认接受商业合作** —— 因为服务对象是 **OPC（一人公司）**：
   *    他本来就是商业主体，来这儿的目的就是商业合作（项目 / 接单 / 合伙）。
   *    "接受商业合作"不该是一个需要额外勾选的选项。
   *
   *    勾上这个 = **只接受非商业交流**（少数人：只想聊兴趣、不谈生意）。
   */
  const [interestOnly, setInterestOnly] = useState(false);

  /**
   * 表单是否展开。
   *
   * ⭐ **默认收起** —— 这个 tab 的主体是【网站墙】，不是表单。
   *    先让人看到"这里已经有人在"，才更可能放下戒备去加。
   *    （和「开源」tab 的结构对齐：虚线按钮在上，主体在下面。）
   */
  const [open, setOpen] = useState(false);

  const [submitted, setSubmitted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");

  const [snippet, setSnippet] = useState("");
  const [recordId, setRecordId] = useState("");
  const [verifying, setVerifying] = useState(false);
  const [verifyError, setVerifyError] = useState("");
  const [verified, setVerified] = useState(false);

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
        intents: interestOnly ? ["interest"] : ["interest", "business"],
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

  return (
    <>
      <PageMeta
        title="加一条友链 - Super OPC Hub"
        description="在你自己的站上挂一条，让别人能找到你"
      />
      <div className="min-h-screen bg-gradient-to-b from-blue-50 to-white pb-24">
        <Header />
        <main className="pt-20 px-4 sm:px-6">
          <div className="max-w-2xl mx-auto">
            <h2 className="text-2xl sm:text-3xl font-bold text-gray-700 mb-2 text-center">友链</h2>
            <p className="text-gray-500 text-center mb-6">在你自己的站上挂一条 —— 让别人能找到你</p>

            {/* ⭐ 主体是下面的【网站墙】。表单默认收起 ——
                先让人看到"这里已经有人在"，才更可能放下戒备去加。

                三个入口，各管一类人：
                  建站教程      →  还没站的人
                  我也要加一条   →  有站、还没加的人
                  我的友链状态   →  加过的人（没加的话，那一页会引导他加） */}
            {!open && !submitted && (
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 mb-6">
                <Link to="/build">
                  <Button
                    variant="outline"
                    className="w-full gap-1.5 border-dashed border-gray-300 text-gray-600 hover:border-blue-400 hover:text-blue-600 text-xs sm:text-sm"
                  >
                    <FaHammer className="w-3 h-3 flex-shrink-0" />
                    建站教程
                  </Button>
                </Link>
                <Button
                  onClick={() => setOpen(true)}
                  variant="outline"
                  className="w-full gap-1.5 border-dashed border-gray-300 text-gray-600 hover:border-blue-400 hover:text-blue-600 text-xs sm:text-sm"
                >
                  <FaPlus className="w-3 h-3 flex-shrink-0" />
                  我也要加一条
                </Button>
                <Link to="/my-site">
                  <Button
                    variant="outline"
                    className="w-full gap-1.5 border-dashed border-gray-300 text-gray-600 hover:border-blue-400 hover:text-blue-600 text-xs sm:text-sm"
                  >
                    <FaGlobe className="w-3 h-3 flex-shrink-0" />
                    我的友链状态
                  </Button>
                </Link>
              </div>
            )}

            {(open || submitted) && (
            <>
              {/* 返回 —— ⚠️ 统一放在【卡片外面、主体之前、靠左】。
                  另外两处也一样：/build 在工具条最左、/my-site 在卡片上方。
                  ⚠️ 没有这个，展开表单之后就【收不回去】了，三个入口也一起消失。
                  只在「还没提交」时给 —— 提交后该继续往下走（验证），不是往回退。 */}
              {!submitted && (
                <div className="mb-3">
                  <button
                    type="button"
                    onClick={() => setOpen(false)}
                    className="inline-flex items-center gap-1.5 text-xs text-gray-400 hover:text-gray-600 transition-colors"
                  >
                    <FaArrowLeft className="w-2.5 h-2.5" />
                    返回
                  </button>
                </div>
              )}
            <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6 space-y-5 mb-6">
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
                <p className="text-[11px] text-gray-400 leading-relaxed">
                  这一句会显示在你的资料页上 —— 别人点你的友链进来，第一眼看到的就是它。
                  <br />
                  （名字、技能这些不用填，我们会从你的站上读。）
                </p>
              </div>

              {/* ── 愿意怎么被联系 ───────────────────────
                  ⭐ **默认接受商业合作** —— 服务对象是 OPC，本来就是商业主体。
                     勾上才是"只聊兴趣、不谈生意"（少数情况）。 */}
              <div className="grid gap-2">
                <Label>愿意怎么被联系？</Label>
                <label className="flex items-start gap-2.5 cursor-pointer">
                  <Checkbox
                    checked={interestOnly}
                    onCheckedChange={(v) => setInterestOnly(v === true)}
                    disabled={submitted || submitting}
                    className="mt-0.5"
                  />
                  <span className="text-sm text-gray-700 leading-relaxed">
                    只接受<strong>非商业交流</strong>
                    <span className="block text-[11px] text-gray-400 mt-1 leading-relaxed">
                      勾上 = 只聊兴趣，不谈生意。
                      <br />
                      不勾 = <strong className="text-gray-500">也接受商业合作</strong>
                      （项目 / 接单 / 合伙）—— 这是默认。
                    </span>
                  </span>
                </label>
              </div>

              {submitError && <p className="text-red-500 text-sm">{submitError}</p>}
              {!submitted && (
                <>
                  <Button
                    className="w-full bg-blue-500 hover:bg-blue-600 text-white"
                    onClick={() => void handleSubmit()}
                    disabled={submitting}
                  >
                    {submitting ? "提交中…" : "提交"}
                  </Button>
                  <p className="text-[11px] text-gray-400 leading-relaxed">
                    提交之后还要做一步：把这段挂到你自己的站上 ——
                    放在友链页最好，没有友链页就放页脚。
                    <br />
                    你的资料会出现在搜索结果里 —— 想下线，把那段代码删掉就行。
                  </p>
                </>
              )}

              {/* ── 已提交：原地展开验证引导 ───────────── */}
              {submitted && (
                <div className="border-t border-gray-100 pt-5">
                  {verified ? (
                    <div className="text-center py-2">
                      <FaCheckCircle className="w-8 h-8 text-green-500 mx-auto mb-3" />
                      <p className="text-green-700 font-medium">好了，你的站进池子了</p>
                      <p className="text-xs text-gray-500 mt-1.5 mb-5">
                        别人搜人时能搜到你 —— 想下线，把页脚那段代码删掉就行。
                      </p>
                      <Link to="/my-site">
                        <Button className="bg-blue-500 hover:bg-blue-600 text-white gap-2">
                          看看我的友链状态 <FaArrowRight className="w-3 h-3" />
                        </Button>
                      </Link>
                    </div>
                  ) : (
                    <>
                      <p className="text-sm text-gray-600 mb-4 leading-relaxed">
                        还差一步 —— <strong className="text-gray-800">证明这个站是你的</strong>。
                        <br />
                        这样别人搜到你时，才知道那份资料是真的。
                      </p>
                      <VerifyGuide
                        snippet={snippet}
                        busy={verifying}
                        error={verifyError}
                        onVerify={() => void handleVerify()}
                      />
                    </>
                  )}
                </div>
              )}

              {submitted && !verified && (
                <div className="text-center">
                  <button
                    type="button"
                    onClick={handleEdit}
                    className="text-[11px] text-gray-400 hover:text-gray-600 underline"
                  >
                    ← 改一下上面那两栏
                  </button>
                </div>
              )}
            </div>
            </>
            )}

            {/* 网站墙 —— **只在【初始状态】显示**（三个入口 + 墙）。
                打开表单时不显示 —— 那时候他在填表，墙在下面只会分心。
                ⭐ 它是「社会证明」：先看到"已经有人在"，才更可能放下戒备去加。 */}
            {!open && !submitted && <SiteWall />}
          </div>
        </main>
      </div>
    </>
  );
}
