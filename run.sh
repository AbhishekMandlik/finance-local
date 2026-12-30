#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "${1:-}" = "--setup-cas" ]; then
  if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv
  fi
  .venv/bin/python -m pip install -r requirements-cas.txt
  shift
fi
if [ "${1:-}" = "--no-chat" ]; then
  export FINANCE_CHAT_ENABLED=0
  shift
fi
if [ "$#" -ne 0 ]; then
  echo 'Usage: ./run.sh [--setup-cas] [--no-chat]' >&2
  exit 2
fi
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
