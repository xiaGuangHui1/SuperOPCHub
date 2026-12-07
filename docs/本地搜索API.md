# 本地搜索 API（自研 · v0）

> 2026-12-07 第一版。**自己的索引，不依赖百度/Tavily。**
> 代码：`api/services/local_search/`（tokenize / indexer / query），接口在 `api/main.py`。

---

## 一、它是什么

一句话需求的问题，直接在本地索引里检索**人站**，返回站点 + 原文片段 + 出处。

三个阶段：

```
种子/池子/抓取文本 → indexer 建索引（SQLite FTS5）
查询 → jieba 切词 → FTS5 检索（BM25）→ 结构化过滤 → 原文片段
```

为什么自己建：外部搜索 API 会限流、会改价、会挂。2026-12-07 百度千帆 429 把整条产品线憋停过一次。

---

## 二、接口

### GET /api/search/local

| 参数 | 说明 | 取值 |
|---|---|---|
| `q` | 查询词 | 任意中文/英文，空则退化为「按条件浏览」 |
| `industry` | 行业过滤 | 打标后填：设计 / 开发 / 摄影 / 写作 / 营销 / 财税法律 / 教育 / 手作 / 音乐 / 其他 |
| `filing` | 备案主体 | `personal` / `company`（`unknown` 等同不传） |
| `agent` | 站上有没有 AI 对话入口 | `yes` / `no` |
| `status` | 抓取状态 | `unfetched` / `fetched` / `profiled` / `dead` |
| `page` / `size` | 分页 | 默认 1 / 10，size 上限 50 |

返回：

```json
{
  "items": [{
    "host": "ezindie.com", "url": "https://www.ezindie.com",
    "name": "独立开发变现周刊", "role": "", "skills": "独立开发者, 开发",
    "industry": "", "filing": "unknown", "has_agent": "unknown",
    "status": "unfetched",
    "snippet": "（只有目录里的站名和标签，没抓正文）标签：【独立】开发者; 开发",
    "score": 12.48
  }],
  "total": 12, "page": 1, "size": 10, "took_ms": 3,
  "q": "独立开发者", "tokens": ["独立", "开发者"]
}
```

`score` = `-bm25()`，越大越相关（只为调试，不对外当「匹配度」用）。

---

## 三、检索行为

1. **切词**：jieba 切成词，空格分隔存进 FTS5；英文/数字按整串
2. **查询**：默认 AND（「前端 杭州」= 两词都要）；**零结果自动降级 OR 重搜一次**
3. **排序**：BM25
4. **片段**：从原文截 ±90 字，命中词用【】标出——不用 FTS 的 snippet()，那会把中文吐成「独立 开发 者」
5. **过滤**：`industry` / `filing` / `has_agent` / `status` 是**索引字段**，不是事后筛

---

## 四、现在的真实状态

- 索引 **1788 条**（seeds + 池子），全量重建约 3 秒
- 查询耗时 0–235 ms
- ⚠️ **正文很薄**：多数站点只有「站名 + 标签」，没有抓过正文，所以片段常显示「只有目录里的站名和标签」
- ⚠️ **三个过滤字段还是 unknown**：`industry` / `filing` / `has_agent` 要等打标跑完才有值，现在传 `filing=personal` 会得到 0 条——这是数据问题，不是接口问题

---

## 五、下一步

| 步骤 | 产物 | 解决什么 |
|---|---|---|
| `crawl/fetch.py` 抓 500 站 | `data/text/<host>.txt` | 正文变厚，片段和召回都变准 |
| 打标（规则 + LLM） | `filing` / `industry` / `has_agent` | 三个过滤条件真正能用 |
| 向量召回 | `data/` 向量索引 | 关键词搜不到的「意思相近」 |
| 上线 `/api/search/local` 到前端 | 结果页 | 让用户直接看到 |

---

## 六、怎么跑

```bash
cd api

# 建索引（改了种子/池子/抓取文本后重跑）
PYTHONPATH=. .venv/bin/python -m services.local_search.indexer

# 命令行试查
PYTHONPATH=. .venv/bin/python -c "from services.local_search.query import search; import json; print(json.dumps(search('独立开发者 小程序'), ensure_ascii=False, indent=1)[:800])"

# HTTP
curl "localhost:8000/api/search/local?q=摄影%20作品集&size=3"
```
