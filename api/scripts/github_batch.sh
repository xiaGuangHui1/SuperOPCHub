#!/usr/bin/env bash
# GitHub 数据源批量任务 —— 查询清单固化在这里，别临时手打。
#
# 为什么要批量：一次搜 9 个人解决不了「技术岗找不到人对」的问题，
# 单次评估里 evm / solidity / wagmi 全 0，是因为池子里根本没有这些人。
#
# 用法（在 api/ 目录）：
#     bash scripts/github_batch.sh          # 跑全量，产出 data/sources/github.json
#
# 之后：传 github.json 到服务器 → services.sources.import_github 入库 → 重建索引
set -euo pipefail
cd "$(dirname "$0")/.."

LIMIT=${LIMIT:-40}

ARGS=()
# ---- 路线一：从仓库反查人（技术标签最准）----
while read -r q; do
  [ -z "$q" ] && continue
  ARGS+=(--query "$q")
done <<'EOF'
topic:solidity stars:>10
language:solidity stars:>15
topic:ethereum stars:>50
topic:evm stars:>20
topic:smart-contract stars:>10
topic:hardhat stars:>20
topic:foundry stars:>15
topic:web3 stars:>30
topic:defi stars:>30
topic:wallet stars:>30
topic:web3 language:typescript stars:>40
topic:blockchain stars:>100
EOF

# ---- 路线二：直接搜人（地区 × 语言）----
while read -r q; do
  [ -z "$q" ] && continue
  ARGS+=(--user-query "$q")
done <<'EOF'
location:china language:solidity
location:china topic:web3 followers:>5
location:shanghai language:typescript followers:>20
location:beijing language:rust followers:>20
location:shenzhen language:go followers:>50
location:hangzhou language:java followers:>50
location:china language:python followers:>100
EOF

PYTHONPATH=. .venv/bin/python -m services.sources.github "${ARGS[@]}" --limit "$LIMIT" --out github.json
