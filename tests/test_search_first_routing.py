"""
Search-first routing (Dec 27, 2026 — the owner's design call):

When Lumin is ONLINE and the user's request is a plain INFORMATION
LOOKUP (a factual question about the world — who/what/when/where/how
many, current events, prices, definitions, "look up X"), the turn goes
to the WEB SEARCH path and is answered from the retrieved results.
It is NOT sent to a cloud model: free-tier cloud brains bounce under
load ("too many users") while plain search answers faster and cites
sources.

Models keep the work they are for: document writing, study help,
analysis, deep conversation, reasoning over user-provided material,
persona/story turns, code. A provider LOCK still wins over the new
routing, and offline behavior is unchanged.

Pins:
1. _is_info_lookup: lookups are recognized (including a live-data
   question wearing a planning label, and a bare city-to-city route);
   analysis / teaching / deep / opinion / writing / document / pure
   calculation turns are NOT lookups.
2. The planning-label lookup only counts while online — offline the
   existing routing (and its honesty notes) is untouched.
3. In _handle_grounded_research_query, with the cloud brain enabled
   and relevant results in hand, a plain lookup is synthesized
   LOCALLY: the cloud brain is never called and no cloud label or
   failure note is attached.
4. A provider lock restores cloud synthesis for the same lookup.
5. Analysis-flavored research keeps cloud synthesis.
6. Offline, a lookup in the grounded handler behaves exactly as
   before: local synthesis plus the plain offline note.
7. End to end through process_query: the planning-label price lookup
   reaches the grounded research handler and the cloud brain is never
   called.
"""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from core.agent import LuminAgent
from tools.registry import ToolResult

try:
    from connectors.cloud_brain import DEFAULT_MODEL
except Exception:  # pragma: no cover - connector layout guard
    DEFAULT_MODEL = "gemini-2.5-flash"


CANBERRA_RESULTS = (
    "Retrieved 2 search snippet(s) for 'capital australia':\n\n"
    "• **Title**: Canberra - Wikipedia\n"
    "  **Source**: https://en.wikipedia.org/wiki/Canberra\n"
    "  **Snippet**: Canberra is the capital city of Australia and the largest inland city in the country.\n\n"
    "• **Title**: What Is The Capital Of Australia? - WorldAtlas\n"
    "  **Source**: https://www.worldatlas.com/articles/what-is-the-capital-of-australia.html\n"
    "  **Snippet**: Canberra is the capital of the Federation of Australia and has been in place since 1913."
)

ROME_RESULTS = (
    "Retrieved 1 search snippet(s) for 'roman empire modern law':\n\n"
    "• **Title**: Roman law - Wikipedia\n"
    "  **Source**: https://en.wikipedia.org/wiki/Roman_law\n"
    "  **Snippet**: Roman law shaped modern legal systems across Europe; the empire's legal codes still influence civil law today."
)


class _AgentCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="lumin-search-first-")
        self.agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.agent.local_models = [
            "llama3.1:8b", "llama3.2:3b", "dolphin3", "qwen2.5-coder:7b"]

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# 1-2. The classifier
# ---------------------------------------------------------------------------
class TestIsInfoLookup(_AgentCase):
    def test_plain_factual_questions_are_lookups(self):
        for query, task in (
            ("what is the capital of France", "other"),
            ("who won the world series last night", "other"),
            ("when did the new season start", "research"),
            ("tell me about black holes", "other"),
            ("how many people live in Denver", "other"),
        ):
            with self.subTest(query=query):
                self.assertTrue(self.agent._is_info_lookup(query, task), query)

    def test_bare_route_is_a_flight_lookup(self):
        self.assertTrue(self.agent._is_info_lookup("Denver to Tokyo", "other"))

    def test_planning_label_price_lookup_counts_when_online(self):
        with patch.object(self.agent, "_check_internet_available",
                          return_value=True):
            self.assertTrue(self.agent._is_info_lookup(
                "what is the price of a flight to Tokyo for my trip",
                "planning"))

    def test_planning_label_price_lookup_does_not_count_offline(self):
        # Offline the existing routing (cloud-offline note + local
        # model) must be untouched by the new branch.
        with patch.object(self.agent, "_check_internet_available",
                          return_value=False):
            self.assertFalse(self.agent._is_info_lookup(
                "what is the price of a flight to Tokyo for my trip",
                "planning"))

    def test_model_work_is_not_a_lookup(self):
        cases = (
            # deep conversation / opinion
            ("what do you think about free will", "other"),
            # teaching / explanation
            ("explain how photosynthesis works", "other"),
            ("why is the sky blue", "other"),
            # analysis / comparison
            ("compare the iPhone 16 and the Pixel 9", "other"),
            ("research and explain how the Roman Empire shaped modern law",
             "research"),
            # writing / documents / code stay with their own paths
            ("write me a story about the ocean", "writing"),
            ("summarize this document for me", "document_analysis"),
            ("write a python function to sort a list", "coding"),
            # pure calculation is math work, not a lookup — even
            # wearing the word "price"
            ("calculate the price of 3 notebooks at 2 dollars each", "math"),
            ("what is 15 percent of 240", "math"),
            # casual chat
            ("hey", "other"),
            ("how was your day", "other"),
        )
        with patch.object(self.agent, "_check_internet_available",
                          return_value=True):
            for query, task in cases:
                with self.subTest(query=query):
                    self.assertFalse(
                        self.agent._is_info_lookup(query, task), query)


# ---------------------------------------------------------------------------
# 3-6. The grounded research handler: who writes the answer
# ---------------------------------------------------------------------------
class TestGroundedHandlerSearchFirst(_AgentCase):
    def setUp(self):
        super().setUp()
        self.cloud_calls = []

    def _run_handler(self, query, results_text, online=True):
        def _exec(tool, q, *args, **kwargs):
            return ToolResult(status="success", tool="web_search",
                              succeeded=results_text)

        def _fake_cloud(prompt, system_instruction=""):
            self.cloud_calls.append(prompt)
            return "CLOUD SYNTH ANSWER", None

        with patch.object(self.agent.tool_registry, "execute_tool",
                          side_effect=_exec), \
             patch.object(self.agent, "_cloud_brain_wanted",
                          return_value=True), \
             patch.object(self.agent, "_check_internet_available",
                          return_value=online), \
             patch.object(self.agent, "_call_cloud_brain",
                          side_effect=_fake_cloud), \
             patch.object(self.agent.ollama_client, "generate_content",
                          return_value=(
                              "The capital of Australia is Canberra. "
                              "Source: https://en.wikipedia.org/wiki/Canberra")):
            return self.agent._handle_grounded_research_query(
                query, "llama3.2:3b")

    def test_lookup_is_synthesized_locally_cloud_not_called(self):
        res = self._run_handler(
            "What's the capital of Australia?", CANBERRA_RESULTS)
        self.assertEqual(self.cloud_calls, [])
        self.assertIn("Canberra", res)
        self.assertIn("https://en.wikipedia.org/wiki/Canberra", res)
        self.assertNotIn("Cloud brain", res)
        self.assertNotIn("CLOUD SYNTH ANSWER", res)

    def test_provider_lock_restores_cloud_synthesis(self):
        self.agent.force_model = "cloud_brain"
        res = self._run_handler(
            "What's the capital of Australia?", CANBERRA_RESULTS)
        self.assertEqual(len(self.cloud_calls), 1)
        self.assertIn("CLOUD SYNTH ANSWER", res)
        self.assertIn("Cloud brain", res)

    def test_analysis_research_keeps_cloud_synthesis(self):
        res = self._run_handler(
            "research and explain how the Roman Empire shaped modern law",
            ROME_RESULTS)
        self.assertEqual(len(self.cloud_calls), 1)
        self.assertIn("CLOUD SYNTH ANSWER", res)

    def test_offline_lookup_keeps_the_plain_offline_note(self):
        res = self._run_handler(
            "What's the capital of Australia?", CANBERRA_RESULTS,
            online=False)
        # No cloud call offline (as before), local synthesis answers,
        # and the cloud-offline note is appended exactly as before.
        self.assertEqual(self.cloud_calls, [])
        self.assertIn("Canberra", res)
        self.assertIn("offline", res.lower())


# ---------------------------------------------------------------------------
# 7. End to end: the planning-label lookup reaches the search path
# ---------------------------------------------------------------------------
class TestSearchFirstProcessQuery(_AgentCase):
    def setUp(self):
        super().setUp()
        self.agent.cloud_brain_config = {
            "enabled": True, "provider": "gemini", "model": DEFAULT_MODEL,
        }
        self.agent._refresh_cloud_brain_config_from_config = lambda: None
        self.agent.play_speech_response = lambda text: None
        self.cloud_calls = []

        agent = self.agent
        outer = self

        class CountingRegistry:
            def is_enabled(self, name):
                return True

            def call(self, connector, tool, arguments):
                outer.cloud_calls.append((connector, tool))
                return {"success": True, "server": "Cloud Brain (Gemini)",
                        "tool": "chat", "message": "CLOUD ANSWER",
                        "data": {"provider": "gemini", "model": DEFAULT_MODEL,
                                 "text": "CLOUD ANSWER"}}

        self.agent._get_connector_registry = lambda: CountingRegistry()
        self._cred = patch(
            "connectors.credentials.get_credential",
            return_value="test-key-123")
        self._cred.start()
        self._net = patch.object(
            self.agent, "_check_internet_available", return_value=True)
        self._net.start()

    def tearDown(self):
        self._cred.stop()
        self._net.stop()
        super().tearDown()

    def test_planning_price_lookup_goes_to_search_not_cloud(self):
        with patch.object(self.agent, "_handle_grounded_research_query",
                          return_value="GROUNDED SEARCH ANSWER") as mock_research:
            reply = self.agent.process_query(
                "what is the price of a flight to Tokyo for my trip")
        self.assertTrue(mock_research.called)
        self.assertIn("GROUNDED SEARCH ANSWER", reply)
        self.assertEqual(self.cloud_calls, [])


if __name__ == "__main__":
    unittest.main()
