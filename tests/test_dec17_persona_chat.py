"""Persona-by-chat + name-shift sync tests (Dec 17, 2026).

Two Dec 17 follow-ups live here:

1. NAME SHIFT sync — a chat rename ("call yourself Monty") applies
   on the agent side, where an already-open web page cannot see it.
   set_assistant_name therefore prints a ">>> [NAME SHIFT]: ..."
   marker on the agent's output stream (the channel the frontend
   already parses for [SYSTEM SHIFT] markers) so the UI can update
   its title and speaker labels live, with no reload.

2. Persistent persona additions — DETECT -> CONFIRM -> APPLY. A
   natural instruction ("add this to your persona: …", "from now on
   talk like …", "remember this about yourself") only stashes a
   one-turn pending addition and asks; a yes writes it as a bullet
   in the "## User-added persona" section of
   lumin_context/IDENTITY.md (with the IDENTITY.md.bak backup), a
   no — or any other next message — drops it unwritten. "reset your
   persona" removes ONLY that section. Story requests and questions
   never trigger any of it.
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

SEED_IDENTITY = "# IDENTITY\n\nYou are a test persona.\n"


class _PersonaCase(unittest.TestCase):
    """A real LuminAgent repointed at a tmp config AND a tmp
    base_dir, so persona writes land in a tmp lumin_context."""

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
        self.identity_path = os.path.join(self.ctx_dir, "IDENTITY.md")
        with open(self.identity_path, "w", encoding="utf-8") as f:
            f.write(SEED_IDENTITY)

    def _identity_on_disk(self):
        with open(self.identity_path, encoding="utf-8") as f:
            return f.read()

    def _ask(self, text):
        out = io.StringIO()
        with redirect_stdout(out):
            return self.agent.process_query(text)


class TestNameShiftMarker(_PersonaCase):
    def test_chat_rename_prints_marker(self):
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("call yourself Monty")
        self.assertEqual(reply, "Done — I'll go by Monty from now on.")
        self.assertIn(
            ">>> [NAME SHIFT]: Assistant name changing to 'Monty'",
            out.getvalue())

    def test_marker_uses_sanitized_name(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.agent.set_assistant_name("  Sir   Reginald  ")
        self.assertIn(
            ">>> [NAME SHIFT]: Assistant name changing to 'Sir Reginald'",
            out.getvalue())

    def test_no_marker_on_plain_identity_answer(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.agent._execute_single_intent("who are you")
        self.assertNotIn("[NAME SHIFT]", out.getvalue())


class TestPersonaDetection(_PersonaCase):
    def test_explicit_phrases_fire(self):
        cases = {
            "add to your persona: be funnier": "be funnier",
            "add this to your persona: use simpler words":
                "use simpler words",
            "add that to your profile: more laid back": "more laid back",
            "add this to who you are: a night owl": "a night owl",
            "put this in your persona: keep answers short":
                "keep answers short",
            "update your persona: warmer tone": "warmer tone",
            "remember this about yourself: you love dry humor":
                "you love dry humor",
            "make this part of your personality: dry humor": "dry humor",
            "make your persona a pirate": "a pirate",
            "from now on talk like a pirate": "talk like a pirate",
            "from now on you are a pirate": "you are a pirate",
            "be more laid back, add that to your persona":
                "be more laid back",
            "please add this to your persona: chill vibes": "chill vibes",
        }
        for text, expected in cases.items():
            self.assertEqual(
                self.agent._extract_persona_addition(text), expected, text)

    def test_bare_forms_use_the_referent(self):
        self.assertEqual(
            self.agent._extract_persona_addition(
                "add this to your persona", "be more laid back"),
            "be more laid back")
        self.assertEqual(
            self.agent._extract_persona_addition(
                "remember this about yourself", "you are funny"),
            "you are funny")
        # No referent -> nothing to add -> no fire.
        self.assertIsNone(
            self.agent._extract_persona_addition("add this to your persona"))

    def test_story_requests_and_questions_never_fire(self):
        for text in (
            "tell me a story as a pirate",
            "tell me a story about a pirate",
            "write a story about a pirate",
            "what is your persona?",
            "what is your persona",
            "add this to your persona?",
            "who are you",
            "call yourself Monty",
            "reset your persona",
            "from now on, what time is it?",
            "hello",
            "",
        ):
            self.assertIsNone(
                self.agent._extract_persona_addition(text, "a referent"),
                text)


class TestPersonaConfirmFlow(_PersonaCase):
    def test_detection_asks_and_writes_nothing(self):
        reply = self._ask("add this to your persona: be funnier")
        self.assertEqual(
            reply,
            "Want me to add this to my persona: 'be funnier'? "
            "Say yes and it sticks.")
        self.assertEqual(self.agent._pending_persona_addition, "be funnier")
        self.assertEqual(self._identity_on_disk(), SEED_IDENTITY)
        self.assertFalse(os.path.exists(self.identity_path + ".bak"))

    def test_yes_applies_and_lands_in_context(self):
        self._ask("add this to your persona: be funnier")
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("yes")
        self.assertEqual(reply, "Done — added to my persona: 'be funnier'.")
        self.assertIsNone(self.agent._pending_persona_addition)
        on_disk = self._identity_on_disk()
        self.assertTrue(on_disk.startswith(SEED_IDENTITY), on_disk)
        self.assertIn("## User-added persona", on_disk)
        self.assertIn("- be funnier", on_disk)
        # The pre-edit file was backed up, not destroyed.
        with open(self.identity_path + ".bak", encoding="utf-8") as f:
            self.assertEqual(f.read(), SEED_IDENTITY)
        # And the addition reaches the model: the runtime context is
        # re-read from disk on every prompt assembly.
        original_cwd = os.getcwd()
        os.chdir(self.temp_dir)
        self.addCleanup(os.chdir, original_cwd)
        block = self.agent.runtime_context_manager.format_runtime_context_block()
        self.assertIn("be funnier", block)

    def test_natural_yes_and_no_variants(self):
        for yes in ("yeah", "yep", "do it", "go ahead"):
            self.agent._ask_persona_addition("trait one")
            reply = self.agent._resolve_pending_persona_addition(yes)
            self.assertEqual(
                reply, "Done — added to my persona: 'trait one'.", yes)
            self.agent.reset_persona_additions()
        for no in ("no", "nah", "cancel", "never mind"):
            self.agent._ask_persona_addition("trait two")
            reply = self.agent._resolve_pending_persona_addition(no)
            self.assertEqual(
                reply, "Okay — dropped it. Nothing added to my persona.", no)
            self.assertNotIn("trait two", self._identity_on_disk())

    def test_no_drops_with_no_file_change(self):
        self._ask("add this to your persona: be funnier")
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("no")
        self.assertEqual(
            reply, "Okay — dropped it. Nothing added to my persona.")
        self.assertIsNone(self.agent._pending_persona_addition)
        self.assertEqual(self._identity_on_disk(), SEED_IDENTITY)
        self.assertFalse(os.path.exists(self.identity_path + ".bak"))

    def test_unrelated_message_expires_the_pending_addition(self):
        self._ask("add this to your persona: be funnier")
        # An unrelated next message is NOT a yes: the pending
        # addition expires silently and is never applied.
        self.assertIsNone(
            self.agent._resolve_pending_persona_addition(
                "what is the weather"))
        self.assertIsNone(self.agent._pending_persona_addition)
        self.assertEqual(self._identity_on_disk(), SEED_IDENTITY)
        # A late "yes" now has nothing to apply to.
        self.assertIsNone(self.agent._resolve_pending_persona_addition("yes"))
        self.assertEqual(self._identity_on_disk(), SEED_IDENTITY)

    def test_expiry_turn_is_processed_normally(self):
        self._ask("add this to your persona: be funnier")
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("call yourself Zed")
        # The rename turn ran as itself; the persona ask expired.
        self.assertEqual(reply, "Done — I'll go by Zed from now on.")
        self.assertEqual(self._identity_on_disk(), SEED_IDENTITY)

    def test_second_addition_appends_to_the_same_section(self):
        self.agent.add_persona_addition("trait one")
        self.agent.add_persona_addition("trait two")
        on_disk = self._identity_on_disk()
        self.assertEqual(on_disk.count("## User-added persona"), 1)
        self.assertIn("- trait one", on_disk)
        self.assertIn("- trait two", on_disk)
        self.assertTrue(on_disk.startswith(SEED_IDENTITY), on_disk)


class TestPersonaReset(_PersonaCase):
    def test_reset_removes_only_the_section_byte_exact(self):
        self.agent.add_persona_addition("be funnier")
        self.agent.add_persona_addition("stay chill")
        self.assertNotEqual(self._identity_on_disk(), SEED_IDENTITY)
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("reset your persona")
        self.assertEqual(reply, "Done — removed my persona additions.")
        self.assertEqual(self._identity_on_disk(), SEED_IDENTITY)
        # The removed version was backed up first.
        with open(self.identity_path + ".bak", encoding="utf-8") as f:
            self.assertIn("## User-added persona", f.read())

    def test_reset_forms(self):
        for text in (
            "reset your persona",
            "remove your persona additions",
            "remove your persona addition",
            "please reset your persona.",
        ):
            self.assertTrue(self.agent._is_persona_reset(text), text)
        for text in (
            "reset your persona?",
            "what is your persona",
            "reset the router",
        ):
            self.assertFalse(self.agent._is_persona_reset(text), text)

    def test_reset_with_nothing_to_remove(self):
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("remove your persona additions")
        self.assertEqual(
            reply,
            "Nothing to remove — I don't have any persona additions saved.")
        self.assertEqual(self._identity_on_disk(), SEED_IDENTITY)
        self.assertFalse(os.path.exists(self.identity_path + ".bak"))


if __name__ == "__main__":
    unittest.main()
