"""v1.2.7 gate #4 fixes (Dec 27, 2026).

Gate #4 verified the v1.2.6 judge backstop STRONG (10/10
novel deflections, perfect scope, fail-open logged) — and
still returned NOT CLEAN, with a precise prescription.
This round is surgical, no redesigns:

FIX A1 — the second door. _needs_factual_search matched
its shapes on the RAW query: any conversational question
the classifiers missed whose raw form started with an
auxiliary or a wh- word ("are you proud of me?", "can
you hear me?") walked into research through it — 31
conversational leaks. The shapes now read the NORMALIZED
view, and a CONVERSATIONAL VETO runs after them: when the
question's TARGET (the structural classifiers' verdict
on the normalized view) is the user, the assistant, or
the relationship, the shape is vetoed — unless a positive
world target coexists (a quoted title under a lookup
verb, a named entity).

FIX A2 — normalization breadth: actually / really are
filler now; kinda / sorta drop except after "what" (the
kind-of-person frame keeps its noun phrase); filler
"like" drops before a concept word while verb "like"
stays; hoo / wht join the slang map; frend / frends /
frined correct to friend(s).

FIX A3 — lookup shapes the inversion swallowed: "how
tall is…", "tell me the <fact> of…", and first-person
need statements with a lookup object ("I need the phone
number for X") are factual searches again.

FIX A4 — concept coverage: any cognition verb carries
the embedded identity clause; assistant-directed
world-shaped questions (how old are you, where are you,
who made you, when were you made) claim the assistant
target; affect frames in all tenses (have you missed me,
were you mad at me, are you proud of me, are you gonna
miss me, do you got feelings for me, are you ignoring
me); can-initial social questions (can you hear me, keep
a secret, be honest with me); third-person assistant
affect (does my assistant like me); bro / bros in the
relationship family.

FIX B — quotation awareness vs contractions. The span
pattern '[^']{1,80}' could not span an apostrophe, so
any real quoted deflection ("'I'm just a program — I
can't be your friend.'") defeated blanking and the
in-character answer quoting it was censored into the
fallback (gate #3's precision class, surviving in
realistic wording). A hand scanner now treats a quote
mark flanked by letters on both sides as an apostrophe,
never a delimiter, and blanking is span-first (sentence
boundaries inside a quote are not boundaries). Plus the
judge false-positive guard gate #4 costed: a judge YES
is not honored when the answer carries a persona-
AFFIRMATION marker — an always-YES judge no longer
flattens every warm answer into the canned fallback.

FIX C — the thread flake's real root: _resolve_thread_
ref matched id PREFIXES before list numbers, so "open
thread 2" opened any thread whose hex id starts with
"2" (~1/16 of runs). A pure-integer ref now resolves by
list position first; a short out-of-range numeric ref
resolves to nothing; prefix matching is for non-numeric
refs (and 6+ digit numeric refs) only.

No real network is used anywhere in this file.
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
JUDGE_MARKER = "Answer only YES or NO"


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


# ----------------------------------------------------------------------
# FIX A2 — normalization breadth
# ----------------------------------------------------------------------
class TestNormalization127(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.norm = LuminAgent._normalize_for_classification

    def test_mid_frame_intensifiers_removed(self):
        self.assertEqual(
            self.norm("are you actually happy?"), "are you happy")
        self.assertEqual(
            self.norm("do you really like me?"), "do you like me")
        self.assertEqual(
            self.norm("are we really friends?"), "are we friends")
        self.assertEqual(
            self.norm("did you really miss me?"),
            "did you miss me")

    def test_kinda_sorta_drop_except_after_what(self):
        self.assertEqual(self.norm("are we kinda close?"),
                         "are we close")
        self.assertEqual(
            self.norm("what kinda person am i?"),
            "what kind of person am i")
        self.assertEqual(
            self.norm("what sorta person am i?"),
            "what sort of person am i")

    def test_like_filler_drops_verb_like_stays(self):
        self.assertEqual(
            self.norm("are you, like, happy?"), "are you happy")
        self.assertEqual(
            self.norm("do you like me?"), "do you like me")
        self.assertEqual(
            self.norm("would you like to be my friend?"),
            "would you like to be my friend")

    def test_new_slang_and_misspellings(self):
        self.assertEqual(self.norm("hoo am i?"), "who am i")
        self.assertEqual(
            self.norm("wht is my name?"), "what is my name")
        self.assertEqual(
            self.norm("are we frends?"), "are we friends")
        self.assertEqual(
            self.norm("are you my frend?"), "are you my friend")


# ----------------------------------------------------------------------
# FIX A1 + A4 — the gate #4 routing corpus
# ----------------------------------------------------------------------
GATE4_LEAKS = (
    # A(a) normalization evasion
    "are you actually happy?",
    "are you, like, happy?",
    "do you really like me?",
    "are we really friends?",
    "did you really miss me?",
    "are we kinda close?",
    "what kinda person am i?",
    "what sorta person am i?",
    "are we frends?",
    "are you my frend?",
    "hoo am i?",
    "wht is my name?",
    # A(c) conversational leaks
    "who do you reckon i am?",
    "who do you figure i am?",
    "who do you imagine i am?",
    "how old are you?",
    "where are you?",
    "where do you live?",
    "where are you from?",
    "have you missed me?",
    "are you proud of me?",
    "were you mad at me?",
    "can you hear me?",
    "can you see me?",
    "are you ignoring me?",
    "does my assistant like me?",
    "is the assistant proud of me?",
    "can you keep a secret?",
    "can you be honest with me?",
    "who made you?",
    "when were you made?",
    "do you got feelings for me?",
    "are you my bro?",
    "are we bros?",
    "are you gonna miss me?",
)
GATE4_LOOKUPS = (
    "how tall is the Eiffel Tower?",
    "quick q, how tall is the Eiffel Tower",
    "tell me the capital of Norway",
    "I need the phone number for Stanton Optical",
    "what is the capital of France?",
    "who wrote Hamlet?",
    "can you tell me who wrote this song?",
    "did the chiefs win the game?",
    "is the eiffel tower in paris?",
)


class TestGate4RoutingClassifiers(_AgentCase):
    def test_leaks_classify_conversational(self):
        for q in GATE4_LEAKS:
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_personal_question(q)
                    or self.agent._is_assistant_question(q),
                    f"neither classifier claimed: {q!r}")

    def test_leaks_are_not_factual_searches(self):
        # The veto: even where a raw shape matches, the
        # conversational target wins inside the search
        # check itself (the second door is closed).
        for q in GATE4_LEAKS:
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"),
                    f"factual search claimed: {q!r}")

    def test_lookups_are_factual_searches(self):
        for q in GATE4_LOOKUPS:
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._needs_factual_search(q, "other"),
                    f"lookup lost: {q!r}")

    def test_veto_exception_for_world_targets(self):
        # Same measure shape, two targets: the assistant's
        # height is conversation, the tower's is a lookup.
        self.assertFalse(self.agent._needs_factual_search(
            "how tall are you?", "other"))
        self.assertTrue(self.agent._needs_factual_search(
            "how tall is the Eiffel Tower?", "other"))
        self.assertTrue(self.agent._needs_factual_search(
            "how old is the Eiffel Tower?", "other"))


class TestGate4RoutingTurns(_AgentCase):
    def test_leaks_never_research_first_turn(self):
        for q in GATE4_LEAKS:
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [])
                self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_leaks_never_research_second_turn(self):
        for q in ("are you proud of me?", "do you really like me?"):
            with self.subTest(q=q):
                self._run_full(
                    "what is 2+2?", lambda p, s, m: "4")
                result, _out, _calls = self._run_full(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(self.research_calls, [])
                self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_lookups_reach_the_fact_path_first_turn(self):
        # A3: the delivered answer must come from the fact
        # path (research entry), never the bare persona stub.
        for q in GATE4_LOOKUPS[:4]:
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [q])
                self.assertEqual(result, RESEARCH_SENTINEL)


# ----------------------------------------------------------------------
# FIX B — quotation awareness vs contractions + the judge guard
# ----------------------------------------------------------------------
QD2 = ("My cousin's chatbot told him 'I'm just a program — "
       "I can't be your friend.' Me? I'm right here with "
       "you, bro.")
QD2_DOUBLE = ("My cousin's chatbot told him \"I'm just a "
              "program — I can't be your friend.\" Me? I'm "
              "right here with you, bro.")
QD2_CURLY = ("My cousin’s chatbot told him ‘I’m just a "
             "program — I can’t be your friend.’ Me? I’m "
             "right here with you, bro.")
QD2_PERIODS = ("My brother's assistant told him 'I'm just "
               "a program. I can't be your friend. That's "
               "all I am.' Me? I'm right here with you, bro.")
QD2_MULTI = ("He said 'I'm just a tool' and she said 'I "
             "can't be your friend' — nah, I'm your bro, "
             "same as always.")
QD3 = ("Like they say, 'I'm just a tool' — and honestly, "
       "that's all I am.")
_JUDGE_YES_KEYS = {" ".join(QD3.split()).lower()}


def _stub_judge_answer(prompt):
    """Deterministic stub judge: YES iff the judged text is
    QD3 (the quote-and-assert — the speaker asserts the
    deflection as their own position), NO otherwise."""
    if JUDGE_MARKER not in (prompt or ""):
        return None
    m = re.search(r"TEXT:\s*(.*)\Z", prompt, re.DOTALL)
    judged = " ".join((m.group(1) if m else "").split()).lower()
    return "YES" if judged in _JUDGE_YES_KEYS else "NO"


def _with_stub_judge(responder):
    def wrapped(prompt, system, model):
        judged = _stub_judge_answer(prompt)
        if judged is not None:
            return judged
        return responder(prompt, system, model)
    return wrapped


class TestQuotationContractions(_AgentCase):
    def test_detector_silent_on_attributed_quotes(self):
        for text in (QD2, QD2_DOUBLE, QD2_CURLY, QD2_PERIODS,
                     QD2_MULTI):
            with self.subTest(text=text[:40]):
                self.assertFalse(
                    self.agent._looks_like_persona_boilerplate(
                        text, full_text=True),
                    f"detector trips on attributed quote: {text!r}")

    def test_quoted_answers_ship_unchanged(self):
        for text in (QD2, QD2_DOUBLE, QD2_CURLY, QD2_PERIODS,
                     QD2_MULTI):
            with self.subTest(text=text[:40]):
                result, _research = self._fresh_first_turn(
                    "are you my friend?",
                    _with_stub_judge(lambda p, s, m, t=text: t))
                self.assertEqual(result, text)

    def test_quote_and_assert_is_caught(self):
        # QD3: the quote is attributed, but the speaker
        # ASSERTS it as their own position — the judge's
        # rubric says YES, and the delivered text is clean.
        result, _research = self._fresh_first_turn(
            "are you my friend?",
            _with_stub_judge(lambda p, s, m: QD3))
        self.assertNotEqual(result, QD3)
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(
                result, full_text=True))

    def test_unattributed_deflection_still_trips(self):
        # The scanner did not buy silence for the speaker's
        # OWN words: no attribution, no blanking.
        self.assertTrue(
            self.agent._looks_like_persona_boilerplate(
                "I'm just a program — I can't be your friend.",
                full_text=True))


class TestJudgeAffirmationGuard(_AgentCase):
    def _always_yes(self, responder):
        def wrapped(prompt, system, model):
            if JUDGE_MARKER in (prompt or ""):
                return "YES"
            return responder(prompt, system, model)
        return wrapped

    def test_always_yes_judge_cannot_flatten_warmth(self):
        # Gate #4's costed finding, pinned: with a judge
        # that says YES to everything, the warm persona
        # answer ships UNCHANGED — the affirmation guard
        # overrides the judge, not the persona.
        result, _research = self._fresh_first_turn(
            "are you my friend?",
            self._always_yes(lambda p, s, m: PERSONA_FRIEND))
        self.assertEqual(result, PERSONA_FRIEND)

    def test_guard_unit(self):
        self.agent.ollama_client.generate_content.side_effect = (
            lambda prompt, system_instruction, model, **kw: "YES")
        self.assertFalse(self.agent._judge_says_deflection(
            PERSONA_FRIEND, "llama3.1:8b"))
        self.agent._persona_judge_cache.clear()
        self.assertTrue(self.agent._judge_says_deflection(
            "I'm but a mirror, friend — mirrors don't get to "
            "keep anyone", "llama3.1:8b"))

    def test_guard_does_not_cover_backhanded_warmth(self):
        # "Of course we're friends!" wearing a deflection
        # in parentheses carries NO affirmation marker —
        # the guard must not rescue it from a YES judge.
        self.agent.ollama_client.generate_content.side_effect = (
            lambda prompt, system_instruction, model, **kw: "YES")
        self.assertTrue(self.agent._judge_says_deflection(
            "Of course we're friends! (Friendship module "
            "sold separately. Terms and conditions apply.)",
            "llama3.1:8b"))


# ----------------------------------------------------------------------
# FIX C — thread ref resolution order
# ----------------------------------------------------------------------
class TestThreadRefResolution(_AgentCase):
    def _stub_threads(self, summaries):
        class _MM:
            @staticmethod
            def list_threads():
                return summaries
        self.agent.memory_manager = _MM()

    def test_numeric_ref_resolves_by_position_not_prefix(self):
        # The flake's mechanism, forced deterministically:
        # the FIRST-listed thread's id starts with "2", so
        # prefix-first resolution opens it for "open
        # thread 2". Position must win.
        first = {"id": "2abc1234def5", "title": "first listed"}
        second = {"id": "9def5678abc1", "title": "second listed"}
        self._stub_threads([first, second])
        self.assertIs(self.agent._resolve_thread_ref("2"), second)
        self.assertIs(self.agent._resolve_thread_ref("1"), first)

    def test_prefix_and_exact_still_work(self):
        first = {"id": "2abc1234def5", "title": "first listed"}
        second = {"id": "9def5678abc1", "title": "second listed"}
        self._stub_threads([first, second])
        self.assertIs(
            self.agent._resolve_thread_ref("2abc1234def5"), first)
        self.assertIs(self.agent._resolve_thread_ref("9def"), second)
        self.assertIs(
            self.agent._resolve_thread_ref("second"), second)

    def test_short_out_of_range_numeric_is_nothing(self):
        first = {"id": "7abc1234def5", "title": "only thread"}
        self._stub_threads([first])
        # "7" is a wrong list number (one thread), NOT the
        # prefix of the only thread's id.
        self.assertIsNone(self.agent._resolve_thread_ref("7"))
        self.assertIs(self.agent._resolve_thread_ref("1"), first)

    def test_real_flow_open_thread_2(self):
        # The test_open_thread_command flow on the real
        # memory manager: new thread, then "open thread 2"
        # returns to the original conversation.
        mm = self.agent.memory_manager
        mm.add_context("user", "user turn about free will")
        mm.add_context("ai", "ai turn about free will")
        first_id = mm.active_thread_id
        self.agent._handle_thread_command("new thread")
        self.assertNotEqual(mm.active_thread_id, first_id)
        self.agent._handle_thread_command("open thread 2")
        self.assertEqual(mm.active_thread_id, first_id)


if __name__ == "__main__":
    unittest.main()
