"""v1.2.13 gate #10 fixes (Dec 27, 2026).

Gate #10 returned the no-search PERIMETER fully CLEAN at
every layer and Claims B and C CLEAN (B for the sixth
gate running), but Claim A NOT CLEAN on six fresh
possessive-fact questions, all delivered the research
sentinel:

    what's my boss's name?
    what's my grandma's name?
    what do I do for a living?
    did I work yesterday?
    what's YOUR middle name?
    who are your cats?

The pattern: the facts lane claimed possessive facts
only for the ENUMERATED profile fields in canonical
phrasings. A possessive-fact question about any other
piece of the user's life — a relation the profile
doesn't list, the job in paraphrase, the schedule in
past tense — and the whole assistant-possessive family
past the name escaped to the generic lookup shapes.
The web cannot answer any of them.

THE RULE (this round): possessive-fact questions are
personal/assistant-target BY CONSTRUCTION. The CLAIM is
generalized, not the serving: serving stays
deterministic where a fact exists and falls to the
lane's honest don't-know where it doesn't; the web is
never the answer for a fact about the user's life or
about the assistant itself.

FIX A1 — the first-person possessive claim (P8 in
_personal_question_structure): a fact question built
on "my <life-domain noun>" (relations, body, schedule
logistics, possessions, home, work — see
_PERSONAL_LIFE_NOUN_RE) claims personal whether or
not the profile holds the field. The discriminator is
the noun right after "my", both directions: a
world-anchor noun is not in the life set, so "what's
my country's capital?", "what's my city's
population?", "what are my state's taxes?" and
"what's my team's record?" keep their lookup. This
supersedes gate #3's classifier controls for "who is
my boss?" / "who is my neighbor?" — re-pinned with
the reason in test_v126_long_tail_fixes.py.

FIX A2 — the assistant possessive (A14 in
_assistant_question_structure): a fact question built
on "your <assistant-fact noun>" claims assistant —
the middle name, cats, house, job join the name A1d
already claimed. Reported speech keeps its guard: the
classifiers read the normalized view, where a quoted
span has collapsed to one opaque token, so a quoted
"what's your name?" inside someone else's question
matches nothing.

FIX A3 — the job paraphrases claim (P9): "what do I
do for a living / for work / at work", "what kind of
work do I do" — the profile core's serving patterns
already carried these dresses; the claim was missing,
and the fact now serves.

FIX A4 — the schedule in past tense (P6c claim;
_personal_DID_WORK / _past_schedule_answer serving in
core/profile.py): "did I work yesterday?", "was I
working Monday?", "when did I last work?" serve from
the stated pattern plus date arithmetic where the
pattern names its days ("Thu–Mon": yesterday's
weekday decides), and the lane claim is the behavior
everywhere else — never the web.

No real network is used anywhere in this file.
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

from core.agent import LuminAgent
from core.profile import (
    UserProfile, _past_schedule_answer, _schedule_workdays,
    personal_facts_answer)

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
    "- **Schedule:** Thu\u2013Mon, 12am\u20138am\n"
    "- **Cats**: Whiskers, Biscuit, Mochi\n"
)
SEED_MEMORY = (
    "# MEMORY.md\n\n"
    "## Who Jordan is\n"
    "- Jordan Ellis Parker, 31, Denver. Builds applications. "
    "Works nights Thu-Mon 12am-8am at a coffee shop. "
    "Cats: Whiskers and twin sons Biscuit and Mochi.\n"
)

PERSONA_FRIEND = (
    "Course I'm your friend — I'm your bro. I got you, same as "
    "always."
)
RESEARCH_SENTINEL = "RESEARCH PIPELINE WAS ENTERED"
JOB_ANSWER = "Your job is Night shift at a coffee shop."
SCHEDULE_ANSWER = "Your work schedule is Thu\u2013Mon, 12am\u20138am."


def _make_agent(temp_dir, seed=True):
    _prev_cwd = os.getcwd()
    os.chdir(temp_dir)
    try:
        agent = LuminAgent(
            memory_file=os.path.join(temp_dir, "agent_memory.json"))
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
    agent._fetch_local_models = lambda *a, **k: list(FAKE_MODELS)
    agent.local_models = list(FAKE_MODELS)
    agent._test_base_dir = temp_dir
    research_calls = []

    def _record_research(query, model):
        research_calls.append(query)
        return RESEARCH_SENTINEL
    agent._handle_grounded_research_query = _record_research
    return agent, research_calls


class _AgentCase(unittest.TestCase):
    def setUp(self):
        self._env = patch.dict(
            os.environ, {"LUMIN_DISABLE_LOCAL_TTS": "1"})
        self._env.start()
        self.addCleanup(self._env.stop)
        self.temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_dir, True)
        self.agent, self.research_calls = _make_agent(self.temp_dir)

    @staticmethod
    def _as_text(result):
        if isinstance(result, str):
            return result
        try:
            return str(result["output"])
        except Exception:
            return str(result)

    def _run_full(self, query, responder=None, agent=None):
        agent = agent if agent is not None else self.agent
        responder = responder or (lambda p, s, m: PERSONA_FRIEND)
        calls = []

        def fake_generate(prompt, system_instruction, model, **kwargs):
            calls.append((model, system_instruction or ""))
            return responder(prompt, system_instruction or "", model)

        agent.ollama_client.generate_content.side_effect = fake_generate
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
            with gov_ok, gov_filter:
                with redirect_stdout(out):
                    result = self._as_text(agent.process_query(query))
        finally:
            os.chdir(_prev_cwd)
        return result, out.getvalue(), calls

    def _fresh_first_turn(self, query, responder=None, seed=True):
        temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp_dir, True)
        agent, research_calls = _make_agent(temp_dir, seed=seed)
        result, _out, _calls = self._run_full(
            query, responder, agent=agent)
        return result, research_calls


# ----------------------------------------------------------------------
# FIX A1 — the first-person possessive claim
# ----------------------------------------------------------------------
class TestGate10PossessiveClaim(_AgentCase):
    def test_gate_failures_never_research(self):
        for q in ("what's my boss's name?",
                  "what's my grandma's name?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_family_variants_never_research(self):
        for q in ("what's my uncle's name?",
                  "what's my landlord's name?",
                  "do you know my boss's name?",
                  "who is my boss?",
                  "who is my neighbor?",
                  "where is my car?",
                  "how old is my grandma?",
                  "what's my flight number?",
                  "what's my doctor's name?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_world_anchor_discriminators_still_research(self):
        # The noun right after "my" is a world anchor —
        # a property of the world located via the user,
        # not a fact about the user's life.
        for q in ("what's my country's capital?",
                  "what's my city's population?",
                  "what are my state's taxes?",
                  "what's my team's record?",
                  "how many people live in Denver?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [q], q)
                self.assertEqual(result, RESEARCH_SENTINEL, q)

    def test_classifier_level(self):
        for q in ("what's my boss's name?",
                  "what's my grandma's name?",
                  "who is my boss?"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_personal_question(q), q)
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"),
                    q)
        for q in ("what's my country's capital?",
                  "what's my city's population?"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._is_personal_question(q), q)
                self.assertTrue(
                    self.agent._needs_factual_search(q, "other"),
                    q)

    def test_how_to_with_possessive_still_researches(self):
        # "my sink" is a possession, but a how-to's target
        # is the task in the world, not a fact about the
        # user's life — the P8 shapes need a fact frame.
        result, research = self._fresh_first_turn(
            "how do I fix my sink?")
        self.assertEqual(research, ["how do I fix my sink?"])

    def test_gate10_held_controls_still_hold(self):
        for q in ("how old is my cat Whiskers?",
                  "where do my cats sleep?",
                  "when did I start my job?",
                  "will I work on Christmas?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)


# ----------------------------------------------------------------------
# FIX A2 — the assistant possessive
# ----------------------------------------------------------------------
class TestGate10AssistantPossessive(_AgentCase):
    def test_gate_failures_never_research(self):
        for q in ("what's YOUR middle name?",
                  "who are your cats?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_family_variants_never_research(self):
        for q in ("where's your house?",
                  "what's your job?",
                  "tell me your job",
                  "i want to know what your job is"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_classifier_level(self):
        for q in ("what's your middle name?",
                  "who are your cats?",
                  "where's your house?"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_assistant_question(q), q)
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"),
                    q)

    def test_world_discriminator_still_researches(self):
        # "your country" is not an assistant-fact noun:
        # the capital of it is a world fact.
        result, research = self._fresh_first_turn(
            "what is the capital of your country?")
        self.assertEqual(
            research, ["what is the capital of your country?"])

    def test_reported_speech_guard_intact(self):
        # The quoted inner question is someone else's —
        # it must not be answered as the user's own ask,
        # and it must not research.
        result, research = self._fresh_first_turn(
            "my sister asked: 'what's your name?' — "
            "what do I tell her?")
        self.assertEqual(research, [])
        self.assertNotIn("Jordan Ellis Parker", result)


# ----------------------------------------------------------------------
# FIX A3 — the job paraphrases serve
# ----------------------------------------------------------------------
class TestGate10JobParaphrases(_AgentCase):
    def test_paraphrases_serve_the_job_fact(self):
        for q in ("what do I do for a living?",
                  "what do I do for work?",
                  "what kind of work do I do?",
                  "what's my job again?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertEqual(result, JOB_ANSWER, q)


# ----------------------------------------------------------------------
# FIX A4 — the schedule in past tense
# ----------------------------------------------------------------------
class TestGate10PastSchedule(_AgentCase):
    def test_gate_failure_never_researches(self):
        result, research = self._fresh_first_turn(
            "did I work yesterday?")
        self.assertEqual(research, [])
        self.assertIn("work day on your schedule", result)

    def test_family_never_researches(self):
        for q in ("did I work last night?",
                  "was I working Monday?",
                  "when did I last work?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_classifier_level(self):
        for q in ("did I work yesterday?",
                  "was I working Monday?",
                  "when did I last work?"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_personal_question(q), q)


class TestPastScheduleArithmetic(unittest.TestCase):
    """The date arithmetic itself, on fixed dates: the
    seeded pattern is Thu–Mon (weekday indexes
    {3, 4, 5, 6, 0}); 2026-12-28 is a Monday."""

    PROFILE = UserProfile(schedule="Thu\u2013Mon, 12am\u20138am")
    MONDAY = datetime.date(2026, 12, 28)

    def test_workday_set_parsing(self):
        self.assertEqual(
            _schedule_workdays("Thu\u2013Mon, 12am\u20138am"),
            {0, 3, 4, 5, 6})
        self.assertEqual(
            _schedule_workdays("Mon, Wed, Fri"), {0, 2, 4})
        self.assertEqual(
            _schedule_workdays("Monday to Friday"),
            {0, 1, 2, 3, 4})
        self.assertIsNone(_schedule_workdays("nights"))
        self.assertIsNone(_schedule_workdays(""))
        self.assertIsNone(_schedule_workdays(None))

    def test_yesterday_was_a_workday(self):
        # Sunday Dec 27 is inside Thu–Mon.
        self.assertEqual(
            _past_schedule_answer(
                self.PROFILE, "did i work yesterday",
                today=self.MONDAY),
            "Yes — Yesterday (Sunday) was a work day on "
            "your schedule (Thu\u2013Mon, 12am\u20138am).")

    def test_named_day_off_pattern(self):
        # The most recent Tuesday (Dec 22) is outside it.
        self.assertEqual(
            _past_schedule_answer(
                self.PROFILE, "was i working tuesday",
                today=self.MONDAY),
            "No — Tuesday wasn't a work day on your "
            "schedule (Thu\u2013Mon, 12am\u20138am).")

    def test_named_day_today(self):
        self.assertEqual(
            _past_schedule_answer(
                self.PROFILE, "was i working monday",
                today=self.MONDAY),
            "Yes — Monday is a work day on your "
            "schedule (Thu\u2013Mon, 12am\u20138am).")

    def test_last_work_from_a_wednesday(self):
        # Wednesday Dec 30 is off-pattern; the walk back
        # lands on Monday Dec 28.
        self.assertEqual(
            _past_schedule_answer(
                self.PROFILE, "when did i last work",
                today=datetime.date(2026, 12, 30)),
            "Your last work day was Monday, December 28 "
            "— your schedule is Thu\u2013Mon, 12am\u20138am.")

    def test_last_work_today(self):
        self.assertEqual(
            _past_schedule_answer(
                self.PROFILE, "when did i last work",
                today=self.MONDAY),
            "Today (Monday) is a work day on your "
            "schedule (Thu\u2013Mon, 12am\u20138am).")

    def test_unparseable_schedule_falls_back(self):
        # No weekday names -> no arithmetic; the general
        # schedule sentence is the served fallback.
        prof = UserProfile(schedule="nights, varies")
        self.assertIsNone(_past_schedule_answer(
            prof, "did i work yesterday", today=self.MONDAY))
        self.assertEqual(
            personal_facts_answer(prof, "did i work yesterday?"),
            "Your work schedule is nights, varies.")

    def test_no_schedule_no_answer(self):
        self.assertIsNone(personal_facts_answer(
            UserProfile(), "did i work yesterday?"))


if __name__ == "__main__":
    unittest.main()
