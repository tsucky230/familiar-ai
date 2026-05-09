#!/usr/bin/env bash
# familiar-ai — Ollama (ローカル LLM) で起動するランチャー
#
# モデルを変えたい場合:
#   OLLAMA_MODEL=gemma4:latest ./run-gui-ollama.sh
#
set -euo pipefail
cd "$(dirname "$0")"

OLLAMA_MODEL="${OLLAMA_MODEL:-qwen2.5:7b}"
OLLAMA_HOST="${OLLAMA_HOST:-http://localhost:11434}"

# ── 1. Ollama インストール確認 ─────────────────────────────────
if ! command -v ollama &>/dev/null; then
    echo "Error: ollama が見つかりません。https://ollama.ai からインストールしてください。" >&2
    exit 1
fi

# ── 2. Ollama サーバー起動確認・自動起動 ───────────────────────
if ! curl -sf "${OLLAMA_HOST}/api/version" &>/dev/null; then
    echo "Ollama サーバーを起動しています..."
    ollama serve >/tmp/ollama-server.log 2>&1 &
    for i in $(seq 1 10); do
        sleep 1
        curl -sf "${OLLAMA_HOST}/api/version" &>/dev/null && break
        if [ "$i" -eq 10 ]; then
            echo "Error: Ollama サーバーの起動タイムアウト。ログ: /tmp/ollama-server.log" >&2
            exit 1
        fi
    done
    echo "Ollama サーバー起動完了。"
fi

# ── 3. Ollama 向け設定をエクスポート（.env より優先） ──────────
export PLATFORM=openai
export MODEL="${OLLAMA_MODEL}"
export BASE_URL="${OLLAMA_HOST}/v1"
export API_KEY=ollama          # Ollama は認証不要
export TOOLS_MODE=prompt       # ローカル LLM はプロンプト注入方式

echo "familiar-ai を ${OLLAMA_MODEL} で起動します..."
exec uv run familiar --gui "$@"
