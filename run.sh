#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -z "${FINANCE_CHAT_MODEL:-}" ]; then
  model_cache="${HF_HOME:-$PWD/.cache}/hub/models--Qwen--Qwen3-4B-MLX-4bit/snapshots"
  for weights in "$model_cache"/*/model*.safetensors; do
    if [ -f "$weights" ]; then
      export FINANCE_CHAT_MODEL=Qwen/Qwen3-4B-MLX-4bit
      break
    fi
  done
fi
if [ -x .venv/bin/python ]; then
  exec .venv/bin/python server.py
fi
exec python3 server.py
