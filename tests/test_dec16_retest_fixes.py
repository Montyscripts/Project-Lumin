"""Retest fixes (Dec 16, 2026, second live terminal session).

The user's retest of the terminal voice path showed the story routing
and the Australia search fix working live, but three echo leaks in
one session, plus a dead ChatGPT default:

  (a) A long story's own line, blended with the user's spoken "skip
      this question", was submitted as a planning task — the skip
      got blended into a turn instead of stopping playback, because
      the spoken-text record did not cover the whole reply and no
      blend check existed.
  (b) The "Who are you?" answer echoed back garbled and was
      accepted as a turn.
  (c) TTS READ THE CLOUD LABEL ALOUD ("*— Cloud brain (Gemini
      gemini-3.8-flash) · online*"), and the label then echoed back
      in as the next input. The label is display-only meta; the web
      UI never speaks it, the terminal path must not either.
  (d) The model-lock confirmation was spoken via TTS in the
      terminal path. Lock/status chatter is meta: show, never speak.
  (e) OpenAI shut down `gpt-5` on Dec 11, 2026 — the shipped
      ChatGPT default — and the fallback note misdiagnosed the
      resulting 404 as a key problem. Anthropic retired
      `claude-sonnet-4-5` on Nov 30, 2026 the same way; the current
      IDs per the providers' official docs are `gpt-6.2-sol` and
      `claude-sonnet-5-5`.

Later the same day the user superseded the spoken-skip design
entirely: click-only stop, no listening of any kind during
playback. The blend check added for (a) was removed with the rest
of the phrase machinery; (a) is now prevented structurally — no
mic stream is open while speech plays — and
TestBlendCannotBeCaptured pins that instead.
"""

import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import core.agent as agent_module
from core.agent import LuminAgent
from connectors.cloud_brain import (
    DEFAULT_ANTHROPIC_MODEL,
    DEFAULT_OPENAI_MODEL,
    PROVIDERS,
    _openai_reasoning_era,
    build_openai_request,
)

STORY = (
    "This garden was unlike any other, filled with bioluminescent "
    "plants that glowed like stars in the night sky. The garden was "
    "tended by a wise old octopus named Ollama, who had a deep "
    "understanding of the ocean's secrets."
)
STORY_CHUNK_1 = (
    "This garden was unlike any other, filled with bioluminescent "
    "plants that glowed like stars in the night sky."
)
STORY_CHUNK_2 = (
    "The garden was tended by a wise old octopus named Ollama, who "
    "had a deep understanding of the ocean's secrets."
)
# The incident blend: mostly story echo + a genuine spoken skip +
# a few real user words. Containment lands between 0.5 and 0.65 —
# under the plain echo threshold — so only the blend check catches it.
BLEND = (
    "This garden was unlike any other, filled with bioluminescent "
    "plants that glowed like stars in the night sky. Skip this "
    "question right now, please, because I need to ask about "
    "something else entirely."
)


class _FakeAudioData:
    def __init__(self, *args, **kwargs):
        pass


class _FakeRecognizer:
    def __init__(self, transcript):
        self._transcript = transcript

    def recognize_google(self, audio_data, **kwargs):
        return self._transcript


class _FakeSR:
    UnknownValueError = type("UnknownValueError", (Exception,), {})
    RequestError = type("RequestError", (Exception,), {})

    def __init__(self, transcript):
        self.AudioData = _FakeAudioData
        self.Recognizer = lambda: _FakeRecognizer(transcript)


class _AgentCase(unittest.TestCase):
    def setUp(self):
        self.agent = LuminAgent()
        self.agent.ollama_client = MagicMock()

    def _listen_with_transcript(self, transcript):
        self.agent._record_until_silence = lambda: np.full(16000, 1000, dtype=np.int16)
        with patch.object(agent_module, "VOICE_STT_OK", True), \
                patch.object(agent_module, "sr", _FakeSR(transcript), create=True), \
                patch.object(agent_module, "sd", object(), create=True), \
                patch.object(agent_module, "np", np, create=True):
            return self.agent._listen_for_speech()

    def _arm_speech(self, spoken, ended_seconds_ago=0.0):
        self.agent._last_spoken_text = spoken
        self.agent._last_speech_end_monotonic = time.monotonic() - ended_seconds_ago

    def _capture_speech(self):
        """Run play_speech_response with the TTS engine stubbed out;
        returns the list of texts actually sent to the engine."""
        captured = []
        self.agent.tool_registry = MagicMock()
        self.agent.tool_registry._get_config.return_value = {}
        self.agent.local_tts.speak_text = (
            lambda text, tts_cache=None: captured.append(text) or True
        )
        return captured


class TestSpokenRecordAccumulates(_AgentCase):
    def test_early_chunk_echo_is_discarded(self):
        captured = self._capture_speech()
        # One reply spoken through two back-to-back calls.
        self.agent.play_speech_response(STORY_CHUNK_1)
        self.agent.play_speech_response(STORY_CHUNK_2)
        self.assertEqual(len(captured), 2)
        # The record covers the WHOLE reply, not just the last chunk.
        self.assertIn("bioluminescent", self.agent._last_spoken_text)
        self.assertIn("octopus", self.agent._last_spoken_text)
        # An echo of the FIRST chunk is now recognized as echo...
        self.assertTrue(self.agent._is_echo_of_last_speech(STORY_CHUNK_1))
        # ...and never reaches the turn pipeline.
        self.assertEqual(self._listen_with_transcript(STORY_CHUNK_1), "")

    def test_record_resets_after_the_echo_window(self):
        self._capture_speech()
        self.agent.play_speech_response(STORY_CHUNK_1)
        # Long after the window, a new reply starts a fresh record.
        self.agent._last_speech_end_monotonic = time.monotonic() - 120.0
        self.agent.play_speech_response("The capital of Australia is Canberra.")
        self.assertNotIn("bioluminescent", self.agent._last_spoken_text)
        self.assertIn("Canberra", self.agent._last_spoken_text)


class TestBlendCannotBeCaptured(_AgentCase):
    """The blend incident (a) is now impossible by construction, and
    the mitigation it originally pinned — a skip-phrase check on
    post-speech transcripts — is GONE again on the user's final spec:
    click-only stop, no listening of any kind during playback. The
    blend needed an open mic while the story played (the old skip
    monitor); with no mic stream open during playback there is
    nothing to blend into. What remains pinned here: the phrase
    machinery does not exist, playback opens no mic stream, and a
    genuine question that merely mentions skipping is untouched."""

    def test_skip_phrase_machinery_is_gone(self):
        self.assertFalse(hasattr(self.agent, "_check_voice_skip"))
        self.assertFalse(hasattr(type(self.agent), "VOICE_SKIP_PHRASES"))
        self.assertFalse(hasattr(self.agent, "_voice_skip_monitor_loop"))

    def test_playback_opens_no_microphone_stream(self):
        captured = self._capture_speech()
        opened = []

        class _ExplodingStream:
            def __init__(self, *a, **k):
                opened.append(1)
                raise AssertionError("mic stream opened during playback")

        fake_sd = MagicMock()
        fake_sd.InputStream = _ExplodingStream
        with patch.object(agent_module, "sd", fake_sd, create=True):
            self.agent.play_speech_response(STORY_CHUNK_1)
        self.assertEqual(len(captured), 1, "the answer was still spoken")
        self.assertEqual(opened, [], "no mic stream may open while speech plays")

    def test_genuine_skip_question_is_still_accepted(self):
        # A real follow-up question that merely MENTIONS skipping has
        # low echo containment and must reach the pipeline untouched.
        self._arm_speech(STORY)
        question = "how do I skip this step in the installer"
        self.assertEqual(self._listen_with_transcript(question), question)


class TestMetaNeverSpoken(_AgentCase):
    def test_cloud_label_is_stripped_before_tts(self):
        captured = self._capture_speech()
        reply = (
            "Close enough — though usually spelled LUMIN and Ollama! "
            "What are we working on next?\n\n"
            "*— Cloud brain (Gemini gemini-3.8-flash) · online*"
        )
        self.agent.play_speech_response(reply)
        self.assertEqual(len(captured), 1)
        self.assertNotIn("Cloud brain", captured[0])
        self.assertNotIn("online", captured[0])
        self.assertIn("Close enough", captured[0])
        # The spoken record is exactly what was sent to TTS — no label
        # in it, so a label echo can never match (or be produced).
        self.assertNotIn("Cloud brain", self.agent._last_spoken_text)

    def test_strip_tts_meta_unit(self):
        strip = LuminAgent._strip_tts_meta
        self.assertEqual(
            strip("Answer.\n\n*— Cloud brain (ChatGPT gpt-6.2-sol) · online*"),
            "Answer.",
        )
        self.assertEqual(strip("Just an answer."), "Just an answer.")

    def test_lock_confirmation_is_shown_never_spoken(self):
        captured = self._capture_speech()
        self.agent.play_speech_response(
            "Model locked to Cloud Brain (Gemini gemini-3.8-flash). "
            "Conversational questions go to Gemini when online; tasks "
            "that need local tools stay local, and if the cloud brain "
            "is unavailable, the local model answers and says why."
        )
        self.agent.play_speech_response("LUMIN model target locked to: dolphin3.")
        self.assertEqual(captured, [])
        # Nothing was spoken, so nothing was recorded as spoken.
        self.assertEqual(self.agent._last_spoken_text, "")

    def test_normal_answer_is_still_spoken(self):
        captured = self._capture_speech()
        self.agent.play_speech_response("The capital of Australia is Canberra.")
        self.assertEqual(len(captured), 1)
        self.assertIn("Canberra", captured[0])


class TestCloudModelDefaults(_AgentCase):
    def test_shipped_defaults_are_current(self):
        # OpenAI shut down gpt-5 on Dec 11, 2026; Anthropic retired
        # claude-sonnet-4-5 on Nov 30, 2026. The defaults are the
        # replacements named in the providers' official docs.
        self.assertEqual(DEFAULT_OPENAI_MODEL, "gpt-6.2-sol")
        self.assertNotEqual(DEFAULT_OPENAI_MODEL, "gpt-5")
        self.assertEqual(DEFAULT_ANTHROPIC_MODEL, "claude-sonnet-5-5")
        self.assertEqual(PROVIDERS["openai"]["default_model"], "gpt-6.2-sol")
        self.assertEqual(PROVIDERS["anthropic"]["default_model"], "claude-sonnet-5-5")
        self.assertEqual(
            LuminAgent._CLOUD_BRAIN_PROVIDER_MODELS["openai"], "gpt-6.2-sol")
        self.assertEqual(
            LuminAgent._CLOUD_BRAIN_PROVIDER_MODELS["anthropic"], "claude-sonnet-5-5")

    def test_reasoning_era_detection(self):
        for model in ("gpt-5", "gpt-6.2-sol", "gpt-5.1", "o3", "o4-mini"):
            self.assertTrue(_openai_reasoning_era(model), model)
        for model in ("gpt-4o", "gpt-4.1", "gpt-4o-mini", "gpt-3.5-turbo"):
            self.assertFalse(_openai_reasoning_era(model), model)

    def test_new_default_uses_reasoning_era_shape(self):
        _url, _headers, body = build_openai_request(
            DEFAULT_OPENAI_MODEL, "sk-test", "Hello?", "Be brief.", 256, 0.7)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["model"], "gpt-6.2-sol")
        self.assertEqual(data["max_completion_tokens"], 256)
        self.assertNotIn("max_tokens", data)
        self.assertNotIn("temperature", data)

    def test_legacy_model_keeps_legacy_shape(self):
        _url, _headers, body = build_openai_request(
            "gpt-4o", "sk-test", "Hello?", "Be brief.", 256, 0.7)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["max_tokens"], 256)
        self.assertEqual(data["temperature"], 0.7)
        self.assertNotIn("max_completion_tokens", data)


class TestDeprecatedModelErrorMapping(_AgentCase):
    def test_openai_deprecated_model_maps_to_model_hint(self):
        # The user's exact live error (his key was fine; the model died).
        # force_model is cleared explicitly: other suites exercise the
        # selector lock against the shared dev config, and this test
        # must judge the note for THIS configuration only.
        self.agent.force_model = None
        self.agent.cloud_brain_config = {
            "provider": "openai", "models": {"openai": "gpt-5"},
        }
        note = self.agent._cloud_brain_failed_note(
            "ChatGPT API error: The model `gpt-5` has been deprecated, "
            "learn more here: https://platform.openai.com/docs/deprecations "
            "(HTTP 404).",
            provider="openai",
        )
        self.assertIn("Change the model name in Settings → Cloud Brain", note)
        self.assertIn("gpt-5", note)
        self.assertNotIn("check the key", note.lower())
        self.assertNotIn("Paste a fresh key", note)

    def test_anthropic_retired_model_maps_to_model_hint(self):
        note = self.agent._cloud_brain_failed_note(
            "Claude API error: model: claude-sonnet-4-5 (HTTP 404).",
            provider="anthropic",
        )
        self.assertIn("Change the model name in Settings → Cloud Brain", note)
        self.assertNotIn("check the key", note.lower())

    def test_real_key_error_still_maps_to_key_hint(self):
        note = self.agent._cloud_brain_failed_note(
            "ChatGPT API key not valid: Incorrect API key provided "
            "(HTTP 401). Paste a fresh key in Settings → Cloud Brain.",
            provider="openai",
        )
        self.assertIn("Paste a fresh key", note)
        self.assertNotIn("Change the model name", note)


if __name__ == "__main__":
    unittest.main()
