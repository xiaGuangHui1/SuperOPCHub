/**
 * 网站墙 —— 展示**已经登记并验证过**的网站。
 *
 * ⭐ **三种状态是核心**（不是"还没做完"）：
 *
 *      0 个     空态：邀请 ——「这里还是空的，第一个可以是你」
 *      1-3 个   静态平铺 +「你来就是第 N 个」
 *               （人少时滚动很怪：一张卡片在那儿滑来滑去）
 *      4+ 个    横向无缝轮播
 *
 * ⚠️ 只列 verified 的（后端 `/api/wall` 就只给这些）。
 *    抓来的那 1550 条**不在里面** —— 他们不知道自己在池子里，不能上墙。
 *
 * ⚠️ 它现在的用途**主要不是"让访客觉得热闹"**（那要人多了才成立），
 *    而是【站主主动去谈人时的谈资】：诚实（不假装人多）、可截图、有邀请感。
 *    ——所以「你来就是第 N 个」这个写法是有意的：**把「少」变成卖点**。
 */

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { FaCheckCircle, FaGlobe, FaArrowRight } from "react-icons/fa";
import { Button } from "@/components/ui/button";
import { hostOf } from "@/components/search/ResultCards";
import { fetchWall } from "@/lib/api";
import type { PublicProfile } from "@/lib/mySite";

/** 无缝滚动动画 —— 靠"内容复制一份 + 滚 50%"实现，不用库 */
const MARQUEE_CSS = `
@keyframes opc-wall-scroll {
  from { transform: translateX(0); }
  to   { transform: translateX(-50%); }
}
@media (prefers-reduced-motion: reduce) {
  .opc-wall-track { animation: none !important; }
}
`;

function WallCard({ p }: { p: PublicProfile }) {
  return (
    <Link
      to={`/p/${p.id}`}
      className="block w-56 flex-shrink-0 bg-white rounded-xl border border-gray-100 shadow-sm p-4 hover:border-blue-200 hover:shadow-md transition-all"
    >
      <div className="flex items-center gap-1.5 mb-2">
        <FaGlobe className="w-3 h-3 text-gray-300 flex-shrink-0" />
        <span className="text-sm font-medium text-gray-800 truncate">{hostOf(p.url)}</span>
        {p.verified && <FaCheckCircle className="w-3 h-3 text-green-500 flex-shrink-0" />}
      </div>
      {p.looking_for ? (
        <p className="text-xs text-gray-500 leading-relaxed line-clamp-2">「{p.looking_for}」</p>
      ) : (
        <p className="text-xs text-gray-300 leading-relaxed">（还没写）</p>
      )}
    </Link>
  );
}

export function SiteWall() {
  const [items, setItems] = useState<PublicProfile[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchWall()
      .then(setItems)
      .catch(() => setItems([])) // 读不到就当空的 —— 墙不是关键路径，不该因为它报错
      .finally(() => setLoading(false));
  }, []);

  if (loading) return null;

  const n = items.length;
  const many = n >= 4;

  return (
    <section className="w-full max-w-3xl mx-auto mt-8">
      <style>{MARQUEE_CSS}</style>

      <div className="text-center mb-4">
        <h3 className="text-lg sm:text-xl font-bold text-gray-800">网站墙</h3>
        <p className="text-gray-500 text-xs sm:text-sm mt-1">
          {n === 0
            ? "这里还是空的"
            : many
              ? `已经有 ${n} 个站挂在这里了`
              : "刚开张 —— 你来就是下一个"}
        </p>
      </div>

      {n === 0 ? (
        // ── 空态：**不假装**，直接邀请 ──────────────────
        <div className="bg-white rounded-2xl border border-dashed border-gray-200 p-8 text-center">
          <p className="text-sm text-gray-600 mb-1.5">
            这里还是空的。 <strong className="text-gray-800">第一个可以是你。</strong>
          </p>
          <p className="text-xs text-gray-400 mb-5 leading-relaxed">
            加了友链，你的站就会出现在这儿 ——
            <br />
            也出现在别人搜人的结果里。
          </p>
          <Link to="/record">
            <Button className="bg-blue-500 hover:bg-blue-600 text-white gap-2">
              加一条友链 <FaArrowRight className="w-3 h-3" />
            </Button>
          </Link>
        </div>
      ) : many ? (
        // ── 4 个以上：横向无缝轮播（悬停暂停）─────────────────
        <div className="overflow-hidden group [mask-image:linear-gradient(to_right,transparent,black_8%,black_92%,transparent)]">
          <div
            className="opc-wall-track flex gap-4 w-max group-hover:[animation-play-state:paused]"
            style={{ animation: "opc-wall-scroll 40s linear infinite" }}
          >
            {[...items, ...items].map((p, i) => (
              <WallCard key={`${p.id}-${i}`} p={p} />
            ))}
          </div>
        </div>
      ) : (
        // ── 1-3 个：静态平铺（人少时滚动很怪）───────────────
        <div className="flex flex-wrap gap-4 justify-center">
          {items.map((p) => (
            <WallCard key={p.id} p={p} />
          ))}
        </div>
      )}
    </section>
  );
}
