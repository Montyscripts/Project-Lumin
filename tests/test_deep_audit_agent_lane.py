"""
Regression pins for the Dec 27, 2026 deep-audit fix round — Crew 1 lane
(core/agent.py, core/router.py, core/speech_stream.py,
core/runtime_context.py).

Every test here pins one audit finding so a fresh re-audit (or a future
refactor) cannot silently reintroduce it:

  C2  upload hijack of generic questions      C8  offline egress gates
  C3  time-in-place                           C11 practice/dry-run gates
  C4  guard-regeneration attribution          Consolidation (one parsing door)
  C5  speech buffering until guards clear     Router reason/note alignment
  C6  speech note rescue + spaceless flush    Weather family fixes
  C7  ReAct fallback disclosure               Search/math/currency classifiers
"""

import io
import os
import re
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from core.agent import LuminAgent
from core.router import IntentRouter
from core.runtime_context import RuntimeContextManager
from core.speech_stream import SentenceSplitter, clean_for_speech
from core.upload_pipeline import UploadPipeline
from tools.registry import PRACTICE_MODE_MESSAGE


def _make_claim_pdf_bytes() -> bytes:
    """A well-formed one-page PDF carrying the claim sentence, produced
    by a real PDF writer at test time.

    The previous fixture was a hand-written byte string with no valid
    xref table; lenient readers recovered it while strict ones (the
    pypdf/PyMuPDF builds on CI runners) reported 0 pages, so the
    report-shape assertions depended on which libraries happened to
    be installed. A writer-produced file parses identically
    everywhere. Falls back through the writers in dependency order,
    and finally to the legacy bytes for library-free environments,
    where the pipeline's stream-regex fallback reads them.
    """
    text = "Main Claim: AI models require 16GB RAM for optimal performance."
    try:
        import pymupdf
        doc = pymupdf.open()
        page = doc.new_page(width=612, height=792)
        page.insert_text((72, 720), text, fontsize=12)
        data = doc.tobytes()
        doc.close()
        return data
    except Exception:
        pass
    try:
        import io as _io

        from pypdf import PdfWriter
        from pypdf.generic import (DecodedStreamObject, DictionaryObject,
                                   NameObject)
        writer = PdfWriter()
        page = writer.add_blank_page(width=612, height=792)
        content = DecodedStreamObject()
        content.set_data(
            f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(content)
        font = DictionaryObject()
        font.update({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        fonts = DictionaryObject()
        fonts[NameObject("/F1")] = font
        resources = DictionaryObject()
        resources[NameObject("/Font")] = fonts
        page[NameObject("/Resources")] = resources
        buf = _io.BytesIO()
        writer.write(buf)
        return buf.getvalue()
    except Exception:
        pass
    return (
        b"%PDF-1.4\n1 0 obj\n<< /Length 55 >>\nstream\nBT\n/F1 12 Tf\n"
        b"(Main Claim: AI models require 16GB RAM for optimal performance.) Tj\n"
        b"ET\nendstream\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF")


class AgentLaneBase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.uploads_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.uploads_dir, exist_ok=True)
        self._patches = [
            patch.object(LuminAgent, "_init_mcp_server", return_value=None),
            patch.object(LuminAgent, "_ensure_starter_model", return_value=None),
            patch.object(
                LuminAgent, "_fetch_local_models",
                return_value=["dolphin3:latest", "llama3.1:8b", "llama3.2:3b"],
            ),
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        self.agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json")
        )
        self.agent.upload_pipeline = UploadPipeline(workspace_dir=self.uploads_dir)
        self.agent.tool_registry.upload_pipeline = self.agent.upload_pipeline
        self.agent.local_models = ["dolphin3:latest", "llama3.1:8b", "llama3.2:3b"]
        if getattr(self.agent, "resource_governor", None) is not None:
            self.agent.resource_governor.filter_allowed_models = (
                lambda models: list(models)
            )
        self.agent.play_speech_response = MagicMock()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _capture(self, fn, *args, **kwargs):
        old = sys.stdout
        sys.stdout = buf = io.StringIO()
        try:
            result = fn(*args, **kwargs)
        finally:
            sys.stdout = old
        return result, buf.getvalue()


class TestUploadHijackClassifier(AgentLaneBase):
    """C2: a past upload must not hijack generic questions into
    document_analysis; only document-referencing questions route there."""

    def test_generic_who_question_not_document_analysis(self):
        path = os.path.join(self.temp_dir, "notes.txt")
        with open(path, "w") as f:
            f.write("some earlier upload content")
        self.agent.upload_pipeline.process_file(path, original_name="notes.txt")
        task = self.agent._classify_query_task(
            "who wrote the declaration of independence?")
        self.assertNotEqual(task, "document_analysis")

    def test_how_many_generic_question_not_document_analysis(self):
        path = os.path.join(self.temp_dir, "data.txt")
        with open(path, "w") as f:
            f.write("alpha beta gamma")
        self.agent.upload_pipeline.process_file(path, original_name="data.txt")
        task = self.agent._classify_query_task(
            "how many people live in denver?")
        self.assertNotEqual(task, "document_analysis")

    def test_document_referencing_question_still_routes(self):
        self.assertTrue(
            self.agent._query_references_uploaded_file(
                "how many pages does the uploaded document have?"))
        self.assertFalse(
            self.agent._query_references_uploaded_file(
                "who is the mayor of denver?"))


class TestTimeInPlace(AgentLaneBase):
    """C3: 'what time is it in London?' answers with LONDON's time,
    from the geocoder's timezone — never the user's local time."""

    def _geo(self, tool, args):
        if tool == "geocode_place":
            return {"success": True, "data": {
                "place": "London", "latitude": 51.5, "longitude": -0.12,
                "timezone": "Europe/London"}}
        return {"success": False}

    def test_time_in_london_uses_london_timezone(self):
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=self._geo):
            ans = self.agent._time_in_place_answer(
                "what time is it in London?")
        self.assertIsNotNone(ans)
        self.assertIn("London", ans)
        self.assertRegex(ans, r"\d{1,2}:\d{2}")

    def test_time_in_place_offline_is_honest(self):
        self.agent.offline_mode = True
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=self._geo):
            ans = self.agent._time_in_place_answer(
                "what time is it in London?")
        self.assertIn("Offline", ans)

    def test_time_extract_rejects_dayparts(self):
        self.assertFalse(self.agent._extract_time_place(
            "what time is it in the morning?"))


class TestGuardAttribution(AgentLaneBase):
    """C4: a guard regeneration names the model that ACTUALLY wrote
    the final answer, with the standard heads-up note."""

    def test_adopt_regenerated_answer_notes_and_reattributes(self):
        self.agent.active_model = "llama3.2:3b"
        self.agent._routing_note = ""
        self.agent._last_regen_model = "llama3.1:8b"
        adopted = self.agent._adopt_regenerated_answer("llama3.2:3b")
        self.assertEqual(adopted, "llama3.1:8b")
        self.assertEqual(self.agent.active_model, "llama3.1:8b")
        self.assertIn("llama3.1:8b", self.agent._routing_note)
        self.assertIn("quality check", self.agent._routing_note)

    def test_adopt_same_model_no_note(self):
        self.agent.active_model = "llama3.1:8b"
        self.agent._routing_note = ""
        self.agent._last_regen_model = "llama3.1:8b"
        adopted = self.agent._adopt_regenerated_answer("llama3.1:8b")
        self.assertEqual(adopted, "llama3.1:8b")
        self.assertEqual(self.agent._routing_note, "")

    def test_adoption_announces_adopted_model_to_the_pill(self):
        """Re-audit #2, C4 third act: the web per-message pill learns
        who answered ONLY from the router's stdout print and from
        agent_thinking statuses. Adoption on a model change must emit
        BOTH, naming the adopted model — otherwise the pill keeps
        naming the discarded draft's model."""
        self.agent.active_model = "llama3.2:3b"
        self.agent._routing_note = ""
        self.agent._last_regen_model = "llama3.1:8b"
        adopted, out = self._capture(
            self.agent._adopt_regenerated_answer, "llama3.2:3b")
        self.assertEqual(adopted, "llama3.1:8b")
        self.assertIn(
            ">>> [LLM ROUTER]: Selected model 'llama3.1:8b'", out)
        self.assertIn("[PROGRESS]", out)
        self.assertIn('"type": "agent_thinking"', out)
        self.assertIn('"model": "llama3.1:8b"', out)

    def test_adoption_same_model_emits_no_announcement(self):
        """A same-model regeneration must NOT re-announce: the pill
        already names that model, and a fresh 'Selected model' line
        would falsely imply a swap."""
        self.agent.active_model = "llama3.1:8b"
        self.agent._routing_note = ""
        self.agent._last_regen_model = "llama3.1:8b"
        adopted, out = self._capture(
            self.agent._adopt_regenerated_answer, "llama3.1:8b")
        self.assertEqual(adopted, "llama3.1:8b")
        self.assertNotIn("Selected model", out)
        self.assertNotIn("[PROGRESS]", out)

    def test_guard_regen_announces_adopted_model_end_to_end(self):
        """The re-audit's exact scenario, through the guard itself: a
        lane answer regenerated on a different model comes back with
        the pill announcement for the model that wrote it."""
        self.agent.active_model = "llama3.2:3b"
        self.agent._routing_note = ""

        def fake_regen(query, model):
            self.agent._last_regen_model = "llama3.1:8b"
            return "The capital of France is Paris."

        dump = (
            "CONVERSATION SUMMARY UPDATE\n\n"
            "Current State: The user asked about capitals.\n\n"
            "Open Questions: None remaining at this time.\n\n"
            "Next Steps: Continue helping with the original request."
        )
        with patch.object(
            self.agent, "_regenerate_after_meta_summary_general",
            side_effect=fake_regen,
        ):
            text, out = self._capture(
                self.agent._guard_summary_dump,
                dump, "what is the capital of France", "llama3.2:3b")
        self.assertEqual(text, "The capital of France is Paris.")
        self.assertIn(
            ">>> [LLM ROUTER]: Selected model 'llama3.1:8b'", out)

    def test_current_model_tracks_active_model(self):
        self.agent.active_model = "llama3.1:8b"
        self.assertEqual(self.agent.current_model, "llama3.1:8b")
        self.agent.current_model = "dolphin3:latest"
        self.assertEqual(self.agent.active_model, "dolphin3:latest")


class TestSpeechBuffering(AgentLaneBase):
    """C5: live speech is buffered until the guards clear — a
    summary-dump draft is never spoken; a clean answer is."""

    META_DUMP = (
        "CONVERSATION SUMMARY UPDATE\n\n"
        "Current State: The user asked about their files and uploads.\n\n"
        "Open Questions: None remaining at this time.\n\n"
        "Next Steps: Continue helping with the original request."
    )

    def _stream(self, text):
        self.agent.ollama_client.generate_stream = MagicMock(
            return_value=iter([text]))
        return self._capture(
            self.agent._generate_with_speech_stream,
            "prompt", "system", "llama3.2:3b")

    def test_meta_summary_stream_speaks_nothing(self):
        full, out = self._stream(self.META_DUMP)
        self.assertNotIn("[SPEECH]", out)
        self.assertFalse(getattr(self.agent, "_turn_speech_streamed", False))

    def test_plain_stream_speaks_after_guard_pass(self):
        full, out = self._stream(
            "The sky is blue today. Water is wet. Birds can fly.")
        self.assertIn("[SPEECH]", out)
        self.assertTrue(self.agent._turn_speech_streamed)


class TestSpeechTextHelpers(unittest.TestCase):
    """C6 + LOW: italic heads-up notes are rescued for speech (words
    kept, asterisks dropped); action asides still strip; a spaceless
    over-long sentence flushes at the length cap."""

    def test_heads_up_note_words_survive(self):
        spoken = clean_for_speech(
            "Done. *Heads-up: the file was moved to your desktop.*")
        self.assertIn("the file was moved", spoken)
        self.assertNotIn("*", spoken)

    def test_action_aside_still_stripped(self):
        self.assertEqual(
            clean_for_speech("Sure thing, *smiling* today."),
            "Sure thing, today.")

    def test_spaceless_sentence_flushes_at_cap(self):
        splitter = SentenceSplitter()
        out = splitter.feed("a" * 600)
        self.assertTrue(out, "spaceless 600-char token never flushed")


class TestRouterDisclosure(AgentLaneBase):
    """High (models): every signals-router fallback reason must pass
    the agent's disclosure gate so the note fires — no silent swaps."""

    def _note_for(self, signals, installed):
        router = IntentRouter()
        chosen, reason = router.select_model_with_reason(signals, installed)
        self.agent._routing_note = ""
        self.agent._note_router_fallback(reason, chosen)
        return chosen, reason, self.agent._routing_note

    def test_missing_preferred_fallback_notes(self):
        chosen, reason, note = self._note_for(
            {}, ["llama3.2:3b"])
        self.assertIn("missing", reason)
        self.assertIn("isn't installed", note)

    def test_resident_fallback_notes(self):
        chosen, reason, note = self._note_for(
            {"prefer_resident": True, "loaded_models": ["llama3.2:3b"]},
            ["dolphin3:latest", "llama3.2:3b"])
        self.assertIn("not resident", reason)
        self.assertIn("wasn't loaded", note)

    def test_default_baseline_fallback_notes(self):
        chosen, reason, note = self._note_for(
            {}, ["someothermodel:x", "llama3.2:3b"])
        # step 2 matches llama3.2:3b as a lesser candidate OR step 4
        # falls back to the default baseline — either way a note fires.
        self.assertTrue(note)

    def test_react_style_error_fallback_notes(self):
        """C7: the ReAct loop's error fallback uses the same gate."""
        self.agent._routing_note = ""
        self.agent._note_router_fallback(
            "model llama3.1:8b error → fallback llama3.2:3b",
            "llama3.2:3b")
        self.assertIn("hit an error", self.agent._routing_note)


class TestOfflineGates(AgentLaneBase):
    """C8 + Highs: with Offline Mode on there is no egress from the
    agent's own paths — no probe, no pull, no Edge-TTS."""

    def setUp(self):
        super().setUp()
        self.agent.offline_mode = True

    def test_connectivity_probe_suppressed(self):
        self.assertFalse(self.agent._check_internet_available())

    def test_background_pull_refused(self):
        res = self.agent._pull_model_background("llama3.1:8b")
        self.assertIn("didn't download", str(res))

    def test_edge_tts_refused(self):
        out_path = os.path.join(self.temp_dir, "tts.mp3")
        self.assertFalse(self.agent._generate_edge_tts_audio(
            "hello", "en-US-AriaNeural", out_path))
        self.assertFalse(os.path.exists(out_path))

    def test_direct_search_command_refused(self):
        self.agent.tool_registry.execute_tool = MagicMock(
            side_effect=AssertionError("network tool called while offline"))
        ans = self.agent._execute_single_intent("search for cats")
        self.assertIn("Offline Mode is on", ans)

    def test_starter_pull_message_offline_only_when_on(self):
        msg = self.agent._starter_pull_failure_message("unreachable")
        self.assertIn("Offline Mode is on", msg)


class TestStarterPullMessage(AgentLaneBase):
    """Cross-crew (Crew 4): the first-run pull failure names the REAL
    cause — Ollama unreachable is not 'Offline mode active'."""

    def test_unreachable_names_ollama(self):
        msg = self.agent._starter_pull_failure_message("unreachable")
        self.assertIn("Ollama isn't running", msg)
        self.assertNotIn("Offline Mode is on", msg)

    def test_pull_failure_names_download(self):
        msg = self.agent._starter_pull_failure_message("pull_failed")
        self.assertIn("download didn't finish", msg)
        self.assertNotIn("Offline Mode is on", msg)


class TestPracticeMode(AgentLaneBase):
    """C11: the dryrun key is READ on the agent's own execution paths
    and refuses with the registry's shared message, touching nothing."""

    def setUp(self):
        super().setUp()
        self.agent.config["dryrun"] = True

    def test_practice_mode_detected(self):
        self.assertTrue(self.agent._practice_mode_enabled())

    def test_refusal_uses_shared_message(self):
        self.assertTrue(
            self.agent._practice_mode_refusal("do that").startswith(
                PRACTICE_MODE_MESSAGE))

    def test_mass_delete_refused(self):
        ans = self.agent._execute_single_intent("delete everything in downloads")
        self.assertIn(PRACTICE_MODE_MESSAGE, ans)

    def test_file_create_refused(self):
        ans = self.agent._execute_single_intent(
            "create a file called practice_pin.txt")
        self.assertIn(PRACTICE_MODE_MESSAGE, ans)

    def test_close_application_refused(self):
        ans = self.agent._execute_single_intent("close chrome")
        self.assertIn(PRACTICE_MODE_MESSAGE, ans)


class TestWeatherFamily(AgentLaneBase):
    """High/Medium weather: word orders, lowercase places, trailing
    filler, multi-place, follow-ups, past-weather honesty, default
    disclosure, no spelling blame."""

    GEO = {"success": True, "data": {
        "latitude": 33.4, "longitude": -112.0, "place": "Phoenix",
        "timezone": "America/Phoenix"}}
    CUR = {"success": True, "data": {"current": {
        "temperature_2m": 95, "apparent_temperature": 97,
        "weather_code": 0, "wind_speed_10m": 5,
        "relative_humidity_2m": 10}}, "message": "ok"}

    def _tool(self, calls):
        def fake(tool, args):
            calls.append((tool, dict(args)))
            if tool == "geocode_place":
                place = args.get("place", "")
                return {"success": True, "data": {
                    "latitude": 33.4, "longitude": -112.0,
                    "place": place.title(), "timezone": "America/Phoenix"}}
            if tool == "get_forecast":
                return {"success": True, "message": "Forecast: sunny spells."}
            return self.CUR
        return fake

    def test_word_orders_are_weather_queries(self):
        for q in ("denver weather", "forecast for denver",
                  "temperature in denver", "weather in denver"):
            self.assertTrue(self.agent._is_weather_query(q), q)

    def test_lowercase_place_extracted(self):
        self.assertEqual(
            self.agent._extract_weather_place("how hot is it in phoenix"),
            "phoenix")

    def test_trailing_please_trimmed_before_geocode(self):
        calls = []
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=self._tool(calls)), \
             patch.object(self.agent, "_check_internet_available",
                          return_value=True):
            self.agent._handle_weather_query("weather in denver please")
        geo_places = [a.get("place") for t, a in calls if t == "geocode_place"]
        self.assertTrue(geo_places)
        self.assertNotIn("please", geo_places[0])

    def test_multi_place_split(self):
        calls = []
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=self._tool(calls)), \
             patch.object(self.agent, "_check_internet_available",
                          return_value=True):
            ans = self.agent._handle_weather_query(
                "weather in denver and dallas")
        geo_places = [a.get("place") for t, a in calls if t == "geocode_place"]
        self.assertEqual(len(geo_places), 2)
        self.assertIn("Denver", ans)
        self.assertIn("Dallas", ans)

    def test_followup_uses_last_place_with_disclosure(self):
        calls = []
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=self._tool(calls)), \
             patch.object(self.agent, "_check_internet_available",
                          return_value=True):
            self.agent._handle_weather_query("weather in phoenix")
            ans = self.agent._handle_weather_query("and tomorrow?")
        self.assertIn("Still Phoenix", ans)

    def test_past_weather_honest(self):
        ans = self.agent._handle_weather_query(
            "was it raining yesterday in denver?")
        self.assertIn("past", ans.lower())

    def test_default_place_disclosed(self):
        calls = []
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=self._tool(calls)), \
             patch.object(self.agent, "_check_internet_available",
                          return_value=True), \
             patch.object(self.agent, "_default_weather_place",
                          return_value="Denver"):
            ans = self.agent._handle_weather_query("what's the weather?")
        self.assertIn("location in your profile", ans)

    def test_unknown_place_error_never_blames_spelling(self):
        def fail_geo(tool, args):
            return {"success": False, "message": "not found"}
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=fail_geo), \
             patch.object(self.agent, "_check_internet_available",
                          return_value=True):
            ans = self.agent._handle_weather_query("weather in zzzville")
        self.assertNotIn("spell", ans.lower())
        self.assertIn("didn't guess", ans)


class TestSearchClassifiers(AgentLaneBase):
    """High/Medium search routing: did/is questions, bare lookups,
    LIVE_INFO date awareness, explain-veto narrowing, flight intent,
    coding 'from' trap, relevance single-block rule, meta-summary
    tightening, identity detector."""

    def test_did_question_searches(self):
        self.assertTrue(self.agent._needs_factual_search(
            "did the chiefs win the game?", "other"))

    def test_is_question_searches(self):
        self.assertTrue(self.agent._needs_factual_search(
            "is the eiffel tower in paris?", "other"))

    def test_year_1066_is_history_not_live(self):
        self.assertFalse(self.agent._has_live_info_signal(
            "what happened in 1066?"))

    def test_present_marker_is_live(self):
        self.assertTrue(self.agent._has_live_info_signal(
            "what is happening in ukraine right now?"))

    def test_bare_lookups_are_lookups(self):
        self.assertTrue(self.agent._is_info_lookup("mayor of denver", "other"))
        self.assertTrue(self.agent._is_info_lookup("define serendipity", "other"))

    def test_explain_veto_narrowed(self):
        # A lookup that merely ends in "explain?" stays a lookup…
        self.assertTrue(self.agent._is_info_lookup(
            "what is the capital of france, explain?", "other"))
        # …while a real explain request is not one.
        self.assertFalse(self.agent._is_info_lookup(
            "explain how photosynthesis works in detail", "other"))

    def test_flight_intent_requires_signals(self):
        f = self.agent._is_flight_search_intent
        self.assertFalse(f("flight attendant salary"))
        self.assertFalse(f("the flight of the bumblebee"))
        self.assertTrue(f("cheap flights from denver to dallas"))
        self.assertTrue(f("book a flight to denver"))

    def test_from_import_is_coding_but_from_phrase_is_not(self):
        self.assertEqual(
            self.agent._classify_query_task(
                "fix this: from os import path, it throws an error"),
            "coding")

    def test_relevance_needs_single_covering_block(self):
        scattered = (
            "• Flight attendant stories from the road\n\n"
            "• Tokyo drift racing scenes and car culture")
        self.assertFalse(self.agent._search_results_relevant(
            scattered, "flights to tokyo price"))
        focused = "• Cheap flights to Tokyo with prices and schedules listed"
        self.assertTrue(self.agent._search_results_relevant(
            focused, "flights to tokyo price"))

    def test_meta_summary_prose_not_flagged(self):
        prose = ("The current state of the project is good, and the "
                 "open questions we discussed are mostly settled now.")
        self.assertFalse(self.agent._looks_like_meta_summary(prose))

    def test_meta_summary_header_dump_flagged(self):
        dump = ("CONVERSATION SUMMARY UPDATE\n\n"
                "Current State: everything is fine.\n\n"
                "Open Questions: none.")
        self.assertTrue(self.agent._looks_like_meta_summary(dump))

    def test_identity_detector_extended(self):
        self.assertTrue(self.agent._is_identity_question("who made you?"))
        self.assertTrue(self.agent._is_identity_question("are you human?"))
        self.assertFalse(self.agent._is_identity_question(
            "who made the first computer?"))


class TestMathAndCurrency(AgentLaneBase):
    """High: arithmetic is really computed; currency fetches a live
    rate with a source or says plainly it can't — never invents."""

    def test_arithmetic_computed(self):
        ans = self.agent._handle_math_query("what is 23 * 7")
        self.assertIn("161", ans)

    def test_percent_of_computed(self):
        ans = self.agent._handle_math_query("calculate 15% of 200")
        self.assertIn("30", ans)

    def test_wordy_non_math_returns_none(self):
        self.assertIsNone(self.agent._handle_math_query(
            "calculate the price of 3 notebooks at 2 dollars each"))

    def test_currency_offline_never_invents(self):
        self.agent.offline_mode = True
        ans = self.agent._try_currency_conversion("convert 100 usd to eur")
        self.assertIn("won't invent", ans)

    def test_currency_live_rate_with_source(self):
        res = SimpleNamespace(
            status="success",
            succeeded=("Retrieved results\n"
                       "• 1 USD = 0.92 EUR today\n"
                       "**Source**: https://www.xe.com/currencyconverter"),
            output="")
        self.agent.tool_registry.execute_tool = MagicMock(return_value=res)
        ans = self.agent._try_currency_conversion("convert 100 usd to eur")
        self.assertIn("92", ans)
        self.assertIn("xe.com", ans)


class TestSearchExtraction(AgentLaneBase):
    """High: command-shaped searches keep the user's actual subject."""

    def test_compound_commands(self):
        e = self.agent._extract_search_query
        self.assertEqual(
            e("search the web and find out how tall the Eiffel Tower is"),
            "how tall the Eiffel Tower is")
        self.assertEqual(
            e("look up and print the answer for the capital of France"),
            "capital of France")
        self.assertEqual(e("find and list the results for best tacos"),
                         "best tacos")
        self.assertEqual(e("search for cats and dogs"), "cats and dogs")
        self.assertEqual(e("search for X and display the results"), "X")


class TestConsolidation(AgentLaneBase):
    """High #19: the upload pipeline is the single parsing door; the
    agent's private parser copies are gone; PDF reports keep their
    established shape, formatted from pipeline output."""

    TEXT_PDF = _make_claim_pdf_bytes()

    def test_private_parser_copies_deleted(self):
        for name in ("_analyze_docx", "_analyze_xlsx", "_analyze_pptx",
                     "_analyze_archive", "_analyze_multimedia_or_binary",
                     "_analyze_text_or_code", "_extract_code_structure",
                     "_extract_pdf_native_text", "_fallback_binary_analysis",
                     "_get_recommendations_for_file"):
            self.assertFalse(hasattr(self.agent, name), name)

    def test_pdf_report_shape_from_pipeline(self):
        path = os.path.join(self.temp_dir, "claim.pdf")
        with open(path, "wb") as f:
            f.write(self.TEXT_PDF)
        out = self.agent._analyze_pdf(path, max_pages=5)
        self.assertIn("PDF Analysis", out)
        self.assertIn("Main Claims & Key Findings", out)
        self.assertIn("16GB RAM", out)

    def test_analyze_file_impl_delegates_for_text(self):
        path = os.path.join(self.temp_dir, "note.txt")
        with open(path, "w") as f:
            f.write("PIPELINE_DOOR_MARKER content here")
        out, _ = self._capture(self.agent._analyze_file_impl, path)
        self.assertIn("PIPELINE_DOOR_MARKER", str(out))

    def test_analyze_file_impl_not_found_kept(self):
        out = self.agent._analyze_file_impl(
            os.path.join(self.temp_dir, "nope.pdf"))
        self.assertIn("File not found", out)

    def test_governor_wired_to_tool_door(self):
        """Crew 2 cross-item: production wiring, not just tests."""
        self.assertIs(self.agent.tool_registry.resource_governor,
                      self.agent.resource_governor)
        fresh = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "m2.json"))
        self.assertIs(fresh.upload_pipeline.resource_governor,
                      fresh.resource_governor)


class TestFreshInstallName(AgentLaneBase):
    """Medium: with no name in the profile, 'what's my name?' gets an
    honest don't-know — never an invented name."""

    def test_unstated_name_clause_bans_invention(self):
        # The Dec 18 fallthrough contract keeps "what's my name?" on
        # the model lane; the audit's no-invention rule travels with
        # the turn as a directive clause.
        with patch.object(self.agent, "_user_identity_facts",
                          return_value=("", "")):
            clause = self.agent._personal_name_unknown_clause()
        self.assertIn("never", clause)
        self.assertIn("don't know it yet", clause)
        with patch.object(self.agent, "_user_identity_facts",
                          return_value=("Jordan", "Denver")):
            self.assertEqual(self.agent._personal_name_unknown_clause(), "")

    def test_runtime_context_carries_user_name(self):
        fake_agent = SimpleNamespace(
            _user_identity_facts=lambda: ("Jordan", "Denver"),
            profile_service=None)
        mgr = RuntimeContextManager(agent=fake_agent)
        self.assertEqual(mgr.get_user_name(), "Jordan")
        self.assertIn("User Name: Jordan", mgr.get_user_session_info())
        ctx = mgr.build_context_dict()
        self.assertEqual(ctx.get("user_name"), "Jordan")

    def test_runtime_context_no_name_stays_empty(self):
        fake_agent = SimpleNamespace(
            _user_identity_facts=lambda: ("", ""),
            profile_service=None)
        mgr = RuntimeContextManager(agent=fake_agent)
        self.assertEqual(mgr.get_user_name(), "")


class TestMcpNotForceEnabled(AgentLaneBase):
    """Medium: mentioning an API key must not silently enable MCP."""

    def test_api_key_mention_leaves_mcp_setting_alone(self):
        self.agent.enable_mcp = False
        self.agent._execute_single_intent(
            "note that my api key is set for elevenlabs")
        self.assertFalse(getattr(self.agent, "enable_mcp", False))


if __name__ == "__main__":
    unittest.main()
