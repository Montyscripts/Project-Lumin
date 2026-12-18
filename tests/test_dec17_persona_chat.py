"""Persona-by-chat + name-shift sync tests (Dec 17, 2026).

Three Dec 17 follow-ups live here:

1. NAME SHIFT sync — a chat rename applies on the agent side
   (on the confirming yes), where an already-open web page cannot
   see it. set_assistant_name therefore prints a
   ">>> [NAME SHIFT]: ..." marker on the agent's output stream
   (the channel the frontend already parses for [SYSTEM SHIFT]
   markers) so the UI can update its title and speaker labels
   live, with no reload.

2. Persistent persona additions — DETECT -> CONFIRM -> APPLY. A
   natural instruction ("add this to your persona: …", "from now on
   talk like …", "remember this about yourself") only stashes a
   one-turn pending addition and asks; a yes writes it as a bullet
   in the "## User-added persona" section of
   lumin_context/IDENTITY.md (with the IDENTITY.md.bak backup), a
   no — or any other next message — drops it unwritten. "reset your
   persona" removes ONLY that section. Story requests and questions
   never trigger any of it.

3. Renames get the same treatment (Dec 17, later): broad natural
   detection ("name yourself X", "I want you to be X", "go by X",
   "from now on your name is X", ...) feeding the SAME
   detect -> confirm -> apply machinery — one shared pending
   identity change, newest replaces. A rename the patterns miss
   but the intent is plain gets the near-miss hint teaching the
   working phrasings. And names are styled at sanitize time: a
   plain lowercase name is capitalized ("arnold" -> "Arnold"),
   while user styling ("MAX", "Mønty", "xXRexXx") is kept exact.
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
from core.prompts import sanitize_assistant_name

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
        # Confirm-first (Dec 17 follow-up): the command only asks —
        # no marker, no rename. The yes applies it and the marker
        # fires so an open page flips its title/labels live.
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("call yourself Monty")
        self.assertEqual(
            reply, "Want me to go by Monty from now on? "
            "Say yes and it sticks.")
        self.assertNotIn("[NAME SHIFT]", out.getvalue())
        self.assertEqual(self.agent.assistant_name, "LUMIN")
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("yes")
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
        # The rename turn ran as itself — it asked its own confirm
        # (confirm-first now) — and the persona ask expired unwritten.
        self.assertEqual(
            reply, "Want me to go by Zed from now on? "
            "Say yes and it sticks.")
        self.assertEqual(self._identity_on_disk(), SEED_IDENTITY)
        self.assertIsNone(self.agent._pending_persona_addition)
        self.assertEqual(self.agent._pending_assistant_rename, "Zed")
        # And the yes that follows belongs to the rename.
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("yes")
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


class TestRenameDetection(_PersonaCase):
    """Broad natural rename detection: the user should be able to
    say it however they say it — the app must not be dumb about it."""

    def test_natural_phrasings_extract(self):
        cases = {
            "name yourself Arnold": "Arnold",
            "Name yourself Arnold.": "Arnold",
            "name yourself arnold": "Arnold",
            "call yourself Monty": "Monty",
            "rename yourself Rex": "Rex",
            "rename yourself to Rex": "Rex",
            "change your name to Nova": "Nova",
            "your name is Monty": "Monty",
            "your new name is Nova": "Nova",
            "go by Max": "Max",
            "go by monty": "Monty",
            "be called Rex": "Rex",
            "I want you to be called Rex": "Rex",
            "I want your name to be Nova": "Nova",
            "I want you to be Monty": "Monty",
            "I want you to be Monty the Great": "Monty the Great",
            "from now on you're Monty": "Monty",
            "from now on your name is Nova": "Nova",
            "call yourself Monty the Great": "Monty the Great",
            "name yourself billy bob": "Billy Bob",
            "please name yourself Arnold": "Arnold",
        }
        for text, expected in cases.items():
            self.assertEqual(
                self.agent._extract_assistant_rename(text), expected, text)

    def test_traits_and_descriptions_do_not_extract(self):
        # The bare "be" shapes demand a name-looking remainder:
        # traits and descriptions are persona talk, not renames.
        for text in (
            "I want you to be honest",
            "I want you to be funny",
            "I want you to be a pirate",
            "from now on you're a wizard",
            "from now on you're the boss",
            "go by the store",
            "go by train station",
        ):
            self.assertIsNone(
                self.agent._extract_assistant_rename(text), text)

    def test_story_requests_and_questions_do_not_extract(self):
        for text in (
            "tell me a story where I want you to be a pirate",
            "tell me a story about a knight named Rex",
            "write a story: name yourself Bob",
            "what's your name",
            "what is your name?",
            "name yourself Arnold?",
            "who are you",
            "your name is what?",
        ):
            self.assertIsNone(
                self.agent._extract_assistant_rename(text), text)


class TestRenameConfirmFlow(_PersonaCase):
    """Renames run detect -> confirm -> apply on the SAME one-turn
    pending machinery as persona additions."""

    PHRASINGS = (
        "name yourself Arnold",
        "call yourself Monty",
        "rename yourself Rex",
        "rename yourself to Rex",
        "change your name to Nova",
        "your name is Monty",
        "your new name is Nova",
        "go by Max",
        "be called Rex",
        "I want you to be called Rex",
        "I want your name to be Nova",
        "I want you to be Monty",
        "from now on you're Monty",
        "from now on your name is Nova",
    )

    def test_every_phrasing_asks_first_and_changes_nothing(self):
        for text in self.PHRASINGS:
            reply = self._ask(text)
            self.assertTrue(
                reply.startswith("Want me to go by "), (text, reply))
            self.assertTrue(
                reply.endswith("Say yes and it sticks."), (text, reply))
            self.assertEqual(self.agent.assistant_name, "LUMIN", text)
            self.assertIsNotNone(
                self.agent._pending_assistant_rename, text)
            self.agent._pending_assistant_rename = None

    def test_yes_applies_persists_and_marks(self):
        self._ask("name yourself Arnold")
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("yes")
        self.assertEqual(reply, "Done — I'll go by Arnold from now on.")
        self.assertIn(
            ">>> [NAME SHIFT]: Assistant name changing to 'Arnold'",
            out.getvalue())
        self.assertEqual(self.agent.assistant_name, "Arnold")
        with open(self.config_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f).get("assistant_name"), "Arnold")
        self.assertIsNone(self.agent._pending_assistant_rename)
        self.assertEqual(
            self.agent._execute_single_intent("who are you"),
            "I am Arnold, a high-fidelity local-first AI software "
            "engineering partner that runs entirely on your machine "
            "using Ollama.")

    def test_no_drops_it(self):
        self._ask("call yourself Monty")
        reply = self._ask("no")
        self.assertEqual(reply, "Okay — dropped it. No name change.")
        self.assertEqual(self.agent.assistant_name, "LUMIN")
        self.assertIsNone(self.agent._pending_assistant_rename)

    def test_unrelated_reply_expires_it(self):
        self._ask("call yourself Monty")
        self.assertIsNone(
            self.agent._resolve_pending_persona_addition(
                "what is the weather"))
        self.assertIsNone(self.agent._pending_assistant_rename)
        self.assertEqual(self.agent.assistant_name, "LUMIN")
        # A late "yes" now has nothing to apply to.
        self.assertIsNone(
            self.agent._resolve_pending_persona_addition("yes"))
        self.assertEqual(self.agent.assistant_name, "LUMIN")

    def test_pending_rename_and_persona_add_replace_each_other(self):
        # Persona pending, then a rename command: the rename
        # replaces it (the persona addition expires unwritten).
        self._ask("add this to your persona: be funnier")
        self.assertEqual(self.agent._pending_persona_addition, "be funnier")
        reply = self._ask("call yourself Zed")
        self.assertEqual(
            reply, "Want me to go by Zed from now on? "
            "Say yes and it sticks.")
        self.assertIsNone(self.agent._pending_persona_addition)
        self.assertEqual(self.agent._pending_assistant_rename, "Zed")
        self.assertEqual(self._identity_on_disk(), SEED_IDENTITY)
        # Reverse: a persona command replaces a pending rename.
        reply = self._ask("add this to your persona: be chill")
        self.assertEqual(
            reply, "Want me to add this to my persona: 'be chill'? "
            "Say yes and it sticks.")
        self.assertIsNone(self.agent._pending_assistant_rename)
        self.assertEqual(self.agent._pending_persona_addition, "be chill")
        # The yes now applies the PERSONA addition; the name
        # never moved.
        reply = self._ask("yes")
        self.assertEqual(
            reply, "Done — added to my persona: 'be chill'.")
        self.assertEqual(self.agent.assistant_name, "LUMIN")

    def test_persona_add_takes_precedence_over_rename(self):
        # "add to your persona: your name is X" adds a trait.
        self.assertEqual(
            self.agent._extract_persona_addition(
                "add to your persona: your name is Monty"),
            "your name is Monty")
        reply = self._ask("add to your persona: your name is Monty")
        self.assertEqual(
            reply, "Want me to add this to my persona: "
            "'your name is Monty'? Say yes and it sticks.")
        self.assertIsNone(self.agent._pending_assistant_rename)

    def test_from_now_on_name_forms_are_renames_not_persona(self):
        self.assertIsNone(self.agent._extract_persona_addition(
            "from now on your name is Monty"))
        self.assertIsNone(self.agent._extract_persona_addition(
            "from now on you're Monty"))
        # ...while the trait forms stay persona, untouched.
        self.assertEqual(
            self.agent._extract_persona_addition(
                "from now on you are a pirate"),
            "you are a pirate")
        self.assertEqual(
            self.agent._extract_persona_addition(
                "from now on talk like a pirate"),
            "talk like a pirate")


class TestRenameNearMissHint(_PersonaCase):
    """A rename attempt the patterns miss must not be met with a
    dumb blank — one line teaches the phrasings that work."""

    HINT = (
        "If you want to change my name, try: 'call yourself Max' — "
        "or 'name yourself Max', 'go by Max'.")

    def test_near_misses_get_the_hint_and_change_nothing(self):
        for text in (
            "you should have a different name, like Rex",
            "I'm gonna call you Rex from now on",
            "hey assistant new name: Rex",
            "call yourself",
            "your name should be Rex",
            "I want to call you Rex",
        ):
            reply = self._ask(text)
            self.assertEqual(reply, self.HINT, text)
            self.assertEqual(self.agent.assistant_name, "LUMIN", text)
            self.assertIsNone(self.agent._pending_assistant_rename, text)
            self.assertIsNone(self.agent._pending_persona_addition, text)
            self.assertEqual(self._identity_on_disk(), SEED_IDENTITY, text)

    def test_hint_text_teaches_at_least_two_phrasings(self):
        self.assertIn("'call yourself Max'", self.HINT)
        self.assertIn("'name yourself Max'", self.HINT)
        self.assertIn("'go by Max'", self.HINT)

    def test_own_name_questions_stories_and_chat_get_no_hint(self):
        for text in (
            "my name is Caleb",
            "call me Caleb",
            "I go by Caleb",
            "what's your name",
            "what is your name",
            "who are you",
            "I saw your name in the credits",
            "rename the file report.txt",
            "rename file.txt to notes",
            "tell me a story about a guy who wants a new name",
            "hello",
        ):
            self.assertFalse(self.agent._is_rename_near_miss(text), text)
            self.assertIsNone(
                self.agent._extract_assistant_rename(text), text)


class TestNameStyling(_PersonaCase):
    """Styling lives in sanitize_assistant_name, so the confirm
    ask, the stored value, and every render spot agree."""

    def test_plain_lowercase_is_capitalized(self):
        self.assertEqual(sanitize_assistant_name("arnold"), "Arnold")
        self.assertEqual(sanitize_assistant_name("monty"), "Monty")
        self.assertEqual(sanitize_assistant_name("billy bob"), "Billy Bob")

    def test_user_styling_is_kept_byte_for_byte(self):
        for styled in (
            "MAX", "Mønty", "xXRexXx", "Monty", "Sir Reginald", "R2-D2",
        ):
            self.assertEqual(sanitize_assistant_name(styled), styled, styled)

    def test_confirm_ask_and_storage_use_the_styled_name(self):
        reply = self._ask("name yourself arnold.")
        self.assertEqual(
            reply, "Want me to go by Arnold from now on? "
            "Say yes and it sticks.")
        reply = self._ask("yes")
        self.assertEqual(reply, "Done — I'll go by Arnold from now on.")
        with open(self.config_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f).get("assistant_name"), "Arnold")

    def test_ask_shows_user_styling_untouched(self):
        reply = self._ask("call yourself MAX")
        self.assertEqual(
            reply, "Want me to go by MAX from now on? "
            "Say yes and it sticks.")


class TestIdentityDetails(_PersonaCase):
    """Identity details by chat (Dec 17, 2026): component names and
    standing traits are persona additions — append-only, through
    the same detect -> confirm -> apply flow. The plain name stays
    the rename flow; the ambiguous "I want you to be X" routes by
    the shape of X."""

    def test_component_name_statements_extract_labeled(self):
        cases = {
            "your middle name is Alexander": "Middle name: Alexander",
            "I want your middle name to be James": "Middle name: James",
            "give yourself a last name: Smith": "Last name: Smith",
            "your last name is Smith": "Last name: Smith",
            "your first name is Monty": "First name: Monty",
            "please give yourself a middle name: Lee":
                "Middle name: Lee",
        }
        for text, expected in cases.items():
            self.assertEqual(
                self.agent._extract_persona_addition(text), expected, text)
            # A component name is never the rename itself.
            self.assertIsNone(
                self.agent._extract_assistant_rename(text), text)

    def test_trait_statements_extract_as_instructions(self):
        cases = {
            "I want you to be funnier": "be funnier",
            "I want you to be more chill": "be more chill",
            "I want you to be like a pirate": "be like a pirate",
            "I want you to have a dry sense of humor":
                "have a dry sense of humor",
            "you should be more patient": "be more patient",
            "you should be chill": "be chill",
        }
        for text, expected in cases.items():
            self.assertEqual(
                self.agent._extract_persona_addition(text), expected, text)
            self.assertIsNone(
                self.agent._extract_assistant_rename(text), text)

    def test_ambiguous_be_routes_by_the_shape_of_x(self):
        # Name-shaped X -> rename confirm, NOT a persona addition.
        self.assertIsNone(
            self.agent._extract_persona_addition("I want you to be Arnold"))
        self.assertEqual(
            self.agent._extract_assistant_rename("I want you to be Arnold"),
            "Arnold")
        reply = self._ask("I want you to be Arnold")
        self.assertEqual(
            reply, "Want me to go by Arnold from now on? "
            "Say yes and it sticks.")
        self.assertIsNone(self.agent._pending_persona_addition)
        # Trait-shaped X -> persona-add confirm, NOT a rename.
        reply = self._ask("I want you to be funnier")
        self.assertEqual(
            reply, "Want me to add this to my persona: 'be funnier'? "
            "Say yes and it sticks.")
        self.assertIsNone(self.agent._pending_assistant_rename)

    def test_component_name_flow_appends_and_preserves_original(self):
        reply = self._ask("your middle name is Alexander")
        self.assertEqual(
            reply, "Want me to add this to my persona: "
            "'Middle name: Alexander'? Say yes and it sticks.")
        # The ask alone wrote nothing.
        self.assertEqual(self._identity_on_disk(), SEED_IDENTITY)
        reply = self._ask("yes")
        self.assertEqual(
            reply, "Done — added to my persona: 'Middle name: Alexander'.")
        on_disk = self._identity_on_disk()
        self.assertTrue(on_disk.startswith(SEED_IDENTITY), on_disk)
        self.assertIn("- Middle name: Alexander", on_disk)
        with open(self.identity_path + ".bak", encoding="utf-8") as f:
            self.assertEqual(f.read(), SEED_IDENTITY)
        # The plain name never moved.
        self.assertEqual(self.agent.assistant_name, "LUMIN")

    def test_several_additions_then_reset_restores_exact_bytes(self):
        self.agent.add_persona_addition("Middle name: Alexander")
        self.agent.add_persona_addition("Last name: Smith")
        self.agent.add_persona_addition("be funnier")
        on_disk = self._identity_on_disk()
        self.assertEqual(on_disk.count("## User-added persona"), 1)
        self.assertTrue(on_disk.startswith(SEED_IDENTITY), on_disk)
        out = io.StringIO()
        with redirect_stdout(out):
            reply = self.agent.process_query("reset your persona")
        self.assertEqual(reply, "Done — removed my persona additions.")
        self.assertEqual(self._identity_on_disk(), SEED_IDENTITY)


class TestIdentityEdgeCases(_PersonaCase):
    """The flawless-bar sweep: collisions, styling edges, and the
    hint never double-firing alongside a confirm ask."""

    def test_back_to_back_renames_newest_wins(self):
        reply = self._ask("call yourself Arnold")
        self.assertEqual(
            reply, "Want me to go by Arnold from now on? "
            "Say yes and it sticks.")
        # A second rename command replaces the pending one.
        reply = self._ask("name yourself Rex")
        self.assertEqual(
            reply, "Want me to go by Rex from now on? "
            "Say yes and it sticks.")
        self.assertEqual(self.agent._pending_assistant_rename, "Rex")
        reply = self._ask("yes")
        self.assertEqual(reply, "Done — I'll go by Rex from now on.")
        self.assertEqual(self.agent.assistant_name, "Rex")

    def test_hint_fires_once_while_a_confirm_was_pending(self):
        self._ask("call yourself Arnold")
        # The near-miss reply resolves the turn alone: the pending
        # rename expires, the hint is the ONLY reply, nothing is
        # renamed and nothing new goes pending.
        reply = self._ask("you should have a different name, like Rex")
        self.assertEqual(reply, TestRenameNearMissHint.HINT)
        self.assertIsNone(self.agent._pending_assistant_rename)
        self.assertIsNone(self.agent._pending_persona_addition)
        self.assertEqual(self.agent.assistant_name, "LUMIN")

    def test_matched_rename_is_the_ask_never_the_hint(self):
        reply = self._ask("name yourself Arnold")
        self.assertNotEqual(reply, TestRenameNearMissHint.HINT)
        self.assertTrue(reply.startswith("Want me to go by Arnold"))

    def test_styling_edges(self):
        self.assertEqual(sanitize_assistant_name(""), "LUMIN")
        self.assertEqual(sanitize_assistant_name("   "), "LUMIN")
        self.assertEqual(sanitize_assistant_name("  arnold  "), "Arnold")
        self.assertEqual(sanitize_assistant_name("a"), "A")
        self.assertEqual(sanitize_assistant_name("émile"), "Émile")
        self.assertEqual(sanitize_assistant_name("Émile"), "Émile")
        self.assertEqual(sanitize_assistant_name("JEAN LUC"), "JEAN LUC")
        # A name that sanitizes away entirely falls back, never "".
        self.assertEqual(sanitize_assistant_name("\n\t"), "LUMIN")


if __name__ == "__main__":
    unittest.main()
