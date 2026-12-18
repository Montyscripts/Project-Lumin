"""Tests for the one-shot server-side transcription script (Dec 16, 2026).

The chat mic button records with MediaRecorder on browsers with no Web
Speech API (Safari, Firefox, older phones) and POSTs the audio to
POST /api/stt, which runs tools/stt_transcribe.py (local faster-whisper).

These tests pin the script's contract without needing a mic or a model:
* no args -> argparse exits 2;
* a missing audio file -> exit 2 with the file named on stderr;
* a real file transcribes to exactly one {"text": ...} JSON object on
  stdout — skipped here when faster-whisper is not installed (it is a
  Windows/host dependency; the live test on the user's machine is the
  real proof).
"""

import json
import os
import subprocess
import sys
import unittest
import wave

try:
    import faster_whisper  # noqa: F401
    HAS_FASTER_WHISPER = True
except ImportError:
    HAS_FASTER_WHISPER = False

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "tools", "stt_transcribe.py")


def run_script(*args):
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        capture_output=True,
        text=True,
        timeout=300,
    )


def make_silent_wav(path, seconds=1, sample_rate=16000):
    frames = b"\x00\x00" * (sample_rate * seconds)
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(frames)


class TestSttTranscribeCli(unittest.TestCase):
    def test_no_args_exits_2(self):
        result = run_script()
        self.assertEqual(result.returncode, 2)

    def test_missing_file_exits_2_and_names_the_file(self):
        result = run_script("/tmp/does-not-exist-lumin-stt.wav")
        self.assertEqual(result.returncode, 2)
        self.assertIn("does-not-exist-lumin-stt.wav", result.stderr)

    @unittest.skipUnless(HAS_FASTER_WHISPER, "faster-whisper not installed here")
    def test_silent_wav_transcribes_to_json_with_text(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            wav_path = os.path.join(tmp, "silent.wav")
            make_silent_wav(wav_path)
            result = run_script(wav_path)
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            payload = json.loads(result.stdout)
            self.assertIn("text", payload)
            self.assertIsInstance(payload["text"], str)


if __name__ == "__main__":
    unittest.main()
