"""搜索子系统（自研）。

目录约定：
  seed.py    把手上所有来源的站点，合成一张去重的种子表
  fetch.py   （待写）并发抓取，落原始 HTML + 抽取正文
  index.py   （待写）建 SQLite FTS5 索引

设计参考：Marginalia Search（见 ~/code/third-party/MarginaliaSearch）
  · 它的立场：不按流量排名，按「内容本身」排名 —— 正是我们要的人站索引
  · 我们不复用它那套 Java 工程，只借它的判断标准和排序思想
"""
