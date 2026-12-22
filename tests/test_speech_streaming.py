"""
Tests for the Dec 22, 2026 latency build:

- OllamaProvider keep_alive: every generate / generate_stream /
  load_model request carries the keep_alive setting (default -1, the
  model stays resident) so a conversation never pays a cold model
  load mid-chat. Env override honored.
- num_ctx cap: local chat requests default to 4096 unless a larger
  context is explicitly configured (kwarg or LUMIN_NUM_CTX).
- generate_stream: NDJSON token stream is yielded chunk by chunk
  with stream=true in the payload.
- SentenceSplitter: incremental sentence splitting (abbreviations,
  decimals, ellipses, over-long clause cuts, flush tail).
- Agent speech streaming: [SPEECH] sentence events are emitted for
  plain conversational turns, withheld for guarded turns (writing /
  persona lanes, media turns), and held back while a partial reply
  could still be the identity blurb a post-generation guard would
  replace.
"""

import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

from core.speech_stream import SentenceSplitter, clean_for_speech, split_sentences
from llm.providers.ollama import (
    OllamaProvider,
    resolve_keep_alive_setting,
    resolve_num_ctx_setting,
)


def _mock_urlopen_capture(captured, response_obj):
    def _fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return response_obj
    return _fake_urlopen


class _FakeStreamResponse:
    """Mimics the context-manager + line-iterable shape of an
    Ollama NDJSON streaming response."""

    def __init__(self, lines):
        self._lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._lines)


class TestKeepAliveAndContextSettings(unittest.TestCase):
    def test_keep_alive_default_is_resident_forever(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LUMIN_OLLAMA_KEEP_ALIVE", None)
            self.assertEqual(resolve_keep_alive_setting(), -1)

    def test_keep_alive_env_overrides(self):
        with patch.dict(os.environ, {"LUMIN_OLLAMA_KEEP_ALIVE": "30m"}):
            self.assertEqual(resolve_keep_alive_setting(), "30m")
        with patch.dict(os.environ, {"LUMIN_OLLAMA_KEEP_ALIVE": "0"}):
            self.assertEqual(resolve_keep_alive_setting(), 0)
        self.assertEqual(resolve_keep_alive_setting("45m"), "45m")
        self.assertEqual(resolve_keep_alive_setting(120), 120)

    def test_num_ctx_defaults_to_cap(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LUMIN_NUM_CTX", None)
            self.assertEqual(resolve_num_ctx_setting({}), 4096)
            self.assertEqual(resolve_num_ctx_setting({"num_ctx": 8192}), 8192)

    def test_num_ctx_env_override(self):
        with patch.dict(os.environ, {"LUMIN_NUM_CTX": "16384"}):
            self.assertEqual(resolve_num_ctx_setting({}), 16384)

    def test_num_ctx_governor_is_capped(self):
        governor = MagicMock()
        governor.get_max_context_length.return_value = 32768
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LUMIN_NUM_CTX", None)
            self.assertEqual(resolve_num_ctx_setting({}, governor), 4096)
        governor.get_max_context_length.return_value = 2048
        self.assertEqual(resolve_num_ctx_setting({}, governor), 2048)


class TestProviderPayloads(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LUMIN_OLLAMA_KEEP_ALIVE", None)
            os.environ.pop("LUMIN_NUM_CTX", None)
            self.provider = OllamaProvider(base_url="http://localhost:11434")

    def test_generate_carries_keep_alive_and_ctx_cap(self):
        captured = {}
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({"response": "hi"}).encode("utf-8")
        ctx = MagicMock()
        ctx.__enter__.return_value = mock_resp
        with patch("urllib.request.urlopen", _mock_urlopen_capture(captured, ctx)):
            out = self.provider.generate(prompt="hello", model="llama3.1:8b")
        self.assertEqual(out, "hi")
        self.assertEqual(captured["payload"]["keep_alive"], -1)
        self.assertEqual(captured["payload"]["options"]["num_ctx"], 4096)
        self.assertFalse(captured["payload"]["stream"])

    def test_generate_stream_yields_chunks_with_keep_alive(self):
        captured = {}
        lines = [
            json.dumps({"response": "Hello ", "done": False}).encode("utf-8"),
            json.dumps({"response": "there.", "done": False}).encode("utf-8"),
            json.dumps({"response": "", "done": True}).encode("utf-8"),
        ]
        resp = _FakeStreamResponse(lines)
        with patch("urllib.request.urlopen", _mock_urlopen_capture(captured, resp)):
            chunks = list(self.provider.generate_stream(prompt="hi", model="llama3.1:8b"))
        self.assertEqual(chunks, ["Hello ", "there."])
        self.assertTrue(captured["payload"]["stream"])
        self.assertEqual(captured["payload"]["keep_alive"], -1)
        self.assertEqual(captured["payload"]["options"]["num_ctx"], 4096)

    def test_capabilities_report_streaming(self):
        caps = self.provider.get_capabilities("llama3.1:8b")
        self.assertTrue(caps.supports_streaming)

    def test_load_model_uses_keep_alive_setting(self):
        captured = {}
        mock_resp = MagicMock()
        mock_resp.status = 200
        ctx = MagicMock()
        ctx.__enter__.return_value = mock_resp
        with patch("urllib.request.urlopen", _mock_urlopen_capture(captured, ctx)):
            ok = self.provider.load_model("dolphin3")
        self.assertTrue(ok)
        self.assertEqual(captured["payload"]["keep_alive"], -1)


class TestSentenceSplitter(unittest.TestCase):
    def test_basic_sentences_across_chunks(self):
        sp = SentenceSplitter()
        self.assertEqual(sp.feed("Hello there. How "), ["Hello there."])
        # A sentence ending exactly at the buffer end is held until
        # more text (or flush) proves it complete.
        self.assertEqual(sp.feed("are you? Great."), ["How are you?"])
        self.assertEqual(sp.flush(), ["Great."])

    def test_abbreviations_and_decimals_do_not_split(self):
        sp = SentenceSplitter()
        out = sp.feed("Dr. Smith paid 3.5 dollars. Nice one.")
        out += sp.flush()
        self.assertEqual(out, ["Dr. Smith paid 3.5 dollars.", "Nice one."])

    def test_ellipsis_and_quotes(self):
        sp = SentenceSplitter()
        out = sp.feed('Wait... she said "go home." Then left.')
        out += sp.flush()
        self.assertEqual(out, ["Wait...", 'she said "go home."', "Then left."])

    def test_flush_returns_tail(self):
        sp = SentenceSplitter()
        self.assertEqual(sp.feed("No terminator here"), [])
        self.assertEqual(sp.flush(), ["No terminator here"])

    def test_split_sentences_whole_text(self):
        self.assertEqual(
            split_sentences("One. Two! Three? Four"),
            ["One.", "Two!", "Three?", "Four"],
        )

    def test_clean_for_speech_strips_markup(self):
        # Mirrors the agent's Phase 7 cleaning: bracket commands go,
        # and *...* spans (stage directions / emphasis) are removed
        # with their content, exactly as whole-reply speech does.
        self.assertEqual(
            clean_for_speech("Sure [COMMAND: CHANGE_THEME=red] thing."),
            "Sure thing.",
        )
        self.assertEqual(
            clean_for_speech("Sure thing, *smiling* today."),
            "Sure thing, today.",
        )


class TestAgentSpeechStreaming(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from core.agent import LuminAgent
        cls.agent = LuminAgent()

    def _run_stream(self, chunks, stream_ok=True):
        agent = self.agent
        agent._turn_speech_streamed = False
        fake_client = MagicMock()
        fake_client.generate_stream = MagicMock(return_value=iter(chunks))
        original = agent.ollama_client
        agent.ollama_client = fake_client
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                result = agent._generate_with_speech_stream(
                    prompt="q", system_instruction="sys",
                    model="llama3.1:8b", stream_ok=stream_ok,
                )
        finally:
            agent.ollama_client = original
        speech_lines = [
            json.loads(line[len("[SPEECH] "):])
            for line in buf.getvalue().splitlines()
            if line.startswith("[SPEECH] ")
        ]
        return result, speech_lines, agent._turn_speech_streamed

    def test_plain_turn_streams_sentences(self):
        with patch.dict(os.environ, {"LUMIN_WEB_UI": "1"}):
            result, events, streamed = self._run_stream(
                ["The sky is ", "blue today. ", "It is a ", "fine morning."]
            )
        self.assertEqual(result, "The sky is blue today. It is a fine morning.")
        self.assertTrue(streamed)
        texts = [e["text"] for e in events if e["type"] == "sentence"]
        self.assertEqual(texts, ["The sky is blue today.", "It is a fine morning."])

    def test_stream_not_ok_emits_nothing(self):
        with patch.dict(os.environ, {"LUMIN_WEB_UI": "1"}):
            result, events, streamed = self._run_stream(
                ["Hello there. ", "General Kenobi."], stream_ok=False
            )
        self.assertEqual(result, "Hello there. General Kenobi.")
        self.assertEqual(events, [])
        self.assertFalse(streamed)

    def test_identity_blurb_is_never_streamed(self):
        blurb = (
            "I am LUMIN, a high-fidelity, local-first AI software "
            "engineering partner running via Ollama on your machine."
        )
        with patch.dict(os.environ, {"LUMIN_WEB_UI": "1"}):
            result, events, streamed = self._run_stream([blurb])
        self.assertEqual(result, blurb)
        self.assertEqual(events, [])
        self.assertFalse(streamed)

    def test_refusal_text_stops_the_stream(self):
        with patch.dict(os.environ, {"LUMIN_WEB_UI": "1"}):
            result, events, streamed = self._run_stream(
                ["As an AI, I cannot describe this image at all. ", "More text here."]
            )
        self.assertEqual(events, [])
        self.assertFalse(streamed)

    def test_stream_permitted_gating(self):
        agent = self.agent
        with patch.dict(os.environ, {"LUMIN_WEB_UI": "1"}):
            self.assertTrue(agent._speech_stream_permitted("chat", "how was your day", None))
            self.assertFalse(agent._speech_stream_permitted("writing", "write a story", None))
            self.assertFalse(agent._speech_stream_permitted("uncensored_writing", "write a story", None))
            self.assertFalse(agent._speech_stream_permitted("chat", "describe this video", None))
            self.assertFalse(agent._speech_stream_permitted("chat", "what is this", "img.png"))
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LUMIN_WEB_UI", None)
            self.assertFalse(agent._speech_stream_permitted("chat", "how was your day", None))

    def test_emit_for_text_splits_sentences(self):
        agent = self.agent
        buf = io.StringIO()
        with patch.dict(os.environ, {"LUMIN_WEB_UI": "1"}):
            with redirect_stdout(buf):
                agent._emit_speech_for_text("First one. Second one! And a tail")
        lines = [l for l in buf.getvalue().splitlines() if l.startswith("[SPEECH] ")]
        events = [json.loads(l[len("[SPEECH] "):]) for l in lines]
        self.assertEqual(
            [e.get("text") for e in events if e["type"] == "sentence"],
            ["First one.", "Second one!", "And a tail"],
        )
        self.assertEqual(events[-1]["type"], "done")


if __name__ == "__main__":
    unittest.main()
