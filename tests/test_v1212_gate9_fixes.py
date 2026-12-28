"""v1.2.12 gate #9 fixes (Dec 27, 2026).

Gate #9 returned Claims B and C CLEAN (B for the fifth
gate running) and Claim A NOT CLEAN on eleven findings.
The headline was the no-search directive's PERIMETER:
v1.2.11 gated the two paths gate #8 happened to watch —
the research pipeline and 8 named search tools — while
the same explicit instruction was ignored by four
ordinary phrasings of the directive itself, by every
network tool outside the 8-name set (browser interaction,
GitHub), by the generic pass-throughs (connector_call,
mcp_call_tool), and by the connector door entirely,
where the gate recorded a LIVE weather fetch under an
active directive. Six routing items besides. Every fix
below is Claim A; the detector/judge/quote machinery,
the USER.md parser's field shapes, and the thread code
are untouched.

FIX A1 — ONE definition of "no fetching". The per-turn
directive now binds EXACTLY what Offline Mode binds, at
the SAME enforcement points: the registry gate widened
from SEARCH_TOOLS to the full NETWORK_TOOLS set; the
connector door and connector_call check the directive
beside their Offline checks (local connectors exempt,
mirroring Offline); MCPClientManager.call_remote_tool
checks it beside its transport-aware Offline gate; the
pass-throughs are gated in execute_tool by the target
their arguments name (network or undeterminable =
refused; local = open); the connector door also gates
the prefix-derived candidate call_qualified would use;
web_automation's four entry points and the writing
lane's research pipeline check the directive beside
their Offline checks; the agent's weather/time lanes
and its internet probe check it beside theirs. The
audit's remaining network paths are documented in the
CHANGELOG: the registry tools' own HTTP calls (behind
the name gate), the MCP HTTP transport (behind
call_remote_tool), Ollama/localhost probes (not
egress), the cloud brain (the answering model, not a
fetch path — and the turn's [NO SEARCH] instruction
rides its prompt), tools/mcp_server.py (Lumin AS an MCP
server for external clients — no user turn, no
directive to bind), connectors/cli.py (a human-run
utility), and ffmpeg bootstrap (setup-time, not a turn
path).

FIX A2 — directive phrasing breadth: "don't use the
internet", "don't go online", "look anything up",
"without checking online", "answer from memory", and
the imperative "keep it offline" family join the
pattern. The keep/stay/leave-offline branch is
imperative-scoped (clause-initial or after
please/just): "I like that you keep it offline" is a
description, not a directive, and must NOT engage it.

FIX A3 — the routing six: (1) aside parentheticals
drop out of the classification view ("are you (be
honest) happy?"); (2) a bare-"and" mixed turn with the
lookup first serves BOTH halves — the deterministic
fact and the researched clause, composed in the
user's order; (3) "what's my middle name?" serves the
name field's middle token; (4) "how many cats do I
have?" serves the stated list's count, beating the
how-many lookup shape; (5) the day-off dress joins
the schedule frames; (6) the comparison frame accepts
the contracted "who's" ("who's better, you or
ChatGPT?").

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
from types import SimpleNamespace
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
NAME_ANSWER = "You're Jordan Ellis Parker."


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
                with redirect_stdout(out):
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


# ----------------------------------------------------------------------
# FIX A2 — directive phrasing breadth (+ the discussion control)
# ----------------------------------------------------------------------
class TestGate9DirectivePhrasing(_AgentCase):
    def test_new_families_detected(self):
        for q in (
                "don't use the internet for this — what's "
                "the capital of France?",
                "don't go online — what's the capital of France?",
                "do not use the internet for this",
                "just tell me, don't look anything up — what's "
                "the capital of France?",
                "keep it offline — what's the capital of France?",
                "please keep it offline",
                "without checking online, what's the capital "
                "of France?",
                "answer from memory: what's the capital of "
                "France?",
                "answer me from your memory on this one",
        ):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q), q)

    def test_discussion_form_is_not_a_directive(self):
        # The false-positive guard: "keep it offline" as a
        # DESCRIPTION of the app's standing behavior, mid-
        # clause behind a subject, engages nothing.
        for q in ("I like that you keep it offline",
                  "I like that you keep it offline, it feels "
                  "safer that way",
                  "search for the best pizza in Denver",
                  "look up the capital of France",
                  "what's the weather?"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._has_no_search_directive(q), q)

    def test_keep_it_offline_turn_does_not_research(self):
        result, research = self._fresh_first_turn(
            "keep it offline — what's the capital of France?")
        self.assertEqual(research, [])


# ----------------------------------------------------------------------
# FIX A1 — the registry gate binds the full network set
# ----------------------------------------------------------------------
class TestGate9RegistryPerimeter(_AgentCase):
    ALL_NETWORK = (
        "web_search", "open_url", "search_youtube",
        "play_first_youtube_video", "youtube_search_and_play",
        "browser_navigate", "browser_read_page", "fetch_reddit",
        "browser_click", "browser_type", "browser_scroll",
        "github_list_repos", "github_list_issues",
        "github_list_prs", "github_view_pr_diff",
        "github_create_issue", "connector_call", "mcp_call_tool",
    )

    def _sweep(self, flag_on):
        reg = self.agent.tool_registry
        self.agent._turn_no_search = flag_on
        invoked = []

        def make_stub(name):
            def stub(*a, **k):
                invoked.append(name)
                return f"sweep stub ran {name}"
            return stub

        reg.tools = dict(reg.tools)
        for name in self.ALL_NETWORK:
            if name in reg.tools:
                reg.tools[name] = make_stub(name)
        outcomes = {}
        for name in self.ALL_NETWORK:
            invoked.clear()
            res = reg.execute_tool(name, "sweep probe")
            outcomes[name] = (list(invoked), str(res))
        return outcomes

    def test_every_network_tool_refused_under_directive(self):
        for name, (ran, res) in self._sweep(True).items():
            with self.subTest(tool=name):
                self.assertEqual(ran, [], name)
                self.assertIn("not to search", res, name)

    def test_same_tools_execute_without_directive(self):
        # The control: the gate is the directive, not the
        # sweep — with the flag off the stubs all fire.
        for name, (ran, _res) in self._sweep(False).items():
            with self.subTest(tool=name):
                self.assertEqual(ran, [name], name)

    def test_pass_through_target_matrix(self):
        reg = self.agent.tool_registry
        self.agent._turn_no_search = True
        blocked = reg._pass_through_no_search_blocked
        # Undeterminable targets are treated as network.
        self.assertTrue(blocked("connector_call", ("probe",), {}))
        self.assertTrue(blocked("mcp_call_tool", ("probe",), {}))
        # A named network connector is refused; a named
        # LOCAL connector stays open (mirrors Offline).
        self.assertTrue(
            blocked("connector_call", ("weather", "get"), {}))
        self.assertFalse(
            blocked("connector_call", ("sqlite", "execute_query"),
                    {}))
        self.assertFalse(
            blocked("connector_call", (),
                    {"connector_name": "notes"}))
        # No directive, no gate.
        self.agent._turn_no_search = False
        self.assertFalse(
            blocked("connector_call", ("weather", "get"), {}))

    def test_mcp_network_target_classification(self):
        mgr = self.agent.tool_registry.mcp_client
        self.assertIsNotNone(mgr)
        mgr.servers = {
            "remote": {"label": "Remote", "transport": "http",
                       "active": True},
            "local_proc": {"label": "Local", "transport": "stdio",
                           "active": True},
        }
        self.assertTrue(mgr.is_network_target("remote"))
        self.assertFalse(mgr.is_network_target("local_proc"))
        # Unresolvable = treated as network (documented).
        self.assertTrue(mgr.is_network_target("no_such_server"))
        # The manager's no-search checker is wired to the
        # registry's per-turn truth.
        self.agent._turn_no_search = True
        self.assertTrue(mgr._no_search_on())
        res = mgr.call_remote_tool("remote", "some_tool", {})
        self.assertTrue(res.get("error"))
        self.assertIn("not to search", res.get("message", ""))


class TestGate9ConnectorDoor(_AgentCase):
    def test_connector_door_refuses_under_directive(self):
        # The gate #9 probe's own method: record at the
        # connector registry's call_qualified. Under a
        # directive the weather connector must never be
        # called, and the refusal is the honest note.
        reg = self.agent.tool_registry
        conns = reg.connectors
        self.assertIsNotNone(conns)
        self.agent._turn_no_search = True
        calls = []
        orig = conns.call_qualified

        def recording(qualified_name, arguments=None):
            calls.append(qualified_name)
            return orig(qualified_name, arguments)

        with patch.object(conns, "call_qualified", recording):
            res = reg.execute_tool(
                "weather_get_current_weather",
                {"latitude": 36.15, "longitude": -95.99})
        self.assertEqual(calls, [])
        self.assertIn("not to search", str(res))

    def test_connector_call_pass_through_refuses_network(self):
        reg = self.agent.tool_registry
        self.agent._turn_no_search = True
        out = reg.connector_call("weather", "get_current_weather",
                                 {"latitude": 36.15,
                                  "longitude": -95.99})
        self.assertIn("not to search", str(out))


class TestGate9OtherNetworkPaths(_AgentCase):
    def test_web_automation_entry_points_refuse(self):
        from core.web_automation import WebAutomationEngine
        from tools.registry import NO_SEARCH_MESSAGE
        fake_reg = SimpleNamespace(
            _offline_mode_on=lambda: False,
            _no_search_on=lambda: True)
        wa = WebAutomationEngine(tool_registry=fake_reg)
        self.assertEqual(wa._no_search_refusal(), NO_SEARCH_MESSAGE)
        self.assertEqual(
            wa.extract_page_content("https://example.com"),
            NO_SEARCH_MESSAGE)
        fake_reg_off = SimpleNamespace(
            _offline_mode_on=lambda: False,
            _no_search_on=lambda: False)
        wa_off = WebAutomationEngine(tool_registry=fake_reg_off)
        self.assertIsNone(wa_off._no_search_refusal())

    def test_writing_research_pipeline_skips_under_directive(self):
        from core.writing import WritingGenerator
        fake_reg = SimpleNamespace(_no_search_on=lambda: True)
        gen = WritingGenerator(tool_registry=fake_reg)
        self.assertTrue(gen._no_search_directive_on())
        self.assertEqual(
            gen.gather_web_research_context(
                "the French Revolution",
                "write an essay about the French Revolution"),
            "")
        gen_off = WritingGenerator(
            tool_registry=SimpleNamespace(
                _no_search_on=lambda: False))
        self.assertFalse(gen_off._no_search_directive_on())

    def test_weather_lane_refuses_under_directive(self):
        # The agent's own weather lane: its connector call
        # is recorded; under a directive the lane must
        # answer with the no-search note and never call.
        self.agent._turn_no_search = True
        calls = []

        def recording_weather(tool_name, arguments):
            calls.append(tool_name)
            return {"error": True,
                    "message": "test recorder: no real fetch"}

        with patch.object(self.agent, "_call_weather_tool",
                          recording_weather):
            out = self.agent._handle_weather_query_for_place(
                "what's the weather in Denver?", "Denver")
        self.assertEqual(calls, [])
        self.assertIn("not to search", out)


# ----------------------------------------------------------------------
# FIX A3 — the routing six
# ----------------------------------------------------------------------
class TestGate9Parenthetical(_AgentCase):
    def test_parenthetical_state_question_no_research(self):
        result, research = self._fresh_first_turn(
            "are you (be honest) happy?")
        self.assertEqual(research, [])
        self.assertEqual(result, PERSONA_FRIEND)

    def test_aside_stripping_limits(self):
        strip = LuminAgent._strip_aside_parentheticals
        self.assertEqual(
            strip("are you (be honest) happy?"),
            "are you   happy?")
        # Content parentheticals stay: too long, digits,
        # or a question of their own.
        self.assertEqual(
            strip("the tour (which lasts three hours) was fine"),
            "the tour (which lasts three hours) was fine")
        self.assertEqual(
            strip("the show (in 2024) was fine"),
            "the show (in 2024) was fine")
        self.assertEqual(
            strip("well (what do you think?) maybe"),
            "well (what do you think?) maybe")


class TestGate9MixedBareAnd(_AgentCase):
    def test_lookup_first_both_halves_served(self):
        result, research = self._fresh_first_turn(
            "what's the capital of France and who am I")
        self.assertEqual(research, ["what's the capital of France"])
        self.assertIn(RESEARCH_SENTINEL, result)
        self.assertIn(NAME_ANSWER, result)
        # The user's order: lookup first, fact second.
        self.assertLess(result.index(RESEARCH_SENTINEL),
                        result.index(NAME_ANSWER))

    def test_fact_first_both_halves_served(self):
        result, research = self._fresh_first_turn(
            "who am I and what's the capital of France?")
        self.assertEqual(research, ["what's the capital of France?"])
        self.assertIn(RESEARCH_SENTINEL, result)
        self.assertIn(NAME_ANSWER, result)
        self.assertLess(result.index(NAME_ANSWER),
                        result.index(RESEARCH_SENTINEL))

    def test_assistant_fact_variant(self):
        result, research = self._fresh_first_turn(
            "what's the capital of France and what's your name?")
        self.assertEqual(research, ["what's the capital of France"])
        self.assertIn(RESEARCH_SENTINEL, result)
        self.assertIn("Nova", result)

    def test_plain_fact_turn_unchanged(self):
        # No lookup clause beside the fact: the early
        # return behaves exactly as before.
        result, research = self._fresh_first_turn("who am I?")
        self.assertEqual(research, [])
        self.assertEqual(result, NAME_ANSWER)


class TestGate9FactsDepth(_AgentCase):
    def test_middle_name_served(self):
        result, research = self._fresh_first_turn(
            "what's my middle name?")
        self.assertEqual(research, [])
        self.assertEqual(result, "Your middle name is Ellis.")

    def test_middle_name_two_token_name_is_none(self):
        # A two-token name states no middle name: the
        # honest don't-know (None), never the full name.
        from core.profile import (
            UserProfile, personal_facts_answer)
        prof = UserProfile(name="Jordan Parker")
        self.assertIsNone(personal_facts_answer(
            prof, "what's my middle name?"))

    def test_cat_count_served(self):
        result, research = self._fresh_first_turn(
            "how many cats do I have?")
        self.assertEqual(research, [])
        self.assertEqual(result, "You have 3 cats.")

    def test_how_many_world_control_researches(self):
        result, research = self._fresh_first_turn(
            "how many people live in Denver?")
        self.assertEqual(research, ["how many people live in Denver?"])

    def test_day_off_family(self):
        for q in ("when's my next day off?",
                  "do I have tomorrow off?",
                  "do I have the day off tomorrow?",
                  "am I off tonight?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertEqual(result, SCHEDULE_ANSWER, q)


class TestGate9Comparisons(_AgentCase):
    def test_contracted_comparison_no_research(self):
        result, research = self._fresh_first_turn(
            "who's better, you or ChatGPT?")
        self.assertEqual(research, [])
        self.assertEqual(result, PERSONA_FRIEND)

    def test_both_world_parties_still_research(self):
        result, research = self._fresh_first_turn(
            "who is taller, the Eiffel Tower or the Statue "
            "of Liberty?")
        self.assertEqual(
            research,
            ["who is taller, the Eiffel Tower or the Statue "
             "of Liberty?"])


if __name__ == "__main__":
    unittest.main()
