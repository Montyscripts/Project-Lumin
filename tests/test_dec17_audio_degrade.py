"""Audio-stack degradation regression tests (Dec 17, 2026).

GitHub Actions' "Validate Python Backend Core" job failed at test
COLLECTION: 33 test files errored with the identical chain —

    test imports core.agent
      -> core/agent.py: import sounddevice as sd
        -> sounddevice initialises PortAudio at import time
          -> PortAudioError: 'PulseAudio_Initialize: Can't connect to server'

The CI runner is headless: it has no sound server at all. The import
guard in core/agent.py caught only (ImportError, OSError), and
PortAudioError is neither, so it escaped and killed the whole module
import. On any machine with a working audio stack (the user's Windows PC,
the dev VM) the import succeeds, which is why the local suite was
green while CI collected only 123 items and died.

The fix is a product fix, not a CI workaround: voice is an optional
capability, so ANY failure in the voice-import block degrades to
VOICE_STT_OK = False (text-only operation), and the terminal speak
path falls back to typing instead of looping on a dead microphone.

These tests force the CI condition artificially — a stub
``sounddevice.py`` that raises a PortAudioError at import time, placed
first on PYTHONPATH in a subprocess — so they pass on machines where
the real sounddevice imports fine.
"""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import core.agent as agent_module


STUB_SOUNDEVICE = '''
class PortAudioError(Exception):
    """Mimics sounddevice.PortAudioError (raised by the real module
    when PortAudio cannot initialise, e.g. no sound server)."""
    pass


raise PortAudioError(
    "Error initializing PortAudio: Unanticipated host error "
    "[PaErrorCode -9999]: 'PulseAudio_Initialize: Can\\'t connect to server'"
)
'''

CHILD_SCRIPT = r'''
import json
import os
import sys
import tempfile
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.environ["LUMIN_PROJECT_ROOT"])

# 1) The module import itself must survive the audio-stack failure.
import core.agent as agent_module

report = {
    "voice_stt_ok": agent_module.VOICE_STT_OK,
    "sd_is_none": agent_module.sd is None,
    "sr_is_none": agent_module.sr is None,
    "np_is_none": agent_module.np is None,
}

# 2) A plain text question must still be answered end to end.
from core.agent import LuminAgent

FAKE_MODELS = ["llama3.2:3b", "llama3.1:8b", "dolphin3",
               "qwen2.5-coder:7b", "phi4-mini"]
temp_dir = tempfile.mkdtemp()
agent = LuminAgent(memory_file=os.path.join(temp_dir, "agent_memory.json"))
agent.ollama_client = MagicMock()
agent._fetch_local_models = lambda *a, **k: list(FAKE_MODELS)
agent.local_models = list(FAKE_MODELS)
agent.ollama_client.generate_content.side_effect = (
    lambda prompt, system_instruction, model, **kw:
        "Doing great, thanks for asking."
)
with patch.object(agent.resource_governor, "is_model_allowed",
                  return_value=(True, "OK")), \
        patch.object(agent.resource_governor, "filter_allowed_models",
                     side_effect=lambda c: list(c)):
    result = agent.process_query("hello, how are you today?")
report["answer"] = result if isinstance(result, str) else str(
    result.get("output", result))

print("LUMIN_REPORT=" + json.dumps(report))
'''


def _run_child_with_broken_sounddevice():
    """Run CHILD_SCRIPT in a subprocess where `import sounddevice`
    raises PortAudioError, exactly as on the headless CI runner."""
    stub_dir = tempfile.mkdtemp(prefix="lumin_broken_sd_")
    with open(os.path.join(stub_dir, "sounddevice.py"), "w") as fh:
        fh.write(STUB_SOUNDEVICE)
    script_path = os.path.join(stub_dir, "child_probe.py")
    with open(script_path, "w") as fh:
        fh.write(CHILD_SCRIPT)

    env = dict(os.environ)
    env["LUMIN_PROJECT_ROOT"] = str(PROJECT_ROOT)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = stub_dir + (os.pathsep + existing if existing else "")
    proc = subprocess.run(
        [sys.executable, script_path],
        capture_output=True, text=True, env=env, timeout=300,
        cwd=str(PROJECT_ROOT),
    )
    for line in proc.stdout.splitlines():
        if line.startswith("LUMIN_REPORT="):
            return proc, json.loads(line[len("LUMIN_REPORT="):])
    return proc, None


class TestBrokenAudioStackDegrades(unittest.TestCase):
    """The CI condition: sounddevice raises PortAudioError at import."""

    @classmethod
    def setUpClass(cls):
        cls.proc, cls.report = _run_child_with_broken_sounddevice()

    def test_child_ran_clean(self):
        self.assertIsNotNone(
            self.report,
            "child probe produced no report; rc=%s\nstdout:\n%s\nstderr:\n%s"
            % (self.proc.returncode, self.proc.stdout[-2000:],
               self.proc.stderr[-4000:]),
        )
        self.assertEqual(self.proc.returncode, 0)

    def test_agent_module_import_survives(self):
        self.assertIsNotNone(self.report)
        # Importing core.agent at all is the assertion — the child would
        # have died with PortAudioError before printing a report.

    def test_voice_flag_degrades_to_false(self):
        self.assertIsNotNone(self.report)
        self.assertFalse(self.report["voice_stt_ok"])
        self.assertTrue(self.report["sd_is_none"])
        self.assertTrue(self.report["sr_is_none"])
        self.assertTrue(self.report["np_is_none"])

    def test_text_question_still_answered(self):
        self.assertIsNotNone(self.report)
        self.assertIn("Doing great", self.report["answer"])


class TestSpeakModeFallsBackToTyping(unittest.TestCase):
    """In-process: with VOICE_STT_OK patched off, asking for the mic
    must flip the terminal to typing mode (plainly, once) instead of
    looping on the dead voice path."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.agent = agent_module.LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"))

    def test_speak_mode_degrades_to_type(self):
        self.agent.input_mode = "speak"
        fake_stdin = unittest.mock.MagicMock()
        fake_stdin.isatty.return_value = True
        with patch.object(agent_module, "VOICE_STT_OK", False), \
                patch.object(sys, "stdin", fake_stdin), \
                patch.object(agent_module.console, "input",
                             return_value="hello lumin",
                             create=True) as mock_input:
            result = self.agent.get_user_input()
        self.assertEqual(result, "hello lumin")
        self.assertEqual(self.agent.input_mode, "type")
        mock_input.assert_called_once()

    def test_listen_for_speech_returns_empty_not_crash(self):
        with patch.object(agent_module, "VOICE_STT_OK", False):
            self.assertEqual(self.agent._listen_for_speech(), "")

    def test_record_until_silence_returns_none_not_crash(self):
        with patch.object(agent_module, "VOICE_STT_OK", False):
            self.assertIsNone(self.agent._record_until_silence())


if __name__ == "__main__":
    unittest.main()
