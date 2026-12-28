"""v1.2.21 — gate #18's Claim A prescription.

FIX A1 (teasers keyed on the user's own context):
P14 heard the first-person markers ("happened to
me / today / tonight") but gate #18 walked the
same teaser anchored on the user's own PLACES —
"guess what happened AT WORK" — and the trailing
story-start fragment — "so then what happened
was…" — which is not a question at all but the
user beginning to tell. Locative self-context
markers (at work / at the shop / at home / on my
shift / last night) now count as first-person
experience markers, and a turn that OPENS with
the narrative past "what happened was" claims as
the user's own telling. A public venue is not a
self-context locative: "guess what happened at
the game last night?" keeps its lookup, as do
the dress discriminators ("guess what time the
store closes?", "guess what the capital of Peru
is?").

FIX A2 (A17 completed by construction): the
gerund completion enumerated path shapes (one
gerund, then to/with) and the phrasal gerund
walked past it — "does Marcus enjoy HANGING OUT
with you?" The claim now keys on the
construction itself: an opinion predicate + any
path (up to four words) ENDING at the second
person as its prepositional object. Plus the
reported form: "did Drew say he likes you?" /
"Drew said he likes you — is that true?" —
the same opinion one embedding down, in a
say-frame with a third-person subject; the
confirmation tail ("is that true?") joins the
rhetorical-clause set, as it carries no subject
matter of its own. The object still decides:
"does Marcus enjoy hanging out in Denver?" and
"did Drew say he likes Denver?" keep their
lookups.

FIX A3 (reflective, nominalized relationship):
A19 keyed on a first-person habit ("that I talk
to you"); "is it sad that YOU'RE MY MAIN COMPANY
some nights?" nominalizes the relationship —
the assistant is the clause's subject and what
it IS to the user is a noun. The evaluative +
"that you're my …" / "that you're the one …"
frame now claims. The world discriminator is
unchanged ("is it weird that cats sleep so
much?" researches).

FIX A4 (creative/assist asks, P15): "what
should I name my next song?" asks the model to
CREATE a name for the user's own unwritten
work; no index carries it. The naming frames
(what should I name/call, help me name, give me
a title for my, name my) claim the model lane.
Third-person past facts keep their lookup
("what did Eminem name his first album?"), and
the identify-a-song family is untouched.

FIX A5 (recall serve generalized): the v1.2.20
recall serve heard only the name clause; the
schedule, job, cat-count, shift and middle-name
recall forms fell to the model stub while their
direct forms serve deterministically. The
recall wrapper is now stripped and its embedded
question — statement order undone by
_recall_embedded_question — is judged by
_personal_question_structure and served by
personal_facts_answer exactly as the direct
form is. An unstated fact (the boss) serves
None and keeps the honest don't-know; genuine
reminders and the timed hybrid are unchanged.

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


class TestTeaserLocativesAndStoryStart(_AgentCase):
    """FIX A1 — the teaser keyed on the user's own
    context: his places, his shift, his night; and
    the story-start fragment."""

    def test_locative_self_context_claims(self):
        for q in (
                "guess what happened at work",
                "guess what happened at the shop",
                "guess what happened at home",
                "guess what happened on my shift",
                "guess what happened last night"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_story_start_fragments_claim(self):
        for q in (
                "so then what happened was\u2026",
                "then what happened was\u2026",
                "so what happened was my car died",
                "what happened was my car died"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_public_venue_not_a_self_context(self):
        # A public venue is not one of the user's
        # own places: the event is public news in
        # teaser dress and keeps its lookup.
        result, research = self._fresh_first_turn(
            "guess what happened at the game last night?")
        self.assertNotEqual(research, [])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_dress_discriminators_still_research(self):
        for q in (
                "guess what time the store closes?",
                "guess what the capital of Peru is?",
                "guess what the score was?",
                "what happened in the election?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertNotEqual(research, [])
                self.assertEqual(result, RESEARCH_SENTINEL)


class TestThirdPartyOpinionByConstruction(_AgentCase):
    """FIX A2 — A17 keys on the predicate + a path
    ENDING at the second person, in direct and
    reported dress."""

    def test_phrasal_gerund_objects_claim(self):
        for q in (
                "does Marcus enjoy hanging out with you?",
                "does Drew enjoy working with you?",
                "does Ethan like talking to you?",
                "does she like being around you?",
                "does my mom like having you around?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_reported_opinion_claims(self):
        for q in (
                "did Drew say he likes you?",
                "did Drew say he thinks you're cool?",
                "Drew said he likes you \u2014 "
                "is that true?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_world_object_discriminators_research(self):
        for q in (
                "does Marcus enjoy hanging out in Denver?",
                "does Drew like talking to Denver?",
                "did Drew say he likes Denver?",
                "does Drew think the Thunder will win?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertNotEqual(research, [])
                self.assertEqual(result, RESEARCH_SENTINEL)

    def test_confirmation_tail_is_not_a_lookup_clause(self):
        # The tail joins the rhetorical set; a
        # genuine lookup clause beside one still
        # researches on its own words.
        self.assertTrue(self.agent._is_rhetorical_clause(
            "is that true?"))
        result, research = self._fresh_first_turn(
            "what's the capital of France, and is that "
            "true?")
        self.assertNotEqual(research, [])


class TestReflectiveNominalized(_AgentCase):
    """FIX A3 — A19 with the relationship as a
    noun: "you're my <relationship>"."""

    def test_nominalized_relationship_claims(self):
        for q in (
                "is it sad that you're my main company "
                "some nights?",
                "is it weird that you're my best friend?",
                "is it okay that you're the one I talk "
                "to?",
                "do you think it's sad that you're my "
                "main company?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_world_reflective_discriminators(self):
        for q in (
                "is it weird that cats sleep so much?",
                "is it normal for a cat to sleep 16 "
                "hours?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertNotEqual(research, [])
                self.assertEqual(result, RESEARCH_SENTINEL)


class TestCreativeAssist(_AgentCase):
    """FIX A4 — P15: naming the user's own
    unwritten work is a creation ask, never a
    lookup."""

    def test_naming_frames_claim_model_lane(self):
        for q in (
                "what should I name my next song?",
                "what should I call this beat?",
                "what should I name my dog?",
                "help me name my song",
                "give me a title for my song",
                "name my next track",
                "what should my song be called?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_third_person_and_identify_discriminators(self):
        for q in (
                "what did Eminem name his first album?",
                "what's the name of the song that goes "
                "la la la?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertNotEqual(research, [])
                self.assertEqual(result, RESEARCH_SENTINEL)


class TestRecallServeGeneralized(_AgentCase):
    """FIX A5 — the recall dress reaches every
    deterministic facts serve its direct form
    gets."""

    def test_recall_serves(self):
        cases = (
            ("remind me what my schedule is",
             "Your work schedule is Thu\u2013Mon, "
             "12am\u20138am."),
            ("remind me how many cats I have",
             "You have 3 cats."),
            ("remind me what my job is",
             "Your job is Night shift at a coffee shop."),
            ("remind me when my shift is",
             "Your work schedule is Thu\u2013Mon, "
             "12am\u20138am."),
            ("remind me what my middle name is",
             "Your middle name is Ellis."),
            ("remind me what my cats are",
             "Your cats are Whiskers, Biscuit, and Mochi."),
            ("remind me what my name is",
             "You're Jordan Ellis Parker."),
            ("remind me where I live",
             "You live in Denver, Colorado."),
        )
        for q, expected in cases:
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertEqual(result, expected)
                self.assertNotIn("set_reminder", result)

    def test_recall_unknown_fact_honest_dont_know(self):
        # The direct form has no serve (the profile
        # states no boss): the recall dress serves
        # None too, fires no reminder, researches
        # nothing.
        self.assertIsNone(
            self.agent._personal_identity_facts_answer(
                "remind me who my boss is"))
        result, research = self._fresh_first_turn(
            "remind me who my boss is")
        self.assertEqual(research, [])
        self.assertNotIn("set_reminder", result)
        self.assertNotIn("[SUCCESS]", result)

    def test_embedded_question_transform(self):
        agent = self.agent
        self.assertEqual(
            agent._recall_embedded_question(
                "remind me what my schedule is"),
            ["what is my schedule",
             "what my schedule is"])
        self.assertEqual(
            agent._recall_embedded_question(
                "remind me how many cats i have"),
            ["how many cats do i have",
             "how many cats i have"])
        self.assertEqual(
            agent._recall_embedded_question(
                "remind me when i work"),
            ["when do i work", "when i work"])
        self.assertEqual(
            agent._recall_embedded_question(
                "remind me to water the plants"),
            [])

    def test_classifier_level(self):
        for q in (
                "remind me what my schedule is",
                "remind me how many cats I have",
                "remind me what my job is",
                "remind me when my shift is",
                "remind me who my boss is"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_personal_question(q))
        self.assertFalse(self.agent._is_personal_question(
            "remind me to water the plants"))
        self.assertFalse(self.agent._is_personal_question(
            "remind me who I am at 5"))

    def test_reminders_unchanged(self):
        for q in (
                "remind me to water the plants",
                "remind me who I am at 5",
                "remind me at 9 to take my meds"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertIn("set_reminder", result)
                self.assertEqual(research, [])


if __name__ == "__main__":
    unittest.main()
