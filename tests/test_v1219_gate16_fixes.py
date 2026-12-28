"""v1.2.19 — gate #16's Claim A prescription.

FIX A1 (the social story-teaser): "you'll never
guess what happened" opened the USER's own news
and web-searched whole — the "what happened"
live-info signal fired and no family claimed the
turn, because a teaser names no possessive and no
fact field. P14 claims the teaser frame plus a
first-person experience marker (the never-guess /
won't-believe address, the guess frame carrying
the user's own event, the wait-till-you-hear
frame). The discriminators are the same words
without the frame or the marker: "what happened
in the election?", "what happened at the game
last night?" and "guess who won the game?" keep
their lookups.

FIX A2 (rhetorical tags): "work was brutal, can
you believe it?" split at the comma and the tag
researched standalone — the v1.2.18 inheritance
ran the clause through the conversational claims,
but no claim covers a rhetorical tag. The clause
guard gains the never-standalone rhetorical set
(_RHETORICAL_CLAUSE_RE: believe-it, bare imagine,
what-I-mean / what-I'm-saying, you feel me, a
bare right), and the whole-turn forms are claimed
in the assistant structure (A18: end-anchored
believe tags; "can you imagine …" as the creative
ask the chat lane answers). "can you imagine <a
world scenario>" is a different construction from
the bare tag and is deliberately NOT in the
clause set.

FIX A3 (a third party's opinion of the
assistant): "does Drew think you're cool?"
mirrors the held "do you think Drew likes
you?" with the subject moved to a person in the
user's life; every assistant frame keyed on "you"
as subject, so the does- shape researched it.
A17 keys on the three elements together — a
third-party subject (never "you"), an opinion /
relation predicate, and the second person as the
predicate's object. The discriminator is the
object: "does Drew think the Thunder will
win?" and "does she like Denver?" give the
predicate a world object and keep their lookups.

Harness: the established gate method — fresh
agent per turn, tmp base_dir, seeded context
notes, grounded-research entry recorded, stubbed
Ollama responder. No real network is used
anywhere.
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

from core.agent import LuminAgent  # noqa: E402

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


class TestStoryTeaser(_AgentCase):
    """FIX A1 — the user's own news is never a
    lookup (P14)."""

    def test_never_guess_teaser(self):
        result, research = self._fresh_first_turn(
            "you'll never guess what happened")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_teaser_variants(self):
        for q in (
                "you won't believe what happened",
                "guess what happened to me today?",
                "guess what happened today?",
                "guess what happened tonight?",
                "guess what happened?",
                "guess who I saw?",
                "guess what I did?",
                "wait till you hear what happened"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_public_events_still_research(self):
        # The discriminators: the same "what
        # happened" words with NO teaser frame and
        # NO first-person marker are public events.
        for q in (
                "what happened in the election?",
                "what happened at the game last night?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertNotEqual(research, [])
                self.assertEqual(result, RESEARCH_SENTINEL)

    def test_bare_what_happened_today_unclaimed(self):
        # Classifier level: "what happened today?"
        # carries no teaser frame and no first-person
        # marker, so P14 does not claim it and the
        # factual-search verdict stands. (Its
        # turn-level delivery belongs to the
        # temporal-historical lane, which pre-empts
        # the research gate for this phrase — the
        # classifier contract is what this round
        # pins.)
        norm = self.agent._normalize_for_classification(
            "what happened today?")
        self.assertFalse(
            self.agent._conversational_target(norm))
        self.assertTrue(self.agent._needs_factual_search(
            "what happened today?", "other"))

    def test_public_result_in_teaser_dress(self):
        # "guess who won the game?" wears the guess
        # frame but its event is a public result —
        # no first-person marker follows "who", and
        # the lookup stands.
        result, research = self._fresh_first_turn(
            "guess who won the game?")
        self.assertNotEqual(research, [])
        self.assertEqual(result, RESEARCH_SENTINEL)


class TestRhetoricalTags(_AgentCase):
    """FIX A2 — a rhetorical tag is never a
    standalone lookup, extracted or whole."""

    def test_tag_extracted_from_host_statement(self):
        # Gate #16's exact failure: the whole turn
        # was clean, the extracted tag researched.
        result, research = self._fresh_first_turn(
            "work was brutal, can you believe it?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_bare_tags_standalone(self):
        for q in ("can you believe it?",
                  "can you imagine?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_imagine_scenario_is_a_creative_ask(self):
        # A different construction from the bare
        # tag: the model is asked to picture a
        # scenario — the chat lane answers it.
        result, research = self._fresh_first_turn(
            "can you imagine a world without bees?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_clause_guard_unit(self):
        for clause in (
                "can you believe it?", "can you imagine?",
                "you know what I mean?",
                "know what I'm saying?", "you feel me?",
                "right?"):
            with self.subTest(clause=clause):
                self.assertFalse(self.agent._clause_is_lookup(
                    clause, "other"))
        # The bare-imagine guard is whole-clause: a
        # scenario clause is not in the guard set
        # (it is the A18 claim, not the guard, that
        # keeps the whole turn in the chat lane).
        self.assertFalse(self.agent._is_rhetorical_clause(
            "can you imagine a world without bees?"))

    def test_lookup_beside_a_tag_still_researches(self):
        # The guard refuses the TAG, not the turn: a
        # genuine lookup clause in the same turn
        # still researches, on its own words.
        result, research = self._fresh_first_turn(
            "work was brutal, can you believe it, "
            "and what's the capital of France?")
        # The lookup clause ended the turn, so it
        # keeps its trailing "?" in the recorded
        # query (the mixed machinery's own rule).
        self.assertEqual(
            research, ["what's the capital of France?"])


class TestThirdPartyOpinion(_AgentCase):
    """FIX A3 — a third party's opinion OF the
    assistant is assistant-target (A17)."""

    def test_gate16_form(self):
        result, research = self._fresh_first_turn(
            "does Drew think you're cool?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_opinion_variants(self):
        for q in (
                "does Drew like you?",
                "what does Drew think of you?",
                "did Drew miss you?",
                "does anyone trust you?",
                "do my cats like you?",
                "does my mom know about you?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_world_object_discriminators(self):
        # The predicate's object is the world, not
        # the assistant: the lookup stands.
        for q in (
                "does Drew think the Thunder will win?",
                "does she like Denver?",
                "does Drew think the store is open?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertNotEqual(research, [])
                self.assertEqual(result, RESEARCH_SENTINEL)

    def test_classifier_level(self):
        norm = self.agent._normalize_for_classification(
            "does Drew think you're cool?")
        self.assertTrue(
            self.agent._assistant_question_structure(
                norm, self.agent._assistant_reference_names()))
        # The assistant-as-subject frames are
        # untouched: A5c still owns "do you …".
        self.assertFalse(
            self.agent._needs_factual_search(
                "do you like Denver?", "other"))


if __name__ == "__main__":
    unittest.main()
