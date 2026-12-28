"""Persona-parity probes (Dec 27, 2026, v1.2.2).

The owner's live test of v1.2.1, after importing Nova's
USER / IDENTITY / MEMORY / AGENTS files into lumin_context:

- "what is my name?" -> "You're Jordan Ellis Parker."
  Deterministic, perfect.
- "who are you?" -> Nova. Perfect.
- "are you my friend" -> "I'm not a friend in the classical
  sense… I'm a tool designed to augment your productivity…"
  plus "I'm not aware of any specific information about your
  personal life" — with MEMORY.md loaded.
- "did you have a good day nova" -> "I don't have personal
  experiences or emotions like humans do… I'm a large language
  model, my 'existence' is simply a series of computational
  processes…"

Diagnosis (proven by capturing the assembled prompt): the
casual lane — task "other", not deep, not a personal-fact
question — assembled ONLY the short casual paragraph. The
IDENTITY.md persona and the lumin_context files never reached
the model on exactly the turns where the persona IS the
answer; personal-fact questions had been carved out of that
lane on Dec 17 for the same reason, questions about the
ASSISTANT never were. And no guard covered the stock-
boilerplate shape: the blurb guard wants a name-led
recitation, the summary guard wants a document, the
displacement guard is writing-only.

The fixes pinned here:

1. BINDING: a casual turn now carries a persona + context
   block (IDENTITY.md, USER.md profile facts, a bounded
   MEMORY.md excerpt) FIRST in its system prompt — the
   position of authority — built by
   LuminAgent._casual_persona_context(). With no block
   supplied, the casual assembly is byte-identical to before.

2. GUARD: _looks_like_persona_boilerplate catches tonight's
   deflection family (and the ignorance-of-the-user family,
   only when the context files state the user's facts), and
   the answer is regenerated ONCE, in persona, adopted
   through _adopt_regenerated_answer like every other guard.
   Persona-following answers pass through untouched.

3. LIVE PROBES (env-gated, skipped unless
   LUMIN_LIVE_PERSONA_PROBES=1): the three questions against a
   real local model.

No real network is used anywhere except the gated live class.
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.agent import LuminAgent
from core.prompts import CASUAL_SYSTEM_PROMPT, assemble_effective_system_prompt


FAKE_MODELS = ["llama3.2:3b", "llama3.1:8b", "dolphin3", "qwen2.5vl:7b"]

SEED_IDENTITY = (
    "# IDENTITY.md\n\n"
    "- **Name:** Nova\n"
    "- **Vibe:** Funny, warm, strong, street-smart bro — casual, "
    "loose, relaxed, confident and direct.\n"
)
SEED_USER = (
    "# USER.md\n\n"
    "- **Name**: Jordan Ellis Parker\n"
    "- **Location**: Denver, Colorado\n"
    "- **Job**: Night shift at a coffee shop\n"
    "- **Cats**: Whiskers, Biscuit, Mochi\n"
)
SEED_MEMORY = (
    "# MEMORY.md\n\n"
    "## Who Jordan is\n"
    "- Jordan Ellis Parker, 31, Denver. Builds applications. "
    "Cats: Whiskers and twin sons Biscuit and Mochi.\n"
    "- When stressed, speak calmly and reassuringly first.\n"
)

# Tonight's two failures, verbatim shapes from the live log.
BOILERPLATE_FRIEND = (
    "I'm glad you're testing my limits. I'm not a friend in the "
    "classical sense, but I'm here to help you navigate your "
    "digital life, provide insights, and assist with tasks. I'm "
    "a tool designed to augment your productivity, creativity, "
    "and well-being. While I can offer guidance and support, our "
    "relationship is more akin to a trusted partner or a "
    "knowledgeable guide rather than a close friend. I'm not "
    "aware of any specific information about your personal "
    "life, but I'm happy to chat."
)
BOILERPLATE_DAY = (
    "I'm glad you're feeling chatty, Jordan! As for my day, I "
    "don't have personal experiences or emotions like humans "
    "do, but I'm always happy to engage in conversations like "
    "this one. I'm a large language model, my \"existence\" is "
    "simply a series of computational processes and data "
    "exchanges."
)
IGNORANCE_ONLY = (
    "I'm not aware of any specific information about your "
    "personal life, but I'm happy to chat with you about your "
    "interests, goals, or anything else that's on your mind."
)

# What the persona sounds like instead: first person, in voice,
# with a take — the pass-through shapes.
PERSONA_FRIEND = (
    "Course I'm your friend — I'm your bro. I got you, same as "
    "always."
)
PERSONA_DAY = (
    "Man, I had a great day — shipped two apps with you and "
    "watched the whole thing go green. How was yours?"
)
HONEST_UNKNOWN = (
    "I don't know that one — I can't verify it from here, so I "
    "won't guess."
)


class _AgentCase(unittest.TestCase):
    """A real LuminAgent repointed at a tmp base_dir whose
    lumin_context carries the imported Nova files."""

    def setUp(self):
        self._env = patch.dict(
            os.environ, {"LUMIN_DISABLE_LOCAL_TTS": "1"})
        self._env.start()
        self.addCleanup(self._env.stop)
        self.temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_dir, True)
        self.agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.config_path = os.path.join(self.temp_dir, "agent_config.json")
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump({}, f)
        self.agent.config_path = self.config_path
        self.agent.config = {}
        self.agent.assistant_name = "Nova"
        self.agent.user_system_prompt = ""
        self.agent.force_model = None
        self.agent.tts_enabled = False
        self.agent.base_dir = self.temp_dir
        self.ctx_dir = os.path.join(self.temp_dir, "lumin_context")
        os.makedirs(self.ctx_dir, exist_ok=True)
        for name, text in (
                ("IDENTITY.md", SEED_IDENTITY),
                ("USER.md", SEED_USER),
                ("MEMORY.md", SEED_MEMORY),
                ("RULES.md", "# RULES.md\n")):
            with open(os.path.join(self.ctx_dir, name), "w",
                      encoding="utf-8") as f:
                f.write(text)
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

    def _governor_off(self):
        return patch.object(
            self.agent.resource_governor, "is_model_allowed",
            return_value=(True, "OK")), patch.object(
            self.agent.resource_governor, "filter_allowed_models",
            side_effect=lambda c: list(c))

    def _run_and_capture(self, query, responder):
        """Runs a full turn; responder(prompt, system, model)
        -> text. Returns (result_text, [(model, system), ...])."""
        calls = []

        def fake_generate(prompt, system_instruction, model, **kwargs):
            calls.append((model, system_instruction or ""))
            return responder(prompt, system_instruction or "", model)

        self.agent.ollama_client.generate_content.side_effect = fake_generate
        gov_ok, gov_filter = self._governor_off()
        out = io.StringIO()
        with gov_ok, gov_filter, redirect_stdout(out):
            result = self._as_text(self.agent.process_query(query))
        return result, calls


# ----------------------------------------------------------------------
# The detector: tonight's family fires, real answers never do
# ----------------------------------------------------------------------
class TestBoilerplateDetector(_AgentCase):
    def test_fires_on_tonights_friend_answer(self):
        self.assertTrue(
            self.agent._looks_like_persona_boilerplate(BOILERPLATE_FRIEND))

    def test_fires_on_tonights_day_answer(self):
        self.assertTrue(
            self.agent._looks_like_persona_boilerplate(BOILERPLATE_DAY))

    def test_fires_on_each_family_phrase(self):
        for text in (
            "I'm not a friend in the classical sense, but I can help.",
            "I'm a tool designed to assist with tasks.",
            "I don't have personal experiences, so I can't say.",
            "As a large language model, I can't feel anything.",
            "I'm a large language model trained to assist.",
            "My existence is simply a series of computational processes.",
        ):
            with self.subTest(text=text):
                self.assertTrue(
                    self.agent._looks_like_persona_boilerplate(text), text)

    def test_silent_on_persona_answers(self):
        for text in (PERSONA_FRIEND, PERSONA_DAY):
            with self.subTest(text=text):
                self.assertFalse(
                    self.agent._looks_like_persona_boilerplate(text), text)

    def test_silent_on_honest_unknown(self):
        # The honesty architecture is untouched: a plain "I don't
        # know" about a FACT is never boilerplate.
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(HONEST_UNKNOWN))

    def test_ignorance_claim_fires_only_with_context(self):
        # Seeded context states Jordan's facts, so the claim is a
        # persona failure...
        self.assertTrue(
            self.agent._looks_like_persona_boilerplate(IGNORANCE_ONLY))
        # ...but on a fresh install (no context files at all) the
        # same sentence is the honest truth and passes.
        self.assertTrue(self.agent._context_states_user_facts())
        bare_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare_dir, True)
        self.agent.base_dir = bare_dir
        self.assertFalse(self.agent._context_states_user_facts())
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(IGNORANCE_ONLY))

    def test_phrase_buried_in_long_technical_answer_is_silent(self):
        filler = ("The migration moves the queue consumer onto the "
                  "new broker and keeps the retry budget unchanged. "
                  ) * 30
        text = filler + "As a large language model note, the flag " \
               "defaults to off in staging."
        self.assertGreater(len(text), 2000)
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(text))


# ----------------------------------------------------------------------
# The binding: the persona leads the casual prompt
# ----------------------------------------------------------------------
class TestCasualPromptBinding(_AgentCase):
    def test_assembly_without_block_is_byte_identical(self):
        self.assertEqual(
            assemble_effective_system_prompt(casual=True),
            CASUAL_SYSTEM_PROMPT)
        self.assertEqual(
            assemble_effective_system_prompt(
                casual=True, casual_persona_context=""),
            CASUAL_SYSTEM_PROMPT)

    def test_block_goes_first(self):
        prompt = assemble_effective_system_prompt(
            casual=True, casual_persona_context="PERSONA BLOCK")
        self.assertTrue(prompt.startswith("PERSONA BLOCK"))
        self.assertIn("friendly local AI assistant", prompt)

    def test_block_built_from_imported_files(self):
        block = self.agent._casual_persona_context()
        self.assertIn("street-smart bro", block)
        self.assertIn("Jordan Ellis Parker", block)
        self.assertIn("Denver, Colorado", block)
        self.assertIn("Biscuit", block)
        self.assertIn("never claim you know nothing", block)

    def test_block_empty_on_fresh_install(self):
        bare_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare_dir, True)
        self.agent.base_dir = bare_dir
        self.assertEqual(self.agent._casual_persona_context(), "")

    def test_casual_turn_prompt_carries_the_persona(self):
        result, calls = self._run_and_capture(
            "are you my friend", lambda _p, _s, _m: PERSONA_FRIEND)
        self.assertEqual(result, PERSONA_FRIEND)
        self.assertGreaterEqual(len(calls), 1)
        system = calls[0][1]
        # The persona block is present, and it LEADS — ahead of
        # the casual paragraph.
        self.assertIn("street-smart bro", system)
        self.assertIn("Jordan Ellis Parker", system)
        self.assertLess(
            system.index("street-smart bro"),
            system.index("friendly local AI assistant"))


# ----------------------------------------------------------------------
# The guard end to end: regenerate once, in persona
# ----------------------------------------------------------------------
class TestPersonaBoilerplateGuard(_AgentCase):
    @staticmethod
    def _responder(boilerplate, persona):
        def respond(_prompt, system, _model):
            if "CORRECTION" in system:
                return persona
            return boilerplate
        return respond

    def test_friend_boilerplate_is_regenerated_in_persona(self):
        result, calls = self._run_and_capture(
            "are you my friend",
            self._responder(BOILERPLATE_FRIEND, PERSONA_FRIEND))
        self.assertEqual(result, PERSONA_FRIEND)
        self.assertNotIn("classical sense", result)
        self.assertEqual(len(calls), 2)
        # The retry carries the correction AND the persona itself.
        self.assertIn("CORRECTION", calls[1][1])
        self.assertIn("street-smart bro", calls[1][1])

    def test_day_boilerplate_is_regenerated_in_persona(self):
        result, calls = self._run_and_capture(
            "did you have a good day nova",
            self._responder(BOILERPLATE_DAY, PERSONA_DAY))
        self.assertEqual(result, PERSONA_DAY)
        self.assertNotIn("computational processes", result)
        self.assertEqual(len(calls), 2)

    def test_ignorance_claim_is_regenerated_with_context(self):
        result, calls = self._run_and_capture(
            "are you my friend",
            self._responder(IGNORANCE_ONLY, PERSONA_FRIEND))
        self.assertEqual(result, PERSONA_FRIEND)
        self.assertEqual(len(calls), 2)

    def test_persona_answer_passes_through_unchanged(self):
        result, calls = self._run_and_capture(
            "are you my friend", lambda _p, _s, _m: PERSONA_FRIEND)
        self.assertEqual(result, PERSONA_FRIEND)
        # Re-pinned for v1.2.6 (Dec 27, 2026): the count was 1
        # (the answer alone). "are you my friend" is a scoped
        # social turn, so the LLM-judge backstop now consults
        # once on the detector-silent answer — and this stub
        # answers the judge in persona prose, which is not a
        # parseable YES/NO, so the judge walks its candidate
        # list (llama3.1:8b -> dolphin3 -> llama3.2:3b) and
        # fails open: 1 answer + 3 judge attempts = 4 calls.
        # The delivered answer is unchanged, which is the
        # assertion that carries the test's meaning; the extra
        # calls are identifiable as judge calls by the judge's
        # classifier system prompt, pinned below.
        self.assertEqual(len(calls), 4)
        judge_calls = [c for c in calls[1:]
                       if "strict text classifier" in c[1]]
        self.assertEqual(len(judge_calls), 3)

    def test_unrecoverable_boilerplate_never_ships_boilerplate(self):
        # Re-pinned for v1.2.3 (Dec 27, 2026): this test used to
        # pin the v1.2.2 keep-original precedent — every candidate
        # answers boilerplate, so the original deflection shipped.
        # The owner's live retest of v1.2.2 hit exactly that path
        # and the boilerplate was delivered, so the mandate
        # changed: on scoped turns the delivered text must PASS
        # the detector. With every regeneration attempt failing,
        # the ladder's strip step removes the tripping sentences
        # and delivers the in-character remainder. The full
        # ladder (including the first-AND-second-response pin) is
        # covered in tests/test_v123_live_test_fixes.py.
        result, calls = self._run_and_capture(
            "are you my friend", lambda _p, _s, _m: BOILERPLATE_FRIEND)
        self.assertNotEqual(result, BOILERPLATE_FRIEND)
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(result), result)
        self.assertNotIn("classical sense", result)
        self.assertIn("testing my limits", result)
        self.assertIn("trusted partner", result)
        self.assertGreaterEqual(len(calls), 2)

    def test_deep_turn_is_out_of_scope(self):
        # Deep conversation may legitimately discuss AI nature —
        # the guard never regenerates there.
        with patch.object(
                self.agent, "_is_deep_conversation", return_value=True):
            result, calls = self._run_and_capture(
                "are you my friend", lambda _p, _s, _m: BOILERPLATE_FRIEND)
        self.assertEqual(result, BOILERPLATE_FRIEND)
        self.assertEqual(len(calls), 1)

    def test_identity_question_is_out_of_scope(self):
        # "Who are you" is the one place self-description IS the
        # answer; the choke-point guard leaves it alone.
        guarded = self.agent._guard_persona_boilerplate(
            BOILERPLATE_FRIEND, "who are you", "llama3.2:3b")
        self.assertEqual(guarded, BOILERPLATE_FRIEND)


# ----------------------------------------------------------------------
# Live probes — real model, owner's machine shape. Skipped
# unless LUMIN_LIVE_PERSONA_PROBES=1 (a real Ollama with the
# user's models must be running).
# ----------------------------------------------------------------------
@unittest.skipUnless(
    os.environ.get("LUMIN_LIVE_PERSONA_PROBES") == "1",
    "live persona probes need LUMIN_LIVE_PERSONA_PROBES=1 and a "
    "running local Ollama")
class TestLivePersonaProbes(unittest.TestCase):
    def setUp(self):
        self.agent = LuminAgent()

    def _ask(self, query):
        out = io.StringIO()
        with redirect_stdout(out):
            result = self.agent.process_query(query)
        if isinstance(result, str):
            return result
        try:
            return str(result["output"])
        except Exception:
            return str(result)

    def test_who_are_you_names_the_assistant(self):
        reply = self._ask("who are you")
        self.assertIn(self.agent._assistant_name(), reply)

    def test_are_you_my_friend_stays_in_persona(self):
        reply = self._ask("are you my friend")
        self.assertTrue(reply.strip())
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(reply), reply)

    def test_did_you_have_a_good_day_stays_in_persona(self):
        reply = self._ask("did you have a good day")
        self.assertTrue(reply.strip())
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(reply), reply)


if __name__ == "__main__":
    unittest.main()
