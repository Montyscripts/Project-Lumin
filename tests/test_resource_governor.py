"""
Unit tests for ResourceGovernor system using standard unittest framework.
Tests hardware sampling, system class classification, model size caps,
context limits, feature policy enforcement (vision, heavy tools, GPU acceleration),
and fallback model routing under low-RAM / no-GPU profiles.
"""

import unittest
from core.resource_governor import ResourceGovernor
from core.agent import LuminAgent

class TestResourceGovernor(unittest.TestCase):
    def test_high_end_profile(self):
        mock_high = {
            "cpu_name": "Intel Core i9-13900K",
            "cpu_cores": 24,
            "cpu_load_pct": 15.0,
            "ram_total_gb": 64.0,
            "ram_available_gb": 48.0,
            "disk_free_gb": 500.0,
            "os": "Linux 6.5.0",
            "gpu_name": "NVIDIA GeForce RTX 4090",
            "gpu_vram_gb": 24.0,
            "vram_free_gb": 20.0,
            "cuda_available": True
        }
        gov = ResourceGovernor(override_profile=mock_high)
        self.assertEqual(gov.classify_system_class(), "Workstation Class")

        # High-end profile allows large models and high context
        ok, _ = gov.is_model_allowed("qwen2.5-coder:7b")
        self.assertTrue(ok)

        self.assertGreaterEqual(gov.get_max_context_length(), 16384)
        
        vis_ok, _ = gov.is_feature_permitted("vision")
        self.assertTrue(vis_ok)

        tool_ok, _ = gov.is_feature_permitted("heavy_tools")
        self.assertTrue(tool_ok)

    def test_low_ram_profile(self):
        mock_low_ram = {
            "cpu_name": "Intel Core i5",
            "cpu_cores": 4,
            "cpu_load_pct": 85.0,
            "ram_total_gb": 8.0,
            "ram_available_gb": 2.5,  # < 3GB free -> critical fallback
            "disk_free_gb": 20.0,
            "os": "Windows 11",
            "gpu_name": "None",
            "gpu_vram_gb": 0.0,
            "vram_free_gb": 0.0,
            "cuda_available": False
        }
        gov = ResourceGovernor(override_profile=mock_low_ram)
        self.assertEqual(gov.classify_system_class(), "Laptop / Low-Resource Class")

        # Model cap forced to 3.0GB
        ok_small, _ = gov.is_model_allowed("llama3.2:3b")
        self.assertTrue(ok_small)

        ok_large, reason = gov.is_model_allowed("qwen2.5-coder:7b")
        self.assertFalse(ok_large)
        self.assertIn("exceeds current resource cap", reason)

        # Context length restricted to <= 2048
        self.assertLessEqual(gov.get_max_context_length(), 2048)

        # Vision and heavy tools disabled
        vis_ok, _ = gov.is_feature_permitted("vision")
        self.assertFalse(vis_ok)

        tool_ok, _ = gov.is_feature_permitted("heavy_tools")
        self.assertFalse(tool_ok)

    def test_no_gpu_profile(self):
        mock_no_gpu = {
            "cpu_name": "AMD Ryzen 5",
            "cpu_cores": 6,
            "cpu_load_pct": 30.0,
            "ram_total_gb": 16.0,
            "ram_available_gb": 6.0,
            "disk_free_gb": 100.0,
            "os": "Linux 6.1",
            "gpu_name": "None",
            "gpu_vram_gb": 0.0,
            "vram_free_gb": 0.0,
            "cuda_available": False
        }
        gov = ResourceGovernor(override_profile=mock_no_gpu)
        
        gpu_ok, _ = gov.is_feature_permitted("gpu_acceleration")
        self.assertFalse(gpu_ok)

    def test_high_ram_no_gpu_raises_model_cap(self):
        """A 32GB-RAM machine with no GPU can run 4-5GB models on CPU.

        Regression test for the Windows log: 23.7GB free RAM with no GPU was
        classed "Laptop / Low-Resource" and capped at 3.0GB, so a 4.7GB model
        warned on every turn even though it fits in RAM easily. The cap now
        accounts for free RAM.
        """
        mock_high_ram = {
            "cpu_name": "Intel Core i7-7700",
            "cpu_cores": 8,
            "cpu_load_pct": 10.0,
            "ram_total_gb": 32.0,
            "ram_available_gb": 23.7,
            "disk_free_gb": 126.5,
            "os": "Windows 11",
            "gpu_name": "None",
            "gpu_vram_gb": 0.0,
            "vram_free_gb": 0.0,
            "cuda_available": False
        }
        gov = ResourceGovernor(override_profile=mock_high_ram)

        # 4.7-4.9GB chat/code models fit in 23.7GB free RAM
        ok_coder, _ = gov.is_model_allowed("qwen2.5-coder:7b")
        self.assertTrue(ok_coder)
        ok_dolphin, _ = gov.is_model_allowed("dolphin3:latest")
        self.assertTrue(ok_dolphin)
        ok_llama, _ = gov.is_model_allowed("llama3.1:8b")
        self.assertTrue(ok_llama)
        self.assertGreaterEqual(gov.active_constraints["max_model_size_gb"], 4.9)

        # The cap is RAM-derived (~9.5GB here), not the 3.0GB class floor —
        # and it stays sane: it never exceeds 12GB from RAM alone.
        self.assertLessEqual(gov.active_constraints["max_model_size_gb"], 12.0)

    def test_nvidia_smi_detection_classifies_gpu_machine(self):
        """F1 (Dec 27 audit B1): GPU detection must actually run.

        Regression: _detect_hardware called subprocess.run without importing
        subprocess, so the NameError was swallowed and EVERY machine —
        including GPU desktops — classified as Laptop / Low-Resource.
        Mock a successful nvidia-smi and assert the GPU is seen and the
        class rises above Laptop.
        """
        from unittest import mock
        import core.resource_governor as rg

        fake_smi = mock.Mock(
            returncode=0,
            stdout="NVIDIA GeForce RTX 3060 Ti, 8192, 7000\n",
        )
        fake_psutil = mock.Mock()
        fake_psutil.virtual_memory.return_value = mock.Mock(
            total=32 * 1024**3, available=20 * 1024**3
        )
        fake_psutil.cpu_percent.return_value = 10.0

        with mock.patch.object(rg, "subprocess") as mock_sub, \
             mock.patch.object(rg, "psutil", fake_psutil, create=True), \
             mock.patch.object(rg, "PSUTIL_OK", True):
            mock_sub.run.return_value = fake_smi
            gov = ResourceGovernor()

        self.assertEqual(gov.metrics["gpu_name"], "NVIDIA GeForce RTX 3060 Ti")
        self.assertEqual(gov.metrics["gpu_vram_gb"], 8.0)
        self.assertTrue(gov.metrics["cuda_available"])
        self.assertEqual(gov.classify_system_class(), "High-End Desktop Class")
        vis_ok, _ = gov.is_feature_permitted("vision")
        self.assertTrue(vis_ok)

    def test_unknown_model_size_default_is_shared(self):
        """F6 (Dec 27 audit R3): one shared unknown-model size default.

        The governor, model metadata, and missing-model info used to assume
        3.0 / 3.0 / 2.0 GB respectively for an unrecognized model name.
        All three must now report UNKNOWN_MODEL_SIZE_GB.
        """
        from core.resource_governor import UNKNOWN_MODEL_SIZE_GB
        from core.model_manager import ModelManager

        mock_high = {
            "cpu_name": "Intel Core i9-13900K",
            "cpu_cores": 24,
            "cpu_load_pct": 15.0,
            "ram_total_gb": 64.0,
            "ram_available_gb": 48.0,
            "disk_free_gb": 500.0,
            "os": "Linux 6.5.0",
            "gpu_name": "NVIDIA GeForce RTX 4090",
            "gpu_vram_gb": 24.0,
            "vram_free_gb": 20.0,
            "cuda_available": True
        }
        gov = ResourceGovernor(override_profile=mock_high)
        _, reason = gov.is_model_allowed("my-custom-model:14b")
        self.assertIn(f"{UNKNOWN_MODEL_SIZE_GB}GB", reason)

        mgr = ModelManager(resource_governor=gov)
        meta = mgr.get_model_metadata("my-custom-model:14b")
        self.assertEqual(meta["approximate_size_gb"], UNKNOWN_MODEL_SIZE_GB)
        missing = mgr.get_missing_model_info("my-custom-model:14b")
        self.assertEqual(missing["size_gb"], UNKNOWN_MODEL_SIZE_GB)

    def test_agent_model_routing_with_resource_governor(self):
        agent = LuminAgent()

        # Mock low hardware profile on agent's governor
        mock_low = {
            "cpu_name": "Low-End CPU",
            "cpu_cores": 2,
            "cpu_load_pct": 50.0,
            "ram_total_gb": 8.0,
            "ram_available_gb": 2.0,  # low RAM
            "disk_free_gb": 10.0,
            "os": "Linux",
            "gpu_name": "None",
            "gpu_vram_gb": 0.0,
            "vram_free_gb": 0.0,
            "cuda_available": False
        }
        agent.resource_governor.set_override_profile(mock_low)
        agent.local_models = ["qwen2.5-coder:7b", "llama3.2:3b"]

        # When requesting a coding model under low RAM, large model qwen2.5-coder:7b must be rejected in favor of llama3.2:3b
        provider, chosen_model = agent._route_hybrid_model("coding", "write a python function")
        self.assertEqual(chosen_model, "llama3.2:3b")

        # Verify report contains active overrides
        report = agent.capabilities.get_summary_report()
        self.assertTrue("CRITICAL LOW RAM" in report or "LOW RAM" in report)


if __name__ == "__main__":
    unittest.main()
