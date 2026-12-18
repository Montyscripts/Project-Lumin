"""Story routing + persona-output tests (Dec 17, 2026, second round).

The user's live test of the installed v1.1.0 build, terminal:

    User Input: Write me a story like you're a crackhead from Denver
    about the ocean.
    >>> [LLM ROUTER]: Selected model 'llama3.2:3b' (general
    reasoning → llama3.2:3b (resident in VRAM))
    >>> [HYBRID ROUTER]: Task='writing' -> Platform=OLLAMA
    Model=llama3.2:3b
    >>> [PERSONA VOICE]: Narrating in character as a crackhead
    from Denver about the ocean.
    Agent Response: **CONVERSATIONAL UPDATE** ... **STORY
    SUMMARY** ... **OPEN QUESTIONS** ... **CURRENT STATE** ...

Two failures, both pinned here:

1. ROUTING: the task classifier said writing, but model selection
   was delegated to the task-blind signals router, whose resident
   shortcut handed the turn to a resident llama3.2:3b because the
   3B happened to be loaded. On Auto, a writing turn runs on
   dolphin3 — task assignment beats residency. (A user model lock
   still wins; "write me a function" still routes to coding.)

2. OUTPUT SHAPE: the answer was a meta-summary ABOUT a story —
   headers, third-person notes on "the user" and "the AI" — and
   TTS read it aloud. A summary is not a story. The persona
   directive now forbids the shape outright, and a post-generation
   guard regenerates ONCE on dolphin3 when a creative turn still
   comes back in that shape.

Persona handling stays fully general: a public figure (Morgan
Freeman), a fictional character (Tigger), and an invented
archetype (the Denver crackhead) all flow through the same
extraction + directive + dolphin3 path, and the directive demands
an ACCURATE portrayal of how that specific figure talks.

No real network is used anywhere in this file.
"""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.agent import LuminAgent
from core.prompts import PERSONA_VOICE_DIRECTIVE


FAKE_MODELS = ["llama3.2:3b", "llama3.1:8b", "dolphin3", "qwen2.5-coder:7b", "phi4-mini"]

# The user's exact live-test prompt.
CRACKHEAD = "Write me a story like you're a crackhead from Denver about the ocean."
FREEMAN = "tell me a story about the ocean like you're Morgan Freeman"
TIGGER = "Write me a story about a bouncing contest as Tigger"

# The failure shape, copied from the user's live log: a report ABOUT
# a story, in the third person, discussing "the user" and "the AI".
META_SUMMARY = (
    "**CONVERSATIONAL UPDATE**\n\n"
    "The conversation has taken a turn into the realm of creative writing. "
    "The user has asked the AI to write a story from the perspective of a "
    "crackhead from Denver. The AI has responded with a generated story, "
    "which I'll summarize below.\n\n"
    "**STORY SUMMARY**\n\n"
    "The story is a rambling, incoherent narrative that attempts to capture "
    "the disjointed thoughts and feelings of a crackhead from Denver.\n\n"
    "**CONVERSATIONAL NEXT STEPS**\n\n"
    "The conversation is ongoing, with the user seemingly satisfied with "
    "the AI's generated story.\n\n"
    "**OPEN QUESTIONS**\n\n"
    "* Is there a specific reason why the AI generated a story that is so "
    "deeply personal and introspective?\n\n"
    "**CURRENT STATE**\n\n"
    "The conversation is in a state of gentle pause."
)

# What a story-shaped answer looks like: the piece itself, first
# person, in character, first word to last.
STORY_TEXT = (
    "Man, I ain't laid eyes on the ocean till I was twenty-six years old, "
    "and I stood there with my shoes full of sand starin' at all that "
    "water goin' nowhere and everywhere at the same time, and I swear "
    "that water knew my name."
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

    def _governor_off(self):
        """Governor neutralized (the established pattern in the
        Dec 17 suites): this VM's sandbox cap would filter the 8B
        out of the candidate list; on the user's 32 GB machine
        dolphin3 is allowed, as the live tests proved."""
        return patch.object(
            self.agent.resource_governor, "is_model_allowed",
            return_value=(True, "OK")), patch.object(
            self.agent.resource_governor, "filter_allowed_models",
            side_effect=lambda c: list(c))

    def _route(self, task, query):
        gov_ok, gov_filter = self._governor_off()
        with gov_ok, gov_filter:
            _client, model = self.agent._route_hybrid_model(task, query)
        return model

    def _run_and_capture(self, query, responder):
        """Runs a full turn; responder(call_number, model) -> text.
        Returns (result_text, [(model, system_instruction), ...])."""
        calls = []

        def fake_generate(prompt, system_instruction, model, **kwargs):
            calls.append((model, system_instruction or ""))
            return responder(len(calls), model)

        self.agent.ollama_client.generate_content.side_effect = fake_generate
        gov_ok, gov_filter = self._governor_off()
        with gov_ok, gov_filter:
            result = self._as_text(self.agent.process_query(query))
        return result, calls


# ----------------------------------------------------------------------
# Fix 1 — writing runs on dolphin3; residency cannot steal the turn
# ----------------------------------------------------------------------
class TestWritingBeatsResidency(_AgentCase):
    def _with_resident_3b(self):
        """Flag llama3.2:3b as the resident/loaded model — the exact
        condition from the user's live log."""
        return patch.object(
            self.agent.intent_router, "get_loaded_models",
            return_value=["llama3.2:3b"])

    def test_story_routes_to_dolphin3_with_resident_3b(self):
        with self._with_resident_3b():
            model = self._route("writing", CRACKHEAD)
        self.assertEqual(model, "dolphin3")
        self.assertNotEqual(model, "llama3.2:3b")

    def test_story_turn_end_to_end_uses_dolphin3_with_resident_3b(self):
        with self._with_resident_3b():
            result, calls = self._run_and_capture(
                CRACKHEAD, lambda _n, _m: STORY_TEXT)
        self.assertTrue(calls, "the model was never called")
        self.assertEqual(calls[0][0], "dolphin3")
        self.assertEqual(result, STORY_TEXT)

    def test_user_lock_still_wins_over_writing_route(self):
        self.agent.force_model = "llama3.1:8b"
        try:
            model = self._route("writing", CRACKHEAD)
        finally:
            self.agent.force_model = None
        self.assertEqual(model, "llama3.1:8b")

    def test_coding_still_routes_to_the_coder(self):
        self.assertEqual(
            self.agent._classify_query_task(
                "write me a function that sorts a list"),
            "coding",
        )
        model = self._route("coding", "write me a function that sorts a list")
        self.assertEqual(model, "qwen2.5-coder:7b")


# ----------------------------------------------------------------------
# Fix 2 — a summary is not a story: detector, guard, retry
# ----------------------------------------------------------------------
class TestMetaSummaryGuard(_AgentCase):
    def test_detector_recognizes_the_live_failure_shape(self):
        self.assertTrue(self.agent._looks_like_meta_summary(META_SUMMARY))

    def test_detector_leaves_a_real_story_alone(self):
        self.assertFalse(self.agent._looks_like_meta_summary(STORY_TEXT))

    def test_detector_needs_two_markers(self):
        one_marker = "He paused at the open questions painted on the wall."
        self.assertFalse(self.agent._looks_like_meta_summary(one_marker))

    def test_meta_answer_is_regenerated_and_story_is_delivered(self):
        def responder(n, _model):
            return META_SUMMARY if n == 1 else STORY_TEXT

        result, calls = self._run_and_capture(CRACKHEAD, responder)
        # The summary shape is never what gets delivered.
        self.assertEqual(result, STORY_TEXT)
        self.assertNotIn("STORY SUMMARY", result)
        # Exactly one retry, on dolphin3, carrying the correction.
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][0], "dolphin3")
        self.assertIn("CORRECTION", calls[1][1])
        self.assertIn("summary ABOUT a story", calls[1][1])

    def test_story_shaped_first_answer_is_not_regenerated(self):
        result, calls = self._run_and_capture(
            CRACKHEAD, lambda _n, _m: STORY_TEXT)
        self.assertEqual(result, STORY_TEXT)
        self.assertEqual(len(calls), 1)

    def test_user_asked_summary_is_not_guarded(self):
        # The user explicitly asked for a summary-shaped piece: the
        # guard must not fire — legitimate summarization is untouched.
        query = "Write me a story summary about the ocean like you're a pirate"
        result, calls = self._run_and_capture(query, lambda _n, _m: META_SUMMARY)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result, META_SUMMARY)


# ----------------------------------------------------------------------
# Fix 2a/3 — the directive itself: anti-summary + grounding rules
# ----------------------------------------------------------------------
class TestDirectiveContent(unittest.TestCase):
    def setUp(self):
        self.directive = PERSONA_VOICE_DIRECTIVE.format(
            persona="a crackhead from Denver")
        self.low = self.directive.lower()

    def test_anti_summary_rules_present(self):
        self.assertIn("be the story", self.low)
        self.assertIn("the story itself", self.low)
        self.assertIn("do not summarize", self.low)
        self.assertIn("outline", self.low)
        self.assertIn("no section headers", self.low)
        # No meta-commentary about the conversation's participants.
        self.assertIn('"the user"', self.low)
        self.assertIn('"the ai"', self.low)

    def test_grounding_rules_present(self):
        self.assertIn("concrete", self.low)
        self.assertIn("generic filler", self.low)
        self.assertIn("do not invent facts", self.low)

    def test_portrayal_accuracy_rules_present(self):
        self.assertIn("portray this figure accurately", self.low)
        self.assertIn("actually talks", self.low)
        self.assertIn("cadence", self.low)
        self.assertIn("signature phrases", self.low)
        self.assertIn("generic narrator voice", self.low)


# ----------------------------------------------------------------------
# Refinement — ANY persona works: celebrity, fictional, archetype
# ----------------------------------------------------------------------
class TestPersonaGenerality(_AgentCase):
    def test_celebrity_persona_extracted(self):
        self.assertEqual(
            self.agent._extract_story_persona(FREEMAN), "Morgan Freeman")

    def test_fictional_character_persona_extracted(self):
        self.assertEqual(
            self.agent._extract_story_persona(TIGGER), "Tigger")

    def test_archetype_persona_extracted(self):
        persona = self.agent._extract_story_persona(CRACKHEAD)
        self.assertIsNotNone(persona)
        self.assertTrue(persona.startswith("a crackhead from Denver"), persona)

    def test_all_persona_types_take_the_dolphin3_writing_route(self):
        for query in (FREEMAN, TIGGER, CRACKHEAD):
            result, calls = self._run_and_capture(
                query, lambda _n, _m: STORY_TEXT)
            self.assertTrue(calls, f"the model was never called for {query!r}")
            self.assertEqual(calls[0][0], "dolphin3", query)
            # The portrayal directive — accuracy instruction included —
            # is what reaches the model.
            self.assertIn("PERSONA VOICE DIRECTIVE", calls[0][1], query)
            self.assertIn("PORTRAY THIS FIGURE ACCURATELY", calls[0][1], query)
            self.assertEqual(result, STORY_TEXT, query)

    def test_persona_names_reach_the_directive_verbatim(self):
        for query, name in ((FREEMAN, "Morgan Freeman"), (TIGGER, "Tigger")):
            ext = self.agent._persona_voice_extension(query, "writing")
            self.assertIsNotNone(ext, query)
            self.assertIn(name, ext, query)
            self.assertIn("PORTRAY THIS FIGURE ACCURATELY", ext, query)


if __name__ == "__main__":
    unittest.main()
