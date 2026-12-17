import { ArrowDown, ArrowRight, BadgeCheck, ChevronDown, CodeXml, RefreshCw, Image as ImageIcon, PenTool, Search } from "lucide-react";
import { Link } from "react-router-dom";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { RankingDemo } from "@/components/search/RankingDemo";
import "./about.css";

const example = "给咖啡店设计一个标志，找做过餐饮品牌的设计师";

function WebIllustration() {
  return (
    <svg className="about-web" viewBox="0 0 520 390" aria-hidden="true" fill="none">
      <defs>
        <linearGradient id="web-line" x1="0" y1=".2" x2="1" y2=".7">
          <stop stopColor="#6fbaff" /><stop offset=".55" stopColor="#8a88f9" />
          <stop offset="1" stopColor="#cdadff" />
        </linearGradient>
        <radialGradient id="web-sky">
          <stop stopColor="#5869e6" stopOpacity=".5" /><stop offset="1" stopColor="#303687" stopOpacity="0" />
        </radialGradient>
        <radialGradient id="web-globe" cx=".48" cy=".45" r=".55">
          <stop stopColor="#141833" stopOpacity=".4" />
          <stop offset=".81" stopColor="#24377b" stopOpacity=".18" />
          <stop offset="1" stopColor="#849aff" stopOpacity=".32" />
        </radialGradient>
        <linearGradient id="web-window" x2=".9" y2="1">
          <stop stopColor="#2e467d" /><stop offset=".48" stopColor="#182148" /><stop offset="1" stopColor="#271c4c" />
        </linearGradient>
        <pattern id="web-stars" width="18" height="18" patternUnits="userSpaceOnUse">
          <circle cx="2" cy="2" r=".85" fill="#c1caff" opacity=".22" />
        </pattern>
        <radialGradient id="web-point">
          <stop stopColor="#fff" /><stop offset=".26" stopColor="#a9cbff" />
          <stop offset="1" stopColor="#537bff" stopOpacity="0" />
        </radialGradient>
      </defs>
      <ellipse cx="260" cy="195" rx="260" ry="195" fill="url(#web-sky)" />
      <ellipse cx="260" cy="195" rx="239" ry="174" fill="url(#web-stars)" />
      <g transform="translate(260 195)" stroke="url(#web-line)">
        <ellipse rx="238" ry="97" transform="rotate(-22)" opacity=".78" />
        <ellipse rx="234" ry="97" transform="rotate(20)" opacity=".72" strokeDasharray="2 5" />
        <ellipse rx="209" ry="142" transform="rotate(-38)" opacity=".38" strokeDasharray="1 5" />
        <g transform="rotate(18)">
          <circle r="136" fill="url(#web-globe)" />
          {Array.from({ length: 13 }, (_, i) => (
            <ellipse key={i} rx={136 * Math.sin((i + 1) * Math.PI / 28)} ry="136" opacity=".4" />
          ))}
          {Array.from({ length: 25 }, (_, i) => {
            const a = (i - 12) * Math.PI / 26;
            return <ellipse key={i} cy={Math.sin(a) * 134} rx={Math.cos(a) * 136}
              ry={Math.cos(a) * 22} opacity=".34" />;
          })}
        </g>
      </g>
      {[[43, 295], [139, 94], [308, 49], [472, 90], [390, 293], [215, 339]].map(([x, y]) =>
        <circle key={x} cx={x} cy={y} r="9" fill="url(#web-point)" />,
      )}
      <g transform="translate(161 126) rotate(-7 99 69)">
        <rect x="8" y="9" width="198" height="138" rx="19" fill="#14183c" stroke="#7379e9" />
        <rect width="198" height="138" rx="19" fill="url(#web-window)" stroke="url(#web-line)" strokeWidth="2" />
        <path d="M1 32H197" stroke="#99b1ff" opacity=".4" />
        {[19, 30, 41].map(x => <circle key={x} cx={x} cy="17" r="3" fill="#bbd8ff" />)}
        <circle cx="51" cy="85" r="32" fill="#7485ff" fillOpacity=".2" stroke="#829ffc" />
        <circle cx="51" cy="76" r="11" fill="#d1e9ff" />
        <path d="M30 105c4-21 38-21 42 0a29 29 0 0 1-42 0" fill="url(#web-line)" />
        <rect x="99" y="66" width="59" height="8" rx="4" fill="#d2dfff" />
        <rect x="99" y="85" width="79" height="5" rx="2.5" fill="#a4b1ef" />
        <rect x="99" y="99" width="61" height="5" rx="2.5" fill="#8f97d7" />
      </g>
      {[
        { Icon: CodeXml, x: 70, y: 155, angle: -10 },
        { Icon: PenTool, x: 423, y: 126, angle: 12 },
        { Icon: ImageIcon, x: 367, y: 310, angle: -6 },
      ].map(({ Icon, x, y, angle }) => (
        <g key={x} transform={`translate(${x} ${y}) rotate(${angle})`}>
          <rect x="-26" y="-26" width="52" height="52" rx="14" stroke="url(#web-line)" fill="url(#web-window)" />
          <Icon x="-13" y="-13" size={26} strokeWidth={1.65} color="#d8e4ff" />
        </g>
      ))}
    </svg>
  );
}

function Evolution() {
  const steps = [
    ["发现问题", "系统每天汇总哪些搜索没有结果、哪些请求失败，以及哪些网站被标为「不相关」或「证据不足」。"],
    ["尝试新办法", "找不到人时，可以在离线实验中扩大搜索范围。找错人时，可以调整技能和作品在排序中的权重。"],
    ["用其他案例检验", "系统先用一批案例挑选方案，再用没参与挑选的案例比较新旧结果，看哪些变好了，哪些反而变差了。"],
    ["人工决定是否启用", "通过测试的方案交给人复核，检查有没有误伤其他站点。未经批准，线上排序保持不变。"],
  ];
  return (
    <section className="about-feedback about-evolution" id="evolution" aria-labelledby="evolution-title">
      <h2 id="evolution-title"><RefreshCw aria-hidden />SuperOPCHub 如何自进化？</h2>
      <p>假设你给咖啡店找设计师，排在前面的却是一篇讲咖啡的文章。系统能从这类失误中学习，试着让真正做过餐饮品牌设计的人排得更靠前。</p>
      <ol className="evolution-steps">
        {steps.map(([title, text], i) => (
          <li key={title}><span aria-hidden="true">0{i + 1}</span><h3>{title}</h3><p>{text}</p></li>
        ))}
      </ol>
      <details className="about-report">
        <summary>AI 怎么提出新办法，又怎么知道自己错了？<ChevronDown size={18} aria-hidden /></summary>
        <p>在离线实验中，AI 可以根据案例的数字特征提出新的排序公式。程序逐条计算结果，把排错的例子交给 AI 再改一次。系统还可以参考公开的检索研究，测试不同的排序方法。</p>
        <p>连「怎样算找对了」也要检验。比如，网页提到咖啡，不代表作者设计过咖啡品牌。系统会尝试逐项核对同一个人的作品，区分有证据、证据冲突和暂时无法确认的条件。这些实验只生成供人审核的报告。</p>
      </details>
      <details className="about-report">
        <summary>用户反馈要满足什么条件，才可能改变排名？<ChevronDown size={18} aria-hidden /></summary>
        <p>对同一个搜索需求和站点，每个浏览器标识只算最近一次相关性反馈。至少两个标识都选了「不相关」，且没有正面反馈，系统才会尝试把这个站点往后排。换个需求，排名不受这条规则影响。</p>
        <p>系统会用至少 20 条未参与制定规则的反馈做对照。新排序的前三名要更符合反馈，原本排对的案例不能变差，每条新规则也都要有改善的例子，才会交给人审核。</p>
        <p>审核通过后，这类规则只影响站内搜索，可以提前撤回，并在报告生成 7 天后自动失效。排名更符合反馈，也不代表双方一定能达成合作。</p>
      </details>
      <Link className="evolution-jump" to="/about#feedback">试试下面的排序演示 <ArrowDown size={16} aria-hidden /></Link>
    </section>
  );
}

export function Component() {
  return (
    <>
      <PageMeta title="产品介绍 · SuperOPCHub" description="通过个人网站和公开作品找合作伙伴，认证自己的网站，了解 SuperOPCHub 如何从搜索反馈和离线实验中自进化。" />
      <div className="about-page">
        <Header />
        <main className="about-main">
          <section className="about-hero" aria-labelledby="about-title">
            <div className="about-lead">
              <p className="about-label">SuperOPCHub 是什么？</p>
              <h1 id="about-title">从作品里，<span>找到对的人</span></h1>
              <p>SuperOPCHub 是一款帮你找合作伙伴的 AI 搜索引擎。说出你要做的事，它会从个人网站和公开作品中寻找做过类似项目的人。</p>
              <p>你和对方直接联系。平台不抽佣，不卖排名。</p>
              <div className="about-actions">
                <Link className="hub-cta" to="/">开始找人 <ArrowRight size={17} aria-hidden /></Link>
                <Link className="hub-outline" to="/record">认证我的网站</Link>
                <Link to="/about#evolution" className="evolution-jump">如何自进化 <ArrowDown size={16} aria-hidden /></Link>
              </div>
            </div>
            <WebIllustration />
          </section>
          <div className="about-paths">
            <section>
              <h2><Search aria-hidden />怎么找到合适的人？</h2>
              <ol>
                <li><strong>说出需求</strong><p>「{example}」</p></li>
                <li><strong>确认你在找谁</strong><p>AI 会整理需求。你可以补充条件、修改关键词，再确认搜索。</p></li>
                <li><strong>看作品，直接联系</strong><p>从结果里点进对方的网站，核对作品和经历，觉得合适就按网站上的联系方式沟通。</p></li>
              </ol>
              <Link to="/" state={{ example }} className="about-link">用这个例子试试 <ArrowRight size={16} aria-hidden /></Link>
            </section>
            <section>
              <h2><BadgeCheck aria-hidden />怎么让别人找到我？</h2>
              <ol>
                <li><strong>把作品放在自己的网站上</strong><p>公开作品有机会被搜到。写清项目经历和联系方式。</p></li>
                <li><strong>提交网址</strong><p>登录后，填写网址和合作方向。作品由你自己管理。</p></li>
                <li><strong>验证网站归属</strong><p>把认证徽章加到网站上，发布后回来点验证。通过后，你的站点会出现在<Link to="/certified">认证站点</Link>里。</p></li>
              </ol>
              <Link to="/build" className="about-link">还没有网站？看建站教程 <ArrowRight size={16} aria-hidden /></Link>
            </section>
          </div>
          <Evolution />
          <RankingDemo />
        </main>
      </div>
    </>
  );
}
