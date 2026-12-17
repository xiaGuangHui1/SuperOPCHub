import { ArrowUpRight } from "lucide-react";
import { Link } from "react-router-dom";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { SiteWall } from "@/components/wall/SiteWall";

function OrbitArt() {
  return (
    <svg className="hub-orbit" viewBox="0 0 460 300" aria-hidden="true" fill="none">
      <defs>
        <linearGradient id="arc" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#82cfff" /><stop offset=".52" stopColor="#7074ed" />
          <stop offset="1" stopColor="#eed9ff" />
        </linearGradient>
      </defs>
      <g transform="translate(232 150) rotate(-30)" stroke="url(#arc)">
        {Array.from({ length: 25 }, (_, n) => (
          <ellipse key={n} rx={62 + n * 5.5} ry={100 - n * 2.7}
            transform={`rotate(${n * 3 - 38})`} opacity={.26 + n * .023} />
        ))}
        <ellipse rx="226" ry="118" strokeDasharray="1 5" opacity=".7" />
        <circle cx="0" cy="118" r="4" fill="white" />
        <circle cx="147" cy="-90" r="3" fill="white" />
      </g>
    </svg>
  );
}

export default function Certified() {
  return (
    <>
      <PageMeta title="认证站点 · SuperOPCHub" description="从经过站主验证的个人网站认识合作伙伴。" />
      <div className="hub-page">
        <Header />
        <main className="hub-directory">
          <div className="hub-directory-title">
            <OrbitArt />
            <h1>认证站点</h1>
            <p>从一个网站，认识它背后的人。<br />这里的站点都由站主主动提交并验证。</p>
            <Link to="/record" className="hub-cta">认证我的网站 <ArrowUpRight size={17} aria-hidden /></Link>
          </div>
          <SiteWall />
        </main>
      </div>
    </>
  );
}
