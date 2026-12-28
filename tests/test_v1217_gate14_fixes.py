"""v1.2.17 gate #14 fixes (Dec 28, 2026).

Gate #14 returned Claims B and C CLEAN (B for the
tenth gate running) and the no-search perimeter
holding, but Claim A NOT CLEAN on thirteen fresh
turns in four clusters — every one a TARGET no
family had claimed, or a frame that stopped one
word short:

    can you repeat that?
    what did you just say?
    did I already ask you that?
    what were we talking about?
    do you remember what I do for work?
    how long have I lived in Denver?
    how long until my next shift?
    how long have we known each other?
    do you have a boss?

FIX A1 — the conversation-state family (P11 in
_personal_question_structure): the family table
had the user, the assistant, and the relationship,
but not the CONVERSATION itself. Questions whose
referent is this dialogue — repeat requests,
just-said forms, already-asked forms, topic
forms, the recap — claim conversational in any
wording. The sayer is the discriminator: every
frame keys on a first- or second-person
participant of this conversation, so a third
party's speech ("what did the president just
say?", "what did Drew say?") is not claimed by
this family and keeps its own routing.

FIX A2 — the remember frame's embedded clauses
(P12): "do you remember my cats?" was claimed
through the possessive inside it, but "do you
remember what I do for work?" carries its fact in
an embedded statement-order clause with no
possessive to hear. The remember frame now reads
the clause the way P2/P4 already did — the wh-
word followed by the first person, or the user's
possessive in statement order. A world fact in
the same dress ("do you remember when the war
ended?", "do you remember the Alamo?") names no
first-person clause and keeps its lookup.

FIX A3 — durations of the user's life and of the
relationship (P13 + the forward schedule read in
core/profile.py): "how long have I worked at my
job?" held only because a possessive frame heard
"my job" inside it; the duration frame itself
claimed nothing, so the place-anchored, pair-
anchored, and next-shift forms all web-searched.
The claim is now the SUBJECT — a duration of the
first person or of the pair is a span of the
user's life or of the relationship in every
dress — and "how long until my next shift?" is
additionally SERVED: the facts lane reads the
stated weekly pattern forward (the same day set
the past-tense arithmetic reads backward, plus
the start time the schedule string states) and
answers with the next shift's day, date, and
distance. World durations ("how long is the
Nile?", "how long does it take to fly to
Tokyo?") name no first-person subject and keep
their lookup.

FIX A4 — the assistant-possession class completed
(A15): the possession yes/no enumerated the
assistant's things and kin, and "do you have a
boss?" fell one noun past the set. The role /
relation nouns (boss, manager, supervisor,
employer, creator, owner, maker, team, coworkers,
colleagues, employees) join the class — the same
possession-state construction about the
assistant's own life. The service-ask exclusions
are unchanged: a recipe, a phone number for a
third party, and the time are still not claimed.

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
from core.profile import UserProfile, _next_shift_answer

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
# FIX A1 — the conversation-state family
# ----------------------------------------------------------------------
class TestGate14ConversationState(_AgentCase):
    def test_gate_failures_never_research(self):
        for q in ("can you repeat that?",
                  "did I already ask you that?",
                  "what were we talking about?",
                  "what did you just say?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_family_variants_never_research(self):
        for q in ("say that again?",
                  "what did I just say?",
                  "what did you say earlier?",
                  "have I asked this before?",
                  "did we already talk about this?",
                  "what are we talking about?",
                  "where were we?",
                  "summarize what we've discussed",
                  "what was my last question?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_conversation_state_multi_turn(self):
        # Gate #14's S1h/S1f sequences: the same forms
        # as follow-ups on one agent — after a research
        # turn and inside a chat sequence — never
        # research either.
        self._run_full("what's the capital of France?")
        self.assertEqual(
            self.research_calls, ["what's the capital of France?"])
        result, _o, _c = self._run_full("what did you just say?")
        self.assertEqual(
            self.research_calls, ["what's the capital of France?"])
        self.assertNotEqual(result, RESEARCH_SENTINEL)
        for q in ("can you repeat that?",
                  "did I already ask you that?",
                  "what were we talking about?"):
            self._run_full(q)
        self.assertEqual(
            self.research_calls, ["what's the capital of France?"])

    def test_third_party_speech_not_claimed(self):
        # The discriminator is the SAYER: a third
        # party's words are not this conversation's
        # state. A public figure's just-said is a news
        # question and researches at turn level; a
        # person in the user's life is not claimed by
        # this family at all (the reported-speech
        # machinery owns that territory).
        q = "what did the president just say?"
        result, research = self._fresh_first_turn(q)
        self.assertEqual(research, [q])
        self.assertEqual(result, RESEARCH_SENTINEL)
        norm = self.agent._normalize_for_classification(
            "what did Drew say?")
        self.assertFalse(self.agent._conversational_target(norm))
        norm = self.agent._normalize_for_classification(
            "what did she say?")
        self.assertFalse(self.agent._conversational_target(norm))

    def test_classifier_level(self):
        for q in ("can you repeat that?",
                  "did I already ask you that?",
                  "what were we talking about?",
                  "what did you just say?"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_personal_question(q), q)
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"),
                    q)


# ----------------------------------------------------------------------
# FIX A2 — the remember frame's embedded clauses
# ----------------------------------------------------------------------
class TestGate14RememberClauses(_AgentCase):
    def test_gate_failure_never_researches(self):
        result, research = self._fresh_first_turn(
            "do you remember what I do for work?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_embedded_clause_family_never_researches(self):
        for q in ("do you remember when I start?",
                  "do you remember what my cats are called?",
                  "can you remember what I said?",
                  "do you remember how I got here?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_remembered_fact_serves(self):
        # The embedded home fact serves through the
        # same deterministic lane its direct form
        # uses — the clause flipped its word order,
        # not its fact.
        result, research = self._fresh_first_turn(
            "do you remember where I live?")
        self.assertEqual(research, [])
        self.assertEqual(result, "You live in Denver, Colorado.")

    def test_world_remember_discriminators_still_research(self):
        # A world fact in the remember dress names no
        # first-person clause: the Alamo (no clause at
        # all) and a world event (a clause about the
        # world, not about the user) keep their lookup,
        # exactly as gate #7 pinned them.
        for q in ("do you remember the Alamo?",
                  "do you remember when the war ended?",
                  "do you remember who wrote Hamlet?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [q], q)
                self.assertEqual(result, RESEARCH_SENTINEL, q)


# ----------------------------------------------------------------------
# FIX A3 — durations, and the forward schedule read
# ----------------------------------------------------------------------
class TestGate14Durations(_AgentCase):
    def test_gate_failures_never_research(self):
        for q in ("how long have I lived in Denver?",
                  "how long until my next shift?",
                  "how long have we known each other?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_duration_family_never_researches(self):
        for q in ("how long have we been friends?",
                  "how long have I been here?",
                  "how long till my next shift?",
                  "how long until I work again?",
                  "how long did I work yesterday?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_until_next_shift_serves_the_computed_answer(self):
        # The facts lane reads the stated pattern
        # forward: at Monday 2026-12-28 03:00 the Thu–Mon
        # pattern's next 12am start is Thursday Dec 31.
        profile = UserProfile(
            name="Jordan Ellis Parker",
            schedule="Thu\u2013Mon, 12am\u20138am")
        now = datetime.datetime(2026, 12, 28, 3, 0)
        answer = _next_shift_answer(
            profile, "how long until my next shift", now=now)
        self.assertEqual(
            answer,
            "Your next shift is Thursday, December 31 at "
            "12:00 AM — that's in about 2 days and 21 "
            "hours on your schedule (Thu\u2013Mon, "
            "12am\u20138am).")

    def test_until_next_shift_same_day(self):
        # Asked before the day's start, today's shift
        # is the next one.
        profile = UserProfile(
            name="Jordan Ellis Parker",
            schedule="Thu\u2013Mon, 12am\u20138am")
        now = datetime.datetime(2026, 12, 30, 20, 0)
        answer = _next_shift_answer(
            profile, "how long until my next shift", now=now)
        self.assertEqual(
            answer,
            "Your next shift is Thursday, December 31 at "
            "12:00 AM — that's in about 4 hours on your "
            "schedule (Thu\u2013Mon, 12am\u20138am).")

    def test_until_next_day_off_serves(self):
        profile = UserProfile(
            name="Jordan Ellis Parker",
            schedule="Thu\u2013Mon, 12am\u20138am")
        now = datetime.datetime(2026, 12, 28, 3, 0)
        answer = _next_shift_answer(
            profile, "how long until my next day off", now=now)
        self.assertEqual(
            answer,
            "Your next day off is Tomorrow, December 29 "
            "on your schedule (Thu\u2013Mon, 12am\u20138am).")

    def test_until_next_shift_turn_serves_an_answer(self):
        # The seeded turn serves the computed answer,
        # not the persona stub and not a search.
        result, research = self._fresh_first_turn(
            "how long until my next shift?")
        self.assertEqual(research, [])
        self.assertIn("Your next shift is", result)

    def test_unparseable_pattern_falls_back_to_the_sentence(self):
        # A schedule naming no weekdays computes
        # nothing here — and the served answer is the
        # stated schedule sentence via the general
        # branch, never a guess and never research.
        from core.profile import personal_facts_answer
        profile = UserProfile(
            name="Jordan Ellis Parker",
            schedule="Nights, varies")
        now = datetime.datetime(2026, 12, 28, 3, 0)
        self.assertIsNone(_next_shift_answer(
            profile, "how long until my next shift", now=now))
        self.assertEqual(
            personal_facts_answer(
                profile, "how long until my next shift"),
            "Your work schedule is Nights, varies.")

    def test_world_durations_keep_their_lookup(self):
        # The discriminator is the SUBJECT, at the
        # classifier level: a river's length and a
        # flight's duration name no first-person or
        # pair subject.
        for q in ("how long is the Nile?",
                  "how long does it take to fly to Tokyo?"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._is_personal_question(q), q)
                self.assertTrue(
                    self.agent._needs_factual_search(q, "other"),
                    q)
        result, research = self._fresh_first_turn(
            "how long is the Nile?")
        self.assertEqual(research, ["how long is the Nile?"])


# ----------------------------------------------------------------------
# FIX A4 — assistant possession: the role / relation nouns
# ----------------------------------------------------------------------
class TestGate14AssistantPossessionRoles(_AgentCase):
    def test_gate_failure_never_researches(self):
        result, research = self._fresh_first_turn(
            "do you have a boss?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_role_noun_family_never_researches(self):
        for q in ("do you have a manager?",
                  "do you have a team?",
                  "do you have a creator?",
                  "do you have any coworkers?",
                  "have you got a boss?",
                  "do you own a car?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_service_asks_still_not_claimed(self):
        # The exclusions the A15 class was built with
        # are untouched: a recipe and a third party's
        # phone number are service asks, not
        # possession-state readings about the
        # assistant's own life.
        #
        # RE-PIN (v1.2.18, gate #15, FIX A5): this
        # test originally also pinned "do you have a
        # minute?" as not claimed — the v1.2.14
        # unclaimed-idiom note. Gate #15's
        # prescription explicitly supersedes that
        # note for the minute family: the got variant
        # ("do you got a minute?") RESEARCHED
        # outright, so the family is now claimed in
        # every dress as a conversational attention
        # ask. The successor assertions live in
        # tests/test_v1218_gate15_fixes.py
        # (TestTimeIdiom); the minute form is removed
        # from this tuple for that reason, and the
        # two service-ask exclusions below are
        # unchanged.
        for q in ("do you have a recipe for pancakes?",
                  "do you have a phone number for the store?"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._is_assistant_question(q), q)
        result, research = self._fresh_first_turn(
            "do you have a phone number for the store?")
        self.assertEqual(
            research, ["do you have a phone number for the store?"])

    def test_classifier_level(self):
        self.assertTrue(
            self.agent._is_assistant_question(
                "do you have a boss?"))
        self.assertFalse(
            self.agent._needs_factual_search(
                "do you have a boss?", "other"))


if __name__ == "__main__":
    unittest.main()
