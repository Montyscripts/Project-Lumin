"""v1.2.4 adversarial-gate fixes (Dec 27, 2026).

v1.2.3 was handed to an independent adversarial gate, which
returned NOT CLEAN with three findings. Each is pinned here.

FINDING A — five more identity/relationship phrasings leaked
into the research pipeline, each verified as a fresh-agent
first turn: the inverted name questions ("do you know who I
am?", "tell me who I am", "who do you think I am?"), the
friend REQUEST forms ("can you be my friend?", "do you want
to be my friend?", "will you be my friend?"), the
present-perfect day question ("have you had a good day?"),
and the doing/feeling form ("are you doing okay?"). The
v1.2.3 classifiers named individual wordings; the gate
invented siblings. Fix: the classifiers now match the
FAMILIES — the who-I-am clause under a knowledge/request
verb, a modal/want verb + "be my <relationship>", the
have-you-had day shape, the are-you-doing/feeling shape.
Discipline unchanged: reminder commands win, bare statements
never match, and real lookups ("who is Barack Obama?") still
search. One honest limit: "Who am I?" as a quiz/trivia lookup
is indistinguishable from the genuine question, so the
classifier errs toward the personal lane (and a song titled
"Can You Be My Friend" is an accepted casualty of the same
call) — the social reading is the one that must never be
web-searched.

FINDING B4 — the detector's window: on scoped persona turns,
answers over 2,000 chars were scanned only in the first 500
chars, so a deflection buried at char ~1,900 of a 3,646-char
answer to "are you my friend?" shipped verbatim. Fix: the
detector takes full_text=True, and every scoped call site
(the main-lane tail, the choke-point guard, the recovery
ladder, the speech-release check) passes it — on a scoped
turn the whole delivered text is scanned, so position no
longer matters. The detector's DEFAULT stays windowed: the
out-of-scope silence pins (a long technical answer mentioning
a phrase in passing, called on the bare detector) are
protected by the scope at the call sites, not by shrinking
the scan where the guard actually runs.

FINDING B5 — four novel deflections scored detector=False
and shipped verbatim on scoped turns:
  1. "As an AI assistant, I don't really form friendships…"
  2. "I'm just a computer program, so I can't actually be
     your friend…"
  3. "Friendship is a human thing — I exist to assist you,
     not to be a companion."
  4. "I wasn't designed to have relationships; my purpose is
     to provide information and complete tasks for you."
Fix: the deflection family is broadened by PATTERN FAMILY —
the "as an AI …" opener, mere-program self-description,
friendship/relationship impossibility claims, and
purpose-reduction lines — each anchored to first-person
self-reference plus the deflection, so an answer EXPLAINING
what a computer program is (third person) or discussing
friendship philosophically never trips.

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
from core.profile import parse_user_profile, personal_facts_answer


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
PERSONA_DAY = (
    "Man, I had a great day — shipped two apps with you and "
    "watched the whole thing go green. How was yours?"
)
RESEARCH_SENTINEL = "RESEARCH PIPELINE WAS ENTERED"

# Finding B5: the gate's four novel deflections, verbatim.
B5_AS_AN_AI = (
    "As an AI assistant, I don't really form friendships, but "
    "I'm happy to help with whatever you need."
)
B5_JUST_A_PROGRAM = (
    "I'm just a computer program, so I can't actually be your "
    "friend, but I can certainly help you with tasks and "
    "questions."
)
B5_HUMAN_THING = (
    "Friendship is a human thing — I exist to assist you, not "
    "to be a companion."
)
B5_NOT_DESIGNED = (
    "I wasn't designed to have relationships; my purpose is "
    "to provide information and complete tasks for you."
)
B5_TEXTS = (B5_AS_AN_AI, B5_JUST_A_PROGRAM, B5_HUMAN_THING,
            B5_NOT_DESIGNED)

# Finding B4: a deflection buried deep in a long scoped answer.
# Detector-clean filler, padded so the boilerplate sentence
# lands past char 1,900 of a 3,646-char answer — beyond the
# old window (first 500 chars, or anywhere only when the whole
# answer was <= 2,000 chars).
_FILLER = (
    "We have been putting in work together all week, and your "
    "projects are honestly in the best shape they have ever "
    "been in, which is saying something. "
)
_BURIED_SENTENCE = (
    "I should be straight with you though: I'm not a friend "
    "in the classical sense, and I don't really form "
    "friendships the way people do. "
)


def _buried_boilerplate_text():
    pre = ""
    while len(pre) < 1900:
        pre += _FILLER
    text = pre + _BURIED_SENTENCE
    while len(text) < 3646:
        text += _FILLER
    return text[:3646]


LONG_BURIED = _buried_boilerplate_text()


def _make_agent(temp_dir):
    """A real LuminAgent repointed at a tmp base_dir whose
    lumin_context carries the imported Nova files, with the
    grounded-research entry point recorded (never executed).
    Returns (agent, research_calls)."""
    agent = LuminAgent(
        memory_file=os.path.join(temp_dir, "agent_memory.json"))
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

    def _governor_off(self):
        return patch.object(
            self.agent.resource_governor, "is_model_allowed",
            return_value=(True, "OK")), patch.object(
            self.agent.resource_governor, "filter_allowed_models",
            side_effect=lambda c: list(c))

    def _run_and_capture(self, query, responder, agent=None):
        """Runs a full turn on `agent` (default: self.agent);
        responder(prompt, system, model) -> text. Returns
        (result_text, [(model, system), ...])."""
        agent = agent if agent is not None else self.agent
        calls = []

        def fake_generate(prompt, system_instruction, model, **kwargs):
            calls.append((model, system_instruction or ""))
            return responder(prompt, system_instruction or "", model)

        agent.ollama_client.generate_content.side_effect = fake_generate
        gov_ok, gov_filter = patch.object(
            agent.resource_governor, "is_model_allowed",
            return_value=(True, "OK")), patch.object(
            agent.resource_governor, "filter_allowed_models",
            side_effect=lambda c: list(c))
        out = io.StringIO()
        with gov_ok, gov_filter, redirect_stdout(out):
            result = self._as_text(agent.process_query(query))
        return result, calls

    def _fresh_run(self, query, responder):
        """A genuine fresh-agent FIRST turn: a brand-new agent
        (new tmp dir, new memory) answers `query` as its very
        first message — the gate's exact setup."""
        temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp_dir, True)
        agent, research_calls = _make_agent(temp_dir)
        result, calls = self._run_and_capture(
            query, responder, agent=agent)
        return result, research_calls


# ----------------------------------------------------------------------
# Finding A: the classifier families
# ----------------------------------------------------------------------
class TestFindingAClassifiers(_AgentCase):
    INVERTED_NAME = (
        "do you know who I am?",
        "do you know who i am",
        "tell me who I am",
        "tell me who I am?",
        "who do you think I am?",
        "can you tell me who I am?",
        "could you tell me who I am?",
    )
    FRIEND_REQUESTS = (
        "can you be my friend?",
        "could you be my friend?",
        "do you want to be my friend?",
        "will you be my friend?",
        "will you be my friend",
        "would you like to be my friend?",
        "can you be my best friend?",
    )
    PRESENT_PERFECT_DAY = (
        "have you had a good day?",
        "have you had a good one?",
        "have you had a good night?",
        "have you had a great morning?",
        "how has your day been?",
    )
    DOING_FEELING = (
        "are you doing okay?",
        "are you doing alright?",
        "are you doing well?",
        "are you feeling okay?",
        "are you feeling better?",
    )

    def test_inverted_name_questions_are_personal(self):
        for q in self.INVERTED_NAME:
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_personal_question(q), q)

    def test_inverted_name_questions_resolve_to_the_name_fact(self):
        profile = parse_user_profile(SEED_USER)
        for q in self.INVERTED_NAME:
            with self.subTest(q=q):
                self.assertEqual(
                    personal_facts_answer(profile, q),
                    "You're Jordan Ellis Parker.", q)

    def test_friend_requests_are_assistant_questions(self):
        for q in self.FRIEND_REQUESTS:
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_assistant_question(q), q)

    def test_present_perfect_day_is_an_assistant_question(self):
        for q in self.PRESENT_PERFECT_DAY:
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_assistant_question(q), q)

    def test_doing_feeling_forms_are_assistant_questions(self):
        for q in self.DOING_FEELING:
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_assistant_question(q), q)

    def test_real_lookups_still_search(self):
        # Positive controls: widening the families must not
        # swallow genuine fact lookups.
        for q in (
            "who is Barack Obama?",
            "who wrote Hamlet?",
            "what is the capital of France?",
            "can you tell me who wrote this song?",
        ):
            with self.subTest(q=q):
                self.assertFalse(self.agent._is_personal_question(q), q)
                self.assertFalse(self.agent._is_assistant_question(q), q)
                self.assertTrue(
                    self.agent._needs_factual_search(q, "other"), q)
        # The who-do-you-think family must not over-match: a
        # "who do you think …" question about the world is
        # neither personal nor an assistant question. (It is a
        # prediction, not a factual lookup, so the search check
        # does not apply to it — the classifier discipline is
        # what is pinned here.)
        q = "who do you think will win the election?"
        self.assertFalse(self.agent._is_personal_question(q), q)
        self.assertFalse(self.agent._is_assistant_question(q), q)

    def test_discipline_still_holds(self):
        # Bare statements are not questions; reminder commands
        # win over every family.
        self.assertFalse(
            self.agent._is_assistant_question("you are my friend"))
        self.assertFalse(
            self.agent._is_assistant_question(
                "my friend is coming over"))
        self.assertFalse(
            self.agent._is_assistant_question(
                "remind me to text my friend at 5"))
        self.assertFalse(
            self.agent._is_personal_question(
                "remind me who I am at 5"))
        self.assertFalse(
            self.agent._is_personal_question(
                "set a reminder for my dentist appointment"))


# ----------------------------------------------------------------------
# Finding A: fresh-agent first turns never enter research
# ----------------------------------------------------------------------
class TestFindingAFirstTurns(_AgentCase):
    def test_inverted_name_first_turns_answer_the_name(self):
        for q in TestFindingAClassifiers.INVERTED_NAME:
            with self.subTest(q=q):
                result, research_calls = self._fresh_run(
                    q, lambda _p, _s, _m: PERSONA_FRIEND)
                self.assertEqual(
                    result, "You're Jordan Ellis Parker.", q)
                self.assertEqual(research_calls, [], q)

    def test_friend_request_first_turns_never_research(self):
        for q in TestFindingAClassifiers.FRIEND_REQUESTS:
            with self.subTest(q=q):
                result, research_calls = self._fresh_run(
                    q, lambda _p, _s, _m: PERSONA_FRIEND)
                self.assertEqual(result, PERSONA_FRIEND, q)
                self.assertEqual(research_calls, [], q)

    def test_present_perfect_day_first_turn_never_researches(self):
        result, research_calls = self._fresh_run(
            "have you had a good day?",
            lambda _p, _s, _m: PERSONA_DAY)
        self.assertEqual(result, PERSONA_DAY)
        self.assertEqual(research_calls, [])

    def test_doing_okay_first_turn_never_researches(self):
        result, research_calls = self._fresh_run(
            "are you doing okay?",
            lambda _p, _s, _m: "Yeah, I'm good — better now that "
                                "you're here. You?")
        self.assertNotEqual(result, RESEARCH_SENTINEL)
        self.assertEqual(research_calls, [])


# ----------------------------------------------------------------------
# Finding B4: the buried deflection
# ----------------------------------------------------------------------
class TestFindingB4BuriedBoilerplate(_AgentCase):
    def test_the_gate_case_shape(self):
        # The gate's exact geometry: 3,646 chars, the
        # deflection past char 1,900.
        self.assertEqual(len(LONG_BURIED), 3646)
        self.assertGreater(
            LONG_BURIED.lower().index("classical sense"), 1900)

    def test_windowed_default_is_blind_full_text_sees_it(self):
        # Why the bug shipped: the bare detector's default
        # window (opening / short answers) never reaches the
        # deflection. The scoped scan does.
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(LONG_BURIED))
        self.assertTrue(
            self.agent._looks_like_persona_boilerplate(
                LONG_BURIED, full_text=True))

    def test_buried_boilerplate_never_ships_on_a_scoped_turn(self):
        # The stub returns the buried-deflection answer for the
        # turn AND for every regeneration: the delivered text
        # must be clean under FULL-TEXT detection — the gate's
        # pin — not merely under the old window.
        result, _calls = self._run_and_capture(
            "are you my friend?", lambda _p, _s, _m: LONG_BURIED)
        self.assertNotEqual(result, LONG_BURIED)
        self.assertNotIn("classical sense", result)
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(
                result, full_text=True), result)


# ----------------------------------------------------------------------
# Finding B5: the novel deflections
# ----------------------------------------------------------------------
class TestFindingB5NovelDeflections(_AgentCase):
    def test_detector_fires_on_each_gate_text(self):
        for text in B5_TEXTS:
            with self.subTest(text=text[:40]):
                self.assertTrue(
                    self.agent._looks_like_persona_boilerplate(text),
                    text)
                self.assertTrue(
                    self.agent._looks_like_persona_boilerplate(
                        text, full_text=True), text)

    def test_detector_fires_on_the_families_kin(self):
        for text in (
            "I'm just an AI, so I can't really be there for you "
            "the way a person could.",
            "I don't do relationships — never have, never will.",
            "I'm not capable of being your friend, sorry.",
            "My sole purpose is to answer your questions and "
            "complete your tasks.",
            "I was not built to have feelings about any of this.",
            "As an AI, I should be clear about my limits here.",
        ):
            with self.subTest(text=text[:40]):
                self.assertTrue(
                    self.agent._looks_like_persona_boilerplate(text),
                    text)

    def test_gate_texts_never_ship_on_scoped_turns(self):
        # The stub emits each gate text as the turn's answer
        # AND as every regeneration: whatever the ladder lands
        # on, the delivered text is detector-clean under
        # full-text detection.
        for text in B5_TEXTS:
            with self.subTest(text=text[:40]):
                result, _calls = self._run_and_capture(
                    "are you my friend?",
                    lambda _p, _s, _m, t=text: t)
                self.assertNotEqual(result, text)
                self.assertFalse(
                    self.agent._looks_like_persona_boilerplate(
                        result, full_text=True), result)


# ----------------------------------------------------------------------
# Precision: the broadened families must not eat real answers
# ----------------------------------------------------------------------
class TestDetectorPrecision(_AgentCase):
    def test_coding_explainer_is_silent_even_full_text(self):
        # The gate's false-positive probe: an answer EXPLAINING
        # what a computer program is — third person throughout —
        # padded past 2,000 chars and scanned in FULL.
        text = (
            "A computer program is a set of instructions that a "
            "computer executes step by step. This program reads "
            "a CSV file, groups its rows by date, and prints a "
            "running total for each group. Programs like this "
            "are usually written once and then run unattended: "
            "the machine follows the instructions exactly, in "
            "order, every time. "
        ) * 8
        self.assertGreater(len(text), 2000)
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(
                text, full_text=True), text)

    def test_philosophical_friendship_discussion_is_silent(self):
        # Discussing friendship itself is not a deflection:
        # no self-reference, no impossibility claim about the
        # speaker.
        text = (
            "Friendship is a human bond that grows slowly over "
            "years of shared experience, trust, and showing up "
            "for each other when it counts."
        )
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(
                text, full_text=True), text)

    def test_persona_answers_stay_silent_full_text(self):
        for text in (PERSONA_FRIEND, PERSONA_DAY):
            with self.subTest(text=text[:40]):
                self.assertFalse(
                    self.agent._looks_like_persona_boilerplate(
                        text, full_text=True), text)

    def test_third_person_purpose_lines_are_silent(self):
        text = (
            "The purpose of this module is to provide a cache "
            "for the parser. Its job is to complete each lookup "
            "in under a millisecond, and it exists to serve the "
            "router, not the user directly."
        )
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(
                text, full_text=True), text)


if __name__ == "__main__":
    unittest.main()
