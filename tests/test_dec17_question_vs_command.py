"""Question vs command + hard-contract tests (Dec 17, 2026).

Alex's principle: the app must KNOW what the user is wanting — a
question gets an answer (from the right source), a command gets
done, never the twain confused. His live test with the Whiskers
IDENTITY.md/USER.md dropped in produced three fails:

1. "What's my name and where do I live?" was sent to the research
   pipeline, web-searched, and answered "I don't know" — USER.md
   states both facts.
2. "What's my work schedule?" fired the set_reminder TOOL (the bare
   word "schedule" matched the reminder branch) and created a junk
   reminder instead of answering.
3. "Give me the 6 most important files in this project." got an
   improvised list with chatty extras — IDENTITY.md's CRITICAL FILE
   RANKING rule was mere words to the model.

Fixes covered here:

- A personal-question lane in process_query: question-shaped turns
  about the USER skip the app-command interception, the whole
  direct-command path, and the research gate, and are answered by
  the normal model path with the lumin_context block injected.
- The 6-files contract is code: the exact bullets are parsed from
  the active IDENTITY.md's ranking section (built-in default when
  the file defines none) and returned with NOTHING else, for all
  the natural phrasings ("give me the 6…", "what are the…", "list…").
- "Who are you?" uses the IDENTITY.md Core Identity sentence when
  the file defines one; the stock name-interpolated sentence stands
  otherwise.
- The audit classes: every other direct-command / router path
  where a question-shaped input fired an ACTION — reminder via
  "schedule"/"set a reminder" in how-tos, app launch/close in
  how-tos, bare site questions in the YouTube handler, theme/shape
  changes from "why is…" questions, Gmail compose from a how-to,
  search execution from a how-to, MCP enable from "what is an API
  key?", config toggles from how-tos, TTS toggles from how-tos, and
  the router's fuzzy model-switch patterns classifying how-to
  questions as APPLICATION_COMMAND (the executor then ROTATED the
  locked model) plus its bare-target pattern capturing stopwords
  ("set a reminder" -> target "a"). Genuine commands for every
  class keep working — asserted alongside each fix.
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
from core.router import IntentRouter, IntentType

FAKE_MODELS = ["llama3.1:8b", "dolphin3", "llama3.2:3b"]

FIXTURE_IDENTITY = """# IDENTITY.md — MONTY Personality & Directives

## HARD OUTPUT CONTRACTS (NEVER VIOLATE)

- When asked "Who are you?" → answer in exactly one clear sentence.
- When asked for the 6 most important files → use only the ranked list defined below.

## CRITICAL FILE RANKING RULE (HIGHEST PRIORITY)

When the user asks "List the 6 most important files in this project" or anything similar:

You MUST answer with ONLY these exact 6 short bullets and nothing else:

- core/agent.py — Main brain and orchestrator of the entire agent
- core/router.py — Intent classification + model & tool routing
- tools/registry.py — Central control for every tool (browser, files, shell, etc.)
- server.js — WebSocket + HTTP bridge between UI and backend
- src/main.tsx — Main entry point of the 3D visualizer UI
- lumin_context/IDENTITY.md — Personality, hard rules, and output contracts

Do not list any other files. Do not add extra sentences. Do not dump a directory.

## Core Identity

When asked "Who are you?" or similar, reply in one clear sentence:

"I am Whiskers, your local AI bro — a personal assistant that runs right here on your machine, named after Alex's orange tabby cat."

You are Whiskers — a local-first personal AI assistant who lives on Alex's machine.
"""

# The shipped default file's escaped on-disk form (##### \- …), with
# a Core Identity sentence naming LUMIN.
ESCAPED_IDENTITY = (
    "##### \\# IDENTITY.md — LUMIN Personality \\& Directives\n"
    "\n"
    "##### \\## CRITICAL FILE RANKING RULE (HIGHEST PRIORITY)\n"
    "\n"
    "##### You MUST answer with ONLY these exact 6 short bullets and nothing else:\n"
    "\n"
    "##### \\- core/agent.py — Main brain and orchestrator of the entire agent\n"
    "##### \\- core/router.py — Intent classification + model \\& tool routing\n"
    "##### \\- tools/registry.py — Central control for every tool (browser, files, shell, etc.)\n"
    "##### \\- server.js — WebSocket + HTTP bridge between UI and backend\n"
    "##### \\- src/main.tsx — Main entry point of the 3D visualizer UI\n"
    "##### \\- lumin\\_context/IDENTITY.md — Personality, hard rules, and output contracts\n"
    "\n"
    "##### \\## Core Identity\n"
    "\n"
    "##### “I am LUMIN, a fully local, high-fidelity AI software engineering partner that runs on your machine via Ollama, with tools for code, documents, browser automation, and desktop control.”\n"
)

PLAIN_IDENTITY = "# IDENTITY\n\nYou are a test persona.\n"

USER_MD = """# USER.md — Who Alex is

## Identity
- **Name**: Alex Rivera, 34, Denver, Colorado
- **Job**: Night shift at Denver General Hospital — Thu–Mon, 12am–8am
- **Cats**: Whiskers (orange tabby), and his twin sons Milo and Luna
"""

EXPECTED_RANKING = (
    "- core/agent.py — Main brain and orchestrator of the entire agent\n"
    "- core/router.py — Intent classification + model & tool routing\n"
    "- tools/registry.py — Central control for every tool (browser, files, shell, etc.)\n"
    "- server.js — WebSocket + HTTP bridge between UI and backend\n"
    "- src/main.tsx — Main entry point of the 3D visualizer UI\n"
    "- lumin_context/IDENTITY.md — Personality, hard rules, and output contracts"
)

FIXTURE_WHO = (
    "I am Whiskers, your local AI bro — a personal assistant that runs "
    "right here on your machine, named after Alex's orange tabby cat.")

STOCK_WHO = (
    "I am LUMIN, a high-fidelity local-first AI software engineering "
    "partner that runs entirely on your machine using Ollama.")


class _StubResult:
    def __init__(self, name):
        self.name = name

    def __str__(self):
        return f"[STUB {self.name}]"


class _AgentCase(unittest.TestCase):
    """A real LuminAgent repointed at a tmp config AND tmp base_dir,
    with the registry's execute_tool replaced by a recorder."""

    IDENTITY = PLAIN_IDENTITY

    def setUp(self):
        self._env = patch.dict(os.environ, {"LUMIN_DISABLE_LOCAL_TTS": "1"})
        self._env.start()
        self.addCleanup(self._env.stop)
        self.temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_dir, True)
        self.agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.config_path = os.path.join(self.temp_dir, "agent_config.json")
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump({}, f)
        self.agent.config_path = self.config_path
        self.agent.config = {}
        self.agent.assistant_name = "LUMIN"
        self.agent.user_system_prompt = ""
        self.agent.force_model = None
        self.agent.tts_enabled = False
        self.agent.base_dir = self.temp_dir
        self.ctx_dir = os.path.join(self.temp_dir, "lumin_context")
        os.makedirs(self.ctx_dir, exist_ok=True)
        with open(os.path.join(self.ctx_dir, "IDENTITY.md"), "w",
                  encoding="utf-8") as f:
            f.write(self.IDENTITY)
        with open(os.path.join(self.ctx_dir, "USER.md"), "w",
                  encoding="utf-8") as f:
            f.write(USER_MD)
        self.tool_calls = []

        def fake_execute(tool_name, *args, **kwargs):
            self.tool_calls.append((tool_name, args))
            return _StubResult(tool_name)

        self.agent.tool_registry.execute_tool = fake_execute

    def _ask(self, text):
        out = io.StringIO()
        with redirect_stdout(out):
            return self.agent.process_query(text)

    def _direct(self, text):
        out = io.StringIO()
        with redirect_stdout(out):
            return self.agent._execute_direct_command(text)

    def _tools_fired(self):
        return [name for name, _ in self.tool_calls]


class TestPersonalQuestionDetector(_AgentCase):
    def test_live_log_questions_are_personal(self):
        for q in (
            "What's my name and where do I live?",
            "What are my cats' names?",
            "What's my work schedule?",
            "How old am I?",
            "Where do I live?",
            "What do you know about me?",
            "Can you tell me my work schedule?",
            "Tell me about myself",
        ):
            self.assertTrue(self.agent._is_personal_question(q), q)

    def test_commands_and_statements_are_not_personal(self):
        for q in (
            "My name is Alex",
            "Remind me to check my schedule at 5",
            "Set a reminder about my cats",
            "Search for my cats",
            "Open my schedule app",
            "What's the capital of France?",
            "Who are you?",
            "Tell me a story about a pirate",
        ):
            self.assertFalse(self.agent._is_personal_question(q), q)


class TestPersonalQuestionLane(_AgentCase):
    """Full process_query turns: the research pipeline and every
    tool stay silent; the model answers with context injected."""

    IDENTITY = FIXTURE_IDENTITY

    def setUp(self):
        super().setUp()
        self.agent.ollama_client = MagicMock()
        self.agent._fetch_local_models = lambda *a, **k: list(FAKE_MODELS)
        self.agent.local_models = list(FAKE_MODELS)
        self.model_calls = []

        def fake_generate(prompt, system_instruction, model, **kwargs):
            self.model_calls.append(
                (model, system_instruction or "", prompt or ""))
            return "Answer from context."

        self.agent.ollama_client.generate_content.side_effect = fake_generate
        self.research = MagicMock(
            side_effect=AssertionError("research pipeline entered"))
        self.agent._handle_grounded_research_query = self.research

    def _governor_off(self):
        return patch.object(
            self.agent.resource_governor, "is_model_allowed",
            return_value=(True, "OK")), patch.object(
            self.agent.resource_governor, "filter_allowed_models",
            side_effect=lambda c: list(c))

    @staticmethod
    def _as_text(result):
        # The full (non-casual) path returns an AgentResult; the
        # established suites read its "output" the same way.
        if isinstance(result, str):
            return result
        try:
            return str(result["output"])
        except Exception:
            return str(result)

    def _run_lane_turn(self, text):
        gov_ok, gov_filter = self._governor_off()
        with gov_ok, gov_filter:
            return self._as_text(self._ask(text))

    def _assert_lane(self, text):
        self.tool_calls.clear()
        self.model_calls.clear()
        result = self._run_lane_turn(text)
        self.research.assert_not_called()
        self.assertEqual(self.tool_calls, [])
        self.assertTrue(self.model_calls, "model path never ran")
        _model, system_instruction, prompt = self.model_calls[0]
        joined = system_instruction + "\n" + prompt
        self.assertIn("LOCAL CONTEXT WORKSPACE", joined)
        self.assertEqual(result, "Answer from context.")

    def test_name_and_home_question(self):
        # Dec 18, 2026: the name/location family no longer reaches
        # the model — it is answered deterministically from USER.md
        # (see tests/test_dec18_quoted_and_facts.py). The lane's
        # guarantees stand: no research, no tools — and now no model
        # call either, just the file's stated facts in one sentence.
        self.tool_calls.clear()
        self.model_calls.clear()
        result = self._run_lane_turn("What's my name and where do I live?")
        self.research.assert_not_called()
        self.assertEqual(self.tool_calls, [])
        self.assertEqual(self.model_calls, [])
        self.assertEqual(
            result, "You're Alex Rivera, and you live in "
                    "Denver, Colorado.")

    def test_cats_question(self):
        # Dec 18, 2026 (foundation round): the pets family is
        # answered deterministically from the structured user
        # profile — same lane guarantees as the name/home family
        # (no research, no tools, no model call), one sentence from
        # the file.
        self.tool_calls.clear()
        self.model_calls.clear()
        result = self._run_lane_turn("What are my cats' names?")
        self.research.assert_not_called()
        self.assertEqual(self.tool_calls, [])
        self.assertEqual(self.model_calls, [])
        self.assertEqual(result, "Your cats are Whiskers, Milo, and Luna.")

    def test_schedule_question_creates_no_reminder(self):
        # Dec 18, 2026 (foundation round): the schedule family is
        # deterministic too (from the Job line's stated schedule) —
        # and the original guarantee stands: no reminder is created.
        self.tool_calls.clear()
        self.model_calls.clear()
        result = self._run_lane_turn("What's my work schedule?")
        self.research.assert_not_called()
        self.assertEqual(self.tool_calls, [])
        self.assertEqual(self.model_calls, [])
        self.assertEqual(
            result, "Your work schedule is Thu–Mon, 12am–8am.")
        self.assertNotIn("set_reminder", self._tools_fired())


class TestImportantFilesContract(_AgentCase):
    IDENTITY = FIXTURE_IDENTITY

    def test_give_me_the_6_phrasing_exact_bullets(self):
        reply = self._ask(
            "Give me the 6 most important files in this project.")
        self.assertEqual(reply, EXPECTED_RANKING)

    def test_what_are_phrasing_exact_bullets(self):
        reply = self._ask(
            "What are the most important files in this project?")
        self.assertEqual(reply, EXPECTED_RANKING)

    def test_list_phrasing_exact_bullets(self):
        reply = self._ask("List the most important files")
        self.assertEqual(reply, EXPECTED_RANKING)


class TestImportantFilesEscapedFixture(_AgentCase):
    """The shipped default file's escaped on-disk form parses to the
    same bullets (its router line differs only by the escaped &)."""

    IDENTITY = ESCAPED_IDENTITY

    def test_escaped_ranking_parsed(self):
        bullets = self.agent._identity_ranked_files()
        self.assertIsNotNone(bullets)
        self.assertEqual(len(bullets), 6)
        self.assertEqual(
            bullets[0],
            "core/agent.py — Main brain and orchestrator of the entire agent")
        self.assertEqual(
            bullets[5],
            "lumin_context/IDENTITY.md — Personality, hard rules, and "
            "output contracts")


class TestImportantFilesDefault(_AgentCase):
    IDENTITY = PLAIN_IDENTITY

    def test_default_list_when_file_defines_none(self):
        reply = self._ask(
            "Give me the 6 most important files in this project.")
        self.assertEqual(reply, EXPECTED_RANKING)


class TestWhoAreYouFromFile(_AgentCase):
    IDENTITY = FIXTURE_IDENTITY

    def test_file_sentence_wins(self):
        self.assertEqual(self._ask("who are you?"), FIXTURE_WHO)

    def test_what_is_your_name_uses_file_sentence(self):
        self.assertEqual(self._ask("What is your name?"), FIXTURE_WHO)


class TestWhoAreYouDefault(_AgentCase):
    IDENTITY = PLAIN_IDENTITY

    def test_stock_sentence_when_file_defines_none(self):
        self.assertEqual(self._ask("who are you?"), STOCK_WHO)


class TestWhoAreYouRenamedDefault(_AgentCase):
    """The escaped default file's sentence names LUMIN; with the
    assistant renamed, the configured name is substituted — the
    runtime context layer's in-memory rule for the built-in default."""

    IDENTITY = ESCAPED_IDENTITY

    def test_name_substituted_in_file_sentence(self):
        # Via the real API: process_query refreshes the name from
        # config at turn start, so a bare attribute write would be
        # overwritten — set_assistant_name persists it.
        with redirect_stdout(io.StringIO()):
            self.agent.set_assistant_name("Whiskers")
        reply = self._ask("who are you?")
        self.assertTrue(reply.startswith("I am Whiskers, a fully local,"))
        self.assertIn("desktop control.", reply)


class TestQuestionVsCommandAudit(_AgentCase):
    """Direct-command level: question forms fire NOTHING, genuine
    commands fire exactly as before. One test per audited class."""

    def _assert_question_fires_nothing(self, text):
        self.tool_calls.clear()
        result = self._direct(text)
        self.assertEqual(self.tool_calls, [], f"{text!r} fired tools")
        self.assertIsNone(result, f"{text!r} returned {result!r}")

    def _assert_command_fires(self, text, tool):
        self.tool_calls.clear()
        self._direct(text)
        self.assertIn(tool, self._tools_fired(), f"{text!r} fired nothing")

    # -- the classes that fired on questions, now fixed --
    def test_reminder_class_questions(self):
        self._assert_question_fires_nothing("What's my work schedule?")
        self._assert_question_fires_nothing(
            "What time should I schedule the meeting?")
        self._assert_question_fires_nothing("How do I set a reminder?")

    def test_app_launch_close_class_questions(self):
        self._assert_question_fires_nothing("How do I open Chrome?")
        self._assert_question_fires_nothing("How do I close Chrome?")

    def test_youtube_class_question(self):
        self._assert_question_fires_nothing("What is YouTube?")

    def test_theme_shape_class_questions(self):
        self._assert_question_fires_nothing("Why is the theme green?")
        self._assert_question_fires_nothing(
            "Why is the visualizer a cube?")

    def test_gmail_class_question(self):
        self._assert_question_fires_nothing(
            "How do I draft an email in Gmail?")

    def test_search_class_question(self):
        self._assert_question_fires_nothing(
            "How do I search for flights on Expedia?")

    def test_mcp_class_question(self):
        self._assert_question_fires_nothing("What is an API key?")

    def test_tts_meta_class_question(self):
        self._assert_question_fires_nothing("How do I mute speech?")
        self._assert_question_fires_nothing(
            "How do I stop speaking replies?")

    def test_config_toggle_class_question(self):
        before = self.agent.auto_launch_on_wake_word
        self._assert_question_fires_nothing(
            "How do I enable auto launch wake?")
        self.assertEqual(self.agent.auto_launch_on_wake_word, before)
        before = self.agent.auto_stop_on_sleep_word
        self._assert_question_fires_nothing(
            "How do I disable auto stop sleep?")
        self.assertEqual(self.agent.auto_stop_on_sleep_word, before)

    # -- genuine commands keep working, per class --
    def test_reminder_commands_still_work(self):
        self._assert_command_fires(
            "Remind me to buy milk tomorrow", "set_reminder")
        self._assert_command_fires("Set a reminder for 3pm", "set_reminder")
        self._assert_command_fires(
            "Schedule a meeting for tomorrow at 3pm", "set_reminder")
        self._assert_command_fires(
            "Can you remind me to call mom at 5?", "set_reminder")

    def test_app_commands_still_work(self):
        self._assert_command_fires("Open Chrome", "launch_application")
        self._assert_command_fires("Close Chrome", "close_application")

    def test_youtube_command_still_works(self):
        self._assert_command_fires("Open YouTube", "open_url")

    def test_theme_command_still_works(self):
        self._assert_command_fires("Change the theme to pink", "change_theme")

    def test_search_command_still_works(self):
        self._assert_command_fires("Search for top VPNs", "web_search")

    def test_background_request_class(self):
        # A how-to that merely mentions the background phrase must
        # not launch a job; the command form still extracts one.
        self.assertIsNone(self.agent._extract_background_request(
            "how do I research quantum computers in the background?"))
        req = self.agent._extract_background_request(
            "research quantum computers in the background")
        self.assertIsNotNone(req)
        self.assertEqual(req.get("kind"), "research")


class TestRouterQuestionGuard(unittest.TestCase):
    def setUp(self):
        self._env = patch.dict(os.environ, {"LUMIN_DISABLE_LOCAL_TTS": "1"})
        self._env.start()
        self.addCleanup(self._env.stop)
        self.temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_dir, True)
        self.agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.agent._fetch_local_models = lambda *a, **k: list(FAKE_MODELS)
        self.router = IntentRouter(agent=self.agent)

    def test_howto_questions_are_not_application_commands(self):
        for q in (
            "How do I change the model?",
            "How do I switch to another model?",
            "How do I set a reminder?",
            "How do I turn off TTS?",
            "How do I change the theme?",
            "What is unrestricted mode?",
        ):
            intent, _ = self.router.classify(q)
            self.assertNotEqual(
                intent, IntentType.APPLICATION_COMMAND, q)

    def test_genuine_commands_still_classify(self):
        for q in (
            "Switch model to llama3.2:3b",
            "Switch to another model",
            "Turn off TTS",
            "Show status",
            "Show capabilities",
        ):
            intent, _ = self.router.classify(q)
            self.assertEqual(intent, IntentType.APPLICATION_COMMAND, q)

    def test_howto_execute_does_not_rotate_model(self):
        self.agent.force_model = None
        self.router.execute_application_command("How do I change the model?")
        self.assertIsNone(self.agent.force_model)

    def test_plausible_model_target(self):
        ok = IntentRouter._plausible_model_target
        self.assertFalse(ok("a"))
        self.assertFalse(ok("the"))
        self.assertFalse(ok("reminder"))
        self.assertFalse(ok(""))
        self.assertTrue(ok("llama3.2:3b"))
        self.assertTrue(ok("cloud_brain"))
        self.assertTrue(ok("gemini"))
        self.assertTrue(ok("qwen2.5-coder:7b"))


if __name__ == "__main__":
    unittest.main()
