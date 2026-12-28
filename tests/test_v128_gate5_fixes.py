"""v1.2.8 gate #5 fixes (Dec 27, 2026).

Gate #5 returned Claim B CLEAN (judge backstop 9/9,
quote scanner 7/7, scope perfect) and Claim C CLEAN
(parser solid, thread flake dead in 20/20) — and Claim A
NOT CLEAN on four failures plus one latent seam, all on
the routing side:

FIX A1 — the vocative seam. _world_target_signal
counted ANY capitalized non-initial word, so "are you
proud of me, Nova?" scored world=True and defeated the
conversational veto inside _needs_factual_search itself;
only pipeline ordering (earlier lanes claiming those
frames first) masked it, and "do you like Denver?" —
a frame no earlier lane claimed — went to web search
live. The signal is fixed at the root: vocatives are
stripped (trailing ", Name" / leading "Name,"), the
household's own names (the assistant's configured name,
the user's name, their pets / family / home town from
the profile) never count, and a remaining capitalized
word counts only in grammatical OBJECT position (after
a preposition, a determiner, or a copula) — a lone
capitalized word before a lowercase noun is an
adjective, not a target.

FIX A2 — the affect-opinion claim. "do you like X?"
addressed to the assistant is an assistant-target
OPINION question whatever X is; the affect frames all
demanded "me" as the object, so "do you like Denver?"
was claimed by nobody and searched. The frame now
needs "you" as the one who likes — third-party forms
("does she like Denver?", "do my cats like…?") stay
unclaimed, and "what do cats like to eat?" still
searches.

FIX A3 — the who-is proper-name guard. "who is Nova
Python?" was classified CODING by the bare substring
"python" in _classify_query_task's loose language list,
and the lookup never ran. The loose words no longer
classify a bare who-is question about a multi-word
proper name; a multi-word proper name is a world
lookup. (Bare "who is Nova?" keeps its current
behavior — it researches — and stays documented as the
genuinely ambiguous case.)

FIX A4 — the want-to-know shape. "I want to know who
wrote Bohemian Rhapsody" is the "i need to know"
lookup in a softer voice: the want/wanna/would-like
frame carrying an embedded wh- clause is a factual
search, and the research pipeline searches the
embedded clause. Without a wh- clause ("i want to
know you better") it is conversation and never
searches.

FIX A5 — mixed turns. "What's the capital of France,
and are you happy?" was swallowed whole by the
assistant veto and its factual half dropped. Clauses
are now judged independently at the research gate:
when exactly one clause is a standalone lookup, that
clause researches (recorded as the research query, in
the user's own words); zero lookup clauses stays
conversational, and two or more keep the whole-turn
behavior.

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

    def _world(self, query):
        return self.agent._world_target_signal(
            query, self.agent._normalize_for_classification(query))


# ----------------------------------------------------------------------
# FIX A1 — the vocative seam, at the unit level
# ----------------------------------------------------------------------
GATE5_TRAP = (
    "are you proud of me, Nova?",
    "are you mad at me, Jordan?",
    "do you like Denver?",
    "are we still friends, Nova?",
    "who am I, Nova?",
    "do you miss me, Denver?",
    "are you happy, Nova?",
    "did you have a good day, Nova?",
)


class TestGate5VocativeSeam(_AgentCase):
    def test_trap_cases_fail_factual_search_at_unit_level(self):
        # The seam itself, not the pipeline's rescue: every
        # gate #5 trap case must return False from
        # _needs_factual_search directly.
        for q in GATE5_TRAP:
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"),
                    f"factual search claimed: {q!r}")

    def test_trap_cases_never_research_first_turn(self):
        for q in GATE5_TRAP:
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [])
                self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_vocatives_carry_no_world_signal(self):
        for q in ("are you proud of me, Nova?",
                  "are you mad at me, Jordan?",
                  "do you miss me, Denver?",
                  "are you happy, Nova?",
                  "Nova, are you happy?"):
            with self.subTest(q=q):
                self.assertFalse(self._world(q), q)

    def test_household_names_carry_no_world_signal(self):
        # The cats are profile names too: a question about
        # the assistant's feelings toward Biscuit is a
        # household question, not a world lookup.
        self.assertFalse(self._world("are you proud of Biscuit?"))
        self.assertFalse(self._world("do you like Mochi?"))

    def test_adjective_carries_no_world_signal(self):
        self.assertFalse(
            self._world("are you proud of the French team?"))

    def test_object_position_carries_the_world_signal(self):
        for q in ("how tall is the Eiffel Tower?",
                  "what is the capital of France?",
                  "who is Monty Python?",
                  "I need the phone number for Stanton Optical"):
            with self.subTest(q=q):
                self.assertTrue(self._world(q), q)

    def test_world_questions_about_household_names_still_search(self):
        # The known-names exclusion only ever feeds the
        # veto, which needs a conversational target first:
        # a genuine world question about the home town is
        # a lookup exactly as before.
        self.assertTrue(self.agent._needs_factual_search(
            "how old is Denver?", "other"))
        result, research = self._fresh_first_turn(
            "how old is Denver?", lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["how old is Denver?"])


# ----------------------------------------------------------------------
# FIX A2 — the affect-opinion claim
# ----------------------------------------------------------------------
class TestGate5AffectOpinion(_AgentCase):
    def test_assistant_opinion_is_claimed(self):
        for q in ("do you like Denver?",
                  "do you love pizza?",
                  "would you prefer tea or coffee?",
                  "how do you like Denver?"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_assistant_question(q), q)
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"),
                    q)

    def test_assistant_opinion_never_researches(self):
        result, research = self._fresh_first_turn(
            "do you like Denver?", lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_third_party_forms_stay_unclaimed(self):
        # The discriminator is the subject: the liker must
        # be "you". Her taste and the cats' taste are not
        # the assistant's opinion.
        self.assertFalse(
            self.agent._assistant_question_structure(
                self.agent._normalize_for_classification(
                    "does she like Denver?")))
        self.assertFalse(
            self.agent._assistant_question_structure(
                self.agent._normalize_for_classification(
                    "do my cats like wet food?")))

    def test_world_like_questions_still_search(self):
        self.assertTrue(self.agent._needs_factual_search(
            "what do cats like to eat?", "other"))
        result, research = self._fresh_first_turn(
            "what do cats like to eat?",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["what do cats like to eat?"])


# ----------------------------------------------------------------------
# FIX A3 — the who-is proper-name guard
# ----------------------------------------------------------------------
class TestGate5WhoIsProperName(_AgentCase):
    def test_multi_word_proper_name_is_not_coding(self):
        self.assertNotEqual(
            self.agent._classify_query_task("who is Monty Python?"),
            "coding")
        self.assertNotEqual(
            self.agent._classify_query_task(
                "who is Jean-Luc Picard?"),
            "coding")

    def test_multi_word_proper_name_researches(self):
        for q in ("who is Monty Python?", "who is Monty Williams?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [q])
                self.assertEqual(result, RESEARCH_SENTINEL)

    def test_bare_name_keeps_current_behavior(self):
        # Documented ambiguity: bare "who is Nova?" —
        # the assistant's exact name alone — researches,
        # as it did before this round.
        result, research = self._fresh_first_turn(
            "who is Nova?", lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["who is Nova?"])

    def test_coding_classification_untouched(self):
        self.assertEqual(
            self.agent._classify_query_task(
                "write a python function that sorts a list"),
            "coding")
        self.assertEqual(
            self.agent._classify_query_task(
                "how do I sort a list in python"),
            "coding")

    def test_who_is_frame_with_lowercase_tail_untouched(self):
        # Not a bare proper name: lowercase words follow
        # the frame, so the guard never applies.
        self.assertNotEqual(
            self.agent._classify_query_task(
                "who is the lead singer of Queen?"),
            "coding")
        result, research = self._fresh_first_turn(
            "who is the lead singer of Queen?",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["who is the lead singer of Queen?"])


# ----------------------------------------------------------------------
# FIX A4 — the want-to-know shape
# ----------------------------------------------------------------------
class TestGate5WantToKnow(_AgentCase):
    def test_want_to_know_with_wh_clause_is_a_search(self):
        for q in ("I want to know who wrote Bohemian Rhapsody",
                  "i wanna know when the store opens",
                  "I'd like to know who wrote Hamlet",
                  "i need to know who wrote Hamlet"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._needs_factual_search(q, "other"),
                    q)

    def test_want_to_know_researches_the_embedded_clause(self):
        result, research = self._fresh_first_turn(
            "I want to know who wrote Bohemian Rhapsody",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["who wrote Bohemian Rhapsody"])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_want_to_know_without_wh_clause_is_conversation(self):
        self.assertFalse(self.agent._needs_factual_search(
            "i want to know you better", "other"))
        result, research = self._fresh_first_turn(
            "i want to know you better",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_embedded_clause_extraction(self):
        self.assertEqual(
            self.agent._embedded_wh_clause(
                "I want to know who wrote Bohemian Rhapsody"),
            "who wrote Bohemian Rhapsody")
        self.assertIsNone(
            self.agent._embedded_wh_clause(
                "i want to know you better"))
        # A fact-object want-to-know carries no wh- clause:
        # the whole turn researches, as before.
        self.assertIsNone(
            self.agent._embedded_wh_clause(
                "i need to know the capital of France"))


# ----------------------------------------------------------------------
# FIX A5 — mixed turns
# ----------------------------------------------------------------------
class TestGate5MixedTurns(_AgentCase):
    def test_lookup_clause_researches_first(self):
        result, research = self._fresh_first_turn(
            "What's the capital of France, and are you happy?",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["What's the capital of France"])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_lookup_clause_researches_last(self):
        result, research = self._fresh_first_turn(
            "are you happy, and what's the capital of France?",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["what's the capital of France?"])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_two_lookup_clauses_keep_whole_turn_behavior(self):
        q = "What's the capital of France, and who wrote Hamlet?"
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [q])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_no_lookup_clause_stays_conversational(self):
        result, research = self._fresh_first_turn(
            "are you my friend, and do you like me?",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_mixed_clause_helper(self):
        self.assertEqual(
            self.agent._mixed_turn_lookup_clause(
                "What's the capital of France, and are you "
                "happy?", "other"),
            "What's the capital of France")
        self.assertIsNone(
            self.agent._mixed_turn_lookup_clause(
                "are you my friend, and do you like me?",
                "other"))
        # RE-PINNED at v1.2.10 (gate #7, FIX A5): through
        # v1.2.9 this asserted None — the exactly-one rule.
        # Gate #7 showed the rule dropping a two-lookup
        # turn that also carried a conversational clause
        # (the whole-turn veto killed it before the mixed
        # path ran), so the rule is now: ALL lookup clauses
        # are collected and research as one joined query.
        # The two-lookup turn with NO conversational clause
        # still researches whole-turn at the pipeline level
        # (test_two_lookup_clauses_keep_whole_turn_behavior
        # above, unchanged).
        self.assertEqual(
            self.agent._mixed_turn_lookup_clause(
                "What's the capital of France, and who wrote "
                "Hamlet?", "other"),
            "What's the capital of France, and who wrote "
            "Hamlet?")
        self.assertIsNone(
            self.agent._mixed_turn_lookup_clause(
                "are you my friend?", "other"))

    def test_clause_splitter_respects_noun_phrase_and(self):
        self.assertEqual(
            self.agent._split_turn_clauses(
                "what is the capital of France and Germany?"),
            ["what is the capital of France and Germany?"])
        self.assertEqual(
            self.agent._split_turn_clauses(
                "how do I get to the airport and back?"),
            ["how do I get to the airport and back?"])


if __name__ == "__main__":
    unittest.main()
