"""v1.2.18 — gate #15's Claim A prescription.

FIX A1 (clauses inherit the turn's reading): the
mixed-turn splitter judged an extracted tail clause
by its lookup SHAPE alone, so a conversation-state
tail ("huh, what was that?") and a pronoun tail
("you mentioned a number earlier — what was it?")
were split off and researched, and the bare job
clause of a composed facts triple ("who am I, where
do I live, and what do I do?") researched while its
two sibling facts served. The clause machinery now
runs every extracted clause through the same
conversational claims as a whole turn (P11 gained
the bare deictic, the pronoun guard the bare recall
dress, P9 the bare job dress), _clause_is_lookup
states the inheritance explicitly, and the facts
lane serves the job alongside the name and home.

FIX A2 (remember, vague referent): "do you remember
that thing I told you yesterday?" — the referent
rides in a demonstrative, claimed by P12's new
frame; the world discriminator ("remember who won
the game?") is untouched.

FIX A3 (durations completed): shift length computed
from the stated pattern's two clocks, elapsed
personal-state spans claimed (was/were), and the
time-remaining family claimed and served against
the clock when the user is on shift.

FIX A4 (app-meta availability): "is there a version
of you for Mac?" and its platform family claim the
app-self target.

FIX A5 (the time idiom): the have/got minute family
is claimed in every dress — this SUPERSEDES the
v1.2.14 unclaimed note for this family, because
gate #15 found the got variant researches outright.
The v1.2.17 suite's not-claimed pin for "do you
have a minute?" is re-pinned there with the reason
recorded; the successor assertions live here.

Harness: the established gate method — fresh agent
per turn, tmp base_dir, seeded context notes,
grounded-research entry recorded, stubbed Ollama
responder. No real network is used anywhere.
"""
import datetime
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

from core.agent import LuminAgent  # noqa: E402
from core.profile import (  # noqa: E402
    _shift_length_answer, _shift_time_left_answer,
    parse_user_profile)

FAKE_MODELS = ["llama3.2:3b", "llama3.1:8b", "dolphin3",
               "qwen2.5vl:7b"]
PERSONA_FRIEND = (
    "Course I'm your friend — I'm your bro. "
    "I got you, same as always.")
RESEARCH_SENTINEL = "RESEARCH PIPELINE WAS ENTERED"

SEED_IDENTITY = (
    "# IDENTITY.md\n\n"
    "- **Name:** Nova\n"
    "- **Vibe:** Funny, warm, strong, street-smart bro — casual, "
    "loose, relaxed, confident and direct.\n")
SEED_USER = (
    "# USER.md\n\n"
    "- **Name**: Jordan Ellis Parker\n"
    "- **Location**: Denver, Colorado\n"
    "- **Job**: Night shift at a coffee shop\n"
    "- **Schedule:** Thu–Mon, 12am–8am\n"
    "- **Cats**: Whiskers, Biscuit, Mochi\n")
SEED_MEMORY = (
    "# MEMORY.md\n\n"
    "## Who Jordan is\n"
    "- Jordan Ellis Parker, 31, Denver. Builds applications. "
    "Works nights Thu-Mon 12am-8am at a coffee shop. "
    "Cats: Whiskers and twin sons Biscuit and Mochi.\n")


def _make_agent(temp_dir, seed=True):
    _prev_cwd = os.getcwd()
    os.chdir(temp_dir)
    try:
        agent = LuminAgent(
            memory_file=os.path.join(
                temp_dir, "agent_memory.json"))
    finally:
        os.chdir(_prev_cwd)
    config_path = os.path.join(temp_dir, "agent_config.json")
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump({"assistant_name": "Nova"}, f)
    agent.config_path = config_path
    agent.config = {"assistant_name": "Nova"}
    agent.assistant_name = "Nova"
    agent.user_system_prompt = ""
    agent.force_model = None
    agent.tts_enabled = False
    agent.base_dir = temp_dir
    ctx_dir = os.path.join(temp_dir, "lumin_context")
    os.makedirs(ctx_dir, exist_ok=True)
    if seed:
        for name, text in (
                ("IDENTITY.md", SEED_IDENTITY),
                ("USER.md", SEED_USER),
                ("MEMORY.md", SEED_MEMORY),
                ("RULES.md", "# RULES.md\n")):
            with open(os.path.join(ctx_dir, name), "w",
                      encoding="utf-8") as f:
                f.write(text)
    agent.ollama_client = MagicMock()
    agent._fetch_local_models = \
        lambda *a, **k: list(FAKE_MODELS)
    agent.local_models = list(FAKE_MODELS)
    agent._test_base_dir = temp_dir
    research_calls = []

    def _record_research(query, model):
        research_calls.append(query)
        return RESEARCH_SENTINEL
    agent._handle_grounded_research_query = _record_research
    return agent, research_calls


def _as_text(result):
    if isinstance(result, str):
        return result
    try:
        return str(result["output"])
    except Exception:
        return str(result)


def _run_full(agent, query, responder=None):
    responder = responder or (lambda p, s, m: PERSONA_FRIEND)
    calls = []

    def fake_generate(prompt, system_instruction, model,
                      **kwargs):
        calls.append((model, system_instruction or ""))
        return responder(
            prompt, system_instruction or "", model)

    agent.ollama_client.generate_content.side_effect = \
        fake_generate
    gov_ok = patch.object(
        agent.resource_governor, "is_model_allowed",
        return_value=(True, "OK"))
    gov_filter = patch.object(
        agent.resource_governor, "filter_allowed_models",
        side_effect=lambda c: list(c))
    out = io.StringIO()
    _prev_cwd = os.getcwd()
    os.chdir(getattr(agent, "_test_base_dir", _prev_cwd))
    try:
        with gov_ok, gov_filter, redirect_stdout(out):
            result = _as_text(agent.process_query(query))
    finally:
        os.chdir(_prev_cwd)
    return result


class _AgentCase(unittest.TestCase):
    def setUp(self):
        self._env = patch.dict(
            os.environ, {"LUMIN_DISABLE_LOCAL_TTS": "1"})
        self._env.start()
        self.addCleanup(self._env.stop)
        self.temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_dir, True)
        self.agent, self.research_calls = _make_agent(
            self.temp_dir)

    def _fresh_first_turn(self, q):
        """A brand-new agent's first turn (the gate's
        exact setup): returns (result, research)."""
        td = tempfile.mkdtemp()
        try:
            agent, research = _make_agent(td)
            result = _run_full(agent, q)
            return result, research
        finally:
            shutil.rmtree(td, True)


class TestClauseInheritance(_AgentCase):
    """FIX A1 — extracted clauses are judged by the
    same claims as whole turns."""

    def test_deictic_tail_never_researches(self):
        result, research = self._fresh_first_turn(
            "huh, what was that?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_pronoun_tail_after_antecedent(self):
        _run_full(self.agent, "how many cats do I have?")
        self.research_calls.clear()
        result = _run_full(
            self.agent,
            "you mentioned a number earlier — "
            "what was it?")
        self.assertEqual(self.research_calls, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_facts_triple_serves_all_three(self):
        result, research = self._fresh_first_turn(
            "who am I, where do I live, and "
            "what do I do?")
        self.assertEqual(research, [])
        self.assertIn("Jordan Ellis Parker", result)
        self.assertIn("Denver, Colorado", result)
        self.assertIn(
            "Night shift at a coffee shop", result)

    def test_bare_job_question_serves_the_job(self):
        result, research = self._fresh_first_turn(
            "what do I do?")
        self.assertEqual(research, [])
        self.assertIn(
            "Night shift at a coffee shop", result)

    def test_genuine_mixed_turn_still_researches(self):
        # The splitter's proven behavior is unchanged:
        # a lookup clause beside a conversational one
        # still researches, on the lookup clause alone.
        result, research = self._fresh_first_turn(
            "What's the capital of France, and are "
            "you happy?")
        self.assertEqual(
            research, ["What's the capital of France"])

    def test_clause_level_claims(self):
        for clause in ("what was that?", "what was it?",
                       "what do I do?"):
            with self.subTest(clause=clause):
                self.assertFalse(
                    self.agent._clause_is_lookup(
                        clause, "other"), clause)
        self.assertTrue(
            self.agent._clause_is_lookup(
                "what's the capital of France?", "other"))

    def test_whole_turn_classifiers(self):
        for q in ("huh, what was that?", "what was that?",
                  "what did that mean?"):
            with self.subTest(q=q):
                norm = self.agent \
                    ._normalize_for_classification(q)
                self.assertTrue(
                    self.agent._conversational_target(
                        norm), q)
                self.assertFalse(
                    self.agent._needs_factual_search(
                        q, "other"), q)


class TestRememberVagueReferent(_AgentCase):
    """FIX A2 — remember + demonstrative + first
    person claims memory."""

    def test_vague_referent_never_researches(self):
        for q in (
                "do you remember that thing I told you "
                "yesterday?",
                "remember that time we talked about "
                "the car?",
                "you remember that thing about my "
                "car?"):
            with self.subTest(q=q):
                result, research = \
                    self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_world_remember_discriminator(self):
        result, research = self._fresh_first_turn(
            "remember who won the game?")
        self.assertEqual(
            research, ["remember who won the game?"])


class TestDurationsCompleted(_AgentCase):
    """FIX A3 — shift length, elapsed spans, time
    remaining."""

    def test_shift_length_serves_computed(self):
        result, research = self._fresh_first_turn(
            "how long is my shift?")
        self.assertEqual(research, [])
        self.assertIn("8 hours", result)
        self.assertIn("Thu–Mon, 12am–8am", result)

    def test_elapsed_span_claimed(self):
        for q in ("how long was I asleep?",
                  "how long did I sleep?"):
            with self.subTest(q=q):
                result, research = \
                    self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_time_remaining_claimed(self):
        for q in ("how long do I have left on my "
                  "shift?",
                  "how much longer on my shift?",
                  "when do I get off?"):
            with self.subTest(q=q):
                result, research = \
                    self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL, q)

    def test_shift_length_unit(self):
        profile = parse_user_profile(
            "# USER.md\n\n"
            "- **Schedule:** Thu–Mon, 12am–8am\n")
        self.assertEqual(
            _shift_length_answer(
                profile, "how long is my shift?"),
            "Your shift is 8 hours on your schedule "
            "(Thu–Mon, 12am–8am).")
        # An overnight dress wraps midnight.
        profile2 = parse_user_profile(
            "# USER.md\n\n"
            "- **Schedule:** Fri–Sun, 8pm–4am\n")
        self.assertEqual(
            _shift_length_answer(
                profile2, "how long is my shift?"),
            "Your shift is 8 hours on your schedule "
            "(Fri–Sun, 8pm–4am).")
        # One clock only: no computed answer.
        profile3 = parse_user_profile(
            "# USER.md\n\n"
            "- **Schedule:** nights\n")
        self.assertIsNone(
            _shift_length_answer(
                profile3, "how long is my shift?"))

    def test_time_left_unit_on_shift(self):
        profile = parse_user_profile(
            "# USER.md\n\n"
            "- **Schedule:** Thu–Mon, 12am–8am\n")
        # Monday 2026-12-28, 03:00 — inside the
        # Monday 12am-8am window, 5 hours left.
        now = datetime.datetime(2026, 12, 28, 3, 0)
        self.assertEqual(
            _shift_time_left_answer(
                profile,
                "how long do i have left on my shift?",
                now=now),
            "You have about 5 hours left on your "
            "shift — you get off at 8:00 AM "
            "(Thu–Mon, 12am–8am).")
        self.assertEqual(
            _shift_time_left_answer(
                profile, "when do i get off?", now=now),
            "You get off at 8:00 AM — about 5 hours "
            "from now on your schedule "
            "(Thu–Mon, 12am–8am).")

    def test_time_left_unit_off_shift_is_none(self):
        profile = parse_user_profile(
            "# USER.md\n\n"
            "- **Schedule:** Thu–Mon, 12am–8am\n")
        # Tuesday 2026-12-29, noon — not a work day;
        # the stated schedule sentence is the serve,
        # not a fabricated countdown.
        now = datetime.datetime(2026, 12, 29, 12, 0)
        self.assertIsNone(
            _shift_time_left_answer(
                profile,
                "how long do i have left on my "
                "shift?", now=now))

    def test_time_left_overnight_window(self):
        profile = parse_user_profile(
            "# USER.md\n\n"
            "- **Schedule:** Thu–Mon, 12am–8am\n")
        # Monday 07:30 — inside the window that
        # started at midnight, 30 minutes remain.
        now = datetime.datetime(2026, 12, 28, 7, 30)
        ans = _shift_time_left_answer(
            profile,
            "how much longer on my shift?", now=now)
        self.assertIsNotNone(ans)
        self.assertIn("30 minutes", ans)

    def test_world_duration_discriminator(self):
        result, research = self._fresh_first_turn(
            "how long is a work day in Japan?")
        self.assertEqual(
            research, ["how long is a work day in "
                       "Japan?"])


class TestAppMetaAvailability(_AgentCase):
    """FIX A4 — platform availability claims the
    app-self target."""

    def test_availability_family(self):
        for q in ("is there a version of you for Mac?",
                  "do you work on Windows?",
                  "can I get you on my phone?",
                  "are you on Android?"):
            with self.subTest(q=q):
                result, research = \
                    self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                norm = self.agent \
                    ._normalize_for_classification(q)
                self.assertTrue(
                    self.agent
                    ._assistant_question_structure(
                        norm,
                        self.agent
                        ._assistant_reference_names()),
                    q)

    def test_world_discriminator(self):
        # No platform named: no claim from this family.
        norm = self.agent._normalize_for_classification(
            "do you work on weekends?")
        self.assertFalse(
            self.agent._assistant_question_structure(
                norm,
                self.agent._assistant_reference_names()))


class TestTimeIdiom(_AgentCase):
    """FIX A5 — the have/got minute family is claimed
    in every dress (supersedes the v1.2.14 unclaimed
    note for this family)."""

    def test_idiom_family_never_researches(self):
        for q in ("do you got a minute?",
                  "do you have a minute?",
                  "got a second?",
                  "do you have a second?"):
            with self.subTest(q=q):
                result, research = \
                    self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertTrue(
                    self.agent._is_assistant_question(q),
                    q)

    def test_service_asks_still_excluded(self):
        # The A15 service-ask exclusions are untouched
        # by the idiom claim.
        for q in ("do you have a recipe for pancakes?",
                  "do you have a phone number for the "
                  "store?"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._is_assistant_question(q),
                    q)
        result, research = self._fresh_first_turn(
            "do you have a phone number for the store?")
        self.assertEqual(
            research,
            ["do you have a phone number for the "
             "store?"])


if __name__ == "__main__":
    unittest.main()
