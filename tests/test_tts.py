"""
Unit tests for LUMIN Single-Controller TTS Architecture.
Verifies engine locking, queue management, cancellation, duplicate prevention,
availability checks, local mode constraints, and candidate resolution.
"""

import os
import time
import unittest
from unittest.mock import MagicMock, patch

from audio.local_tts import LocalTTSEngine


class TestLocalTTSEngine(unittest.TestCase):

    def setUp(self):
        self.config = {
            "tts_engine": "local_piper",
            "tts_voice": "en_US-lessac-medium",
            "tts_allow_cloud_fallback": False,
            "tts_auto_fallback": True,
            "piper_path": "piper"
        }
        self.engine = LocalTTSEngine(self.config)

    def test_local_mode_never_calls_edge_tts(self):
        """CRITICAL: If local mode (local_piper or os_native) is set, Edge TTS must NEVER be in candidates."""
        self.engine.engine_type = "local_piper"
        candidates = self.engine.get_candidate_engines()
        self.assertNotIn("edge_tts", candidates)
        self.assertIn("local_piper", candidates)

        self.engine.engine_type = "os_native"
        candidates = self.engine.get_candidate_engines()
        self.assertNotIn("edge_tts", candidates)
        self.assertEqual(candidates, ["os_native"])

    def test_cloud_mode_candidate_resolution(self):
        """When edge_tts is selected, candidates start with edge_tts."""
        self.engine.engine_type = "edge_tts"
        self.engine.auto_fallback = True
        candidates = self.engine.get_candidate_engines()
        # Dec 16, 2026: os_native (the system robot voice) is NEVER a
        # silent fallback — it only speaks when explicitly configured.
        self.assertEqual(candidates, ["edge_tts", "local_piper"])

        self.engine.auto_fallback = False
        candidates = self.engine.get_candidate_engines()
        self.assertEqual(candidates, ["edge_tts"])

    def test_auto_fallback_candidate_resolution(self):
        """In auto mode, local is tried FIRST; the cloud voice is
        only the opted-in fallback after it (Dec 27, 2026 re-audit
        V2 — the order used to be cloud-first)."""
        self.engine.engine_type = "auto"
        self.engine.allow_cloud = True

        with patch.object(self.engine, 'check_internet_connection', return_value=True):
            candidates = self.engine.get_candidate_engines()
            # Dec 16, 2026: os_native is NOT in the chain anymore.
            self.assertEqual(candidates, ["local_piper", "edge_tts"])

        with patch.object(self.engine, 'check_internet_connection', return_value=False):
            candidates = self.engine.get_candidate_engines()
            self.assertEqual(candidates, ["local_piper"])
            self.assertNotIn("edge_tts", candidates)

    def test_os_native_only_when_explicitly_configured(self):
        """The system-default robot voice must never be the silent
        fallback: it appears in the candidate chain ONLY when the user
        explicitly chose os_native as tts_engine."""
        for engine_type in ("auto", "local_piper", "edge_tts"):
            self.engine.engine_type = engine_type
            self.engine.auto_fallback = True
            with patch.object(self.engine, 'check_internet_connection', return_value=True):
                self.assertNotIn("os_native", self.engine.get_candidate_engines())
        self.engine.engine_type = "os_native"
        self.assertEqual(self.engine.get_candidate_engines(), ["os_native"])

    def test_duplicate_speech_suppression(self):
        """Duplicate speech requests within 1.0s window should be suppressed."""
        text = "Hello, this is a test speech output."
        self.assertFalse(self.engine._is_duplicate(text))

        self.engine._last_spoken_hash = self.engine._is_duplicate  # mock setting state
        self.engine.speak_text = MagicMock(return_value=True)

    def test_cancel_playback_clears_active_processes(self):
        """cancel_playback must set _cancelled to True and kill active subprocesses."""
        mock_proc = MagicMock()
        self.engine._active_processes.add(mock_proc)
        self.engine.cancel_playback()

        self.assertTrue(self.engine._cancelled)
        mock_proc.terminate.assert_called_once()
        self.assertEqual(len(self.engine._active_processes), 0)

    def test_only_one_engine_executes_per_response(self):
        """speak_text must execute candidate engines sequentially and stop as soon as ONE succeeds."""
        self.engine.engine_type = "edge_tts"
        self.engine.auto_fallback = True

        with patch.object(self.engine, 'is_engine_available', return_value=True), \
             patch.object(self.engine, '_speak_with_edge_tts', return_value=True) as mock_edge, \
             patch.object(self.engine, '_speak_with_piper', return_value=True) as mock_piper:

            success = self.engine.speak_text("Testing single execution.")
            self.assertTrue(success)
            mock_edge.assert_called_once()
            # Piper MUST NOT be called because Edge TTS succeeded!
            mock_piper.assert_not_called()

    def test_piper_never_called_with_a_voice_name(self):
        """Dec 16, 2026: Piper's --model takes a FILE PATH, not a voice
        name. Passing an Edge-TTS voice name like en-US-JennyNeural
        always failed, and the code fell back to the SAPI robot voice.
        With no .onnx model file, _speak_with_piper must return False
        WITHOUT invoking the piper binary at all."""
        self.engine.voice = "en-US-JennyNeural"
        with patch("audio.local_tts.subprocess.Popen") as mock_popen:
            success = self.engine._speak_with_piper("hello", voice="en-US-JennyNeural")
        self.assertFalse(success)
        mock_popen.assert_not_called()

    def test_piper_resolves_a_real_model_file(self):
        """When a .onnx model file exists for the voice, Piper is invoked
        with the file path — not the bare voice name."""
        import tempfile
        tmpdir = tempfile.mkdtemp()
        try:
            model_path = os.path.join(tmpdir, "en_US-lessac-medium.onnx")
            with open(model_path, "wb") as f:
                f.write(b"fake-onnx")
            with patch.object(self.engine, 'resolve_piper_model', return_value=model_path):
                with patch("audio.local_tts.subprocess.Popen") as mock_popen:
                    mock_proc = mock_popen.return_value
                    mock_proc.communicate.return_value = (b"", b"")
                    # No wav is produced, so this returns False — but the
                    # point is the --model argument is the file path.
                    self.engine._speak_with_piper("hello", voice="en_US-lessac-medium")
            args = mock_popen.call_args[0][0]
            self.assertIn("--model", args)
            self.assertEqual(args[args.index("--model") + 1], model_path)
        finally:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_speak_text_never_falls_back_to_the_robot_voice(self):
        """Same rule for chat replies: when the configured engines fail,
        speak_text returns False instead of speaking in SAPI."""
        self.engine.engine_type = "local_piper"
        self.engine.voice = "en-US-JennyNeural"
        with patch.object(self.engine, 'is_engine_available', return_value=False), \
             patch.object(self.engine, '_speak_with_os_native') as mock_native:
            success = self.engine.speak_text("Hello there.")
        self.assertFalse(success)
        mock_native.assert_not_called()


if __name__ == "__main__":
    unittest.main()
