"""v1.2.20 — gate #17's Claim A prescription, plus
the parent-scoped recall/reminder fix (S4d).

FIX A1 (continuation teasers): P14 heard the
story OPENERS ("you'll never guess what
happened") but not the forms a user mid-story
actually types — "you know what happened next?",
"know what happened after that?" The continuation
element (next / after that / afterward / then) or
the bare end-anchored address is the marker; a
public event wearing the address ("you know what
happened in the election?") carries neither and
keeps its lookup.

FIX A2 (teaser symmetry): the "guess who" dress
required the first-person marker (gate #16's
discriminator) while the "guess what" dress
required nothing — its specific verb frames
claimed some, and turns outside them ("guess
what the score was?") fell to the chat lane
UNRESEARCHED because no lookup shape saw a wh-
word behind "guess". P14 now states the marker
rule for the whole frame (first-person subject,
or a possessive over the user's own circle under
P10's anchor test), and _needs_factual_search
gains the guess dress as a shape, with the veto
deciding: claimed teasers veto out, unmarked
public content ("guess what the score was?")
is served its lookup.

FIX A3 (tag protection, whole turn): the
v1.2.19 rhetorical guard protected EXTRACTED
clauses; "I can't with this weather, right?" was
never split, so the router's weather keyword and
the weather lane's question test (the tag's own
"?") fired on the whole statement. A statement
body with no interrogative clause, closed by a
rhetorical tag, is now refused at both whole-turn
doors (_needs_factual_search and
_has_world_lookup_signal). A genuine question
wearing a tag ("what's the weather, right?")
fails the guard's opener test and keeps its
lookup.

FIX A4 (A17 gerund objects): "does Drew like
you?" was claimed; "does Ethan like TALKING TO
you?" — the same opinion with a gerund phrase
between predicate and object — was not. A17 now
takes gerund/prepositional second-person objects
and the have-fun experience dress. The phrase
must still END at the second person: "does
Drew like talking to Denver?" keeps its lookup.

FIX A5 (reflective self-assessment, A19): "is it
weird that I talk to you more than most people?"
assesses the user's own relationship with the
assistant; its subject is the dummy "it" and no
family claimed it. The family keys on the
evaluative predicate + a first-person habit +
the second person as the habit's object. "is it
normal for a cat to sleep 16 hours?" assesses a
third party and keeps its lookup.

FIX A6 (recall vs reminder, parent-scoped from
gate #17's S4d observation): "remind me what my
grandma's name is" CREATED a reminder whose text
was the question. "Remind me" + an interrogative
clause is a recall ask and routes to the facts
lane (name and home serve deterministically; an
unstated fact — the grandma's name — is the
lane's honest don't-know, never a reminder).
"Remind me" + infinitive/time keeps creating
reminders, including in polite clothing ("can
you remind me to call mom at 5?").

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


class TestContinuationTeasers(_AgentCase):
    """FIX A1 — the user's unfolding story is never
    a lookup (P14 continuation forms)."""

    def test_gate17_form(self):
        result, research = self._fresh_first_turn(
            "you know what happened next?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_continuation_variants(self):
        for q in (
                "and then you know what happened?",
                "know what happened after that?",
                "then guess what happened?",
                "you know what happened after that?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_public_event_in_continuation_dress(self):
        # The address without the continuation
        # element, over a public event: the lookup
        # stands.
        result, research = self._fresh_first_turn(
            "you know what happened in the election?")
        self.assertNotEqual(research, [])
        self.assertEqual(result, RESEARCH_SENTINEL)


class TestTeaserSymmetry(_AgentCase):
    """FIX A2 — the guess dress requires the
    first-person marker in both its halves."""

    def test_public_result_in_guess_what_dress(self):
        # Gate #17's mirror failure: swallowed by
        # the dress, served nothing.
        result, research = self._fresh_first_turn(
            "guess what the score was?")
        self.assertNotEqual(research, [])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_public_content_variants_research(self):
        for q in (
                "guess what the weather's doing?",
                "guess who won the game?",
                "guess what my country's capital is?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertNotEqual(research, [])
                self.assertEqual(result, RESEARCH_SENTINEL)

    def test_marked_teasers_stay_conversational(self):
        for q in (
                "guess what happened to me?",
                "guess what I found?",
                "guess what my boss did?",
                "guess what we did?",
                "guess who I saw?",
                "guess what?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_classifier_level(self):
        # The shape fires; the veto decides.
        self.assertTrue(self.agent._needs_factual_search(
            "guess what the score was?", "other"))
        self.assertFalse(self.agent._needs_factual_search(
            "guess what happened to me?", "other"))
        norm = self.agent._normalize_for_classification(
            "guess what my boss did?")
        self.assertTrue(
            self.agent._conversational_target(norm))
        # The anchor test: a possessive pointing
        # through the user at the world is no marker.
        norm = self.agent._normalize_for_classification(
            "guess what my country's capital is?")
        self.assertFalse(
            self.agent._conversational_target(norm))


class TestStatementTagProtection(_AgentCase):
    """FIX A3 — a statement body with no
    interrogative clause, closed by a rhetorical
    tag, is not a lookup in any dress."""

    def test_gate17_form(self):
        result, research = self._fresh_first_turn(
            "I can't with this weather, right?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_statement_tag_variants(self):
        for q in (
                "this shift is brutal, you know?",
                "the rent is due Friday, right?",
                "my feet are killing me tonight, huh?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_genuine_question_with_tag_researches(self):
        # The discriminator: the body OPENS with its
        # question word — the guard keys on the
        # absence of an interrogative clause, not on
        # the tag's presence.
        result, research = self._fresh_first_turn(
            "what's the weather, right?")
        self.assertNotEqual(research, [])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_guard_unit(self):
        guard = self.agent._statement_with_rhetorical_tag
        self.assertTrue(guard(
            "i can't with this weather, right?"))
        self.assertTrue(guard(
            "this shift is brutal, you know?"))
        self.assertFalse(guard(
            "what's the weather, right?"))
        self.assertFalse(guard(
            "tell me the capital of france, you know?"))
        self.assertFalse(guard(
            "is the store open, right?"))
        # No tag at all: the guard is silent and the
        # ordinary doors decide.
        self.assertFalse(guard(
            "i can't with this weather"))


class TestThirdPartyGerund(_AgentCase):
    """FIX A4 — A17 takes gerund / prepositional
    second-person objects."""

    def test_gate17_form(self):
        result, research = self._fresh_first_turn(
            "does Ethan like talking to you?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_gerund_variants(self):
        for q in (
                "does Drew enjoy working with you?",
                "did Christian have fun talking to you?",
                "does my mom like having you around?",
                "does anyone like working with you?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_world_object_discriminators(self):
        for q in (
                "does Drew think the Thunder will win?",
                "does she like talking to him?",
                "does Drew like going to the store?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertNotEqual(research, [])
                self.assertEqual(result, RESEARCH_SENTINEL)


class TestReflective(_AgentCase):
    """FIX A5 — reflective self-assessment about
    the relationship is conversational (A19)."""

    def test_gate17_form(self):
        result, research = self._fresh_first_turn(
            "is it weird that I talk to you more "
            "than most people?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_reflective_variants(self):
        for q in (
                "am I weird for talking to you so much?",
                "do you think it's weird that I talk "
                "to you every night?",
                "is it okay to talk to you every night?",
                "is it normal that I tell you "
                "everything?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertNotEqual(
                    result, RESEARCH_SENTINEL)

    def test_third_party_discriminators(self):
        # The habit assessed is not the user's with
        # the assistant: the world lookup stands.
        for q in (
                "is it normal for a cat to sleep "
                "16 hours?",
                "is it weird that cats sleep all day?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertNotEqual(research, [])
                self.assertEqual(result, RESEARCH_SENTINEL)

    def test_my_cat_form_is_the_possessive_claim(self):
        # "is it weird that MY cat sleeps all day?"
        # does not research either — but not through
        # A19: the pre-existing possessive construction
        # (P8/P10) hears "my cat" and the personal
        # lane claims the turn, as it does for any
        # frame around the user's own pet. Pinned so
        # the two claims are never confused: A19
        # itself does not fire on it.
        norm = self.agent._normalize_for_classification(
            "is it weird that my cat sleeps all day?")
        self.assertFalse(
            self.agent._assistant_question_structure(
                norm,
                self.agent._assistant_reference_names()))
        self.assertTrue(
            self.agent._personal_question_structure(norm))
        result, research = self._fresh_first_turn(
            "is it weird that my cat sleeps all day?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)


class TestRecallVsReminder(_AgentCase):
    """FIX A6 — "remind me" + an interrogative
    clause is a recall ask for the facts lane;
    "remind me" + infinitive/time is still a
    reminder. Tested at the process_query level,
    as the prescription requires."""

    def test_recall_grandma_name_no_reminder(self):
        # Gate #17's S4d: the profile states no
        # grandma name, so the deterministic serve
        # is the honest don't-know (None) — and no
        # reminder may be created out of the
        # question.
        result, research = self._fresh_first_turn(
            "remind me what my grandma's name is")
        self.assertEqual(research, [])
        self.assertNotIn("set_reminder", result)
        self.assertNotIn("Reminder recorded", result)
        self.assertIsNone(
            self.agent._personal_identity_facts_answer(
                "remind me what my grandma's name is"))

    def test_recall_name_served(self):
        result, research = self._fresh_first_turn(
            "remind me what my name is")
        self.assertEqual(research, [])
        self.assertEqual(
            result, "You're Jordan Ellis Parker.")

    def test_recall_variants_served(self):
        result, _ = self._fresh_first_turn(
            "remind me who I am")
        self.assertEqual(
            result, "You're Jordan Ellis Parker.")
        result, _ = self._fresh_first_turn(
            "remind me where I live")
        self.assertEqual(
            result, "You live in Denver, Colorado.")

    def test_genuine_reminders_still_fire(self):
        for q in (
                "remind me to call Drew",
                "remind me at 9 to take my meds",
                "set a reminder for Friday",
                "can you remind me to call mom at 5?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertIn("set_reminder", result)
                self.assertEqual(research, [])

    def test_classifier_level(self):
        self.assertTrue(self.agent._is_personal_question(
            "remind me what my name is"))
        self.assertTrue(self.agent._is_personal_question(
            "remind me where I live"))
        self.assertFalse(self.agent._is_personal_question(
            "remind me to call Drew"))
        self.assertFalse(self.agent._is_personal_question(
            "remind me at 9 to take my meds"))

    def test_timed_recall_dress_is_a_reminder(self):
        # The hybrid: a wh- clause carrying a
        # scheduling time is the command in question
        # dress — "at 5, tell me who I am" is a
        # reminder whose text is a question, the
        # reading the discipline has pinned since
        # v1.2.4/v1.2.5. The recall exception is for
        # the untimed ask only.
        self.assertFalse(self.agent._is_personal_question(
            "remind me who I am at 5"))
        result, research = self._fresh_first_turn(
            "remind me who I am at 5")
        self.assertIn("set_reminder", result)
        self.assertEqual(research, [])


if __name__ == "__main__":
    unittest.main()
