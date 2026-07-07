#!/usr/bin/env python3
"""Filters whisper-stream's live terminal output, stripping hallucinated
bracket annotations (e.g. "(音楽)") before they reach the terminal.

whisper-stream's non-VAD mode (stream.cpp) redraws the current line by
emitting ESC[2K\\r (clear-line) before printing that step's full window
text, and only emits a real newline every `length_ms/step_ms - 1` steps.
So there is no "one utterance = one line" guarantee, and a naive
`grep -v` line filter cannot work on this stream.

This script treats each clear-sequence or newline as a step boundary,
buffers all text produced since the previous boundary, strips bracketed
hallucination annotations with the same regex server.py applies to the
transcript file, and only then writes the boundary marker + filtered
text to real stdout. stream.cpp already prints a whole step's segment
text in one shot (not char-by-char), so buffering per step costs no
perceptible responsiveness.
"""
import re
import sys

_CLEAR = b"\x1b[2K\r"
_HALLUCINATION_RE = re.compile(r"[(（\[][^()（）\[\]\n]{0,30}[)）\]]")

# stream.cpp (non-VAD mode) prints this literal banner once at startup
# (examples/stream/stream.cpp:233). It happens to be bracket-wrapped, so the
# hallucination regex above would otherwise strip it along with real
# hallucinated tags like "(音楽)" / "[BLANK_AUDIO]".
_STARTUP_BANNER = b"[Start speaking]\n"


def _filter_text(raw: bytes) -> bytes:
    if not raw or raw == _STARTUP_BANNER:
        return raw
    text = raw.decode("utf-8", errors="replace")
    return _HALLUCINATION_RE.sub("", text).encode("utf-8")


def main():
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    pending = b""
    textbuf = b""

    while True:
        chunk = stdin.read(4096)
        if not chunk:
            break
        pending += chunk
        while True:
            clear_idx = pending.find(_CLEAR)
            nl_idx = pending.find(b"\n")
            if clear_idx == -1 and nl_idx == -1:
                break
            if clear_idx != -1 and (nl_idx == -1 or clear_idx < nl_idx):
                textbuf += pending[:clear_idx]
                stdout.write(_filter_text(textbuf))
                stdout.write(_CLEAR)
                textbuf = b""
                pending = pending[clear_idx + len(_CLEAR):]
            else:
                textbuf += pending[:nl_idx + 1]
                stdout.write(_filter_text(textbuf))
                textbuf = b""
                pending = pending[nl_idx + 1:]
        stdout.flush()

    textbuf += pending
    if textbuf:
        stdout.write(_filter_text(textbuf))
        stdout.flush()


if __name__ == "__main__":
    main()
