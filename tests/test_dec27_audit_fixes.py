"""Tests for the Dec 27, 2026 deep-audit Python fix round.

Pins, one class per fix:
* F2 — no silent model swaps: a router fallback (preferred model
  missing) and a generation-error fallback both disclose themselves
  in the answer via the routing note.
* F3 — the meta-summary guard catches the real Dec 27 dump shape
  ("CONVERSATION SUMMARY UPDATE") on a non-writing (deep) turn and
  regenerates a direct answer.
* F4 — the empty-model-list message distinguishes "Ollama running,
  zero models" from "can't reach Ollama", and the provider's list /
  health probes use the raised timeouts.
* F5 — vision gating is consistent: _get_best_vision_model honors
  the Resource Governor, so the file/image analyzer can no longer
  bypass the decision chat routing makes.
* F8 — DeepSeek is a first-class cloud brain provider (request
  shape, response parsing labels, connector roundtrip, agent-side
  config tables — nothing silently coerces it to Gemini).
* F9 — offline_mode is honored for real: cloud turns skipped with a
  plain note, research answers the offline honesty line without
  searching, weather reports offline, and the value refreshes from
  agent_config.json per turn.
* F10 — the root entry point never prints a raw traceback on crash.

No real network is used (urlopen / tool calls are mocked), and no
test writes to the repo's real agent_config.json.
"""

import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.agent import LuminAgent
from core.resource_governor import ResourceGovernor
from core.upload_pipeline import UploadPipeline


def _make_agent(installed=("dolphin3:latest", "llama3.1:8b", "llama3.2:3b")):
    """A LuminAgent wired like the casual-chat tests: no MCP, no
    starter pull, a fixed installed-model list, tmp memory/uploads."""
    patches = [
        patch.object(LuminAgent, "_init_mcp_server", return_value=None),
        patch.object(LuminAgent, "_ensure_starter_model", return_value=None),
        patch.object(LuminAgent, "_fetch_local_models", return_value=list(installed)),
    ]
    for p in patches:
        p.start()
    agent = LuminAgent(
        memory_file=os.path.join(tempfile.mkdtemp(), "agent_memory.json"))
    agent._test_patches = patches
    agent.upload_pipeline = UploadPipeline(
        workspace_dir=os.path.join(tempfile.mkdtemp(), "uploads"))
    agent.tool_registry.upload_pipeline = agent.upload_pipeline
    agent.local_models = list(installed)
    if getattr(agent, "resource_governor", None) is not None:
        agent.resource_governor.filter_allowed_models = (
            lambda models: list(models)
        )
    agent.play_speech_response = MagicMock()
    # Force the single-shot generation path: the speech-stream path
    # is not what these tests exercise.
    agent._speech_stream_permitted = lambda *a, **k: False
    return agent


def _stop_patches(agent):
    for p in getattr(agent, "_test_patches", []):
        p.stop()


def _run(agent, query):
    old_stdout = sys.stdout
    sys.stdout = buffer = io.StringIO()
    try:
        result = agent.process_query(query)
    finally:
        sys.stdout = old_stdout
    return result, buffer.getvalue()


class _FakeRouter:
    """Intent-router stand-in returning one fixed pick + reason."""

    def __init__(self, chosen, reason):
        self._chosen = chosen
        self._reason = reason

    def classify_signals(self, query):
        return {"loaded_models": ["llama3.2:3b"]}

    def select_model_with_reason(self, signals, installed, default_model="llama3.2:3b"):
        return self._chosen, self._reason


# ---------------------------------------------------------------------------
# F2 — no silent model swaps
# ---------------------------------------------------------------------------
class TestNoSilentModelSwaps(unittest.TestCase):
    def setUp(self):
        self.agent = _make_agent(installed=("llama3.2:3b",))
        self.addCleanup(_stop_patches, self.agent)

    def test_router_fallback_reason_sets_routing_note(self):
        self.agent.intent_router = _FakeRouter(
            "llama3.2:3b", "preferred llama3.1:8b missing → fallback llama3.2:3b")
        _provider, chosen = self.agent._route_hybrid_model("other", "tell me something")
        self.assertEqual(chosen, "llama3.2:3b")
        note = self.agent._routing_note
        self.assertIsNotNone(note)
        self.assertIn("llama3.1:8b", note)
        self.assertIn("llama3.2:3b", note)
        self.assertIn("isn't installed", note)

    def test_direct_router_pick_sets_no_note(self):
        self.agent.intent_router = _FakeRouter(
            "llama3.2:3b", "casual chat → llama3.2:3b")
        self.agent._route_hybrid_model("other", "hey there")
        self.assertIsNone(self.agent._routing_note)

    def test_note_helper_ignores_non_fallback_reasons(self):
        self.agent._note_router_fallback("fallback to default baseline llama3.2:3b", "llama3.2:3b")
        self.assertIsNone(self.agent._routing_note)
        self.agent._note_router_fallback("preferred llama3.1:8b missing → fallback llama3.2:3b", "llama3.2:3b")
        self.assertIsNotNone(self.agent._routing_note)

    def test_generation_error_fallback_discloses_in_answer(self):
        agent = _make_agent()
        self.addCleanup(_stop_patches, agent)

        def flaky_generate(**kwargs):
            if kwargs.get("model") == "llama3.1:8b":
                raise RuntimeError("model blew up")
            return "Dogs have a much stronger sense of smell than humans."

        agent.ollama_client.generate_content = MagicMock(side_effect=flaky_generate)
        _result, out = _run(agent, "tell me a fact about dogs")
        self.assertIn(
            "Heads-up: llama3.1:8b hit an error, so llama3.2:3b answered instead.",
            out,
        )
        # The note is consumed by the answer, not left pending.
        self.assertIsNone(agent._routing_note)


# ---------------------------------------------------------------------------
# F3 — meta-summary guard catches the Dec 27 dump on any task
# ---------------------------------------------------------------------------
DEC27_DUMP = (
    "CONVERSATION SUMMARY UPDATE\n\n"
    "Current State: The user has been asking a series of test questions "
    "about capitals, flights, and lock behavior.\n\n"
    "Open Questions:\n"
    "- Whether the user wants to discuss the new Ted animated series\n"
    "- Follow-ups on earlier topics from the session\n"
)


class TestMetaSummaryGuardEverywhere(unittest.TestCase):
    def setUp(self):
        self.agent = _make_agent()
        self.addCleanup(_stop_patches, self.agent)

    def test_dec27_dump_shape_is_detected(self):
        self.assertTrue(self.agent._looks_like_meta_summary(DEC27_DUMP))
        self.assertFalse(self.agent._looks_like_meta_summary(
            "I think life's meaning is something each person builds "
            "through what they love and who they show up for."
        ))

    def test_deep_turn_regenerates_a_direct_answer(self):
        def generate(**kwargs):
            if "CORRECTION" in (kwargs.get("system_instruction") or ""):
                return ("I think the meaning of life is not handed to us — "
                        "we build it out of what we love and who we show up for.")
            return DEC27_DUMP

        self.agent.ollama_client.generate_content = MagicMock(side_effect=generate)
        _result, out = _run(self.agent, "What do you think is the meaning of life?")
        self.assertIn("[SUMMARY GUARD]", out)
        self.assertIn("we build it out of what we love", out)
        self.assertNotIn("Ted animated series", out)


# ---------------------------------------------------------------------------
# F4 — empty model list: unreachable vs zero models + probe timeouts
# ---------------------------------------------------------------------------
class TestNoModelsMessageAndTimeouts(unittest.TestCase):
    def setUp(self):
        self.agent = _make_agent(installed=())
        self.addCleanup(_stop_patches, self.agent)

    def test_reachable_but_empty_message(self):
        self.agent._ollama_reachable = True
        msg = self.agent._no_local_models_message()
        self.assertIn("Ollama is running, but no models are installed yet", msg)
        self.assertIn("ollama pull llama3.2:3b", msg)

    def test_unreachable_message(self):
        self.agent._ollama_reachable = False
        msg = self.agent._no_local_models_message()
        self.assertIn("Can't reach Ollama", msg)
        self.assertNotIn("no models are installed", msg)

    def test_provider_probe_timeouts_are_raised(self):
        from llm.providers.ollama import OllamaProvider

        timeouts = []

        class _Resp:
            status = 200

            def read(self):
                return b'{"models": [{"name": "llama3.2:3b"}]}'

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(req, timeout=None):
            timeouts.append(timeout)
            return _Resp()

        provider = OllamaProvider()
        with patch("urllib.request.urlopen", fake_urlopen):
            self.assertEqual(provider.list_models(), ["llama3.2:3b"])
            self.assertTrue(provider.is_healthy())
            provider.get_loaded_models()
        self.assertEqual(timeouts, [3.0, 3.0, 2.0])


# ---------------------------------------------------------------------------
# F5 — vision gating consistency
# ---------------------------------------------------------------------------
_HIGH_PROFILE = {
    "cpu_name": "Intel Core i9-13900K", "cpu_cores": 24, "cpu_load_pct": 15.0,
    "ram_total_gb": 64.0, "ram_available_gb": 48.0, "disk_free_gb": 500.0,
    "os": "Linux 6.5.0", "gpu_name": "NVIDIA GeForce RTX 4090",
    "gpu_vram_gb": 24.0, "vram_free_gb": 20.0, "cuda_available": True,
}
_LOW_PROFILE = {
    "cpu_name": "Intel Core i5", "cpu_cores": 4, "cpu_load_pct": 85.0,
    "ram_total_gb": 8.0, "ram_available_gb": 2.5, "disk_free_gb": 20.0,
    "os": "Windows 11", "gpu_name": "None",
    "gpu_vram_gb": 0.0, "vram_free_gb": 0.0, "cuda_available": False,
}


class TestVisionGatingConsistency(unittest.TestCase):
    def setUp(self):
        self.agent = _make_agent(installed=("llava:7b", "llama3.2:3b"))
        self.addCleanup(_stop_patches, self.agent)

    def test_governor_denial_blocks_the_analyzer_path_too(self):
        self.agent.resource_governor = ResourceGovernor(override_profile=_LOW_PROFILE)
        permitted, _ = self.agent.resource_governor.is_feature_permitted("vision")
        self.assertFalse(permitted)
        # The file/image analyzer calls this directly — it must get
        # the same "no" chat routing gets, not a vision model.
        self.assertIsNone(self.agent._get_best_vision_model())

    def test_governor_approval_still_finds_the_vision_model(self):
        self.agent.resource_governor = ResourceGovernor(override_profile=_HIGH_PROFILE)
        permitted, _ = self.agent.resource_governor.is_feature_permitted("vision")
        self.assertTrue(permitted)
        self.assertEqual(self.agent._get_best_vision_model(), "llava:7b")


# ---------------------------------------------------------------------------
# F8 — DeepSeek provider
# ---------------------------------------------------------------------------
REAL_OPENAI_SHAPED_RESPONSE = {
    "choices": [{
        "message": {"role": "assistant", "content": "DeepSeek says hello."},
        "finish_reason": "stop",
        "index": 0,
    }],
}


class TestDeepSeekProvider(unittest.TestCase):
    def test_request_shape_matches_openai_compatible_api(self):
        from connectors.cloud_brain import build_deepseek_request

        url, headers, body = build_deepseek_request(
            "deepseek-chat", "sk-ds-test", "Hello?", "Be brief.", 128, 0.5)
        self.assertEqual(url, "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer sk-ds-test")
        self.assertEqual(headers["User-Agent"], "LUMIN-Connector/1.0")
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["model"], "deepseek-chat")
        self.assertEqual(data["messages"][0], {"role": "system", "content": "Be brief."})
        self.assertEqual(data["messages"][1], {"role": "user", "content": "Hello?"})
        # deepseek-chat is not a reasoning-era id: legacy body shape.
        self.assertEqual(data["temperature"], 0.5)
        self.assertEqual(data["max_tokens"], 128)
        self.assertNotIn("max_completion_tokens", data)

    def test_openai_default_url_unchanged(self):
        from connectors.cloud_brain import OPENAI_API_URL, build_openai_request

        url, _headers, _body = build_openai_request(
            "gpt-4o", "sk-test", "Hello?", "", 128, 0.5)
        self.assertEqual(url, OPENAI_API_URL)
        self.assertEqual(url, "https://api.openai.com/v1/chat/completions")

    def test_parse_errors_name_deepseek_not_chatgpt(self):
        from connectors.cloud_brain import parse_openai_response

        text, err = parse_openai_response(REAL_OPENAI_SHAPED_RESPONSE, label="DeepSeek")
        self.assertIsNone(err)
        self.assertEqual(text, "DeepSeek says hello.")
        text, err = parse_openai_response({"choices": []}, label="DeepSeek")
        self.assertIsNone(text)
        self.assertIn("DeepSeek", err)
        self.assertNotIn("ChatGPT", err)
        # The default label is untouched for the real ChatGPT path.
        _text, err = parse_openai_response({"choices": []})
        self.assertIn("ChatGPT", err)

    def test_connector_roundtrip_and_meta(self):
        from connectors.cloud_brain import (
            DEFAULT_DEEPSEEK_MODEL,
            KNOWN_PROVIDERS,
            CloudBrainConnector,
            provider_meta,
        )

        self.assertIn("deepseek", KNOWN_PROVIDERS)
        meta = provider_meta("deepseek")
        self.assertEqual(meta["label"], "DeepSeek")
        self.assertEqual(meta["key_slot"], "cloud_deepseek")
        self.assertIn("DEEPSEEK_API_KEY", meta["env"])
        self.assertEqual(meta["default_model"], "deepseek-chat")
        self.assertEqual(meta["host"], "api.deepseek.com")

        tmpdir = tempfile.mkdtemp(prefix="lumin-deepseek-")
        cfg = {
            "cloud_brain": {
                "enabled": True, "provider": "deepseek",
                "models": {"deepseek": DEFAULT_DEEPSEEK_MODEL},
            },
            "mcp_api_keys": {"cloud_deepseek": "test-ds-key"},
        }
        with open(os.path.join(tmpdir, "agent_config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f)

        captured = {}

        class _Resp:
            def read(self):
                return json.dumps(REAL_OPENAI_SHAPED_RESPONSE).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(request, timeout=None):
            captured["url"] = request.full_url
            captured["auth"] = request.get_header("Authorization")
            return _Resp()

        conn = CloudBrainConnector(tmpdir)
        with patch("urllib.request.urlopen", fake_urlopen):
            res = conn.call_tool("chat", {"prompt": "Hi."})
        self.assertTrue(res.get("success"), res)
        self.assertEqual(res["data"]["provider"], "deepseek")
        self.assertEqual(res["data"]["model"], "deepseek-chat")
        self.assertEqual(res["data"]["text"], "DeepSeek says hello.")
        self.assertEqual(captured["url"], "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(captured["auth"], "Bearer test-ds-key")

    def test_agent_config_tables_accept_deepseek(self):
        agent = _make_agent()
        self.addCleanup(_stop_patches, agent)
        self.assertIn("deepseek", LuminAgent._CLOUD_BRAIN_KNOWN_PROVIDERS)
        self.assertEqual(LuminAgent._CLOUD_BRAIN_PROVIDER_LABELS["deepseek"], "DeepSeek")
        self.assertEqual(LuminAgent._CLOUD_BRAIN_PROVIDER_ORGS["deepseek"], "DeepSeek")
        self.assertEqual(LuminAgent._CLOUD_BRAIN_PROVIDER_MODELS["deepseek"], "deepseek-chat")
        self.assertIn("deepseek", LuminAgent._CLOUD_BRAIN_KEY_HINTS)
        # The coercion trap: an unknown provider becomes gemini, so
        # deepseek must survive normalization AS deepseek.
        cfg = agent._read_cloud_brain_config(
            {"cloud_brain": {"enabled": True, "provider": "deepseek"}})
        self.assertEqual(cfg["provider"], "deepseek")
        self.assertEqual(cfg["model"], "deepseek-chat")
        self.assertEqual(cfg["models"]["deepseek"], "deepseek-chat")


# ---------------------------------------------------------------------------
# F9 — offline_mode honored for real
# ---------------------------------------------------------------------------
class TestOfflineMode(unittest.TestCase):
    def setUp(self):
        self.agent = _make_agent()
        self.addCleanup(_stop_patches, self.agent)
        self.agent.offline_mode = False
        self.agent.config = {}

    def test_default_is_off(self):
        self.assertFalse(self.agent._offline_mode_enabled())
        self.agent.offline_mode = True
        self.assertTrue(self.agent._offline_mode_enabled())

    def test_refresh_reads_the_config_file(self):
        tmpdir = tempfile.mkdtemp()
        path = os.path.join(tmpdir, "agent_config.json")
        self.agent.config_path = path
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"offline_mode": True}, f)
        self.agent._refresh_offline_mode_from_config()
        self.assertTrue(self.agent._offline_mode_enabled())
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"offline_mode": False}, f)
        self.agent._refresh_offline_mode_from_config()
        self.assertFalse(self.agent._offline_mode_enabled())

    def test_weather_reports_offline_without_calling_the_service(self):
        self.agent.offline_mode = True
        self.agent._call_weather_tool = MagicMock(
            side_effect=AssertionError("weather service must not be called"))
        out = self.agent._handle_weather_query(
            "What's the weather like in Denver, CO right now?")
        self.assertIn("Offline Mode is on", out)
        self.assertIn("won't guess at a forecast", out)

    def test_research_answers_offline_line_without_searching(self):
        self.agent.offline_mode = True
        self.agent.tool_registry.execute_tool = MagicMock(
            side_effect=AssertionError("web search must not run"))
        out = self.agent._handle_grounded_research_query(
            "What's the price of a flight to Tokyo?", "llama3.2:3b")
        self.assertIn("Offline Mode is on", out)
        self.assertIn("didn't run a web search", out)

    def test_cloud_turn_skipped_with_plain_note(self):
        self.agent.offline_mode = True
        self.agent.force_model = "cloud_brain:gemini"
        self.agent._cloud_key_present = MagicMock(return_value=True)
        self.agent._check_internet_available = MagicMock(return_value=True)
        self.agent._call_cloud_brain = MagicMock(
            side_effect=AssertionError("cloud brain must not be called"))
        reply, note = self.agent._try_cloud_brain_turn(
            "What do you think about free will?", "other", True, "", "",
            "llama3.1:8b")
        self.assertIsNone(reply)
        self.assertEqual(note, LuminAgent._OFFLINE_MODE_NOTE)
        self.assertIn("Offline Mode is on", note)

    def test_cloud_turn_unchanged_when_mode_off(self):
        self.agent.offline_mode = False
        self.agent.force_model = "cloud_brain:gemini"
        self.agent.cloud_brain_config = {
            "enabled": True, "provider": "gemini",
            "model": "gemini-3.8-flash",
            "models": {"gemini": "gemini-3.8-flash"},
        }
        self.agent._cloud_key_present = MagicMock(return_value=True)
        self.agent._check_internet_available = MagicMock(return_value=True)
        self.agent._call_cloud_brain = MagicMock(
            return_value=("A thoughtful cloud answer.", None))
        reply, note = self.agent._try_cloud_brain_turn(
            "What do you think about free will?", "other", True, "", "",
            "llama3.1:8b")
        self.assertIsNone(note)
        self.assertIsNotNone(reply)
        self.assertIn("A thoughtful cloud answer.", reply)
        self.assertIn("Gemini", reply)


# ---------------------------------------------------------------------------
# F10 — root entry point: no raw traceback for the user
# ---------------------------------------------------------------------------
class TestEntryPointCrashOutput(unittest.TestCase):
    def test_crash_prints_checklist_not_traceback(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "lumin_entry_point", os.path.join(PROJECT_ROOT, "agent.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        class _Boom:
            def __init__(self):
                raise RuntimeError("kaboom for the test")

        module.LuminAgent = _Boom
        old_stdout = sys.stdout
        sys.stdout = buffer = io.StringIO()
        try:
            with self.assertRaises(SystemExit):
                module.main()
        finally:
            sys.stdout = old_stdout
        out = buffer.getvalue()
        self.assertIn("LUMIN RECOVERY CHECKLIST", out)
        # One plain fatal line is fine; the multi-line traceback dump
        # ("Traceback (most recent call last):" + stack frames) is not.
        self.assertNotIn("Traceback (most recent call last)", out)
        self.assertNotIn('File "', out)


if __name__ == "__main__":
    unittest.main()
