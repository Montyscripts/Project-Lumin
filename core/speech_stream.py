"""
Speech streaming helpers (Dec 22, 2026).

The web UI used to speak a reply only after the FULL text existed and
one TTS request had synthesized ALL of it — most of the "30 seconds
of silence" in a voice conversation. These helpers let the agent hand
the UI the reply sentence by sentence while it is still being
written:

  * SentenceSplitter turns a token stream into complete sentences as
    early as each one finishes.
  * emit_speech_sentence / emit_speech_done print [SPEECH] JSON lines
    on stdout; server.js already broadcasts stdout to the web UI,
    which queues each sentence for TTS in order (see src/main.tsx).

The final "Agent Response: ..." line is unchanged and still carries
the complete, guard-approved text — speech streaming is an early
preview of the same words, never a different answer. Lanes whose
text can still be replaced by a post-generation guard (creative
writing / persona stories) do NOT live-stream; the agent emits their
sentences from the final text once the guards have passed.
"""

import json
import re
import sys

SPEECH_PREFIX = "[SPEECH] "

# A sentence longer than this is cut at a clause boundary so speech
# can start even when the model writes a very long sentence.
MAX_SENTENCE_CHARS = 240

# Abbreviations whose trailing period does not end a sentence.
_ABBREVIATIONS = (
    "mr.", "mrs.", "ms.", "dr.", "st.", "vs.", "e.g.", "i.e.",
    "etc.", "jr.", "sr.", "prof.", "inc.", "ltd.", "no.", "fig.",
    "u.s.", "u.k.", "a.m.", "p.m.",
)

_TERMINATORS = ".!?…"


def _is_sentence_end(buffer: str, idx: int) -> bool:
    """True when buffer[idx] (a terminator char) really ends a sentence."""
    ch = buffer[idx]
    if ch not in _TERMINATORS:
        return False
    # Decimal point inside a number (3.5) is not a sentence end.
    if ch == "." and idx > 0 and buffer[idx - 1].isdigit() \
            and idx + 1 < len(buffer) and buffer[idx + 1].isdigit():
        return False
    # Ellipsis: only the last dot can end the sentence.
    if ch == "." and idx + 1 < len(buffer) and buffer[idx + 1] == ".":
        return False
    if ch == ".":
        tail = buffer[: idx + 1].lower()
        for abbr in _ABBREVIATIONS:
            if tail.endswith(abbr):
                return False
    return True


class SentenceSplitter:
    """Incrementally splits streamed text into complete sentences.

    feed() returns every sentence completed by the new chunk (in
    order); flush() returns the trailing remainder at end of stream.
    """

    def __init__(self):
        self._buffer = ""

    def feed(self, chunk: str) -> list:
        if chunk:
            self._buffer += chunk
        return self._drain(final=False)

    def flush(self) -> list:
        return self._drain(final=True)

    def _drain(self, final: bool) -> list:
        out = []
        while True:
            sentence = self._next_sentence(final)
            if sentence is None:
                break
            out.append(sentence)
        return out

    def _next_sentence(self, final: bool):
        buf = self._buffer
        if not buf.strip():
            self._buffer = ""
            return None
        # Find the first true sentence end followed by whitespace (or
        # by the end of the buffer on the final drain).
        for i, ch in enumerate(buf):
            if ch not in _TERMINATORS:
                continue
            if not _is_sentence_end(buf, i):
                continue
            # Absorb closing quotes/brackets into the sentence.
            j = i + 1
            while j < len(buf) and buf[j] in "\"'”’)]":
                j += 1
            if j >= len(buf):
                if not final:
                    # More text may follow; wait unless the buffer is
                    # already long enough to be worth speaking.
                    if len(buf) < MAX_SENTENCE_CHARS:
                        return None
                sentence = buf[:j].strip()
                self._buffer = buf[j:]
                return sentence or None
            if buf[j].isspace():
                sentence = buf[:j].strip()
                self._buffer = buf[j:]
                return sentence or None
        if len(buf) >= MAX_SENTENCE_CHARS:
            cut = self._clause_cut(buf)
            if cut > 0:
                sentence = buf[:cut].strip()
                self._buffer = buf[cut:]
                return sentence or None
        if final:
            sentence = buf.strip()
            self._buffer = ""
            return sentence or None
        return None

    @staticmethod
    def _clause_cut(buf: str) -> int:
        """Best split point inside an over-long buffer: last clause
        boundary (comma/semicolon/colon + space) or last space before
        the cap; 0 when there is no safe cut."""
        window = buf[:MAX_SENTENCE_CHARS]
        for sep in (", ", "; ", ": ", " — ", " - "):
            idx = window.rfind(sep)
            if idx >= 40:
                return idx + len(sep)
        idx = window.rfind(" ")
        return idx + 1 if idx >= 40 else 0


def split_sentences(text: str) -> list:
    """Splits a complete text into sentences (tail-path helper)."""
    splitter = SentenceSplitter()
    parts = splitter.feed(text or "")
    parts.extend(splitter.flush())
    return [p for p in parts if p and p.strip()]


# Display-only markup that must never reach the speakers. Mirrors the
# Phase 7 cleaning in core/agent.py (embedded commands, visualizer
# stage directions, asterisks) so a live-streamed sentence sounds the
# same as the same sentence from the final cleaned response.
_COMMAND_RE = re.compile(r"\[COMMAND:\s*[^\]]+\]", re.IGNORECASE)
_VISUALIZER_RE = re.compile(r"\[Visualizer[^\]]*\]", re.IGNORECASE)
_STAGE_RE = re.compile(
    r"\[[^\]]*?(visualizer|theme|shape|glow|hue|color|shift|change|animation)[^\]]*?\]",
    re.IGNORECASE,
)
_BRACKET_RE = re.compile(r"\[[^\]]*\]")
_STAR_SPAN_RE = re.compile(r"\*[^*]*\*")


def clean_for_speech(text: str) -> str:
    """Strips display markup from a sentence headed for TTS."""
    if not text:
        return ""
    cleaned = _COMMAND_RE.sub("", text)
    cleaned = _VISUALIZER_RE.sub("", cleaned)
    cleaned = _STAGE_RE.sub("", cleaned)
    cleaned = _BRACKET_RE.sub("", cleaned)
    cleaned = _STAR_SPAN_RE.sub("", cleaned)
    cleaned = cleaned.replace("*", "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def emit_speech_event(payload: dict, stream=None) -> None:
    """Prints one [SPEECH] JSON line for the web UI speech queue."""
    out = stream if stream is not None else sys.stdout
    print(f"{SPEECH_PREFIX}{json.dumps(payload)}", file=out, flush=True)


def emit_speech_sentence(text: str, stream=None) -> None:
    emit_speech_event({"type": "sentence", "text": text}, stream=stream)


def emit_speech_done(stream=None) -> None:
    emit_speech_event({"type": "done"}, stream=stream)
