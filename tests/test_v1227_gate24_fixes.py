"""v1.2.27 — gate #24's Claim A prescription.

FIX A1 (openers, any argument order): A21's
construction heard the act ENDING at the second
person and the ditransitive with a listed
object, and gate #24 swapped the arguments —
the INDIRECT-OBJECT order ("can I DROP YOU a
line sometime?", "can I SEND YOU a text?"),
where the assistant stands before the thing
sent, and the OPINION ask ("can I GET YOUR
TAKE on something?"), where what is requested
is the assistant's judgment itself. The
ditransitive frame now hears ANY verb + you +
an INDEFINITE object (the article is the
indefiniteness — the slot is open), and the
opinion frame hears get / have + your + a
judgment noun. The discriminator is unchanged
and structural: "can I drop my car off at the
shop?" has no second person in any chair.

FIX A2 (amounts CLOSED by construction): three
rounds of verb lists — earn verbs, money-out
verbs, the preposition construction — and gate
#24 still walked the same first-person amount
past all three: "how much did I PUT TOWARD the
rent?", "how much did I HAND OVER TO the
landlord?", "how much did I SAVE this month?"
The amount is carried by the SUBJECT and the
amount shape: "how much did / have / do I
<anything>" claims, the verb slot genuinely
open (the suite pins a nonsense verb with no
preposition at all). The discriminator is the
subject: "how much did Drew save?" and "how
much DOES a plane ticket cost?" keep their
lookups.

FIX A3 (contests completed): the TRAIT count
("who's GOT MORE patience, you or me?"), the
FUTURE contest ("who's GONNA WIN, me or this
double shift?"), the POSSESSIVE chair ("my
cooking vs Drew's — who's better?"), and
the comparative tails join the splitter's
protected-tail set for contest hosts. The
discriminator holds by the chairs: "Denver vs
OKC — which is bigger?" and "the Chiefs vs
the Bills — who's better?" seat two world
parties and research.

FIX A4 (count durations, any anchor dress):
P13d heard the break anchor bare, and gate
#24 wore it with its "next" — "how many hours
till my NEXT break?" The schedule-event
anchors now claim with or without "next", in
the break frames and in P13c's next-anchor
frame alike. Serving is unchanged: the
pattern names no break, so the claim is the
bar and the lane answers honestly.

FIX A5 (small families by construction):
(a) assistant-knowledge — "do you know my
<noun>" claims with the possessive deciding
(P10's rule: a world anchor keeps its
lookup); "do you know the store's hours?"
names no "my" and researches. (b) recall
completed — "when did I <verb>" and "what
did I <verb>" over the user's own past claim
as one construction (start-events and
experience recall are the same dress).
(c) possessive comparisons — "is my <thing>
<comparative> than yours?" claims; "is Denver
bigger than OKC?" researches. (d) senses
completed — can / could you + ANY sense verb
claims (the assistant's own perception is
never web data); "can you see IF the store
is open?" wears see as a check-verb and
keeps its lookup. (e) appearance — "how do
I look" / "do I look" claim; the how-to
dress "how do I look UP …" is fenced off.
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


class TestOpenersAnyArgumentOrder(_AgentCase):
    """FIX A1 — the opener claims in the
    indirect-object order and the opinion-ask
    dress, not only ending at the second
    person."""

    def test_gate24_failures_claim(self):
        for q in (
                "can I drop you a line sometime?",
                "can I send you a text?",
                "can I get your take on something?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_indirect_object_dresses_claim(self):
        for q in (
                "can I send you a note?",
                "can I drop you a heads-up?",
                "can I shoot you a message?",
                "may I send you a text?",
                "let me drop you a line"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_opinion_ask_dresses_claim(self):
        for q in (
                "can I get your opinion on this?",
                "can I get your thoughts on "
                "something?",
                "can I have your take on this?",
                "could I get your input on "
                "something?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_no_assistant_audience_researches(self):
        # No second person in any chair: the
        # world keeps its lookup.
        self.assertResearch(
            "can I drop my car off at the shop?")
        self.assertResearch(
            "can I pick up my order early?")
        self.assertResearch(
            "can I get a refund at Walmart?")

    def test_embedded_question_keeps_its_path(self):
        self.assertResearch(
            "can I ask you what time the store "
            "closes?")


class TestAmountsClosedByConstruction(_AgentCase):
    """FIX A2 — the first-person amount claim
    is the subject + the amount shape; the verb
    slot is genuinely open."""

    def test_gate24_failures_claim(self):
        for q in (
                "how much did I put toward the "
                "rent?",
                "how much did I hand over to the "
                "landlord?",
                "how much did I save this month?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_nonsense_verb_claims_by_construction(self):
        # No preposition, no target, a verb that
        # does not exist: the subject and the
        # amount shape are the whole claim.
        self.assertChat("how much did I floob "
                        "this month?")
        self.assertChat("how much did I floob "
                        "on groceries?")

    def test_amount_dresses_claim(self):
        for q in (
                "how much did I drop on groceries?",
                "how much did I shell out for the "
                "car?",
                "how much have I saved this year?",
                "how much do I put toward rent "
                "each month?",
                "how much did I hand the landlord "
                "this month?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_third_party_discriminators_research(self):
        self.assertResearch("how much did Drew "
                            "save?")
        self.assertResearch("how much did he "
                            "spend at the store?")
        self.assertResearch("how much did the "
                            "store make last night?")

    def test_does_subject_discriminator_researches(self):
        self.assertResearch("how much does a "
                            "plane ticket cost?")
        self.assertResearch("how much does a "
                            "2001 CR-V weigh?")


class TestContestsCompleted(_AgentCase):
    """FIX A3 — trait counts, future contests,
    the possessive chair, and comparative tails
    protected in the splitter."""

    def test_gate24_failures_claim(self):
        for q in (
                "my cooking vs Drew's — who's "
                "better?",
                "who's got more patience, you or "
                "me?",
                "who's gonna win, me or this "
                "double shift?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_trait_and_future_dresses_claim(self):
        for q in (
                "who's got more cats, me or my "
                "brother?",
                "who's gonna lose, me or the "
                "alarm clock?",
                "who will win, me or Monday?",
                "who's better, me or Drew?",
                "who's more stubborn, me or my "
                "dad?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_possessive_chair_dresses_claim(self):
        for q in (
                "my cooking vs Drew's — who "
                "wins?",
                "my car vs your car — who's "
                "faster?",
                "my team vs yours — who you "
                "got?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_contest_discriminators_research(self):
        # Two world parties in the chairs: the
        # tail keeps its lookup in every dress.
        self.assertResearch(
            "the Chiefs vs the Bills — who "
            "wins?")
        self.assertResearch(
            "the Chiefs vs the Bills — who's "
            "better?")
        self.assertResearch(
            "Denver vs OKC — which is bigger?")
        self.assertResearch(
            "who's winning, the Thunder or the "
            "Lakers?")

    def test_lookup_riding_a_vs_opening_extracts(self):
        self.assertResearch(
            "me vs the night — what's the "
            "capital of France?")
        self.assertResearch(
            "my cooking vs Drew's — what's "
            "the capital of France?")


class TestCountDurationAnchors(_AgentCase):
    """FIX A4 — a user's-own schedule anchor
    claims with or without its "next"."""

    def test_gate24_failure_claims(self):
        self.assertChat("how many hours till my "
                        "next break?")

    def test_anchor_dresses_claim(self):
        for q in (
                "how many minutes till my next "
                "break?",
                "how many hours until my next "
                "lunch?",
                "how long till my next break?",
                "how many minutes till my "
                "break?",
                "how many days till my next day "
                "off?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_anchor_discriminator_researches(self):
        self.assertResearch("how many hours "
                            "until the store "
                            "opens?")


class TestAssistantKnowledge(_AgentCase):
    """FIX A5a — "do you know my <noun>" is the
    assistant's knowledge of the user; the
    possessive decides."""

    def test_gate24_failure_claims(self):
        self.assertChat("do you know my order "
                        "at FreshMart?")

    def test_knowledge_dresses_claim(self):
        for q in (
                "do you know my favorite color?",
                "do you know my usual order?",
                "do you know my cats' names?",
                "do you even know my name?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_discriminators_research(self):
        # No "my": the fact is the world's.
        self.assertResearch("do you know the "
                            "store's hours?")
        # A world anchor after "my" keeps its
        # lookup, exactly as in P10.
        self.assertResearch("do you know my "
                            "country's capital?")


class TestRecallCompleted(_AgentCase):
    """FIX A5b — the first-person past frame
    itself claims: start-events and experience
    recall are one construction."""

    def test_gate24_failures_claim(self):
        for q in (
                "when did I start this job?",
                "when did I get this car?",
                "what did I dream about last "
                "night?",
                "what did I eat yesterday?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_recall_dresses_claim(self):
        for q in (
                "when did I move to Denver?",
                "when did I buy this car?",
                "when did I first meet Drew?",
                "what did I do last weekend?",
                "what did I have for dinner "
                "yesterday?",
                "when's the last time I took a "
                "day off?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_third_party_discriminators_research(self):
        self.assertResearch("when did the store "
                            "open?")
        self.assertResearch("what did Drew "
                            "eat yesterday?")


class TestPossessiveComparisons(_AgentCase):
    """FIX A5c — the user's thing against the
    assistant's counterpart is a comparison
    between the pair's own estates."""

    def test_gate24_failure_claims(self):
        self.assertChat("is my car older than "
                        "yours?")

    def test_comparison_dresses_claim(self):
        for q in (
                "is my phone newer than yours?",
                "is my job harder than your job?",
                "is my car older than your car?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_discriminator_researches(self):
        self.assertResearch("is Denver bigger "
                            "than OKC?")
        self.assertResearch("is the CR-V older "
                            "than the Pilot?")


class TestSensesCompleted(_AgentCase):
    """FIX A5d — can / could you + any sense
    verb is a question about the assistant's
    own perception."""

    def test_gate24_failures_claim(self):
        for q in (
                "can you smell what I'm cooking?",
                "can you taste this?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_sense_dresses_claim(self):
        for q in (
                "can you hear me?",
                "can you see me?",
                "can you feel that?",
                "could you smell that from "
                "there?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_see_if_discriminator_researches(self):
        # "See" as a check-verb wears a world
        # fact as its object: the lookup stands.
        self.assertResearch("can you see if the "
                            "store is open?")


class TestAppearance(_AgentCase):
    """FIX A5e — the user's appearance, asked
    of the assistant, is the pair's judgment
    to make."""

    def test_gate24_failures_claim(self):
        for q in (
                "how do I look in this?",
                "do I look tired?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_appearance_dresses_claim(self):
        for q in (
                "how do I look today?",
                "do I look okay?",
                "do I look like I slept?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_how_to_discriminator_researches(self):
        # The how-to dress wears look as a
        # search verb: it is a lookup, fenced
        # off by name.
        self.assertResearch("how do I look up "
                            "the store's hours?")
