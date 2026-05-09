#!/usr/bin/env bash
# familiar-ai — Claude API で起動するランチャー
#
# API キーは macOS Keychain に保存してください（初回のみ）:
#   uv run familiar-ai secret set API_KEY
#
set -euo pipefail
cd "$(dirname "$0")"

# ── 1. VOICEVOX 起動確認・自動起動 ─────────────────────────────
if ! curl -sf http://localhost:50021/version &>/dev/null; then
    echo "VOICEVOX を起動しています..."
    open -a "VOICEVOX"
    for i in $(seq 1 20); do
        sleep 1
        curl -sf http://localhost:50021/version &>/dev/null && break
        if [ "$i" -eq 20 ]; then
            echo "Warning: VOICEVOX の起動を確認できませんでした（TTS が使えない可能性があります）"
        fi
    done
    echo "VOICEVOX 起動完了。"
fi

# ── 2. Ollama 起動確認・自動起動 ───────────────────────────────
if ! curl -sf http://localhost:11434/api/version &>/dev/null; then
    echo "Ollama を起動しています..."
    open -a "Ollama"
    for i in $(seq 1 15); do
        sleep 1
        curl -sf http://localhost:11434/api/version &>/dev/null && break
        if [ "$i" -eq 15 ]; then
            echo "Warning: Ollama の起動を確認できませんでした"
        fi
    done
    echo "Ollama 起動完了。"
fi

# ── 3. familiar-ai 起動 ────────────────────────────────────────
export PLATFORM=anthropic

echo "familiar-ai を Claude API で起動します..."
exec uv run familiar --gui "$@"
