// 建站陪跑的步骤清单（左栏）。
// 用现成的 Accordion + Checkbox + Badge + Separator 拼，不另造 Stepper。

import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Separator } from "@/components/ui/separator";
import type { BuildStep } from "@/lib/build";

interface StepListProps {
  steps: BuildStep[];
  activeId: string;
  done: Record<string, boolean>;
  onSelect: (id: string) => void;
  onToggleDone: (id: string) => void;
  onAsk: (id: string) => void;
}

export function StepList({ steps, activeId, done, onSelect, onToggleDone, onAsk }: StepListProps) {
  return (
    <Accordion
      type="single"
      collapsible
      value={activeId}
      onValueChange={(v) => onSelect(v || "")}
      className="w-full"
    >
      {steps.map((step) => {
        const isDone = !!done[step.id];
        return (
          <AccordionItem key={step.id} value={step.id} className="border-b border-gray-100">
            <div className="flex items-center gap-3 pr-2">
              {/* 勾选：stopPropagation 防止连带折叠 */}
              <span
                onClick={(e) => e.stopPropagation()}
                onKeyDown={(e) => e.stopPropagation()}
                role="presentation"
                className="pl-3 flex-shrink-0"
              >
                <Checkbox
                  checked={isDone}
                  onCheckedChange={() => onToggleDone(step.id)}
                  aria-label={`标记第 ${step.order} 步完成`}
                />
              </span>

              <AccordionTrigger className="flex-1 hover:no-underline py-3 text-left">
                <span className="flex items-baseline gap-2 min-w-0">
                  <span
                    className={`flex-shrink-0 w-8 h-8 rounded-full text-sm font-bold flex items-center justify-center ${
                      isDone ? "bg-green-100 text-green-700" : "bg-blue-50 text-blue-600"
                    }`}
                  >
                    {step.order}
                  </span>
                  <span
                    className={`text-sm font-medium truncate ${
                      isDone ? "text-gray-400 line-through" : "text-gray-800"
                    }`}
                  >
                    {step.title}
                  </span>
                </span>
              </AccordionTrigger>
            </div>

            <AccordionContent className="px-3 pb-4">
              <p className="text-xs text-gray-500 leading-relaxed mb-3">{step.goal}</p>

              {step.why && (
                <p className="text-xs text-gray-400 leading-relaxed mb-3">为什么：{step.why}</p>
              )}

              {/* 代价 / 前置 */}
              {step.needs && (
                <div className="flex flex-wrap gap-1.5 mb-3">
                  {step.needs.cost && <Badge variant="secondary" className="text-[11px]">{step.needs.cost}</Badge>}
                  {step.needs.time && <Badge variant="secondary" className="text-[11px]">{step.needs.time}</Badge>}
                  {step.needs.accounts?.map((a) => (
                    <Badge key={a} variant="outline" className="text-[11px]">{a}</Badge>
                  ))}
                </div>
              )}

              {/* 做什么 */}
              <p className="text-xs font-semibold text-gray-700 mb-1.5">这步做什么</p>
              {step.what_to_do.length > 0 ? (
                <ol className="list-decimal list-inside space-y-1 mb-3">
                  {step.what_to_do.map((t, i) => (
                    <li key={i} className="text-xs text-gray-600 leading-relaxed">{t}</li>
                  ))}
                </ol>
              ) : (
                <p className="text-xs text-gray-400 mb-3">（源头教案还没补这一步）</p>
              )}

              {/* 常见坑 */}
              <p className="text-xs font-semibold text-gray-700 mb-1.5">常见坑</p>
              {step.pitfalls.length > 0 ? (
                <ul className="space-y-1.5 mb-3">
                  {step.pitfalls.map((p, i) => (
                    <li key={i} className="text-xs leading-relaxed">
                      <span className="text-gray-700 font-medium">· {p.pit}</span>
                      {(p.detail || p.cause) && (
                        <span className="text-gray-500"> —— {p.detail || p.cause}</span>
                      )}
                      {p.fix && <span className="text-gray-500">（{p.fix}）</span>}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-gray-400 mb-3">（这一步暂时没有沉淀下来的坑）</p>
              )}

              {/* 完成判据 */}
              <p className="text-xs font-semibold text-gray-700 mb-1.5">怎么算做完了</p>
              <ul className="space-y-1 mb-3">
                {step.done_when.map((d, i) => (
                  <li key={i} className="text-xs text-gray-600 leading-relaxed">✓ {d}</li>
                ))}
              </ul>

              <Separator className="my-3" />

              <Button
                size="sm"
                className="w-full bg-blue-500 hover:bg-blue-600 text-white"
                onClick={() => onAsk(step.id)}
              >
                这步卡住了，问助教
              </Button>

              <p className="text-[10px] text-gray-300 mt-2 text-right">
                知识出处：{step.source.file}
              </p>
            </AccordionContent>
          </AccordionItem>
        );
      })}
    </Accordion>
  );
}
