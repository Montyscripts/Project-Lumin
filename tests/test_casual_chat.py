"""
Regression tests for casual-chat reply quality, fast routing, research
grounding, and honest offline behavior (Dec 15, 2026).

Alex asked "did you have a good day" on Windows and dolphin3 answered with a
long third-person meta answer — it talked ABOUT the conversation and listed
three hypothetical responses it might give, instead of just answering.
A third Windows test showed "how was your day" doing the same thing, because
the question went down the standard general-reasoning branch (not TRIVIAL),
which still led with dolphin3, and the classifier excluded every question
containing "how" from TRIVIAL.

The fixes guarded by these tests:
1. SYSTEM_PROMPT has a hard DIRECT FIRST-PERSON ANSWERS rule and a hard
   HONESTY rule (say "I don't know", never invent facts/dates/links).
2. Greeting-style questions ("how was your day", "hey", "what's up") are
   classified casual/TRIVIAL and routed to the 8B chat model — never
   dolphin3, through any path.
3. Quick casual chat defaults to llama3.1:8b (Dec 16, 2026 — the fast
   3B proved too weak: it echoed the system-prompt rules verbatim,
   said "I don't know" to a plain "hey", and recited its identity
   instead of answering "tell me something new"). llama3.2:3b is the
   fallback when 8B is not installed. The resident-model shortcut is
   skipped for casual and trivial turns, so a resident 3B can never
   steal a chat question from an installed 8B — same rule as deep
   turns. 8B models stay for harder work too.
4. Casual turns get a short plain system prompt (CASUAL_SYSTEM_PROMPT),
   not the full SYSTEM_PROMPT: the long labeled rule blocks are what
   the 3B echoed verbatim, and the unconditional honesty rule is what
   made it answer "I don't know" to a greeting. The casual prompt has
   no labels, no brackets, no identity paragraph, and the honesty
   guidance is scoped to facts only. Any echoed rule text is also
   stripped from the model's output as a safety net.
5. Open-ended general chat leads with dolphin3 (uncensored, like the
   Telegram bot) AND the first-person + honesty rules, which are appended
   last in the assembled prompt so they win even for dolphin3 and even
   when a custom system prompt is active (the custom prompt prepends,
   never replaces, the base prompt).
6. Factual/research questions search the web first and are grounded in
   the results with source links. Live/current information is never
   guessed when offline — it is refused plainly.
"""

import io
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from core.agent import LuminAgent
from core.prompts import (
    CASUAL_SYSTEM_PROMPT,
    FIRST_PERSON_REMINDER,
    HONESTY_REMINDER,
    SYSTEM_PROMPT,
    TASK_MODELS,
    assemble_effective_system_prompt,
)
from core.router import (
    IntentRouter,
    ModalityType,
    TaskComplexity,
    is_casual_greeting,
)
from core.upload_pipeline import UploadPipeline
from memory.manager import (
    MemoryManager,
    is_code_like,
    query_references_code_or_files,
)
from tools.registry import ToolResult


class TestCasualChatReplies(unittest.TestCase):
    def setUp(self):
        self.agent = LuminAgent()
        self.router = IntentRouter(agent=self.agent)
        # Models as on Alex's machine, plus the fast 3B starter model.
        self.installed = [
            "llama3.2:3b",
            "llama3.1:8b",
            "dolphin3:latest",
            "minicpm-v:latest",
        ]
        self.installed_no_3b = ["llama3.1:8b", "dolphin3:latest", "minicpm-v:latest"]
        self.installed_no_8b = ["llama3.2:3b", "dolphin3:latest", "minicpm-v:latest"]
        self.installed_no_dolphin = ["llama3.2:3b", "llama3.1:8b", "minicpm-v:latest"]

    # --- Greeting classifier ------------------------------------------------

    def test_greeting_questions_are_casual(self):
        for q in (
            "how was your day",
            "how is your day",
            "did you have a good day",
            "hey",
            "hi",
            "what's up",
            "what is up",
            "how are you",
            "how's it going",
            "how's your day",
        ):
            with self.subTest(query=q):
                self.assertTrue(is_casual_greeting(q), q)

    def test_real_how_questions_are_not_casual(self):
        # Real questions that merely start with "how" must not be treated
        # as greetings — they are real work, not small talk.
        for q in (
            "how do I fix this bug",
            "how can I install python",
            "how do I write a for loop",
            "how was the battle of Waterloo fought",
        ):
            with self.subTest(query=q):
                self.assertFalse(is_casual_greeting(q), q)

    def test_how_was_your_day_is_trivial_and_casual(self):
        signals = self.router.classify_signals("how was your day")
        self.assertEqual(signals["complexity"], TaskComplexity.TRIVIAL)
        self.assertEqual(signals["modality"], ModalityType.TEXT)
        self.assertTrue(signals["casual"])

    def test_casual_question_is_trivial(self):
        signals = self.router.classify_signals("did you have a good day")
        self.assertEqual(signals["complexity"], TaskComplexity.TRIVIAL)
        self.assertEqual(signals["modality"], ModalityType.TEXT)
        self.assertTrue(signals["casual"])

    # --- Routing: casual / trivial ------------------------------------------

    def _casual_signals(self):
        return {
            "modality": ModalityType.TEXT,
            "complexity": TaskComplexity.TRIVIAL,
            "loaded_models": [],
            "prefer_resident": False,
            "casual": True,
        }

    def test_casual_chat_prefers_8b(self):
        # Dec 16, 2026: the fast 3B proved too weak for casual chat
        # (echoed the prompt rules verbatim, "I don't know" to "hey",
        # identity recitation for "tell me something new"), so casual
        # chat leads with the 8B instruction follower.
        picked, _reason = self.router.select_model_with_reason(self._casual_signals(), self.installed)
        self.assertEqual(picked, "llama3.1:8b")

    def test_casual_chat_falls_back_to_3b_when_8b_missing(self):
        picked, _reason = self.router.select_model_with_reason(self._casual_signals(), self.installed_no_8b)
        self.assertEqual(picked, "llama3.2:3b")

    def test_casual_chat_never_picks_dolphin_even_when_resident(self):
        # The exact failure mode from the Windows log: dolphin3 was resident
        # and got picked for a greeting. Casual chat must never land on it,
        # through any path — including the resident-model preference.
        signals = self._casual_signals()
        signals["loaded_models"] = ["dolphin3:latest"]
        signals["prefer_resident"] = True
        picked, _reason = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked, "llama3.1:8b")
        picked_reason, _ = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked_reason, "llama3.1:8b")

    def test_casual_chat_reason_path_agrees(self):
        picked, reason = self.router.select_model_with_reason(self._casual_signals(), self.installed)
        self.assertEqual(picked, "llama3.1:8b")
        self.assertIn("casual", reason.lower())

    def test_resident_3b_does_not_steal_casual_turn(self):
        # A resident 3B must never steal a casual turn from an installed
        # 8B — the resident shortcut is skipped for casual turns, same
        # rule as deep turns.
        signals = self._casual_signals()
        signals["loaded_models"] = ["llama3.2:3b"]
        signals["prefer_resident"] = True
        picked, _reason = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked, "llama3.1:8b")
        picked_reason, _ = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked_reason, "llama3.1:8b")

    def test_trivial_chat_prefers_8b(self):
        signals = {
            "modality": ModalityType.TEXT,
            "complexity": TaskComplexity.TRIVIAL,
            "loaded_models": [],
            "prefer_resident": False,
        }
        picked, _reason = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked, "llama3.1:8b")

    def test_trivial_chat_reason_path_agrees(self):
        signals = {
            "modality": ModalityType.TEXT,
            "complexity": TaskComplexity.TRIVIAL,
            "loaded_models": [],
            "prefer_resident": False,
        }
        picked, _reason = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked, "llama3.1:8b")

    def test_resident_3b_does_not_steal_trivial_turn(self):
        # Same resident-shortcut rule for trivial chat ("tell me a fact
        # about dogs"): a resident 3B must not win over an installed 8B.
        signals = {
            "modality": ModalityType.TEXT,
            "complexity": TaskComplexity.TRIVIAL,
            "loaded_models": ["llama3.2:3b"],
            "prefer_resident": True,
        }
        picked, _reason = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked, "llama3.1:8b")
        picked_reason, _ = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked_reason, "llama3.1:8b")

    # --- Routing: open-ended general chat ------------------------------------

    def test_general_open_chat_uses_uncensored_model(self):
        # Open-ended chat (not a greeting, not trivial) leads with dolphin3,
        # like the Telegram bot — straight answers, no refusals.
        signals = {
            "modality": ModalityType.TEXT,
            "complexity": TaskComplexity.STANDARD,
            "loaded_models": [],
            "prefer_resident": False,
        }
        picked, _reason = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked, "dolphin3:latest")
        picked_reason, _ = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked_reason, "dolphin3:latest")

    def test_general_open_chat_falls_back_to_fast_3b_without_dolphin(self):
        signals = {
            "modality": ModalityType.TEXT,
            "complexity": TaskComplexity.STANDARD,
            "loaded_models": [],
            "prefer_resident": False,
        }
        picked, _reason = self.router.select_model_with_reason(signals, self.installed_no_dolphin)
        self.assertEqual(picked, "llama3.2:3b")

    # --- TASK_MODELS ----------------------------------------------------------

    def test_other_task_prefers_8b_and_never_code_model(self):
        self.assertEqual(TASK_MODELS["other"][0], "llama3.1:8b")
        self.assertEqual(TASK_MODELS["other"][1], "llama3.2:3b")
        self.assertIn("dolphin3", TASK_MODELS["other"])  # still a fallback
        self.assertNotIn("qwen2.5-coder:7b", TASK_MODELS["other"])

    def test_research_task_prefers_uncensored_model(self):
        self.assertEqual(TASK_MODELS["research"][0], "dolphin3")
        self.assertIn("llama3.2:3b", TASK_MODELS["research"])

    def test_writing_still_prefers_dolphin3(self):
        # Creative writing is where dolphin's open-ended style is genuinely better.
        self.assertEqual(TASK_MODELS["writing"][0], "dolphin3")

    def test_coding_still_prefers_code_model(self):
        self.assertEqual(TASK_MODELS["coding"][0], "qwen2.5-coder:7b")

    # --- System prompt: first-person + honesty rules --------------------------

    def test_system_prompt_has_direct_first_person_rule(self):
        self.assertIn("DIRECT FIRST-PERSON ANSWERS", SYSTEM_PROMPT)
        self.assertIn("first person", SYSTEM_PROMPT.lower())
        self.assertIn("third person", SYSTEM_PROMPT.lower())
        # The rule must forbid the exact failure modes seen in the log.
        self.assertIn("hypothetical responses", SYSTEM_PROMPT)
        self.assertIn("did you have a good day", SYSTEM_PROMPT)

    def test_system_prompt_has_honesty_rule(self):
        self.assertIn("HONESTY", SYSTEM_PROMPT)
        self.assertIn("I don't know", SYSTEM_PROMPT)
        self.assertIn("Never invent", SYSTEM_PROMPT)
        self.assertIn("cannot verify", SYSTEM_PROMPT)

    def test_custom_prompt_does_not_replace_base_prompt(self):
        # The root-cause question from the Windows log: Alex's 532-char
        # custom prompt must be PREPENDED, never replace the base prompt,
        # so the hard rules always reach the model.
        assembled = assemble_effective_system_prompt(
            user_system_prompt="You are a helpful assistant. Be concise.",
            active_model="llama3.2:3b",
        )
        self.assertIn("You are a helpful assistant. Be concise.", assembled)
        self.assertIn("DIRECT FIRST-PERSON ANSWERS", assembled)
        self.assertIn("HONESTY", assembled)

    def test_first_person_and_honesty_reminders_are_last(self):
        # The rules must be the final instructions the model reads, even
        # with a custom prompt active — so they win over any framing.
        assembled = assemble_effective_system_prompt(
            user_system_prompt="You are a helpful assistant.",
            active_model="dolphin3:latest",
        )
        fp_idx = assembled.rfind(FIRST_PERSON_REMINDER)
        hon_idx = assembled.rfind(HONESTY_REMINDER)
        self.assertGreater(fp_idx, 0)
        self.assertGreater(hon_idx, fp_idx)
        # Nothing but the honesty reminder follows the first-person one.
        self.assertTrue(assembled.strip().endswith(HONESTY_REMINDER))

    def test_uncensored_directive_present_for_dolphin_but_rule_still_last(self):
        # Reconciliation: open chat keeps the uncensored directive (no
        # refusals, straight answers) AND the first-person rule. The
        # directive says "respond directly without preachy meta-
        # explanations" — it agrees with the rule; the rule is appended
        # last so it always wins.
        assembled = assemble_effective_system_prompt(
            user_system_prompt=None,
            active_model="dolphin3:latest",
        )
        self.assertIn("UNCENSORED", assembled)
        directive_idx = assembled.find("UNCENSORED")
        fp_idx = assembled.rfind(FIRST_PERSON_REMINDER)
        self.assertGreater(fp_idx, directive_idx)

    # --- Factual-search detection ----------------------------------------------

    def test_needs_factual_search_for_real_questions(self):
        for q in (
            "what is the capital of France",
            "who wrote Hamlet",
            "when did World War II end",
            "where is the Eiffel Tower",
            "how many people live in Denver",
            "tell me about black holes",
            "what's the latest news",
            "what is the weather in Denver",
        ):
            with self.subTest(query=q):
                self.assertTrue(self.agent._needs_factual_search(q, "other"), q)

    def test_needs_factual_search_skips_casual_and_opinion(self):
        for q in ("how was your day", "hey", "what's up"):
            with self.subTest(query=q):
                self.assertFalse(self.agent._needs_factual_search(q, "other"), q)
        self.assertFalse(self.agent._needs_factual_search(
            "what do you think about the new movie", "other"))
        # Code / file tasks have their own data sources, not web search.
        self.assertFalse(self.agent._needs_factual_search(
            "what is a Python decorator", "coding"))
        self.assertFalse(self.agent._needs_factual_search(
            "what is in this file", "file_ops"))

    def test_needs_live_info_only_for_current_info(self):
        for q in (
            "what's the latest news",
            "what is the weather in Denver today",
            "what are flight prices to Tokyo",
        ):
            with self.subTest(query=q):
                self.assertTrue(self.agent._needs_live_info(q), q)
        # General knowledge is NOT live info — it can be answered from the
        # model's own knowledge (honestly) when offline.
        self.assertFalse(self.agent._needs_live_info("what is the capital of France"))
        self.assertFalse(self.agent._needs_live_info("who wrote Hamlet"))

    # --- Research grounding + honest offline behavior --------------------------

    def _stub_search(self, result):
        """Replace the registry's web_search with a canned result."""
        captured = {}

        def fake_execute(tool_name, *args, **kwargs):
            captured["tool"] = tool_name
            captured["query"] = args[0] if args else None
            return result

        self.agent.tool_registry.execute_tool = fake_execute
        self.agent.local_models = []
        return captured

    def test_general_research_question_is_not_rewritten_as_flights(self):
        # A general question must be searched as-is — the old code
        # prepended "flights from" to every research query.
        captured = self._stub_search(ToolResult(
            status="failed",
            tool="web_search",
            error="No search results or snippets were returned.",
        ))
        self.agent._check_internet_available = lambda timeout=3.0: True
        out = self.agent._handle_grounded_research_query(
            "what is the capital of France", "llama3.2:3b")
        self.assertNotIn("flights from", captured["query"])
        self.assertIn("capital of France", captured["query"])
        # Search failed, but this is general knowledge: the model has no
        # installed model here, so it must say it doesn't know — not guess.
        self.assertIn("don't know", out.lower())

    def test_live_info_offline_is_refused_honestly(self):
        # The core honesty standard: offline + live/current question =
        # a plain "I can't verify this offline", never a made-up answer.
        self._stub_search(ToolResult(
            status="failed",
            tool="web_search",
            error="No search results or snippets were returned.",
        ))
        self.agent._check_internet_available = lambda timeout=3.0: False
        # The weather connector calls urllib.request.urlopen directly
        # (not web_search), so the offline simulation must cover that
        # transport too — otherwise the request reaches the real API.
        # This test used to pass by accident: the connector's request
        # was rejected with HTTP 400 (bad `apparent_temperature_2m`
        # variable, Dec 16, 2026), so the error path ran and the
        # internet check refused it. With the request fixed, a real
        # network failure has to be simulated here instead.
        with patch("urllib.request.urlopen",
                   side_effect=Exception("no route to host")):
            out = self.agent._handle_grounded_research_query(
                "what's the weather in Denver today", "llama3.2:3b")
        self.assertIn("can't verify this offline", out.lower())
        self.assertIn("go online", out.lower())
        # Must not invent a temperature, a forecast, or a source link.
        self.assertNotIn("http", out)

    def test_live_info_online_no_results_says_so_plainly(self):
        self._stub_search(ToolResult(
            status="failed",
            tool="web_search",
            error="No search results or snippets were returned.",
        ))
        self.agent._check_internet_available = lambda timeout=3.0: True
        out = self.agent._handle_grounded_research_query(
            "what's the latest on the Denver mayoral race", "llama3.2:3b")
        self.assertIn("found nothing", out.lower())
        self.assertIn("not going to guess", out.lower())
        self.assertIn("duckduckgo.com", out)

    def test_city_to_city_route_is_a_flight_query(self):
        # "Denver to Tokyo" has no flight keywords, but a bare city-to-city
        # route IS a flight search — it must get the flight failure message
        # with the aggregator links, not the general one.
        self._stub_search(ToolResult(
            status="failed",
            tool="web_search",
            error="No results returned",
        ))
        self.agent._check_internet_available = lambda timeout=3.0: True
        out = self.agent._handle_grounded_research_query("Denver to Tokyo", "llama3.2:3b")
        self.assertIn("Factual Search Notice", out)
        self.assertIn("Google Flights", out)

    def test_how_to_question_is_not_a_flight_query(self):
        # "how to cook rice" looks like "X to Y" but starts with a question
        # word — it must never be rewritten into a flight search.
        captured = self._stub_search(ToolResult(
            status="failed",
            tool="web_search",
            error="No results returned",
        ))
        self.agent._check_internet_available = lambda timeout=3.0: True
        out = self.agent._handle_grounded_research_query("how to cook rice", "llama3.2:3b")
        self.assertNotIn("flights from", captured["query"])
        self.assertNotIn("Factual Search Notice", out)

    def test_grounded_success_returns_snippets_with_source_links(self):
        # Online + search works + model unavailable: return the retrieved
        # snippets directly, with their source URLs, so the user can study
        # them — never an answer from memory alone.
        self._stub_search(ToolResult(
            status="success",
            tool="web_search",
            succeeded=(
                "Retrieved 2 search snippet(s) for 'capital of France':\n\n"
                "• **Title**: Paris — Capital of France\n"
                "  **Source**: https://example.com/paris\n"
                "  **Snippet**: Paris is the capital of France.\n\n"
                "• **Title**: France facts\n"
                "  **Source**: https://example.org/france\n"
                "  **Snippet**: The capital is Paris."
            ),
        ))
        out = self.agent._handle_grounded_research_query(
            "what is the capital of France", "llama3.2:3b")
        self.assertIn("https://example.com/paris", out)
        self.assertIn("https://example.org/france", out)
        self.assertIn("Paris", out)


class TestCasualChatCodeLeak(unittest.TestCase):
    """Regression tests for the casual-chat code-analysis bug (Dec 16, 2026).

    Alex's Windows log (new zip with cloud brain + WebSocket fix):
    weather PASSED, free will PASSED, background research PASSED — but
    "hey" got a meta code-analysis reply ("Based on the provided code
    snippet, I'll attempt to analyze and generate a response for the
    input 'hey'... The code snippet checks if it matches any of the
    following patterns: `^(hey|hi|hello|...)`") and "hello tell me
    something new" got a description of the agent's own source
    (TTS sections, _handle_meta_command, ...).

    Root cause, two leaks combined:
    1. The upload pipeline chunks every analyzed file — including the
       agent's own source (router.py, agent.py, start_app.bat) — into
       long-term semantic memory. The shipped file holds 1,164
       code-like records out of 1,983.
    2. The keyword fallback in search_memories used SUBSTRING matching
       ("hey" matched any memory containing "they", "me" matched
       "memory"/"name"), so a greeting recalled router.py source
       chunks, which were injected as "[RECALLED FACTS]" right above
       the user's greeting — and the weak 3B model analyzed them
       instead of chatting.

    Fixes guarded here:
    1. search_memories gains exclude_code: code / file-analysis
       records are dropped from BOTH the semantic and keyword paths.
    2. The keyword fallback matches whole words only.
    3. Retrieval excludes code unless the question actually references
       code or files (same principle as the upload-hijack guard).
    4. File-analysis stores are tagged kind="file_analysis".
    5. The system prompt forbids analyzing code in a casual reply.
    """

    # Literal shapes of the records the shipped memory file holds.
    ROUTER_CODE_CHUNK = (
        '[router.py] # path — never the "general reasoning" path that leads with dolphin3 for\n'
        "# open-ended chat, because dolphin3 answers greetings with third-person\n"
        "# meta essays instead of answering. The patterns are anchored phrases,\n"
        '# NOT bare "how": real questions that merely start with "how" ("how do I\n'
        '# fix X", "how can I...") must not match.\n'
        "CASUAL_GREETING_PATTERNS = (\n"
        'r"^(hey|hi|hello|yo|sup|howdy|good\\s+morning|good\\s+afternoon|good\\s+evening|good\\s+day)\\b",'
    )
    ROUTER_SUMMARY = (
        "File Analysis - router.py: ### Text/Code File Analysis: router.py\n"
        "- **Size**: 55.1 KB\n\n"
        "### [Code/Text Structural Analysis Map]: router.py\n"
        "- **File Size**: 55.08 KB\n- **Total Lines**: 1066"
    )
    AGENT_CODE_CHUNK = (
        "[agent.py] def _handle_meta_command(self, query): handles meta commands "
        "like reset system prompt and forget. The function checks keywords and "
        "dispatches to handlers."
    )
    CATS_FACT = "User has three cats: Whiskers, Milo and Luna."

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.mgr = MemoryManager(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"),
            client=None,
        )
        self.mgr.memories = [
            {"text": self.ROUTER_CODE_CHUNK, "timestamp": 1.0, "embedding": None},
            {"text": self.ROUTER_SUMMARY, "timestamp": 2.0, "embedding": None},
            {"text": self.AGENT_CODE_CHUNK, "timestamp": 3.0, "embedding": None},
            {"text": self.CATS_FACT, "timestamp": 4.0, "embedding": None},
        ]

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    # --- Code detection ------------------------------------------------------

    def test_is_code_like_detects_agent_source(self):
        for text in (self.ROUTER_CODE_CHUNK, self.ROUTER_SUMMARY, self.AGENT_CODE_CHUNK):
            with self.subTest(text=text[:40]):
                self.assertTrue(is_code_like(text), text[:60])

    def test_is_code_like_ignores_conversational_memories(self):
        for text in (
            self.CATS_FACT,
            "User likes coffee in the morning.",
            "User works nights at the coffee shop.",
        ):
            with self.subTest(text=text):
                self.assertFalse(is_code_like(text), text)

    # --- Keyword fallback: whole words, not substrings ----------------------

    def test_keyword_fallback_uses_whole_words(self):
        # "hey" must not match a memory that merely contains "they",
        # and "me" must not match "memory" / "name".
        self.mgr.memories = [
            {"text": "They went to the store yesterday.", "timestamp": 1.0, "embedding": None},
            {"text": "Remember to save the memory file.", "timestamp": 2.0, "embedding": None},
        ]
        self.assertEqual(self.mgr.search_memories("hey", limit=2), [])
        self.assertEqual(self.mgr.search_memories("me", limit=2), [])
        # Whole words still match.
        self.assertEqual(len(self.mgr.search_memories("they went", limit=2)), 1)

    # --- exclude_code filter ---------------------------------------------------

    def test_casual_search_excludes_code_but_keeps_conversation(self):
        # The hazard, documented: WITHOUT the filter, "hey" recalls the
        # greeting-regex chunk itself (it contains the whole word "hey").
        unfiltered = self.mgr.search_memories("hey", limit=2, exclude_code=False)
        self.assertTrue(any("CASUAL_GREETING_PATTERNS" in m["text"] for m in unfiltered))
        # WITH the filter, no code reaches a casual turn.
        filtered = self.mgr.search_memories("hey", limit=2, exclude_code=True)
        self.assertEqual(filtered, [])
        filtered2 = self.mgr.search_memories("hello tell me something new", limit=2, exclude_code=True)
        self.assertEqual(filtered2, [])
        # Conversational memories still recall through the same filter.
        recalled = self.mgr.search_memories("tell me about my cats", limit=2, exclude_code=True)
        self.assertEqual([m["text"] for m in recalled], [self.CATS_FACT])

    def test_semantic_path_also_excludes_code(self):
        # Even a perfect embedding match must not surface code when
        # exclude_code is set — the semantic path had the same hole.
        class _StubClient:
            def get_embedding(self, text):
                return [1.0, 0.0]

        mgr = MemoryManager(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"),
            client=_StubClient(),
        )
        mgr.memories = [
            {"text": self.ROUTER_CODE_CHUNK, "timestamp": 1.0, "embedding": [1.0, 0.0]},
            {"text": self.CATS_FACT, "timestamp": 2.0, "embedding": [0.0, 1.0]},
        ]
        self.assertEqual(mgr.search_memories("hey", limit=2, exclude_code=True), [])
        unfiltered = mgr.search_memories("hey", limit=2, exclude_code=False)
        self.assertEqual(len(unfiltered), 1)
        self.assertIn("CASUAL_GREETING_PATTERNS", unfiltered[0]["text"])

    def test_file_analysis_kind_is_excluded_for_casual_turns(self):
        self.mgr.memories = []
        self.mgr.store_long_term_memory(
            "File Analysis - notes.txt: some notes", kind="file_analysis")
        self.assertEqual(
            self.mgr.search_memories("notes", limit=2, exclude_code=True), [])
        self.assertEqual(
            len(self.mgr.search_memories("notes", limit=2, exclude_code=False)), 1)

    # --- Code-reference gate ---------------------------------------------------

    def test_query_references_code_or_files(self):
        for q in (
            "hey",
            "hello tell me something new",
            "how are my cats",
            "how was your day",
            "what do you think about free will",
            "what's the weather like in Denver right now?",
            "tell me something new",
        ):
            with self.subTest(query=q):
                self.assertFalse(query_references_code_or_files(q), q)
        for q in (
            "fix the bug in router.py",
            "what does _handle_meta_command do",
            "how do I write a for loop",
            "what is in this file",
            "explain the code in agent.py",
            "summarize this document",
        ):
            with self.subTest(query=q):
                self.assertTrue(query_references_code_or_files(q), q)

    # --- System prompt: never analyze code in a casual reply -------------------

    def test_system_prompt_forbids_code_analysis_in_casual_replies(self):
        self.assertIn("Based on the provided code snippet", SYSTEM_PROMPT)
        self.assertIn("The code snippet appears to be", SYSTEM_PROMPT)
        self.assertIn("A greeting is never a request for a code review", SYSTEM_PROMPT)

    def test_first_person_reminder_forbids_code_analysis(self):
        self.assertIn("Never analyze code", FIRST_PERSON_REMINDER)
        self.assertIn("if recalled context contains code, ignore it", FIRST_PERSON_REMINDER)

    # --- End to end: the prompt a casual turn actually sends -------------------

    def _make_agent(self):
        patches = [
            patch.object(LuminAgent, "_init_mcp_server", return_value=None),
            patch.object(LuminAgent, "_ensure_starter_model", return_value=None),
            patch.object(
                LuminAgent, "_fetch_local_models",
                return_value=["dolphin3:latest", "llama3.1:8b", "llama3.2:3b"],
            ),
        ]
        for p in patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in patches])
        agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        agent.upload_pipeline = UploadPipeline(
            workspace_dir=os.path.join(self.temp_dir, "uploads"))
        agent.tool_registry.upload_pipeline = agent.upload_pipeline
        agent.local_models = ["dolphin3:latest", "llama3.1:8b", "llama3.2:3b"]
        if getattr(agent, "resource_governor", None) is not None:
            agent.resource_governor.filter_allowed_models = (
                lambda models: list(models)
            )
        agent.ollama_client.generate_content = MagicMock(
            return_value="canned answer")
        agent.play_speech_response = MagicMock()
        # Seed the exact poisoned state from the Windows log: the agent's
        # own source chunks sitting in long-term memory.
        agent.memory_manager.memories = [
            {"text": self.ROUTER_CODE_CHUNK, "timestamp": 1.0, "embedding": None},
            {"text": self.ROUTER_SUMMARY, "timestamp": 2.0, "embedding": None},
            {"text": self.AGENT_CODE_CHUNK, "timestamp": 3.0, "embedding": None},
            {"text": self.CATS_FACT, "timestamp": 4.0, "embedding": None},
        ]
        return agent

    def _run(self, agent, query, **kwargs):
        old_stdout = sys.stdout
        sys.stdout = buffer = io.StringIO()
        try:
            result = agent.process_query(query, **kwargs)
        finally:
            sys.stdout = old_stdout
        return result, buffer.getvalue()

    def _all_prompts(self, agent):
        prompts = []
        for call in agent.ollama_client.generate_content.call_args_list:
            kwargs = call.kwargs
            prompts.append(kwargs.get("prompt", ""))
        return prompts

    def test_hey_turn_prompt_contains_no_code(self):
        agent = self._make_agent()
        self._run(agent, "hey")
        prompts = self._all_prompts(agent)
        self.assertTrue(prompts, "no LLM call was made for 'hey'")
        for prompt in prompts:
            self.assertNotIn("CASUAL_GREETING_PATTERNS", prompt)
            self.assertNotIn("router.py", prompt)
            self.assertNotIn("_handle_meta_command", prompt)
            self.assertNotIn("File Analysis", prompt)
            self.assertNotIn("RECALLED FACTS", prompt)
        model = agent.ollama_client.generate_content.call_args.kwargs["model"]
        self.assertEqual(model, "llama3.1:8b")

    def test_hello_tell_me_something_new_prompt_contains_no_code(self):
        agent = self._make_agent()
        self._run(agent, "hello tell me something new")
        prompts = self._all_prompts(agent)
        self.assertTrue(prompts, "no LLM call was made")
        for prompt in prompts:
            self.assertNotIn("CASUAL_GREETING_PATTERNS", prompt)
            self.assertNotIn("router.py", prompt)
            self.assertNotIn("_handle_meta_command", prompt)
            self.assertNotIn("File Analysis", prompt)
            self.assertNotIn("RECALLED FACTS", prompt)

    def test_code_question_still_recalls_code(self):
        # The gate must not break real code work: a question about the
        # agent's own source still recalls the relevant chunks.
        agent = self._make_agent()
        self._run(agent, "what does _handle_meta_command do")
        prompts = self._all_prompts(agent)
        self.assertTrue(prompts, "no LLM call was made")
        self.assertTrue(
            any("_handle_meta_command" in p for p in prompts),
            "code context missing for a code question")


class TestCasualChatPromptEcho(unittest.TestCase):
    """Regression tests for the casual-chat prompt-echo failures
    (Dec 16, 2026).

    Alex's Windows log (the casual-chat-fix zip): weather PASSED and
    free will PASSED, but casual chat was STILL broken in a new way —
    the code-analysis bug was gone, but now:
    - "hey" got "I don't know." — the honesty rule misfiring on a
      greeting, which is not a factual question.
    - "hello tell me something new" got a canned self-introduction
      ("I am LUMIN, a fully local, high-fidelity AI software
      engineering partner...") instead of answering the question.
    - "tell me a fact about dogs" got the prompt rules echoed verbatim
      ("[CONVERSATIONAL REPLY RULE] ... HONESTY RULE: ... [RESPONSE]
      ...") and then a wrong answer about Denver weather — the question
      before it — instead of a dog fact.

    Root cause: the weak 3B model was handed the full system prompt
    (custom 532-char identity paragraph + long labeled rule blocks),
    which it treats as content to repeat rather than instructions to
    follow, and it was routed to the 3B first for casual/trivial chat.

    Fixes guarded here:
    1. Casual turns get only CASUAL_SYSTEM_PROMPT — one short plain
       paragraph, no labels, no brackets, no identity paragraph, and
       the honesty guidance scoped to facts only.
    2. Casual and trivial chat route to llama3.1:8b first (3B is the
       fallback), and the resident shortcut is skipped for them, so a
       resident 3B can never steal a chat turn from an installed 8B.
    3. _clean_response_text strips echoed rule blocks and "[RESPONSE]"
       markers as a safety net.
    """

    def setUp(self):
        self.agent = LuminAgent()
        self.router = IntentRouter(agent=self.agent)
        self.installed = [
            "llama3.2:3b",
            "llama3.1:8b",
            "dolphin3:latest",
            "minicpm-v:latest",
        ]

    # --- The casual prompt itself --------------------------------------

    def test_casual_prompt_has_no_honesty_rule(self):
        # The unconditional "I don't know" instruction is what made the
        # model answer a plain "hey" with "I don't know". A casual
        # prompt must not contain it, nor the labeled reminder blocks.
        prompt = assemble_effective_system_prompt(
            user_system_prompt="You are LUMIN — a high-fidelity local-first AI software engineering partner.",
            active_model="llama3.1:8b",
            casual=True,
        )
        self.assertNotIn("I don't know", prompt)
        self.assertNotIn(HONESTY_REMINDER, prompt)
        self.assertNotIn(FIRST_PERSON_REMINDER, prompt)
        self.assertNotIn("HONESTY RULE", prompt)
        self.assertNotIn("CONVERSATIONAL REPLY RULE", prompt)

    def test_casual_prompt_has_no_identity_paragraph(self):
        # The custom identity paragraph is what the model recited
        # instead of answering "tell me something new".
        prompt = assemble_effective_system_prompt(
            user_system_prompt="You are LUMIN — a high-fidelity local-first AI software engineering partner.",
            active_model="llama3.1:8b",
            casual=True,
        )
        self.assertNotIn("high-fidelity local-first AI software engineering partner", prompt)
        self.assertNotIn("senior-staff-engineer", prompt)

    def test_casual_prompt_is_short_and_plain(self):
        prompt = assemble_effective_system_prompt(casual=True)
        self.assertEqual(prompt, CASUAL_SYSTEM_PROMPT)
        self.assertLess(len(prompt), 1000)
        self.assertNotIn("RULE:", prompt)
        self.assertNotIn("[RESPONSE]", prompt)
        self.assertNotIn("[", prompt)  # no bracketed labels at all

    def test_casual_prompt_still_forbids_code_analysis(self):
        # The code-leak protection must survive the prompt rewrite.
        prompt = assemble_effective_system_prompt(casual=True)
        self.assertIn("never analyze code", prompt)
        self.assertIn("code snippet", prompt)

    def test_non_casual_prompt_unchanged(self):
        # The default (non-casual) path still assembles the full prompt
        # with the rules last — casual=True must not leak into it.
        assembled = assemble_effective_system_prompt(
            user_system_prompt="You are a helpful assistant.",
            active_model="dolphin3:latest",
        )
        self.assertIn("DIRECT FIRST-PERSON ANSWERS", assembled)
        self.assertIn(HONESTY_REMINDER, assembled)
        self.assertTrue(assembled.strip().endswith(HONESTY_REMINDER))

    # --- Routing: fact questions go to the 8B --------------------------

    def test_fact_question_routes_to_8b(self):
        # The exact failure: "tell me a fact about dogs" went to the
        # 3B (TRIVIAL / "fast response") and echoed the prompt rules.
        signals = self.router.classify_signals("tell me a fact about dogs")
        self.assertEqual(signals["complexity"], TaskComplexity.TRIVIAL)
        self.assertFalse(signals["casual"])
        picked, _reason = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked, "llama3.1:8b")
        picked_reason, _ = self.router.select_model_with_reason(signals, self.installed)
        self.assertEqual(picked_reason, "llama3.1:8b")

    # --- Echo stripping: the safety net --------------------------------

    ECHOED_DOGS_REPLY = (
        "[CONVERSATIONAL REPLY RULE]\n"
        "Answer casual questions directly, in the first person, in one or two sentences. "
        "Never describe or analyze the conversation, never talk about yourself or the user "
        "in the third person, and never list hypothetical responses you \"might\" give. "
        "Never analyze code or describe a code snippet in a casual reply — if recalled "
        "context contains code, ignore it and just answer conversationally.\n\n"
        "HONESTY RULE: Say \"I don't know\" when you don't know. Never invent facts, dates, "
        "numbers, prices, quotes, or links, and never present a guess as a fact. If a "
        "question needs factual, current, or external information you cannot verify, say so "
        "plainly — do not make up an answer. Keep it clear what you know, what you looked "
        "up, and what you cannot verify.\n\n"
        "[RESPONSE]\n"
        "I don't know what the current weather conditions are in Denver, Colorado."
    )

    def test_clean_response_strips_echoed_rules(self):
        cleaned = self.agent._clean_response_text(self.ECHOED_DOGS_REPLY)
        self.assertNotIn("CONVERSATIONAL REPLY RULE", cleaned)
        self.assertNotIn("HONESTY RULE", cleaned)
        self.assertNotIn("[RESPONSE]", cleaned)
        # The answer itself survives the strip (even though it is the
        # wrong answer here — the prompt + routing fix is what makes the
        # model answer about dogs; the strip only removes the echo).
        self.assertIn("Denver", cleaned)

    def test_clean_response_strips_bare_rule_labels(self):
        # A partial echo — just the label lines, no [RESPONSE] marker.
        text = (
            "CONVERSATIONAL REPLY RULE: Answer casual questions directly.\n"
            "Hey! What's up?"
        )
        cleaned = self.agent._clean_response_text(text)
        self.assertNotIn("CONVERSATIONAL REPLY RULE", cleaned)
        self.assertIn("Hey! What's up?", cleaned)

    # --- End to end: the prompt + model a casual turn actually uses ---

    def _make_agent(self):
        patches = [
            patch.object(LuminAgent, "_init_mcp_server", return_value=None),
            patch.object(LuminAgent, "_ensure_starter_model", return_value=None),
            patch.object(
                LuminAgent, "_fetch_local_models",
                return_value=["dolphin3:latest", "llama3.1:8b", "llama3.2:3b"],
            ),
        ]
        for p in patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in patches])
        agent = LuminAgent(
            memory_file=os.path.join(tempfile.mkdtemp(), "agent_memory.json"))
        agent.upload_pipeline = UploadPipeline(
            workspace_dir=os.path.join(tempfile.mkdtemp(), "uploads"))
        agent.tool_registry.upload_pipeline = agent.upload_pipeline
        agent.local_models = ["dolphin3:latest", "llama3.1:8b", "llama3.2:3b"]
        if getattr(agent, "resource_governor", None) is not None:
            agent.resource_governor.filter_allowed_models = (
                lambda models: list(models)
            )
        agent.ollama_client.generate_content = MagicMock(
            return_value="canned answer")
        agent.play_speech_response = MagicMock()
        return agent

    def _run(self, agent, query, **kwargs):
        old_stdout = sys.stdout
        sys.stdout = buffer = io.StringIO()
        try:
            result = agent.process_query(query, **kwargs)
        finally:
            sys.stdout = old_stdout
        return result, buffer.getvalue()

    def _last_call(self, agent):
        call = agent.ollama_client.generate_content.call_args
        self.assertIsNotNone(call, "no LLM call was made")
        return call.kwargs

    def _assert_casual_prompt_with_persona(self, kwargs):
        # Dec 27, 2026 (v1.2.2 persona-parity round): this pair of
        # tests used to pin the casual system instruction as
        # EXACTLY CASUAL_SYSTEM_PROMPT. That was the bug the
        # owner's live test exposed: the casual lane carried no
        # persona and no context at all, so persona questions
        # ("are you my friend", "did you have a good day")
        # collapsed into stock boilerplate. The casual paragraph
        # itself is unchanged and still present IN FULL — the pin
        # now asserts the new contract: the persona block built
        # from the active IDENTITY.md LEADS, and the casual
        # paragraph follows verbatim, last.
        self.assertEqual(kwargs["model"], "llama3.1:8b")
        system = kwargs.get("system_instruction", "")
        self.assertTrue(system.endswith(CASUAL_SYSTEM_PROMPT))
        self.assertTrue(system.startswith(
            "You are the person described in these identity notes"))
        # Persona content from the active IDENTITY.md is in it.
        self.assertIn("IDENTITY", system)

    def test_hey_uses_casual_prompt_and_8b(self):
        agent = self._make_agent()
        self._run(agent, "hey")
        kwargs = self._last_call(agent)
        self._assert_casual_prompt_with_persona(kwargs)

    def test_fact_question_uses_casual_prompt_and_8b(self):
        agent = self._make_agent()
        self._run(agent, "tell me a fact about dogs")
        kwargs = self._last_call(agent)
        self._assert_casual_prompt_with_persona(kwargs)

    def test_deep_turn_does_not_use_casual_prompt(self):
        agent = self._make_agent()
        self._run(agent, "what do you think about free will")
        kwargs = self._last_call(agent)
        system = kwargs.get("system_instruction", "")
        self.assertNotEqual(system, CASUAL_SYSTEM_PROMPT)
        self.assertIn("DEEP CONVERSATION", system)
        # Dec 27, 2026 (audit M2): deep turns run on llama3.1:8b, the
        # documented thinking partner — dolphin3 leads writing/persona.
        self.assertEqual(kwargs["model"], "llama3.1:8b")


if __name__ == "__main__":
    unittest.main()
