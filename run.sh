#!/usr/bin/env bash
# Orchestrates whisper-stream (local STT) + server.py (LAN caption server) for mtg-captions.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODEL_PATH="${MTG_CAPTIONS_MODEL:-$HOME/.cache/mtg-captions/models/ggml-small.bin}"
TRANSCRIPT_FILE="${MTG_CAPTIONS_TRANSCRIPT:-/tmp/mtg-captions-transcript.txt}"
PORT="${MTG_CAPTIONS_PORT:-8765}"
DEVICE_INDEX="${MTG_CAPTIONS_DEVICE:-}"
LANG="${MTG_CAPTIONS_LANG:-ja}"

if [ ! -f "$MODEL_PATH" ]; then
  echo "モデルファイルが見つかりません: $MODEL_PATH" >&2
  exit 1
fi

if [ -z "$DEVICE_INDEX" ]; then
  echo "録音デバイスの一覧:" >&2
  whisper-stream -c 999 2>&1 | grep -E "^\s*- Capture device" -A 20 || true
  echo "" >&2
  echo "MTG_CAPTIONS_DEVICE=<番号> を指定して再実行してください（BlackHole 2ch を選択）。" >&2
  exit 1
fi

rm -f -- "$TRANSCRIPT_FILE" 2>/dev/null || true
(umask 077 && : > "$TRANSCRIPT_FILE")

cleanup() {
  echo "終了処理中..."
  [ -n "${STREAM_PID:-}" ] && kill "$STREAM_PID" 2>/dev/null || true
  [ -n "${SERVER_PID:-}" ] && kill "$SERVER_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

whisper-stream -c "$DEVICE_INDEX" -m "$MODEL_PATH" -l "$LANG" -f "$TRANSCRIPT_FILE" \
  --step 3000 --length 8000 &
STREAM_PID=$!

python3 "$SCRIPT_DIR/server.py" "$TRANSCRIPT_FILE" "$PORT" &
SERVER_PID=$!

LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "<Mac の LAN IP>")"
echo ""
echo "スマホのブラウザで以下を開いてください（同じ Wi-Fi 上のみ）:"
echo "  http://${LAN_IP}:${PORT}"
echo ""
echo "終了するには Ctrl+C"

# 片方が終了したらもう片方も trap cleanup で道連れにする（bash 3.2 に wait -n が無いため）
while kill -0 "$STREAM_PID" 2>/dev/null && kill -0 "$SERVER_PID" 2>/dev/null; do
  sleep 1
done
