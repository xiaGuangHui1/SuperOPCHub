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
        title="Super OPC Hub - 找合作"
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
          <div className="mt-3 text-center text-sm text-teal-700"><a href="/evolution.html">搜索如何从反馈中学习 →</a></div>

          {/* 结果区 —— 在对话框下方 */}
          <div ref={resultsRef} className="scroll-mt-24">
            {results && <ResultCards data={results} />}
          </div>

          {/* 网站墙**不在这里** —— 它挪到「我的」了。
              理由：墙的作用是"让想登记的人放下戒备"（人少时是正的），
              而首页是来找人的甲方看的 —— 人少时"只有 1 个"反而劝退。 */}

          {/* ⚠️ 2026-12-10：删掉「还没有自己的网站？」建站引导卡。
              建站已经在底部第一个 tab，首页不必再重复一次入口。 */}
        </main>
      </div>
    </>
  );
}
