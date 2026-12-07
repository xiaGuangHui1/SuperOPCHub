// 建站陪跑的对话区。
// 由 generated/ChatInterface.tsx 复制改造而来（原文件不动，Home 还在用）。
// 三处关键差异：
//   1. 改成**受控**——消息线程由父组件持有，切换步骤时各自保留，不丢。
//   2. 去掉搜人相关的回调与写死的示例，改成按步骤传入的 suggestions。
//   3. stepId 由 props 决定，后端据此注入「当前这一步」的知识。
// 另外把原件的 onKeyPress（已废弃）换成 onKeyDown。

import { useState } from "react";
import { motion } from "framer-motion";
import { FaPaperPlane } from "react-icons/fa";
import { Button } from "@/components/ui/button";
import { sendBuildChat, type BuildChatMessage } from "@/lib/build";

interface BuildChatProps {
  stepId: string;
  stepTitle: string;
  messages: BuildChatMessage[];
  onMessagesChange: (messages: BuildChatMessage[]) => void;
  suggestions?: string[];
  className?: string;
}

export function BuildChat({
  stepId,
  stepTitle,
  messages,
  onMessagesChange,
  suggestions = [],
  className = "",
}: BuildChatProps) {
  const [inputValue, setInputValue] = useState("");
  const [isTyping, setIsTyping] = useState(false);

  const handleSend = async () => {
    const text = inputValue.trim();
    if (!text || isTyping) return;

    const next: BuildChatMessage[] = [...messages, { role: "user", content: text }];
    onMessagesChange(next);
    setInputValue("");
    setIsTyping(true);

    try {
      const res = await sendBuildChat(stepId, next);
      onMessagesChange([...next, { role: "assistant", content: res.assistant_message }]);
    } catch (e) {
      const detail = e instanceof Error ? e.message : "未知错误";
      onMessagesChange([
        ...next,
        { role: "assistant", content: `（助教暂时连不上：${detail}）` },
      ]);
    } finally {
      setIsTyping(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className={`flex h-full flex-col bg-white ${className}`}>
      {/* 顶部：当前步骤 */}
      <div className="flex-shrink-0 border-b border-gray-100 px-4 py-3">
        <p className="text-xs text-gray-400">正在陪你做</p>
        <p className="text-sm font-semibold text-gray-800 truncate">{stepTitle}</p>
      </div>

      {/* 消息区：min-h-0 是关键，否则 flex 子项会撑破高度、整页滚动 */}
      <div className="flex-1 min-h-0 overflow-y-auto px-4 py-4 space-y-3">
        {messages.length === 0 && !isTyping ? (
          <div className="text-center pt-8">
            <p className="text-sm text-gray-400 mb-4">
              这一步卡住了？直接问，我按「{stepTitle}」的情况答你。
            </p>
            {suggestions.length > 0 && (
              <div className="flex flex-col gap-2 max-w-sm mx-auto">
                {suggestions.map((s) => (
                  <button
                    key={s}
                    onClick={() => setInputValue(s)}
                    className="text-left text-xs px-3 py-2 rounded-xl border border-gray-200 text-gray-600 hover:border-blue-300 hover:bg-blue-50 transition-colors"
                  >
                    {s}
                  </button>
                ))}
              </div>
            )}
          </div>
        ) : (
          <>
            {messages.map((message, i) => (
              <motion.div
                key={i}
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.25 }}
                className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[85%] px-3 py-2 rounded-2xl whitespace-pre-wrap ${
                    message.role === "user"
                      ? "bg-blue-500 text-white rounded-br-md"
                      : "bg-gray-100 text-gray-900 rounded-bl-md"
                  }`}
                >
                  <p className="text-sm leading-relaxed">{message.content}</p>
                </div>
              </motion.div>
            ))}
            {isTyping && (
              <div className="flex justify-start">
                <div className="bg-gray-100 px-4 py-3 rounded-2xl rounded-bl-md">
                  <div className="flex gap-1">
                    <div className="w-2 h-2 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
                    <div className="w-2 h-2 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
                    <div className="w-2 h-2 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
                  </div>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* 输入区 */}
      <div className="flex-shrink-0 border-t border-gray-100 p-3 bg-gray-50">
        <div className="flex gap-2">
          <input
            type="text"
            value={inputValue}
            onChange={(e) => setInputValue(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="把卡住的地方说给我……"
            className="flex-1 px-3 py-2 text-sm border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
          />
          <Button
            onClick={handleSend}
            disabled={!inputValue.trim() || isTyping}
            className="bg-blue-500 hover:bg-blue-600 text-white px-4 py-2 rounded-xl flex-shrink-0 disabled:opacity-50"
          >
            <FaPaperPlane className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>
    </div>
  );
}
