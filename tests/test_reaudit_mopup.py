"""
Regression pins for the Dec 27, 2026 verification re-audit MOP-UP round.

The re-audit returned NOT CLEAN: the first fix round had patched one
door of several twin-door bugs. Every test here pins one mop-up item
at the SHARED layer it was fixed at, so a targeted re-audit (or a
future refactor) cannot silently reopen it:

  C2   fallback lane upload gate        R-N1 weather ask-don't-substitute
  C4   guard adoption at the choke pt   R-N2 weather place expiry
  C9   tool-layer offline gate          R6   tip + solve-for-x calculator
  R9   search synthesis guard wrap      R7   search extraction root fix
  M11  402/403 note honesty             M-N1 hybrid baseline fallback note
  R-N3 guard fail-closed                F5   failure frames are not "seen"
  F7   PDF formatter never decorates    F8   binary chunk guard
  F-N1 audio heading only on success    M9/M10 shared vision matcher
  S-N1 practice gate extensions         V3   speech failure surfaced
  Lows paren rescue / writing TypeError fence
"""

import io
import os
import re
import shutil
import struct
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from core.agent import LuminAgent
from core.speech_stream import rescue_speech_notes
from core.upload_pipeline import UploadPipeline, UploadMetadata
from core.writing import WritingGenerator
from tools.mcp_client import MCPClientManager
from tools.registry import (
    OFFLINE_MODE_MESSAGE,
    PRACTICE_MODE_MESSAGE,
    ToolRegistry,
    pick_vision_model,
)


class AgentBase(unittest.TestCase):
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
        self.agent.play_speech_response = MagicMock()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _add_upload(self, name="notes.txt", content="Some uploaded text."):
        meta = UploadMetadata(
            upload_id="up1", original_name=name, safe_name=name,
            file_path=os.path.join(self.uploads_dir, name), file_size=42,
            mime_type="text/plain", file_type="text",
            upload_time="2026-12-27", file_hash="abc123",
            parsed_content=content,
        )
        self.agent.upload_pipeline.metadata_store[meta.file_path] = meta
        return meta


# ---------------------------------------------------------------------------
# C2 — the fallback lane must not hijack generic questions either
# ---------------------------------------------------------------------------
class TestFallbackLaneUploadGate(AgentBase):
    def test_who_question_with_upload_is_not_a_document_summary(self):
        self._add_upload()
        with patch.object(
            self.agent, "_generate_deterministic_summary",
            return_value="HIJACKED-SUMMARY",
        ) as spy, patch("os.listdir", return_value=[]):
            out = self.agent._handle_general_action_fallback(
                "who is the mayor of denver")
        self.assertNotEqual(out, "HIJACKED-SUMMARY")
        spy.assert_not_called()

    def test_how_many_question_with_upload_is_not_a_document_summary(self):
        self._add_upload()
        with patch.object(
            self.agent, "_generate_deterministic_summary",
            return_value="HIJACKED-SUMMARY",
        ) as spy, patch("os.listdir", return_value=[]):
            self.agent._handle_general_action_fallback(
                "how many people live in denver")
        spy.assert_not_called()

    def test_real_document_request_still_summarizes(self):
        self._add_upload()
        with patch.object(
            self.agent, "_generate_deterministic_summary",
            return_value="DOC-SUMMARY",
        ) as spy, patch("os.listdir", return_value=[]):
            out = self.agent._handle_general_action_fallback(
                "summarize the uploaded document")
        self.assertEqual(out, "DOC-SUMMARY")
        spy.assert_called()


# ---------------------------------------------------------------------------
# R7 — search extraction root fix
# ---------------------------------------------------------------------------
class TestSearchExtractionRoots(AgentBase):
    def test_can_you_tell_me_yields_the_topic_not_the_frame(self):
        self.assertEqual(
            self.agent._extract_search_query(
                "can you tell me who the mayor of denver is"),
            "who the mayor of denver is",
        )

    def test_search_and_tell_me_yields_the_topic(self):
        self.assertEqual(
            self.agent._extract_search_query(
                "search and tell me who the mayor of denver is"),
            "who the mayor of denver is",
        )

    def test_could_you_show_me(self):
        self.assertEqual(
            self.agent._extract_search_query(
                "could you show me pictures of red pandas"),
            "pictures of red pandas",
        )


# ---------------------------------------------------------------------------
# R6 — calculator extensions
# ---------------------------------------------------------------------------
class TestCalculatorExtensions(AgentBase):
    def test_tip_percent_on_amount(self):
        out = self.agent._handle_math_query("what is a 20% tip on $50")
        self.assertIn("$10", out)
        self.assertIn("$60", out)

    def test_tip_amount_at_percent(self):
        out = self.agent._handle_math_query("tip on $80 at 15%")
        self.assertIn("$12", out)

    def test_solve_for_x(self):
        self.assertEqual(
            self.agent._handle_math_query("solve for x: 2x + 3 = 7"),
            "x = **2**",
        )

    def test_solve_plain_equation(self):
        self.assertEqual(
            self.agent._handle_math_query("3x - 5 = 10"),
            "x = **5**",
        )

    def test_wordy_non_math_still_none(self):
        self.assertIsNone(self.agent._handle_math_query(
            "calculate the price of 3 notebooks at 2 dollars each"))


# ---------------------------------------------------------------------------
# Weather: R2 / R3 / R-N1 / R-N2
# ---------------------------------------------------------------------------
class TestWeatherMopup(AgentBase):
    def test_weather_tomorrow_in_place_detected(self):
        self.assertTrue(self.agent._is_weather_query("weather tomorrow in denver"))
        self.assertEqual(
            self.agent._extract_weather_place("weather tomorrow in denver"),
            "denver",
        )

    def test_hows_without_apostrophe_detected(self):
        self.assertTrue(self.agent._is_weather_query("hows the weather in denver"))

    def test_trailing_time_phrases_do_not_glue_onto_places(self):
        self.assertEqual(
            self.agent._extract_weather_place("weather in denver this weekend"),
            "denver",
        )
        self.assertEqual(
            self.agent._extract_weather_place("weather in denver on saturday"),
            "denver",
        )

    def test_weekend_and_weekday_are_forecast_queries(self):
        self.assertTrue(self.agent._is_forecast_query("weather in denver this weekend"))
        self.assertTrue(self.agent._is_forecast_query("weather in denver on saturday"))
        self.assertTrue(self.agent._is_forecast_query("weather in denver next week"))

    def test_place_first_order_extracts(self):
        self.assertEqual(self.agent._extract_weather_place("denver weather"), "denver")
        self.assertEqual(
            self.agent._extract_weather_place("denver forecast for tomorrow"),
            "denver",
        )

    def test_named_place_detection(self):
        self.assertTrue(
            self.agent._query_names_weather_place("weather in denver this weekend"))
        self.assertFalse(self.agent._query_names_weather_place("what's the weather?"))
        self.assertFalse(
            self.agent._query_names_weather_place("how hot is it in the morning"))

    def test_unextractable_named_place_asks_never_substitutes(self):
        # Extraction fails but the question names a place: the
        # handler must ASK — never answer for the profile default.
        with patch.object(self.agent, "_extract_weather_place", return_value=""), \
             patch.object(self.agent, "_default_weather_place", return_value="Denver"), \
             patch.object(self.agent, "_handle_weather_query_for_place",
                          return_value="WRONG-CITY-ANSWER") as spy:
            out = self.agent._handle_weather_query("weather in denver this weekend")
        spy.assert_not_called()
        self.assertIn("couldn't make out which place", out)

    def test_remembered_place_expires(self):
        self.agent._last_weather_place = "Phoenix"
        self.agent._last_weather_place_at = time.monotonic() - 100000
        self.assertEqual(self.agent._remembered_weather_place(), "")
        self.agent._last_weather_place = "Phoenix"
        self.agent._last_weather_place_at = time.monotonic()
        self.assertEqual(self.agent._remembered_weather_place(), "Phoenix")


# ---------------------------------------------------------------------------
# C4 + R-N3 — guard adoption and fail-closed behavior at the choke point
# ---------------------------------------------------------------------------
class TestGuardChokePoint(AgentBase):
    DUMP = (
        "CONVERSATION SUMMARY UPDATE\n\n"
        "Current State: The user asked about the weather.\n\n"
        "Open Questions: None remaining at this time.\n\n"
        "Next Steps: Continue helping with the original request."
    )

    def test_guard_adopts_regenerated_model(self):
        self.agent.active_model = "llama3.2:3b"

        def fake_regen(query, model):
            self.agent._last_regen_model = "llama3.1:8b"
            return "The capital of France is Paris."

        with patch.object(
            self.agent, "_regenerate_after_meta_summary_general",
            side_effect=fake_regen,
        ):
            out = self.agent._guard_summary_dump(
                self.DUMP, "what is the capital of France", "llama3.2:3b")
        self.assertEqual(out, "The capital of France is Paris.")
        self.assertEqual(self.agent.active_model, "llama3.1:8b")
        self.assertIn("llama3.1:8b", self.agent._routing_note or "")
        self.assertIsNone(self.agent._last_regen_model)

    def test_guard_fail_closed_never_returns_the_dump(self):
        with patch.object(
            self.agent, "_regenerate_after_meta_summary_general",
            return_value=self.DUMP,
        ):
            out = self.agent._guard_summary_dump(
                self.DUMP, "what is the capital of France", "llama3.2:3b")
        self.assertNotEqual(out, self.DUMP)
        self.assertEqual(out, self.agent._SUMMARY_GUARD_FAILURE_LINE)
        self.assertIsNone(self.agent._last_regen_model)

    def test_guard_fail_closed_on_empty_regen(self):
        with patch.object(
            self.agent, "_regenerate_after_meta_summary_general",
            return_value="",
        ):
            out = self.agent._guard_summary_dump(
                self.DUMP, "what is the capital of France", "llama3.2:3b")
        self.assertEqual(out, self.agent._SUMMARY_GUARD_FAILURE_LINE)


# ---------------------------------------------------------------------------
# M11 — the agent note must not contradict the connector on 402/403
# ---------------------------------------------------------------------------
class TestCloudFailureNotes(AgentBase):
    def test_402_note_passes_connector_truth_no_key_advice(self):
        note = self.agent._cloud_brain_failed_note(
            "DeepSeek is out of balance/credit (HTTP 402 Payment "
            "Required). Add funds to your DeepSeek account to use it.",
            "deepseek",
        )
        self.assertIn("out of balance", note)
        self.assertNotIn("Check the key", note)

    def test_403_note_passes_connector_truth_no_key_advice(self):
        note = self.agent._cloud_brain_failed_note(
            "Gemini refused the request as forbidden (HTTP 403). The "
            "key was accepted but doesn't have permission for that.",
            "gemini",
        )
        self.assertIn("forbidden", note)
        self.assertNotIn("Check the key", note)


# ---------------------------------------------------------------------------
# M-N1 — the hybrid baseline fallback reason pattern is noted
# ---------------------------------------------------------------------------
class TestHybridFallbackNote(AgentBase):
    def test_unavailable_preferred_pattern_produces_note(self):
        self.agent._routing_note = None
        self.agent._note_router_fallback(
            "preferred llama3.1:8b unavailable → fallback to default "
            "baseline llama3.2:3b",
            "llama3.2:3b",
        )
        self.assertIn("llama3.1:8b", self.agent._routing_note)
        self.assertIn("llama3.2:3b", self.agent._routing_note)


# ---------------------------------------------------------------------------
# M9 / M10 — ONE shared strict vision matcher, size-aware
# ---------------------------------------------------------------------------
class TestSharedVisionMatcher(AgentBase):
    def test_bare_vl_never_picked_by_shared_matcher(self):
        self.assertIsNone(pick_vision_model(["llama3.2:3b", "some-vl-experiment"]))

    def test_size_cap_falls_through_to_smaller_vision_model(self):
        picked = pick_vision_model(
            ["qwen2.5vl:7b", "moondream"],
            is_allowed=lambda m: m == "moondream",
        )
        self.assertEqual(picked, "moondream")

    def test_agent_door_uses_shared_matcher_and_governor(self):
        self.agent.local_models = ["qwen2.5vl:7b", "moondream", "junk-vl-thing"]
        gov = MagicMock()
        gov.is_feature_permitted.return_value = (True, "")
        gov.is_model_allowed.side_effect = (
            lambda name: (name == "moondream", "size cap"))
        self.agent.resource_governor = gov
        self.assertEqual(self.agent._get_best_vision_model(), "moondream")


# ---------------------------------------------------------------------------
# F7 — the PDF formatter never contradicts or decorates a pipeline error
# ---------------------------------------------------------------------------
class TestPdfFormatterHonesty(AgentBase):
    def test_pipeline_error_returned_alone(self):
        meta = SimpleNamespace(
            status="error",
            error="Unreadable PDF: I couldn't read this PDF. It isn't "
                  "a scanned document; it just couldn't be opened.",
            parsed_content="",
        )
        out = self.agent._format_pdf_report("/tmp/x.pdf", meta, 10)
        self.assertIn("couldn't read this PDF", out)
        self.assertNotIn("Total Pages", out)
        self.assertNotIn("scanned, or encrypted", out)

    def test_no_invented_page_count_when_unknown(self):
        meta = SimpleNamespace(
            status="parsed", error=None,
            parsed_content="Just one block of text with no page markers.",
        )
        out = self.agent._format_pdf_report("/tmp/x.pdf", meta, 10)
        self.assertNotIn("Total Pages: 1", out)


# ---------------------------------------------------------------------------
# C9 + S-N1 — the central tool-layer gates
# ---------------------------------------------------------------------------
class RegistryBase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.registry = ToolRegistry(base_dir=self.temp_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _write_config(self, cfg):
        import json
        with open(self.registry.config_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f)


class TestToolLayerOfflineGate(RegistryBase):
    def test_execute_tool_refuses_network_tool_offline(self):
        self._write_config({"offline_mode": True})
        res = self.registry.execute_tool("web_search", "anything")
        self.assertIn("Offline Mode is on", str(getattr(res, "output", res)))

    def test_execute_tool_refuses_browser_tool_offline(self):
        self._write_config({"offline_mode": True})
        res = self.registry.execute_tool("browser_navigate", "https://example.com")
        self.assertIn("Offline Mode is on", str(getattr(res, "output", res)))

    def test_connector_call_refuses_nonlocal_connector_offline(self):
        self._write_config({"offline_mode": True})
        out = self.registry.connector_call("elevenlabs", "synthesize_speech", {})
        self.assertIn("Offline Mode is on", str(out))

    def test_describe_image_is_not_offline_blocked(self):
        # M-N2: describe_image is a LOCAL call — it must not be in
        # the offline network blocklist.
        from tools.registry import NETWORK_TOOLS
        self.assertNotIn("describe_image", NETWORK_TOOLS)

    def test_mcp_remote_tool_refuses_http_offline(self):
        mgr = MCPClientManager(base_dir=self.temp_dir)
        mgr.offline_checker = lambda: True
        mgr.servers = {
            "srv": {"label": "Srv", "transport": "http",
                    "url": "https://example.com/mcp", "active": True},
        }
        out = mgr.call_remote_tool("srv", "anything", {})
        self.assertTrue(out.get("error"))
        self.assertIn("Offline Mode is on", out.get("message", ""))

    def test_mcp_remote_tool_allows_stdio_offline(self):
        mgr = MCPClientManager(base_dir=self.temp_dir)
        mgr.offline_checker = lambda: True
        mgr.servers = {
            "srv": {"label": "Srv", "transport": "stdio",
                    "command": ["true"], "active": True},
        }
        with patch.object(mgr, "_get_transport") as gt:
            gt.return_value.call_tool.return_value = {
                "content": [{"type": "text", "text": "ok"}]}
            out = mgr.call_remote_tool("srv", "anything", {})
        self.assertNotIn("Offline Mode is on", str(out.get("message", "")))


class TestPracticeGateExtensions(RegistryBase):
    def test_browser_click_gated_in_practice_mode(self):
        self._write_config({"dryrun": True})
        res = self.registry.execute_tool("browser_click", "OK")
        self.assertIn("Practice mode is on", str(getattr(res, "output", res)))

    def test_write_to_notepad_gated_in_practice_mode(self):
        self._write_config({"dryrun": True})
        res = self.registry.execute_tool("write_to_notepad", "hello")
        self.assertIn("Practice mode is on", str(getattr(res, "output", res)))

    def test_mcp_connect_gated_in_practice_mode(self):
        self._write_config({"dryrun": True})
        res = self.registry.execute_tool("mcp_connect", "srv")
        self.assertIn("Practice mode is on", str(getattr(res, "output", res)))


# ---------------------------------------------------------------------------
# Files: F5 / F8 / F-N1
# ---------------------------------------------------------------------------
class PipelineBase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)

    def tearDown(self):
        self.pipeline.cleanup()
        shutil.rmtree(self.temp_dir, ignore_errors=True)


class TestBinaryChunkGuard(PipelineBase):
    def test_binary_file_refused_honestly_not_indexed(self):
        path = os.path.join(self.temp_dir, "pic.png")
        with open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
        out = self.pipeline.get_relevant_chunks_for_file(path, "what is this")
        self.assertIn("binary file", out)
        self.assertIn("no text excerpts", out)
        self.assertEqual(self.pipeline.session_chunks, [])

    def test_text_file_still_read(self):
        path = os.path.join(self.temp_dir, "notes.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("The quarterly report mentions revenue growth.")
        out = self.pipeline.get_relevant_chunks_for_file(path, "revenue")
        self.assertIn("revenue", out)


class TestVideoFailureFrames(PipelineBase):
    def _video_with_frames(self):
        video_path = os.path.join(self.temp_dir, "clip.mp4")
        with open(video_path, "wb") as f:
            f.write(b"fake video")
        wav_path = os.path.join(self.temp_dir, "extracted.wav")
        with open(wav_path, "wb") as f:
            f.write(b"wav")

        def mock_run(cmd, *args, **kwargs):
            m = MagicMock()
            m.returncode = 0
            if "-show_entries" in cmd:
                m.stdout = (
                    '{"format": {"duration": "4.0"}, "streams": '
                    '[{"codec_type": "video", "width": 640, "height": 480, '
                    '"codec_name": "h264", "r_frame_rate": "24/1"}, '
                    '{"codec_type": "audio", "codec_name": "aac"}]}'
                )
            else:
                m.stdout = ""
                with open(cmd[-1], "wb") as f:
                    f.write(b"framejpg")
            return m

        ok_audio = (
            "Audio Media Analysis: extracted.wav\n\n"
            "### Audio Transcription:\nSome real speech.\n\n"
            "### Audio Summary:\nDone."
        )
        fake_registry = MagicMock()
        fake_registry.execute_tool.return_value = (
            "Security Guard: Access denied to this file."
        )
        self.pipeline.tool_registry = fake_registry
        with patch.object(self.pipeline, "_find_ffmpeg_binaries",
                          return_value=("/usr/bin/ffmpeg", "/usr/bin/ffprobe")), \
             patch.object(self.pipeline, "extract_audio_track",
                          return_value=wav_path), \
             patch.object(self.pipeline, "parse_audio",
                          return_value=(ok_audio, "s")), \
             patch("subprocess.run", side_effect=mock_run):
            return self.pipeline.parse_video(video_path)

    def test_failure_frame_text_never_counts_as_seen(self):
        content, summary = self._video_with_frames()
        self.assertIn("Keyframes Analyzed**: 0 of", content)
        self.assertIn("0 of", summary)


class TestAudioHeadingHonesty(PipelineBase):
    def test_failed_transcription_gets_status_heading(self):
        path = os.path.join(self.temp_dir, "mystery.mp3")
        with open(path, "wb") as f:
            f.write(b"fake mp3 bytes")
        with patch.object(self.pipeline, "_find_ffmpeg_binaries",
                          return_value=("/usr/bin/ffmpeg", None)):
            content, _summary = self.pipeline.parse_audio(path)
        self.assertNotIn("### Audio Transcription:", content)
        self.assertIn("### Audio Transcription Status:", content)


# ---------------------------------------------------------------------------
# V3 — a failed speak surfaces the engine's recorded reason on screen
# ---------------------------------------------------------------------------
class TestSpeechStatusSurfaced(AgentBase):
    def test_failure_reason_printed(self):
        self.agent.tts_enabled = True
        fake_tts = MagicMock()
        fake_tts.speak_text.return_value = False
        fake_tts.get_last_speech_status.return_value = {
            "spoken": False, "engine": None,
            "reason": "Lumin couldn't speak: the Piper local voice is "
                      "unavailable (Piper binary or voice model not found).",
        }
        self.agent.local_tts = fake_tts
        buf = io.StringIO()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LUMIN_WEB_UI", None)
            os.environ.pop("LUMIN_DISABLE_LOCAL_TTS", None)
            old = sys.stdout
            sys.stdout = buf
            try:
                LuminAgent.play_speech_response(
                    self.agent, "Hello, this is a plain answer.")
            finally:
                sys.stdout = old
        self.assertIn("SPEECH NOT PLAYED", buf.getvalue())
        self.assertIn("Piper local voice is unavailable", buf.getvalue())


# ---------------------------------------------------------------------------
# R9 — search synthesis passes through the summary guard
# ---------------------------------------------------------------------------
class TestSearchSynthesisGuard(AgentBase):
    DUMP = (
        "CONVERSATION SUMMARY UPDATE\n\n"
        "Current State: The user asked about the weather.\n\n"
        "Open Questions: None remaining at this time.\n\n"
        "Next Steps: Continue helping with the original request."
    )

    def test_dump_shaped_synthesis_is_guarded(self):
        snippet = SimpleNamespace(
            succeeded="• **Title**: T\n**Source**: https://x.example\n"
                      "**Snippet**: Denver is a city in Colorado.",
            output="", status="success",
        )
        fake_client = MagicMock()
        fake_client.generate_content.return_value = self.DUMP
        self.agent.ollama_client = fake_client
        with patch.object(
            self.agent, "_regenerate_after_meta_summary_general",
            return_value="",
        ):
            out = self.agent._synthesize_search_answer(
                "what is denver", "denver", snippet)
        self.assertNotIn("CONVERSATION SUMMARY UPDATE", out)
        self.assertIn("summary of our conversation", out)


# ---------------------------------------------------------------------------
# V-N1 — appended notes are recorded for the spoken tail
# ---------------------------------------------------------------------------
class TestSpeechNoteRecording(AgentBase):
    def test_appended_note_recorded_as_pending_speech_note(self):
        self.agent._cloud_brain_note = None
        self.agent._routing_note = "Heads-up: a swap happened."
        self.agent._pending_speech_note = None
        out = self.agent._append_cloud_note("The answer body.")
        self.assertIn("swap happened", out)
        self.assertIsNotNone(self.agent._pending_speech_note)
        self.assertIn("swap happened", self.agent._pending_speech_note)
        spoken = rescue_speech_notes(self.agent._pending_speech_note)
        self.assertIn("swap happened", spoken)
        self.assertNotIn("*", spoken)


# ---------------------------------------------------------------------------
# C9 (web door) — web automation refuses offline via the shared gate
# ---------------------------------------------------------------------------
class TestWebAutomationOfflineDoor(RegistryBase):
    def test_extract_page_content_refuses_offline(self):
        from core.web_automation import WebAutomationEngine
        self._write_config({"offline_mode": True})
        engine = WebAutomationEngine(tool_registry=self.registry)
        out = engine.extract_page_content("https://example.com")
        self.assertIn("Offline Mode is on", str(out))


# ---------------------------------------------------------------------------
# Lows — paren rescue + the writing TypeError fence
# ---------------------------------------------------------------------------
class TestLowFixes(unittest.TestCase):
    def test_rescued_note_not_double_parenthesized(self):
        out = rescue_speech_notes(
            "Answer body. *(Heads-up: (already noted) swap happened.)*")
        self.assertNotIn("((", out)

    def test_writing_typeerror_fence(self):
        engine = WritingGenerator.__new__(WritingGenerator)
        engine._last_dropped_model = None

        class BadClient:
            def generate_content(self, **kwargs):
                raise TypeError("internal bug in provider math")

        engine.ollama_client = BadClient()
        with self.assertRaises(TypeError):
            engine._call_generate("p", "s", "llama3.1:8b")

        class NarrowClient:
            def generate_content(self, prompt=None, system_instruction=None,
                                 **kwargs):
                if "model" in kwargs:
                    raise TypeError(
                        "generate_content() got an unexpected keyword "
                        "argument 'model'")
                return "written"

        engine.ollama_client = NarrowClient()
        self.assertEqual(engine._call_generate("p", "s", "llama3.1:8b"), "written")
        self.assertEqual(engine._last_dropped_model, "llama3.1:8b")


if __name__ == "__main__":
    unittest.main()
