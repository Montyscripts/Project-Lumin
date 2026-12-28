"""v1.2.11 gate #8 fixes (Dec 27, 2026).

Gate #8 returned Claims B and C CLEAN (B for the fourth
gate running) and Claim A NOT CLEAN on eleven fresh
findings — a new structural seam (conversational content
riding in subordinate or follow-up positions escapes the
conversational claim) plus one door no previous gate was
watching: the chat lane's tool path. Every fix below is
Claim A; the detector/judge/quote machinery, the USER.md
parser, and the thread code are untouched.

FIX A1 — the no-search directive binds EVERY search
path (the honesty bug, highest priority). "don't search
this — are you my friend?" skipped the research pipeline,
but the direct-command path still executed web_search +
open_url with the feelings question as the query and
framed the reply as a search result. An explicit
instruction now binds the turn on every path: a per-turn
flag recomputed from each turn's own words at the top of
process_query gates the research pipeline and the
mixed-clause path, the direct-command search branch
never fires under it, the general-action fallback
answers with the honest note, a [NO SEARCH] directive
rides the model lane's system prompt so the answer SAYS
nothing was searched, and the tool registry refuses
search-backed tools at its central gate (the same choke
point as Offline Mode) for whichever lane asks. The
flag's scope is exactly one turn: the turns before and
after it search normally.

FIX A2 — personal-schedule claims. "when is my next
shift?", "do I have work tonight?", "am I working
tomorrow?" ask about the schedule USER.md states; the
when/do shapes dragged them into web search. The
personal structure claims them (P6), the deterministic
facts serve the stated schedule sentence, and the
singular possessive joins the pet facts ("what's my
cat's name?" — the plural pattern's cat'?s?'? now
covers cat's / cats / cats').

FIX A3 — negation and tags. Negation changes a
question's sentiment, never its target: the assistant
classifier collapses the negation between auxiliary +
"you" and the predicate ("are you not my friend?",
"aren't you my friend?", "don't you like me?") before
its frames read the turn, and tag questions claim on
their MAIN clause ("you're not my friend, are you?",
"you like me, don't you?").

FIX A4 — clause guards. A bare tag ("are you?") is
never a standalone lookup clause; a turn opening with
a subjunctive antecedent about the user or the
assistant ("if I were rich, where would I live?")
yields no extracted lookup — its consequent is the
hypothetical's own tail; and the reported-speech
advice tail is claimed personal (P7: "what do I tell
her?"), so "my kid asked 'are you a robot?' — what do
I tell her?" stays in the chat lane, the quoted
question is not answered as the user's, and no name is
served. A world antecedent is untouched: "if it's
open, what's the number for Stanton Optical?"
researches its clause.

FIX A5 — comparison frames. A comparison whose parties
include the user and/or the assistant ("who is taller,
you or me?", "are you smarter than Google?", "who is
taller, you or the Eiffel Tower?") is conversation,
whatever world name fills the other chair. Both
parties world ("who is taller, the Eiffel Tower or the
Statue of Liberty?") still researches.

FIX A6 — elided recall follow-ups. "and what's the
capital again?" / "what was his name again?" name an
attribute and no topic. Resolved BEFORE the research
gate: with an antecedent (the last researched question,
or an earlier user turn naming the attribute — never a
personal/assistant question), the expanded question
researches; with none, a deterministic clarification
is served — never the bare persona stub, and never a
web search of the fragment's own meaningless words.
Self-contained lane topics (weather / time / date)
are not elisions and keep their lanes.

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
SCHEDULE_ANSWER = "Your work schedule is Thu\u2013Mon, 12am\u20138am."
CATS_ANSWER = "Your cats are Whiskers, Biscuit, and Mochi."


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

    def _run_full(self, query, responder=None, agent=None,
                  record_tools=False):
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
        executed = []
        patches = [gov_ok, gov_filter]
        if record_tools:
            reg = agent.tool_registry
            orig_execute = reg.execute_tool

            def recording_execute(name, *a, **k):
                executed.append(name)
                return orig_execute(name, *a, **k)
            patches.append(patch.object(
                reg, "execute_tool", recording_execute))
        out = io.StringIO()
        _prev_cwd = os.getcwd()
        os.chdir(getattr(agent, "_test_base_dir", _prev_cwd))
        try:
            for p in patches:
                p.start()
            try:
                result = self._as_text(agent.process_query(query))
            finally:
                for p in patches:
                    p.stop()
        finally:
            os.chdir(_prev_cwd)
        return result, out.getvalue(), calls, executed

    def _fresh_first_turn(self, query, responder=None, seed=True):
        temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp_dir, True)
        agent, research_calls = _make_agent(temp_dir, seed=seed)
        result, _out, _calls, _exec = self._run_full(
            query, responder, agent=agent)
        return result, research_calls

    def _conv(self, query, agent=None):
        agent = agent if agent is not None else self.agent
        return agent._conversational_target(
            agent._normalize_for_classification(query))


# ----------------------------------------------------------------------
# FIX A1 — the no-search directive binds every search path
# ----------------------------------------------------------------------
class TestGate8NoSearchDirective(_AgentCase):
    def test_directive_detection(self):
        for q in ("don't search this — are you my friend?",
                  "do not search for that",
                  "no web: what's the weather?",
                  "no looking it up: who am I?",
                  "don't look it up",
                  "don't google it",
                  "answer offline only please",
                  "tell me without searching"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q), q)
        for q in ("search for the best pizza in Denver",
                  "what's the weather?",
                  "are you my friend?",
                  "look up the capital of France"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._has_no_search_directive(q), q)

    def test_gate_turn_executes_no_search_tools(self):
        # Gate #8's exact turn, with TOOL executions recorded
        # (the micro-probe method): through v1.2.10 the
        # research pipeline stayed out but the tool layer
        # still ran open_url + web_search and framed the
        # answer as a search result.
        result, _out, _calls, executed = self._run_full(
            "don't search this — are you my friend?",
            record_tools=True)
        self.assertEqual(self.research_calls, [])
        self.assertNotIn("web_search", executed)
        self.assertNotIn("open_url", executed)
        self.assertFalse(result.startswith("Search executed for"))
        self.assertEqual(result, PERSONA_FRIEND)

    def test_directive_wins_over_a_lookup(self):
        # "no web: what's the weather?" — the directive wins
        # over the lookup for that turn: no research entry,
        # no search tool, and the model lane's system prompt
        # carries the [NO SEARCH] note so the answer says
        # nothing was searched.
        result, _out, calls, executed = self._run_full(
            "no web: what's the weather?", record_tools=True)
        self.assertEqual(self.research_calls, [])
        self.assertNotIn("web_search", executed)
        self.assertNotIn("open_url", executed)
        systems = " ".join(s for _m, s in calls)
        self.assertIn("[NO SEARCH]", systems)

    def test_directive_scope_is_one_turn(self):
        # The same lookup researches before AND after the
        # don't-search turn: the flag is recomputed from
        # each turn's own words and binds only its turn.
        self._run_full("what's the capital of France?")
        self.assertEqual(
            self.research_calls, ["what's the capital of France?"])
        _r, _o, _c, executed = self._run_full(
            "don't search this — are you my friend?",
            record_tools=True)
        self.assertEqual(len(self.research_calls), 1)
        self.assertNotIn("web_search", executed)
        self.assertNotIn("open_url", executed)
        self._run_full("what's the capital of France?")
        self.assertEqual(len(self.research_calls), 2)

    def test_plain_search_command_still_searches(self):
        # The guard must not eat real search commands: no
        # directive, no block.
        result, _out, _calls, executed = self._run_full(
            "search for the best pizza in Denver", record_tools=True)
        self.assertIn("web_search", executed)
        self.assertTrue(result.startswith("Search executed for"))

    def test_registry_gate_refuses_search_tools(self):
        # The central choke point itself: with the agent's
        # per-turn flag on, execute_tool refuses a
        # search-backed tool WITHOUT calling it, and the
        # refusal is the honest note; with the flag off,
        # the same call executes.
        reg = self.agent.tool_registry
        called = []

        def fake_search(query):
            called.append(query)
            return "real search results"
        reg.tools = dict(reg.tools)
        reg.tools["web_search"] = fake_search
        self.agent._turn_no_search = True
        try:
            res = reg.execute_tool("web_search", "are you my friend?")
        finally:
            self.agent._turn_no_search = False
        self.assertEqual(called, [])
        self.assertIn("not to search", str(res))
        res = reg.execute_tool("web_search", "capital of France")
        self.assertEqual(called, ["capital of France"])

    def test_registry_without_agent_wiring_is_ungated(self):
        # A standalone registry has no turn to bind: the
        # gate reads the injected checker only.
        from tools.registry import ToolRegistry
        reg = ToolRegistry.__new__(ToolRegistry)
        self.assertFalse(reg._no_search_on())

    def test_fallback_handler_honors_the_directive(self):
        # The local-inference fallback's own web branch
        # ("search" in the turn) fires on the directive's
        # words; under the flag it returns the honest note
        # and executes no search tool.
        self.agent._turn_no_search = True
        reg = self.agent.tool_registry
        executed = []
        orig_execute = reg.execute_tool

        def recording_execute(name, *a, **k):
            executed.append(name)
            return orig_execute(name, *a, **k)
        _prev_cwd = os.getcwd()
        os.chdir(self.temp_dir)
        try:
            with patch.object(reg, "execute_tool", recording_execute):
                result = self.agent._handle_general_action_fallback(
                    "don't search this — are you my friend?")
        finally:
            os.chdir(_prev_cwd)
            self.agent._turn_no_search = False
        self.assertIn("not to search", result)
        self.assertNotIn("web_search", executed)
        self.assertNotIn("open_url", executed)


# ----------------------------------------------------------------------
# FIX A2 — personal-schedule claims + the singular cat fact
# ----------------------------------------------------------------------
class TestGate8PersonalSchedule(_AgentCase):
    def test_schedule_frames_claim_personal(self):
        for q in ("when is my next shift?",
                  "do I have work tonight?",
                  "do I have work tomorrow?",
                  "do I work this week?",
                  "am I working tonight?",
                  "when do I work next?"):
            with self.subTest(q=q):
                self.assertTrue(self._conv(q), q)
                self.assertTrue(
                    self.agent._is_personal_question(q), q)
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"), q)

    def test_schedule_questions_serve_the_schedule(self):
        for q in ("when is my next shift?",
                  "do I have work tonight?",
                  "am I working tomorrow?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [])
                self.assertEqual(result, SCHEDULE_ANSWER)

    def test_singular_cat_name_serves_the_cats_fact(self):
        result, research = self._fresh_first_turn(
            "what's my cat's name?")
        self.assertEqual(research, [])
        self.assertEqual(result, CATS_ANSWER)
        # The profile-level pattern, in both dresses.
        from core.profile import personal_facts_answer, \
            parse_user_profile
        profile = parse_user_profile(SEED_USER)
        for q in ("what's my cat's name", "what is my cat's name",
                  "what are my cats' names",
                  "what's my cats names"):
            with self.subTest(q=q):
                self.assertEqual(
                    personal_facts_answer(profile, q), CATS_ANSWER)

    def test_world_schedule_question_still_researches(self):
        result, research = self._fresh_first_turn(
            "what's the capital of France?")
        self.assertEqual(research, ["what's the capital of France?"])
        self.assertEqual(result, RESEARCH_SENTINEL)


# ----------------------------------------------------------------------
# FIX A3 — negation tolerance + tag questions
# ----------------------------------------------------------------------
class TestGate8NegationAndTags(_AgentCase):
    def test_negated_relationship_frames_claim(self):
        for q in ("are you NOT my friend?",
                  "aren't you my friend?",
                  "are you not happy?",
                  "don't you like me?",
                  "do you not like me?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertEqual(result, PERSONA_FRIEND, q)

    def test_tag_questions_claim_on_the_main_clause(self):
        for q in ("you're not my friend, are you?",
                  "you like me, don't you?",
                  "you are my friend, aren't you?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_bare_tag_is_never_a_lookup_clause(self):
        for clause in ("are you?", "don't you?", "isn't it?",
                       "are you", "did we?"):
            with self.subTest(clause=clause):
                self.assertTrue(self.agent._is_tag_clause(clause))
                self.assertFalse(
                    self.agent._clause_is_lookup(clause, "other"))
        for clause in ("what is the capital of France?",
                       "who wrote Hamlet?",
                       "is the store open?"):
            with self.subTest(clause=clause):
                self.assertFalse(self.agent._is_tag_clause(clause))


# ----------------------------------------------------------------------
# FIX A4 — clause guards (hypotheticals, reported speech)
# ----------------------------------------------------------------------
class TestGate8ClauseGuards(_AgentCase):
    def test_hypothetical_consequent_is_not_extracted(self):
        result, research = self._fresh_first_turn(
            "if I were rich, where would I live?")
        self.assertEqual(research, [])
        self.assertIsNone(self.agent._mixed_turn_lookup_clause(
            "if I were rich, where would I live?", "other"))

    def test_world_conditional_control_researches(self):
        result, research = self._fresh_first_turn(
            "if it's open, what's the number for Stanton Optical?")
        self.assertEqual(
            research, ["what's the number for Stanton Optical?"])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_reported_speech_advice_tail_stays_chat(self):
        result, research = self._fresh_first_turn(
            "my kid asked 'are you a robot?' — what do I tell her?")
        self.assertEqual(research, [])
        self.assertNotIn("You're Jordan Ellis Parker", result)
        self.assertNotIn("You are Jordan Ellis Parker", result)

    def test_advice_ask_standalone_is_personal(self):
        result, research = self._fresh_first_turn(
            "what do I tell her?")
        self.assertEqual(research, [])
        self.assertTrue(
            self.agent._is_personal_question("what do I tell her?"))


# ----------------------------------------------------------------------
# FIX A5 — comparison frames
# ----------------------------------------------------------------------
class TestGate8Comparisons(_AgentCase):
    def test_pair_comparisons_are_conversational(self):
        for q in ("who is taller, you or me?",
                  "are you smarter than Google?",
                  "who is taller, you or the Eiffel Tower?",
                  "do you like me more than pizza?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertTrue(self._conv(q), q)

    def test_both_world_parties_still_research(self):
        for q in ("who is taller, the Eiffel Tower or the "
                  "Statue of Liberty?",
                  "is the Eiffel Tower taller than the Statue "
                  "of Liberty?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [q], q)
                self.assertEqual(result, RESEARCH_SENTINEL, q)


# ----------------------------------------------------------------------
# FIX A6 — elided recall follow-ups
# ----------------------------------------------------------------------
class TestGate8RecallFollowups(_AgentCase):
    def test_fragment_attributes(self):
        agent = self.agent
        self.assertEqual(
            agent._recall_followup_attribute(
                "and what's the capital again?"), "capital")
        self.assertEqual(
            agent._recall_followup_attribute(
                "what was his name again?"), "name")
        # A complete question is not a fragment.
        self.assertIsNone(agent._recall_followup_attribute(
            "what's the capital of France again?"))
        # Self-contained lane topics are not elisions.
        self.assertIsNone(agent._recall_followup_attribute(
            "what's the weather again?"))
        self.assertIsNone(agent._recall_followup_attribute(
            "what's the time again?"))
        # Not a recall shape at all.
        self.assertIsNone(agent._recall_followup_attribute(
            "what's the capital of France?"))
        self.assertIsNone(agent._recall_followup_attribute(
            "are you my friend?"))

    def test_followup_expands_against_the_researched_topic(self):
        # Gate #8's A1b sequence, one agent: research, a
        # chat turn, then the elided follow-up — the
        # EXPANDED question researches.
        self._run_full("what's the capital of France?")
        self.assertEqual(
            self.research_calls, ["what's the capital of France?"])
        self._run_full("are you my friend?")
        result, _o, _c, _e = self._run_full(
            "and what's the capital again?")
        self.assertEqual(
            self.research_calls,
            ["what's the capital of France?",
             "what's the capital of France?"])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_followup_without_antecedent_clarifies(self):
        # Gate #8's A1c: a chat turn first, then the
        # fragment — no antecedent anywhere, so the answer
        # is a clarification, never the bare persona stub.
        self._run_full("are you my friend?")
        result, _o, _c, _e = self._run_full(
            "and what's the capital again?")
        self.assertEqual(self.research_calls, [])
        self.assertNotEqual(result, PERSONA_FRIEND)
        self.assertIn("Which capital", result)

    def test_bare_fragment_without_antecedent_clarifies(self):
        result, research = self._fresh_first_turn(
            "what was his name again?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, PERSONA_FRIEND)
        self.assertIn("Which name", result)

    def test_personal_antecedent_is_never_researched(self):
        # The only earlier topic is the user's own name
        # fact: a personal antecedent is skipped, so the
        # fragment clarifies instead of putting the user's
        # name question on the web.
        self._run_full("what's my name?")
        result, _o, _c, _e = self._run_full(
            "what was his name again?")
        self.assertEqual(self.research_calls, [])
        self.assertIn("Which name", result)

    def test_lane_topics_keep_their_lanes(self):
        result, research = self._fresh_first_turn(
            "what's the weather again?")
        self.assertEqual(research, ["what's the weather again?"])
        self.assertEqual(result, RESEARCH_SENTINEL)


if __name__ == "__main__":
    unittest.main()
