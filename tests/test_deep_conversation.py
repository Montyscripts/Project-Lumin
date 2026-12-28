"""
Tests for deep-conversation capability (Dec 15, 2026).

The user: "I don't want some kind of little knockoff toy." He wants Lumin
to hold intellectual conversations as good as his talks with a frontier
assistant — philosophy, ideas, back-and-forth thinking, not just quick
answers. The 8B model (dolphin3 / llama3.1:8b) is the thinking partner
for those turns; the fast 3B is for casual chat only.

The fixes guarded by these tests:
1. SYSTEM_PROMPT has a hard DEEP CONVERSATION rule (thinking partner,
   not answer machine): explore ideas, reason step by step, give your
   own view, push back respectfully, ask follow-ups, build on the
   thread.
2. Deep questions are detected (philosophy / opinion / what-if) and
   routed to the 8B — never the resident 3B, even when the 3B is loaded
   in VRAM. The 3B is only a last resort when no 8B is installed.
3. Deep turns get the deep-conversation reminder appended last, so it
   wins over the one-or-two-sentence casual rule.
4. Deep questions never take the grounded web-search path: "what is
   consciousness" starts with "what" but has no settled factual answer
   to fetch — the point is to think it through.
5. Deep questions are never sent to the ReAct tool loop.
"""

import os
import shutil
import tempfile
import unittest

from core.agent import LuminAgent
from core.prompts import (
    DEEP_CHAT_MODELS,
    DEEP_CONVERSATION_REMINDER,
    SYSTEM_PROMPT,
    assemble_effective_system_prompt,
)
from core.router import (
    IntentRouter,
    ModalityType,
    TaskComplexity,
    is_deep_conversation,
)


DEEP_QUESTIONS = [
    "what do you think about free will",
    "do you believe in god",
    "what if AI becomes conscious",
    "why do people fear death",
    "let's talk about the meaning of life",
    "I've been thinking about whether time is real",
    "do you think we are alone in the universe",
    "what is consciousness",
    "how do you feel about artificial intelligence taking over",
    "is it moral to create an AI that can suffer",
    "what makes us human",
    "could it be that reality is a simulation",
]

NOT_DEEP = [
    "how was your day",
    "hey",
    "what's the weather in Denver",
    "what is the capital of France",
    "how do I fix my bike",
    "who won the World Series",
    "what time is it",
    "how to install python",
    "what's the latest news",
    "how many people live in Denver",
    "why is the sky blue",
    "what is photosynthesis",
]


class TestDeepConversationDetection(unittest.TestCase):
    def test_deep_questions_detected(self):
        for q in DEEP_QUESTIONS:
            with self.subTest(q=q):
                self.assertTrue(is_deep_conversation(q), q)

    def test_not_deep_questions_rejected(self):
        for q in NOT_DEEP:
            with self.subTest(q=q):
                self.assertFalse(is_deep_conversation(q), q)

    def test_empty_and_short_queries_not_deep(self):
        self.assertFalse(is_deep_conversation(""))
        self.assertFalse(is_deep_conversation("why"))
        self.assertFalse(is_deep_conversation("hi"))


class TestDeepConversationRouting(unittest.TestCase):
    def setUp(self):
        # Tmp memory file: a bare LuminAgent() writes turns into the
        # repo's real agent_memory.json, polluting the working copy.
        self.temp_dir = tempfile.mkdtemp()
        self.agent = LuminAgent(memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.router = IntentRouter(agent=self.agent)
        # The user's machine: fast 3B + 8B models installed, 3B resident.
        self.installed = [
            "llama3.2:3b",
            "llama3.1:8b",
            "dolphin3:latest",
            "minicpm-v:latest",
        ]

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _deep_signals(self, loaded):
        return {
            "modality": ModalityType.TEXT,
            "complexity": TaskComplexity.STANDARD,
            "casual": False,
            "deep": True,
            "loaded_models": loaded,
            "prefer_resident": bool(loaded),
        }

    def test_deep_turn_never_picks_resident_3b(self):
        # The 3B is loaded in VRAM, both 8B models are installed but
        # not loaded. A deep question must still go to the 8B thinking
        # partner — the resident shortcut is skipped for deep turns.
        # Dec 27, 2026 (audit M2): deep leads with llama3.1:8b, the
        # documented thinking partner; dolphin3 leads writing/persona.
        signals = self._deep_signals(["llama3.2:3b"])
        chosen, reason = self.router.select_model_with_reason(signals, self.installed)
        self.assertIn("llama3.1:8b", chosen, reason)
        self.assertNotIn("llama3.2:3b", chosen)

    def test_deep_turn_picks_8b_via_signals(self):
        signals = self._deep_signals([])
        chosen, _reason = self.router.select_model_with_reason(signals, self.installed)
        self.assertIn("llama3.1:8b", chosen)

    def test_deep_turn_falls_back_to_llama_8b_without_dolphin(self):
        signals = self._deep_signals([])
        chosen, _reason = self.router.select_model_with_reason(
            signals, ["llama3.2:3b", "llama3.1:8b"]
        )
        self.assertIn("llama3.1:8b", chosen)

    def test_deep_turn_uses_3b_only_when_no_8b_installed(self):
        signals = self._deep_signals(["llama3.2:3b"])
        chosen, _reason = self.router.select_model_with_reason(signals, ["llama3.2:3b"])
        self.assertEqual(chosen, "llama3.2:3b")

    def test_deep_models_list_is_8b_first(self):
        # Dec 27, 2026 (audit M2): the thinking partner leads the deep
        # list; dolphin3 (the writing/persona lead) is the next 8B.
        self.assertEqual(DEEP_CHAT_MODELS[0], "llama3.1:8b")
        self.assertIn("dolphin3", DEEP_CHAT_MODELS[:4])
        # The fast 3B is last resort, never leading.
        self.assertEqual(DEEP_CHAT_MODELS[-1], "llama3.2:3b")

    def test_classifier_marks_deep_questions(self):
        signals = self.router.classify_signals("what do you think about free will")
        self.assertTrue(signals.get("deep"))
        signals = self.router.classify_signals("what is the capital of France")
        self.assertFalse(signals.get("deep"))
        signals = self.router.classify_signals("how was your day")
        self.assertFalse(signals.get("deep"))

    def test_agent_deep_helper_respects_task(self):
        self.assertTrue(self.agent._is_deep_conversation("do you believe in god", "other"))
        self.assertTrue(self.agent._is_deep_conversation("what is consciousness", "research"))
        # Code / file / document tasks have their own paths.
        self.assertFalse(self.agent._is_deep_conversation("do you believe in god", "coding"))
        self.assertFalse(self.agent._is_deep_conversation("how do I fix my bike", "other"))


class TestDeepConversationPrompt(unittest.TestCase):
    def test_system_prompt_has_deep_rule(self):
        self.assertIn("THINKING PARTNER", SYSTEM_PROMPT)
        self.assertIn("DEEP CONVERSATION", SYSTEM_PROMPT)

    def test_deep_reminder_appended_last_on_deep_turns(self):
        prompt = assemble_effective_system_prompt(deep_conversation=True)
        self.assertIn(DEEP_CONVERSATION_REMINDER, prompt)
        # The deep reminder is the final instruction, after the
        # first-person and honesty reminders.
        self.assertGreater(
            prompt.index(DEEP_CONVERSATION_REMINDER),
            prompt.index("HONESTY RULE"),
        )
        # It explicitly overrides the short casual-answer rule.
        self.assertIn("does NOT apply to this turn", prompt)

    def test_deep_reminder_absent_on_normal_turns(self):
        prompt = assemble_effective_system_prompt(deep_conversation=False)
        self.assertNotIn(DEEP_CONVERSATION_REMINDER, prompt)
        self.assertNotIn("DEEP CONVERSATION:", prompt)

    def test_honesty_rule_survives_deep_turns(self):
        prompt = assemble_effective_system_prompt(deep_conversation=True)
        self.assertIn("HONESTY RULE", prompt)
        self.assertIn("I don't know", prompt)


class TestDeepConversationSearchExclusion(unittest.TestCase):
    def setUp(self):
        # Tmp memory file: a bare LuminAgent() writes turns into the
        # repo's real agent_memory.json, polluting the working copy.
        self.temp_dir = tempfile.mkdtemp()
        self.agent = LuminAgent(memory_file=os.path.join(self.temp_dir, "agent_memory.json"))

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_deep_questions_never_need_factual_search(self):
        for q in [
            "what is consciousness",
            "what do you think about free will",
            "do you believe in god",
            "what if AI becomes conscious",
        ]:
            with self.subTest(q=q):
                self.assertFalse(self.agent._needs_factual_search(q, "other"), q)

    def test_factual_questions_still_search(self):
        self.assertTrue(self.agent._needs_factual_search("what is the capital of France", "other"))
        self.assertTrue(self.agent._needs_factual_search("who won the World Series", "other"))

    def test_deep_questions_not_complex_tool_queries(self):
        self.assertFalse(self.agent._is_complex_query("what do you think about free will", "other"))
        self.assertFalse(self.agent._is_complex_query("reflect on what it means to be human", "other"))


if __name__ == "__main__":
    unittest.main()
