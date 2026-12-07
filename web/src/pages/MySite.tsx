/**
 * 我的 —— **「我」这条线的家**。
 *
 *    没站 → 建站（我带你做一个）
 *    有站 → 登记（让需要的人搜到你）
 *
 * ⚠️ 所以建站的入口在这儿，**不在底部 tab** —— 底部只留三个产品的真实动作
 *    （找人 / 一起做事 / 我），而建站和登记本来就是一条线上的两步。
 *
 * 四种状态：
 *   ① 没登记       → 两个岔口：已有站去登记 / 还没有站去建站
 *   ② 登记了没验证   → 把那段代码给他，让他挂上
 *   ③ 验证过了      → 让他看别人搜到他时看到的是什么
 *   ④ 建站入口       → ①②③ 都留着（不然已经登记的人就进不去建站了）
 *
 * ⚠️ **不显示"谁搜过你"** —— 那个功能（邀请）还没做。
 *    宁可没有，也不摆一个空壳骗人（和摘掉广场/发现是同一条规矩）。
 */

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  FaGlobe,
  FaHammer,
  FaCheckCircle,
  FaExternalLinkAlt,
  FaArrowRight,
  FaArrowLeft,
  FaClock,
} from "react-icons/fa";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { Button } from "@/components/ui/button";
import { VerifyGuide } from "@/components/search/VerifyGuide";
import { fetchRecord, verifyRecord } from "@/lib/api";
import { readMySiteId, clearMySite, type MySiteRecord } from "@/lib/mySite";

/** 建站入口 —— 三种状态都要留着 */
function BuildEntry({ subtle = false }: { subtle?: boolean }) {
  if (subtle) {
    return (
      <p className="text-center mt-4">
        <Link to="/build" className="text-[11px] text-gray-400 hover:text-gray-600 underline">
          想再做一个站？建站陪跑 →
        </Link>
      </p>
    );
  }
  return (
    <div className="bg-white rounded-2xl shadow-lg border border-gray-100 p-6">
      <div className="w-11 h-11 rounded-xl bg-gradient-to-br from-gray-400 to-gray-500 flex items-center justify-center mb-4">
        <FaHammer className="w-5 h-5 text-white" />
      </div>
      <p className="font-semibold text-gray-800 mb-1.5">还没有自己的网站？</p>
      <p className="text-sm text-gray-500 leading-relaxed mb-5">
        从域名、备案到上线，一步一步带你做。
        <br />
        「被找到」的前提，是先有一个能被找到的地方。
      </p>
      <Link to="/build">
        <Button variant="outline" className="w-full gap-2">
          我带你做一个 <FaArrowRight className="w-3 h-3" />
        </Button>
      </Link>
    </div>
  );
}

function Empty() {
  return (
    <div className="space-y-4">
      <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6">
        <div className="w-11 h-11 rounded-xl bg-gradient-to-br from-blue-500 to-blue-600 flex items-center justify-center mb-4">
          <FaGlobe className="w-5 h-5 text-white" />
        </div>
        <p className="font-semibold text-gray-800 mb-1.5">你还没加友链</p>
        <p className="text-sm text-gray-500 leading-relaxed mb-5">
          填两个框、挂一段代码，你的站就进池子了 ——
          <strong className="text-gray-700">不用注册</strong>。
          <br />
          别人搜人时，搜到的是<strong className="text-gray-700">你自己写的你</strong>。
        </p>
        <Link to="/record">
          <Button className="w-full bg-blue-500 hover:bg-blue-600 text-white gap-2">
            加一条友链 <FaArrowRight className="w-3 h-3" />
          </Button>
        </Link>
      </div>
      <BuildEntry />
    </div>
  );
}

function Pending({ rec, onVerified }: { rec: MySiteRecord; onVerified: (r: MySiteRecord) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const verify = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await verifyRecord(rec.id);
      onVerified(res.record);
    } catch (e) {
      setError(e instanceof Error ? e.message : "验证失败，稍后再试");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6">
        <div className="flex items-center gap-2 mb-1.5">
          <FaClock className="w-3.5 h-3.5 text-amber-500" />
          <p className="text-sm font-semibold text-gray-800">还差最后一步</p>
        </div>
        <p className="text-xs text-gray-500 leading-relaxed mb-5">
          <span className="break-all">{rec.url}</span>
          <br />
          把下面这段挂到你的网站页脚，证明这个站是你的。
        </p>
        <VerifyGuide
          snippet={rec.snippet || ""}
          busy={busy}
          error={error}
          onVerify={() => void verify()}
        />
      </div>
      <BuildEntry subtle />
    </div>
  );
}

function Registered({ rec, onReset }: { rec: MySiteRecord; onReset: () => void }) {
  return (
    <div>
      <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6 sm:p-8">
        <div className="flex items-start justify-between gap-3 mb-3">
          <h3 className="font-bold text-gray-900 text-lg truncate min-w-0">
            {rec.name || "（站名没读到）"}
          </h3>
          <span className="flex items-center gap-1 text-xs text-green-600 flex-shrink-0 mt-1">
            <FaCheckCircle className="w-3 h-3" />
            已验证
          </span>
        </div>

        {rec.url && (
          <a
            href={rec.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 text-sm text-blue-600 hover:underline mb-5 break-all"
          >
            {rec.url}
            <FaExternalLinkAlt className="w-2.5 h-2.5 flex-shrink-0" />
          </a>
        )}

        <div className="bg-gray-50 rounded-xl p-4 mb-5 space-y-2">
          <p className="text-xs font-semibold text-gray-500">别人搜到你时，看到的是这些</p>
          <p className="text-xs text-gray-500 leading-relaxed">
            · 你网站首页的标语（从你的站上读的）
            <br />· 你写的那句：
          </p>
          {rec.looking_for ? (
            <p className="text-sm text-gray-700 leading-relaxed">「{rec.looking_for}」</p>
          ) : (
            <p className="text-xs text-gray-400">
              （还没写 —— 在{" "}
              <Link to="/record" className="text-blue-600 hover:underline">
                友链页
              </Link>{" "}
              补一句，找人的人最先看到它）
            </p>
          )}
          <p className="text-xs text-gray-600 pt-1">
            · 联系方式：
            {rec.intents?.includes("business") ? (
              <span className="text-green-700">也接受商业合作</span>
            ) : (
              <span className="text-gray-500">只接受非商业交流</span>
            )}
          </p>
          <p className="text-xs text-gray-600">
            · 联系邮箱：
            {rec.emails?.length ? (
              <span className="text-gray-800">{rec.emails.join(" / ")}</span>
            ) : (
              <span className="text-amber-600">
                没在你站上找到邮箱 —— 别人只能去你的站上找
              </span>
            )}
          </p>
        </div>

        <Link to="/record">
          <Button variant="outline" className="w-full">
            改一改（重新加一次）
          </Button>
        </Link>

        <div className="flex items-center justify-between mt-3">
          <p className="text-[11px] text-gray-400">加于 {rec.created_at?.replace("T", " ")}</p>
          <button
            type="button"
            onClick={onReset}
            className="text-[11px] text-gray-400 hover:text-gray-600 underline"
          >
            这不是我的站？
          </button>
        </div>
      </div>
      <BuildEntry subtle />
    </div>
  );
}

export default function MySite() {
  const [rec, setRec] = useState<MySiteRecord | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const id = readMySiteId();
    if (!id) {
      setLoading(false);
      return;
    }
    fetchRecord(id)
      .then(setRec)
      // 记录读不到（池子清了 / id 过期）→ 当没登记，并忘掉本地那个 id
      .catch(() => {
        clearMySite();
        setRec(null);
      })
      .finally(() => setLoading(false));
  }, []);

  const reset = () => {
    clearMySite();
    setRec(null);
  };

  return (
    <>
      <PageMeta title="友链 - Super OPC Hub" description="加一条友链，让别人能找到你" />
      <div className="min-h-screen bg-gradient-to-b from-blue-50 to-white pb-24">
        <Header />
        <main className="pt-20 px-4 sm:px-6">
          <div className="max-w-2xl mx-auto">
            <h2 className="text-2xl sm:text-3xl font-bold text-gray-700 mb-2 text-center">友链</h2>
            <p className="text-gray-500 text-center mb-6">你的站，在这儿被人搜到</p>

            {/* 返回 —— 靠左，紧贴卡片上方（和 `/record` 表单里那个返回同一个位置） */}
            <div className="mb-3">
              <Link
                to="/record"
                className="inline-flex items-center gap-1.5 text-xs text-gray-400 hover:text-blue-600 transition-colors"
              >
                <FaArrowLeft className="w-2.5 h-2.5" />
                返回友链页
              </Link>
            </div>
            {!loading &&
              (rec ? (
                rec.verified ? (
                  <Registered rec={rec} onReset={reset} />
                ) : (
                  <Pending rec={rec} onVerified={setRec} />
                )
              ) : (
                <Empty />
              ))}
          </div>
        </main>
      </div>
    </>
  );
}
