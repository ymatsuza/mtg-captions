#!/usr/bin/env python3
"""Local caption server: serves whisper-stream's transcript file to phone browsers over LAN."""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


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
            try:
                size = os.path.getsize(self.transcript_path)
                if since > size:
                    # transcript file was truncated (whisper-stream restarted); resync from start
                    since = 0
                with open(self.transcript_path, "rb") as f:
                    f.seek(since)
                    chunk = f.read()
            except FileNotFoundError:
                chunk = b""
                since = 0
            text, consumed = _decode_utf8_prefix(chunk)
            self._send_json({
                "text": text,
                "offset": since + consumed,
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
