import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { Header } from "@/components/generated/Header";
import { PageMeta } from "@/components/common/PageMeta";
import { SearchChat } from "@/components/search/SearchChat";
import { ResultCards } from "@/components/search/ResultCards";
import type { MatchResponse } from "@/lib/search";

export default function Home() {
  const { state } = useLocation();
  const example = typeof state?.example === "string" ? state.example : "";
  const [results, setResults] = useState<MatchResponse | null>(null);
  const resultsRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!results) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    resultsRef.current?.scrollIntoView({ behavior: reduced ? "instant" : "smooth", block: "start" });
  }, [results]);

  return (
    <>
      <PageMeta title="SuperOPCHub · 超级个体搜索" description="描述你的需求，AI 从个人网站和公开作品中帮你找合作伙伴。" />
      <Header />
      <main className="hub-search">
        <SearchChat initialQuery={example} onResults={setResults} />
        {results && <div ref={resultsRef} className="hub-results">
          <ResultCards data={results} />
        </div>}
      </main>
    </>
  );
}
