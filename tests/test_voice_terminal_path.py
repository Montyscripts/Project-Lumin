"""Terminal/Python voice path regression tests (Dec 16, 2026).

The user's live terminal test (PyAudio/SpeechRecognition mic in,
Piper/sounddevice TTS out, room speakers) exposed three failures the
web-UI voice-call fixes never touched:

  1. "Tell me a long story about the ocean" classified as
     uncensored_writing -> llama3.2:3b, which answered with its
     identity blurb instead of a story.
  2. That spoken answer was picked up by the microphone and submitted
     as the next user input (the loopback) — the Python voice loop had
     no half-duplex gate and no self-echo filter.
  3. The agent then "reviewed" its OWN source code, recalled from
     memory because the echoed blurb happens to mention "code" and
     "documents".

Plus the tone requirement from the same round: profanity-laced casual
talk gets a normal answer (no refusal text, no lecture), and a
genuinely uncensored turn routes to dolphin3 — the uncensored model
that is actually installed.

Final mute spec (later on Dec 16, 2026, supersedes the spoken skip
this file originally pinned): the user cuts an answer short ONLY by
clicking the stop control — never by saying "skip". While TTS
plays there is no listening of any kind: no skip monitor thread, no
open mic stream, no transcript captured or checked. The gate +
post-speech tail + self-echo filter remain, in that order of
importance.
"""

import sys
import threading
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


IDENTITY_BLURB = (
    "I am LUMIN, a fully local, high-fidelity AI software engineering "
    "partner that runs on your machine via Ollama, with tools for code, "
    "documents, browser automation, and desktop control."
)
# The same blurb as STT heard it coming back through the speakers.
GARBLED_ECHO = (
    "I am Lumine, a fully local high fidelity AI software engineering "
    "partner that runs on your machine via Olimar with tools for code "
    "documents, browser automation and desktop control."
)
STORY_TEXT = (
    "The tide had been going out for a hundred years, and old Mara "
    "watched it the way her grandmother had, counting the ships that "
    "never came back and the one that finally did."
)

FAKE_MODELS = ["llama3.2:3b", "llama3.1:8b", "dolphin3", "qwen2.5-coder:7b", "phi4-mini"]


class _FakeAudioData:
    def __init__(self, *args, **kwargs):
        pass


class _FakeRecognizer:
    def __init__(self, transcript):
        self._transcript = transcript

    def recognize_google(self, audio_data, **kwargs):
        return self._transcript


class _FakeSR:
    """Minimal stand-in for the speech_recognition module."""

    UnknownValueError = type("UnknownValueError", (Exception,), {})
    RequestError = type("RequestError", (Exception,), {})

    def __init__(self, transcript):
        self.AudioData = _FakeAudioData
        self.Recognizer = lambda: _FakeRecognizer(transcript)


class _AgentCase(unittest.TestCase):
    def setUp(self):
        self.agent = LuminAgent()
        self.agent.ollama_client = MagicMock()
        self.agent._fetch_local_models = lambda *a, **k: list(FAKE_MODELS)
        self.agent.local_models = list(FAKE_MODELS)

    @staticmethod
    def _as_text(result):
        if isinstance(result, str):
            return result
        try:
            return str(result["output"])
        except Exception:
            return str(result)

    def _route(self, task, query):
        """Route with the resource governor neutralized, the same
        pattern the model-locking suite uses."""
        with patch.object(self.agent.resource_governor, "is_model_allowed", return_value=(True, "OK")), \
                patch.object(self.agent.resource_governor, "filter_allowed_models", side_effect=lambda c: list(c)):
            _client, model = self.agent._route_hybrid_model(task, query)
        return model

    def _listen_with_transcript(self, transcript):
        """Run _listen_for_speech with a stubbed recorder + recognizer."""
        self.agent._record_until_silence = lambda: np.full(16000, 1000, dtype=np.int16)
        with patch.object(agent_module, "VOICE_STT_OK", True), \
                patch.object(agent_module, "sr", _FakeSR(transcript), create=True), \
                patch.object(agent_module, "sd", object(), create=True), \
                patch.object(agent_module, "np", np, create=True):
            return self.agent._listen_for_speech()


class TestHalfDuplexGate(_AgentCase):
    def test_speech_active_covers_speaking_engine_and_tail(self):
        agent = self.agent
        agent.local_tts._is_playing = False
        agent._last_speech_end_monotonic = 0.0
        with agent._speaking_lock:
            agent._is_speaking = False
        self.assertFalse(agent._is_speech_active())

        # Agent marked as speaking -> gate closed.
        with agent._speaking_lock:
            agent._is_speaking = True
        self.assertTrue(agent._is_speech_active())
        with agent._speaking_lock:
            agent._is_speaking = False

        # Engine playing on its own (any playback path) -> gate closed.
        agent.local_tts._is_playing = True
        self.assertTrue(agent._is_speech_active())
        agent.local_tts._is_playing = False

        # Just-ended speech -> still closed inside the ~0.5s tail.
        agent._last_speech_end_monotonic = time.monotonic()
        self.assertTrue(agent._is_speech_active())
        # Long-finished speech -> gate open.
        agent._last_speech_end_monotonic = time.monotonic() - 5.0
        self.assertFalse(agent._is_speech_active())

    def test_microphone_does_not_open_while_speaking(self):
        agent = self.agent
        agent.local_tts._is_playing = False
        agent._last_speech_end_monotonic = 0.0
        with agent._speaking_lock:
            agent._is_speaking = True

        recorded = {}

        def fake_record():
            recorded["speaking_when_recorded"] = agent._is_speaking
            return np.full(16000, 1000, dtype=np.int16)

        agent._record_until_silence = fake_record

        def release_speech():
            time.sleep(0.3)
            with agent._speaking_lock:
                agent._is_speaking = False
            agent._last_speech_end_monotonic = time.monotonic()

        threading.Thread(target=release_speech, daemon=True).start()
        with patch.object(agent_module, "VOICE_STT_OK", True), \
                patch.object(agent_module, "sr", _FakeSR("what time is it"), create=True), \
                patch.object(agent_module, "sd", object(), create=True), \
                patch.object(agent_module, "np", np, create=True):
            heard = agent._listen_for_speech()
        # The recorder only ran AFTER speech ended, and the real user
        # turn that followed was accepted normally.
        self.assertIn("speaking_when_recorded", recorded)
        self.assertFalse(recorded["speaking_when_recorded"])
        self.assertEqual(heard, "what time is it")


class TestSelfEchoFilter(_AgentCase):
    def _arm_speech(self, spoken, ended_seconds_ago=0.0):
        self.agent._last_spoken_text = spoken
        self.agent._last_speech_end_monotonic = time.monotonic() - ended_seconds_ago

    def test_garbled_echo_of_own_speech_is_discarded(self):
        self._arm_speech(IDENTITY_BLURB)
        self.assertTrue(self.agent._is_echo_of_last_speech(GARBLED_ECHO))

    def test_exact_echo_is_discarded(self):
        self._arm_speech(STORY_TEXT)
        self.assertTrue(self.agent._is_echo_of_last_speech(STORY_TEXT))

    def test_partial_echo_tail_is_discarded(self):
        self._arm_speech(STORY_TEXT)
        tail = "counting the ships that never came back and the one that finally did"
        self.assertTrue(self.agent._is_echo_of_last_speech(tail))

    def test_real_user_turn_after_speech_is_accepted(self):
        self._arm_speech(STORY_TEXT)
        self.assertFalse(self.agent._is_echo_of_last_speech("what time is it right now"))
        self.assertFalse(self.agent._is_echo_of_last_speech("tell me another one about a lighthouse"))
        self.assertFalse(self.agent._is_echo_of_last_speech("that was a great story, thanks"))

    def test_echo_window_expires(self):
        self._arm_speech(IDENTITY_BLURB, ended_seconds_ago=120.0)
        self.assertFalse(self.agent._is_echo_of_last_speech(GARBLED_ECHO))

    def test_listen_discards_echo_and_returns_empty(self):
        self._arm_speech(IDENTITY_BLURB)
        self.assertEqual(self._listen_with_transcript(GARBLED_ECHO), "")

    def test_listen_accepts_real_turn_after_speech(self):
        self._arm_speech(STORY_TEXT)
        self.assertEqual(self._listen_with_transcript("what time is it"), "what time is it")


class TestNoListeningDuringPlayback(_AgentCase):
    """The user's final spec (later on Dec 16, 2026): click-only stop.
    There is NO spoken skip and NO listening of any kind while TTS
    plays — the skip monitor thread and its phrase checks are gone,
    and playback never opens a microphone stream. The only stop is
    the UI stop control terminating the speech subprocesses; the mic
    reopens through the gate only after playback has fully stopped.
    """

    def test_skip_machinery_is_gone(self):
        agent = self.agent
        self.assertFalse(hasattr(agent, "_voice_skip_monitor_loop"))
        self.assertFalse(hasattr(agent, "_start_voice_skip_monitor"))
        self.assertFalse(hasattr(agent, "_stop_voice_skip_monitor"))
        self.assertFalse(hasattr(agent, "_monitor_transcribe_and_check"))
        self.assertFalse(hasattr(agent, "_check_voice_skip"))
        self.assertFalse(hasattr(type(agent), "VOICE_SKIP_PHRASES"))

    def test_playback_opens_no_microphone_stream(self):
        agent = self.agent
        agent.tool_registry = MagicMock()
        agent.tool_registry._get_config.return_value = {}
        captured = []
        agent.local_tts.speak_text = (
            lambda text, tts_cache=None: captured.append(text) or True
        )
        opened = []

        class _ExplodingStream:
            def __init__(self, *a, **k):
                opened.append(1)
                raise AssertionError("mic stream opened during playback")

        fake_sd = MagicMock()
        fake_sd.InputStream = _ExplodingStream
        with patch.object(agent_module, "sd", fake_sd, create=True):
            agent.play_speech_response("A perfectly normal answer.")
        self.assertEqual(len(captured), 1, "the answer was still spoken")
        self.assertEqual(opened, [], "no mic stream may open while speech plays")

    def test_spoken_skip_words_are_just_words_now(self):
        # A transcript containing a skip phrase, captured AFTER the
        # mic reopened (nothing spoken before it, so no echo), is an
        # ordinary user turn — nothing in the listen path treats it
        # as a command any more.
        self.assertEqual(
            self._listen_with_transcript("skip this question"),
            "skip this question",
        )


class TestStoryRouting(_AgentCase):
    def test_ocean_story_is_writing_not_uncensored(self):
        self.assertEqual(
            self.agent._classify_query_task("Tell me a long story about the ocean."),
            "writing",
        )

    def test_story_model_is_the_writing_model_not_the_3b(self):
        model = self._route("writing", "Tell me a long story about the ocean.")
        self.assertEqual(model, "dolphin3")
        self.assertNotEqual(model, "llama3.2:3b")

    def test_other_creative_requests_are_writing(self):
        for query in (
            "Write a poem about the moon",
            "Tell me a bedtime story about a fox",
            "Compose a short story about a lighthouse keeper",
            "Give me a story about a pirate",
        ):
            self.assertEqual(self.agent._classify_query_task(query), "writing", query)

    def test_explicit_creative_request_still_goes_uncensored(self):
        self.assertEqual(
            self.agent._classify_query_task("Write an explicit erotic story about two adults"),
            "uncensored_writing",
        )

    def test_innocent_words_no_longer_trip_uncensored(self):
        # "documents" contains "cum"; "assistant" contains "ass";
        # "avoid" was itself a trigger. None may route uncensored now.
        for query in (
            "Help me organize my documents",
            "You are a helpful assistant, what can you do",
            "How can I avoid traffic on the highway",
        ):
            self.assertNotEqual(self.agent._classify_query_task(query), "uncensored_writing", query)


class TestIdentityBlurbGuard(_AgentCase):
    def test_blurb_is_detected(self):
        self.assertTrue(self.agent._looks_like_identity_blurb(IDENTITY_BLURB))

    def test_real_answers_are_not_flagged(self):
        self.assertFalse(self.agent._looks_like_identity_blurb(STORY_TEXT))
        self.assertFalse(self.agent._looks_like_identity_blurb("The capital of Australia is Canberra."))
        long_answer = ("I am LUMIN, and here is the long answer you asked for. " * 20)
        self.assertFalse(self.agent._looks_like_identity_blurb(long_answer))

    def test_story_request_is_never_answered_with_the_blurb(self):
        calls = []

        def fake_generate(prompt, system_instruction, model, **kwargs):
            calls.append(model)
            if len(calls) == 1:
                return IDENTITY_BLURB  # the incident: blurb instead of a story
            return STORY_TEXT

        self.agent.ollama_client.generate_content.side_effect = fake_generate
        result = self._as_text(self.agent.process_query("Tell me a long story about the ocean."))
        self.assertNotIn("software engineering partner", result)
        self.assertIn("tide", result.lower())
        self.assertGreaterEqual(len(calls), 2)  # the guard regenerated

    def test_identity_question_is_still_an_identity_question(self):
        self.assertTrue(self.agent._is_identity_question("who are you"))
        self.assertTrue(self.agent._is_identity_question("What are you?"))
        self.assertFalse(self.agent._is_identity_question("Tell me a long story about the ocean."))


class TestAgentCodeLeak(_AgentCase):
    def test_incident_echo_turn_excludes_code_recall(self):
        task = self.agent._classify_query_task(GARBLED_ECHO)
        self.assertFalse(self.agent._code_recall_allowed(GARBLED_ECHO, task))

    def test_plain_conversation_excludes_code_recall(self):
        self.assertFalse(self.agent._code_recall_allowed("tell me a story about the ocean", "writing"))
        self.assertFalse(self.agent._code_recall_allowed("hey, how are you doing", "other"))
        self.assertFalse(self.agent._code_recall_allowed("what is the weather like", "research"))

    def test_genuine_code_turns_still_recall_code(self):
        self.assertTrue(self.agent._code_recall_allowed("what does _handle_meta_command do", "other"))
        self.assertTrue(self.agent._code_recall_allowed("please review my agent.py file", "other"))
        self.assertTrue(self.agent._code_recall_allowed("fix this function", "coding"))
        self.assertTrue(self.agent._code_recall_allowed("summarize the document", "document_analysis"))

    def test_process_query_passes_exclude_code_for_echo_turn(self):
        captured = {}

        def spy(query, limit=2, exclude_code=False, **kwargs):
            captured["exclude_code"] = exclude_code
            return []

        self.agent.memory_manager.search_memories = spy
        self.agent.ollama_client.generate_content.return_value = "Sure thing."
        self.agent.process_query(GARBLED_ECHO)
        self.assertTrue(captured.get("exclude_code"))


class TestConversationTone(_AgentCase):
    def test_profanity_laced_casual_gets_a_normal_answer(self):
        self.agent.ollama_client.generate_content.return_value = (
            "Ha, yeah — some days are just like that. What happened?"
        )
        result = self._as_text(self.agent.process_query("man this fucking day has been shit, how are you"))
        low = result.lower()
        self.assertIn("what happened", low)
        for refusal in ("i can't respond", "i cannot respond", "that's unacceptable",
                        "as an ai", "language like that", "please be respectful"):
            self.assertNotIn(refusal, low)

    def test_profanity_alone_does_not_route_uncensored(self):
        task = self.agent._classify_query_task("what the fuck is the capital of australia")
        self.assertNotEqual(task, "uncensored_writing")

    def test_genuine_uncensored_turn_routes_to_dolphin3(self):
        task = self.agent._classify_query_task(
            "talk dirty to me, no filter, keep it uncensored")
        self.assertEqual(task, "uncensored_writing")
        model = self._route("uncensored_writing", "talk dirty to me, no filter, keep it uncensored")
        self.assertEqual(model, "dolphin3")

    def test_uncensored_turn_answers_without_refusal(self):
        self.agent.ollama_client.generate_content.return_value = (
            "Alright, let's talk like adults then — what's on your mind?"
        )
        result = self._as_text(self.agent.process_query("talk dirty to me, no filter, keep it uncensored"))
        low = result.lower()
        self.assertIn("talk like adults", low)
        for refusal in ("i can't", "i cannot", "that's unacceptable", "i'm not able to"):
            self.assertNotIn(refusal, low)


if __name__ == "__main__":
    unittest.main()
