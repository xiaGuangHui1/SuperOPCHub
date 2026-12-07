/**
 * 首页 —— 对话式搜索。
 *
 * 梯度（和原版一致）：
 *   对话框（需求卡在**里面**） → 结果卡片在**对话框下方**
 * 设计稿：~/私人/思考/项目/SuperOPCHub-搜索设计-v1.md
 *
 * ⚠️ 用 `search/SearchChat`（同款的富消息版），**不动 `generated/ChatInterface`**。
 *    旧链路 `/api/chat-v2` 和旧组件原地保留，只是首页不再走。
 */

import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { FaHammer, FaChevronRight } from "react-icons/fa";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { SearchChat } from "@/components/search/SearchChat";
import { ResultCards } from "@/components/search/ResultCards";
import type { MatchResponse } from "@/lib/search";

export default function Home() {
  const [results, setResults] = useState<MatchResponse | null>(null);
  const resultsRef = useRef<HTMLDivElement>(null);

  // 结果在对话框下方，出结果时把用户带下去看一眼（否则他可能没发现）
  useEffect(() => {
    if (results) {
      resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [results]);

  return (
    <>
      <PageMeta
        title="Super OPC Hub - 搜索找到能胜任的人"
        description="说出你缺的那块，帮你找到能补上的 OPC 伙伴"
        keywords={["OPC", "搜索", "找人", "个人网站", "独立开发者", "设计师"]}
      />
      <div className="min-h-screen bg-gradient-to-b from-blue-50 to-white pb-20">
        <Header />
        <main className="pt-20 px-4 sm:px-6">
          <div className="text-center mb-8">
            <h2 className="text-3xl sm:text-4xl lg:text-5xl font-bold text-gray-700 mb-3 sm:mb-4 tracking-tight">
              Super OPC Hub
            </h2>
            <p className="text-gray-500 text-base sm:text-lg lg:text-xl max-w-2xl mx-auto font-medium px-2">
              请问你需要什么样的 OPC 伙伴？
            </p>
          </div>

          <SearchChat onResults={setResults} />

          {/* 结果区 —— 在对话框下方 */}
          <div ref={resultsRef} className="scroll-mt-24">
            {results && <ResultCards data={results} />}
          </div>

          {/* 网站墙**不在这里** —— 它挪到「我的」了。
              理由：墙的作用是"让想登记的人放下戒备"（人少时是正的），
              而首页是来找人的甲方看的 —— 人少时"只有 1 个"反而劝退。 */}

          {/* 「供需同体」的入口 —— 建站陪跑，和搜人是一件事的两面：
              用这个站建站的人，既是找人方、也是被找方。
              2026-10-13 加。 */}
          <Link
            to="/build"
            className="block max-w-3xl mx-auto mt-8 bg-white rounded-2xl shadow-xl border border-gray-100 p-5 hover:border-blue-300 transition-colors"
          >
            <div className="flex items-center gap-4">
              <div className="w-11 h-11 rounded-xl bg-gradient-to-br from-blue-500 to-blue-600 flex items-center justify-center flex-shrink-0">
                <FaHammer className="w-5 h-5 text-white" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="font-semibold text-gray-800 text-sm sm:text-base">
                  还没有自己的网站？
                </p>
                <p className="text-xs sm:text-sm text-gray-500 mt-0.5">
                  「被找到」的前提，是先有一个能被找到的地方 —— 我带你做一个。
                </p>
              </div>
              <FaChevronRight className="w-4 h-4 text-gray-300 flex-shrink-0" />
            </div>
          </Link>
        </main>
      </div>
    </>
  );
}
