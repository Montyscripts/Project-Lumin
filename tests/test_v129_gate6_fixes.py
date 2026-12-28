"""v1.2.9 gate #6 fixes (Dec 27, 2026).

Gate #6 returned Claims B and C CLEAN for the second
gate running and Claim A NOT CLEAN on eight fresh
findings — every one a case where the classifier keyed
on the question's OBJECT instead of its SUBJECT:

FIX A1 — subject-keyed frames. The affect frames
demanded the user as object ("do you miss ME"), so the
same questions wearing a world object walked into web
search: "do you miss Paris?", "have you ever been to
Paris?", "is Paris your favorite city?", "who is your
creator?" The rule now keys on the SUBJECT: a question
that asks the ASSISTANT about the assistant's own
affect, experience, taste, or origin is conversation
whatever its object is. World lookups are questions
whose TOPIC is a world entity ("what is Paris like in
spring?", "is the French team good?", "does Paris have
a metro?") — their subject is the entity, and
third-party subjects ("does she miss Paris?", "has
John been to Paris?") stay unclaimed too.

FIX A2 — the assistant-reference set. "does Lumin like
me?" referenced the assistant by its product name and
no third-person frame knew it. The reference set is
read from the live config (the persona name via
_assistant_name, the project name from core.prompts,
any app_name / product_name the config carries) —
never hardcoded — so a rename moves it.

FIX A3 — the embedded-clause target check and the
facts lane. The want-to-know extractor pulled the
embedded clause out without asking what it was ABOUT,
so "i wanna know who you are" web-searched "who you
are". The clause is now target-checked before it
researches (the classifiers read its statement-order
forms: "who you are", "where i live"). And a
want-to-know turn carrying a bare FACT instead of a
clause ("i'd like to know your name", "i want to know
my name") routes to the facts lane, so the
deterministic answer serves instead of the generic
model stub.

FIX A4 — the clause splitter. Comma / em-dash chains
never split, so a lookup in the third clause ("long
day, cats are fed, oh — what's the capital of
Norway?") was dropped whole; and selection researched
whichever clause matched a shape, so the fish-and-
chips turn researched its conversational clause ("are
you a fan?") instead of its lookup clause ("is that
actually British") — the topic phrase was glued to the
lookup clause's front and the clause carried no "?"
of its own. The splitter now breaks comma/em-dash
chains at a fresh question clause, selection is by the
clause's own lookup test, and a clause of a question
turn is judged with the turn's question mark. The
recorded query stays the clause in the user's own
words.

No real network is used anywhere in this file.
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
)

PERSONA_FRIEND = (
    "Course I'm your friend — I'm your bro. I got you, same as "
    "always."
)
RESEARCH_SENTINEL = "RESEARCH PIPELINE WAS ENTERED"
IDENTITY_ANSWER = (
    "I am Nova, a high-fidelity local-first AI software "
    "engineering partner that runs entirely on your machine "
    "using Ollama.")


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

    def _run_full(self, query, responder, agent=None):
        agent = agent if agent is not None else self.agent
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
            with gov_ok, gov_filter, redirect_stdout(out):
                result = self._as_text(agent.process_query(query))
        finally:
            os.chdir(_prev_cwd)
        return result, out.getvalue(), calls

    def _fresh_first_turn(self, query, responder, seed=True):
        temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp_dir, True)
        agent, research_calls = _make_agent(temp_dir, seed=seed)
        result, _out, _calls = self._run_full(
            query, responder, agent=agent)
        return result, research_calls

    def _structure(self, query, agent=None):
        agent = agent if agent is not None else self.agent
        return agent._assistant_question_structure(
            agent._normalize_for_classification(query),
            agent._assistant_reference_names())


# ----------------------------------------------------------------------
# FIX A1 — subject-keyed frames
# ----------------------------------------------------------------------
class TestGate6SubjectKeyedFrames(_AgentCase):
    def test_affect_with_world_object_is_conversation(self):
        for q in ("Do you miss Paris?",
                  "do you miss the ocean?",
                  "did you miss the old neighborhood?"):
            with self.subTest(q=q):
                self.assertTrue(self._structure(q), q)
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"), q)
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)

    def test_experience_with_world_object_is_conversation(self):
        # RE-PINNED at v1.2.10 (gate #7, FIX A1): through
        # v1.2.9 this list also carried "did you see the
        # game last night?" as conversational experience.
        # Gate #7's precedence rule reclassifies it: a
        # seen/heard frame whose object is a NEWS/EVENT
        # object (a named public event with a recency
        # marker — the game, last night) is an information
        # request, and the lookup wins; its hear-dress
        # ("did you hear about the game last night?") is
        # pinned as research in test_v1210_gate7_fixes.py.
        # The been/visited/tried frames are untouched by
        # the rule and stay claimed here.
        for q in ("Have you ever been to Paris?",
                  "have you visited Denver?",
                  "have you ever tried sushi?"):
            with self.subTest(q=q):
                self.assertTrue(self._structure(q), q)
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)

    def test_opinion_frames_are_conversation(self):
        for q in ("Is Paris your favorite city?",
                  "what's your favorite color?",
                  "are you a fan of jazz?"):
            with self.subTest(q=q):
                self.assertTrue(self._structure(q), q)
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)

    def test_origin_frames_are_conversation(self):
        for q in ("who is your creator?",
                  "who is your maker?",
                  "who is your developer?"):
            with self.subTest(q=q):
                self.assertTrue(self._structure(q), q)
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)

    def test_world_subject_questions_still_research(self):
        # The discriminator is the subject: when the TOPIC
        # is a world entity, the lookup stands.
        for q in ("What is Paris like in spring?",
                  "Is the French team good?",
                  "Does Paris have a metro?",
                  "how old is Denver?",
                  "what do cats like to eat?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [q], q)
                self.assertEqual(result, RESEARCH_SENTINEL, q)

    def test_third_party_subjects_stay_unclaimed(self):
        for q in ("does she miss Paris?",
                  "has John been to Paris?"):
            with self.subTest(q=q):
                self.assertFalse(self._structure(q), q)
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [q], q)


# ----------------------------------------------------------------------
# FIX A2 — the assistant-reference set
# ----------------------------------------------------------------------
class TestGate6AssistantReferenceNames(_AgentCase):
    def test_reference_set_comes_from_config(self):
        names = self.agent._assistant_reference_names()
        self.assertIn("nova", names)   # the persona name
        self.assertIn("lumin", names)   # the project name

    def test_product_name_subject_is_conversation(self):
        for q in ("does Lumin like me?",
                  "does Lumin miss me?"):
            with self.subTest(q=q):
                self.assertTrue(self._structure(q), q)
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)

    def test_persona_name_subject_is_conversation(self):
        for q in ("is Nova happy?",
                  "is Nova my friend?",
                  "how's Nova doing?"):
            with self.subTest(q=q):
                self.assertTrue(self._structure(q), q)
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)

    def test_rename_moves_the_reference_set(self):
        # Nothing is hardcoded: rename the assistant and
        # the NEW name claims the third-person frames,
        # while an unrelated name does not.
        self.agent.set_assistant_name("Ziggy")
        self.assertIn(
            "ziggy", self.agent._assistant_reference_names())
        self.assertTrue(self._structure("does Ziggy like me?"))
        self.assertTrue(self._structure("is Ziggy happy?"))
        self.assertFalse(self._structure("does Bruno like me?"))
        result, research = self._fresh_first_turn(
            "does Bruno like me?", lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["does Bruno like me?"])


# ----------------------------------------------------------------------
# FIX A3 — embedded-clause target check + the facts lane
# ----------------------------------------------------------------------
class TestGate6EmbeddedClauseTarget(_AgentCase):
    def test_assistant_identity_clause_never_researches(self):
        for q in ("i wanna know who you are",
                  "I want to know who you are",
                  "i need to know who you are"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_user_fact_clause_never_researches(self):
        result, research = self._fresh_first_turn(
            "I want to know where I live",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])
        self.assertEqual(result, "You live in Denver, Colorado.")

    def test_world_clause_still_researches_the_clause(self):
        for q, clause in (
                ("I want to know why the sky is blue",
                 "why the sky is blue"),
                ("I want to know who wrote Bohemian Rhapsody",
                 "who wrote Bohemian Rhapsody")):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [clause], q)
                self.assertEqual(result, RESEARCH_SENTINEL, q)

    def test_if_clause_about_the_assistant_stays_conversation(self):
        result, research = self._fresh_first_turn(
            "I want to know if you're happy",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)


class TestGate6WantToKnowFactsLane(_AgentCase):
    def test_assistant_name_fact_serves_deterministically(self):
        for q in ("I'd like to know your name",
                  "I want to know your name"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)
                self.assertEqual(result, IDENTITY_ANSWER, q)

    def test_user_name_fact_serves_deterministically(self):
        for q in ("I want to know my name",
                  "I'd like to know my name",
                  "i wanna know my name"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)
                self.assertEqual(
                    result, "You're Jordan Ellis Parker.", q)

    def test_direct_name_forms_unchanged(self):
        for q in ("what's your name?", "tell me your name"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)
                self.assertEqual(result, IDENTITY_ANSWER, q)

    def test_want_to_know_a_world_fact_is_not_a_personal_question(self):
        # The facts-lane shape acceptance must not swallow
        # the lookup family the same frame carries.
        self.assertFalse(self.agent._is_personal_question(
            "I want to know who wrote Hamlet"))
        self.assertFalse(self.agent._is_assistant_question(
            "I want to know who wrote Hamlet"))


# ----------------------------------------------------------------------
# FIX A4 — the clause splitter
# ----------------------------------------------------------------------
class TestGate6ClauseSplitter(_AgentCase):
    def test_third_clause_lookup_researches_that_clause(self):
        q = "long day, cats are fed, oh — what's the capital of Norway?"
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["what's the capital of Norway?"])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_fish_and_chips_researches_the_lookup_clause(self):
        # The recorded query is the LOOKUP clause in the
        # user's own words — not the conversational
        # clause v1.2.8 researched.
        q = "fish and chips — is that actually British, and are you a fan?"
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["is that actually British"])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_mixed_helper_selects_by_the_clauses_own_test(self):
        self.assertEqual(
            self.agent._mixed_turn_lookup_clause(
                "fish and chips — is that actually British, "
                "and are you a fan?", "other"),
            "is that actually British")
        self.assertEqual(
            self.agent._mixed_turn_lookup_clause(
                "long day, cats are fed, oh — what's the "
                "capital of Norway?", "other"),
            "what's the capital of Norway?")

    def test_noun_lists_and_topic_phrases_never_split(self):
        for q in ("what is the capital of France and Germany?",
                  "how do I get to the airport and back?",
                  "my cats are Whiskers, Biscuit, Mochi"):
            with self.subTest(q=q):
                self.assertEqual(
                    self.agent._split_turn_clauses(q), [q], q)
                self.assertIsNone(
                    self.agent._mixed_turn_lookup_clause(q, "other"),
                    q)
        # An Oxford-comma list is cut by the older ", and"
        # rule, but no fragment of it is a lookup clause,
        # so the mixed path still leaves the turn whole.
        self.assertIsNone(
            self.agent._mixed_turn_lookup_clause(
                "my cats are Whiskers, Biscuit, and Mochi", "other"))

    def test_prior_mixed_behaviors_hold(self):
        result, research = self._fresh_first_turn(
            "What's the capital of France, and are you happy?",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["What's the capital of France"])
        result, research = self._fresh_first_turn(
            "are you happy, and what's the capital of France?",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["what's the capital of France?"])
        q = "What's the capital of France, and who wrote Hamlet?"
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [q])
        result, research = self._fresh_first_turn(
            "are you my friend, and do you like me?",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])


if __name__ == "__main__":
    unittest.main()
