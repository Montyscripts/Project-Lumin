"""Tests for the Dec 15, 2026 weather fix round.

The user asked "What's the weather like in Denver, CO right now?" and "Open
up Denver's weather." Both went to generic web_search, which matched on the
question words ("what's", "open") and returned WhatsApp pages instead of
weather. The agent honestly said it didn't know — but the user got no
weather at all.

These tests pin the fix:
* weather questions route to the Open-Meteo weather connector (with place
  geocoding), never to generic web_search;
* the answer contains real structured weather data (temperature,
  feels-like, conditions, wind, humidity);
* the web_search query cleaner + relevance filter stop the WhatsApp-style
  mismatches for any question that still reaches web_search;
* offline, the honest-offline rule applies (no invented forecast).

No real network is used anywhere in this file (urlopen is mocked).
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from connectors.weather import WeatherConnector
from core.agent import Agent
from core.profile import ProfileService
from tools.registry import clean_search_query, filter_search_results


class _FakeResponse:
    """Minimal urlopen stand-in: a context manager returning canned bytes."""

    def __init__(self, payload):
        if isinstance(payload, (dict, list)):
            payload = json.dumps(payload).encode("utf-8")
        elif isinstance(payload, str):
            payload = payload.encode("utf-8")
        self._payload = payload

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _weather_urlopen(request, timeout=10):
    """Fake Open-Meteo geocoding + forecast endpoints."""
    url = request.full_url if hasattr(request, "full_url") else str(request)
    if "geocoding-api.open-meteo.com" in url:
        return _FakeResponse({"results": [{
            "name": "Denver", "admin1": "Colorado",
            "country": "United States",
            "latitude": 39.74, "longitude": -104.99,
        }]})
    if "api.open-meteo.com" in url and "daily=" in url:
        return _FakeResponse({"daily": {
            "time": ["2026-12-15", "2026-12-16", "2026-12-17"],
            "temperature_2m_max": [55.0, 58.0, 52.0],
            "temperature_2m_min": [34.0, 36.0, 30.0],
            "weather_code": [0, 2, 61],
        }})
    if "api.open-meteo.com" in url:
        return _FakeResponse({"current": {
            # NOTE: the real key is `apparent_temperature` (no `_2m`).
            # The old mock used `apparent_temperature_2m`, which is not a
            # valid Open-Meteo `current` variable — the live API rejects
            # the request with HTTP 400 (Dec 16, 2026).
            "temperature_2m": 72.5, "apparent_temperature": 70.1,
            "relative_humidity_2m": 40, "wind_speed_10m": 8.0,
            "weather_code": 0,
        }})
    raise AssertionError(f"unexpected URL in test: {url}")


# --------------------------------------------------------------------------
# web_search query cleaning + relevance filter
# --------------------------------------------------------------------------
class TestCleanSearchQuery(unittest.TestCase):
    def test_weather_question_becomes_keyword_query(self):
        self.assertEqual(
            clean_search_query("What's the weather like in Denver, CO right now?"),
            "weather in Denver, CO",
        )
        self.assertEqual(
            clean_search_query("Open up Denver's weather."),
            "Denver weather",
        )

    def test_other_questions_keep_their_content_words(self):
        self.assertEqual(
            clean_search_query("What is the capital of France?"),
            "capital of France",
        )
        self.assertEqual(
            clean_search_query("who won the World Series"),
            "who won the World Series",
        )

    def test_cleaning_never_empties_a_query(self):
        self.assertTrue(clean_search_query("What's up?"))


class TestFilterSearchResults(unittest.TestCase):
    WHATSAPP = ("• **Title**: WhatsApp Web\n  **Source**: https://web.whatsapp.com/\n"
                "  **Snippet**: Log in to WhatsApp Web for simple messaging.")
    WEATHER = ("• **Title**: Weather Forecast and Conditions for Denver\n"
               "  **Source**: https://weather.com/us/colorado/city/denver/today\n"
               "  **Snippet**: Today's Denver weather forecast, conditions and radar.")

    def test_unrelated_results_are_dropped(self):
        kept = filter_search_results(
            [self.WHATSAPP, self.WEATHER], "weather in Denver, CO")
        self.assertEqual(kept, [self.WEATHER])

    def test_filter_never_empties_a_working_search(self):
        # If nothing matches, the unfiltered list comes back — filtering
        # must never turn a search with results into an empty one.
        kept = filter_search_results([self.WHATSAPP], "weather in Denver, CO")
        self.assertEqual(kept, [self.WHATSAPP])


class TestWebSearchRelevance(unittest.TestCase):
    """End to end through web_search with a mocked Bing page: the WhatsApp
    blocks that used to win must not survive."""

    BING_HTML = """
    <html><body><ul>
    <li class="b_algo"><h2><a href="https://web.whatsapp.com/">WhatsApp Web</a></h2>
    <p>Log in to WhatsApp Web for simple, reliable and private messaging.</p></li>
    <li class="b_algo"><h2><a href="https://weather.com/us/colorado/city/denver/today">Weather Forecast and Conditions for Denver</a></h2>
    <p>Today's and tonight's Denver, Colorado weather forecast, weather conditions and Doppler radar.</p></li>
    </ul></body></html>
    """

    def test_weather_question_returns_weather_not_whatsapp(self):
        from tools.registry import ToolRegistry
        registry = ToolRegistry(base_dir=PROJECT_ROOT)
        with patch("urllib.request.urlopen",
                   return_value=_FakeResponse(self.BING_HTML)):
            result = registry.web_search(
                "What's the weather like in Denver, CO right now?")
        self.assertEqual(result.status, "success")
        self.assertIn("Denver", result.succeeded)
        self.assertNotIn("WhatsApp", result.succeeded)


# --------------------------------------------------------------------------
# Weather connector: geocoding + feels-like
# --------------------------------------------------------------------------
class TestWeatherConnectorGeocode(unittest.TestCase):
    def setUp(self):
        self.conn = WeatherConnector(PROJECT_ROOT)

    def test_geocode_place_returns_coordinates(self):
        with patch("urllib.request.urlopen", side_effect=_weather_urlopen):
            res = self.conn.call_tool("geocode_place", {"place": "Denver, CO"})
        self.assertTrue(res.get("success"))
        self.assertEqual(res["data"]["latitude"], 39.74)
        self.assertEqual(res["data"]["longitude"], -104.99)
        self.assertIn("Denver", res["data"]["place"])

    def test_geocode_unknown_place_is_an_error(self):
        def _no_results(request, timeout=10):
            return _FakeResponse({"results": []})
        with patch("urllib.request.urlopen", side_effect=_no_results):
            res = self.conn.call_tool("geocode_place", {"place": "Nowhereville"})
        self.assertTrue(res.get("error"))

    def test_current_weather_includes_feels_like(self):
        with patch("urllib.request.urlopen", side_effect=_weather_urlopen):
            res = self.conn.call_tool(
                "get_current_weather",
                {"latitude": 39.74, "longitude": -104.99, "place": "Denver"})
        self.assertTrue(res.get("success"))
        self.assertIn("72.5", res["message"])
        self.assertIn("70.1", res["message"])  # feels-like
        self.assertEqual(res["data"]["current"]["apparent_temperature"], 70.1)


# --------------------------------------------------------------------------
# Agent routing: weather questions hit the connector, not web_search
# --------------------------------------------------------------------------
class TestWeatherRouting(unittest.TestCase):
    def setUp(self):
        # Tmp memory file: a bare Agent() writes turns into the repo's
        # real agent_memory.json, polluting the working copy.
        self.temp_dir = tempfile.mkdtemp()
        self.agent = Agent(memory_file=os.path.join(self.temp_dir, "agent_memory.json"))

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _assert_no_web_search(self):
        """Patch the tool registry so ANY web_search call fails the test."""
        return patch.object(
            self.agent.tool_registry, "execute_tool",
            side_effect=AssertionError("web_search must not be called for weather"))

    def test_denver_weather_question_uses_connector(self):
        with patch("urllib.request.urlopen", side_effect=_weather_urlopen):
            with self._assert_no_web_search():
                out = self.agent.process_query(
                    "What's the weather like in Denver, CO right now?")
        self.assertIn("72.5", out)
        self.assertIn("70.1", out)  # feels-like
        self.assertIn("clear sky", out.lower())
        self.assertIn("Denver", out)
        self.assertNotIn("WhatsApp", out)
        self.assertNotIn("don't know", out.lower())

    def test_open_up_denvers_weather_uses_connector(self):
        with patch("urllib.request.urlopen", side_effect=_weather_urlopen):
            with self._assert_no_web_search():
                out = self.agent.process_query("Open up Denver's weather.")
        self.assertIn("72.5", out)
        self.assertIn("Denver", out)

    def test_weather_without_a_place_defaults_to_profile_location(self):
        # The default place comes from the user's profile (USER.md) —
        # never from a built-in hometown. This fixture profile states
        # Denver, Colorado, so a place-less question lands there.
        ctx_dir = os.path.join(self.temp_dir, "lumin_context")
        os.makedirs(ctx_dir, exist_ok=True)
        with open(os.path.join(ctx_dir, "USER.md"), "w",
                  encoding="utf-8") as f:
            f.write("# USER.md\n\n## Identity\n"
                    "- **Name**: Alex Rivera, 34, Denver, Colorado\n")
        self.agent.profile_service = ProfileService(
            lambda: ctx_dir, name_provider=lambda: "LUMIN")
        with patch("urllib.request.urlopen", side_effect=_weather_urlopen):
            with self._assert_no_web_search():
                out = self.agent.process_query("What's the weather like right now?")
        self.assertIn("72.5", out)
        self.assertIn("Denver", out)

    def test_weather_without_a_place_or_profile_location_asks(self):
        # No place named and no location in the profile (the shipped
        # template states none): LUMIN asks where the user means
        # instead of guessing a hometown.
        with self._assert_no_web_search():
            out = self.agent.process_query("What's the weather like right now?")
        self.assertIn("Which place", out)

    def test_forecast_question_returns_forecast(self):
        with patch("urllib.request.urlopen", side_effect=_weather_urlopen):
            with self._assert_no_web_search():
                out = self.agent.process_query(
                    "What's the weather forecast for Denver tomorrow?")
        self.assertIn("forecast", out.lower())
        self.assertIn("2026-12-16", out)
        self.assertIn("58", out)

    def test_grounded_research_handler_routes_weather_too(self):
        # Defense in depth: any caller of the research handler gets the
        # connector path, not a web search.
        with patch("urllib.request.urlopen", side_effect=_weather_urlopen):
            with self._assert_no_web_search():
                out = self.agent._handle_grounded_research_query(
                    "What's the weather like in Denver, CO right now?",
                    "llama3.2:3b")
        self.assertIn("72.5", out)

    def test_offline_weather_is_honest_not_invented(self):
        with patch("urllib.request.urlopen", side_effect=Exception("no route")):
            with patch.object(self.agent, "_check_internet_available",
                             return_value=False):
                out = self.agent.process_query(
                    "What's the weather like in Denver, CO right now?")
        self.assertIn("offline", out.lower())
        self.assertNotIn("72.5", out)
        self.assertNotIn("°F,", out)  # no invented temperature

    def test_detection(self):
        self.assertTrue(self.agent._is_weather_query(
            "What's the weather like in Denver, CO right now?"))
        self.assertTrue(self.agent._is_weather_query("Open up Denver's weather."))
        self.assertTrue(self.agent._is_weather_query("Is it raining in Denver?"))
        self.assertTrue(self.agent._is_weather_query(
            "What's the temperature outside today?"))
        # Statements and hardware temperatures are not weather questions.
        self.assertFalse(self.agent._is_weather_query(
            "the weather is nice today"))
        self.assertFalse(self.agent._is_weather_query(
            "what's my CPU temperature"))
        self.assertFalse(self.agent._is_weather_query("how was your day"))

    def test_place_extraction(self):
        self.assertEqual(
            self.agent._extract_weather_place(
                "What's the weather like in Denver, CO right now?"),
            "Denver, CO")
        self.assertEqual(
            self.agent._extract_weather_place("Open up Denver's weather."),
            "Denver")
        self.assertEqual(
            self.agent._extract_weather_place("What's the weather like?"),
            "")


# --------------------------------------------------------------------------
# Dec 27, 2026 live failure: "what is todays weather like in tulsa"
# --------------------------------------------------------------------------
def _tulsa_urlopen(request, timeout=10):
    """Fake Open-Meteo endpoints that geocode Tulsa, Oklahoma."""
    url = request.full_url if hasattr(request, "full_url") else str(request)
    if "geocoding-api.open-meteo.com" in url:
        if "tulsa" not in url.lower():
            return _FakeResponse({"results": []})
        return _FakeResponse({"results": [{
            "name": "Tulsa", "admin1": "Oklahoma",
            "country": "United States",
            "latitude": 36.15, "longitude": -95.99,
        }]})
    if "api.open-meteo.com" in url:
        return _FakeResponse({"current": {
            "temperature_2m": 61.5, "apparent_temperature": 57.3,
            "relative_humidity_2m": 55, "wind_speed_10m": 11.0,
            "weather_code": 2,
        }})
    raise AssertionError(f"unexpected URL in test: {url}")


class TestWeatherRoutingDec27Tulsa(unittest.TestCase):
    """The owner asked "what is todays weather like in tulsa" on the
    v1.2.0 build and got "Which place do you mean?" — about a city he
    had just named. Detection actually fired, but extraction missed:
    "like" sits between "weather" and "in", breaking the
    "weather in/for/at" pattern, and the capitalized-name fallback
    cannot see an all-lowercase city. The bare form "weather in
    tulsa" failed the other way — extraction worked, but detection
    required question framing, so the turn fell to web_search."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.agent = Agent(memory_file=os.path.join(self.temp_dir, "agent_memory.json"))

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _assert_no_web_search(self):
        return patch.object(
            self.agent.tool_registry, "execute_tool",
            side_effect=AssertionError("web_search must not be called for weather"))

    def _assert_tulsa_weather(self, query):
        with patch("urllib.request.urlopen", side_effect=_tulsa_urlopen):
            with self._assert_no_web_search():
                out = self.agent.process_query(query)
        self.assertIn("61.5", out)
        self.assertIn("57.3", out)  # feels-like
        self.assertIn("Tulsa", out)
        # The handler must never ask "which place" when a place was
        # named in the question — that WAS the live failure.
        self.assertNotIn("Which place", out)

    def test_exact_live_phrasing_uses_connector(self):
        self._assert_tulsa_weather("what is todays weather like in tulsa")

    def test_weather_like_in_variants_use_connector(self):
        self._assert_tulsa_weather("what's the weather like in tulsa")
        self._assert_tulsa_weather("how's the weather in tulsa today")
        self._assert_tulsa_weather("what is the weather like in tulsa today")

    def test_bare_form_uses_connector_not_web_search(self):
        self._assert_tulsa_weather("weather in tulsa")

    def test_detection_pins(self):
        for q in (
            "what is todays weather like in tulsa",
            "what's the weather like in tulsa",
            "how's the weather in tulsa today",
            "weather in tulsa",
            "weather in tulsa today",
            "weather in tulsa?",
            "what is the weather like in tulsa today",
        ):
            self.assertTrue(self.agent._is_weather_query(q), q)
        # Metaphors and statements are NOT weather questions.
        for q in (
            "what's the weather like in the markets today",
            "we need to weather the storm",
            "weather the storm",
            "the weather in tulsa is nice today",
        ):
            self.assertFalse(self.agent._is_weather_query(q), q)
        # A real place that merely contains the guard's noun survives.
        self.assertTrue(self.agent._is_weather_query(
            "what's the weather like in the market square today"))

    def test_place_extraction_pins(self):
        for q in (
            "what is todays weather like in tulsa",
            "what's the weather like in tulsa",
            "what is the weather like in tulsa today",
            "weather in tulsa",
        ):
            self.assertEqual(self.agent._extract_weather_place(q), "tulsa", q)
        # The pre-existing capitalized forms still extract identically.
        self.assertEqual(
            self.agent._extract_weather_place(
                "What's the weather like in Denver, CO right now?"),
            "Denver, CO")


# --------------------------------------------------------------------------
# Dec 27, 2026 live failure #2: "what is the weather like In Cairo, Egypt"
# --------------------------------------------------------------------------
def _cairo_urlopen(request, timeout=10):
    """Fake Open-Meteo endpoints mirroring the real geocoder's shapes:
    Cairo resolves with a distinct admin1; a bare "Egypt" resolves to
    the country-level point whose name IS its country."""
    url = request.full_url if hasattr(request, "full_url") else str(request)
    if "geocoding-api.open-meteo.com" in url:
        low = url.lower()
        if "cairo" in low:
            return _FakeResponse({"results": [{
                "name": "Cairo", "admin1": "Cairo Governorate",
                "country": "Egypt",
                "latitude": 30.06, "longitude": 31.25,
            }]})
        if "egypt" in low:
            return _FakeResponse({"results": [{
                "name": "Egypt", "country": "Egypt",
                "latitude": 27.0, "longitude": 30.0,
            }]})
        return _FakeResponse({"results": []})
    if "api.open-meteo.com" in url:
        return _FakeResponse({"current": {
            "temperature_2m": 80.6, "apparent_temperature": 79.0,
            "relative_humidity_2m": 35, "wind_speed_10m": 7.5,
            "weather_code": 0,
        }})
    raise AssertionError(f"unexpected URL in test: {url}")


class TestWeatherPlaceCaseMatrixDec27(unittest.TestCase):
    """The owner asked "what is the weather like In Cairo, Egypt" on
    the shipped build and got "Which place do you mean?" — about a
    city he had just named. Two cracks in _extract_weather_place:
    (1) the comma-capable fallback pattern required a lowercase
    preposition, so autocorrect's capital "In" defeated it, and the
    main pattern's capture class excluded the comma; (2) an
    all-lowercase "cairo, egypt" matched neither pattern — the main
    one choked on the comma, the fallback demanded a Capitalized
    name. Extraction now accepts "City", "City, State" and "City,
    Country" in any case mix."""

    # (query, expected extraction) — the full live matrix.
    MATRIX = (
        ("what is the weather like In Cairo, Egypt", "Cairo, Egypt"),
        ("what is the weather like in Cairo, Egypt", "Cairo, Egypt"),
        ("what is the weather like in cairo, egypt", "cairo, egypt"),
        ("what is todays weather like in tulsa", "tulsa"),
        ("what is the weather like in Tulsa, Oklahoma", "Tulsa, Oklahoma"),
        ("what is the weather like in Paris, France", "Paris, France"),
        ("weather in Cairo", "Cairo"),
        ("what is the weather like in Egypt", "Egypt"),
    )

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.agent = Agent(memory_file=os.path.join(self.temp_dir, "agent_memory.json"))

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_detection_matrix(self):
        for q, _place in self.MATRIX:
            self.assertTrue(self.agent._is_weather_query(q), q)

    def test_extraction_matrix(self):
        for q, place in self.MATRIX:
            self.assertEqual(self.agent._extract_weather_place(q), place, q)

    def test_exact_live_phrasing_returns_cairo_weather(self):
        with patch("urllib.request.urlopen", side_effect=_cairo_urlopen):
            with patch.object(
                    self.agent.tool_registry, "execute_tool",
                    side_effect=AssertionError(
                        "web_search must not be called for weather")):
                out = self.agent.process_query(
                    "what is the weather like In Cairo, Egypt")
        self.assertIn("80.6", out)
        self.assertIn("Cairo", out)
        # The live failure: never ask "which place" about a named city.
        self.assertNotIn("Which place", out)

    def test_country_query_never_doubles_the_name(self):
        # The geocoder's country-level result repeats the place as its
        # own country; the answer must read "in Egypt", never
        # "in Egypt, Egypt".
        with patch("urllib.request.urlopen", side_effect=_cairo_urlopen):
            with patch.object(
                    self.agent.tool_registry, "execute_tool",
                    side_effect=AssertionError(
                        "web_search must not be called for weather")):
                out = self.agent.process_query(
                    "what is the weather like in Egypt")
        self.assertIn("Right now in Egypt it's", out)
        self.assertNotIn("Egypt, Egypt", out)
        self.assertIn("80.6", out)

    def test_geocode_display_dedupes_repeated_parts(self):
        # A result whose region repeats the city name must display
        # each distinct part once.
        def _dupe_urlopen(request, timeout=10):
            return _FakeResponse({"results": [{
                "name": "Cairo", "admin1": "Cairo", "country": "Egypt",
                "latitude": 30.06, "longitude": 31.25,
            }]})
        connector = WeatherConnector(self.temp_dir)
        with patch("urllib.request.urlopen", side_effect=_dupe_urlopen):
            res = connector.call_tool("geocode_place", {"place": "Cairo"})
        self.assertTrue(res.get("success"))
        self.assertEqual(res["data"]["place"], "Cairo, Egypt")


# --------------------------------------------------------------------------
# Regression: the request itself must be valid (Dec 16, 2026 live 400)
# --------------------------------------------------------------------------
class TestWeatherRequestIsValid(unittest.TestCase):
    """The Dec 15 round verified the weather path with mocks, but the mocks
    never validated the request — the connector asked Open-Meteo for
    `apparent_temperature_2m`, which is not a valid `current` variable,
    and the live API rejected the whole request with HTTP 400. These tests
    pin the actual request URL, so a bad variable name can never slip
    through mocks again."""

    # Valid `current` variables per the Open-Meteo forecast API docs.
    VALID_CURRENT_VARS = {
        "temperature_2m", "relative_humidity_2m", "apparent_temperature",
        "is_day", "precipitation", "rain", "showers", "snowfall",
        "weather_code", "cloud_cover", "pressure_msl", "surface_pressure",
        "wind_speed_10m", "wind_direction_10m", "wind_gusts_10m",
    }

    def test_current_weather_requests_only_valid_current_variables(self):
        import urllib.parse
        captured = {}

        def _capture(request, timeout=10):
            url = request.full_url if hasattr(request, "full_url") else str(request)
            if "api.open-meteo.com" in url:
                captured["url"] = url
            return _weather_urlopen(request, timeout)

        conn = WeatherConnector(PROJECT_ROOT)
        with patch("urllib.request.urlopen", side_effect=_capture):
            res = conn.call_tool(
                "get_current_weather",
                {"latitude": 39.74, "longitude": -104.99, "place": "Denver"})
        self.assertTrue(res.get("success"))
        query = urllib.parse.parse_qs(
            urllib.parse.urlparse(captured["url"]).query)
        requested = query["current"][0].split(",")
        for var in requested:
            self.assertIn(
                var, self.VALID_CURRENT_VARS,
                f"Open-Meteo rejects unknown current variable {var!r} "
                f"with HTTP 400 (full request: {captured['url']})")
        # The feels-like variable must be requested under its real name.
        self.assertIn("apparent_temperature", requested)
        self.assertNotIn("apparent_temperature_2m", requested)

    def test_live_shape_matches_real_open_meteo_response(self):
        """The connector must read the feels-like value under the key the
        real API returns (`apparent_temperature`), not the invented one."""
        import urllib.parse
        captured = {}

        def _capture(request, timeout=10):
            url = request.full_url if hasattr(request, "full_url") else str(request)
            if "api.open-meteo.com" in url:
                captured["url"] = url
            # Return a payload shaped exactly like the real API returns
            # for the fixed request (verified live Dec 16, 2026).
            return _FakeResponse({"current": {
                "temperature_2m": 41.6, "apparent_temperature": 32.6,
                "relative_humidity_2m": 46, "wind_speed_10m": 9.3,
                "weather_code": 0,
            }})

        conn = WeatherConnector(PROJECT_ROOT)
        with patch("urllib.request.urlopen", side_effect=_capture):
            res = conn.call_tool(
                "get_current_weather",
                {"latitude": 39.74, "longitude": -104.99, "place": "Denver"})
        self.assertTrue(res.get("success"))
        self.assertIn("41.6", res["message"])
        self.assertIn("32.6", res["message"])  # feels-like from the real key


if __name__ == "__main__":
    unittest.main()
