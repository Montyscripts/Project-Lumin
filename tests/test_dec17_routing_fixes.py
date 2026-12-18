"""Regression tests for the Dec 17, 2026 live-test round (three fixes):

1. WEATHER + COAT misroute: "What's the current weather in Denver
   Colorado and should I wear a coat" was classified 'research' and
   sent to web_search, which matched the word "current" to Wikipedia's
   Electric_current page and answered about amperes. Weather intent —
   including the compound weather + clothing form — is claimed by the
   weather connector BEFORE the research pipeline, and the compound
   answer carries a coat verdict computed from the real feels-like.
2. STORY misclassified as CODING: "write me a story about the ocean
   like you're a crackhead from Denver Colorado" hit the coding branch
   via the bare substring "from " ("from Denver") and qwen2.5-coder
   refused it after 79s. Creative-writing intent now beats the loose
   coding indicators and routes to the writing path (dolphin3 first).
   Genuine code asks containing "write" still route to coding.
3. STT DOUBLING: the terminal recognizer glued a fragment and the
   full sentence into one transcript ("…, what's the current weather
   … coat what's the current weather … coat"), which then misrouted.
   The transcript is collapsed to one clean utterance at the assembly
   point in _listen_for_speech, before it is routed or stored.

No real network is used anywhere in this file.
"""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import core.agent as agent_module
from core.agent import LuminAgent
from core.profile import ProfileService


FAKE_MODELS = ["llama3.2:3b", "llama3.1:8b", "dolphin3", "qwen2.5-coder:7b", "phi4-mini"]

FAKE_CURRENT = {
    "success": True,
    "data": {
        "current": {
            "temperature_2m": 52.0,
            "apparent_temperature": 49.0,
            "weather_code": 0,
            "wind_speed_10m": 8,
            "relative_humidity_2m": 40,
        }
    },
}
FAKE_GEOCODE = {
    "success": True,
    "data": {"latitude": 39.74, "longitude": -104.99, "place": "Denver, CO"},
}


def _fake_weather_tool(tool_name, arguments):
    if tool_name == "geocode_place":
        return dict(FAKE_GEOCODE)
    if tool_name == "get_current_weather":
        return dict(FAKE_CURRENT)
    return {"success": False, "error": True, "message": "nope"}


COMPOUND = "What's the current weather in Denver and should I wear a coat?"
COMPOUND_SPOKEN = "what's the current weather in Denver Colorado and should I wear a coat"
DOUBLED = (
    ", what's the current weather in Denver Colorado and should I wear a coat "
    "what's the current weather in Denver Colorado and should I wear a coat"
)
STORY = "write me a story about the ocean like you're a crackhead from Denver Colorado"
STORY_TEXT = (
    "Down on the riverbank, DeWayne watched the water roll past Denver "
    "like it owed him money, and he laughed his wild laugh and told the "
    "current every one of his secrets."
)


class _AgentCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.agent.ollama_client = MagicMock()
        self.agent._fetch_local_models = lambda *a, **k: list(FAKE_MODELS)
        self.agent.local_models = list(FAKE_MODELS)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    @staticmethod
    def _as_text(result):
        if isinstance(result, str):
            return result
        try:
            return str(result["output"])
        except Exception:
            return str(result)

    def _route(self, task, query):
        with patch.object(self.agent.resource_governor, "is_model_allowed", return_value=(True, "OK")), \
                patch.object(self.agent.resource_governor, "filter_allowed_models", side_effect=lambda c: list(c)):
            _client, model = self.agent._route_hybrid_model(task, query)
        return model


# ----------------------------------------------------------------------
# Bug 1 — weather + coat must never reach web_search
# ----------------------------------------------------------------------
class TestCompoundWeatherCoat(_AgentCase):
    def setUp(self):
        super().setUp()
        # The standalone coat-only form names no place; it takes its
        # place from the user's profile, so state one here.
        ctx_dir = os.path.join(self.temp_dir, "lumin_context")
        os.makedirs(ctx_dir, exist_ok=True)
        with open(os.path.join(ctx_dir, "USER.md"), "w",
                  encoding="utf-8") as f:
            f.write("# USER.md\n\n## Identity\n"
                    "- **Name**: Alex Rivera, 34, Denver, Colorado\n")
        self.agent.profile_service = ProfileService(
            lambda: ctx_dir, name_provider=lambda: "LUMIN")

    def test_compound_is_a_weather_query(self):
        self.assertTrue(self.agent._is_weather_query(COMPOUND))
        self.assertTrue(self.agent._is_weather_query(COMPOUND_SPOKEN))

    def test_compound_is_weather_dependent(self):
        # The coat clause makes it dependent even though it also says
        # the word "weather" — that combination used to fail the check.
        self.assertTrue(self.agent._is_weather_dependent_query(COMPOUND))
        self.assertTrue(self.agent._is_weather_dependent_query(COMPOUND_SPOKEN))

    def test_raw_doubled_transcript_is_still_a_weather_query(self):
        # Defense in depth: even before the STT collapse, the leading
        # comma must not defeat question detection.
        self.assertTrue(self.agent._is_weather_query(DOUBLED))

    def test_compound_place_extraction_stops_at_the_coat_clause(self):
        self.assertEqual(
            self.agent._extract_weather_place(COMPOUND_SPOKEN),
            "Denver Colorado",
        )
        self.assertEqual(self.agent._extract_weather_place(COMPOUND), "Denver")

    def test_compound_answer_has_readings_and_coat_verdict(self):
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=_fake_weather_tool):
            res = self.agent._handle_weather_query(COMPOUND)
        self.assertIn("52", res)               # real temperature
        self.assertIn("49", res)               # real feels-like
        self.assertIn("coat", res.lower())     # the verdict, from feels-like
        self.assertNotIn("ampere", res.lower())

    def test_compound_never_reaches_web_search(self):
        # The grounded-research entry point is where the incident went
        # to web_search; the weather intercept must fire first.
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=_fake_weather_tool), \
                patch.object(self.agent.tool_registry, "execute_tool") as mock_exec:
            res = self.agent._handle_grounded_research_query(COMPOUND, "llama3.1:8b")
        mock_exec.assert_not_called()
        self.assertIn("52", res)
        self.assertIn("coat", res.lower())

    def test_plain_and_standalone_forms_still_work(self):
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=_fake_weather_tool):
            plain = self.agent._handle_weather_query(
                "what is the current weather in Denver Colorado")
            coat_only = self.agent._handle_weather_query(
                "Should I bring a coat to work tonight?")
        self.assertIn("52", plain)
        self.assertIn("52", coat_only)
        self.assertIn("coat", coat_only.lower())

    def test_non_weather_gear_question_still_not_hijacked(self):
        self.assertFalse(self.agent._is_weather_dependent_query(
            "Where can I buy a coat like the one in the movie?"))
        self.assertFalse(self.agent._is_weather_query("the weather is nice today"))


# ----------------------------------------------------------------------
# Bug 2 — creative writing beats the loose coding indicators
# ----------------------------------------------------------------------
class TestStoryNotCoding(_AgentCase):
    def test_incident_story_is_writing(self):
        self.assertEqual(self.agent._classify_query_task(STORY), "writing")

    def test_story_forms_are_writing(self):
        for query in (
            "write me a story about the ocean",
            "write me a story about a dragon like you're a pirate",
            "tell me a story about a fox",
            "write a poem about the moon",
            "Tell me a long story about the ocean.",
        ):
            self.assertEqual(self.agent._classify_query_task(query), "writing", query)

    def test_story_routes_to_dolphin3_not_the_coder(self):
        model = self._route("writing", STORY)
        self.assertEqual(model, "dolphin3")
        self.assertNotEqual(model, "qwen2.5-coder:7b")

    def test_story_is_answered_by_dolphin3_without_refusal(self):
        calls = []

        def fake_generate(prompt, system_instruction, model, **kwargs):
            calls.append(model)
            return STORY_TEXT

        self.agent.ollama_client.generate_content.side_effect = fake_generate
        # Governor neutralized (same pattern as _route): this VM's
        # 6 GB sandbox cap would filter the 8B out of the candidate
        # list — on the user's 32 GB machine dolphin3 is allowed, as the
        # Dec 16 live story test proved.
        with patch.object(self.agent.resource_governor, "is_model_allowed", return_value=(True, "OK")), \
                patch.object(self.agent.resource_governor, "filter_allowed_models", side_effect=lambda c: list(c)):
            result = self._as_text(self.agent.process_query(STORY))
        self.assertIn("DeWayne", result)
        self.assertNotIn("can't assist", result.lower())
        self.assertNotIn("cannot assist", result.lower())
        self.assertTrue(calls, "the model was never called")
        self.assertEqual(calls[0], "dolphin3")
        self.assertNotIn("qwen2.5-coder:7b", calls)

    def test_genuine_code_asks_still_route_to_coding(self):
        for query in (
            "write me a function that sorts a list",
            "write a function that generates a poem",
            "write a python script that tells a story",
            "write a python function to parse a csv file",
        ):
            self.assertEqual(self.agent._classify_query_task(query), "coding", query)

    def test_explicit_creative_still_goes_uncensored(self):
        self.assertEqual(
            self.agent._classify_query_task(
                "Write an explicit erotic story about two adults"),
            "uncensored_writing",
        )


# ----------------------------------------------------------------------
# Bug 3 — STT transcript doubling is collapsed at assembly
# ----------------------------------------------------------------------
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


class TestDoubledUtteranceCollapse(_AgentCase):
    def test_exact_doubled_string_collapses(self):
        self.assertEqual(
            LuminAgent._collapse_doubled_utterance(DOUBLED),
            "what's the current weather in Denver Colorado "
            "and should I wear a coat",
        )

    def test_fragment_plus_full_collapses(self):
        self.assertEqual(
            LuminAgent._collapse_doubled_utterance(
                "what's the current weather what's the current weather "
                "in Denver Colorado and should I wear a coat"),
            "what's the current weather in Denver Colorado "
            "and should I wear a coat",
        )

    def test_single_utterance_passes_through(self):
        single = "what is the current weather in Denver Colorado"
        self.assertEqual(LuminAgent._collapse_doubled_utterance(single), single)

    def test_two_different_sentences_are_not_collapsed(self):
        two = ("I need to buy milk and eggs from the store. "
               "Also remind me to call mom at six tonight.")
        self.assertEqual(LuminAgent._collapse_doubled_utterance(two), two)

    def test_similar_but_different_questions_are_not_collapsed(self):
        two = "what's the weather in Denver what's the weather in Dallas"
        self.assertEqual(LuminAgent._collapse_doubled_utterance(two), two)

    def test_listen_path_returns_the_collapsed_transcript(self):
        self.agent._record_until_silence = lambda: np.full(16000, 1000, dtype=np.int16)
        with patch.object(agent_module, "VOICE_STT_OK", True), \
                patch.object(agent_module, "sr", _FakeSR(DOUBLED), create=True), \
                patch.object(agent_module, "sd", MagicMock(), create=True), \
                patch.object(agent_module, "np", np, create=True):
            heard = self.agent._listen_for_speech()
        self.assertEqual(
            heard,
            "what's the current weather in Denver Colorado "
            "and should I wear a coat",
        )


if __name__ == "__main__":
    unittest.main()
