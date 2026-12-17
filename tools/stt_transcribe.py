#!/usr/bin/env python3
"""One-shot speech-to-text for the chat mic button (Dec 16, 2026).

The browser records dictation with MediaRecorder and POSTs the audio to
POST /api/stt; the Node server runs this script with faster-whisper (the
same local faster-whisper engine the upload pipeline uses) and returns the text. This is the
fallback for browsers with no Web Speech API at all (Safari, Firefox,
older phones) — on those the mic button used to do nothing.

Usage:
    python tools/stt_transcribe.py <audio-file> [--model tiny] [--language en]

Prints exactly one JSON object to stdout: {"text": "..."}.
Errors go to stderr and exit non-zero, so the server can tell the user
plainly what went wrong instead of guessing.
"""

import argparse
import json
import os
import sys
from typing import NoReturn


def fail(message: str, code: int = 1) -> NoReturn:
    print(f"stt_transcribe: {message}", file=sys.stderr)
    raise SystemExit(code)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Transcribe one audio file with local faster-whisper."
    )
    parser.add_argument("audio", help="Path to the audio file (webm, mp4, wav, ogg, mp3).")
    parser.add_argument(
        "--model",
        default="tiny",
        help="faster-whisper model size (default: tiny — fast enough for short dictation).",
    )
    parser.add_argument(
        "--language",
        default="en",
        help="Spoken language code (default: en).",
    )
    args = parser.parse_args(argv)

    if not os.path.isfile(args.audio):
        fail(f"audio file not found: {args.audio}", code=2)

    try:
        from faster_whisper import WhisperModel
    except Exception:
        fail(
            "faster-whisper is not installed or failed to load. Install it with: pip install -r requirements.txt",
            code=3,
        )

    try:
        model = WhisperModel(args.model, device="cpu", compute_type="int8")
        segments, _info = model.transcribe(
            args.audio, language=args.language, beam_size=1
        )
        text = "".join(seg.text for seg in segments).strip()
    except Exception as exc:  # noqa: BLE001 - surface any load/decode failure plainly
        fail(f"transcription failed: {exc}", code=1)

    print(json.dumps({"text": text}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
