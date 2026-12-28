"""v1.2.14 gate #11 fixes (Dec 27, 2026).

Gate #11 returned Claims B and C CLEAN (B for the
seventh gate running) and the no-search perimeter
holding at every layer, but Claim A NOT CLEAN on
five fresh possessive questions, all delivered the
research sentinel:

    what color is my car?
    how much did I pay for my car?
    what's my rent?
    do you have a car?
    who's your best friend?

The pattern: v1.2.13 generalized the possessive
CLAIM but keyed it on the enumerated possessive
SHAPES ("my <life noun>", "your <fact noun>"), and
five ordinary phrasings fell outside them — an
adjective fact, a past-tense transaction, a bare
life noun nobody had listed, an assistant possession
yes/no, and a relationship possessive.

THE RULE (this round, gate #11's prescription): the
possessive claim is keyed on the CONSTRUCTION, not
the noun list. A fact question whose subject-matter
is the user's or the assistant's own instance —
"my <anything>", "your <anything>" with the
assistant as referent — is personal/assistant-target
by construction, UNLESS the world-anchor
discriminator says the fact is a public property (of
a place, or of a product class/spec).

FIX A1 — the construction-keyed possessive claim
(P10 in _personal_question_structure): fact-frame
questions (what/who/where/when + be, the adjective
frames, the how-much frames, the transaction
frames) whose object is "my <noun>" claim personal
when the head noun right after "my" is not a world
anchor (see _POSSESSIVE_WORLD_ANCHORS). The anchors
keep their lookup in every dress: "what's my
country's capital?", "what color is my country's
flag?", "who's my senator?", "where's my nearest
pharmacy?" The market-valuation dress keeps its
recorded behavior too: "how much is my car worth?"
still researches (gate #11 adjudicated it mixed).

FIX A2 — assistant-state possession (A15 in
_assistant_question_structure): "do you have a
<noun>?" / "do you own a <noun>?" / "have you got a
<noun>?" with the assistant as subject claims
assistant when the noun is a possession of the
assistant's own life. The service asks keep their
routing: "do you have the time?" (time lane),
"do you have a minute?" (idiom), "do you have a
recipe for pancakes?" (world/task ask), "do you
have a phone number for …?" (third-party lookup).
The adjective fact mirrors too: "what color is your
car?" claims, "what color is your country's flag?"
keeps its lookup.

FIX A3 — relationship possessives: the relationship
nouns join _ASSISTANT_FACT_NOUN_RE, so "who's your
best friend?" (and girlfriend / partner / wife …)
claims assistant through A14; the mirror "who's my
best friend?" claims personal ("best" joins the
adjective slot in P8 and P10).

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
# FIX A1 — the construction-keyed possessive claim (personal)
# ----------------------------------------------------------------------
class TestGate11ConstructionPossessive(_AgentCase):
    def test_gate_failures_never_research(self):
        for q in ("what color is my car?",
                  "how much did I pay for my car?",
                  "what's my rent?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_construction_variants_never_research(self):
        # The construction, not the noun: any head noun
        # that is not a world anchor claims, in every
        # fact dress the round adds.
        for q in ("what's my mortgage?",
                  "what's my salary?",
                  "what's my wifi name?",
                  "what's my credit score?",
                  "what size is my shirt?",
                  "what color is my cat?",
                  "how much is my rent?",
                  "how much do I pay for my car insurance?",
                  "how much did I spend on my house?",
                  "when is my birthday?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_world_anchor_discriminators_still_research(self):
        # The noun right after "my" is a world anchor —
        # a public property located via the user — in
        # every dress, including the new adjective one.
        for q in ("what's my country's capital?",
                  "what's my city's population?",
                  "what are my state's taxes?",
                  "what's my team's record?",
                  "what color is my country's flag?",
                  "who's my senator?",
                  "how many people live in Denver?",
                  "how much does a Honda CR-V weigh?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [q], q)
                self.assertEqual(result, RESEARCH_SENTINEL, q)

    def test_market_valuation_keeps_recorded_behavior(self):
        # Gate #11 adjudicated "how much is my car
        # worth?" mixed (market data is web data) and
        # v1.2.13 researched it; the construction claim
        # does not reach for the worth dress.
        result, research = self._fresh_first_turn(
            "how much is my car worth?")
        self.assertEqual(research, ["how much is my car worth?"])

    def test_classifier_level(self):
        for q in ("what color is my car?",
                  "how much did I pay for my car?",
                  "what's my rent?",
                  "what's my mortgage?"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_personal_question(q), q)
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"),
                    q)
        for q in ("what's my country's capital?",
                  "what color is my country's flag?",
                  "who's my senator?"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._is_personal_question(q), q)
                self.assertTrue(
                    self.agent._needs_factual_search(q, "other"),
                    q)


# ----------------------------------------------------------------------
# FIX A2 — assistant-state possession + the adjective mirror
# ----------------------------------------------------------------------
class TestGate11AssistantPossession(_AgentCase):
    def test_gate_failure_never_researches(self):
        result, research = self._fresh_first_turn(
            "do you have a car?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_possession_family_never_researches(self):
        for q in ("do you have a house?",
                  "do you own a car?",
                  "have you got a car?",
                  "do you have kids?",
                  "do you have a phone?",
                  "do you have any pets?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_service_asks_not_claimed(self):
        # The discriminator: a possession noun is what
        # makes it the assistant's own life. A recipe is
        # a world/task ask and a phone NUMBER is a
        # third-party lookup — neither is claimed as an
        # assistant-possession question.
        for q in ("do you have a recipe for pancakes?",
                  "do you have a phone number for the store?"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._is_assistant_question(q), q)
        # The phone-number ask keeps its baseline
        # research (a third-party lookup), and the recipe
        # ask is served by the model lane as the task it
        # is — neither enters the assistant lane.
        result, research = self._fresh_first_turn(
            "do you have a phone number for the store?")
        self.assertEqual(
            research, ["do you have a phone number for the store?"])
        result, research = self._fresh_first_turn(
            "do you have a recipe for pancakes?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_adjective_mirror(self):
        result, research = self._fresh_first_turn(
            "what color is your car?")
        self.assertEqual(research, [])
        # The anchor test mirrors too: a world fact in
        # the same dress keeps its lookup.
        result, research = self._fresh_first_turn(
            "what color is your country's flag?")
        self.assertEqual(
            research, ["what color is your country's flag?"])

    def test_classifier_level(self):
        for q in ("do you have a car?",
                  "do you own a car?",
                  "have you got a car?"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_assistant_question(q), q)
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"),
                    q)


# ----------------------------------------------------------------------
# FIX A3 — relationship possessives, both directions
# ----------------------------------------------------------------------
class TestGate11RelationshipPossessives(_AgentCase):
    def test_gate_failure_never_researches(self):
        result, research = self._fresh_first_turn(
            "who's your best friend?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_assistant_relationship_family(self):
        for q in ("who's your girlfriend?",
                  "who's your partner?",
                  "do you have a girlfriend?",
                  "do you have a best friend?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_user_mirror_family(self):
        for q in ("who's my best friend?",
                  "what's my best friend?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_world_your_discriminator_still_researches(self):
        # "your country" is not an assistant fact in any
        # dress (v1.2.13's pinned control).
        result, research = self._fresh_first_turn(
            "what is the capital of your country?")
        self.assertEqual(
            research, ["what is the capital of your country?"])


if __name__ == "__main__":
    unittest.main()
