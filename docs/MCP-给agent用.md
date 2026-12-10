# 把「找人」接进其他 Agent：MCP 入口

> 2026-12-10。SuperOPCHub 现在是一个 MCP server，任何支持 MCP 的客户端
> （Claude Desktop、Cursor、各类 Agent 框架）都能直接调用它找人。
> 代码：`api/services/mcp_server.py`，挂载在 `main.py` 的 `/mcp`。

---

## 为什么先做 MCP，不做 A2A

A2A 是「agent 之间的名片和派活」，解决的是别人知道你是谁；
MCP 是「agent 怎么调用你」，解决的是别人马上能用。
池子还小的时候，能被调上比被认出来更实在。名片（`agent.json` + `/a2a`）等真有人来问再加。

## 三个工具

| 工具 | 作用 | 返回 |
|---|---|---|
| `find_people(need, limit=5)` | 一句人话 → 能胜任的人 | 每人的 name/host/url/summary/snippet/skills/industry/emails |
| `get_profile(host)` | 一个人的完整档案 | summary/skills/services/contacts/evidence/verified_at |
| `send_feedback(query, host, ok, reason)` | 判断这条对不对，回流自进化 | 写入 `data/feedback.jsonl` |

三条写在工具描述里的规矩，调用方一眼能看到：

1. 只给事实，不给匹配度分数
2. 每条结果带原文片段（snippet），可核对
3. 不报价、不承诺工期、不代联系

## 客户端怎么接

Claude Desktop / Cursor 的 `mcpServers` 配置：

```json
{
  "mcpServers": {
    "superopchub": {
      "type": "http",
      "url": "https://<你的域名>/mcp"
    }
  }
}
```

本地调试：`http://127.0.0.1:8200/mcp`（服务器上）或 `http://127.0.0.1:8000/mcp`（本机 uvicorn）。

## 自测（不需要 MCP 客户端）

```bash
curl -s -X POST http://127.0.0.1:8000/mcp/ \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call",
       "params":{"name":"find_people","arguments":{"need":"solidity","limit":2}}}'
```

注意 URL 末尾的斜杠：挂载点是 `/mcp`，实际的 streamable HTTP 端点在 `/mcp/`，`/mcp` 会 307 跳过去。

## 实现上的两个坑（已处理）

1. `mcp` 2.x 把 `FastMCP` 改名成 `MCPServer`，API 也变了 → `requirements.txt` 钉了 `mcp>=1.9,<2`。
2. 用 `app.mount` 挂子应用时，子应用的 lifespan 不会自动跑，每个请求都会 500
   （`Task group is not initialized`）→ `main.py` 里加了 `_lifespan`，启动时
   `mcp.session_manager.run()`。

## 还没做

- nginx 把 `/mcp` 反代到 8200（现在只在本地通）
- 限流与来源标注：给 agent 开入口必须配限流，否则一周被爬虫拖空
- A2A 名片 `/.well-known/agent.json`：等有人真来问再上
- 「接单状态」字段：挂站时问一句、30 天过期，这是 agent 最想要、别人拿不到的数
