import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, BadgeCheck, Globe2, Search } from "lucide-react";
import { hostOf } from "@/components/search/ResultCards";
import { fetchWall } from "@/lib/api";
import type { PublicProfile } from "@/lib/mySite";

export function SiteWall() {
  const [items, setItems] = useState<PublicProfile[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [filter, setFilter] = useState("");

  useEffect(() => {
    if (state !== "loading") return;
    let active = true;
    fetchWall().then(data => {
      if (!active) return;
      setItems(data.filter(p => p.verified));
      setState("ready");
    }).catch(() => { if (active) setState("error"); });
    return () => { active = false; };
  }, [state]);

  const query = filter.trim().toLowerCase();
  const list = items.filter(p => [p.name, p.url, p.looking_for].join(" ").toLowerCase().includes(query));

  return (
    <section className="hub-sites" aria-label="已验证的个人网站">
      <div className="hub-sites-heading">
        <h2>站点目录 {state === "ready" && <span>{list.length}</span>}</h2>
        {items.length > 0 && <label>
          <Search size={17} aria-hidden />
          <input type="search" value={filter} onChange={e => setFilter(e.target.value)}
            placeholder="搜索站点或合作方向" aria-label="搜索站点或合作方向" />
        </label>}
      </div>
      <div role="status">
        {state === "loading" && <p>正在读取站点…</p>}
        {state === "error" && <p>暂时无法读取站点。<button type="button" onClick={() => setState("loading")}>重新加载</button></p>}
        {state === "ready" && !items.length && <p>暂时还没有认证站点。</p>}
        {items.length > 0 && !list.length && <p>没有匹配的站点。<button type="button" onClick={() => setFilter("")}>清除筛选</button></p>}
      </div>
      <div className="hub-site-list">
        {list.map(p => <Link key={p.id} to={`/p/${p.id}`}>
          <div className="hub-site-name">
            <Globe2 size={22} aria-hidden /><h3>{p.name || hostOf(p.url)}</h3>
            <BadgeCheck size={17} aria-label="已验证" /><ArrowUpRight size={18} aria-hidden />
          </div>
          <p>{hostOf(p.url)}</p>
          {p.looking_for && <div className="hub-intent">{p.looking_for}</div>}
        </Link>)}
      </div>
    </section>
  );
}
