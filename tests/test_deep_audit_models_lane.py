"""
Deep-audit fix pins — Crew 4 lane (Models / Writing / TTS / Governor /
Installer), Dec 27, 2026.

Covers:
- C1  Writing uses the user's locked/selected model, never the
      provider default by omission; model errors are honest failures,
      never canned template text dressed as output; partial model
      output backfilled with templates is disclosed in the text.
- C9  Writing web research is gated on Offline Mode (re-read at call
      time) and the skip is disclosed in the delivered text.
- C8  Terminal TTS never egresses under Offline Mode (no Edge-TTS,
      no connectivity probe); speech failure reasons are reported in
      the return-path status, not debug-log only.
- Governor: real/estimated model sizes (a 70B is not 4.9GB), AMD /
      Intel GPU desktops are not classified Laptop/Low-Resource,
      metrics re-sample instead of staying session-frozen.
- Cloud brain: 402 = out of balance, 401 = invalid key, 403 =
      forbidden — mapped truthfully per provider.
- Memory: summarization uses the resolved model; summarization
  errors keep the older context.
- Installer/config: fresh-clone buildable (no Lumin.exe), Ollama +
  VC++ prereq checks, scoped .bat kills + port identity check,
  example config defaults match the code, OpenCV declared.
"""

import io
import json
import os
import re
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(REPO, rel), "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


# ----------------------------------------------------------------------
# Writing (C1 / C9)
# ----------------------------------------------------------------------

class RecordingClient:
    """Fake Ollama client: records the model kwarg of every call."""

    def __init__(self, models=None, fail=False, short=False):
        self.base_url = None  # non-HTTP -> _is_ollama_available() is True
        self.calls = []
        self._models = models or []
        self.fail = fail
        self.short = short
        self.n = 0

    def list_models(self):
        return list(self._models)

    def generate_content(self, prompt=None, system_instruction=None, model=None):
        self.calls.append(model)
        if self.fail:
            raise RuntimeError("boom-model-down")
        self.n += 1
        if self.short:
            return (
                f"Alpha paragraph {self.n} explores one clear idea about the subject "
                "with concrete detail and a steady, readable flow throughout.\n\n"
                f"Beta paragraph {self.n} adds a second distinct angle on the subject "
                "with its own examples, evidence, and careful wording for readers."
            )
        paras = []
        for i in range(5):
            paras.append(
                f"Section {self.n}-{i} discusses aspect {i} of renewable energy in "
                "clear detail, with concrete examples and careful reasoning about "
                "renewable energy that carries through the whole passage for "
                "readers following along closely."
            )
        return "\n\n".join(paras)


class TestWritingModelHonored(unittest.TestCase):
    def _gen(self, client, **kw):
        from core.writing import WritingGenerator
        return WritingGenerator(ollama_client=client, **kw)

    def test_locked_model_from_config_is_used(self):
        client = RecordingClient(models=["llama3.1:8b", "llama3.2:3b"])
        gen = self._gen(client, config={"force_model": "llama3.1:8b"})
        intent = gen.classify_intent("Write 3 paragraphs about renewable energy")
        content = gen.generate_content(intent)
        self.assertTrue(client.calls, "model was never called")
        self.assertTrue(all(m == "llama3.1:8b" for m in client.calls),
                        f"writing ignored the locked model: {client.calls}")
        self.assertEqual(intent.get("model_used"), "llama3.1:8b")
        self.assertNotIn("local writing templates", content)

    def test_model_on_intent_is_used(self):
        client = RecordingClient(models=["qwen2.5:7b"])
        gen = self._gen(client)
        intent = {"type": "GENERATIVE", "topic": "ocean tides",
                  "paragraph_count": 3, "target_word_count": 450,
                  "raw_query": "Write 3 paragraphs about ocean tides",
                  "model": "qwen2.5:7b"}
        gen.generate_content(intent)
        self.assertTrue(client.calls)
        self.assertTrue(all(m == "qwen2.5:7b" for m in client.calls))

    def test_router_writing_preference_when_unlocked(self):
        client = RecordingClient(models=["llama3.2:3b", "dolphin3"])
        gen = self._gen(client, config={})
        with patch.object(gen, "_read_config", return_value={}):
            resolved = gen.resolve_model({})
        self.assertEqual(resolved, "dolphin3")

    def test_generation_error_is_honest_failure_not_templates(self):
        client = RecordingClient(fail=True)
        gen = self._gen(client, config={"force_model": "llama3.1:8b"})
        intent = gen.classify_intent("Write 3 paragraphs about renewable energy")
        content = gen.generate_content(intent)
        self.assertTrue(content.startswith("Writing generation failed"), content[:120])
        self.assertIn("llama3.1:8b", content)
        self.assertIn("boom-model-down", content)
        self.assertTrue(intent.get("generation_failed"))
        # None of the canned local-synthesis prose may appear.
        self.assertNotIn("multifaceted nature", content)
        self.assertNotIn("local writing templates", content)

    def test_unreachable_ollama_is_honest_failure(self):
        client = RecordingClient()
        client.base_url = "http://localhost:11434"  # probe runs, nothing listens in tests
        gen = self._gen(client, config={"force_model": "llama3.1:8b"})
        intent = gen.classify_intent("Write 3 paragraphs about renewable energy")
        content = gen.generate_content(intent)
        self.assertTrue(content.startswith("Writing generation failed"), content[:120])
        self.assertIn("not reachable", content)

    def test_partial_model_output_backfill_is_disclosed(self):
        client = RecordingClient(short=True)
        gen = self._gen(client, config={"force_model": "llama3.1:8b"})
        intent = gen.classify_intent("Write 3 paragraphs about renewable energy")
        content = gen.generate_content(intent)
        self.assertIn("filled in by Lumin's built-in local", content)
        self.assertTrue(intent.get("backfill_used"))

    def test_no_client_local_synthesis_is_disclosed(self):
        from core.writing import WritingGenerator
        gen = WritingGenerator(ollama_client=None)
        intent = gen.classify_intent("Write 3 paragraphs about renewable energy")
        content = gen.generate_content(intent)
        self.assertIn("built-in local writing templates", content)
        self.assertEqual(intent.get("generation_source"), "local_synthesis")
        paras = [p for p in content.split("\n\n") if p.strip()]
        self.assertEqual(len(paras), 3)

    def test_workflow_reports_generation_failure_without_writing_file(self):
        from core.writing_automation import WritingAutomationEngine
        client = RecordingClient(fail=True)
        gen = self._gen(client, config={"force_model": "llama3.1:8b"})
        engine = WritingAutomationEngine(config={}, writing_generator=gen)
        res = engine.execute_writing_workflow("Write 3 paragraphs about renewable energy in Notepad")
        self.assertIn("Writing Workflow Error", res)
        self.assertNotIn("Successfully completed", res)


class TestWritingOfflineResearchGate(unittest.TestCase):
    def test_gather_research_returns_empty_offline_and_touches_nothing(self):
        from core.writing import WritingGenerator
        registry = MagicMock()
        gen = WritingGenerator(ollama_client=None, tool_registry=registry,
                               config={"offline_mode": True})
        out = gen.gather_web_research_context("renewable energy", "write an essay about renewable energy")
        self.assertEqual(out, "")
        registry.execute_tool.assert_not_called()

    def test_generate_content_offline_skips_research_and_discloses(self):
        from core.writing import WritingGenerator
        gen = WritingGenerator(ollama_client=None, config={"offline_mode": True})
        intent = gen.classify_intent("Write 3 paragraphs about renewable energy")
        with patch.object(gen, "gather_web_research_context") as mock_gather:
            content = gen.generate_content(intent)
        mock_gather.assert_not_called()
        self.assertTrue(intent.get("research_skipped_offline"))
        self.assertIn("Offline Mode is on, so web research was skipped", content)

    def test_no_research_found_returns_empty_not_fabricated_context(self):
        from core.writing import WritingGenerator
        gen = WritingGenerator(ollama_client=None, config={})
        with patch.object(gen, "_read_config", return_value={}), \
             patch("core.writing.urllib.request.urlopen", side_effect=OSError("no net")):
            out = gen.gather_web_research_context("renewable energy", "write an essay about renewable energy")
        self.assertEqual(out, "")
        self.assertNotIn("Verified domain context", out)


# ----------------------------------------------------------------------
# Resource governor
# ----------------------------------------------------------------------

class TestGovernorSizes(unittest.TestCase):
    def test_70b_is_not_4_point_9_gb(self):
        from core.resource_governor import estimate_model_size_gb
        self.assertGreaterEqual(estimate_model_size_gb("llama3.1:70b"), 40.0)
        self.assertGreaterEqual(estimate_model_size_gb("qwen2.5:32b"), 19.0)

    def test_metadata_size_wins(self):
        from core.resource_governor import estimate_model_size_gb
        self.assertEqual(
            estimate_model_size_gb("anything:7b", {"size": 5 * 1024 ** 3}), 5.0)
        self.assertGreaterEqual(
            estimate_model_size_gb("anything", {"details": {"parameter_size": "70.6B"}}), 40.0)

    def test_known_small_models_keep_table_sizes(self):
        from core.resource_governor import estimate_model_size_gb
        self.assertEqual(estimate_model_size_gb("llama3.2:3b"), 2.0)
        self.assertEqual(estimate_model_size_gb("llama3.1:8b"), 4.9)

    def test_70b_denied_by_desktop_caps(self):
        from core.resource_governor import ResourceGovernor
        profile = {
            "cpu_name": "Intel Core i7", "cpu_cores": 8, "cpu_load_pct": 10.0,
            "ram_total_gb": 32.0, "ram_available_gb": 20.0, "disk_free_gb": 100.0,
            "os": "Windows 11", "gpu_name": "NVIDIA GeForce RTX 4070",
            "gpu_vram_gb": 12.0, "vram_free_gb": 10.0, "cuda_available": True,
        }
        gov = ResourceGovernor(override_profile=profile)
        ok, reason = gov.is_model_allowed("llama3.1:70b")
        self.assertFalse(ok, reason)
        ok32, _ = gov.is_model_allowed("qwen2.5:32b")
        self.assertFalse(ok32)


class TestGovernorGpuClassification(unittest.TestCase):
    def test_amd_discrete_desktop_is_not_laptop_class(self):
        from core.resource_governor import ResourceGovernor
        profile = {
            "cpu_name": "AMD Ryzen 9 7950X", "cpu_cores": 16, "cpu_load_pct": 10.0,
            "ram_total_gb": 64.0, "ram_available_gb": 48.0, "disk_free_gb": 500.0,
            "os": "Windows 11", "gpu_name": "AMD Radeon RX 7900 XTX",
            "gpu_vram_gb": 24.0, "vram_free_gb": 20.0, "cuda_available": False,
        }
        gov = ResourceGovernor(override_profile=profile)
        self.assertIn(gov.classify_system_class(),
                      ("Workstation Class", "High-End Desktop Class"))
        vis_ok, _ = gov.is_feature_permitted("vision")
        self.assertTrue(vis_ok)

    def test_intel_arc_desktop_gets_vision(self):
        from core.resource_governor import ResourceGovernor
        profile = {
            "cpu_name": "Intel Core i7-13700K", "cpu_cores": 16, "cpu_load_pct": 10.0,
            "ram_total_gb": 32.0, "ram_available_gb": 24.0, "disk_free_gb": 500.0,
            "os": "Windows 11", "gpu_name": "Intel Arc A770",
            "gpu_vram_gb": 16.0, "vram_free_gb": 14.0, "cuda_available": False,
        }
        gov = ResourceGovernor(override_profile=profile)
        self.assertNotEqual(gov.classify_system_class(), "Laptop / Low-Resource Class")
        vis_ok, _ = gov.is_feature_permitted("vision")
        self.assertTrue(vis_ok)

    def test_windows_cim_detection_finds_amd(self):
        import core.resource_governor as rg
        gov = rg.ResourceGovernor(override_profile={
            "cpu_name": "x", "cpu_cores": 4, "cpu_load_pct": 0.0,
            "ram_total_gb": 16.0, "ram_available_gb": 8.0, "disk_free_gb": 10.0,
            "os": "Windows 11", "gpu_name": "None", "gpu_vram_gb": 0.0,
            "vram_free_gb": 0.0, "cuda_available": False,
        })
        cim_json = json.dumps([{"Name": "AMD Radeon RX 6800 XT", "AdapterRAM": 17179869184}])
        fake = MagicMock(returncode=0, stdout=cim_json)
        with patch.object(rg.platform, "system", return_value="Windows"), \
             patch.object(rg.subprocess, "run", return_value=fake):
            found = gov._detect_gpu_windows_cim()
        self.assertIsNotNone(found)
        self.assertEqual(found["gpu_vendor"], "amd")
        self.assertTrue(found["gpu_discrete"])
        self.assertEqual(found["gpu_vram_gb"], 16.0)

    def test_metrics_resample_when_stale(self):
        from core.resource_governor import ResourceGovernor
        strong = {
            "cpu_name": "AMD Ryzen 9", "cpu_cores": 16, "cpu_load_pct": 5.0,
            "ram_total_gb": 64.0, "ram_available_gb": 48.0, "disk_free_gb": 100.0,
            "os": "Windows 11", "gpu_name": "AMD Radeon RX 7900 XTX",
            "gpu_vram_gb": 24.0, "vram_free_gb": 20.0, "cuda_available": False,
        }
        gov = ResourceGovernor(override_profile=strong)
        vis_ok, _ = gov.is_feature_permitted("vision")
        self.assertTrue(vis_ok)
        # Session moves on: RAM is now crushed. A stale sample must not
        # keep the old answer — force staleness and consult again.
        crushed = dict(strong, ram_available_gb=2.0, cpu_load_pct=95.0)
        gov.override_profile = crushed
        gov._last_sample_time = 0.0
        vis_ok2, _ = gov.is_feature_permitted("vision")
        self.assertFalse(vis_ok2)
        self.assertTrue(gov.refresh_if_stale() is False)  # fresh again now


# ----------------------------------------------------------------------
# Cloud brain error mapping
# ----------------------------------------------------------------------

def _http_error(code, body):
    if isinstance(body, (dict, list)):
        raw = json.dumps(body).encode("utf-8")
    else:
        raw = str(body).encode("utf-8")
    return urllib.error.HTTPError("https://api.example", code, "err", {}, io.BytesIO(raw))


class TestCloudBrainErrorMapping(unittest.TestCase):
    def test_deepseek_402_is_balance_not_key(self):
        from connectors.cloud_brain import _provider_error_message
        msg = _provider_error_message(
            "deepseek", _http_error(402, {"error": {"message": "Insufficient Balance"}}))
        self.assertIn("out of balance", msg.lower())
        self.assertIn("add funds", msg.lower())
        self.assertNotIn("key not valid", msg.lower())
        self.assertNotIn("check your key", msg.lower())

    def test_402_without_body_still_names_balance(self):
        from connectors.cloud_brain import _provider_error_message
        msg = _provider_error_message("openai", _http_error(402, "not json"))
        self.assertIn("out of balance", msg.lower())

    def test_401_is_invalid_key(self):
        from connectors.cloud_brain import _provider_error_message
        msg = _provider_error_message(
            "openai", _http_error(401, {"error": {"message": "Incorrect API key provided"}}))
        self.assertIn("API key not valid", msg)

    def test_403_is_forbidden_not_invalid_key(self):
        from connectors.cloud_brain import _provider_error_message
        msg = _provider_error_message(
            "anthropic", _http_error(403, {"error": {"message": "Permission denied for this model"}}))
        self.assertIn("forbidden", msg.lower())
        self.assertNotIn("API key not valid", msg)

    def test_no_pip_homework_in_cloud_brain(self):
        self.assertNotIn("pip install", _read("connectors/cloud_brain.py"))


# ----------------------------------------------------------------------
# Local TTS offline gating + failure reporting (C8)
# ----------------------------------------------------------------------

class TestTTSOfflineGate(unittest.TestCase):
    def _engine(self, **cfg):
        from audio.local_tts import LocalTTSEngine
        base = {"tts_engine": "auto", "tts_voice": "en_US-lessac-medium",
                "tts_allow_cloud_fallback": True, "tts_auto_fallback": True,
                "piper_path": "piper"}
        base.update(cfg)
        return LocalTTSEngine(base)

    def test_offline_auto_never_candidates_edge_and_never_probes(self):
        engine = self._engine(offline_mode=True)
        with patch.object(engine, "check_internet_connection",
                          side_effect=AssertionError("probe egressed")):
            self.assertEqual(engine.get_candidate_engines(), ["local_piper"])

    def test_offline_probe_itself_is_gated(self):
        engine = self._engine(offline_mode=True)
        with patch("audio.local_tts.socket.socket",
                   side_effect=AssertionError("socket egressed")):
            self.assertFalse(engine.check_internet_connection())

    def test_offline_edge_engine_reports_why_it_cannot_speak(self):
        engine = self._engine(tts_engine="edge_tts", tts_auto_fallback=False,
                              offline_mode=True)
        self.assertEqual(engine.get_candidate_engines(), [])
        ok = engine.speak_text("Hello there, this is a test.")
        self.assertFalse(ok)
        status = engine.get_last_speech_status()
        self.assertFalse(status["spoken"])
        self.assertIn("Offline Mode is on", status["reason"])
        self.assertEqual(engine.last_failure_reason, status["reason"])

    def test_offline_edge_is_engine_unavailable(self):
        engine = self._engine(offline_mode=True)
        self.assertFalse(engine.is_engine_available("edge_tts"))

    def test_online_auto_offers_local_first_edge_as_opted_in_fallback(self):
        # V2 (Dec 27, 2026 re-audit): "auto" is LOCAL-first — the
        # cloud voice is tried only after local, and only because
        # this engine's config opted into the cloud fallback. The
        # old pin asserted cloud-first; that order was the bug.
        engine = self._engine()
        with patch.object(engine, "_offline_mode_enabled", return_value=False), \
             patch.object(engine, "check_internet_connection", return_value=True):
            self.assertEqual(engine.get_candidate_engines(), ["local_piper", "edge_tts"])

    def test_speech_failure_reason_is_caller_visible(self):
        engine = self._engine(tts_engine="local_piper", tts_voice="en-US-JennyNeural",
                              tts_allow_cloud_fallback=False)
        with patch.object(engine, "is_engine_available", return_value=True):
            ok = engine.speak_text("Hello there, testing failure reporting.")
        self.assertFalse(ok)
        status = engine.get_last_speech_status()
        self.assertFalse(status["spoken"])
        self.assertIn("Piper voice model", status["reason"])
        self.assertTrue(engine.last_failure_reason)


# ----------------------------------------------------------------------
# Memory summarization
# ----------------------------------------------------------------------

class _SummaryClient:
    def __init__(self, fail=False, error_string=False):
        self.calls = []
        self.fail = fail
        self.error_string = error_string

    def generate_content(self, prompt, system_instruction=None, model=None):
        self.calls.append(model)
        if self.fail:
            raise RuntimeError("summary-boom")
        if self.error_string:
            return "Error: model exploded"
        return "A concise running summary of the conversation so far."

    def get_embedding(self, text):
        return None


class TestMemorySummarization(unittest.TestCase):
    def _manager(self, client, **kw):
        import tempfile
        from memory.manager import MemoryManager
        tmp = tempfile.mkdtemp()
        mgr = MemoryManager(memory_file=os.path.join(tmp, "agent_memory.json"),
                            max_context_turns=10, client=client, **kw)
        return mgr

    def _fill(self, mgr, n_unpinned=15):
        mgr.short_term_context = [
            {"speaker": "user", "text": f"turn {i}", "pinned": False}
            for i in range(n_unpinned)
        ]

    def test_summarization_uses_resolved_model(self):
        client = _SummaryClient()
        mgr = self._manager(client, summary_model="llama3.1:8b")
        self._fill(mgr)
        mgr.compress_context()
        self.assertEqual(client.calls, ["llama3.1:8b"])
        self.assertIn("running summary", mgr.summary)
        self.assertEqual(len(mgr.short_term_context), 10)

    def test_summarization_error_keeps_older_context(self):
        client = _SummaryClient(fail=True)
        mgr = self._manager(client)
        self._fill(mgr)
        before = list(mgr.short_term_context)
        mgr.compress_context()
        self.assertEqual(mgr.short_term_context, before)
        self.assertEqual(mgr.summary, "")
        self.assertIn("summary-boom", mgr.last_compression_error)

    def test_summarization_error_string_keeps_older_context(self):
        client = _SummaryClient(error_string=True)
        mgr = self._manager(client)
        self._fill(mgr)
        mgr.compress_context()
        self.assertEqual(len(mgr.short_term_context), 15)
        self.assertTrue(mgr.last_compression_error)


# ----------------------------------------------------------------------
# Installer / config / bats (static pins)
# ----------------------------------------------------------------------

class TestInstallerFreshClone(unittest.TestCase):
    def test_iss_packages_no_lumin_exe(self):
        iss = _read("installer/lumin.iss")
        self.assertNotIn("..\\Lumin.exe", iss)
        self.assertIn('#define MyAppExeName "start_app.bat"', iss)

    def test_every_iss_source_exists_in_repo(self):
        iss = _read("installer/lumin.iss")
        missing = []
        for m in re.finditer(r'Source:\s*"([^"]+)"', iss):
            rel = m.group(1).replace("..\\", "").replace("\\", "/")
            if "*" in rel:
                rel = rel.split("*")[0].rstrip("/")
                if rel and not os.path.isdir(os.path.join(REPO, rel)):
                    missing.append(rel)
            elif not os.path.exists(os.path.join(REPO, rel)):
                missing.append(rel)
        self.assertEqual(missing, [], f"installer packages files a fresh clone lacks: {missing}")

    def test_iss_has_ollama_and_vcpp_prereq_checks(self):
        iss = _read("installer/lumin.iss")
        self.assertIn("OllamaPresent", iss)
        self.assertIn("VcRuntimePresent", iss)
        self.assertIn("InitializeSetup", iss)
        self.assertIn("FATAL_OLLAMA", iss)

    def test_build_installer_script_exists_and_is_crlf(self):
        path = os.path.join(REPO, "installer", "build_installer.bat")
        self.assertTrue(os.path.exists(path))
        data = open(path, "rb").read()
        self.assertEqual(data.count(b"\n") - data.count(b"\r\n"), 0)

    def test_post_install_marks_missing_ollama_and_vcpp(self):
        bat = _read("installer/post_install.bat")
        self.assertIn("FATAL_OLLAMA", bat)
        self.assertIn("FATAL_VCRUNTIME", bat)
        self.assertIn("vcruntime140.dll", bat)
        self.assertNotIn("deterministic tool / offline mode", bat)

    def test_install_windows_checks_vcpp(self):
        bat = _read("install_windows.bat")
        self.assertIn("vcruntime140.dll", bat)
        self.assertIn("Microsoft.VCRedist", bat)

    def test_bats_are_crlf(self):
        for rel in ("start_app.bat", "stop_app.bat", "install_windows.bat",
                    "start_agent.bat", "installer/post_install.bat"):
            data = open(os.path.join(REPO, rel), "rb").read()
            self.assertEqual(data.count(b"\n") - data.count(b"\r\n"), 0, rel)


class TestBatScopingAndIdentity(unittest.TestCase):
    def test_start_app_kill_is_scoped_and_port_is_verified(self):
        bat = _read("start_app.bat")
        self.assertIn("Get-NetTCPConnection", bat)
        self.assertIn("<title>LUMIN</title>", bat)
        self.assertIn(":notlumin", bat)
        # The old unscoped kill lines must be gone.
        self.assertNotIn("Where-Object { $_.CommandLine -like '*server.js*' } | ForEach-Object", bat)
        self.assertNotIn("Where-Object { $_.CommandLine -like '*agent.py*' } | ForEach-Object", bat)

    def test_stop_app_kill_is_scoped(self):
        bat = _read("stop_app.bat")
        self.assertIn("Get-NetTCPConnection", bat)
        self.assertIn("$proj", bat)
        self.assertNotIn("Where-Object { $_.CommandLine -like '*server.js*' } | ForEach-Object", bat)


class TestExampleConfigAndRequirements(unittest.TestCase):
    def test_example_tts_defaults_match_code_defaults(self):
        cfg = json.loads(_read("agent_config.example.json"))
        # Code defaults: LocalTTSEngine.__init__ and core/agent.py's
        # TTS refresh (engine "auto", voice en_US-lessac-medium,
        # cloud fallback FALSE — local-first, cloud only as an
        # opted-in fallback; Dec 27, 2026 re-audit V2 reverted the
        # round that flipped the example to True to match a
        # cloud-first code default — auto fallback True).
        self.assertEqual(cfg["tts_engine"], "auto")
        self.assertEqual(cfg["tts_voice"], "en_US-lessac-medium")
        self.assertIs(cfg["tts_allow_cloud_fallback"], False)
        self.assertIs(cfg["tts_auto_fallback"], True)
        self.assertIn("offline_mode", cfg)
        self.assertIs(cfg["offline_mode"], False)

    def test_every_example_key_is_read_somewhere(self):
        cfg = json.loads(_read("agent_config.example.json"))
        corpus = []
        for root, dirs, files in os.walk(REPO):
            dirs[:] = [d for d in dirs if d not in ("node_modules", "dist", ".git", "__pycache__", "tests")]
            for fn in files:
                if fn.endswith((".py", ".js", ".ts", ".tsx")):
                    corpus.append(_read(os.path.relpath(os.path.join(root, fn), REPO)))
        blob = "\n".join(corpus)
        dead = [k for k in cfg if f'"{k}"' not in blob and f"'{k}'" not in blob]
        self.assertEqual(dead, [], f"example config keys nothing reads: {dead}")

    def test_opencv_declared_and_imported(self):
        req = _read("requirements.txt")
        self.assertIn("opencv-python", req)
        self.assertIn("import cv2", _read("core/upload_pipeline.py"))


if __name__ == "__main__":
    unittest.main()
