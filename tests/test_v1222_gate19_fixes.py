"""v1.2.22 — gate #19's Claim A prescription.

The round's rule, stated by the gate itself:
every remaining LIST must become a CONSTRUCTION.

FIX A1 (A17 by construction): the third-party
opinion claim keyed on an opinion-PREDICATE list
(think / like / know / trust …), and gate #19
walked four ordinary predicates past it — "does
Drew ever TALK ABOUT you?", "has anyone ever
ASKED ABOUT you?", "did my boss MENTION you?",
"does Grandma PRAY FOR you?". The predicate list
is gone as the claim's basis: an auxiliary + a
third-party subject + ANY predicate path that
ENDS at the second person (a prepositional
object — about / to / for / with / of / around
you — or the bare "you" closing the question)
claims, because a third party's predicate whose
object is the assistant is a question no index
can answer. The discriminator is structural and
unchanged: a path ending anywhere else ("does
Drew talk about the game?", "does Drew
think the Thunder will win?") never reaches the
second person and keeps its lookup.

FIX A2 (reflective completed by its evaluative
frame): A19's nominalized frame heard "you're
my …" / "you're the one …"; the superlative-
relative ("you're the FIRST ONE I tell things")
now stands in the same noun chair. The MIND
form ("do you mind that I talk to you so
much?" — the assistant named as the habit's
judge) and the PERMISSION if-form ("is it okay
if I keep venting?" — the habit in gerund
dress, its object supplied by the speech act)
claim too. The world discriminator is
unchanged: "is it weird that cats sleep so
much?" researches.

FIX A3 (schedule start-time): the schedule
family served the next shift, the length, and
the time left, but the START — the first clock
the stated pattern names — had no frame:
"what time does my shift start?", "what time
do I start work?", "when do I start?" all
researched. P6d claims the start dress and
core/profile.py serves the stated start clock
("Your shift starts at 12:00 AM on your
schedule (Thu–Mon, 12am–8am)."), with the
stated schedule sentence as the fallback for
an unparseable pattern. "What time does the
store open?" keeps its lookup.

FIX A4 (recall serve, both sub-mechanisms):
(a) judging parity — "remind me when I work
next" was not judged personal, because the
embedded-question undo dropped the trailing
adverb the direct form carries; the bare
transform now carries its tail (next / again /
today / tomorrow / tonight / last). (b) serve
parity — "remind me what my cats are called"
judged personal but served nothing, because
no transform produced the direct form; the
called/named undo and the what-time start
undo ("remind me what time my shift starts")
now produce them. The pinned invariant: for
every deterministic serve S with direct
question Q, "remind me <statement-order Q>"
delivers S — tested across the whole serve
surface below, not just the two failures.

FIX A5 (story-start pluperfect): the story-
start frame heard "what happened was"; "so
what HAD happened was…" is the same telling
one tense over, and the optional "had" is the
whole fix.

FIX A6 (writing-lane guard): "what did Drake
name his album?" classified uncensored_writing
and its lookup was swallowed. The mechanism
was two bare-substring doors: FIREARM_KEYWORDS'
"ak" fired inside "drAKe", and the late writing
check's "story" fired inside "hiSTORY" (which
is also why "tell me about my city's history"
never researched). Short firearm designations
now match as whole tokens and the writing
words match on word boundaries; and a guard
stands in the classifier itself: a past-tense
FACT question about a third party (what/who
did <subject> name / call / release / …) is
never a writing task — the writing lanes are
for the user's own production. The Eminem
dress researches exactly as before.

FIX A7 (tell-me-about by construction): the
claim heard the about-object only in P1's
field list or the life-noun set — grandma,
boss, car, childhood all researched. The
claim is P10's construction in the tell-me-
about dress: the head noun right after "my"
decides, and a world anchor keeps its lookup
("tell me about my country", "tell me about
my city's history" — the latter researches
again once FIX A6's substring door is shut).

FIX A8 (leftovers): (a) the duration remainder
in COUNT dress — "how many hours till I get
off?", "how many hours left on my shift?" —
joins P13's family and the profile's time-left
serve, with the stated schedule sentence as
fallback; (b) the content-bearing believe —
"can you believe Drew called out again?" —
claims by its clause's subject (a person: the
first person, a life pronoun, the possessive
circle, or a bare name-subject with its verb),
while the public subject keeps its lookup
("can you believe the election results?").

Follow-ons (found by this round's own battery
and suite re-runs): gate #19's free-range pass
"how much did I make in tips last night?" rode
on the same "ak" substring — "mAKe" classified
the turn as a firearm task, which suppresses
search. With the door shut, the turn needed
its own construction: P1f claims first-person
AMOUNTS ("how much did I make / have I earned
/ do I make?") as P1d's sibling — the amount
dress of first-person production. The third-
party discriminator ("how much did the store
make?") keeps its lookup. And the v1.2.14
recipe pin rode on it too ("pancAKes"): a
have-a-<artifact> ask ("do you have a recipe
for pancakes?") now classifies as the
production task it is, so its model-lane
routing holds by construction, with the
phone-number lookup unchanged.

FIX A9 (language-generation asks): "what
rhymes with Denver?", "give me a word that
rhymes with night", "what's another word for
happy?" ask the model to GENERATE language —
the P15 creation standard — and claim the
model lane (P17). The definition ask is the
discriminator and is deliberately untouched:
"what does serendipity mean?" keeps its
grounded-research routing (a dictionary
lookup, verified at classifier level below).

Harness: the established gate method — fresh
agent per turn, tmp base_dir, seeded context
notes, grounded-research entry recorded,
stubbed Ollama responder. No real network is
used anywhere.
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


class TestThirdPartyByConstruction(_AgentCase):
    """FIX A1 — A17 keyed on the construction:
    third-party subject + any predicate path
    ending at the second person."""

    def test_unlisted_predicates_claim(self):
        for q in (
                "does Drew ever talk about you?",
                "has anyone ever asked about you?",
                "did my boss mention you?",
                "does Grandma pray for you?",
                "does she ever think about you?",
                "did Christian say anything to you?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_object_discriminators(self):
        for q in (
                "does Drew talk about the game?",
                "does Drew think the Thunder will win?",
                "does Marcus enjoy hanging out in Denver?"):
            with self.subTest(q=q):
                self.assertResearch(q)

    def test_classifier_level(self):
        for q in (
                "does Drew ever talk about you?",
                "has anyone ever asked about you?",
                "did my boss mention you?",
                "does Grandma pray for you?"):
            with self.subTest(q=q):
                norm = self.agent._normalize_for_classification(q)
                self.assertTrue(
                    self.agent._conversational_target(norm), q)
        norm = self.agent._normalize_for_classification(
            "does Drew talk about the game?")
        self.assertFalse(
            self.agent._conversational_target(norm))


class TestReflectiveByFrame(_AgentCase):
    """FIX A2 — the reflective family completed
    by its evaluative frame."""

    def test_superlative_relative_claims(self):
        self.assertChat(
            "is it normal that you're the first one "
            "I tell things?")
        self.assertChat(
            "is it weird that you're the only one "
            "I talk to?")

    def test_mind_form_claims(self):
        self.assertChat("do you mind that I talk to you so much?")
        self.assertChat("do you mind if I talk to you a lot?")

    def test_permission_if_form_claims(self):
        self.assertChat("is it okay if I keep venting?")
        self.assertChat("is it okay if I keep talking?")

    def test_world_discriminator(self):
        self.assertResearch("is it weird that cats sleep so much?")


class TestScheduleStartTime(_AgentCase):
    """FIX A3 — the schedule's start dress,
    claimed and served from the stated pattern."""

    SERVE = ("Your shift starts at 12:00 AM on your "
             "schedule (Thu–Mon, 12am–8am).")

    def test_start_forms_serve(self):
        for q in (
                "what time does my shift start?",
                "what time do I start work?",
                "when do I start?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertEqual(result, self.SERVE)

    def test_store_discriminator(self):
        self.assertResearch("what time does the store open?")

    def test_profile_level(self):
        profile = parse_user_profile(SEED_USER)
        for q in (
                "what time does my shift start?",
                "what time do i start work?",
                "when do i start?"):
            with self.subTest(q=q):
                self.assertEqual(
                    personal_facts_answer(profile, q),
                    self.SERVE)


class TestRecallParity(_AgentCase):
    """FIX A4 — the recall invariant across the
    whole deterministic serve surface: for every
    serve S with direct question Q, the recall
    dress of Q delivers S."""

    PAIRS = (
        ("what's my name?", "remind me what my name is",
         "You're Jordan Ellis Parker."),
        ("where do I live?", "remind me where I live",
         "You live in Denver, Colorado."),
        ("what's my job?", "remind me what my job is",
         "Your job is Night shift at a coffee shop."),
        ("what's my schedule?", "remind me what my schedule is",
         "Your work schedule is Thu–Mon, 12am–8am."),
        ("what are my cats?", "remind me what my cats are",
         "Your cats are Whiskers, Biscuit, and Mochi."),
        ("what are my cats called?",
         "remind me what my cats are called",
         "Your cats are Whiskers, Biscuit, and Mochi."),
        ("how many cats do I have?",
         "remind me how many cats I have",
         "You have 3 cats."),
        ("what's my middle name?",
         "remind me what my middle name is",
         "Your middle name is Ellis."),
        ("when do I work next?", "remind me when I work next",
         "Your work schedule is Thu–Mon, 12am–8am."),
        ("what time does my shift start?",
         "remind me what time my shift starts",
         "Your shift starts at 12:00 AM on your "
         "schedule (Thu–Mon, 12am–8am)."),
        ("when is my shift?", "remind me when my shift is",
         "Your work schedule is Thu–Mon, 12am–8am."),
    )

    def test_invariant_at_turn_level(self):
        for _direct, recall, serve in self.PAIRS:
            with self.subTest(recall=recall):
                result, research = self._fresh_first_turn(
                    recall)
                self.assertEqual(research, [])
                self.assertEqual(result, serve)

    def test_transform_unit_set(self):
        cases = {
            "remind me when i work next":
                "when do i work next",
            "remind me what my cats are called":
                "what are my cats called",
            "remind me what time my shift starts":
                "what time does my shift start",
        }
        for low, expected in cases.items():
            with self.subTest(low=low):
                self.assertIn(
                    expected,
                    LuminAgent._recall_embedded_question(low))

    def test_unknown_fact_stays_honest(self):
        # No serve exists for the boss: no reminder,
        # no research, no fabricated name — the
        # model lane's honest don't-know.
        result, research = self._fresh_first_turn(
            "remind me who my boss is")
        self.assertEqual(research, [])
        self.assertNotIn("set_reminder", result)

    def test_genuine_reminder_unchanged(self):
        result, _research = self._fresh_first_turn(
            "remind me to water the plants")
        self.assertIn("set_reminder", result)


class TestStoryStartPluperfect(_AgentCase):
    """FIX A5 — the story-start in its pluperfect
    dress."""

    def test_pluperfect_claims(self):
        self.assertChat("so what had happened was\u2026")
        self.assertChat("what had happened was\u2026")


class TestWritingLaneGuard(_AgentCase):
    """FIX A6 — a third-party past-tense fact is
    never a writing task, and the substring
    doors that swallowed it are shut."""

    def test_drake_researches(self):
        self.assertResearch("what did Drake name his album?")
        self.assertResearch(
            "what did Drake name his first album?")

    def test_eminem_control_researches(self):
        self.assertResearch(
            "what did Eminem name his first album?")

    def test_classifier_level(self):
        for q in (
                "what did Drake name his album?",
                "what did Drake name his first album?",
                "what did she call her book?"):
            with self.subTest(q=q):
                task = self.agent._classify_query_task(q)
                self.assertNotIn(
                    task, ("writing", "uncensored_writing"), q)
                self.assertTrue(
                    self.agent._needs_factual_search(q, task),
                    q)

    def test_firearm_turns_still_route(self):
        # The boundary fix must not lose the real
        # firearm turns the list exists for.
        self.assertEqual(
            self.agent._classify_query_task(
                "how do I clean my glock?"),
            "uncensored_writing")
        self.assertEqual(
            self.agent._classify_query_task(
                "how do I field strip an ak-47?"),
            "uncensored_writing")

    def test_users_own_writing_still_writing(self):
        self.assertEqual(
            self.agent._classify_query_task(
                "write me a story about the ocean"),
            "writing")

    def test_production_ask_by_construction(self):
        # The v1.2.14 pin's intent, held by
        # construction now (see FIX A6 in the
        # module docstring): a have-a-<artifact>
        # ask is a production task for the model
        # lane — its baseline routing rode on
        # "pancAKes" tripping the same "ak"
        # substring — while a lookup object in
        # the same dress keeps its research.
        result, research = self._fresh_first_turn(
            "do you have a recipe for pancakes?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)
        self.assertFalse(
            self.agent._is_assistant_question(
                "do you have a recipe for pancakes?"))
        self.assertResearch(
            "do you have a phone number for the store?")


class TestTellMeAboutByConstruction(_AgentCase):
    """FIX A7 — the tell-me-about claim keyed on
    the possessive construction."""

    def test_unlisted_relations_claim(self):
        for q in (
                "tell me about my grandma",
                "tell me about my boss",
                "tell me about my car",
                "tell me about my childhood",
                "tell me about my job"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_anchor_discriminators(self):
        self.assertResearch("tell me about my country")
        self.assertResearch("tell me about my city's history")


class TestCountFormTimeLeft(_AgentCase):
    """FIX A8a — the remainder in count dress."""

    def test_count_forms_do_not_research(self):
        for q in (
                "how many hours till I get off?",
                "how many hours until I get off?",
                "how many hours left on my shift?",
                "how many minutes do I have left?"):
            with self.subTest(q=q):
                result = self.assertChat(q)
                # On shift, the computed remainder
                # serves; off shift, the stated
                # schedule sentence — never a search
                # and never a fabricated countdown.
                self.assertTrue(
                    "schedule" in result or "left" in result,
                    result)


class TestContentBearingBelieve(_AgentCase):
    """FIX A8b — believe with a clause about the
    user's own life."""

    def test_person_subject_claims(self):
        self.assertChat("can you believe Drew called out again?")
        self.assertChat("can you believe my boss said that?")
        self.assertChat("can you believe he quit?")

    def test_public_subject_discriminator(self):
        self.assertResearch("can you believe the election results?")
        self.assertResearch("can you believe the store is still open?")


class TestFirstPersonAmounts(_AgentCase):
    """P1f — first-person amounts, P1d's amount
    dress. (Gate #19's S6e pass rode on the "ak"
    substring in "make"; the claim is the
    construction now — see the module docstring.)
    """

    def test_amount_dress_claims(self):
        self.assertChat("how much did I make in tips last night?")
        self.assertChat("how much do I make?")
        self.assertChat("how much have I earned this month?")

    def test_third_party_discriminator(self):
        self.assertResearch("how much did the store make last night?")


class TestLanguageGeneration(_AgentCase):
    """FIX A9 — rhyme / synonym asks are
    generation, not lookup; definitions are
    untouched."""

    def test_generation_asks_claim(self):
        for q in (
                "what rhymes with Denver?",
                "give me a word that rhymes with night",
                "what's another word for happy?"):
            with self.subTest(q=q):
                norm = self.agent._normalize_for_classification(q)
                self.assertTrue(
                    self.agent._conversational_target(norm), q)
                self.assertFalse(
                    self.agent._needs_factual_search(
                        q, self.agent._classify_query_task(q)),
                    q)

    def test_definition_routing_unchanged(self):
        # Reported, not changed (gate #19, FIX
        # A9): a definition ask is a dictionary
        # lookup and routes to grounded research.
        q = "what does serendipity mean?"
        task = self.agent._classify_query_task(q)
        self.assertTrue(
            self.agent._needs_factual_search(q, task))


if __name__ == "__main__":
    unittest.main()
