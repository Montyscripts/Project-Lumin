"""
Regression tests for the Dec 16, 2026 accuracy-test failure:

"What's the capital of Australia?" — the search provider returned a
page of Reddit r/UPS package-tracking threads (completely off-topic),
web_search reported it as a success, and the grounded research
pipeline — which had no relevance check — forced the model to refuse
a question it plainly knows. The answer is Canberra.

Pins:
1. Junk results -> ONE retry with a bare key-terms query -> if the
   retry is junk too, the model's own knowledge answers, with NO
   fabricated citations and the junk nowhere in the reply.
2. A retry that returns relevant results recovers the grounded path
   (synthesis with sources cited, exactly as before).
3. An obscure question with junk results and no model knowledge stays
   honest: no invented answer, no junk links.
4. A normal grounded question is unchanged: one search, sources cited.
5. Tool layer: Bing junk falls through to DuckDuckGo; junk from every
   provider is a failed search, never a "success".
"""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from core.agent import LuminAgent
from tools.registry import ToolRegistry, ToolResult


def _junk_text(label):
    """A 'successful' search result page that is entirely about UPS
    package tracking — the shape of what Bing served for the Australia
    question. Shares no content word with any test query below."""
    return (
        f"Retrieved 3 search snippet(s) for '{label}':\n\n"
        "• **Title**: how to see whether a signature is required\n"
        "  **Source**: https://www.reddit.com/r/UPS/comments/10wvz1n/signature_required/\n"
        "  **Snippet**: my package has been sitting at the facility for days and the tracking page has not moved at all\n\n"
        "• **Title**: tracking only shows label is created but it was shipped\n"
        "  **Source**: https://www.reddit.com/r/UPS/comments/zek3lr/label_created/\n"
        "  **Snippet**: the label was created a week ago and tracking never updates, is my parcel lost in the depot\n\n"
        "• **Title**: stuck on label created since may 29th\n"
        "  **Source**: https://www.reddit.com/r/UPS/comments/h094c8/stuck_label/\n"
        "  **Snippet**: out for delivery then back to the depot again, signature required at the door every time"
    )


CANBERRA_RESULTS = (
    "Retrieved 2 search snippet(s) for 'capital australia':\n\n"
    "• **Title**: Canberra - Wikipedia\n"
    "  **Source**: https://en.wikipedia.org/wiki/Canberra\n"
    "  **Snippet**: Canberra is the capital city of Australia and the largest inland city in the country.\n\n"
    "• **Title**: What Is The Capital Of Australia? - WorldAtlas\n"
    "  **Source**: https://www.worldatlas.com/articles/what-is-the-capital-of-australia.html\n"
    "  **Snippet**: Canberra is the capital of the Federation of Australia and has been in place since 1913."
)

BEATLES_RESULTS = (
    "Retrieved 1 search snippet(s) for 'Who wrote the song Something by the Beatles':\n\n"
    "• **Title**: Something (Beatles song) - Wikipedia\n"
    "  **Source**: https://en.wikipedia.org/wiki/Something_(Beatles_song)\n"
    "  **Snippet**: Something is a song by the English rock band the Beatles, written by George Harrison and released in 1969."
)


class _AgentCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.agent.local_models = [
            "llama3.1:8b", "llama3.2:3b", "dolphin3", "qwen2.5-coder:7b"]

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _search_mock(self, first_text, retry_text=None):
        """execute_tool stand-in: first call returns first_text, later
        calls return retry_text (or first_text again). Returns
        (side_effect, calls) where calls records the queries used."""
        calls = []

        def _exec(tool, query, *args, **kwargs):
            calls.append(query)
            text = first_text if len(calls) == 1 else (
                retry_text if retry_text is not None else first_text)
            return ToolResult(status="success", tool="web_search",
                              succeeded=text)

        return _exec, calls


class TestRelevanceGate(_AgentCase):
    def test_australia_junk_falls_back_to_knowledge(self):
        _exec, calls = self._search_mock(
            _junk_text("What's the capital of Australia?"))
        with patch.object(self.agent.tool_registry, "execute_tool",
                          side_effect=_exec), \
             patch.object(self.agent, "_cloud_brain_wanted",
                          return_value=False), \
             patch.object(self.agent.ollama_client, "generate_content",
                          return_value="The capital of Australia is Canberra."):
            res = self.agent._handle_grounded_research_query(
                "What's the capital of Australia?", "llama3.2:3b")
        # One original search + exactly one key-terms retry.
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1], "capital australia")
        # The model answered the question it knows...
        self.assertIn("Canberra", res)
        self.assertNotIn("don't know", res.lower())
        # ...with no fabricated citations and no junk anywhere.
        self.assertNotIn("http", res)
        self.assertNotIn("reddit.com", res)
        self.assertNotIn("UPS", res)
        # ...labelled honestly as the model's own knowledge.
        self.assertIn("own knowledge", res)

    def test_retry_with_relevant_results_recovers_grounding(self):
        _exec, calls = self._search_mock(
            _junk_text("What's the capital of Australia?"),
            retry_text=CANBERRA_RESULTS)
        with patch.object(self.agent.tool_registry, "execute_tool",
                          side_effect=_exec), \
             patch.object(self.agent, "_cloud_brain_wanted",
                          return_value=False), \
             patch.object(self.agent.ollama_client, "generate_content",
                          return_value=(
                              "The capital of Australia is Canberra. "
                              "Source: https://en.wikipedia.org/wiki/Canberra")):
            res = self.agent._handle_grounded_research_query(
                "What's the capital of Australia?", "llama3.2:3b")
        self.assertEqual(len(calls), 2)
        self.assertIn("Canberra", res)
        # Grounded path: the real source is cited, and the answer is
        # NOT labelled as unverified own-knowledge.
        self.assertIn("https://en.wikipedia.org/wiki/Canberra", res)
        self.assertNotIn("own knowledge", res)
        self.assertNotIn("reddit.com", res)

    def test_obscure_question_with_junk_stays_honest(self):
        _exec, calls = self._search_mock(
            _junk_text("population village Nether Wallop"))
        with patch.object(self.agent.tool_registry, "execute_tool",
                          side_effect=_exec), \
             patch.object(self.agent, "_cloud_brain_wanted",
                          return_value=False), \
             patch.object(self.agent.ollama_client, "generate_content",
                          return_value=""):
            res = self.agent._handle_grounded_research_query(
                "What is the population of the village of Nether Wallop?",
                "llama3.2:3b")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1], "population village nether wallop")
        # Honest refusal — no invented population figure, no junk links.
        self.assertIn("don't know", res.lower())
        self.assertNotIn("reddit.com", res)
        self.assertNotIn("UPS", res)

    def test_normal_grounded_question_unchanged(self):
        _exec, calls = self._search_mock(BEATLES_RESULTS)
        with patch.object(self.agent.tool_registry, "execute_tool",
                          side_effect=_exec), \
             patch.object(self.agent, "_cloud_brain_wanted",
                          return_value=False), \
             patch.object(self.agent.ollama_client, "generate_content",
                          return_value=(
                              "The song 'Something' by the Beatles was written "
                              "by George Harrison. "
                              "[Wikipedia](https://en.wikipedia.org/wiki/Something_(Beatles_song))")):
            res = self.agent._handle_grounded_research_query(
                "Who wrote the song 'Something' by the Beatles?",
                "llama3.2:3b")
        # Relevant on the first try: exactly one search, no retry, and
        # the grounded synthesis (with its source) is returned as before.
        self.assertEqual(len(calls), 1)
        self.assertIn("George Harrison", res)
        self.assertIn("https://en.wikipedia.org/wiki/Something_(Beatles_song)", res)


# ---------------------------------------------------------------------------
# Dec 27, 2026: the gate must judge COVERAGE, not any single shared word.
# On the owner's machine, "What's the price of a flight to Tokyo?" was
# answered from Price Chopper supermarkets, Price Industries and a
# dictionary entry for "price" — every block shared the generic word
# "price", none mentioned flights or Tokyo, and the old any-one-word
# gate waved the page through, so the key-terms retry never fired.
# ---------------------------------------------------------------------------

PRICE_JUNK = (
    "Retrieved 4 search snippet(s) for 'price of a flight to Tokyo':\n\n"
    "• **Title**: Price Chopper Supermarkets - Weekly Flyer\n"
    "  **Source**: https://www.pricechopper.com/flyer\n"
    "  **Snippet**: Price Chopper supermarkets weekly deals and digital coupons for your local store.\n\n"
    "• **Title**: Price Industries - Air Distribution Products\n"
    "  **Source**: https://www.priceindustries.com/\n"
    "  **Snippet**: Price Industries is a leader in air distribution products and critical environments.\n\n"
    "• **Title**: price - Definition from Merriam-Webster\n"
    "  **Source**: https://www.merriam-webster.com/dictionary/price\n"
    "  **Snippet**: the price of something is the amount of money given or asked in exchange for it."
)

FLIGHT_RESULTS_TOKYO = (
    "Retrieved 2 search snippet(s) for 'flight tokyo price':\n\n"
    "• **Title**: Cheap Flights to Tokyo - Google Flights\n"
    "  **Source**: https://www.google.com/travel/flights\n"
    "  **Snippet**: Find cheap flights to Tokyo. Typical round-trip airfare starts around $650 depending on dates.\n\n"
    "• **Title**: Tokyo Flight Deals - Skyscanner\n"
    "  **Source**: https://www.skyscanner.com/\n"
    "  **Snippet**: Compare airfare to Tokyo from hundreds of airlines and book the cheapest flight."
)


class TestRelevanceCoverage(_AgentCase):
    def test_price_junk_is_irrelevant_for_tokyo_flight_question(self):
        # Direct gate pin: a page covering only the generic word
        # "price" (1 of the query's 3 content words) is off-topic.
        self.assertFalse(self.agent._search_results_relevant(
            PRICE_JUNK, "What's the price of a flight to Tokyo?"))

    def test_tokyo_price_junk_triggers_key_terms_retry(self):
        _exec, calls = self._search_mock(
            PRICE_JUNK, retry_text=FLIGHT_RESULTS_TOKYO)
        with patch.object(self.agent.tool_registry, "execute_tool",
                          side_effect=_exec), \
             patch.object(self.agent, "_cloud_brain_wanted",
                          return_value=False), \
             patch.object(self.agent.ollama_client, "generate_content",
                          return_value=(
                              "Flights to Tokyo start around $650. "
                              "Source: https://www.google.com/travel/flights")):
            res = self.agent._handle_grounded_research_query(
                "What's the price of a flight to Tokyo?", "llama3.2:3b")
        # Verbatim question first, bare key-terms retry second — with
        # the generic fact-word "price" demoted to the end, where it
        # can't poison the engine's matching.
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1], "flight tokyo price")
        # Grounded in the retry's results; the junk is nowhere.
        self.assertIn("google.com/travel/flights", res)
        self.assertNotIn("Price Chopper", res)
        self.assertNotIn("own knowledge", res)

    def test_good_pages_still_pass_the_gate(self):
        cases = [
            (CANBERRA_RESULTS, "What's the capital of Australia?"),
            (FLIGHT_RESULTS_TOKYO, "What's the price of a flight to Tokyo?"),
        ]
        for text, q in cases:
            self.assertTrue(
                self.agent._search_results_relevant(text, q), q)

    def test_key_terms_have_no_question_scaffolding(self):
        # The retry query is key terms only — no "how much" scaffolding
        # ("much" is a stopword now, like "how"), and a generic
        # fact-word never leads it.
        self.assertEqual(
            self.agent._search_key_terms(
                "What's the price of a flight to Tokyo?"),
            "flight tokyo price")
        self.assertEqual(
            self.agent._search_key_terms(
                "How much does a hotel in Paris cost?"),
            "hotel paris cost")
        self.assertEqual(
            self.agent._search_key_terms(
                "How much is a train ticket to Chicago?"),
            "train ticket chicago")
        self.assertEqual(
            self.agent._search_key_terms(
                "What is the population of Japan?"),
            "population japan")


# ---------------------------------------------------------------------------
# Tool layer: provider junk must not surface as a successful search.
# ---------------------------------------------------------------------------
class _FakeResponse:
    def __init__(self, text):
        self._text = text

    def read(self):
        return self._text.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


BING_JUNK_HTML = """
<html><body><ul>
<li class="b_algo"><h2><a href="https://www.reddit.com/r/UPS/comments/zek3lr/tracking/">tracking only shows label is created</a></h2>
<p>my package tracking has not moved in days, label created only, help</p></li>
<li class="b_algo"><h2><a href="https://www.reddit.com/r/UPS/comments/h094c8/stuck/">stuck on label created since may 29th</a></h2>
<p>delivery vehicle out for delivery, signature required at the door</p></li>
</ul></body></html>
"""

BING_GOOD_HTML = """
<html><body><ul>
<li class="b_algo"><h2><a href="https://en.wikipedia.org/wiki/Canberra">Canberra - Wikipedia</a></h2>
<p>Canberra is the capital city of Australia and the largest inland city.</p></li>
</ul></body></html>
"""

DDG_GOOD_HTML = """
<html><body>
<a class="result__snippet" href="#">Canberra is the capital city of Australia, located in the Australian Capital Territory.</a>
</body></html>
"""

DDG_JUNK_HTML = """
<html><body>
<a class="result__snippet" href="#">Track your parcel with a tracking number to see the delivery status.</a>
</body></html>
"""


class TestWebSearchProviderRelevance(unittest.TestCase):
    def setUp(self):
        self.registry = ToolRegistry()

    def _dispatch(self, bing_html, ddg_html, calls):
        def _open(req, timeout=8):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            calls.append(url)
            if "bing.com" in url:
                return _FakeResponse(bing_html)
            if "duckduckgo.com" in url:
                return _FakeResponse(ddg_html)
            raise AssertionError(f"unexpected fetch: {url}")
        return _open

    def test_bing_junk_falls_through_to_duckduckgo(self):
        calls = []
        with patch("urllib.request.urlopen",
                   side_effect=self._dispatch(BING_JUNK_HTML, DDG_GOOD_HTML, calls)):
            result = self.registry.web_search("What's the capital of Australia?")
        self.assertEqual(result.status, "success")
        self.assertIn("Canberra", result.succeeded)
        self.assertNotIn("UPS", result.succeeded)
        self.assertEqual(len(calls), 2)

    def test_junk_from_all_providers_is_a_failed_search(self):
        calls = []
        with patch("urllib.request.urlopen",
                   side_effect=self._dispatch(BING_JUNK_HTML, DDG_JUNK_HTML, calls)):
            result = self.registry.web_search("What's the capital of Australia?")
        self.assertEqual(result.status, "failed")

    def test_relevant_bing_results_never_hit_duckduckgo(self):
        calls = []
        with patch("urllib.request.urlopen",
                   side_effect=self._dispatch(BING_GOOD_HTML, DDG_GOOD_HTML, calls)):
            result = self.registry.web_search("What's the capital of Australia?")
        self.assertEqual(result.status, "success")
        self.assertIn("Canberra", result.succeeded)
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
