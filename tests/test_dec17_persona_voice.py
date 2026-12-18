"""Persona-voice fidelity tests (Dec 17, 2026).

The user's requirement: a story must not only be good, it must be told
IN the voice of the persona the user asked for — "like you're a
crackhead from Denver", a pirate, Santa Claus. The Dec 17 live test
proved the gap: routing was fixed and the story was good, but it came
back as a polished third-person literary story ABOUT Jake — the
persona was the subject, not the narrator.

The fix pins the PROMPT CONSTRUCTION and routing, not model prose:
on a creative-writing turn with a requested persona, the instruction
actually sent to the model carries PERSONA_VOICE_DIRECTIVE with the
extracted persona phrase; with no persona, the writing prompt is
exactly what it was before; and a persona-shaped phrase in a
non-writing turn ("write me a function like you're a senior
engineer") produces no story persona directive at all.

No real network is used anywhere in this file.
"""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.agent import LuminAgent


FAKE_MODELS = ["llama3.2:3b", "llama3.1:8b", "dolphin3", "qwen2.5-coder:7b", "phi4-mini"]

PIRATE = "Write me a story about the ocean like you're a pirate"
SANTA = "Tell me a story about Christmas like you're Santa Claus"
CRACKHEAD = "write me a story about the ocean like you're a crackhead from Denver Colorado"
PLAIN_STORY = "tell me a story about the ocean"
CODING_PERSONA = "write me a function like you're a senior engineer"

STORY_TEXT = "Arrr, I seen the sea do things no landlubber would believe."


class _AgentCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.agent.ollama_client = MagicMock()
        self.agent._fetch_local_models = lambda *a, **k: list(FAKE_MODELS)
        self.agent.local_models = list(FAKE_MODELS)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    @staticmethod
    def _as_text(result):
        if isinstance(result, str):
            return result
        try:
            return str(result["output"])
        except Exception:
            return str(result)

    def _run_and_capture(self, query):
        """Runs a full turn with a fake model and returns the list of
        (model, system_instruction) pairs the model was called with."""
        calls = []

        def fake_generate(prompt, system_instruction, model, **kwargs):
            calls.append((model, system_instruction or ""))
            return STORY_TEXT

        self.agent.ollama_client.generate_content.side_effect = fake_generate
        # Governor neutralized (same pattern as the Dec 17 routing
        # tests): this VM's 6 GB sandbox cap would filter the 8B out
        # of the candidate list — on the user's 32 GB machine dolphin3
        # is allowed, as the live story tests proved.
        with patch.object(self.agent.resource_governor, "is_model_allowed", return_value=(True, "OK")), \
                patch.object(self.agent.resource_governor, "filter_allowed_models", side_effect=lambda c: list(c)):
            result = self._as_text(self.agent.process_query(query))
        return result, calls


class TestPersonaExtraction(_AgentCase):
    def test_like_youre_forms(self):
        self.assertEqual(self.agent._extract_story_persona(PIRATE), "a pirate")
        self.assertEqual(self.agent._extract_story_persona(SANTA), "Santa Claus")
        self.assertEqual(
            self.agent._extract_story_persona(CRACKHEAD),
            "a crackhead from Denver Colorado",
        )
        self.assertEqual(
            self.agent._extract_story_persona(
                "tell me a tale like you are a weary sailor"),
            "a weary sailor",
        )

    def test_other_trigger_shapes(self):
        cases = {
            "write me a story about the sea as a pirate": "a pirate",
            "tell me a story as if you're a pirate": "a pirate",
            "tell me a story in the voice of a sea captain": "a sea captain",
            "tell me a story from the perspective of a pirate": "a pirate",
            "pretend you're a wizard, tell me a story about a dragon": "a wizard",
            "You are a pirate, tell me a story about the sea": "a pirate",
        }
        for query, expected in cases.items():
            self.assertEqual(
                self.agent._extract_story_persona(query), expected, query)

    def test_trailing_instruction_is_cut(self):
        self.assertEqual(
            self.agent._extract_story_persona(
                "write me a story about the ocean like you're a pirate and make it scary"),
            "a pirate",
        )

    def test_no_persona_no_extraction(self):
        self.assertIsNone(self.agent._extract_story_persona(PLAIN_STORY))
        self.assertIsNone(self.agent._extract_story_persona(
            "Tell me a long story about the ocean."))
        # A form request is not a storyteller.
        self.assertIsNone(self.agent._extract_story_persona(
            "tell me a story as a poem"))

    def test_non_writing_turn_extracts_nothing(self):
        # The persona-shaped phrase is there, but the turn is a coding
        # ask — extraction is gated on creative-writing intent.
        self.assertIsNone(self.agent._extract_story_persona(CODING_PERSONA))


class TestPersonaDirectiveComposition(_AgentCase):
    def test_extension_carries_persona_and_instruction(self):
        ext = self.agent._persona_voice_extension(PIRATE, "writing")
        self.assertIsNotNone(ext)
        self.assertIn("PERSONA VOICE DIRECTIVE", ext)
        self.assertIn("a pirate", ext)
        self.assertIn("FIRST PERSON", ext)

    def test_extension_none_without_persona(self):
        self.assertIsNone(self.agent._persona_voice_extension(PLAIN_STORY, "writing"))

    def test_extension_none_off_the_writing_path(self):
        self.assertIsNone(self.agent._persona_voice_extension(PIRATE, "other"))
        self.assertIsNone(self.agent._persona_voice_extension(CODING_PERSONA, "coding"))


class TestPersonaPromptEndToEnd(_AgentCase):
    def _assert_persona_prompt(self, query, persona_phrase):
        result, calls = self._run_and_capture(query)
        self.assertTrue(calls, "the model was never called")
        model, system = calls[0]
        # Routing is untouched: the writing default is still dolphin3.
        self.assertEqual(model, "dolphin3")
        self.assertIn("PERSONA VOICE DIRECTIVE", system)
        self.assertIn("NARRATE IN CHARACTER", system)
        self.assertIn(persona_phrase, system)
        self.assertIn("FIRST PERSON", system)
        return result

    def test_pirate_prompt(self):
        self._assert_persona_prompt(PIRATE, "a pirate")

    def test_santa_prompt(self):
        self._assert_persona_prompt(SANTA, "Santa Claus")

    def test_crackhead_from_denver_prompt(self):
        self._assert_persona_prompt(CRACKHEAD, "a crackhead from Denver")

    def test_plain_story_prompt_has_no_persona_directive(self):
        _result, calls = self._run_and_capture(PLAIN_STORY)
        self.assertTrue(calls, "the model was never called")
        # No model pin here: with no persona requested the writing
        # path is exactly what it was — the signals router's own
        # heuristics pick the model (the chat 8B for a short plain
        # story, dolphin3 for the persona forms above). The pin is
        # the prompt: no persona directive anywhere in it.
        for _model, system in calls:
            self.assertNotIn("PERSONA VOICE DIRECTIVE", system)

    def test_coding_persona_turn_has_no_story_persona_directive(self):
        self.assertEqual(self.agent._classify_query_task(CODING_PERSONA), "coding")
        _result, calls = self._run_and_capture(CODING_PERSONA)
        self.assertTrue(calls, "the model was never called")
        for _model, system in calls:
            self.assertNotIn("PERSONA VOICE DIRECTIVE", system)


if __name__ == "__main__":
    unittest.main()
