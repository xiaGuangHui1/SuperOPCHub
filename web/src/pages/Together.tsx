/**
 * 同行 —— **项目墙**。和「首页」是两个平行的入口，不是上下游。
 *
 *   首页   我有问题，找人解决      一次性的 · 查询
 *   同行   我在做事，找人一起      持续的 · 公开
 *
 * ⭐ 它不必是「首页的下游」——「我在做 X，想找人一起」这件事，
 *    本来就不需要先有人。所以它现在就能有内容。
 *
 * ⚠️ 现在**谁都能挂**（不验证归属）。本地调试够用；
 *    以后复用「登记」那套挂码验证 —— 把「这个站是我的」换成「这个项目是我的」。
 */

import { useEffect, useState } from "react";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { ProjectCard } from "@/components/together/ProjectCard";
import { fetchProjects, createProject, type Project, type ProjectSubmit } from "@/lib/projects";
import { FaPlus, FaTimes } from "react-icons/fa";

const EMPTY: ProjectSubmit = {
  name: "",
  what: "",
  where: "",
  stuck: "",
  join: "先了解，后交流，再加入",
  by: "",
  url: "",
  repo: "",
};

export default function Together() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<ProjectSubmit>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchProjects()
      .then(setProjects)
      .catch((e) => setLoadError(e instanceof Error ? e.message : "读不到项目列表"))
      .finally(() => setLoading(false));
  }, []);

  const set = <K extends keyof ProjectSubmit>(k: K, v: ProjectSubmit[K]) =>
    setForm((p) => ({ ...p, [k]: v }));

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      const created = await createProject(form);
      setProjects((prev) => [created, ...prev]);
      setForm(EMPTY);
      setOpen(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "提交失败，稍后再试");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageMeta
        title="开源 - Super OPC Hub"
        description="把「我在做什么、卡在哪」摆出来，愿意一起的人自己来"
      />
      <div className="min-h-screen bg-gradient-to-b from-blue-50 to-white pb-24">
        <Header />
        <main className="pt-20 px-4 sm:px-6">
          <div className="max-w-3xl mx-auto">
            <h2 className="text-2xl sm:text-3xl font-bold text-gray-700 mb-2 text-center">开源</h2>
            <p className="text-gray-500 text-center mb-8 leading-relaxed">
              把「我在做什么、卡在哪」摆出来
              <br className="sm:hidden" />
              —— 愿意一起的人自己会来
            </p>

            {/* ── 挂一个项目 ─────────────────────────── */}
            {!open ? (
              <Button
                onClick={() => setOpen(true)}
                variant="outline"
                className="w-full mb-6 gap-2 border-dashed border-gray-300 text-gray-600 hover:border-blue-400 hover:text-blue-600"
              >
                <FaPlus className="w-3 h-3" />
                我也在做事，挂一个
              </Button>
            ) : (
              <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-5 sm:p-6 mb-6 space-y-4">
                <div className="flex items-center justify-between">
                  <p className="font-semibold text-gray-800">挂一个项目</p>
                  <button
                    type="button"
                    onClick={() => setOpen(false)}
                    aria-label="收起来"
                    className="text-gray-400 hover:text-gray-600"
                  >
                    <FaTimes className="w-3.5 h-3.5" />
                  </button>
                </div>

                <div className="grid gap-2">
                  <Label htmlFor="p-name">项目名 *</Label>
                  <Input
                    id="p-name"
                    value={form.name}
                    onChange={(e) => set("name", e.target.value)}
                    placeholder="比如：SuperOPCHub"
                  />
                </div>

                <div className="grid gap-2">
                  <Label htmlFor="p-what">这是什么 *</Label>
                  <Textarea
                    id="p-what"
                    value={form.what}
                    onChange={(e) => set("what", e.target.value)}
                    rows={3}
                    placeholder="一句话说清：解决谁的什么问题？"
                  />
                </div>

                <div className="grid gap-2">
                  <Label htmlFor="p-where">现在到哪了</Label>
                  <Textarea
                    id="p-where"
                    value={form.where}
                    onChange={(e) => set("where", e.target.value)}
                    rows={3}
                    placeholder="已经做完了什么、下一步想做什么"
                  />
                </div>

                <div className="grid gap-2">
                  <Label htmlFor="p-stuck">卡在哪 *</Label>
                  <Textarea
                    id="p-stuck"
                    value={form.stuck}
                    onChange={(e) => set("stuck", e.target.value)}
                    rows={2}
                    placeholder="现在最过不去的那个坎 —— 别人靠这个知道能不能帮上"
                  />
                  <p className="text-[11px] text-amber-600">
                    ⭐ 这是整张卡最值钱的一栏。「我在做什么」是简历，「我卡在哪」才是邀请。
                  </p>
                </div>

                <div className="grid gap-2">
                  <Label htmlFor="p-join">怎么加入 *</Label>
                  <Input
                    id="p-join"
                    value={form.join}
                    onChange={(e) => set("join", e.target.value)}
                    placeholder="比如：先了解，后交流，再加入"
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="grid gap-2">
                    <Label htmlFor="p-by">参与人</Label>
                    <Input
                      id="p-by"
                      value={form.by}
                      onChange={(e) => set("by", e.target.value)}
                      placeholder="你的名字 / 网名"
                    />
                  </div>
                  <div className="grid gap-2">
                    <Label htmlFor="p-url">项目主页 / 我的站</Label>
                    <Input
                      id="p-url"
                      value={form.url}
                      onChange={(e) => set("url", e.target.value)}
                      placeholder="https://example.com"
                    />
                  </div>
                </div>

                <div className="grid gap-2">
                  <Label htmlFor="p-repo">代码仓库</Label>
                  <Input
                    id="p-repo"
                    value={form.repo}
                    onChange={(e) => set("repo", e.target.value)}
                    placeholder="https://github.com/you/project"
                  />
                  <p className="text-[11px] text-amber-600 leading-relaxed">
                    ⭐ 「想了解这个项目」的人，第一件事就是点这里。
                    <br />
                    ⚠️ 填了但仓库是私有的，**比不填更糟** —— 点进去 404，反而不可信。
                  </p>
                </div>

                {error && <p className="text-red-500 text-sm">{error}</p>}

                <Button
                  onClick={() => void submit()}
                  disabled={busy}
                  className="w-full bg-blue-500 hover:bg-blue-600 text-white"
                >
                  {busy ? "挂上去…" : "挂上去"}
                </Button>
              </div>
            )}

            {/* ── 项目列表 ───────────────────────────── */}
            {loading && <p className="text-center text-sm text-gray-400 py-8">正在读…</p>}

            {!loading && loadError && (
              <p className="text-center text-sm text-red-500 py-8">{loadError}</p>
            )}

            {!loading && !loadError && projects.length === 0 && (
              <div className="bg-white rounded-2xl shadow-lg border border-gray-100 p-8 text-center">
                <p className="font-semibold text-gray-700 mb-1.5">这里还没有项目</p>
                <p className="text-sm text-gray-500">
                  第一条可以是你自己的 —— 上面那个按钮。
                </p>
              </div>
            )}

            {!loading && projects.length > 0 && (
              <div className="space-y-5">
                {projects.map((p, i) => (
                  <ProjectCard key={p.id} p={p} index={i} />
                ))}
              </div>
            )}
          </div>
        </main>
      </div>
    </>
  );
}
