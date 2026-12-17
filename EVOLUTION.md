# 搜索排序实验

在首页搜索，点击结果下的反馈按钮。访问 /evolution.html 可先独立判断，再查看四个虚构案例和真实汇总。演示不写入反馈库。

## 从搜索到复盘

- 无筛选本地搜索第一页和流式 Agent 搜索返回 trace_id。实验库 api/data/evolution.sqlite 保存带密钥的查询、需求与站点摘要、原顺序、展示顺序、来源、耗时、步骤数、策略版本及失败标志。摘要属于假名化数据，密钥同库保存，需限制整个数据目录的访问。其他服务日志及旧版反馈文件有各自的保留策略。
- POST /api/feedback 的新协议包含 trace_id、host、actor、ok、attribution。凭据有效期 24 小时，站点必须在该次结果内，首次提交生效。随机浏览器标识只用于去重，无法证明是不同的人。旧客户端数据不参与新策略训练。旧脚本 --apply 仅写待复核建议。
- 每日运行下列命令清理超过 30 天的明细，更新当日汇总。GET /api/evolution/report 仅返回聚合信息，GET /api/evolution/replay 返回模拟案例。空结果、错误、证据不足、分类错误分别触发规则化建议。
- 排序实验仅取原策略的本地反馈。需求按大小写、空格及常见前缀归一，未做语义聚类。同需求同站点每个浏览器取最后一次相关性反馈，至少两个标识一致否定才候选降权。排序只在当前页稳定后移，不删除站点。
- 按搜索时间约七三划分，训练不读切分点之后的反馈。排除训练浏览器、重复浏览器需求站点组合、少于四项和未包含候选站点的列表。留出反馈至少 20 条，前三位符合反馈的数量增加、无退步且每条规则都有改善证据才允许人工启用。观察性反馈存在位置偏差，不能据此推断合作转化提升。
- 人工复核时检查异常流量和误伤风险。启用仅接受 24 小时内的合格报告，自报告生成起七天过期。每日同名报告会更新，启用后使用独立快照。没有公开写策略接口。

在 api 目录执行

```sh
python -m unittest services.evolve.test_lab
python -m services.evolve.lab
python -m services.evolve.lab --activate YYYY-MM-DD
python -m services.evolve.lab --rollback
```

生产任务使用北京时间每日 22:45。核对结果可用 CoEvolve 的 superopchub.py 将公开汇总导入本地复盘笔记。模型建议不具备上线权限。

## 外部研究与离线实验

在 api 下用装好本地搜索依赖和 curl 的环境执行，需已有 data/local_index.db。输出目录放在仓库外。

```sh
python -m services.evolve.research --out "$HOME/.local/share/soh-research"
python -m unittest services.evolve.test_research services.evolve.test_lab
```

每次读取 [检索融合论文](https://arxiv.org/abs/2210.11934)、[近期信息检索论文](https://arxiv.org/list/cs.IR/recent)、[Pyserini 发布信息](https://github.com/castorini/pyserini/releases)和 [Elasticsearch 的 RRF 说明](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion)。只保存标题、版本、来源、摘要指纹或失败类型。近期题目和版本供人机复盘参考。识别到指定论文或文档标题后，分别启用预写的线性融合或加权倒数排名模板。二者都是本项目的实验变体。来源全部失效时跳过实验。

本地索引按 evals/cases.json 中原始需求取前 8 条，开发集正例存在候选缺口时比较前 24 条。改变 size 也会改变底层检索池。简介、角色、名字、技能中的查询词覆盖度作为第二信号。程序只从固定表达式与整数权重 1、2、4 生成 Python。临时工作目录中的独立解释器用 -I -S 运行，只输入数字数组并检查返回排列。进程隔离不等同于操作系统沙箱，禁止传入外部代码或任意模型程序。

编号能被 3 整除的案例保留验证，其余开发。按开发集正例前三命中数、反例空返回数、较小深度、较小权重依次选方案。仅对选中方案验证。有改善且无退步时提交人工复核。固定小样本反复使用有过拟合风险。L1 是本地角色或关键词弱标签，L2 观察本地原始列表是否为空。二者都不能替代完整 Agent 的评测或线上真实反馈。仅重排无法把非空列表变空。

每轮新建目录，report.json 含来源、选择过程、基线和病例变化，features.json 只含案例编号、数字特征和布尔标签，candidate.py 为选中的独立排序程序。按 selected.depth 选取对应数字特征数组送入程序。实验没有生产写入权限接口，禁止自动发布。

## 按失败类型自主试验

在 api 下执行 `python -m services.evolve.autopilot --out "$HOME/.local/share/soh-autopilot"`。该命令使用本地索引和既有评测样本，不调用模型或生产反馈接口。

1. 以本地无筛选八条结果为基线。另行准备扩大检索、改写需求和补回分词遗漏的技能词所得的候选。排序输入只有字词覆盖数、技能和角色匹配数。评测标签不参与检索或排序。
2. 编号可被三整除的样本只在选定策略后验证。根据其余样本的失败类型，程序选择扩大召回、调整技能权重或提高返回门槛。每代保留改善样本最多且没有任何退步的候选，最多五代。候选不重复，没有可接受的方案就停止。
3. 策略数组依次表示是否扩大召回、技能权重、最低证据分。每轮 history 保留原因、改善、退步和采用情况。只有验证集有改善且无退步时才建议人工复核。此命令没有修改生产排序的步骤。
4. 目录按实验代码和数值特征及标签的摘要命名，输入不变复用结果。features.json 供离线重放，report.json 和复盘.md 给出实验过程。用 `experiment(json.loads(path.read_text()))` 可重放保存的特征。另一个 research 命令负责外部资料和固定融合实验，二者各自记录结果。

关键词命中不能代表满足全部条件，例如技能词不能证明合作意愿。空返回采用历史标注，索引变动后应重新判定。固定验证集反复使用只适合回归检查。
