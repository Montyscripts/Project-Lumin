"""Renameable assistant identity tests (Dec 17, 2026).

The project stays Lumin; the assistant's NAME is the user's choice
(agent_config.json -> assistant_name). These tests pin the guarantee
that matters: with the default name in place, every user-facing
string is byte-identical to the pre-rename behavior — and with a
custom name, the canned identity answer, the greeting, the prompts,
the runtime-context identity, the chat rename command, and saved
profiles all carry the chosen name consistently.

Profiles (assistant_profiles in agent_config.json) capture the name
plus the personality text (lumin_context/IDENTITY.md); applying one
restores both and backs the outgoing IDENTITY.md up to
IDENTITY.md.bak first.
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
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.agent import LuminAgent
from core.prompts import (
    CASUAL_SYSTEM_PROMPT,
    assemble_effective_system_prompt,
    casual_system_prompt,
    sanitize_assistant_name,
)
from core.runtime_context import DEFAULT_IDENTITY_CONTEXT, RuntimeContextManager

CANNED_DEFAULT = (
    "I am LUMIN, a high-fidelity local-first AI software engineering "
    "partner that runs entirely on your machine using Ollama."
)
# Dec 17 (question-vs-command round): the canned identity answer now
# uses the active IDENTITY.md's own Core Identity sentence when the
# file defines one — and this suite does NOT repoint base_dir, so the
# active file is the shipped default, which DOES define one. The
# stock CANNED_DEFAULT above now stands only when a file defines no
# sentence (pinned against tmp fixtures in
# test_dec17_question_vs_command.py). FILE_WHO_* are the shipped
# file's sentence, with the configured name substituted on a rename.
FILE_WHO_DEFAULT = (
    "I am LUMIN, a fully local, high-fidelity AI software engineering "
    "partner that runs on your machine via Ollama, with tools for code, "
    "documents, browser automation, and desktop control."
)
FILE_WHO_MONTY = FILE_WHO_DEFAULT.replace("I am LUMIN,", "I am Monty,", 1)
GREETING_PREFIX_DEFAULT = (
    "Hello! I am LUMIN, your local AI desktop assistant. "
    "How can I assist you today? ("
)


class _AgentCase(unittest.TestCase):
    """Base: a real LuminAgent repointed at a tmp config (and a tmp
    memory file) so no test writes into the repo's real config."""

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

    def _disk_config(self):
        with open(self.config_path, "r", encoding="utf-8") as f:
            return json.load(f)


class TestSanitizeAssistantName(unittest.TestCase):
    def test_fallbacks_to_default(self):
        for bad in (None, "", "   ", 123, "\n\t"):
            self.assertEqual(sanitize_assistant_name(bad), "LUMIN")

    def test_trim_and_collapse(self):
        self.assertEqual(sanitize_assistant_name("  Monty  "), "Monty")
        self.assertEqual(
            sanitize_assistant_name("  Monty\nThe\tGreat  "), "Monty The Great")

    def test_length_cap(self):
        # The cap holds at 40 chars. The all-lowercase input is a
        # plain name, so the Dec 17 styling rule capitalizes its
        # first letter — the expected value reflects both rules.
        styled = sanitize_assistant_name("x" * 100)
        self.assertEqual(styled, "X" + "x" * 39)
        self.assertEqual(len(styled), 40)


class TestCannedAnswers(_AgentCase):
    def test_default_identity_answer_is_byte_identical(self):
        # Updated Dec 17 (question-vs-command round): with no rename,
        # the answer is the shipped IDENTITY.md's Core Identity
        # sentence, byte-identical — the file defines it, so it wins
        # over the stock sentence (see FILE_WHO_DEFAULT note above).
        self.assertEqual(
            self.agent._execute_single_intent("who are you"), FILE_WHO_DEFAULT)

    def test_default_greeting_is_byte_identical(self):
        greeting = self.agent._handle_general_action_fallback("hello")
        self.assertTrue(greeting.startswith(GREETING_PREFIX_DEFAULT), greeting)
        self.assertTrue(greeting.endswith(")"), greeting)

    def test_what_is_your_name_hits_canned_answer(self):
        self.assertEqual(
            self.agent._execute_single_intent("what is your name"),
            FILE_WHO_DEFAULT)

    def test_custom_name_changes_canned_and_greeting(self):
        self.agent.set_assistant_name("Monty")
        # The file's sentence wins, with the configured name
        # substituted for the default name it names (Dec 17,
        # question-vs-command round).
        self.assertEqual(
            self.agent._execute_single_intent("who are you"),
            FILE_WHO_MONTY)
        greeting = self.agent._handle_general_action_fallback("hello")
        self.assertTrue(
            greeting.startswith(
                "Hello! I am Monty, your local AI desktop assistant. "
                "How can I assist you today? ("),
            greeting)

    def test_set_assistant_name_persists_to_config(self):
        applied = self.agent.set_assistant_name("  Monty  ")
        self.assertEqual(applied, "Monty")
        self.assertEqual(self.agent.assistant_name, "Monty")
        self.assertEqual(self._disk_config().get("assistant_name"), "Monty")

    def test_refresh_picks_up_settings_side_save(self):
        # A Settings UI save writes agent_config.json directly; the
        # per-turn refresh must apply it without a restart.
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump({"assistant_name": "Nova"}, f)
        self.agent._refresh_assistant_name_from_config()
        self.assertEqual(self.agent.assistant_name, "Nova")


class TestRenameMatcher(_AgentCase):
    def test_command_forms_match(self):
        cases = {
            "call yourself Monty": "Monty",
            "change your name to Monty": "Monty",
            "rename yourself to Monty": "Monty",
            "your name is Monty": "Monty",
            "please call yourself Monty": "Monty",
            "call yourself Monty.": "Monty",
            "Call Yourself Sir Reginald": "Sir Reginald",
        }
        for text, expected in cases.items():
            self.assertEqual(
                self.agent._extract_assistant_rename(text), expected, text)

    def test_questions_and_chat_do_not_match(self):
        for text in (
            "what is your name",
            "who are you",
            "what is your name?",
            "call yourself Monty?",
            "your name is what?",
            "your name is",
            "call yourself",
            "hello",
            "",
        ):
            self.assertIsNone(self.agent._extract_assistant_rename(text), text)

    def test_identity_question_detector(self):
        self.assertTrue(self.agent._is_identity_question("who are you"))
        self.assertTrue(self.agent._is_identity_question("what is your name"))


class TestChatRenameCommand(_AgentCase):
    def test_process_query_rename_persists_and_applies(self):
        # Dec 17 follow-up: renames are detect -> confirm -> apply.
        # The command itself only ASKS — nothing is renamed yet.
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("call yourself Monty")
        self.assertEqual(
            reply, "Want me to go by Monty from now on? "
            "Say yes and it sticks.")
        self.assertEqual(self.agent.assistant_name, "LUMIN")
        self.assertNotIn("assistant_name", self._disk_config())
        # The yes applies it: persisted, and the very next identity
        # question uses the new name.
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("yes")
        self.assertEqual(reply, "Done — I'll go by Monty from now on.")
        self.assertEqual(self.agent.assistant_name, "Monty")
        self.assertEqual(self._disk_config().get("assistant_name"), "Monty")
        self.assertEqual(
            self.agent._execute_single_intent("who are you"),
            FILE_WHO_MONTY)


class TestPrompts(unittest.TestCase):
    def test_casual_prompt_default_is_the_constant(self):
        self.assertEqual(casual_system_prompt(), CASUAL_SYSTEM_PROMPT)
        self.assertEqual(casual_system_prompt("LUMIN"), CASUAL_SYSTEM_PROMPT)
        self.assertEqual(
            assemble_effective_system_prompt(casual=True), CASUAL_SYSTEM_PROMPT)

    def test_casual_prompt_custom_name(self):
        prompt = assemble_effective_system_prompt(
            casual=True, assistant_name="Monty")
        self.assertIn("You are Monty, a friendly local AI assistant.", prompt)
        self.assertNotIn("You are LUMIN,", prompt)

    def test_full_prompt_custom_name_rewrites_identity_assertion(self):
        prompt = assemble_effective_system_prompt(
            user_system_prompt="You are LUMIN — a partner.",
            assistant_name="Monty",
            runtime_context_manager=None)
        self.assertIn("You are Monty — a partner.", prompt)

    def test_full_prompt_default_keeps_identity_assertion(self):
        prompt = assemble_effective_system_prompt(
            user_system_prompt="You are LUMIN — a partner.",
            runtime_context_manager=None)
        self.assertIn("You are LUMIN — a partner.", prompt)


class TestAgentPromptWiring(_AgentCase):
    def test_agent_casual_prompt_uses_configured_name(self):
        self.assertEqual(
            self.agent._get_effective_system_prompt(casual=True),
            CASUAL_SYSTEM_PROMPT)
        self.agent.set_assistant_name("Monty")
        prompt = self.agent._get_effective_system_prompt(casual=True)
        self.assertIn("You are Monty, a friendly local AI assistant.", prompt)


class _StubAgent:
    def __init__(self, name):
        self.assistant_name = name


class TestRuntimeContextIdentity(unittest.TestCase):
    def test_get_assistant_name_follows_agent_attribute(self):
        self.assertEqual(
            RuntimeContextManager(agent=_StubAgent("Monty")).get_assistant_name(),
            "Monty")
        self.assertEqual(
            RuntimeContextManager(agent=_StubAgent(None)).get_assistant_name(),
            "LUMIN")
        self.assertEqual(
            RuntimeContextManager(agent=None).get_assistant_name(), "LUMIN")

    def test_default_identity_carries_custom_name(self):
        # A lumin_context whose IDENTITY.md is exactly the built-in
        # default (never user-edited): the generated context carries
        # the configured name, in memory only.
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        ctx_dir = os.path.join(tmp, "lumin_context")
        os.makedirs(ctx_dir)
        with open(os.path.join(ctx_dir, "IDENTITY.md"), "w", encoding="utf-8") as f:
            f.write(DEFAULT_IDENTITY_CONTEXT)
        original_cwd = os.getcwd()
        os.chdir(tmp)
        self.addCleanup(os.chdir, original_cwd)
        rcm = RuntimeContextManager(agent=_StubAgent("Monty"))
        content = rcm.get_lumin_context_files()["IDENTITY.md"]
        self.assertIn("You are **Monty**", content)
        # The file on disk is NOT migrated.
        with open(os.path.join(ctx_dir, "IDENTITY.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), DEFAULT_IDENTITY_CONTEXT)

    def test_default_identity_unchanged_with_default_name(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        ctx_dir = os.path.join(tmp, "lumin_context")
        os.makedirs(ctx_dir)
        with open(os.path.join(ctx_dir, "IDENTITY.md"), "w", encoding="utf-8") as f:
            f.write(DEFAULT_IDENTITY_CONTEXT)
        original_cwd = os.getcwd()
        os.chdir(tmp)
        self.addCleanup(os.chdir, original_cwd)
        rcm = RuntimeContextManager(agent=_StubAgent("LUMIN"))
        content = rcm.get_lumin_context_files()["IDENTITY.md"]
        self.assertEqual(content, DEFAULT_IDENTITY_CONTEXT.strip())


class TestAssistantProfiles(_AgentCase):
    """Profiles operate on the agent's base_dir lumin_context — the
    case repoints base_dir at the tmp tree so the repo's real
    IDENTITY.md is never touched."""

    def setUp(self):
        super().setUp()
        self.agent.base_dir = self.temp_dir
        self.ctx_dir = os.path.join(self.temp_dir, "lumin_context")
        os.makedirs(self.ctx_dir, exist_ok=True)
        self.identity_path = os.path.join(self.ctx_dir, "IDENTITY.md")
        with open(self.identity_path, "w", encoding="utf-8") as f:
            f.write("PERSONA-A")

    def _identity_on_disk(self):
        with open(self.identity_path, encoding="utf-8") as f:
            return f.read()

    def test_default_state_has_no_profiles(self):
        self.assertEqual(self.agent._assistant_profiles(), {})
        self.assertNotIn("assistant_profiles", self.agent.config)

    def test_save_change_apply_restores_name_and_personality(self):
        self.agent.set_assistant_name("Monty")
        self.assertEqual(self.agent.save_assistant_profile("Bro"), "Bro")
        on_disk = self._disk_config().get("assistant_profiles", {})
        self.assertEqual(on_disk["Bro"]["assistant_name"], "Monty")
        self.assertEqual(on_disk["Bro"]["identity"], "PERSONA-A")

        # Change both name and personality, then apply the profile.
        self.agent.set_assistant_name("Zed")
        with open(self.identity_path, "w", encoding="utf-8") as f:
            f.write("PERSONA-B")
        self.assertEqual(self.agent.apply_assistant_profile("Bro"), "Bro")
        self.assertEqual(self.agent.assistant_name, "Monty")
        self.assertEqual(self._identity_on_disk(), "PERSONA-A")
        # The outgoing personality was backed up, not destroyed.
        with open(self.identity_path + ".bak", encoding="utf-8") as f:
            self.assertEqual(f.read(), "PERSONA-B")

    def test_delete_profile(self):
        self.agent.save_assistant_profile("Bro")
        self.assertIn("Bro", self.agent._assistant_profiles())
        self.assertTrue(self.agent.delete_assistant_profile("Bro"))
        self.assertEqual(self.agent._assistant_profiles(), {})
        self.assertIsNone(self.agent.apply_assistant_profile("Bro"))
        self.assertFalse(self.agent.delete_assistant_profile("Bro"))

    def test_apply_missing_profile_returns_none(self):
        self.assertIsNone(self.agent.apply_assistant_profile("Nope"))
        self.assertEqual(self.agent.assistant_name, "LUMIN")
        self.assertEqual(self._identity_on_disk(), "PERSONA-A")


if __name__ == "__main__":
    unittest.main()
