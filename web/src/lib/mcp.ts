/**
 * MCP 接入信息 —— 给「其他 agent 调用我们」用。
 *
 * 地址跟后端同源推导：前端通过 VITE_API_URL 知道后端在哪，MCP 就挂在那台后端的 /mcp。
 * 不要写死域名：本地 8000、服务器 8200、以后换域名，都自动跟。
 */

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export const MCP_URL = `${API_BASE.replace(/\/$/, "")}/mcp`;

/** 复制到剪贴板的客户端配置（Claude Desktop / Cursor 通用） */
export const MCP_CONFIG = `{
  "mcpServers": {
    "superopchub": {
      "type": "http",
      "url": "${MCP_URL}"
    }
  }
}`;

export const MCP_TOOLS = [
  { name: "find_people", desc: "一句人话 → 能胜任的人（带原文片段和公开邮箱）" },
  { name: "get_profile", desc: "一个人的完整档案：做过什么、证据在哪、怎么联系" },
  { name: "send_feedback", desc: "判断这条对不对，回流给搜索自进化" },
];
