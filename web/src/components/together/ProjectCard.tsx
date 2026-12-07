/**
 * 项目卡片 —— 「同行」上的一张卡。
 *
 * ⭐ 排列顺序是想过的：
 *    这是什么 → 现在到哪了 → **卡在哪** → 怎么加入
 *
 *    「卡在哪」放在**最显眼**的位置、单独一块 —— 因为它是这张卡唯一的邀请。
 *    （「我在做什么」是简历，「我卡在哪」才是邀请。）
 */

import { FaExternalLinkAlt } from "react-icons/fa";
import { motion } from "framer-motion";
import { hostOf } from "@/components/search/ResultCards";
import type { Project } from "@/lib/projects";

interface ProjectCardProps {
  p: Project;
  index: number;
}

export function ProjectCard({ p, index }: ProjectCardProps) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: index * 0.06 }}
      className="bg-white rounded-2xl shadow-lg border border-gray-100 p-5 sm:p-6"
    >
      <h3 className="font-bold text-gray-900 text-lg sm:text-xl mb-4">{p.name}</h3>

      {p.what && (
        <div className="mb-4">
          <p className="text-[11px] font-semibold text-gray-400 mb-1">这是什么</p>
          <p className="text-sm text-gray-700 leading-relaxed whitespace-pre-line">{p.what}</p>
        </div>
      )}

      {p.where && (
        <div className="mb-4">
          <p className="text-[11px] font-semibold text-gray-400 mb-1">现在到哪了</p>
          <p className="text-sm text-gray-600 leading-relaxed whitespace-pre-line">{p.where}</p>
        </div>
      )}

      {/* ⭐ 卡在哪 —— 这张卡唯一的邀请，做得最显眼 */}
      {p.stuck && (
        <div className="bg-amber-50 border border-amber-100 rounded-xl px-4 py-3 mb-4">
          <p className="text-[11px] font-semibold text-amber-700 mb-1">卡在哪</p>
          <p className="text-sm text-amber-900 leading-relaxed whitespace-pre-line font-medium">
            {p.stuck}
          </p>
        </div>
      )}

      {p.join && (
        <div className="mb-4">
          <p className="text-[11px] font-semibold text-gray-400 mb-1">怎么加入</p>
          <p className="text-sm text-gray-700">{p.join}</p>

          {/* ⭐ 怎么联系他 —— 看完想加入的人，得知道找谁。
              ⚠️ 邮箱是从他给的链接上读的，不是他填的。 */}
          <div className="mt-2">
            {p.emails?.length ? (
              <p className="text-sm">
                <span className="text-[11px] text-gray-400">联系他：</span>
                {p.emails.map((e) => (
                  <a
                    key={e}
                    href={`mailto:${e}`}
                    className="ml-1 text-blue-700 font-medium hover:underline break-all"
                  >
                    {e}
                  </a>
                ))}
              </p>
            ) : (
              <p className="text-[11px] text-gray-400">
                （他没在链接的站上留邮箱 —— 去他的站找找）
              </p>
            )}
          </div>
        </div>
      )}

      <div className="flex items-center justify-between gap-3 pt-3 border-t border-gray-100">
        <span className="text-xs text-gray-500">{p.by}</span>
        <div className="flex items-center gap-3 flex-wrap justify-end">
          {/* ⭐ 代码仓库 —— 「想了解这个项目」该去的地方 */}
          {p.repo && (
            <a
              href={p.repo}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-xs font-medium text-blue-600 hover:underline"
            >
              看代码
              <FaExternalLinkAlt className="w-2.5 h-2.5" />
            </a>
          )}
          {p.url && (
            <a
              href={p.url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-xs text-gray-500 hover:underline"
            >
              {hostOf(p.url)}
              <FaExternalLinkAlt className="w-2.5 h-2.5" />
            </a>
          )}
        </div>
      </div>
    </motion.div>
  );
}
