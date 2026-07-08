#!/usr/bin/env python3
"""Local caption server: serves whisper-stream's transcript file to phone browsers over LAN."""
import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

# Whisper hallucinates short bracketed annotations ("(音楽)", "[BLANK_AUDIO]" 等)
# when the input is silence or non-speech. These are always bracket-wrapped, so a
# generic bracket-strip regex removes them without a fragile hardcoded phrase list.
_HALLUCINATION_RE = re.compile(r"[(（\[][^()（）\[\]\n]{0,30}[)）\]]")

_state_lock = threading.Lock()
_raw_pos = 0
_filtered_text = ""
_holdback = ""


def _refresh_filtered_text(transcript_path):
    """Advance the module-level filtered-text buffer past any new bytes in the
    transcript file, stripping hallucinated bracket annotations. Stateful (not
    per-request) so a pattern split across two polls is still caught via _holdback.

    whisper-stream's -f output (stream.cpp) writes one whole step's segment text
    followed by a single "\\n" per iteration (never mid-write), so only buffering
    up to the last "\\n" — mirroring terminal_filter.py's step-boundary buffering —
    guarantees a bracket annotation is never split across two polls. An earlier
    version held back a fixed trailing byte count instead; that cut at an arbitrary
    offset that could land inside an annotation, permanently leaking the split
    halves (each missing its matching bracket) into the append-only _filtered_text.
    """
    global _raw_pos, _filtered_text, _holdback
    try:
        size = os.path.getsize(transcript_path)
    except FileNotFoundError:
        size = 0
    if size < _raw_pos:
        # whisper-stream restarted and recreated the transcript file
        _raw_pos = 0
        _filtered_text = ""
        _holdback = ""
    if size <= _raw_pos:
        return
    with open(transcript_path, "rb") as f:
        f.seek(_raw_pos)
        chunk = f.read()
    text, consumed = _decode_utf8_prefix(chunk)
    if not consumed:
        return
    _raw_pos += consumed
    combined = _holdback + text
    last_nl = combined.rfind("\n")
    if last_nl == -1:
        ready, _holdback = "", combined
    else:
        ready, _holdback = combined[:last_nl + 1], combined[last_nl + 1:]
    if ready:
        _filtered_text += _HALLUCINATION_RE.sub("", ready)


def _decode_utf8_prefix(chunk):
    """Decode the longest valid-UTF-8 prefix of chunk, leaving a dangling
    multi-byte char (from whisper-stream writing mid-character) for the next poll."""
    for cut in range(len(chunk), max(len(chunk) - 4, -1), -1):
        try:
            return chunk[:cut].decode("utf-8"), cut
        except UnicodeDecodeError:
            continue
    return "", 0


class CaptionHandler(BaseHTTPRequestHandler):
    transcript_path = None

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/captions":
            try:
                since = int(parse_qs(parsed.query).get("since", ["0"])[0])
            except ValueError:
                since = 0
            since = max(since, 0)
            with _state_lock:
                _refresh_filtered_text(self.transcript_path)
                if since > len(_filtered_text):
                    # transcript file was truncated (whisper-stream restarted); resync from start
                    since = 0
                text = _filtered_text[since:]
                offset = len(_filtered_text)
            self._send_json({
                "text": text,
                "offset": offset,
            })
            return

        if parsed.path == "/":
            self._serve_file(os.path.join(STATIC_DIR, "index.html"), "text/html; charset=utf-8")
            return

        self.send_error(404)

    def _serve_file(self, path, content_type):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except FileNotFoundError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main():
    if len(sys.argv) < 2:
        print(f"usage: {sys.argv[0]} <transcript-file> [port]", file=sys.stderr)
        sys.exit(1)

    transcript_path = os.path.abspath(sys.argv[1])
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8765

    CaptionHandler.transcript_path = transcript_path

    server = ThreadingHTTPServer(("0.0.0.0", port), CaptionHandler)
    print(f"mtg-captions server listening on 0.0.0.0:{port}, tailing {transcript_path}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
