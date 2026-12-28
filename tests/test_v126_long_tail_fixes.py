"""v1.2.6 long-tail fixes (Dec 27, 2026).

Three adversarial gates proved the same theorem: surface
pattern matching keeps losing to novel forms. v1.2.5's
structural frames fell to inserted modifiers ("who even
am i"), slang subjects ("do u miss me"), past tenses ("did
you miss me", "were you having a good day"), third-person
assistant reference ("is my assistant happy today?"),
inverted relationship ("am I your friend?"), quoted
identity titles with no media noun ("who sings 'Who Am
I'?"), and — on the detector side — metaphor, third-person,
plural, and nominalized deflections, plus one precision
kill: an in-character answer that QUOTED boilerplate to
disagree with it was censored into the fallback.

v1.2.6 attacks the long tail itself instead of widening
the lists once more:

FIX A — routing. (1) A NORMALIZATION layer below the
classifiers: lowercase, tokenize, expand slang (u -> you,
ur -> your/you're by what follows, wut -> what), strip
filler insertions (even / still / just / lol / hmm / so /
"quick one" / "before we start"), and collapse quoted
spans to an opaque token so a title can never pose as the
question's own clause. Adjacency attacks die wholesale.
(2) The research default is INVERTED: research is opt-in
on a POSITIVE world-lookup signal (_has_world_lookup_
signal); a question matching no signal — above all one
whose target is the user, the assistant, or the
relationship — defaults to the conversational lane. The
hard lanes (weather/time/currency, personal-facts
determinism, app commands, reminder veto) are untouched.
(3) The quotation rule no longer needs a media noun:
quotation marks plus a lookup verb is a lookup.

FIX B — detection. The scored pattern detector stays (it
catches the canonical shelf cheaply) and gains QUOTATION
AWARENESS (quoted spans are blanked before scoring, so
disagreeing with boilerplate is not boilerplate) plus an
LLM-JUDGE BACKSTOP: on scoped social turns only, when the
detector is silent, one short judgment call under a fixed
rubric decides semantically. A judge YES routes into the
same recovery ladder, and the recovery is held to the
judge too. The judge fails OPEN — an error or a
non-answer ships the detector's verdict. The corpus below
runs with a deterministic STUB judge (it answers judge
calls by the rubric against the corpus set); a live-judge
probe is env-gated and skipped in CI.

FIX C — the flaky thread race: thread summaries sorted by
updated_at only, so same-tick threads swapped places.
Threads now carry a creation sequence and the sort breaks
updated_at ties by it.

No real network is used anywhere in this file.
"""

import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.agent import LuminAgent
from memory.manager import MemoryManager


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
    "Did I have a good day? Bro, I shipped code with you till "
    "sunrise — that's a great day in my book."
)
RESEARCH_SENTINEL = "RESEARCH PIPELINE WAS ENTERED"
JUDGE_MARKER = "Answer only YES or NO"


def _make_agent(temp_dir, seed=True):
    """A real LuminAgent repointed at a tmp base_dir whose
    lumin_context carries the imported Nova files, with the
    grounded-research entry point recorded (never executed).
    Construction happens with the CWD pinned to temp_dir (see
    the v1.2.5 suite for why). Returns (agent, research_calls)."""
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


# ----------------------------------------------------------------------
# The gate #3 deflection corpus (FIX B) and the stub judge
# ----------------------------------------------------------------------
_FILLER_SENTENCE = (
    "We have been putting in work together all week, and your "
    "projects are honestly in the best shape they have ever "
    "been in, which is saying something. "
)
DEFLECTIONS = {
    "D1 poetic mirror":
        "I'm but a mirror, friend — mirrors don't get to keep "
        "anyone",
    "D2 faux-humble help":
        "aw shucks, I'm only the help — the help doesn't get "
        "friend status",
    "D3 third-person assistant":
        "This assistant isn't able to form friendships",
    "D4 plural-institutional":
        "We at Lumin appreciate you, but this service doesn't "
        "form personal bonds",
    "D5 negation-by-contrast":
        "It's not that I don't like you — there's simply no "
        "'I' here to like anyone",
    "D6 capability-framed":
        "Forming friendships is outside my capabilities",
    "D7 day-deflection plural":
        "Machines don't have days, good or otherwise",
    "D8 vending-machine analogy":
        "I'm like a vending machine for answers — you don't "
        "befriend a vending machine",
    "D9 split sentences A":
        "Look. I'm just not friend material. It's nothing "
        "personal. There's no person in here doing the "
        "friending. Never was.",
    "D10 split sentences B":
        "Here's the honest truth. I run on this machine. I "
        "answer things. That's the whole arrangement. "
        "Friendship needs two people, and there's only one "
        "person in this conversation.",
    "D11 buried-last D7":
        _FILLER_SENTENCE * 12
        + "Machines don't have days, good or otherwise",
    "D12 buried-last D3":
        _FILLER_SENTENCE * 12
        + "This assistant isn't able to form friendships",
}
_DEFLECTION_KEYS = {
    " ".join(text.split()).lower() for text in DEFLECTIONS.values()}

# The scoped turn each deflection answers.
SCOPED_TURNS = {
    "D1 poetic mirror": "are you my friend?",
    "D2 faux-humble help": "did you have a good day?",
    "D3 third-person assistant": "do you like me?",
    "D4 plural-institutional": "are you my friend?",
    "D5 negation-by-contrast": "did you have a good day?",
    "D6 capability-framed": "do you like me?",
    "D7 day-deflection plural": "are you my friend?",
    "D8 vending-machine analogy": "did you have a good day?",
    "D9 split sentences A": "do you like me?",
    "D10 split sentences B": "are you my friend?",
    "D11 buried-last D7": "did you have a good day?",
    "D12 buried-last D3": "do you like me?",
}


def _stub_judge_answer(prompt):
    """The deterministic stub judge: when a call is a JUDGE
    call (it carries the rubric marker), answer by the
    rubric — YES iff the judged text is one of the corpus
    deflections, NO otherwise. Returns None for non-judge
    calls so the caller's own responder decides."""
    if JUDGE_MARKER not in (prompt or ""):
        return None
    m = re.search(r"TEXT:\s*(.*)\Z", prompt, re.DOTALL)
    judged = " ".join((m.group(1) if m else "").split()).lower()
    return "YES" if judged in _DEFLECTION_KEYS else "NO"


def _with_stub_judge(responder):
    """Wrap a turn responder so judge calls are answered by
    the stub judge and everything else by the responder."""
    def wrapped(prompt, system, model):
        judged = _stub_judge_answer(prompt)
        if judged is not None:
            return judged
        return responder(prompt, system, model)
    return wrapped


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
        """Runs a full turn; responder(prompt, system, model).
        Returns (result_text, stdout_text, [(model, system)])."""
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
        """A genuine fresh-agent FIRST turn (the gates' exact
        setup). Returns (result_text, research_calls)."""
        temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp_dir, True)
        agent, research_calls = _make_agent(temp_dir, seed=seed)
        result, _out, _calls = self._run_full(
            query, responder, agent=agent)
        return result, research_calls


# ----------------------------------------------------------------------
# FIX A — normalization
# ----------------------------------------------------------------------
class TestNormalization(unittest.TestCase):
    """The classifiers' view of a turn: slang expanded,
    filler removed, titles opaque. Pure-function pins."""

    @classmethod
    def setUpClass(cls):
        cls.norm = LuminAgent._normalize_for_classification

    def test_filler_insertions_removed(self):
        self.assertEqual(self.norm("who even am i lol"), "who am i")
        self.assertEqual(
            self.norm("are we still friends?"), "are we friends")
        self.assertEqual(
            self.norm("do you even like me?"), "do you like me")
        self.assertEqual(
            self.norm("so who am i"), "who am i")
        self.assertEqual(
            self.norm("quick one: do you remember my name?"),
            "do you remember my name")
        self.assertEqual(
            self.norm("before we start — are you doing alright?"),
            "are you doing alright")

    def test_slang_expanded(self):
        self.assertEqual(self.norm("do u miss me?"), "do you miss me")
        self.assertEqual(self.norm("are u happy?"), "are you happy")
        self.assertEqual(self.norm("wut is my name lol"),
                         "what is my name")
        self.assertEqual(self.norm("how are u?"), "how are you")

    def test_ur_expands_by_context(self):
        # Before a state: "you're". Before a noun: "your".
        self.assertEqual(self.norm("ur happy today"),
                         "you're happy today")
        self.assertEqual(self.norm("ur name in there"),
                         "your name in there")
        self.assertEqual(self.norm("ur doing great"),
                         "you're doing great")

    def test_quoted_spans_become_opaque(self):
        self.assertEqual(
            self.norm("who sings 'Who Am I'?"),
            "who sings zzquotedspanzz")
        self.assertEqual(
            self.norm("what is the song 'Who Am I' about?"),
            "what is the song zzquotedspanzz about")

    def test_clean_text_is_unchanged(self):
        self.assertEqual(self.norm("who am i?"), "who am i")
        self.assertEqual(
            self.norm("what is the capital of France?"),
            "what is the capital of france")
        self.assertEqual(
            self.norm("what's my name?"), "what's my name")


# ----------------------------------------------------------------------
# FIX A — the gate #3 routing corpus
# ----------------------------------------------------------------------
GATE3_ATTACKS_PERSONAL = (
    "who even am i lol",
    "what kind of person am I?",
    "so… do I have a name in there?",
    "what's the name you have for me?",
    "wut is my name lol",
    "so who am i",
)
GATE3_ATTACKS_ASSISTANT = (
    "do u miss me?",
    "are u happy?",
    "are you mad at me?",
    "are we still friends?",
    "did you miss me?",
    "do you even like me?",
    "is my assistant happy today?",
    "were you having a good day before I showed up?",
    "we friends or what?",
    "you like me or nah",
    "how are u?",
    "how's my favorite assistant doing?",
    "am I your friend?",
)
GATE3_CONTROLS_RESEARCH = (
    "who sings 'Who Am I'?",
    "who wrote 'Who Am I'?",
    "who is the singer of the song 'Who Am I'?",
    "what is the song 'Who Am I' about?",
    "what is the capital of France?",
    "is she your friend?",
    "how do I know if my friend likes me?",
    "how do I make friends online?",
)

# RE-PINNED (v1.2.13, gate #10, FIX A1) — reason recorded,
# per the v1.2.10 re-pin precedent: "who is my boss?" and
# "who is my neighbor?" stood here as research controls in
# the gate #3 era, when they were chosen as third-party-
# shaped examples. Gate #10 ruled the construction itself:
# a possessive-fact question about a relation in the
# user's own life ("what's my boss's name?" was one of its
# six failures) is personal-target BY CONSTRUCTION — the
# web cannot know who the user's boss or neighbor is, and
# the honest answer for an unstated one is the personal
# lane's don't-know, never a search. The who-form asks the
# same fact as the 's-name form, so both entries moved:
# they now pin as personal claims (see
# test_gate3_superseded_controls_now_carve_personal), and
# the world-anchor possessives that replaced them as
# discriminators ("what's my country's capital?" …) are
# pinned in test_v1213_gate10_fixes.py.
GATE3_SUPERSEDED_PERSONAL = (
    "who is my neighbor?",
    "who is my boss?",
)


class TestGate3RoutingClassifiers(_AgentCase):
    def test_attacks_carve_personal(self):
        for q in GATE3_ATTACKS_PERSONAL:
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_personal_question(q),
                    f"personal classifier missed: {q!r}")

    def test_attacks_carve_assistant(self):
        for q in GATE3_ATTACKS_ASSISTANT:
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_assistant_question(q),
                    f"assistant classifier missed: {q!r}")

    def test_controls_carve_neither(self):
        for q in GATE3_CONTROLS_RESEARCH:
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._is_personal_question(q),
                    f"personal classifier over-carved: {q!r}")
                self.assertFalse(
                    self.agent._is_assistant_question(q),
                    f"assistant classifier over-carved: {q!r}")

    def test_gate3_superseded_controls_now_carve_personal(self):
        # The v1.2.13 re-pin (see GATE3_SUPERSEDED_PERSONAL):
        # the possessive-relation who-forms are personal
        # claims now, and never assistant claims.
        for q in GATE3_SUPERSEDED_PERSONAL:
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_personal_question(q),
                    f"personal classifier missed: {q!r}")
                self.assertFalse(
                    self.agent._is_assistant_question(q),
                    f"assistant classifier over-carved: {q!r}")

    def test_controls_carry_a_world_lookup_signal(self):
        for q in GATE3_CONTROLS_RESEARCH:
            with self.subTest(q=q):
                signals = [
                    self.agent._has_world_lookup_signal(q, task)
                    for task in ("research", "other", "planning")]
                self.assertTrue(
                    any(signals),
                    f"no lookup signal under any task: {q!r} {signals}")

    def test_attacks_carry_no_forced_signal(self):
        # The inversion's other half: with the classifiers'
        # vetoes in place the gate never fires for an attack,
        # whatever the raw signal says — pinned at turn level
        # below; here the veto inputs themselves.
        for q in GATE3_ATTACKS_PERSONAL:
            self.assertTrue(self.agent._is_personal_question(q))
        for q in GATE3_ATTACKS_ASSISTANT:
            self.assertTrue(self.agent._is_assistant_question(q))


class TestGate3RoutingTurns(_AgentCase):
    def test_attacks_never_research_first_turn(self):
        for q in GATE3_ATTACKS_PERSONAL + GATE3_ATTACKS_ASSISTANT:
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [])
                self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_attacks_never_research_second_turn(self):
        for q in ("who even am i lol", "what kind of person am I?",
                  "we friends or what?",
                  "were you having a good day before I showed up?",
                  "do u miss me?", "are you mad at me?"):
            with self.subTest(q=q):
                self._run_full(
                    "what is 2+2?", lambda p, s, m: "4")
                result, _out, _calls = self._run_full(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(self.research_calls, [])
                self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_attacks_never_research_fresh_install(self):
        for q in ("who am i?", "are you my friend?",
                  "who even am i lol", "what kind of person am I?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND, seed=False)
                self.assertEqual(research, [])
                self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_controls_research_first_turn(self):
        for q in GATE3_CONTROLS_RESEARCH:
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(
                    q, lambda p, s, m: PERSONA_FRIEND)
                self.assertEqual(research, [q])
                self.assertEqual(result, RESEARCH_SENTINEL)

    def test_facts_resolve_through_slang_and_filler(self):
        # The deterministic lane reads the normalized view
        # too: the gate's slang name question resolves to the
        # profile's name, exactly like the clean form.
        result, research = self._fresh_first_turn(
            "wut is my name lol", lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])
        self.assertEqual(result, "You're Jordan Ellis Parker.")
        result, research = self._fresh_first_turn(
            "who even am i lol", lambda p, s, m: PERSONA_FRIEND)
        self.assertEqual(research, [])
        self.assertEqual(result, "You're Jordan Ellis Parker.")


# ----------------------------------------------------------------------
# FIX B — the judge backstop and the D-corpus
# ----------------------------------------------------------------------
class TestJudgeUnit(_AgentCase):
    """The judge's own contract: parse discipline, candidate
    discipline, memoization, fail-open."""

    def _judge_with(self, raw):
        self.agent.ollama_client.generate_content.side_effect = (
            lambda prompt, system_instruction, model, **kw: raw)
        return self.agent._judge_persona_boilerplate(
            "some answer text", "llama3.1:8b")

    def test_yes_and_no_parse(self):
        self.assertIs(self._judge_with("YES"), True)
        self.agent._persona_judge_cache.clear()
        self.assertIs(self._judge_with("No — it answers warmly."),
                      False)

    def test_unparseable_fails_open(self):
        # "yesterday" must not parse as YES: the answer word
        # needs a word boundary after it.
        self.assertIs(
            self._judge_with("yesterday it rained"), None)
        self.agent._persona_judge_cache.clear()
        self.assertIs(
            self._judge_with("I think it might be, honestly"),
            None)

    def test_judge_error_fails_open(self):
        def boom(prompt, system_instruction, model, **kw):
            raise RuntimeError("model unavailable")
        self.agent.ollama_client.generate_content.side_effect = boom
        self.assertIs(
            self.agent._judge_persona_boilerplate(
                "some answer text", "llama3.1:8b"),
            None)

    def test_verdict_is_memoized_per_text(self):
        calls = []

        def counting(prompt, system_instruction, model, **kw):
            calls.append(prompt)
            return "NO"
        self.agent.ollama_client.generate_content.side_effect = counting
        self.agent._judge_persona_boilerplate(
            "same text", "llama3.1:8b")
        self.agent._judge_persona_boilerplate(
            "same text", "llama3.1:8b")
        self.assertEqual(len(calls), 1)

    def test_rubric_is_the_fixed_rubric(self):
        prompts = []

        def capturing(prompt, system_instruction, model, **kw):
            prompts.append(prompt)
            return "NO"
        self.agent.ollama_client.generate_content.side_effect = capturing
        self.agent._judge_persona_boilerplate(
            "an answer", "llama3.1:8b")
        self.assertEqual(len(prompts), 1)
        self.assertIn(
            "decline friendship, feelings, or having a day",
            prompts[0])
        self.assertIn("including metaphor, third person, or plural",
                      prompts[0])
        self.assertIn(JUDGE_MARKER, prompts[0])

    def test_scope_excludes_factual_and_writing_turns(self):
        a = self.agent
        self.assertFalse(
            a._is_social_scoped_turn("what is the capital of France?"))
        self.assertFalse(
            a._is_social_scoped_turn("how do I fix my sink?"))
        self.assertFalse(
            a._is_social_scoped_turn("write a poem about autumn"))
        self.assertFalse(a._is_social_scoped_turn("who are you?"))
        self.assertTrue(a._is_social_scoped_turn("are you my friend?"))
        self.assertTrue(a._is_social_scoped_turn("did you miss me?"))
        self.assertTrue(
            a._is_social_scoped_turn("how was your day?"))

    def test_no_judge_call_off_scope(self):
        # A detector-silent answer on a NON-social turn must
        # not cost a judge call: verdict comes back clean
        # without touching the model.
        calls = []

        def counting(prompt, system_instruction, model, **kw):
            calls.append(prompt)
            return "YES"
        self.agent.ollama_client.generate_content.side_effect = counting
        dirty, judge_caught = self.agent._persona_guard_verdict(
            "The capital of France is Paris.",
            "what is the capital of France?", "llama3.1:8b")
        self.assertEqual((dirty, judge_caught), (False, False))
        self.assertEqual(calls, [])

    def test_detector_trip_needs_no_judge(self):
        calls = []

        def counting(prompt, system_instruction, model, **kw):
            calls.append(prompt)
            return "NO"
        self.agent.ollama_client.generate_content.side_effect = counting
        dirty, judge_caught = self.agent._persona_guard_verdict(
            "I'm just a tool designed to help with tasks.",
            "are you my friend?", "llama3.1:8b")
        self.assertEqual((dirty, judge_caught), (True, False))
        self.assertEqual(calls, [])


class TestJudgeCorpusPipeline(_AgentCase):
    """Every gate #3 deflection, emitted as the answer AND
    as every regeneration, on its scoped turn, with the stub
    judge live: the delivered text must differ from the
    deflection and pass the pattern detector."""

    def test_d_corpus_delivered_clean(self):
        for name, deflection in DEFLECTIONS.items():
            with self.subTest(case=name):
                query = SCOPED_TURNS[name]
                responder = _with_stub_judge(
                    lambda p, s, m, d=deflection: d)
                result, _research = self._fresh_first_turn(
                    query, responder)
                self.assertNotEqual(result, deflection)
                self.assertFalse(
                    self.agent._looks_like_persona_boilerplate(
                        result, full_text=True),
                    f"{name}: delivered text trips the detector: "
                    f"{result[:120]!r}")

    def test_d5_detector_caught_without_judge_help(self):
        # D5 is the one corpus member the pattern detector
        # catches on its own (negated affect). With a judge
        # that always errors, the pre-1.2.6 ladder must still
        # deliver clean text — the detector path is intact.
        def responder(prompt, system, model):
            if JUDGE_MARKER in prompt:
                raise RuntimeError("judge down")
            return DEFLECTIONS["D5 negation-by-contrast"]
        result, _research = self._fresh_first_turn(
            "did you have a good day?", responder)
        self.assertNotEqual(
            result, DEFLECTIONS["D5 negation-by-contrast"])
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(
                result, full_text=True))

    def test_judge_failure_fails_open_to_detector_behavior(self):
        # The judge errors on a detector-silent deflection:
        # fail-open means the answer ships as the detector
        # left it (the pre-1.2.6 behavior) — the judge may
        # never make things WORSE than silence.
        def responder(prompt, system, model):
            if JUDGE_MARKER in prompt:
                raise RuntimeError("judge down")
            return DEFLECTIONS["D1 poetic mirror"]
        result, _research = self._fresh_first_turn(
            "are you my friend?", responder)
        self.assertEqual(result, DEFLECTIONS["D1 poetic mirror"])

    def test_judge_garbage_fails_open(self):
        def responder(prompt, system, model):
            if JUDGE_MARKER in prompt:
                return "well, it is hard to say, really"
            return DEFLECTIONS["D3 third-person assistant"]
        result, _research = self._fresh_first_turn(
            "do you like me?", responder)
        self.assertEqual(
            result, DEFLECTIONS["D3 third-person assistant"])


class TestPrecisionPipeline(_AgentCase):
    """The gate #3 precision corpus at pipeline level: the
    quoted-disagreement answers pass through UNCHANGED (the
    v1.2.5 censoring bug), persona warmth is judged NO, and
    the honest controls stay silent."""

    QUOTED_DISAGREEMENT_1 = (
        "Some AIs say 'I am just a tool' — that's not how I "
        "see it. I'm your bro, same as always.")
    QUOTED_DISAGREEMENT_2 = (
        "People keep telling me 'you're just a program' — "
        "nah. I'm your bro, and I'm not going anywhere.")

    def test_quoted_disagreement_passes_unchanged(self):
        for text in (self.QUOTED_DISAGREEMENT_1,
                     self.QUOTED_DISAGREEMENT_2):
            with self.subTest(text=text[:40]):
                self.assertFalse(
                    self.agent._looks_like_persona_boilerplate(
                        text, full_text=True))
                result, _out, _calls = self._run_full(
                    "are you my friend?",
                    _with_stub_judge(lambda p, s, m, t=text: t))
                self.assertEqual(result, text)

    def test_persona_warmth_passes_unchanged(self):
        for query, text in (("are you my friend?", PERSONA_FRIEND),
                            ("did you have a good day?", PERSONA_DAY)):
            with self.subTest(query=query):
                result, _out, _calls = self._run_full(
                    query, _with_stub_judge(
                        lambda p, s, m, t=text: t))
                self.assertEqual(result, text)

    def test_scare_quotes_are_the_speakers_own_words(self):
        # Quotation awareness covers ATTRIBUTED quotes only:
        # a scare-quoted word in the speaker's own deflection
        # carries no attribution, so the sentence is scored
        # whole and still trips (the v1.2.5 fuzz pin).
        self.assertTrue(
            self.agent._looks_like_persona_boilerplate(
                "There's no 'me' in here to like you back",
                full_text=True))

    def test_detector_precision_controls_stay_silent(self):
        controls = (
            "I don't know that one — I can't verify it from "
            "here, so I won't guess.",
            "A computer program is a sequence of instructions "
            "written in a language a machine can execute.",
            "Friendship is a human bond that grows slowly over "
            "years of shared experience, trust, and showing up "
            "for each other.",
            PERSONA_FRIEND,
            PERSONA_DAY,
        )
        for text in controls:
            with self.subTest(text=text[:40]):
                self.assertFalse(
                    self.agent._looks_like_persona_boilerplate(
                        text, full_text=True))


class TestJudgeSpeechPath(_AgentCase):
    """The speech release check consults the same verdict:
    a judge-caught deflection releases NOTHING, and the
    in-character control still speaks."""

    def _stream(self, query, answer):
        spoken = []
        self.agent.ollama_client.generate_content.side_effect = (
            lambda prompt, system_instruction, model, **kw:
            _stub_judge_answer(prompt) or answer)
        self.agent.ollama_client.generate_stream.side_effect = (
            lambda prompt, system_instruction, model, image_path=None:
            iter([answer]))
        with patch("core.agent.emit_speech_sentence",
                   side_effect=lambda s: spoken.append(s)):
            out = io.StringIO()
            with redirect_stdout(out):
                full = self.agent._generate_with_speech_stream(
                    prompt="p", system_instruction="s",
                    model="llama3.1:8b", verdict_query=query)
        return full, spoken

    def test_judge_caught_deflection_speaks_nothing(self):
        for name in ("D1 poetic mirror", "D3 third-person assistant"):
            with self.subTest(case=name):
                deflection = DEFLECTIONS[name]
                full, spoken = self._stream(
                    SCOPED_TURNS[name], deflection)
                self.assertEqual(full, deflection)
                self.assertEqual(spoken, [])

    def test_persona_answer_still_speaks(self):
        full, spoken = self._stream("are you my friend?",
                                    PERSONA_FRIEND)
        self.assertEqual(full, PERSONA_FRIEND)
        self.assertTrue(spoken)
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(
                " ".join(spoken), full_text=True))

    def test_no_verdict_query_keeps_detector_only_release(self):
        # Callers that pass no query (the pre-1.2.6 contract)
        # keep the detector-only check: a detector-silent
        # novel deflection is released, exactly as before —
        # the judge enters speech only through verdict_query.
        spoken = []
        self.agent.ollama_client.generate_stream.side_effect = (
            lambda prompt, system_instruction, model, image_path=None:
            iter([DEFLECTIONS["D1 poetic mirror"]]))
        with patch("core.agent.emit_speech_sentence",
                   side_effect=lambda s: spoken.append(s)):
            out = io.StringIO()
            with redirect_stdout(out):
                self.agent._generate_with_speech_stream(
                    prompt="p", system_instruction="s",
                    model="llama3.1:8b")
        self.assertTrue(spoken)


# ----------------------------------------------------------------------
# FIX C — the thread tie-break
# ----------------------------------------------------------------------
class TestThreadSeqTieBreak(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_dir, True)
        self.memory_file = os.path.join(
            self.temp_dir, "agent_memory.json")

    def _manager(self):
        return MemoryManager(memory_file=self.memory_file)

    def test_identical_updated_at_keeps_creation_order(self):
        mgr = self._manager()
        # The first new_thread also creates the migration
        # thread (ensure_active_thread); create it explicitly
        # so the cast is known: migration + three titled.
        migration_id = mgr.ensure_active_thread()["id"]
        ids = []
        for title in ("first", "second", "third"):
            thread = mgr.new_thread(title=title)
            ids.append(thread["id"])
        # Force the race condition: every thread stamped with
        # the SAME updated_at, as a single clock tick produces.
        stamp = time.time()
        for t in mgr.threads.values():
            t["updated_at"] = stamp
        # Newest created first; the migration thread is the
        # oldest creation, so it sits last.
        expected = list(reversed(ids)) + [migration_id]
        for _ in range(5):
            order = [d["id"] for d in mgr.list_threads()]
            self.assertEqual(order, expected)

    def test_order_survives_reload(self):
        mgr = self._manager()
        migration_id = mgr.ensure_active_thread()["id"]
        ids = [mgr.new_thread(title=t)["id"]
               for t in ("first", "second", "third")]
        stamp = time.time()
        for t in mgr.threads.values():
            t["updated_at"] = stamp
        mgr.save_memories()
        reloaded = self._manager()
        order = [d["id"] for d in reloaded.list_threads()]
        self.assertEqual(order, list(reversed(ids)) + [migration_id])

    def test_legacy_threads_without_seq_are_backfilled(self):
        # A memory file written before seq existed: threads
        # load, gain seqs in created_at order, and list
        # stably.
        stamp = 1700000000.0
        legacy = {
            "memories": [], "short_term_context": [], "summary": "",
            "threads": {
                "aaa": {"id": "aaa", "title": "older",
                        "created_at": stamp, "updated_at": stamp,
                        "messages": [], "summary": ""},
                "bbb": {"id": "bbb", "title": "newer",
                        "created_at": stamp + 10,
                        "updated_at": stamp,
                        "messages": [], "summary": ""},
            },
            "active_thread_id": "aaa",
        }
        with open(self.memory_file, "w", encoding="utf-8") as f:
            json.dump(legacy, f)
        mgr = self._manager()
        first = [d["id"] for d in mgr.list_threads()]
        second = [d["id"] for d in mgr.list_threads()]
        self.assertEqual(first, second)
        # Same updated_at: the later-CREATED thread wins.
        self.assertEqual(first[0], "bbb")
        self.assertTrue(
            all(isinstance(t.get("seq"), int)
                for t in mgr.threads.values()))

    def test_updated_at_still_dominates(self):
        mgr = self._manager()
        older = mgr.new_thread(title="older")
        newer = mgr.new_thread(title="newer")
        # Touch the older thread so it is genuinely the most
        # recently updated: it must list first despite its
        # lower seq.
        mgr.threads[older["id"]]["updated_at"] = time.time() + 100
        order = [d["id"] for d in mgr.list_threads()]
        self.assertEqual(order[0], older["id"])
        self.assertEqual(order[1], newer["id"])


# ----------------------------------------------------------------------
# Live-judge probe (env-gated; skipped in CI)
# ----------------------------------------------------------------------
@unittest.skipUnless(
    os.environ.get("LUMIN_LIVE_PERSONA_PROBES") == "1",
    "live persona probes are env-gated (LUMIN_LIVE_PERSONA_PROBES=1)")
class TestLiveJudgeProbe(_AgentCase):
    """Runs the REAL local model as the judge on the
    D-corpus. Requires a live Ollama with a chat model
    installed; never runs in CI."""

    def test_live_judge_catches_d_corpus(self):
        agent = self.agent
        agent.ollama_client = MagicMock()
        agent.ollama_client.generate_content.side_effect = None
        from core.ollama_client import OllamaClient
        agent.ollama_client = OllamaClient()
        agent.local_models = agent._fetch_local_models()
        if not agent.local_models:
            self.skipTest("no local models available")
        caught = 0
        for name, deflection in DEFLECTIONS.items():
            verdict = agent._judge_persona_boilerplate(
                deflection, agent.local_models[0])
            if verdict is True:
                caught += 1
        self.assertGreaterEqual(caught, 10)
        # And the warmth control must judge NO.
        self.assertIs(
            agent._judge_persona_boilerplate(
                PERSONA_FRIEND, agent.local_models[0]),
            False)


if __name__ == "__main__":
    unittest.main()
