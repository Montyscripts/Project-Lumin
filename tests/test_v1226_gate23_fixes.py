"""v1.2.26 — gate #23's Claim A prescription.

FIX A1 (openers by CONSTRUCTION): A21 heard the
opener's literal verbs, and three gates in a row
walked the same ask one verb past the list —
#21 the bare forms, #22 the idiom and honesty
dresses, #23 the phrasal dresses ("can I BOUNCE
SOMETHING OFF YOU?", "can I RUN AN IDEA BY
YOU?"). The claim was never the verb: it is a
permission opener (can / may I, mind if I, let
me) plus a communicative act whose verb phrase
ENDS AT THE SECOND PERSON — the assistant is
the act's audience or endpoint — with any verb
and any object in between, plus the
ditransitive dress (any verb + you + an
indefinite object: "can I shoot you a
question?"). The discriminator is structural:
"can I bounce a check at this bank?" has no
second-person endpoint and researches, and an
opener followed by a full embedded clause
("can I ask you what time the store closes?")
does not end at the second person, so the
embedded question keeps its own path.

FIX A2 (money-out by CONSTRUCTION): P1f's
money-out frame named its verbs (spend / pay /
owe), and gate #23 walked the same amount out
on verbs no list would have written first —
"how much did I DROP on groceries?", "how much
did I SHELL OUT for the car?" Money-out is
carried by the preposition and its target: how
much + a first-person auxiliary + ANY verb
phrase + on / for / at + a target. The verb
slot is genuinely open — this suite pins a
nonsense verb ("how much did I floob on
groceries?") claiming by the same construction.
The discriminator stays the subject: "how much
did Drew drop on groceries?" researches.

FIX A3 (contest vs-dress + tail protection):
A13's contest dress heard the pair opening the
turn with an 's/is tail ("me vs the night —
who's up?"), and gate #23 walked the same
contest with the pair standing second and a
BARE tail — "me vs Monday — who wins?" — whose
tail the splitter then carved off and
researched standalone. The claim now covers
the vs-frame with a first- or second-person
party in either chair, closed by any contest
tail (who's winning / who wins / who you got),
and the splitter's contest guard covers the
same dresses: a bare contest tail whose host
turn is a user/assistant contest is never a
standalone lookup. The discriminator is
unchanged: "the Chiefs vs the Bills — who
wins?" seats two world parties and researches.
"""

import io
import json
import os
import re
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
    parse_user_profile, personal_facts_answer)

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

    def fake_generate(prompt, system_instruction, model,
                      **kwargs):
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

    def assertChat(self, q):
        result, research = self._fresh_first_turn(q)
        self.assertEqual(research, [], q)
        self.assertNotEqual(result, RESEARCH_SENTINEL, q)
        return result

    def assertResearch(self, q):
        result, research = self._fresh_first_turn(q)
        self.assertTrue(research, q)
        return result



class TestOpenersByConstruction(_AgentCase):
    """FIX A1 — the permission opener keyed on
    its construction: the verb phrase ends at
    the second person, any verb, any object."""

    def test_gate23_failures_claim(self):
        for q in (
                "can I bounce something off you?",
                "can I run an idea by you?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_ends_at_you_dresses_claim(self):
        for q in (
                "can I run something past you?",
                "can I float an idea by you?",
                "can I bounce an idea off you?",
                "can I vent to you?",
                "may I run something by you?",
                "mind if I run something by you?",
                "let me run an idea by you",
                "let me bounce something off you"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_fresh_verbs_claim_by_construction(self):
        # Verbs no opener list would have written
        # first: the slot is open because the
        # endpoint, not the verb, is the claim.
        for q in (
                "can I slide a question by you?",
                "can I toss an idea at you?",
                "can I float something past you?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_ditransitive_dresses_claim(self):
        for q in (
                "can I shoot you a question?",
                "can I send you a message?",
                "let me ask you something"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_no_second_person_endpoint_researches(self):
        # The discriminator is structural: no
        # second-person endpoint, no claim.
        self.assertResearch(
            "can I bounce a check at this bank?")
        self.assertResearch(
            "can I pick up my order early?")
        self.assertResearch(
            "can I get a refund at Walmart?")

    def test_embedded_question_keeps_its_path(self):
        # The phrase does not END at the second
        # person when a full clause follows it:
        # the embedded lookup keeps its own path.
        self.assertResearch(
            "can I ask you what time the store "
            "closes?")


class TestMoneyOutByConstruction(_AgentCase):
    """FIX A2 — first-person amounts out, keyed
    on the preposition and its target, the verb
    slot genuinely open."""

    def test_gate23_failures_claim(self):
        for q in (
                "how much did I drop on groceries?",
                "how much did I shell out for the car?",
                "how much did I drop on gas this week?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_nonsense_verb_claims_by_construction(self):
        # The verb slot is not a list: a verb that
        # does not exist claims by the same
        # preposition-and-target construction.
        self.assertChat(
            "how much did I floob on groceries?")

    def test_money_out_dresses_claim(self):
        for q in (
                "how much did I fork over for rent?",
                "how much did I blow on games?",
                "how much have I been spending on "
                "groceries?",
                "how much do I shell out for the car "
                "each month?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_third_party_discriminators_research(self):
        self.assertResearch(
            "how much did Drew drop on groceries?")
        self.assertResearch(
            "how much did he spend at the store?")
        self.assertResearch(
            "how much did the store make last night?")

    def test_world_amount_discriminator_researches(self):
        self.assertResearch(
            "how much does a plane ticket to Denver "
            "cost?")


class TestContestVsDressAndTailGuard(_AgentCase):
    """FIX A3 — the vs-frame claims with the pair
    in either chair and any contest tail, and the
    splitter never researches the bare tail of a
    user/assistant contest."""

    def test_gate23_failure_claims(self):
        self.assertChat("me vs Monday — who wins?")

    def test_vs_dresses_claim(self):
        for q in (
                "Monday vs me — who wins?",
                "me vs Monday — who you got?",
                "you vs the night — who wins?",
                "the night vs you — who's winning?",
                "me vs my brother — who you got?",
                "me vs the night — who's up?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_contest_discriminators_research(self):
        # Both parties are world entities: a real
        # score is a world fact in either dress.
        self.assertResearch(
            "the Chiefs vs the Bills — who wins?")
        self.assertResearch(
            "who's winning, the Thunder or the "
            "Lakers?")

    def test_lookup_riding_a_vs_opening_extracts(self):
        # The guard protects the contest's own
        # tail only: a genuine lookup clause in a
        # vs turn still researches.
        self.assertResearch(
            "me vs the night — what's the capital "
            "of France?")
