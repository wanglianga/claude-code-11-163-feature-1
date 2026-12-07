#!/bin/sh
set -e

# 首次启动自动建表并写入种子数据；seed 自身幂等（已有数据则跳过）。
python -m app.seed

exec uvicorn app.main:app --host 0.0.0.0 --port 8000
