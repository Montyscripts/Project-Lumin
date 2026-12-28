"""
LUMIN Resource Governor System.
Monitors system hardware (RAM, VRAM, CPU load), maps system profiles to model constraints,
max context lengths, heavy tool concurrency, vision capabilities, and large file structural mapping.
Forces dynamic fallbacks when measured free memory is low.
"""

import json
import os
import re
import shutil
import platform
import subprocess
import time
import urllib.request
from typing import Dict, Any, List, Tuple, Optional
from core.diagnostics import get_logger

logger = get_logger("resource_governor")

# How long sampled metrics stay fresh. The governor used to sample
# once at startup and never again, so RAM/VRAM pressure readings were
# frozen for the whole session (Dec 27, 2026 deep audit). Policy
# consultations re-sample when the last sample is older than this.
RESAMPLE_TTL_SECONDS = 30.0

# Q4-quantized weights run ~0.55-0.65 GB per billion parameters once
# KV cache / runtime overhead is included. 0.6 is the planning figure
# for name-parsed sizes: a 70B model is ~42GB, never the 4.9GB of its
# 8B sibling entry.
GB_PER_BILLION_PARAMS_Q4 = 0.6

_PARAM_COUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*b\b", re.IGNORECASE)


def parse_param_count_billions(model_name: str) -> Optional[float]:
    """Parameter count (billions) encoded in a model tag/name, e.g.
    ``llama3.1:70b`` → 70.0, ``qwen2.5:32b`` → 32.0. Looks at the tag
    (after ``:``) first, then the whole name. Returns None when the
    name carries no parameter count."""
    if not model_name:
        return None
    name = str(model_name).lower()
    tag = name.split(":", 1)[1] if ":" in name else ""
    for text in (tag, name):
        m = _PARAM_COUNT_RE.search(text)
        if m:
            try:
                val = float(m.group(1))
            except ValueError:
                continue
            if 0.5 <= val <= 1000:
                return val
    return None


def estimate_model_size_gb(model_name: str, metadata: Optional[Dict[str, Any]] = None) -> float:
    """Best available on-disk size estimate (GB) for a model.

    Resolution order (Dec 27, 2026 deep audit — the old lookup keyed
    on the family name only, so ``llama3.1:70b`` inherited the 8B
    entry's 4.9GB and waved through every cap):
    1. Real size from Ollama metadata (``size`` bytes from /api/tags
       or /api/show, or an explicit ``size_gb``).
    2. Exact entry in MODEL_SIZE_GB.
    3. A parameter-count estimate when the tag names a LARGE model
       (>= 20B): params x ~0.6GB at Q4. This is the case the family
       lookup catastrophically under-counts (a 70B is not 4.9GB).
    4. Family entry in MODEL_SIZE_GB.
    5. UNKNOWN_MODEL_SIZE_GB — the shared unknown default.
    """
    if metadata:
        size_bytes = metadata.get("size") or metadata.get("size_bytes")
        if isinstance(size_bytes, (int, float)) and size_bytes > 0:
            return round(float(size_bytes) / (1024 ** 3), 1)
        size_gb = metadata.get("size_gb")
        if isinstance(size_gb, (int, float)) and size_gb > 0:
            return round(float(size_gb), 1)
        param_size = metadata.get("parameter_size") or (
            (metadata.get("details") or {}).get("parameter_size")
            if isinstance(metadata.get("details"), dict) else None
        )
        if param_size:
            m = _PARAM_COUNT_RE.search(str(param_size))
            if m:
                return round(float(m.group(1)) * GB_PER_BILLION_PARAMS_Q4, 1)

    name = (model_name or "").strip()
    if name in MODEL_SIZE_GB:
        return MODEL_SIZE_GB[name]

    params = parse_param_count_billions(name)
    if params is not None and params >= 20.0:
        return round(params * GB_PER_BILLION_PARAMS_Q4, 1)

    mod_key = name.lower().split(":")[0]
    if mod_key in MODEL_SIZE_GB:
        return MODEL_SIZE_GB[mod_key]
    return UNKNOWN_MODEL_SIZE_GB

try:
    import psutil
    PSUTIL_OK = True
except ImportError:
    PSUTIL_OK = False

# Assumed on-disk size (GB) for a model whose name is not in MODEL_SIZE_GB.
# ONE shared constant: the governor, the model manager, and the missing-model
# info path must all agree, and the conservative direction is to assume the
# model is LARGER (a size cap that under-estimates lets an oversized model
# through on exactly the low-end machines the caps protect).
UNKNOWN_MODEL_SIZE_GB = 3.0

MODEL_SIZE_GB = {
    "llama3.2:3b":           2.0,
    "phi4-mini":             2.5,
    "gemma3:4b":             2.5,
    "gemma4:e4b":            3.2,
    "gemma4:12b":            8.0,
    "gemma4":                4.0,
    "mistral:7b":            4.1,
    "qwen2.5:7b":            4.5,
    "llava:7b":              4.5,
    "qwen2.5-coder:7b":      4.7,
    "codegemma:7b":          5.0,
    "qwen2.5vl:7b":          4.7,
    "minicpm-v:8b":          5.5,
    "minicpm-v":             5.5,
    "llama3.1:8b":           4.9,
    "llama3.1":              4.9,
    "dolphin3":              4.9,
    "dolphin3:latest":       4.9,
    "dolphin-llama3:8b":     4.9,
    "dolphin-mistral:7b-v2.6-dpo-laser": 4.1,
}

SYSTEM_CLASS_CAPS = {
    "Workstation Class": {
        "max_model_size_gb": 20.0,
        "max_context_length": 32768,
        "max_concurrent_heavy_tools": 4,
        "vision_permitted": True,
        "large_structural_mapping_permitted": True,
        "gpu_acceleration_permitted": True,
    },
    "High-End Desktop Class": {
        "max_model_size_gb": 10.0,
        "max_context_length": 16384,
        "max_concurrent_heavy_tools": 2,
        "vision_permitted": True,
        "large_structural_mapping_permitted": True,
        "gpu_acceleration_permitted": True,
    },
    "Mid-End Desktop Class": {
        "max_model_size_gb": 5.0,
        "max_context_length": 8192,
        "max_concurrent_heavy_tools": 1,
        "vision_permitted": True,
        "large_structural_mapping_permitted": True,
        "gpu_acceleration_permitted": True,
    },
    "Laptop / Low-Resource Class": {
        "max_model_size_gb": 3.0,
        "max_context_length": 4096,
        "max_concurrent_heavy_tools": 1,
        "vision_permitted": False,
        "large_structural_mapping_permitted": False,
        "gpu_acceleration_permitted": False,
    },
}

class ResourceGovernor:
    """
    Monitors host hardware resources and enforces dynamic capability & model constraints.
    Prevents Out-Of-Memory crashes, system thrashing, and silent failures by constraining
    model sizes, context lengths, concurrent heavy tools, vision/multimodal usage, and file mapping.
    """
    def __init__(self, config: Optional[Dict[str, Any]] = None, override_profile: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.override_profile = override_profile
        self.metrics: Dict[str, Any] = {}
        self.active_constraints: Dict[str, Any] = {}
        self._last_sample_time = 0.0
        self._ollama_size_cache: Dict[str, float] = {}
        self._ollama_size_cache_time = 0.0
        self._ollama_size_fetch_failed = False
        self.sample_resources()

    def set_override_profile(self, profile: Optional[Dict[str, Any]]):
        """Sets a mock hardware profile for testing or profiling."""
        self.override_profile = profile
        self.sample_resources()

    def sample_resources(self) -> Dict[str, Any]:
        """Samples hardware profile and updates dynamic operational constraints."""
        if self.override_profile:
            hw = dict(self.override_profile)
        else:
            hw = self._detect_hardware()

        self.metrics = hw
        self.active_constraints = self._evaluate_constraints(hw)
        self._last_sample_time = time.time()
        return self.metrics

    def refresh_if_stale(self, max_age_seconds: float = RESAMPLE_TTL_SECONDS) -> bool:
        """Re-sample when the last sample is older than the TTL.

        The governor used to sample once at startup and never again,
        so a model pull or a memory crunch mid-session never changed
        any policy. Policy consultations call this first; it is a
        no-op while the sample is fresh. Returns True when it
        re-sampled."""
        if (time.time() - self._last_sample_time) >= max_age_seconds:
            self.sample_resources()
            return True
        return False

    def _fetch_ollama_model_sizes(self) -> Dict[str, float]:
        """Real model sizes from Ollama's /api/tags (name -> GB).

        The tags payload carries each model's true on-disk ``size``
        in bytes — the ground truth the name table can only guess.
        Cached for the resample TTL; a failed fetch is remembered so
        policy checks do not stall on a dead daemon every call."""
        now = time.time()
        if self._ollama_size_cache and (now - self._ollama_size_cache_time) < RESAMPLE_TTL_SECONDS:
            return self._ollama_size_cache
        if self._ollama_size_fetch_failed and (now - self._ollama_size_cache_time) < RESAMPLE_TTL_SECONDS:
            return self._ollama_size_cache
        base_url = "http://localhost:11434"
        if isinstance(self.config, dict):
            base_url = str(self.config.get("ollama_base_url") or base_url).rstrip("/")
        try:
            req = urllib.request.Request(f"{base_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=0.7) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            sizes: Dict[str, float] = {}
            for entry in data.get("models", []) or []:
                name = entry.get("name")
                size = entry.get("size")
                if name and isinstance(size, (int, float)) and size > 0:
                    sizes[str(name)] = round(float(size) / (1024 ** 3), 1)
            self._ollama_size_cache = sizes
            self._ollama_size_fetch_failed = False
        except Exception as e:
            logger.debug(f"Ollama size lookup unavailable: {e}")
            self._ollama_size_fetch_failed = True
        self._ollama_size_cache_time = now
        return self._ollama_size_cache

    def resolve_model_size_gb(self, model_name: str, metadata: Optional[Dict[str, Any]] = None) -> float:
        """Size resolution for policy checks: explicit metadata →
        Ollama's real reported size → name-based estimate. The Ollama
        lookup is only consulted for models the static table does not
        know exactly (or whose tag names a large variant), so routine
        checks on table models stay offline and instant."""
        if metadata:
            return estimate_model_size_gb(model_name, metadata)
        params = parse_param_count_billions(model_name or "")
        if (model_name not in MODEL_SIZE_GB) or (params is not None and params >= 20.0):
            sizes = self._fetch_ollama_model_sizes()
            if model_name in sizes:
                return sizes[model_name]
        return estimate_model_size_gb(model_name)

    def _detect_hardware(self) -> Dict[str, Any]:
        """Detects CPU, RAM, GPU, VRAM, disk free space, and CPU load."""
        cpu_name = "Unknown CPU"
        try:
            cpu_name = platform.processor() or "Unknown CPU"
        except Exception:
            cpu_name = "Unknown CPU"

        os_name = f"{platform.system()} {platform.release()}"
        try:
            os_name = f"{platform.system()} {platform.release()}"
        except Exception:
            os_name = "Linux"

        hw = {
            "cpu_name": cpu_name,
            "cpu_cores": os.cpu_count() or 4,
            "cpu_load_pct": 0.0,
            "ram_total_gb": 16.0,
            "ram_available_gb": 8.0,
            "disk_free_gb": 50.0,
            "os": os_name,
            "gpu_name": "None",
            "gpu_vram_gb": 0.0,
            "vram_free_gb": 0.0,
            "cuda_available": False,
            "gpu_vendor": "none",
            "gpu_discrete": False,
        }

        if PSUTIL_OK:
            try:
                vm = psutil.virtual_memory()
                hw["ram_total_gb"] = round(vm.total / (1024**3), 1)
                hw["ram_available_gb"] = round(vm.available / (1024**3), 1)
                hw["cpu_load_pct"] = round(psutil.cpu_percent(interval=None), 1)
                total, used, free = shutil.disk_usage(".")
                hw["disk_free_gb"] = round(free / (1024**3), 1)
            except Exception as e:
                logger.debug(f"psutil sampling warning: {e}")

        # GPU detection via nvidia-smi query
        try:
            res = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False
            )
            if res.returncode == 0 and res.stdout.strip():
                line = res.stdout.strip().split('\n')[0]
                if ',' in line:
                    parts = line.split(',')
                    gpu_name = parts[0].strip()
                    try:
                        vram_total_mb = float(parts[1].strip())
                        vram_free_mb = float(parts[2].strip())
                        hw["gpu_name"] = gpu_name
                        hw["gpu_vram_gb"] = round(vram_total_mb / 1024.0, 1)
                        hw["vram_free_gb"] = round(vram_free_mb / 1024.0, 1)
                        hw["cuda_available"] = True
                        hw["gpu_vendor"] = "nvidia"
                        hw["gpu_discrete"] = True
                    except (ValueError, IndexError):
                        pass
        except Exception as e:
            logger.debug(f"nvidia-smi query failed: {e}")

        # Non-NVIDIA GPU detection (Dec 27, 2026 deep audit): the
        # governor used to be NVIDIA-only, so a strong AMD Radeon or
        # Intel Arc desktop read as "no GPU" and was classified
        # Laptop / Low-Resource with vision denied all session. Ollama
        # accelerates on ROCm/Vulkan/Metal too — capability is what
        # matters, not the vendor.
        if hw.get("gpu_name") in (None, "None"):
            for detector in (self._detect_gpu_windows_cim, self._detect_gpu_linux):
                try:
                    found = detector()
                except Exception as e:
                    logger.debug(f"GPU detection fallback failed: {e}")
                    found = None
                if found:
                    hw.update(found)
                    break

        return hw

    @staticmethod
    def _classify_gpu_name(gpu_name: str) -> Tuple[str, bool]:
        """(vendor, is_discrete) from a GPU display name. Integrated
        parts (Intel UHD/Iris integrated, AMD Vega/APU graphics) are
        not discrete; Radeon RX, Intel Arc, and GeForce/Quadro are."""
        low = (gpu_name or "").lower()
        if "nvidia" in low or "geforce" in low or "quadro" in low or "tesla" in low:
            return "nvidia", True
        if "radeon" in low or "amd" in low:
            discrete = ("rx " in low or "rx\t" in low or low.rstrip().endswith("rx")
                        or "radeon pro" in low or "instinct" in low)
            return "amd", discrete
        if "intel" in low:
            discrete = "arc" in low
            return "intel", discrete
        if "apple" in low:
            return "apple", True
        return "unknown", False

    def _detect_gpu_windows_cim(self) -> Optional[Dict[str, Any]]:
        """Windows GPU detection via CIM Win32_VideoController —
        vendor-neutral, covers AMD Radeon and Intel Arc machines that
        have no nvidia-smi."""
        if platform.system() != "Windows":
            return None
        ps = (
            "Get-CimInstance Win32_VideoController | "
            "Select-Object -First 4 Name,AdapterRAM | ConvertTo-Json -Compress"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=5, check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None
        data = json.loads(res.stdout)
        entries = data if isinstance(data, list) else [data]
        best: Optional[Dict[str, Any]] = None
        for entry in entries:
            name = str(entry.get("Name") or "").strip()
            if not name:
                continue
            vendor, discrete = self._classify_gpu_name(name)
            vram_gb = 0.0
            try:
                ram_bytes = float(entry.get("AdapterRAM") or 0)
                vram_gb = round(ram_bytes / (1024 ** 3), 1)
            except (TypeError, ValueError):
                pass
            candidate = {
                "gpu_name": name,
                "gpu_vram_gb": vram_gb,
                "vram_free_gb": vram_gb,
                "gpu_vendor": vendor,
                "gpu_discrete": discrete,
                "cuda_available": vendor == "nvidia",
            }
            # Prefer a discrete card over an integrated one when both
            # are present (common on AMD/Intel laptops and desktops).
            if best is None or (discrete and not best.get("gpu_discrete")):
                best = candidate
        return best

    def _detect_gpu_linux(self) -> Optional[Dict[str, Any]]:
        """Linux GPU detection via lspci, with a sysfs vendor fallback
        (0x1002 AMD, 0x8086 Intel, 0x10de NVIDIA)."""
        if platform.system() != "Linux":
            return None
        try:
            res = subprocess.run(
                ["lspci"], capture_output=True, text=True, timeout=3, check=False,
            )
            if res.returncode == 0 and res.stdout:
                for line in res.stdout.splitlines():
                    if "VGA compatible controller" in line or "3D controller" in line or "Display controller" in line:
                        name = line.split(":", 2)[-1].strip()
                        vendor, discrete = self._classify_gpu_name(name)
                        if vendor != "unknown":
                            return {
                                "gpu_name": name,
                                "gpu_vram_gb": 0.0,
                                "vram_free_gb": 0.0,
                                "gpu_vendor": vendor,
                                "gpu_discrete": discrete,
                                "cuda_available": vendor == "nvidia",
                            }
        except Exception as e:
            logger.debug(f"lspci GPU detection failed: {e}")
        # sysfs fallback: PCI vendor IDs under the DRM subsystem.
        vendor_ids = {"0x1002": "amd", "0x8086": "intel", "0x10de": "nvidia"}
        try:
            drm_dir = "/sys/class/drm"
            for entry in sorted(os.listdir(drm_dir)):
                vendor_file = os.path.join(drm_dir, entry, "device", "vendor")
                if not os.path.isfile(vendor_file):
                    continue
                with open(vendor_file, "r", encoding="utf-8") as f:
                    vid = f.read().strip().lower()
                if vid in vendor_ids:
                    vendor = vendor_ids[vid]
                    return {
                        "gpu_name": f"{vendor.upper()} GPU (sysfs)",
                        "gpu_vram_gb": 0.0,
                        "vram_free_gb": 0.0,
                        "gpu_vendor": vendor,
                        # A vendor ID alone cannot prove discrete;
                        # classification weighs RAM/CPU as well.
                        "gpu_discrete": False,
                        "cuda_available": vendor == "nvidia",
                    }
        except Exception as e:
            logger.debug(f"sysfs GPU detection failed: {e}")
        return None

    def classify_system_class(self, hw: Optional[Dict[str, Any]] = None) -> str:
        """Classifies system class based on total capability.

        Any real discrete GPU counts — NVIDIA, AMD Radeon, Intel Arc
        (Dec 27, 2026 deep audit: classification used to key on
        VRAM-from-nvidia-smi only, so strong AMD/Intel desktops landed
        in Laptop / Low-Resource and lost vision for the whole
        session). A discrete GPU whose VRAM could not be read still
        lifts the class when RAM and CPU are desktop-grade, because
        Ollama runs vision models on system RAM as well."""
        profile = hw or self.metrics
        ram = profile.get("ram_total_gb", 16.0)
        vram = profile.get("gpu_vram_gb", 0.0)
        cores = profile.get("cpu_cores", 4) or 4

        gpu_name = profile.get("gpu_name", "None")
        discrete = profile.get("gpu_discrete")
        if discrete is None:
            _, discrete = self._classify_gpu_name(str(gpu_name or ""))
        has_discrete_gpu = bool(discrete) or vram >= 4.0

        if vram >= 12.0 and ram >= 64.0:
            return "Workstation Class"
        if has_discrete_gpu and ram >= 64.0 and cores >= 12:
            return "Workstation Class"
        if vram >= 8.0 and ram >= 32.0:
            return "High-End Desktop Class"
        if has_discrete_gpu and ram >= 32.0 and cores >= 8:
            return "High-End Desktop Class"
        if vram >= 4.0 and ram >= 16.0:
            return "Mid-End Desktop Class"
        if has_discrete_gpu and ram >= 16.0:
            return "Mid-End Desktop Class"
        if ram >= 32.0 and cores >= 8:
            # Strong CPU/RAM desktop with no detectable GPU: not a
            # low-resource laptop — vision models run on CPU/RAM.
            return "Mid-End Desktop Class"
        return "Laptop / Low-Resource Class"

    def _evaluate_constraints(self, hw: Dict[str, Any]) -> Dict[str, Any]:
        """Calculates dynamic operational limits based on system class and real-time measurements."""
        sys_class = self.classify_system_class(hw)
        base = dict(SYSTEM_CLASS_CAPS.get(sys_class, SYSTEM_CLASS_CAPS["Laptop / Low-Resource Class"]))

        ram_free = hw.get("ram_available_gb", 8.0)
        cpu_load = hw.get("cpu_load_pct", 0.0)
        vram_free = hw.get("vram_free_gb", hw.get("gpu_vram_gb", 0.0))
        has_cuda = hw.get("cuda_available", False)
        # Any real GPU accelerates Ollama (CUDA, ROCm, Vulkan, Metal) —
        # not just NVIDIA. A discrete AMD/Intel card counts even when
        # its VRAM could not be read.
        gpu_discrete = hw.get("gpu_discrete")
        if gpu_discrete is None:
            _, gpu_discrete = self._classify_gpu_name(str(hw.get("gpu_name") or ""))
        has_gpu = bool(has_cuda or gpu_discrete or hw.get("gpu_vram_gb", 0.0) > 0)

        overrides = []

        # RAM-based model cap (CPU path): Ollama loads the whole model into
        # system RAM, so a machine with plenty of free RAM can run much larger
        # models than its GPU-less class cap suggests. Allow 40% of currently
        # free RAM, capped at 12GB: a 32GB machine with 23.7GB free allows
        # ~9.5GB models, while a genuinely low-RAM machine stays capped.
        # The low-RAM fallbacks below can still clamp this back down.
        ram_cap_gb = max(2.0, min(ram_free * 0.4, 12.0))
        if ram_cap_gb > base["max_model_size_gb"]:
            overrides.append(
                f"RAM-BASED CAP: {ram_free}GB free RAM allows models up to "
                f"{round(ram_cap_gb, 1)}GB on CPU (class cap was "
                f"{base['max_model_size_gb']}GB)."
            )
            base["max_model_size_gb"] = round(ram_cap_gb, 1)

        # Forced Low-Memory / High CPU Load Fallback Logic:
        if ram_free < 3.0 or cpu_load > 90.0:
            base["max_model_size_gb"] = min(base["max_model_size_gb"], 3.0)
            base["max_context_length"] = min(base["max_context_length"], 2048)
            base["max_concurrent_heavy_tools"] = 0
            base["vision_permitted"] = False
            base["large_structural_mapping_permitted"] = False
            overrides.append("CRITICAL LOW RAM / HIGH CPU: Model size forced <= 3.0GB, Context=2048, Heavy tools/Vision disabled")

        elif ram_free < 5.0:
            base["max_model_size_gb"] = min(base["max_model_size_gb"], 3.0)
            base["max_context_length"] = min(base["max_context_length"], 4096)
            base["max_concurrent_heavy_tools"] = min(base["max_concurrent_heavy_tools"], 1)
            base["vision_permitted"] = False
            base["large_structural_mapping_permitted"] = False
            overrides.append("LOW RAM (<5.0GB): Model size cap 3.0GB, Context=4096, Vision/Large Mapping disabled")

        if not has_gpu:
            base["gpu_acceleration_permitted"] = False
            if ram_free < 8.0:
                base["vision_permitted"] = False
                overrides.append("NO GPU / LOW VRAM + RAM < 8GB: Vision models disabled to prevent system thrashing")
        elif vram_free and vram_free < 2.0 and ram_free < 8.0:
            base["gpu_acceleration_permitted"] = False
            base["vision_permitted"] = False
            overrides.append("LOW VRAM + RAM < 8GB: Vision models disabled to prevent system thrashing")

        base["system_class"] = sys_class
        base["active_overrides"] = overrides
        return base

    def is_model_allowed(self, model_name: str, metadata: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
        """Checks if a model name is permitted under current resource constraints.

        Size comes from resolve_model_size_gb: Ollama's real reported
        size when available, otherwise the name-based estimate — a
        70B tag no longer inherits its 8B family entry's 4.9GB."""
        self.refresh_if_stale()
        if not model_name:
            return True, "Default model"

        size_gb = self.resolve_model_size_gb(model_name, metadata)

        cap_gb = self.active_constraints.get("max_model_size_gb", 3.0)
        if size_gb > cap_gb:
            return False, f"Model '{model_name}' size ({size_gb}GB) exceeds current resource cap ({cap_gb}GB)."
        return True, f"Model '{model_name}' size ({size_gb}GB) is within resource cap ({cap_gb}GB)."

    def filter_allowed_models(self, candidate_models: List[str]) -> List[str]:
        """Filters a list of candidate models to those allowed under current constraints."""
        allowed = []
        for m in candidate_models:
            ok, _ = self.is_model_allowed(m)
            if ok:
                allowed.append(m)
        return allowed

    def get_max_context_length(self) -> int:
        """Returns maximum allowed context length (num_ctx)."""
        self.refresh_if_stale()
        return int(self.active_constraints.get("max_context_length", 4096))

    def is_feature_permitted(self, feature_name: str) -> Tuple[bool, str]:
        """Checks if high-cost feature is permitted ('vision', 'heavy_tools', 'large_structural_mapping', 'gpu_acceleration')."""
        self.refresh_if_stale()
        if feature_name == "vision":
            permitted = self.active_constraints.get("vision_permitted", False)
            reason = "Vision permitted" if permitted else "Vision disabled due to resource constraints (low RAM/VRAM or Laptop class)."
            return permitted, reason
        elif feature_name == "heavy_tools":
            max_tools = self.active_constraints.get("max_concurrent_heavy_tools", 0)
            permitted = max_tools > 0
            reason = f"Max heavy tools = {max_tools}" if permitted else "Heavy tools disabled due to severe RAM/CPU constraints."
            return permitted, reason
        elif feature_name == "large_structural_mapping":
            permitted = self.active_constraints.get("large_structural_mapping_permitted", False)
            reason = "Large structural mapping permitted" if permitted else "Large file structural mapping disabled to prevent memory pressure."
            return permitted, reason
        elif feature_name == "gpu_acceleration":
            permitted = self.active_constraints.get("gpu_acceleration_permitted", False)
            reason = "GPU acceleration active" if permitted else "GPU acceleration disabled (CPU-only path active)."
            return permitted, reason
        return True, "Feature permitted"

    def get_governance_report(self) -> str:
        """Generates a human-readable diagnostic capability and constraint report."""
        self.sample_resources()
        hw = self.metrics
        c = self.active_constraints

        lines = [
            "=== LUMIN Resource Governor Matrix ===",
            f"• System Class: {c.get('system_class', 'Unknown')}",
            f"• Measured Specs: RAM: {hw.get('ram_available_gb', 0)}GB free / {hw.get('ram_total_gb', 0)}GB total | GPU: {hw.get('gpu_name', 'None')} ({hw.get('gpu_vram_gb', 0)}GB VRAM) | CPU Load: {hw.get('cpu_load_pct', 0)}%",
            f"• Model Size Cap: {c.get('max_model_size_gb', 3.0)} GB",
            f"• Max Context Length: {c.get('max_context_length', 4096)} tokens",
            f"• Max Concurrent Heavy Tools: {c.get('max_concurrent_heavy_tools', 1)}",
            "• Feature Policies:",
            f"  - Vision / Multimodal: {'✅ PERMITTED' if c.get('vision_permitted') else '❌ DISABLED'}",
            f"  - Large File Structural Mapping: {'✅ PERMITTED' if c.get('large_structural_mapping_permitted') else '❌ DISABLED'}",
            f"  - GPU Acceleration: {'✅ ACTIVE' if c.get('gpu_acceleration_permitted') else '❌ OFF (CPU-only path)'}"
        ]

        overrides = c.get("active_overrides", [])
        if overrides:
            lines.append("• Active Resource Overrides / Fallbacks:")
            for ov in overrides:
                lines.append(f"  ⚠️ {ov}")

        return "\n".join(lines)
