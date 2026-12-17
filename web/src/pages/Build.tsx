// 建站陪跑页。
// 左边：10 步清单（做到哪勾到哪）。右边：AI 助教，知道你在哪一步。
// 进度存 localStorage；对话线程按步骤分开，切换不丢。本地自用，无登录。

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { FaComments, FaListOl, FaArrowLeft } from "react-icons/fa";
import { Header } from "@/components/generated/Header";
import { PageMeta } from "@/components/common/PageMeta";
import { BuildChat } from "@/components/build/BuildChat";
import { StepList } from "@/components/build/StepList";
import { Progress } from "@/components/ui/progress";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchBuildSteps, type BuildChatMessage, type BuildStep } from "@/lib/build";

const PROGRESS_KEY = "build_progress_v1";

// 每步的开场提问建议。拿不准的步骤给通用两条，不编造具体案情。
const SUGGESTIONS: Record<string, string[]> = {
  dns: ["解析加好了但打不开，怎么判断是哪的问题？", "怎么确认我填的是公网 IP 不是内网 IP？"],
  icp: ["备案要准备哪些材料？", "备案期间我的域名能用吗？"],
};
const GENERIC_SUGGESTIONS = ["这一步我卡住了，不知道从哪开始", "怎么确认这步做对了？"];

function loadProgress(): Record<string, boolean> {
  try {
    const raw = localStorage.getItem(PROGRESS_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as { done?: string[] };
    return Object.fromEntries((parsed.done ?? []).map((id) => [id, true]));
  } catch {
    return {};
  }
}

function saveProgress(doneMap: Record<string, boolean>) {
  try {
    localStorage.setItem(
      PROGRESS_KEY,
      JSON.stringify({ done: Object.keys(doneMap).filter((k) => doneMap[k]), updatedAt: Date.now() }),
    );
  } catch {
    // localStorage 不可用（隐私模式等）时静默跳过，页面照常工作
  }
}

export default function Build() {
  const [load, setLoad] = useState<"loading" | "error" | "ready">("loading");
  const [error, setError] = useState("");
  const [steps, setSteps] = useState<BuildStep[]>([]);
  const [activeId, setActiveId] = useState("");
  const [doneMap, setDoneMap] = useState<Record<string, boolean>>({});
  const [threads, setThreads] = useState<Record<string, BuildChatMessage[]>>({});
  const [pane, setPane] = useState<"steps" | "chat">("steps");

  const fetchSteps = async () => {
    setLoad("loading");
    setError("");
    try {
      const doc = await fetchBuildSteps();
      setSteps(doc.steps);
      setActiveId(doc.steps[0]?.id ?? "");
      setDoneMap(loadProgress());
      setLoad("ready");
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载失败");
      setLoad("error");
    }
  };

  useEffect(() => {
    fetchSteps();
  }, []);

  const toggleDone = (id: string) => {
    setDoneMap((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      saveProgress(next);
      return next;
    });
  };

  const resetProgress = () => {
    setDoneMap({});
    saveProgress({});
  };

  const finished = steps.filter((s) => doneMap[s.id]).length;
  const activeStep = steps.find((s) => s.id === activeId) ?? steps[0];
  const activeMsgs = threads[activeId] ?? [];

  const setMessages = (msgs: BuildChatMessage[]) => {
    setThreads((prev) => ({ ...prev, [activeId]: msgs }));
  };

  const handleAsk = (id: string) => {
    setActiveId(id);
    setPane("chat");
  };

  return (
    <>
      <PageMeta title="建站陪跑 - Super OPC Hub" description="一步一步，把个人网站从 0 做到上线" />
      <div className="hub-workspace flex flex-col">
        <Header />

        {/* 进度 + 移动端分段切换 */}
        <div className="flex-shrink-0 pt-16 sm:pt-20 px-4 sm:px-6 pb-2">
          <div className="max-w-7xl mx-auto">
            <div className="hub-build-progress flex items-center gap-3">
              {/* ⚠️ 建站不在底部 tab 里了，所以这一页得自己给返回 ——
                  否则进来之后只能靠浏览器后退。
                  ⚠️ 指向 `/record`（友链页）而不是 `/my-site`：
                  正在建站的人**还没站**，去"我的友链状态"那页没意义。
                  `/record` 是他真正的入口（第一个按钮「建站教程」）。 */}
              <Link
                to="/me"
                className="flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground whitespace-nowrap transition-colors"
              >
                <FaArrowLeft className="w-2.5 h-2.5" />
                返回
              </Link>
              <Progress value={steps.length ? (finished / steps.length) * 100 : 0} aria-label="建站进度" className="h-1.5 flex-1" />
              <span className="text-xs text-muted-foreground whitespace-nowrap">
                已完成 {finished}/{steps.length}
              </span>
              <button
                onClick={resetProgress}
                className="text-xs text-muted-foreground hover:text-secondary-foreground whitespace-nowrap"
              >
                重置
              </button>
            </div>

            {/* 移动端一次只看一屏；桌面端两栏并排，这个切换器隐藏 */}
            <div className="lg:hidden mt-2 grid grid-cols-2 gap-1 p-1 bg-secondary rounded-xl">
              <button
                onClick={() => setPane("steps")}
                className={`flex items-center justify-center gap-2 py-2 text-xs font-medium rounded-lg transition-colors ${
                  pane === "steps" ? "bg-card text-primary shadow-sm" : "text-muted-foreground"
                }`}
              >
                <FaListOl /> 步骤 {finished}/{steps.length}
              </button>
              <button
                onClick={() => setPane("chat")}
                className={`flex items-center justify-center gap-2 py-2 text-xs font-medium rounded-lg transition-colors ${
                  pane === "chat" ? "bg-card text-primary shadow-sm" : "text-muted-foreground"
                }`}
              >
                <FaComments /> 问助教
              </button>
            </div>
          </div>
        </div>

        {/* 主体 */}
        <main className="flex-1 min-h-0 max-w-7xl w-full mx-auto px-0 sm:px-6 lg:pb-3">
          {load === "loading" && (
            <div className="px-4 sm:px-0 space-y-3 pt-4">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-14 w-full rounded-xl" />
              ))}
            </div>
          )}

          {load === "error" && (
            <div className="px-4 sm:px-0 pt-10 text-center">
              <p className="text-sm text-red-300 mb-1">加载步骤失败</p>
              <p className="text-xs text-muted-foreground mb-4 break-all">{error}</p>
              <p className="text-xs text-muted-foreground mb-4">请检查网络连接，稍后再试。</p>
              <Button onClick={fetchSteps}>重试</Button>
            </div>
          )}

          {load === "ready" && activeStep && (
            <div className="h-full lg:grid lg:grid-cols-[400px_minmax(0,1fr)] lg:gap-4">
              {/* 左：步骤清单 */}
              <section
                className={`h-full overflow-y-auto bg-card lg:rounded-2xl lg:shadow-sm lg:border lg:border-border ${
                  pane === "steps" ? "block" : "hidden lg:block"
                }`}
              >
                <StepList
                  steps={steps}
                  activeId={activeId}
                  done={doneMap}
                  onSelect={setActiveId}
                  onToggleDone={toggleDone}
                  onAsk={handleAsk}
                />
              </section>

              {/* 右：助教对话 */}
              <section
                className={`h-full lg:rounded-2xl lg:shadow-sm lg:border lg:border-border overflow-hidden ${
                  pane === "chat" ? "block" : "hidden lg:block"
                }`}
              >
                <BuildChat
                  stepId={activeStep.id}
                  stepTitle={activeStep.title}
                  messages={activeMsgs}
                  onMessagesChange={setMessages}
                  suggestions={SUGGESTIONS[activeStep.id] ?? GENERIC_SUGGESTIONS}
                />
              </section>
            </div>
          )}
        </main>
      </div>
    </>
  );
}
