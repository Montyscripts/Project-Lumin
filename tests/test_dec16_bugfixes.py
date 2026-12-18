"""
Regression tests for the Dec 16, 2026 live-test bug round:

1. A Cloud Brain lock ("cloud_brain:gemini") must NEVER reach Ollama
   pull/install logic — it routes to the cloud brain connector only.
   The lock once flowed into the router's auto-pull, which tried to
   download a model literally named "cloud_brain:gemini" and showed
   The user Ollama's raw manifest error.
2. Sandbox status must never be emitted as an agent response: the
   Settings sync command applies silently ("[META]" only, which the
   client drops entirely — not displayed, not spoken).
3. A combined lookup ("look up current time date and weather in
   denver") must answer ALL parts in one response.
4. Weather-dependent questions ("Should I bring a coat to work
   tonight?") must be grounded in the weather connector's real data,
   not the model's own numbers.
"""

import os
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from core.agent import LuminAgent
from core.model_manager import ModelManager
from core.profile import ProfileService
from core.router import IntentRouter


FAKE_CURRENT = {
    "success": True,
    "data": {
        "current": {
            "temperature_2m": 52.0,
            "apparent_temperature": 49.0,
            "weather_code": 0,
            "wind_speed_10m": 8,
            "relative_humidity_2m": 40,
        }
    },
}
FAKE_GEOCODE = {
    "success": True,
    "data": {"latitude": 39.74, "longitude": -104.99, "place": "Denver, CO"},
}


def _fake_weather_tool(tool_name, arguments):
    if tool_name == "geocode_place":
        return dict(FAKE_GEOCODE)
    if tool_name == "get_current_weather":
        return dict(FAKE_CURRENT)
    return {"success": False, "error": True, "message": "nope"}


class _AgentCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.agent.local_models = [
            "llama3.1:8b", "llama3.2:3b", "dolphin3", "qwen2.5-coder:7b"]

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)


class TestCloudLockNeverPulls(_AgentCase):
    def setUp(self):
        super().setUp()
        self.router = IntentRouter(agent=self.agent)

    def test_router_cloud_lock_sets_lock_without_pull(self):
        self.agent.force_model = None
        with patch.object(self.agent, "auto_pull_model") as mock_pull:
            res = self.router.execute_application_command(
                "switch model to cloud_brain:gemini")
        self.assertEqual(self.agent.force_model, "cloud_brain:gemini")
        mock_pull.assert_not_called()
        self.assertNotIn("Auto-Pull", res)
        self.assertNotIn("Ollama", res.split(".")[0])
        self.assertIn("Cloud Brain", res)

    def test_router_provider_alias_lock_without_pull(self):
        self.agent.force_model = None
        with patch.object(self.agent, "auto_pull_model") as mock_pull:
            res = self.router.execute_application_command(
                "switch model to gemini")
        self.assertEqual(self.agent.force_model, "cloud_brain:gemini")
        mock_pull.assert_not_called()
        self.assertIn("Cloud Brain", res)

    def test_auto_pull_model_refuses_cloud_lock(self):
        with patch("core.agent.subprocess.Popen") as mock_popen:
            ok = self.agent.auto_pull_model("cloud_brain:gemini")
        self.assertFalse(ok)
        mock_popen.assert_not_called()

    def test_background_pull_refuses_cloud_lock(self):
        with patch("urllib.request.urlopen") as mock_open:
            res = self.agent._pull_model_background("cloud_brain:openai")
        mock_open.assert_not_called()
        self.assertIn("cloud provider", res)

    def test_model_manager_readiness_ignores_cloud_lock(self):
        mgr = ModelManager.__new__(ModelManager)
        mgr.config_path = os.path.join(self.temp_dir, "cfg.json")
        mgr.provider = None
        mgr.resource_governor = None
        with patch.object(ModelManager, "get_active_model_setting",
                          return_value="cloud_brain:gemini"), \
             patch.object(ModelManager, "list_installed_models",
                          return_value=["llama3.2:3b"]), \
             patch.object(ModelManager, "get_missing_model_info",
                          return_value=None):
            readiness = mgr.check_model_readiness()
        # Readiness is about the local fallback model, not the cloud.
        self.assertEqual(readiness["target_model"], "llama3.2:3b")
        self.assertTrue(readiness["is_installed"])
        self.assertFalse(readiness["needs_download_prompt"])


class TestSandboxStatusSilent(_AgentCase):
    def _patch_registry_config(self):
        store = {"unrestricted_mode": True}
        get = patch.object(self.agent.tool_registry, "_get_config",
                           side_effect=lambda: dict(store))
        save = patch.object(
            self.agent.tool_registry, "_save_config",
            side_effect=lambda cfg: store.update(cfg))
        return store, get, save

    def test_unrestricted_off_applies_silently(self):
        store, get, save = self._patch_registry_config()
        with get, save:
            res = self.agent._handle_meta_command("unrestricted off")
        self.assertEqual(res, "[META]")
        self.assertFalse(store["unrestricted_mode"])
        self.assertNotIn("sandbox", (res or "").lower())

    def test_repeated_sync_commands_stay_silent(self):
        # The dedupe guard: the Settings sync may fire more than once;
        # every repeat must emit nothing user-visible.
        store, get, save = self._patch_registry_config()
        with get, save:
            first = self.agent._handle_meta_command("unrestricted off")
            second = self.agent._handle_meta_command("unrestricted off")
        self.assertEqual(first, "[META]")
        self.assertEqual(second, "[META]")


class TestCombinedLookup(_AgentCase):
    def test_time_date_weather_all_answered(self):
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=_fake_weather_tool):
            res = self.agent._execute_single_intent(
                "look up current time date and weather in denver")
        self.assertIsNotNone(res)
        self.assertIn("current time is", res)
        self.assertIn("Today's date is", res)
        self.assertIn("52", res)  # the connector's real temperature
        self.assertIn("Denver", res)

    def test_time_only_still_short_circuits(self):
        res = self.agent._execute_single_intent("what time is it")
        self.assertIn("current time is", res)
        self.assertNotIn("Today's date is", res)


class TestWeatherDependentQuestions(_AgentCase):
    def setUp(self):
        super().setUp()
        # Place-less dependent questions ("Should I bring a coat…?")
        # take their place from the user's profile; state one here.
        ctx_dir = os.path.join(self.temp_dir, "lumin_context")
        os.makedirs(ctx_dir, exist_ok=True)
        with open(os.path.join(ctx_dir, "USER.md"), "w",
                  encoding="utf-8") as f:
            f.write("# USER.md\n\n## Identity\n"
                    "- **Name**: Alex Rivera, 34, Denver, Colorado\n")
        self.agent.profile_service = ProfileService(
            lambda: ctx_dir, name_provider=lambda: "LUMIN")

    def test_coat_question_is_a_weather_query(self):
        self.assertTrue(self.agent._is_weather_dependent_query(
            "Should I bring a coat to work tonight?"))
        self.assertTrue(self.agent._is_weather_query(
            "Should I bring a coat to work tonight?"))

    def test_coat_answer_uses_real_connector_data(self):
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=_fake_weather_tool):
            res = self.agent._handle_weather_query(
                "Should I bring a coat to work tonight?")
        self.assertIn("52", res)
        self.assertIn("coat", res.lower())
        self.assertIn("49", res)  # feels-like drives the advice

    def test_umbrella_answer_uses_real_connector_data(self):
        with patch.object(self.agent, "_call_weather_tool",
                          side_effect=_fake_weather_tool):
            res = self.agent._handle_weather_query(
                "Do I need an umbrella today?")
        self.assertIn("52", res)
        self.assertIn("umbrella", res.lower())

    def test_non_weather_gear_question_not_hijacked(self):
        # No weather context at all — stays a normal question.
        self.assertFalse(self.agent._is_weather_dependent_query(
            "Where can I buy a coat like the one in the movie?"))


if __name__ == "__main__":
    unittest.main()
