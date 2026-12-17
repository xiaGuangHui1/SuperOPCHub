import { useEffect, useState } from "react";
import { ArrowDown, ArrowRight, ChevronDown, MessagesSquare, RotateCcw } from "lucide-react";

const api = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

type Replay = { case: string; original: string[]; candidate: string[] };
type Summary = {
  policy: string;
  report: null | {
    day: string;
    searches: number;
    empty: number;
    errors: number;
    votes: number;
    eligible: boolean;
    replay: { holdout: number; baseline: number; candidate: number; regressions: number };
    proposals: string[];
  };
};

async function read<T>(path: "replay" | "report", signal: AbortSignal): Promise<T> {
  const response = await fetch(`${api}/api/evolution/${path}`, { cache: "no-store", signal });
  if (!response.ok) throw new Error("暂时无法读取");
  return response.json();
}

// Snapshot of the four fictional scenarios from services/evolve/lab.py demo().
const sites = ["青松工作室", "林间设计", "小岛视觉", "点阵创意"];
const samples: Replay[] = [
  { case: "同一浏览器两次说不相关", original: sites, candidate: sites },
  { case: "两个浏览器都说不相关", original: sites, candidate: [...sites.slice(1), sites[0]] },
  { case: "换个需求，找前端开发", original: sites, candidate: sites },
  { case: "新增一条符合需求的反馈", original: sites, candidate: sites },
];

const scenarios = [
  {
    prompt: "找标志设计师时，有人在同一浏览器里给青松工作室点了两次「不相关」。",
    why: "同一需求下，同一浏览器的重复反馈只算一次。",
  },
  {
    prompt: "还是找标志设计师，这次两个不同的浏览器都把青松工作室标为「不相关」。",
    why: "对同一个需求，两个浏览器都反馈不相关，也没有人认为它符合需求。",
  },
  {
    prompt: "换成找前端开发。青松工作室之前收到的两条「不相关」都来自标志设计的搜索。",
    why: "设计和开发是两种需求。设计方面的反馈不会改变开发方面的排序。",
  },
  {
    prompt: "回到标志设计。已有两条「不相关」，第三个浏览器却认为青松工作室「符合需求」。",
    why: "这一组反馈里有人认为它符合需求，模拟规则会保留原有位置。",
  },
];

function Report() {
  const [data, setData] = useState<Summary | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    read<Summary>("report", controller.signal).then(value => {
      if (!value || !("report" in value) || (value.report && !value.report.replay)) throw new Error();
      if (!controller.signal.aborted) setData(value);
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true);
    });
    return () => controller.abort();
  }, [attempt]);

  if (failed) return (
    <p role="status">暂时无法读取汇总报告。
      <button type="button" onClick={() => { setFailed(false); setAttempt(n => n + 1); }}>重新加载</button>
    </p>
  );
  if (!data) return <p role="status">正在读取报告…</p>;
  if (!data.report) return <p role="status">还没有生成首份报告。</p>;
  const r = data.report;
  const s = r.replay;
  return (
    <>
      <p>{r.day} · 当前使用{data.policy === "original" ? "原排序" : data.policy}</p>
      <dl>
        {Object.entries({ 搜索请求: r.searches, 无结果: r.empty, 失败: r.errors, 有效反馈: r.votes }).map(([label, count]) =>
          <div key={label}><dt>{label}</dt><dd>{count}</dd></div>,
        )}
      </dl>
      <p>用 {s.holdout} 条未参与制定规则的反馈做对照，原排序符合 {s.baseline} 条，模拟排序符合 {s.candidate} 条，其中 {s.regressions} 条表现更差。{r.eligible ? "已达到人工审核门槛。" : "暂未达到启用门槛。"}</p>
      <p>把符合需求的站点排进前三，或把不相关的站点排到前三之外，算一次符合反馈。这项比较无法说明实际合作率是否提高。</p>
      <ul>{r.proposals?.map(idea => <li key={idea}>{idea}</li>)}</ul>
    </>
  );
}

export function RankingDemo() {
  const [rows, setRows] = useState(samples);
  const [index, setIndex] = useState(0);
  const [answer, setAnswer] = useState<boolean | null>(null);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    read<Replay[]>("replay", controller.signal).then(data => {
      // The descriptions belong to these four scenarios only.
      if (!controller.signal.aborted && data.length === samples.length && data.every((item, i) =>
        item.case === samples[i].case && item.original[0] === sites[0] && item.candidate.length === sites.length,
      )) setRows(data);
    }).catch(() => { /* Local replay stays available without the API. */ });
    return () => controller.abort();
  }, []);

  const row = rows[index];
  const revealed = answer !== null;
  const down = row.original[0] !== row.candidate[0];
  const last = index + 1 === rows.length;

  return (
    <section id="feedback" className="about-feedback" aria-labelledby="feedback-title">
      <h2 id="feedback-title"><MessagesSquare aria-hidden />我的反馈会改变搜索结果吗？</h2>
      <p>点一次「不相关」不会直接降低排名。系统会比较同一需求下的多条反馈，模拟调整顺序。新规则要经过测试和人工审核，才会用于站内搜索。</p>
      <div className="about-demo">
        <div className="about-decision">
          <div aria-live="polite">
            <p className="about-label">模拟排序 · 第 {index + 1} / {rows.length} 例</p>
            <h3 id="case">{scenarios[index].prompt}</h3>
            {!revealed && <p>你觉得青松工作室该往后排吗？</p>}
            {revealed && <p id="result"><strong>{answer === down ? "判断一致。" : "模拟结果和你的判断不同。"}{down ? "移到第 4 位。" : "保留第 1 位。"}</strong>{scenarios[index].why}</p>}
          </div>
          <div className="about-actions">
            {!revealed ? (
              <>
                <button className="hub-outline" id="down" type="button" onClick={() => setAnswer(true)}>往后排 <ArrowDown size={16} aria-hidden /></button>
                <button className="hub-outline" id="keep" type="button" onClick={() => setAnswer(false)}>保持原位</button>
              </>
            ) : (
              <button id="more" className="hub-cta" type="button" onClick={() => {
                setIndex(last ? 0 : index + 1);
                setAnswer(null);
              }}>
                {last ? <>再试一次 <RotateCcw size={16} aria-hidden /></> : <>下一例 <ArrowRight size={16} aria-hidden /></>}
              </button>
            )}
          </div>
          <small>站点均为虚构。选择只在本页显示，不会提交。</small>
        </div>
        <div className="about-ranking">
          <p>{revealed ? "模拟排序结果" : "当前排序"}</p>
          <ol id={revealed ? "after" : "base"}>
            {(revealed ? row.candidate : row.original).map((name, n) => (
              <li key={name} className={name === row.original[0] ? "is-subject" : ""}>
                <span>{n + 1}</span>{name}
                {revealed && name === row.original[0] && <small>{down ? "↓ 3 位" : "不变"}</small>}
              </li>
            ))}
          </ol>
        </div>
      </div>
      <details className="about-report" onToggle={event => setExpanded(event.currentTarget.open)}>
        <summary>查看近 30 天的搜索反馈与排序评估 <ChevronDown size={18} aria-hidden /></summary>
        {expanded && <Report />}
        <p>统计范围包括未设筛选条件的站内搜索第一页和流式智能搜索。实验库用带密钥的摘要记录查询和站点，每天清理超过 30 天的明细。提交真实反馈时，浏览器会保存一个随机标识来识别重复反馈。不同标识不一定代表不同的人。</p>
      </details>
    </section>
  );
}
