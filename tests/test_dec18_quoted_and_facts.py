"""Quoted input + deterministic personal facts (Dec 18, 2026).

Alex's live retest of the question-vs-command build, with the
fixture files restored, passed cats and schedule — but the
name/location question still failed twice:

A. He pasted the test question WITH surrounding double quotes —
   "\"What's my name and where do I live?\"" — and every anchored
   deterministic matcher missed it: the personal lane never fired,
   the turn went to the locked cloud path, Gemini timed out/503'd,
   and the local fallback emitted a mangled meta-error narrative
   instead of an answer.
B. On the unquoted retry the lane fired, but the local fallback
   model (llama3.2:3b, Gemini locked but unreachable) produced a
   meta-summary ABOUT the conversation ("It seems like the cloud
   brain is experiencing high demand… I recall that the AI
   confirmed its name as 'Whiskers Danger'…") — repeating an earlier
   hallucinated answer and never using USER.md's stated facts.

Fixes covered here:

- process_query matches every deterministic path (pending
  resolution, persona/rename traps, the personal lane, the
  direct-command canned answers) against a match view: the turn
  with ONE pair of wrapping straight/smart quotes stripped. The
  model-facing turn keeps the user's original text.
- The name/location family of personal questions is answered
  deterministically from USER.md when the file states the facts in
  a recognizable shape ("- **Name**: Alex Rivera, 34, Denver,
  Colorado") — one natural sentence, no model involved. An
  unrecognized shape falls through to the lane unchanged.
- Personal-lane turns carry a short directive in the assembled
  system extension: answer as the assistant, directly, from the
  user context; never narrate the conversation.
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

FAKE_MODELS = ["llama3.1:8b", "dolphin3", "llama3.2:3b"]

FIXTURE_IDENTITY = """# IDENTITY.md — MONTY Personality & Directives

## CRITICAL FILE RANKING RULE (HIGHEST PRIORITY)

You MUST answer with ONLY these exact 6 short bullets and nothing else:

- core/agent.py — Main brain and orchestrator of the entire agent
- core/router.py — Intent classification + model & tool routing
- tools/registry.py — Central control for every tool (browser, files, shell, etc.)
- server.js — WebSocket + HTTP bridge between UI and backend
- src/main.tsx — Main entry point of the 3D visualizer UI
- lumin_context/IDENTITY.md — Personality, hard rules, and output contracts

## Core Identity

"I am Whiskers, your local AI bro — a personal assistant that runs right here on your machine, named after Alex's orange tabby cat."
"""

PLAIN_IDENTITY = "# IDENTITY\n\nYou are a test persona.\n"

FIXTURE_USER = """# USER.md — Who Alex is

## Identity
- **Name**: Alex Rivera, 34, Denver, Colorado
- **Job**: Night shift at Denver General Hospital — Thu–Mon, 12am–8am
- **Cats**: Whiskers (orange tabby), and his twin sons Milo and Luna
"""

NO_NAME_USER = """# USER.md — Who Alex is

## Identity
- **Job**: Night shift at Denver General Hospital — Thu–Mon, 12am–8am
- **Cats**: Whiskers (orange tabby), and his twin sons Milo and Luna
"""

# The shipped default's shape: a one-word placeholder name.
PLACEHOLDER_USER = """# USER.md — User Profile & Preferences
## Identity
- **Name**: User
- **Role**: Software Engineer & Creative Technologist
"""

NAME_ONLY_USER = """# USER.md — Who Alex is

## Identity
- **Name**: Alex Rivera
- **Cats**: Whiskers, Milo, Luna
"""

LOCATION_LINE_USER = """# USER.md — Who Alex is

## Identity
- **Name**: Alex Rivera
- **Location**: Denver, Colorado
- **Cats**: Whiskers, Milo, Luna
"""

EXPECTED_RANKING = (
    "- core/agent.py — Main brain and orchestrator of the entire agent\n"
    "- core/router.py — Intent classification + model & tool routing\n"
    "- tools/registry.py — Central control for every tool (browser, files, shell, etc.)\n"
    "- server.js — WebSocket + HTTP bridge between UI and backend\n"
    "- src/main.tsx — Main entry point of the 3D visualizer UI\n"
    "- lumin_context/IDENTITY.md — Personality, hard rules, and output contracts"
)

COMBINED_ANSWER = "You're Alex Rivera, and you live in Denver, Colorado."


class _StubResult:
    def __init__(self, name):
        self.name = name

    def __str__(self):
        return f"[STUB {self.name}]"


class _AgentCase(unittest.TestCase):
    """A real LuminAgent repointed at a tmp config AND tmp base_dir,
    with the registry's execute_tool replaced by a recorder. USER is
    a class attribute so each case pins its own USER.md shape."""

    IDENTITY = PLAIN_IDENTITY
    USER = FIXTURE_USER

    def setUp(self):
        self._env = patch.dict(os.environ, {"LUMIN_DISABLE_LOCAL_TTS": "1"})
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
        self.agent.assistant_name = "LUMIN"
        self.agent.user_system_prompt = ""
        self.agent.force_model = None
        self.agent.tts_enabled = False
        self.agent.base_dir = self.temp_dir
        self.ctx_dir = os.path.join(self.temp_dir, "lumin_context")
        os.makedirs(self.ctx_dir, exist_ok=True)
        with open(os.path.join(self.ctx_dir, "IDENTITY.md"), "w",
                  encoding="utf-8") as f:
            f.write(self.IDENTITY)
        with open(os.path.join(self.ctx_dir, "USER.md"), "w",
                  encoding="utf-8") as f:
            f.write(self.USER)
        self.tool_calls = []

        def fake_execute(tool_name, *args, **kwargs):
            self.tool_calls.append((tool_name, args))
            return _StubResult(tool_name)

        self.agent.tool_registry.execute_tool = fake_execute

    def _ask(self, text):
        out = io.StringIO()
        with redirect_stdout(out):
            return self.agent.process_query(text)


class _LaneCase(_AgentCase):
    """The lane harness: a stubbed local model that records its
    calls, and a research pipeline that must never be entered."""

    def setUp(self):
        super().setUp()
        self.agent.ollama_client = MagicMock()
        self.agent._fetch_local_models = lambda *a, **k: list(FAKE_MODELS)
        self.agent.local_models = list(FAKE_MODELS)
        self.model_calls = []

        def fake_generate(prompt, system_instruction, model, **kwargs):
            self.model_calls.append(
                (model, system_instruction or "", prompt or ""))
            return "Answer from context."

        self.agent.ollama_client.generate_content.side_effect = fake_generate
        self.research = MagicMock(
            side_effect=AssertionError("research pipeline entered"))
        self.agent._handle_grounded_research_query = self.research

    def _governor_off(self):
        return patch.object(
            self.agent.resource_governor, "is_model_allowed",
            return_value=(True, "OK")), patch.object(
            self.agent.resource_governor, "filter_allowed_models",
            side_effect=lambda c: list(c))

    @staticmethod
    def _as_text(result):
        if isinstance(result, str):
            return result
        try:
            return str(result["output"])
        except Exception:
            return str(result)

    def _run_turn(self, text):
        gov_ok, gov_filter = self._governor_off()
        with gov_ok, gov_filter:
            return self._as_text(self._ask(text))


class TestMatchView(unittest.TestCase):
    """The match view itself: one pair of wrapping quotes, nothing
    more, and never an empty result."""

    def test_straight_double_quotes_stripped(self):
        self.assertEqual(
            LuminAgent._match_view(
                "\"What's my name and where do I live?\""),
            "What's my name and where do I live?")

    def test_smart_quotes_stripped(self):
        self.assertEqual(
            LuminAgent._match_view("“What's my name?”"),
            "What's my name?")

    def test_single_quotes_stripped(self):
        self.assertEqual(
            LuminAgent._match_view("'call yourself Rex'"),
            "call yourself Rex")

    def test_only_one_pair_stripped(self):
        self.assertEqual(
            LuminAgent._match_view('""hello""'), '"hello"')

    def test_unquoted_text_unchanged(self):
        self.assertEqual(
            LuminAgent._match_view("What's my name?"),
            "What's my name?")

    def test_lone_leading_quote_unchanged(self):
        self.assertEqual(
            LuminAgent._match_view("\"What's my name?"),
            "\"What's my name?")

    def test_inner_apostrophes_preserved(self):
        self.assertEqual(
            LuminAgent._match_view("\"What's my cats' names?\""),
            "What's my cats' names?")

    def test_empty_unquoting_falls_back(self):
        self.assertEqual(LuminAgent._match_view('""'), '""')
        self.assertEqual(LuminAgent._match_view(""), "")


class TestQuotedLanes(_LaneCase):
    """FAIL A: the quoted forms hit the same lanes as the bare ones."""

    IDENTITY = FIXTURE_IDENTITY

    def test_quoted_personal_question_uses_lane(self):
        # Dec 18, 2026 (foundation round): the pets family is
        # deterministic now too, so the quoted cats question is
        # answered from the profile in the lane — the lane's
        # guarantees stand (no research, no tools) and no model is
        # consulted at all.
        result = self._run_turn("\"What are my cats' names?\"")
        self.research.assert_not_called()
        self.assertEqual(self.tool_calls, [])
        self.assertEqual(self.model_calls, [])
        self.assertEqual(result, "Your cats are Whiskers, Milo, and Luna.")

    def test_quoted_name_and_home_gets_facts_answer(self):
        result = self._run_turn(
            "\"What's my name and where do I live?\"")
        self.research.assert_not_called()
        self.assertEqual(self.tool_calls, [])
        self.assertEqual(self.model_calls, [])
        self.assertEqual(result, COMBINED_ANSWER)

    def test_smart_quoted_name_and_home_gets_facts_answer(self):
        result = self._run_turn(
            "“What's my name and where do I live?”")
        self.assertEqual(self.model_calls, [])
        self.assertEqual(result, COMBINED_ANSWER)

    def test_quoted_rename_asks(self):
        reply = self._ask("\"call yourself Rex\"")
        self.assertEqual(
            reply, "Want me to go by Rex from now on? "
                   "Say yes and it sticks.")

    def test_quoted_persona_add_asks(self):
        reply = self._ask("\"add to your persona: be funnier\"")
        self.assertEqual(
            reply, "Want me to add this to my persona: 'be funnier'? "
                   "Say yes and it sticks.")

    def test_quoted_six_files_exact_bullets(self):
        reply = self._ask(
            "\"Give me the 6 most important files in this project.\"")
        self.assertEqual(reply, EXPECTED_RANKING)

    def test_quoted_yes_resolves_pending_rename(self):
        # Pinned behavior (Dec 18, 2026): pending resolution matches
        # against the same unquoted view, so a quoted "yes" APPLIES
        # the pending change exactly like a bare yes.
        ask = self._ask("call yourself Rex")
        self.assertEqual(
            ask, "Want me to go by Rex from now on? "
                 "Say yes and it sticks.")
        done = self._ask("\"yes\"")
        self.assertEqual(done, "Done — I'll go by Rex from now on.")
        self.assertEqual(self.agent._assistant_name(), "Rex")


class TestDeterministicPersonalFacts(_LaneCase):
    """FAIL B: the name/location family is answered from USER.md,
    byte-exact, with no model call at all."""

    def test_combined_question_exact_sentence(self):
        result = self._run_turn("What's my name and where do I live?")
        self.assertEqual(result, COMBINED_ANSWER)
        self.assertEqual(self.model_calls, [])
        self.research.assert_not_called()
        self.assertEqual(self.tool_calls, [])

    def test_name_only_question(self):
        result = self._run_turn("What's my name?")
        self.assertEqual(result, "You're Alex Rivera.")
        self.assertEqual(self.model_calls, [])

    def test_home_only_question(self):
        result = self._run_turn("Where do I live?")
        self.assertEqual(result, "You live in Denver, Colorado.")
        self.assertEqual(self.model_calls, [])

    def test_facts_extracted_from_fixture(self):
        self.assertEqual(
            self.agent._user_identity_facts(),
            ("Alex Rivera", "Denver, Colorado"))

    def test_cats_question_is_in_the_facts_family(self):
        # Dec 18, 2026 (foundation round): the profile core answers
        # the standard families — name, location, job, schedule,
        # pets — deterministically from the structured USER profile.
        self.assertEqual(
            self.agent._personal_identity_facts_answer(
                "What are my cats' names?"),
            "Your cats are Whiskers, Milo, and Luna.")

    def test_schedule_question_is_in_the_facts_family(self):
        self.assertEqual(
            self.agent._personal_identity_facts_answer(
                "What's my work schedule?"),
            "Your work schedule is Thu–Mon, 12am–8am.")


class TestPersonalDirective(_LaneCase):
    """The lane's model turns carry the anti-narration directive in
    the assembled system instruction; other turns don't."""

    def test_directive_present_on_personal_turn(self):
        # A personal question OUTSIDE the deterministic families
        # (the cats question is answered from the profile now and
        # never reaches a model).
        self._run_turn("What do you know about me?")
        self.assertTrue(self.model_calls, "model path never ran")
        joined = "\n".join(
            system for _m, system, _p in self.model_calls)
        self.assertIn("[PERSONAL QUESTION]", joined)
        self.assertIn("do NOT narrate", joined)

    def test_directive_absent_on_nonpersonal_turn(self):
        self._run_turn("What do you think about free will?")
        self.assertTrue(self.model_calls, "model path never ran")
        joined = "\n".join(
            system for _m, system, _p in self.model_calls)
        self.assertNotIn("[PERSONAL QUESTION]", joined)


class TestFactsFallthroughNoName(_LaneCase):
    """A USER.md with no Name line: the name/home questions fall
    through to the lane's model path — no canned answer, no crash."""

    USER = NO_NAME_USER

    def test_facts_extraction_finds_nothing(self):
        self.assertIsNone(self.agent._user_identity_facts())
        self.assertIsNone(
            self.agent._personal_identity_facts_answer(
                "What's my name and where do I live?"))

    def test_question_reaches_the_model_lane(self):
        result = self._run_turn("What's my name and where do I live?")
        self.research.assert_not_called()
        self.assertEqual(self.tool_calls, [])
        self.assertTrue(self.model_calls, "model path never ran")
        self.assertEqual(result, "Answer from context.")


class TestFactsFallthroughPlaceholder(_LaneCase):
    """The shipped default's placeholder ("- **Name**: User") is not
    a fact: extraction refuses it and the lane answers as before."""

    USER = PLACEHOLDER_USER

    def test_placeholder_name_is_not_a_fact(self):
        self.assertIsNone(self.agent._user_identity_facts())
        self.assertIsNone(
            self.agent._personal_identity_facts_answer(
                "What's my name?"))

    def test_question_reaches_the_model_lane(self):
        result = self._run_turn("What's my name?")
        self.assertTrue(self.model_calls, "model path never ran")
        self.assertEqual(result, "Answer from context.")


class TestFactsNameOnly(_LaneCase):
    """A Name line with no location segments: name questions are
    answered, home questions fall through to the lane."""

    USER = NAME_ONLY_USER

    def test_combined_question_answers_name_only(self):
        result = self._run_turn("What's my name and where do I live?")
        self.assertEqual(result, "You're Alex Rivera.")
        self.assertEqual(self.model_calls, [])

    def test_home_question_falls_through(self):
        self.assertIsNone(
            self.agent._personal_identity_facts_answer(
                "Where do I live?"))
        result = self._run_turn("Where do I live?")
        self.assertTrue(self.model_calls, "model path never ran")
        self.assertEqual(result, "Answer from context.")


class TestFactsLocationLine(_LaneCase):
    """A separate Location line supplies the home half when the
    Name line carries no trailing segments."""

    USER = LOCATION_LINE_USER

    def test_combined_question_exact_sentence(self):
        result = self._run_turn("What's my name and where do I live?")
        self.assertEqual(result, COMBINED_ANSWER)
        self.assertEqual(self.model_calls, [])


if __name__ == "__main__":
    unittest.main()
