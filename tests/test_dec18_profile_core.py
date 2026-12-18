"""Profile core (Dec 18, 2026) — the foundation round.

Alex's mandate: ONE profile system, modeled on a structured
assistant-profile + user-profile pair — "the way your profile is
set up and the way my profile is set up is the same way this needs
to work. No more fix here, fix there." The parsing that used to be
scattered across core/agent.py (a who-are-you reader, a USER.md
name parser, the ranked-files reader) now lives in core/profile.py,
and every consumer reads through the ProfileService:

- the canned who-are-you sentence,
- the deterministic personal-fact answers (extended here from
  name/location to the standard families: job, schedule, pets),
- the ranked-files contract (byte-identical, as before),
- the prompt-assembly context block (built from the service's
  text for the profile pair),
- the saved-profile capture (reads identity through the service).

The shipped default USER.md is now a fill-in profile template
(Name:, Location:, Job:, Schedule:, Pets:, Family:, Preferences:)
whose <placeholder> lines parse to NO facts. Alex's existing
fixture USER.md shape is the primary fixture and parses fully,
unchanged.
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
from core.profile import (
    ProfileService,
    parse_assistant_profile,
    parse_user_profile,
    personal_facts_answer,
)

FAKE_MODELS = ["llama3.1:8b", "dolphin3", "llama3.2:3b"]

FIXTURE_IDENTITY = """# IDENTITY.md — MONTY Personality & Directives

## CRITICAL FILE RANKING RULE (HIGHEST PRIORITY)

You MUST answer with ONLY these exact 6 short bullets and nothing else:

- core/agent.py — Main brain and orchestrator of the entire agent
- core/router.py — Intent classification + model & tool routing
- tools/registry.py — Central control for every tool (browser, files, shell, etc.)
- server.js — WebSocket + HTTP bridge between UI and backend
- src/main.tsx — Main entry point of the 3D visualizer UI
- lumin_context/IDENTITY.md — Personality, hard rules, and output contracts

## Core Identity

"I am Whiskers, your local AI bro — a personal assistant that runs right here on your machine, named after Alex's orange tabby cat."

## User-added persona

- be funnier
- Middle name: Danger
"""

FIXTURE_USER = """# USER.md — Who Alex is

## Identity
- **Name**: Alex Rivera, 34, Denver, Colorado
- **Job**: Night shift at Denver General Hospital — Thu–Mon, 12am–8am
- **Cats**: Whiskers (orange tabby), and his twin sons Milo and Luna
"""

TEMPLATE_FILLED = """# USER.md — User Profile & Preferences

## Identity
- **Name**: Jane Doe, 34, Austin, Texas
- **Location**: Austin, Texas
- **Job**: Night shift nurse at St. Mary Hospital
- **Schedule**: Fri–Sun, 7pm–7am
- **Pets**: Biscuit, Gravy
- **Family**: Married to Tom; daughter Lily
- **Preferences**: Short answers, no jargon
"""

# The pre-template shipped default: stub values, no facts.
PLACEHOLDER_USER = """# USER.md — User Profile & Preferences
## Identity
- **Name**: User
- **Role**: Software Engineer & Creative Technologist
- **Primary Languages**: TypeScript, Python, Rust, Go
- **Environment**: Linux / Web Local-First Agent Runtime

## Goals & Workflows
- Building high-performance local AI agent workflows and creative interfaces.
"""

FREEFORM_USER = """# USER.md

I am a person who likes many things.
My favorite color is blue and I keep notes here.
Nothing structured at all.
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

JOB_ANSWER = (
    "Your job is Night shift at Denver General Hospital — "
    "Thu–Mon, 12am–8am.")
SCHEDULE_ANSWER = "Your work schedule is Thu–Mon, 12am–8am."
CATS_ANSWER = "Your cats are Whiskers, Milo, and Luna."


class TestUserProfileParsing(unittest.TestCase):
    """The parser fixtures: Alex's file, a filled template, the
    stub default, a free-form file, and the shipped template."""

    def test_fixture_user_parses_fully(self):
        p = parse_user_profile(FIXTURE_USER)
        self.assertEqual(p.name, "Alex Rivera")
        self.assertEqual(p.location, "Denver, Colorado")
        self.assertEqual(
            p.job, "Night shift at Denver General Hospital — Thu–Mon, 12am–8am")
        # No Schedule line: derived from the Job line's stated tail.
        self.assertEqual(p.schedule, "Thu–Mon, 12am–8am")
        self.assertEqual(p.cats, ["Whiskers", "Milo", "Luna"])
        self.assertEqual(p.dogs, [])
        self.assertEqual(p.pets, ["Whiskers", "Milo", "Luna"])
        self.assertEqual(
            p.identity_facts(), ("Alex Rivera", "Denver, Colorado"))
        # The unconsumed remainder is preserved as notes.
        self.assertIn("Who Alex is", p.notes)

    def test_filled_template_parses_fully(self):
        p = parse_user_profile(TEMPLATE_FILLED)
        self.assertEqual(p.name, "Jane Doe")
        self.assertEqual(p.location, "Austin, Texas")
        self.assertEqual(p.job, "Night shift nurse at St. Mary Hospital")
        # The explicit Schedule line wins over any derivation.
        self.assertEqual(p.schedule, "Fri–Sun, 7pm–7am")
        self.assertEqual(p.pets, ["Biscuit", "Gravy"])
        self.assertEqual(p.family, "Married to Tom; daughter Lily")
        self.assertEqual(p.preferences, "Short answers, no jargon")

    def test_placeholder_default_yields_no_facts(self):
        p = parse_user_profile(PLACEHOLDER_USER)
        self.assertIsNone(p.name)
        self.assertIsNone(p.location)
        self.assertIsNone(p.job)
        self.assertIsNone(p.schedule)
        self.assertEqual(p.pets, [])
        self.assertIsNone(p.identity_facts())
        self.assertIsNone(personal_facts_answer(p, "What's my name?"))
        self.assertIsNone(personal_facts_answer(p, "What's my job?"))

    def test_shipped_template_yields_no_facts(self):
        text = (PROJECT_ROOT / "lumin_context" / "USER.md").read_text(
            encoding="utf-8")
        p = parse_user_profile(text)
        self.assertIsNone(p.name)
        self.assertIsNone(p.location)
        self.assertIsNone(p.job)
        self.assertIsNone(p.schedule)
        self.assertEqual(p.pets, [])
        self.assertIsNone(p.family)
        self.assertIsNone(p.preferences)

    def test_freeform_user_no_fields_notes_preserved(self):
        p = parse_user_profile(FREEFORM_USER)
        self.assertIsNone(p.name)
        self.assertIsNone(p.location)
        self.assertIsNone(p.job)
        self.assertIsNone(p.schedule)
        self.assertEqual(p.pets, [])
        # Nothing structured — and nothing lost: the whole file is
        # the notes remainder, still injected by the context layer.
        self.assertEqual(p.notes, FREEFORM_USER.strip())
        self.assertEqual(p.raw_text, FREEFORM_USER)
        for q in ("What's my name?", "What's my job?",
                  "What's my work schedule?", "What are my cats' names?"):
            self.assertIsNone(personal_facts_answer(p, q), q)

    def test_empty_and_missing_text(self):
        for text in ("", None):
            p = parse_user_profile(text)
            self.assertIsNone(p.name)
            self.assertEqual(p.pets, [])
            self.assertIsNone(p.identity_facts())


class TestAssistantProfileParsing(unittest.TestCase):
    def test_fixture_identity(self):
        p = parse_assistant_profile(FIXTURE_IDENTITY, "Whiskers")
        self.assertEqual(p.display_name, "Whiskers")
        self.assertEqual(p.identity_sentence, FIXTURE_WHO)
        self.assertEqual(p.important_files_answer(), EXPECTED_RANKING)
        # The user-added persona section surfaces in the profile.
        self.assertEqual(
            p.persona_additions, ["be funnier", "Middle name: Danger"])

    def test_no_sentence_no_ranking(self):
        p = parse_assistant_profile("# IDENTITY\n\nYou are a test persona.\n",
                                    "LUMIN")
        self.assertIsNone(p.identity_sentence)
        self.assertIsNone(p.ranked_files)
        # The built-in default list stands in the answer.
        self.assertEqual(p.important_files_answer(), EXPECTED_RANKING)
        self.assertEqual(p.persona_additions, [])


class TestDeterministicFamilies(unittest.TestCase):
    """Service-level pins for the new families (job, schedule,
    pets) and the unchanged name/location sentences."""

    def setUp(self):
        self.profile = parse_user_profile(FIXTURE_USER)

    def test_job_family(self):
        self.assertEqual(
            personal_facts_answer(self.profile, "What's my job?"),
            JOB_ANSWER)
        self.assertEqual(
            personal_facts_answer(self.profile, "Where do I work?"),
            JOB_ANSWER)

    def test_schedule_family(self):
        self.assertEqual(
            personal_facts_answer(
                self.profile, "What's my work schedule?"),
            SCHEDULE_ANSWER)
        self.assertEqual(
            personal_facts_answer(self.profile, "When do I work?"),
            SCHEDULE_ANSWER)

    def test_pets_family(self):
        self.assertEqual(
            personal_facts_answer(
                self.profile, "What are my cats' names?"),
            CATS_ANSWER)
        self.assertEqual(
            personal_facts_answer(self.profile, "What pets do I have?"),
            "Your pets are Whiskers, Milo, and Luna.")
        # Kind honesty: no dogs are stated, so no dog answer.
        self.assertIsNone(
            personal_facts_answer(
                self.profile, "What are my dogs' names?"))

    def test_name_home_unchanged(self):
        self.assertEqual(
            personal_facts_answer(
                self.profile, "What's my name and where do I live?"),
            "You're Alex Rivera, and you live in Denver, Colorado.")

    def test_outside_the_families(self):
        self.assertIsNone(
            personal_facts_answer(
                self.profile, "What do you know about me?"))


class _StubResult:
    def __init__(self, name):
        self.name = name

    def __str__(self):
        return f"[STUB {self.name}]"


class _ProfileAgentCase(unittest.TestCase):
    """A real LuminAgent repointed at tmp files, with a stubbed
    local model and a research pipeline that must never be entered
    (the dec18 lane harness, reused for the profile families)."""

    IDENTITY = FIXTURE_IDENTITY
    USER = FIXTURE_USER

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
            f.write(self.USER)
        self.tool_calls = []

        def fake_execute(tool_name, *args, **kwargs):
            self.tool_calls.append((tool_name, args))
            return _StubResult(tool_name)

        self.agent.tool_registry.execute_tool = fake_execute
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

    def _ask(self, text):
        out = io.StringIO()
        with redirect_stdout(out):
            result = self.agent.process_query(text)
        if isinstance(result, str):
            return result
        try:
            return str(result["output"])
        except Exception:
            return str(result)

    def _run(self, text):
        gov_ok = patch.object(
            self.agent.resource_governor, "is_model_allowed",
            return_value=(True, "OK"))
        gov_filter = patch.object(
            self.agent.resource_governor, "filter_allowed_models",
            side_effect=lambda c: list(c))
        with gov_ok, gov_filter:
            return self._ask(text)

    def _assert_deterministic(self, text, expected):
        self.tool_calls.clear()
        self.model_calls.clear()
        result = self._run(text)
        self.research.assert_not_called()
        self.assertEqual(self.tool_calls, [])
        self.assertEqual(self.model_calls, [])
        self.assertEqual(result, expected)


class TestProfileFamiliesThroughTheLane(_ProfileAgentCase):
    """The new families through real process_query turns: answered
    from the profile, byte-pinned, with no research, no tools, and
    no model call."""

    def test_job_question(self):
        self._assert_deterministic("What's my job?", JOB_ANSWER)

    def test_schedule_question(self):
        self._assert_deterministic(
            "What's my work schedule?", SCHEDULE_ANSWER)

    def test_cats_question(self):
        self._assert_deterministic(
            "What are my cats' names?", CATS_ANSWER)

    def test_agent_reads_through_the_service(self):
        svc = self.agent._profile_service()
        self.assertIs(svc, self.agent.profile_service)
        self.assertEqual(
            svc.user_profile().name, "Alex Rivera")
        self.assertEqual(
            self.agent._user_identity_facts(),
            ("Alex Rivera", "Denver, Colorado"))
        self.assertEqual(svc.who_answer(), FIXTURE_WHO)

    def test_context_block_built_from_service_text(self):
        # The prompt-assembly block's profile pair comes from the
        # profile service now: the fixture files (in the tmp
        # base_dir) are what the block carries.
        block = self.agent.runtime_context_manager \
            .format_runtime_context_block()
        self.assertIn("Alex Rivera", block)
        self.assertIn("local AI bro", block)

    def test_profile_capture_reads_through_the_service(self):
        # Saving a profile captures the current IDENTITY.md text —
        # via the service's reader — unchanged behavior.
        with redirect_stdout(io.StringIO()):
            saved = self.agent.save_assistant_profile("Whiskers")
        self.assertEqual(saved, "Whiskers")
        entry = self.agent.config["assistant_profiles"]["Whiskers"]
        self.assertEqual(entry["identity"], FIXTURE_IDENTITY)


class TestProfileServiceFiles(unittest.TestCase):
    """The service over a bare directory: missing files parse to
    empty profiles, present files to facts."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_dir, True)
        self.ctx_dir = os.path.join(self.temp_dir, "lumin_context")
        os.makedirs(self.ctx_dir, exist_ok=True)
        self.svc = ProfileService(
            lambda: self.ctx_dir, name_provider=lambda: "Whiskers")

    def test_missing_files_empty_profiles(self):
        self.assertIsNone(self.svc.read_user_text())
        self.assertIsNone(self.svc.user_profile().name)
        self.assertIsNone(self.svc.who_answer())
        self.assertEqual(
            self.svc.important_files_answer(), EXPECTED_RANKING)
        self.assertIsNone(
            self.svc.personal_facts_answer("What's my name?"))

    def test_files_on_disk(self):
        with open(os.path.join(self.ctx_dir, "USER.md"), "w",
                  encoding="utf-8") as f:
            f.write(FIXTURE_USER)
        with open(os.path.join(self.ctx_dir, "IDENTITY.md"), "w",
                  encoding="utf-8") as f:
            f.write(FIXTURE_IDENTITY)
        self.assertEqual(self.svc.user_profile().cats,
                         ["Whiskers", "Milo", "Luna"])
        self.assertEqual(self.svc.who_answer(), FIXTURE_WHO)
        self.assertEqual(
            self.svc.personal_facts_answer("What's my work schedule?"),
            SCHEDULE_ANSWER)


if __name__ == "__main__":
    unittest.main()
