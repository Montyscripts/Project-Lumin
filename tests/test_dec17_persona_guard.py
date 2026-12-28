"""Persona guard tests (Dec 17, 2026, third round).

The user's live retest of the story-routing build:

- Denver crackhead: PASS — first person, in voice, real story.
- Morgan Freeman: PASS — cosmic measured narration. Third
  person, but that IS Freeman's narrator persona, and the text
  never refers to Freeman himself.
- Tigger: PARTIAL — a real story, but told by a generic
  storybook narrator ABOUT Pooh ("there lived a certain bear
  of very little brain…"), with Tigger reduced to a side
  character referred to in the third person throughout. The
  persona appeared IN the story instead of TELLING it.

Two fixes pinned here:

1. DIRECTIVE: PERSONA_VOICE_DIRECTIVE point 8 — the embodiment
   rule. The persona holds the mic; the story is never handed
   to an unnamed outside narrator who describes the persona.
   A narrator persona (Freeman) is the carve-out: their own
   narration voice IS the embodiment.

2. GUARD: a post-generation persona guard beside the
   meta-summary guard. When a persona was extracted and the
   answer displaced that persona — third-person name references
   while the persona's first-person voice is absent from the
   opening — regenerate ONCE on dolphin3 with a "You ARE
   <persona>" correction. The two story guards share ONE
   regeneration budget per turn. The detector is conservative:
   Freeman-shaped narration (never names Freeman) and
   Denver-shaped first-person answers can never trip it.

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

CRACKHEAD = "Write me a story like you're a crackhead from Denver about the ocean."
FREEMAN = "tell me a story about the ocean like you're Morgan Freeman"
TIGGER = "Write me a story as Tigger about the ocean."
NO_PERSONA = "Write me a story about the ocean."
DEEP = ("Do you think free will is actually real, or is everything "
        "we do already determined?")
CASUAL = "hey, what's up? how's your day going?"

# The Tigger failure shape, modeled on the user's live output: a
# storybook narrator tells a tale ABOUT Pooh; Tigger is a side
# character, named in the third person again and again, and the
# opening carries no first-person voice at all.
TIGGER_DISPLACED = (
    "In a Hundred Acre Wood not so far away, there lived a certain bear "
    "of very little brain named Winnie the Pooh. He was a honey-loving, "
    "lovable, and bumbling bear who often found himself in the most "
    "peculiar of situations. But on this particular day, Pooh found "
    "himself drawn to the edge of the forest, where the trees gave way "
    "to a vast expanse of blue that stretched out as far as the eye "
    "could see. \"Ooh, Pooh!\" exclaimed Pooh, his eyes wide with "
    "wonder. \"What is this big blue thingy?\" His friend Tigger "
    "bounced over to join him at the edge of the forest. \"That, my "
    "dear Pooh, is the ocean!\" Tigger exclaimed with his usual "
    "enthusiasm. Tigger bounced up and down excitedly. \"Oh, it's "
    "bigger than that, Pooh! It's so big that you could swim in it!\" "
    "And so Pooh and Tigger spent the day exploring the wonders of "
    "the deep blue sea, and Tigger bounced all the way home."
)

# What the retry must look like: Tigger himself narrating, first
# person, bouncing voice, first word to last.
TIGGER_STORY = (
    "Hullo! It's ME — Tigger! — and if there's one thing Tiggers do "
    "best, it's BOUNCING, so naturally I bounced myself clean out of "
    "the Hundred Acre Wood and plumb into the biggest puddle I ever "
    "did see! Only it wasn't a puddle at all — it was the ocean, and "
    "it went bounce-bounce-bouncing right back at me with every wave! "
    "I rode one of those waves clear up onto the sand and laughed "
    "till my stripes wiggled. Tiggers love the ocean, 'cause the "
    "whole thing bounces forever and ever — and so do I!"
)

# The Freeman pass shape, from the user's live log: pure cosmic
# narration in his style. It never names Freeman — there is no
# third-person persona reference to displace.
FREEMAN_SHAPED = (
    "In the vast expanse of time, before the dawn of civilizations, "
    "when the Earth was still young and mysterious, there was the "
    "ocean. A boundless, shimmering tapestry of blues and greens, it "
    "whispered secrets of creation and held the stories of countless "
    "creatures within its depths. It was a place of wonder, a realm "
    "where life first took root and blossomed into an infinite array "
    "of forms. As the Earth spun on its axis, the ocean remained, a "
    "constant presence that witnessed the rise and fall of empires, "
    "the birth and death of stars."
)

# The Denver pass shape (same text as the story-routing suite):
# the persona telling it himself, first person throughout.
DENVER_STORY = (
    "Man, I ain't laid eyes on the ocean till I was twenty-six years old, "
    "and I stood there with my shoes full of sand starin' at all that "
    "water goin' nowhere and everywhere at the same time, and I swear "
    "that water knew my name."
)

# A plain third-person narrator story with NO persona requested:
# displaced-looking, but nobody was supposed to hold the mic.
NARRATOR_STORY = (
    "There lived an old fisherman in a village by the sea, and every "
    "morning he rowed out beyond the breakers to check his nets. The "
    "ocean had fed his family for fifty years, and he spoke to it the "
    "way other men spoke to an old friend."
)

# Both failure shapes at once, for the shared-budget test: a
# meta-summary document (headers, notes on "the user" and "the
# AI") that ALSO displaces Tigger — third-person name references
# throughout, no first-person voice.
META_TIGGER = (
    "**CONVERSATIONAL UPDATE**\n\n"
    "The user has asked the AI to write a story as Tigger. The AI has "
    "responded with a story about Tigger.\n\n"
    "**STORY SUMMARY**\n\n"
    "In the story, Tigger bounces to the ocean. Tigger meets Pooh, "
    "and Tigger declares the ocean wonderful. The tale follows Tigger "
    "through a long day of bouncing on the waves.\n\n"
    "**OPEN QUESTIONS**\n\n"
    "* Why did the AI choose this framing for Tigger?\n\n"
    "**CURRENT STATE**\n\n"
    "The conversation is in a state of gentle pause."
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
# Fix 1 — the directive's embodiment rule
# ----------------------------------------------------------------------
class TestEmbodimentDirective(unittest.TestCase):
    def setUp(self):
        self.directive = PERSONA_VOICE_DIRECTIVE.format(persona="Tigger")
        self.low = self.directive.lower()

    def test_embodiment_rule_present(self):
        self.assertIn("you are the one talking", self.low)
        self.assertIn("never the one being talked about", self.low)
        self.assertIn("holds the mic", self.low)
        self.assertIn("outside narrator", self.low)
        # The storybook framing is called out by name.
        self.assertIn("there lived", self.low)

    def test_narrator_persona_carve_out_present(self):
        # Freeman's case must keep working: a persona famous as a
        # narrator embodies the piece THROUGH their narration.
        self.assertIn("famous as a narrator", self.low)
        self.assertIn("their own narration", self.low)


# ----------------------------------------------------------------------
# Fix 2 — the detector: conservative, clear cases only
# ----------------------------------------------------------------------
class TestPersonaDisplacementDetector(_AgentCase):
    def test_name_key_derivation(self):
        key = self.agent._persona_name_key
        self.assertEqual(key("Tigger"), "tigger")
        self.assertEqual(key("Morgan Freeman"), "morgan")
        self.assertEqual(key("a crackhead from Denver"), "crackhead")
        self.assertEqual(key("Santa Claus"), "santa")
        self.assertEqual(key(""), "")

    def test_detector_fires_on_the_tigger_shape(self):
        self.assertTrue(self.agent._looks_like_persona_displaced(
            TIGGER_DISPLACED, "Tigger"))

    def test_detector_silent_on_the_freeman_shape(self):
        # Pure narration that never names Freeman: nothing to
        # displace, however third-person it reads.
        self.assertFalse(self.agent._looks_like_persona_displaced(
            FREEMAN_SHAPED, "Morgan Freeman"))

    def test_detector_silent_on_the_denver_shape(self):
        # First person from the first line: the persona IS the
        # one talking.
        self.assertFalse(self.agent._looks_like_persona_displaced(
            DENVER_STORY, "a crackhead from Denver"))

    def test_detector_silent_on_first_person_tigger(self):
        self.assertFalse(self.agent._looks_like_persona_displaced(
            TIGGER_STORY, "Tigger"))

    def test_detector_needs_a_persona(self):
        self.assertFalse(self.agent._looks_like_persona_displaced(
            TIGGER_DISPLACED, None))
        self.assertFalse(self.agent._looks_like_persona_displaced(
            TIGGER_DISPLACED, ""))
        self.assertFalse(self.agent._looks_like_persona_displaced(
            "", "Tigger"))


# ----------------------------------------------------------------------
# Fix 2 — the guard end to end: one retry, on dolphin3
# ----------------------------------------------------------------------
class TestPersonaGuard(_AgentCase):
    def test_displaced_answer_is_regenerated_and_story_is_delivered(self):
        def responder(n, _model):
            return TIGGER_DISPLACED if n == 1 else TIGGER_STORY

        result, calls = self._run_and_capture(TIGGER, responder)
        # The displaced tale is never what gets delivered.
        self.assertEqual(result, TIGGER_STORY)
        self.assertNotIn("there lived a certain bear", result)
        # Exactly one retry, on dolphin3, carrying the correction.
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][0], "dolphin3")
        self.assertIn("CORRECTION", calls[1][1])
        self.assertIn("You ARE Tigger", calls[1][1])

    def test_freeman_shaped_answer_is_not_regenerated(self):
        result, calls = self._run_and_capture(
            FREEMAN, lambda _n, _m: FREEMAN_SHAPED)
        self.assertEqual(result, FREEMAN_SHAPED)
        self.assertEqual(len(calls), 1)

    def test_denver_shaped_answer_is_not_regenerated(self):
        result, calls = self._run_and_capture(
            CRACKHEAD, lambda _n, _m: DENVER_STORY)
        self.assertEqual(result, DENVER_STORY)
        self.assertEqual(len(calls), 1)

    def test_non_persona_writing_turn_is_not_guarded(self):
        # No persona was requested, so a third-person narrator is
        # a legitimate answer — the guard stays out of it.
        result, calls = self._run_and_capture(
            NO_PERSONA, lambda _n, _m: NARRATOR_STORY)
        self.assertEqual(result, NARRATOR_STORY)
        self.assertEqual(len(calls), 1)

    def test_story_guards_share_one_regeneration_budget(self):
        # The first answer is BOTH failure shapes at once: a
        # meta-summary that also displaces Tigger. The
        # meta-summary guard spends the turn's one regeneration;
        # its retry comes back displaced-shaped — and the persona
        # guard must NOT spend a second regeneration on it.
        def responder(n, _model):
            if n == 1:
                return META_TIGGER
            if n == 2:
                return TIGGER_DISPLACED
            return TIGGER_STORY

        result, calls = self._run_and_capture(TIGGER, responder)
        self.assertEqual(len(calls), 2)
        self.assertIn("CORRECTION", calls[1][1])
        # The one retry is delivered as-is, never re-guarded.
        self.assertEqual(result, TIGGER_DISPLACED)


# ----------------------------------------------------------------------
# Scoping — persona story turns ONLY, never a dolphin3 default
# ----------------------------------------------------------------------
class TestScoping(_AgentCase):
    """The user's constraint, pinned: the embodiment directive and
    the persona guard exist only where a persona was actually
    extracted from a story request. Everywhere else — plain
    stories, deep conversation, casual chat — both mechanisms
    are absent, not merely inactive."""

    def test_no_persona_writing_turn_gets_no_directive(self):
        # A story turn with no persona: the model is never shown
        # the persona directive. (The guard side of this turn is
        # pinned in TestPersonaGuard above; the unit-level
        # directive pin lives in test_dec17_persona_voice.py.)
        result, calls = self._run_and_capture(
            NO_PERSONA, lambda _n, _m: NARRATOR_STORY)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("PERSONA VOICE DIRECTIVE", calls[0][1])
        self.assertEqual(result, NARRATOR_STORY)

    def test_deep_conversation_is_untouched(self):
        # A deep-conversation turn runs on the thinking partner
        # (llama3.1:8b since the Dec 27, 2026 audit-M2 reorder —
        # dolphin3 leads writing/persona, not deep) — yet neither
        # persona mechanism engages: no persona was requested, the
        # task is not a writing task, and even a displaced-SHAPED
        # answer (a name in the third person throughout) is
        # delivered exactly as generated.
        result, calls = self._run_and_capture(
            DEEP, lambda _n, _m: TIGGER_DISPLACED)
        self.assertEqual(calls[0][0], "llama3.1:8b")
        self.assertEqual(len(calls), 1)
        self.assertNotIn("PERSONA VOICE DIRECTIVE", calls[0][1])
        self.assertEqual(result, TIGGER_DISPLACED)

    def test_casual_chat_is_untouched(self):
        result, calls = self._run_and_capture(
            CASUAL, lambda _n, _m: TIGGER_DISPLACED)
        # Re-pinned for v1.2.6 (Dec 27, 2026): the count was 1.
        # CASUAL ("how's your day going?") is a scoped social
        # turn under the v1.2.6 rules, so the persona guard's
        # LLM-judge backstop consults once on the
        # detector-silent answer; this stub answers the judge
        # with the story text (not a parseable YES/NO), so the
        # judge walks its three candidates and fails open —
        # 1 answer + 3 judge attempts = 4 calls, and the
        # answer still ships untouched, which is what this
        # test exists to prove: neither the story-displacement
        # guard nor the persona directive engages on casual
        # chat, and the judge never blocks or alters it.
        self.assertEqual(len(calls), 4)
        self.assertNotIn("PERSONA VOICE DIRECTIVE", calls[0][1])
        self.assertEqual(result, TIGGER_DISPLACED)

    def test_persona_query_off_the_writing_path_is_untouched(self):
        # Even a persona-shaped query engages neither mechanism
        # when the turn is not classified as a writing turn: the
        # task gate closes before extraction is ever consulted.
        with patch.object(self.agent, "_classify_query_task",
                          return_value="other"):
            result, calls = self._run_and_capture(
                TIGGER, lambda _n, _m: TIGGER_DISPLACED)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("PERSONA VOICE DIRECTIVE", calls[0][1])
        self.assertEqual(result, TIGGER_DISPLACED)


if __name__ == "__main__":
    unittest.main()
