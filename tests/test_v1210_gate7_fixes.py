"""v1.2.10 gate #7 fixes (Dec 27, 2026).

Gate #7 returned Claims B and C CLEAN for the third
gate running and Claim A NOT CLEAN on twelve fresh
findings. B and C are untouched by this round; every
fix below is Claim A.

FIX A1 — the precedence rule for claim collisions.
The v1.2.9 experience frames claimed "have you heard
the news about the election?" as a question about the
ASSISTANT's experience, and the conversational routing
diverted it before the research gate could act on its
own needs_search=True: a current-events lookup wearing
experience-frame clothing got a chat shrug. The rule
now: an experience frame (have you seen/heard, do/did
you see/hear) claims the turn only when its object is
personal or shared-experience — "have you seen my
keys?", "have you heard me?", "have you seen the new
Marvel movie?" (a movie is a shared experience, not
news; the conversational reading is the documented
choice). When the object is a NEWS/EVENT object (the
news itself, or a named public event with a recency
marker — "the game last night"), the LOOKUP wins.

FIX A2 — the predicate families the subject-keying
missed: existential state (dream / sleep / breathe,
get + state adjective), volition (wish, want to
come/go/stay/be/join), and companionship (waiting for
me, coming with me, keep me company, stay with me).
The subject is still the discriminator — a third-party
subject ("does he dream about electric sheep?") stays
a world question. Volition claims only JOINING verbs:
"do you want to order a pizza?" is a service/task ask
and keeps the routing it has always had (documented
choice — the model lane handles tasks, these frames
are about company, not errands).

FIX A3 — the if-clause target check, generalized.
Only wh- clauses were target-checked, and only in the
want frame's dress: "I need to know if you missed me"
researched the WHOLE RAW TURN. The embedded-clause
machinery now covers if/whether clauses for every
want/need frame: the clause is target-checked (the
classifiers read its statement-order forms — A12's
"you missed me" after if/whether, P5's private state),
a conversational/private clause leaves the research
path, and a world clause ("…if the store is open")
researches as the clause itself. "I need to know if
my package arrived" stays chat: no search can know
the state of the user's own package (documented).

FIX A4 — the about-target shape. "I want to know
everything about Paris" matched no want-to-know shape
(there is no wh- clause in it) and fell to the chat
lane with no fact. The frame now fires the shape and
the veto decides by target: "everything about you"
(A12b) and "everything about me" (P3) are
conversational; a world target keeps its lookup.

FIX A5 — the mixed-turn rule, generalized. The
exactly-one-lookup rule dropped a two-lookup turn
that also carried a conversational clause
("what's the capital of France, and are you happy,
and who wrote Hamlet?" researched NOTHING — the
whole-turn veto killed it before the mixed path ran).
All lookup clauses are now collected: one researches
alone, two or more research as one joined query in
the user's own words. A conversational clause never
vetoes a genuine lookup clause beside it. (One
v1.2.8 unit pin asserted the old exactly-one None;
it is re-pinned in test_v128_gate5_fixes.py with the
reason recorded there.)

FIX A6 — the tell-me dress of the identity/name
facts. "tell me who you are" and "tell me my name"
fell to the generic model stub while their question
dresses were served deterministically. They now
route to the same deterministic answers ("tell me
your name" already did).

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

    def _conv(self, query, agent=None):
        agent = agent if agent is not None else self.agent
        return agent._conversational_target(
            agent._normalize_for_classification(query))


# ----------------------------------------------------------------------
# FIX A1 — news/event precedence over the experience frames
# ----------------------------------------------------------------------
class TestGate7NewsEventPrecedence(_AgentCase):
    def test_news_object_is_recognized(self):
        for q in ("have you heard the news about the election?",
                  "did you hear about the game last night?",
                  "did you hear about the fight yesterday?"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_news_event_object(
                        self.agent._normalize_for_classification(q)),
                    q)

    def test_shared_experience_object_is_not_news(self):
        for q in ("have you seen the new Marvel movie?",
                  "have you seen my keys?",
                  "have you heard me?",
                  "have you heard this song?"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._is_news_event_object(
                        self.agent._normalize_for_classification(q)),
                    q)

    def test_election_news_lookup_wins(self):
        q = "have you heard the news about the election?"
        self.assertFalse(self._conv(q), q)
        self.assertTrue(
            self.agent._needs_factual_search(q, "other"), q)
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertTrue(research, q)
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_event_with_recency_marker_researches(self):
        result, research = self._fresh_first_turn(
            "did you hear about the game last night?",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(
            research, ["did you hear about the game last night?"])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_shared_experience_stays_conversational(self):
        for q in ("have you seen the new Marvel movie?",
                  "have you seen my keys?",
                  "have you heard me?"):
            with self.subTest(q=q):
                self.assertTrue(self._conv(q), q)
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)


# ----------------------------------------------------------------------
# FIX A2 — existential / volition / companionship families
# ----------------------------------------------------------------------
class TestGate7PredicateFamilies(_AgentCase):
    LEAKS = (
        "do you dream?",
        "do you sleep?",
        "do you get lonely?",
        "were you waiting for me?",
        "do you wish you could visit Paris?",
        "are you coming with me?",
        "do you want to come?",
        "can you keep me company?",
    )

    def test_gate_leaks_are_conversational(self):
        for q in self.LEAKS:
            with self.subTest(q=q):
                self.assertTrue(self._conv(q), q)
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"), q)
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_more_of_each_family(self):
        for q in ("do you breathe?",
                  "do you ever dream?",
                  "do you get tired?",
                  "will you stay with me?",
                  "would you like to hang out?",
                  "do you want to stay?"):
            with self.subTest(q=q):
                self.assertTrue(self._conv(q), q)
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [], q)

    def test_third_party_subject_still_researches(self):
        # The discriminator is the subject: a third party's
        # dreams are a world question, joke lookup or not.
        result, research = self._fresh_first_turn(
            "does he dream about electric sheep?",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(
            research, ["does he dream about electric sheep?"])
        self.assertEqual(result, RESEARCH_SENTINEL)


# ----------------------------------------------------------------------
# FIX A3 — the if-clause target check, generalized
# ----------------------------------------------------------------------
class TestGate7IfClauseTargetCheck(_AgentCase):
    def test_embedded_if_clause_extraction(self):
        self.assertEqual(
            self.agent._embedded_if_clause(
                "I need to know if the store is open"),
            "the store is open")
        self.assertEqual(
            self.agent._embedded_if_clause(
                "I want to know whether you missed me"),
            "you missed me")
        self.assertIsNone(
            self.agent._embedded_if_clause(
                "I want to know who wrote Hamlet"))

    def test_assistant_if_clause_never_researches(self):
        q = "I need to know if you missed me"
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [], q)
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_state_if_clause_stays_conversational(self):
        result, research = self._fresh_first_turn(
            "I want to know if you're happy",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])

    def test_private_state_if_clause_stays_chat(self):
        # Documented: no search can know whether HIS
        # package arrived — the honest lane is the
        # conversation, never a search of the raw turn.
        q = "I need to know if my package arrived"
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [], q)
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_world_if_clause_researches_the_clause(self):
        q = "I need to know if the store is open"
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, ["the store is open"], q)
        self.assertEqual(result, RESEARCH_SENTINEL)


# ----------------------------------------------------------------------
# FIX A4 — the about-target shape
# ----------------------------------------------------------------------
class TestGate7AboutTargetShape(_AgentCase):
    def test_everything_about_a_world_target_researches(self):
        q = "I want to know everything about Paris"
        self.assertTrue(
            self.agent._needs_factual_search(q, "other"), q)
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertTrue(research, q)
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_everything_about_the_assistant_is_conversation(self):
        q = "I want to know everything about you"
        self.assertTrue(self._conv(q), q)
        self.assertFalse(
            self.agent._needs_factual_search(q, "other"), q)
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [], q)

    def test_everything_about_the_user_is_conversation(self):
        q = "I want to know everything about me"
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [], q)


# ----------------------------------------------------------------------
# FIX A5 — the mixed-turn rule, generalized
# ----------------------------------------------------------------------
class TestGate7MixedTurnGeneralized(_AgentCase):
    def test_two_lookups_around_a_conversational_clause(self):
        q = ("what's the capital of France, and are you "
             "happy, and who wrote Hamlet?")
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(len(research), 1, q)
        self.assertIn("capital of France", research[0])
        self.assertIn("Hamlet", research[0])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_mixed_helper_joins_lookup_clauses(self):
        self.assertEqual(
            self.agent._mixed_turn_lookup_clause(
                "what's the capital of France, and are you "
                "happy, and who wrote Hamlet?", "other"),
            "what's the capital of France, and who wrote "
            "Hamlet?")

    def test_single_lookup_clause_unchanged(self):
        self.assertEqual(
            self.agent._mixed_turn_lookup_clause(
                "What's the capital of France, and are you "
                "happy?", "other"),
            "What's the capital of France")

    def test_zero_lookup_clauses_stay_conversational(self):
        self.assertIsNone(
            self.agent._mixed_turn_lookup_clause(
                "are you my friend, and do you like me?",
                "other"))
        result, research = self._fresh_first_turn(
            "are you my friend, and do you like me?",
            lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])

    def test_appositive_researches_whole(self):
        q = "what's the capital of France, the country in Europe?"
        result, research = self._fresh_first_turn(
            q, lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [q])
        self.assertEqual(result, RESEARCH_SENTINEL)


# ----------------------------------------------------------------------
# FIX A6 — the tell-me dress of the identity / name facts
# ----------------------------------------------------------------------
class TestGate7TellMeFacts(_AgentCase):
    def test_tell_me_who_you_are_serves_identity(self):
        result, research = self._fresh_first_turn(
            "tell me who you are", lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])
        self.assertEqual(result, IDENTITY_ANSWER)

    def test_tell_me_your_name_serves_identity(self):
        result, research = self._fresh_first_turn(
            "tell me your name", lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])
        self.assertEqual(result, IDENTITY_ANSWER)

    def test_tell_me_my_name_serves_the_name_fact(self):
        result, research = self._fresh_first_turn(
            "tell me my name", lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])
        self.assertEqual(result, "You're Jordan Ellis Parker.")

    def test_tell_me_where_i_live_still_serves(self):
        result, research = self._fresh_first_turn(
            "tell me where I live", lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])
        self.assertIn("Denver", result)


if __name__ == "__main__":
    unittest.main()
