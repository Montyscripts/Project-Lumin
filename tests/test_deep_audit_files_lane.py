"""
Deep-audit fix round (Dec 27, 2026) — Crew 2 lane pins:
core/upload_pipeline.py, tools/registry.py, connectors/weather.py.

Every test here pins one audit finding so a fresh re-audit can verify
the fix is real:

- Critical 12: ftyp sniffing routes by the FULL ftyp box (brands),
  not by the mere presence of "ftyp".
- Critical 11 (registry side): Practice mode ("dryrun" config key)
  actually gates destructive tools.
- PDF honesty: encrypted PDFs are "password-protected", malformed
  PDFs are "couldn't read", neither is a "scan".
- Image honesty: zero-byte != "no vision model"; failure strings are
  stored as failures; animated images disclose "first frame".
- Video honesty: keyframes labeled seen/unseen truthfully;
  "Audio Transcribed" only on real transcription.
- Audio honesty: Whisper timeout enforced and reported; language is
  never forced by filename/hint; specs only when actually read.
- Archive honesty: password-protected RAR/7z/ZIP named as such;
  unsupported entries listed as skipped, by name.
- Vision door unification: strict candidate list (no bare "vl"),
  governor policy honored, reason-accurate admissions, one timeout.
- Weather: geocoding ranks by name + stated qualifiers; the
  forecast window cap is disclosed, never silent.
- Extension parity: .log/.yaml/.tgz/.tiff/.svg/.heic accepted.
- Sniff table: BMP/TIFF/FLAC/OGG/7z/RAR signatures.
- UTF-16 text decodes instead of being called corrupted.
- ".." filename check rejects only real traversal.
- The media size limit states the server's true 100MB cap.
- No user-facing "pip install" homework in this lane's files.
"""

import io
import os
import shutil
import struct
import sys
import tarfile
import tempfile
import time
import unittest
import zipfile
from unittest.mock import MagicMock, patch

from PIL import Image

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.upload_pipeline import UploadPipeline
from tools.registry import (
    PRACTICE_MODE_MESSAGE,
    ToolRegistry,
    call_vision_generate,
    is_vision_model_failed,
    is_vision_unavailable,
    is_vision_unreadable,
    pick_vision_model,
)
from connectors.weather import WeatherConnector, pick_geocode_result


def _ftyp(major: bytes, minor: int = 0, compat=()) -> bytes:
    """Builds a minimal ISO-BMFF ftyp box with the given brands."""
    body = major + struct.pack(">I", minor) + b"".join(compat)
    return struct.pack(">I", 8 + len(body)) + b"ftyp" + body


# ---------------------------------------------------------------------------
# Critical 12 — ftyp brand routing
# ---------------------------------------------------------------------------
class TestFtypBrandRouting(unittest.TestCase):
    def test_m4a_and_m4b_brands_are_audio(self):
        sniff = UploadPipeline._sniff_bytes
        self.assertEqual(sniff(_ftyp(b"M4A "))[0], "audio")
        self.assertEqual(sniff(_ftyp(b"M4B "))[0], "audio")

    def test_heic_and_avif_brands_are_image(self):
        sniff = UploadPipeline._sniff_bytes
        for brand in (b"heic", b"heix", b"hevc", b"mif1", b"msf1"):
            self.assertEqual(sniff(_ftyp(brand))[0], "image", brand)
        self.assertEqual(sniff(_ftyp(b"avif"))[0], "image")
        self.assertEqual(sniff(_ftyp(b"avis"))[0], "image")

    def test_mp4_and_mov_brands_are_video(self):
        sniff = UploadPipeline._sniff_bytes
        for brand in (b"isom", b"mp41", b"mp42", b"avc1", b"M4V ", b"qt  "):
            self.assertEqual(sniff(_ftyp(brand))[0], "video", brand)

    def test_compatible_brands_decide_when_major_is_unknown(self):
        sniff = UploadPipeline._sniff_bytes
        data = _ftyp(b"xxxx", compat=(b"zzzz", b"M4A "))
        self.assertEqual(sniff(data)[0], "audio")
        data = _ftyp(b"xxxx", compat=(b"heic", b"zzzz"))
        self.assertEqual(sniff(data)[0], "image")

    def test_major_brand_wins_over_compatible(self):
        sniff = UploadPipeline._sniff_bytes
        data = _ftyp(b"isom", compat=(b"M4A ",))
        self.assertEqual(sniff(data)[0], "video")


class TestFtypProcessRouting(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)

    def tearDown(self):
        self.pipeline.cleanup()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _write(self, name, data):
        path = os.path.join(self.temp_dir, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_m4b_audiobook_routes_to_audio(self):
        path = self._write("book.m4b", _ftyp(b"M4B ") + b"\x00" * 64)
        meta = self.pipeline.process_file(path, original_name="book.m4b")
        self.assertEqual(meta.file_type, "audio")
        self.assertIn("Audio Media", meta.parsed_content)

    def test_heic_photo_routes_to_image(self):
        path = self._write("photo.heic", _ftyp(b"heic") + b"\x00" * 64)
        meta = self.pipeline.process_file(path, original_name="photo.heic")
        self.assertEqual(meta.file_type, "image")
        self.assertIn("Image Asset", meta.parsed_summary)

    def test_video_brand_named_m4a_routes_by_content_with_note(self):
        path = self._write("song.m4a", _ftyp(b"isom", compat=(b"mp42",)) + b"\x00" * 64)
        meta = self.pipeline.process_file(path, original_name="song.m4a")
        self.assertIn("File Type Note", meta.parsed_content)
        self.assertIn("Video Media", meta.parsed_content)


# ---------------------------------------------------------------------------
# Critical 11 — Practice mode gate (registry side)
# ---------------------------------------------------------------------------
class TestPracticeModeGate(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.registry = ToolRegistry(base_dir=self.temp_dir)
        self.target = os.path.join(self.temp_dir, "keep_me.txt")
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("precious")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _set_dryrun(self, on):
        cfg = self.registry._get_config()
        cfg["dryrun"] = on
        self.registry._save_config(cfg)

    def test_delete_refused_and_file_untouched_via_execute_tool(self):
        self._set_dryrun(True)
        res = self.registry.execute_tool("delete_file", self.target)
        self.assertIn(PRACTICE_MODE_MESSAGE, str(res))
        self.assertTrue(os.path.exists(self.target))
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "precious")

    def test_write_refused_and_nothing_created(self):
        self._set_dryrun(True)
        new_path = os.path.join(self.temp_dir, "new_file.txt")
        res = self.registry.execute_tool("write_file", new_path, "hello")
        self.assertIn(PRACTICE_MODE_MESSAGE, str(res))
        self.assertFalse(os.path.exists(new_path))

    def test_direct_method_calls_are_gated_too(self):
        self._set_dryrun(True)
        self.assertEqual(self.registry.delete_file(self.target), PRACTICE_MODE_MESSAGE)
        self.assertTrue(os.path.exists(self.target))
        self.assertEqual(
            self.registry.write_file(os.path.join(self.temp_dir, "x.txt"), "hi"),
            PRACTICE_MODE_MESSAGE,
        )
        self.assertEqual(self.registry.run_powershell("Get-Date"), PRACTICE_MODE_MESSAGE)
        self.assertEqual(self.registry.run_file(self.target), PRACTICE_MODE_MESSAGE)

    def test_read_only_tools_still_work_in_practice_mode(self):
        self._set_dryrun(True)
        res = self.registry.execute_tool("get_system_time")
        self.assertIn("current system local time", str(res).lower())

    def test_gate_lifts_when_practice_mode_off(self):
        self._set_dryrun(False)
        res = self.registry.delete_file(os.path.join(self.temp_dir, "nope.txt"))
        self.assertIn("File not found", res)


# ---------------------------------------------------------------------------
# PDF honesty — encrypted vs malformed vs scanned
# ---------------------------------------------------------------------------
ENCRYPTED_PDF = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
trailer
<< /Size 2 /Root 1 0 R /Encrypt 5 0 R >>
%%EOF"""

MALFORMED_PDF = b"%PDF-1.4\n" + b"garbage body with no objects, streams or pages at all" * 4


class TestPdfHonesty(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)

    def tearDown(self):
        self.pipeline.cleanup()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _write(self, name, data):
        path = os.path.join(self.temp_dir, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_encrypted_pdf_detected(self):
        path = self._write("locked.pdf", ENCRYPTED_PDF)
        self.assertTrue(self.pipeline._pdf_is_encrypted(path))

    def test_plain_pdf_not_flagged_encrypted(self):
        path = self._write("plain.pdf", MALFORMED_PDF)
        self.assertFalse(self.pipeline._pdf_is_encrypted(path))

    def test_encrypted_pdf_says_password_protected_not_scanned(self):
        path = self._write("locked.pdf", ENCRYPTED_PDF)
        meta = self.pipeline.process_file(path, original_name="locked.pdf")
        self.assertIn("password-protected", (meta.error or "").lower())
        self.assertNotIn("scanned", meta.parsed_content.lower())
        self.assertNotIn("image-based", meta.parsed_content.lower())
        self.assertNotEqual(meta.status, "corrupted")

    def test_malformed_pdf_says_couldnt_read_not_scanned(self):
        path = self._write("broken.pdf", MALFORMED_PDF)
        with patch.object(self.pipeline, "_convert_pdf_to_images", return_value=[]):
            with self.assertRaises(ValueError) as ctx:
                self.pipeline.parse_pdf(path)
        msg = str(ctx.exception)
        self.assertIn("couldn't read this PDF", msg)
        self.assertNotIn("scanned page images", msg)


# ---------------------------------------------------------------------------
# Image honesty
# ---------------------------------------------------------------------------
class TestImageHonesty(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)
        self.registry = ToolRegistry(base_dir=self.temp_dir)

    def tearDown(self):
        self.pipeline.cleanup()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _write(self, name, data):
        path = os.path.join(self.temp_dir, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_zero_byte_image_says_empty_not_no_vision_model(self):
        path = self._write("empty.png", b"")
        meta = self.pipeline.process_file(path, original_name="empty.png")
        self.assertIn("Empty file", meta.parsed_summary)
        self.assertIn("0 bytes", meta.parsed_content)
        self.assertNotIn("no vision model", meta.parsed_content.lower())

    def test_zero_byte_describe_image_says_empty(self):
        path = self._write("empty.png", b"")
        out = self.registry.describe_image(path)
        self.assertIn("empty — 0 bytes", out)

    def test_tool_failure_string_stored_as_failure_not_description(self):
        fake_registry = MagicMock()
        fake_registry.execute_tool.return_value = (
            "Security Exception: Path '/x/y.png' is outside your allowed folders list."
        )
        self.pipeline.tool_registry = fake_registry
        png = os.path.join(self.temp_dir, "pic.png")
        Image.new("RGB", (8, 8), (10, 20, 30)).save(png, format="PNG")
        _content, summary = self.pipeline.parse_image(png)
        self.assertIn("Not visually analyzed", summary)
        self.assertNotIn("Visual Content Analyzed", summary)

    def test_animated_gif_discloses_first_frame(self):
        gif_path = os.path.join(self.temp_dir, "anim.gif")
        frames = [Image.new("RGB", (10, 10), c) for c in ((255, 0, 0), (0, 0, 255))]
        frames[0].save(gif_path, format="GIF", save_all=True, append_images=frames[1:])
        fake_registry = MagicMock()
        fake_registry.execute_tool.return_value = "A red square on a plain background."
        self.pipeline.tool_registry = fake_registry
        content, summary = self.pipeline.parse_image(gif_path)
        self.assertIn("Visual Content Analyzed", summary)
        self.assertIn("first frame", content)


# ---------------------------------------------------------------------------
# Vision door unification (registry)
# ---------------------------------------------------------------------------
class TestVisionDoorUnification(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.registry = ToolRegistry(base_dir=self.temp_dir)
        self.png_path = os.path.join(self.temp_dir, "pic.png")
        Image.new("RGB", (8, 8), (200, 40, 40)).save(self.png_path, format="PNG")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _provider(self, models, generate=None):
        prov = MagicMock()
        prov.list_models.return_value = models
        if generate is not None:
            prov.generate.side_effect = generate
        else:
            prov.generate.return_value = "A red square."
        return prov

    def test_bare_vl_in_name_is_not_a_vision_model(self):
        self.assertIsNone(pick_vision_model(["llama3.2:3b", "some-vl-experiment"]))
        self.assertIsNone(pick_vision_model(["evil-vl-text-only"]))
        self.assertEqual(pick_vision_model(["qwen2.5vl:7b"]), "qwen2.5vl:7b")
        self.assertEqual(
            pick_vision_model(["llava:7b", "minicpm-v:8b"]), "minicpm-v:8b")

    def test_junk_vl_model_is_never_handed_the_picture(self):
        prov = self._provider(["some-vl-experiment", "llama3.2:3b"])
        with patch("llm.providers.get_provider", return_value=prov):
            out = self.registry.describe_image(self.png_path, "what is this")
        self.assertTrue(is_vision_unavailable(out))
        self.assertIn("no vision-capable model is installed", out)
        prov.generate.assert_not_called()

    def test_governor_denial_blocks_the_tool_door(self):
        governor = MagicMock()
        governor.is_feature_permitted.return_value = (False, "Vision disabled")
        self.registry.resource_governor = governor
        prov = self._provider(["qwen2.5vl:7b"])
        with patch("llm.providers.get_provider", return_value=prov):
            out = self.registry.describe_image(self.png_path, "what is this")
        self.assertIn("vision is turned off", out)
        self.assertTrue(is_vision_unavailable(out))
        prov.generate.assert_not_called()

    def test_model_failure_is_not_blamed_on_the_file(self):
        prov = self._provider(
            ["qwen2.5vl:7b"],
            generate=RuntimeError("HTTP 500: server exploded"),
        )
        with patch("llm.providers.get_provider", return_value=prov):
            out = self.registry.describe_image(self.png_path, "what is this")
        self.assertTrue(is_vision_model_failed(out))
        self.assertFalse(is_vision_unreadable(out))

    def test_file_rejection_is_the_unreadable_admission(self):
        prov = self._provider(
            ["qwen2.5vl:7b"],
            generate=RuntimeError("invalid image format"),
        )
        with patch("llm.providers.get_provider", return_value=prov):
            out = self.registry.describe_image(self.png_path, "what is this")
        self.assertTrue(is_vision_unreadable(out))
        self.assertFalse(is_vision_model_failed(out))

    def test_vision_generate_timeout_is_enforced(self):
        def slow_generate(**kwargs):
            time.sleep(3)
            return "too late"

        prov = MagicMock()
        prov.generate.side_effect = slow_generate
        start = time.time()
        with self.assertRaises(TimeoutError):
            call_vision_generate(
                prov, prompt="p", model="m", image_path=self.png_path, timeout=0.3)
        self.assertLess(time.time() - start, 2.5)

    def test_animated_gif_describe_discloses_first_frame(self):
        gif_path = os.path.join(self.temp_dir, "anim.gif")
        frames = [Image.new("RGB", (10, 10), c) for c in ((255, 0, 0), (0, 255, 0))]
        frames[0].save(gif_path, format="GIF", save_all=True, append_images=frames[1:])
        prov = self._provider(["qwen2.5vl:7b"])
        with patch("llm.providers.get_provider", return_value=prov):
            out = self.registry.describe_image(gif_path, "what is this")
        self.assertIn("A red square.", out)
        self.assertIn("first frame", out)

    def test_no_pip_install_homework_in_browser_error(self):
        res = self.registry.browser_navigate("https://example.com")
        self.assertNotIn("pip install", str(res))


# ---------------------------------------------------------------------------
# Video honesty
# ---------------------------------------------------------------------------
class TestVideoHonesty(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)

    def tearDown(self):
        self.pipeline.cleanup()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_transcription_succeeded_only_on_real_text(self):
        good = (
            "Audio Media Analysis: a.wav\n\n### Audio Transcription:\n"
            "Hello world, this is speech.\n\n### Audio Summary:\nDone."
        )
        bad = (
            "Audio Media Analysis: a.wav\n\n### Audio Transcription:\n"
            "Audio file 'a.wav' was uploaded.\n\nNotice: Whisper Speech-to-Text "
            "could not transcribe this file.\n\n### Audio Summary:\nDone."
        )
        self.assertTrue(UploadPipeline._transcription_succeeded(good))
        self.assertFalse(UploadPipeline._transcription_succeeded(bad))

    def _video_with_frames(self, parse_audio_return):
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

        with patch.object(self.pipeline, "_find_ffmpeg_binaries",
                          return_value=("/usr/bin/ffmpeg", "/usr/bin/ffprobe")), \
             patch.object(self.pipeline, "extract_audio_track", return_value=wav_path), \
             patch.object(self.pipeline, "parse_audio", return_value=parse_audio_return), \
             patch("subprocess.run", side_effect=mock_run):
            return self.pipeline.parse_video(video_path)

    def test_failed_transcription_never_claims_audio_transcribed(self):
        failure = (
            "Audio Media Analysis: extracted.wav\n\n### Audio Transcription:\n"
            "Audio file 'extracted.wav' was uploaded and registered.\n\n"
            "Notice: Whisper Speech-to-Text could not transcribe this file.\n\n"
            "### Audio Summary:\nAudio processed."
        )
        content, summary = self._video_with_frames((failure, "s"))
        self.assertNotIn("Audio Transcribed", summary)
        self.assertIn("### Video Audio:", content)
        self.assertNotIn("### Video Audio Transcription:", content)

    def test_unseen_keyframes_labeled_unseen(self):
        # No tool_registry on this pipeline: no vision model sees the
        # frames, so the labels must say 0 seen — never "analyzed".
        ok_audio = (
            "Audio Media Analysis: extracted.wav\n\n### Audio Transcription:\n"
            "Some real speech.\n\n### Audio Summary:\nDone."
        )
        content, summary = self._video_with_frames((ok_audio, "s"))
        self.assertIn("0 of", summary)
        self.assertIn("keyframes seen by a vision model", summary)
        self.assertIn("Keyframes Analyzed**: 0 of", content)
        self.assertIn("### Video Audio Transcription:", content)


# ---------------------------------------------------------------------------
# Audio honesty
# ---------------------------------------------------------------------------
class TestAudioHonesty(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)

    def tearDown(self):
        self.pipeline.cleanup()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _wav(self, name="voice.wav"):
        import wave
        path = os.path.join(self.temp_dir, name)
        with wave.open(path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(struct.pack("<h", 0) * 16000)
        return path

    def _fw_mocks(self, transcribe_side_effect=None, transcribe_result=None):
        mock_fw_instance = MagicMock()
        if transcribe_side_effect is not None:
            mock_fw_instance.transcribe.side_effect = transcribe_side_effect
        else:
            mock_fw_instance.transcribe.return_value = transcribe_result
        mock_fw_module = MagicMock()
        mock_fw_module.WhisperModel.return_value = mock_fw_instance
        mock_torch = MagicMock()
        mock_torch.cuda.is_available.return_value = False
        return mock_fw_module, mock_fw_instance, mock_torch

    def test_whisper_timeout_enforced_and_reported(self):
        def slow_transcribe(*args, **kwargs):
            time.sleep(5)
            seg = MagicMock()
            seg.text = "too late"
            return [seg], MagicMock()

        fw_module, _inst, torch_mock = self._fw_mocks(transcribe_side_effect=slow_transcribe)
        path = self._wav()
        start = time.time()
        with patch.dict(sys.modules, {"faster_whisper": fw_module, "torch": torch_mock}):
            content, _summary = self.pipeline.parse_audio(path, stt_timeout_sec=0.5)
        self.assertLess(time.time() - start, 4.0)
        self.assertIn("timed out", content.lower())

    def test_filename_and_hint_never_force_english(self):
        seg = MagicMock()
        seg.text = "Bonjour le monde"
        fw_module, fw_instance, torch_mock = self._fw_mocks(
            transcribe_result=([seg], MagicMock()))
        path = self._wav("test_audio_english_en.wav")
        with patch.dict(sys.modules, {"faster_whisper": fw_module, "torch": torch_mock}):
            content, _summary = self.pipeline.parse_audio(
                path, query_hint="transcribe this english recording")
        self.assertIn("Bonjour le monde", content)
        call_kwargs = fw_instance.transcribe.call_args[1]
        self.assertNotIn("language", call_kwargs)

    def test_specs_never_invented(self):
        path = os.path.join(self.temp_dir, "mystery.mp3")
        with open(path, "wb") as f:
            f.write(b"fake mp3 bytes")
        with patch.object(self.pipeline, "_find_ffmpeg_binaries",
                          return_value=("/usr/bin/ffmpeg", None)):
            content, _summary = self.pipeline.parse_audio(path)
        self.assertIn("Audio Specs**: Not read from this file", content)
        self.assertNotIn("Audio Specs**: Standard", content)


# ---------------------------------------------------------------------------
# Archive honesty
# ---------------------------------------------------------------------------
class TestArchiveHonesty(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)

    def tearDown(self):
        self.pipeline.cleanup()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_unsupported_entries_listed_as_skipped_by_name(self):
        zpath = os.path.join(self.temp_dir, "mix.zip")
        with zipfile.ZipFile(zpath, "w") as z:
            z.writestr("notes.txt", "hello world")
            z.writestr("data.xyzq", "mystery")
        content, _summary, status = self.pipeline.parse_archive(zpath)
        self.assertEqual(status, "parsed")
        self.assertIn("hello world", content)
        self.assertIn("data.xyzq", content)
        self.assertIn("skipped", content.lower())

    def test_password_protected_zip_named_as_such(self):
        zpath = os.path.join(self.temp_dir, "locked.zip")
        with zipfile.ZipFile(zpath, "w") as z:
            z.writestr("secret.txt", "hidden")
        # Set the encryption flag bit in the local + central headers,
        # which is exactly how a real encrypted ZIP presents itself.
        data = bytearray(open(zpath, "rb").read())
        idx = 0
        while True:
            idx = data.find(b"PK\x03\x04", idx)
            if idx == -1:
                break
            flags = struct.unpack("<H", bytes(data[idx + 6:idx + 8]))[0] | 0x1
            data[idx + 6:idx + 8] = struct.pack("<H", flags)
            idx += 4
        idx = 0
        while True:
            idx = data.find(b"PK\x01\x02", idx)
            if idx == -1:
                break
            flags = struct.unpack("<H", bytes(data[idx + 8:idx + 10]))[0] | 0x1
            data[idx + 8:idx + 10] = struct.pack("<H", flags)
            idx += 4
        with open(zpath, "wb") as f:
            f.write(bytes(data))
        content, summary, status = self.pipeline.parse_archive(zpath)
        self.assertEqual(status, "error")
        self.assertIn("Password-Protected", summary)
        self.assertIn("password-protected", content.lower())
        self.assertNotIn("archive is corrupted", content.lower())

    def test_password_protected_rar_named_as_such(self):
        fake_rarfile = MagicMock()

        class _LockedRar:
            def __init__(self, *a, **k):
                raise Exception("Encrypted archive headers: password required")

        fake_rarfile.RarFile = _LockedRar
        fake_rarfile.RarCannotExec = type("RarCannotExec", (Exception,), {})
        fake_rarfile.RarExecError = type("RarExecError", (Exception,), {})
        rpath = os.path.join(self.temp_dir, "locked.rar")
        with open(rpath, "wb") as f:
            f.write(b"Rar!\x1a\x07\x00" + b"\x00" * 32)
        with patch.dict(sys.modules, {"rarfile": fake_rarfile}):
            content, summary, status = self.pipeline.parse_archive(rpath)
        self.assertEqual(status, "error")
        self.assertIn("Password-Protected", summary)
        self.assertNotIn("archive is corrupted", content.lower())

    def test_password_protected_7z_named_as_such(self):
        fake_py7zr = MagicMock()

        class _Locked7z:
            def __init__(self, *a, **k):
                raise Exception("Password is required for this archive")

        fake_py7zr.SevenZipFile = _Locked7z
        zpath = os.path.join(self.temp_dir, "locked.7z")
        with open(zpath, "wb") as f:
            f.write(b"7z\xbc\xaf\x27\x1c" + b"\x00" * 32)
        with patch.dict(sys.modules, {"py7zr": fake_py7zr}):
            content, summary, status = self.pipeline.parse_archive(zpath)
        self.assertEqual(status, "error")
        self.assertIn("Password-Protected", summary)
        self.assertNotIn("archive is corrupted", content.lower())


# ---------------------------------------------------------------------------
# Sniff table additions
# ---------------------------------------------------------------------------
class TestSniffTableAdditions(unittest.TestCase):
    def test_new_signatures(self):
        sniff = UploadPipeline._sniff_bytes
        self.assertEqual(sniff(b"BM" + b"\x00" * 20)[0], "image")
        self.assertEqual(sniff(b"II*\x00" + b"\x00" * 20)[0], "image")
        self.assertEqual(sniff(b"MM\x00*" + b"\x00" * 20)[0], "image")
        self.assertEqual(sniff(b"fLaC" + b"\x00" * 20)[0], "audio")
        self.assertEqual(sniff(b"OggS" + b"\x00" * 20)[0], "audio")
        self.assertEqual(sniff(b"7z\xbc\xaf\x27\x1c" + b"\x00" * 20)[0], "7z")
        self.assertEqual(sniff(b"Rar!\x1a\x07\x00" + b"\x00" * 20)[0], "rar")

    def test_extension_kind_additions(self):
        kind = UploadPipeline._extension_kind
        self.assertEqual(kind(".7z"), "7z")
        self.assertEqual(kind(".rar"), "rar")
        self.assertEqual(kind(".heic"), "image")
        self.assertEqual(kind(".tiff"), "image")


# ---------------------------------------------------------------------------
# Extension parity + UTF-16 + binary-as-text
# ---------------------------------------------------------------------------
class TestExtensionParity(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)

    def tearDown(self):
        self.pipeline.cleanup()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _write(self, name, data, mode="wb"):
        path = os.path.join(self.temp_dir, name)
        with open(path, mode) as f:
            f.write(data)
        return path

    def test_log_and_yaml_parse_as_text(self):
        log = self._write("run.log", b"2026-01-01 INFO started fine\n")
        meta = self.pipeline.process_file(log, original_name="run.log")
        self.assertEqual(meta.status, "parsed")
        self.assertIn("started fine", meta.parsed_content)

        yml = self._write("config.yaml", b"name: lumin\nmode: test\n")
        meta = self.pipeline.process_file(yml, original_name="config.yaml")
        self.assertEqual(meta.status, "parsed")
        self.assertIn("lumin", meta.parsed_content)

    def test_tgz_parses_as_archive(self):
        inner = self._write("inner.txt", b"tarball contents here")
        tgz = os.path.join(self.temp_dir, "bundle.tgz")
        with tarfile.open(tgz, "w:gz") as tar:
            tar.add(inner, arcname="inner.txt")
        meta = self.pipeline.process_file(tgz, original_name="bundle.tgz")
        self.assertEqual(meta.status, "parsed")
        self.assertIn("tarball contents here", meta.parsed_content)

    def test_tiff_parses_as_image(self):
        tiff = os.path.join(self.temp_dir, "scan.tiff")
        Image.new("RGB", (8, 8), (1, 2, 3)).save(tiff, format="TIFF")
        meta = self.pipeline.process_file(tiff, original_name="scan.tiff")
        self.assertEqual(meta.file_type, "image")
        self.assertIn("Image Asset", meta.parsed_summary)

    def test_svg_read_as_text(self):
        svg = self._write(
            "icon.svg",
            b'<svg xmlns="http://www.w3.org/2000/svg"><circle r="5"/></svg>',
        )
        meta = self.pipeline.process_file(svg, original_name="icon.svg")
        self.assertEqual(meta.status, "parsed")
        self.assertIn("<svg", meta.parsed_content)
        self.assertIn("SVG", meta.parsed_summary)

    def test_utf16_with_bom_decodes(self):
        path = self._write("notes.txt", "héllo wörld, plain text".encode("utf-16"))
        content = self.pipeline.parse_txt(path)
        self.assertIn("héllo wörld, plain text", content)
        self.assertNotIn("\x00", content)

    def test_utf16_without_bom_decodes(self):
        path = self._write("notes.txt", "bomless utf sixteen text here".encode("utf-16-le"))
        content = self.pipeline.parse_txt(path)
        self.assertEqual(content, "bomless utf sixteen text here")

    def test_binary_named_text_is_not_stored_as_garbage(self):
        blob = bytes(range(256)) * 8
        path = self._write("fake.txt", blob)
        meta = self.pipeline.process_file(path, original_name="fake.txt")
        self.assertEqual(meta.status, "corrupted")
        self.assertIn("binary", (meta.error or "").lower())


# ---------------------------------------------------------------------------
# DOCX headers / footers
# ---------------------------------------------------------------------------
class TestDocxHeadersFooters(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)

    def tearDown(self):
        self.pipeline.cleanup()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_headers_and_footers_extracted(self):
        ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        doc_xml = (
            f'<w:document {ns}><w:body>'
            "<w:p><w:r><w:t>Body paragraph text.</w:t></w:r></w:p>"
            "</w:body></w:document>"
        )
        hdr_xml = (
            f'<w:hdr {ns}><w:p><w:r><w:t>Quarterly Report Header</w:t></w:r></w:p></w:hdr>'
        )
        ftr_xml = (
            f'<w:ftr {ns}><w:p><w:r><w:t>Confidential Footer Note</w:t></w:r></w:p></w:ftr>'
        )
        path = os.path.join(self.temp_dir, "report.docx")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("word/document.xml", doc_xml)
            z.writestr("word/header1.xml", hdr_xml)
            z.writestr("word/footer1.xml", ftr_xml)
        content = self.pipeline.parse_docx(path)
        self.assertIn("Body paragraph text.", content)
        self.assertIn("Quarterly Report Header", content)
        self.assertIn("Confidential Footer Note", content)


# ---------------------------------------------------------------------------
# Traversal check + size limits
# ---------------------------------------------------------------------------
class TestTraversalAndLimits(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)

    def tearDown(self):
        self.pipeline.cleanup()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_innocent_double_dot_names_accepted(self):
        path = os.path.join(self.workspace_dir, "my..notes.txt")
        valid, err = self.pipeline.validate_permissions(path, "my..notes.txt", 100)
        self.assertTrue(valid, err)

    def test_real_traversal_rejected(self):
        path = os.path.join(self.workspace_dir, "ok.txt")
        valid, err = self.pipeline.validate_permissions(path, "../evil.txt", 100)
        self.assertFalse(valid)
        self.assertIn("traversal", (err or "").lower())

    def test_media_limit_is_the_true_server_cap(self):
        self.assertEqual(UploadPipeline.MAX_MEDIA_FILE_SIZE, 100 * 1024 * 1024)
        path = os.path.join(self.workspace_dir, "movie.mp4")
        valid, err = self.pipeline.validate_permissions(
            path, "movie.mp4", 150 * 1024 * 1024)
        self.assertFalse(valid)
        self.assertIn("100MB limit", err or "")
        valid, err = self.pipeline.validate_permissions(
            path, "movie.mp4", 50 * 1024 * 1024)
        self.assertTrue(valid, err)


# ---------------------------------------------------------------------------
# Weather — geocoding ranking + forecast cap disclosure
# ---------------------------------------------------------------------------
class _FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        import json as _json
        return _json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestWeatherFixes(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.conn = WeatherConnector(self.temp_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    READING_RESULTS = [
        {"name": "Reading", "admin1": "Pennsylvania", "country": "United States",
         "country_code": "US", "timezone": "America/New_York",
         "latitude": 40.33, "longitude": -75.92, "population": 95112},
        {"name": "Reading", "admin1": "England", "country": "United Kingdom",
         "country_code": "GB", "timezone": "Europe/London",
         "latitude": 51.45, "longitude": -0.97, "population": 174224},
    ]

    def test_pick_geocode_result_honors_country_qualifier(self):
        best = pick_geocode_result(self.READING_RESULTS, "Reading, UK")
        self.assertEqual(best["country"], "United Kingdom")
        best = pick_geocode_result(self.READING_RESULTS, "Reading, US")
        self.assertEqual(best["country"], "United States")

    def test_pick_geocode_result_honors_state_code(self):
        results = [
            {"name": "Denver", "admin1": "Iowa", "country": "United States",
             "latitude": 42.67, "longitude": -92.33},
            {"name": "Denver", "admin1": "Colorado", "country": "United States",
             "latitude": 39.74, "longitude": -104.99},
        ]
        best = pick_geocode_result(results, "Denver, CO")
        self.assertEqual(best["admin1"], "Colorado")

    def test_pick_geocode_result_unqualified_keeps_api_order(self):
        best = pick_geocode_result(self.READING_RESULTS, "Reading")
        self.assertEqual(best["latitude"], 40.33)

    def test_geocode_returns_name_admin_country_timezone(self):
        def fake_fetch(url):
            return {"results": list(self.READING_RESULTS)}

        with patch.object(self.conn, "_fetch", side_effect=fake_fetch):
            res = self.conn.call_tool("geocode_place", {"place": "Reading, UK"})
        self.assertTrue(res.get("success"))
        self.assertEqual(res["data"]["country"], "United Kingdom")
        self.assertEqual(res["data"]["admin1"], "England")
        self.assertEqual(res["data"]["timezone"], "Europe/London")
        self.assertEqual(res["data"]["latitude"], 51.45)

    def _forecast_payload(self, days):
        return {"daily": {
            "time": [f"2026-01-{i + 1:02d}" for i in range(days)],
            "temperature_2m_max": [50 + i for i in range(days)],
            "temperature_2m_min": [30 + i for i in range(days)],
            "weather_code": [0] * days,
        }}

    def test_forecast_longer_than_api_window_discloses_cap(self):
        def fake_fetch(url):
            import urllib.parse as up
            qs = up.parse_qs(up.urlparse(url).query)
            days = int(qs["forecast_days"][0])
            return self._forecast_payload(days)

        with patch.object(self.conn, "_fetch", side_effect=fake_fetch):
            res = self.conn.call_tool(
                "get_forecast",
                {"latitude": 39.74, "longitude": -104.99, "days": 30, "place": "Denver"})
        self.assertTrue(res.get("success"))
        self.assertIn("16-day forecast", res["message"])
        self.assertIn("16 of the 30 days", res["message"])
        self.assertEqual(res["data"]["days_requested"], 30)
        self.assertEqual(res["data"]["days_shown"], 16)

    def test_forecast_within_window_has_no_cap_note(self):
        def fake_fetch(url):
            import urllib.parse as up
            qs = up.parse_qs(up.urlparse(url).query)
            days = int(qs["forecast_days"][0])
            return self._forecast_payload(days)

        with patch.object(self.conn, "_fetch", side_effect=fake_fetch):
            res = self.conn.call_tool(
                "get_forecast",
                {"latitude": 39.74, "longitude": -104.99, "days": 10, "place": "Denver"})
        self.assertIn("10-day forecast", res["message"])
        self.assertNotIn("only go", res["message"])


# ---------------------------------------------------------------------------
# Owner's standing rule sweep — fake/overclaiming items in this lane
# resolve as MADE REAL or REMOVED, never relabeled.
# ---------------------------------------------------------------------------
class TestHonestyRuleSweep(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.registry = ToolRegistry(base_dir=self.temp_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_switch_model_actually_writes_the_lock(self):
        # MADE REAL: the agent reads its model lock from the
        # force_model config key; the tool now writes that key
        # instead of returning a success string for a no-op.
        out = self.registry.switch_model("qwen2.5vl:7b")
        self.assertIn("Model lock set to qwen2.5vl:7b", out)
        self.assertEqual(self.registry._get_config().get("force_model"), "qwen2.5vl:7b")

    def test_switch_model_refused_in_practice_mode(self):
        cfg = self.registry._get_config()
        cfg["dryrun"] = True
        self.registry._save_config(cfg)
        res = self.registry.execute_tool("switch_model", "llama3.2:3b")
        self.assertIn(PRACTICE_MODE_MESSAGE, str(res))
        self.assertNotEqual(self.registry._get_config().get("force_model"), "llama3.2:3b")

    def test_hardware_status_reports_only_real_measurements(self):
        # REMOVED: the invented "Cognitive Pipeline" / "Virtual Core:
        # ONLINE & SYNCHRONIZED" lines described nothing that exists.
        out = self.registry.get_hardware_status()
        self.assertNotIn("Virtual Core", out)
        self.assertNotIn("Cognitive Pipeline", out)
        self.assertIn("OS:", out)
        self.assertIn("CPU cores:", out)

    def test_list_models_failure_makes_no_unverified_claim(self):
        # REMOVED: the exception path used to assert "No Ollama
        # models installed" when listing had simply failed.
        with patch("core.model_manager.ModelManager") as MockMgr:
            MockMgr.return_value.get_all_models_status.side_effect = RuntimeError("boom")
            out = self.registry.list_models()
        self.assertIn("Failed to list local models", out)
        self.assertNotIn("No Ollama models installed", out)

    def test_reminder_claims_only_stores_that_happened(self):
        # No memory manager attached: the receipt must not claim the
        # reminder was saved to agent memory.
        out = self.registry.set_reminder("water the plants", "tomorrow")
        self.assertIn("reminders.txt", out)
        self.assertNotIn("agent memory", out)

        fake_mm = MagicMock()
        reg2 = ToolRegistry(memory_manager=fake_mm, base_dir=self.temp_dir)
        out2 = reg2.set_reminder("water the plants", "tomorrow")
        self.assertIn("agent memory", out2)
        fake_mm.store_long_term_memory.assert_called()

    def test_weather_incomplete_data_is_an_error_not_none_degrees(self):
        conn = WeatherConnector(self.temp_dir)
        with patch.object(conn, "_fetch", return_value={"current": {"weather_code": 0}}):
            res = conn.call_tool(
                "get_current_weather",
                {"latitude": 39.74, "longitude": -104.99, "place": "Denver"})
        self.assertTrue(res.get("error"))
        self.assertNotIn("None", res["message"])

    def test_image_metadata_unknown_dimensions_not_invented(self):
        # REMOVED: unknown dimensions used to be reported as
        # "Standard" — an invented spec.
        weird = os.path.join(self.temp_dir, "weird.png")
        with open(weird, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + b"\x00" * 4)  # header magic, no IHDR dims
        out = self.registry._analyze_image_visual_features(weird, query="dimensions?")
        self.assertNotIn("Standard", out)
        self.assertIn("Unknown", out)


class TestDirectoryUploadRefused(unittest.TestCase):
    """Coordinator integration pin (deep audit, Dec 27, 2026): a
    directory handed to process_file is refused as an error and is
    NEVER registered as an upload — the pipeline once registered its
    own pdf_renders cache folder, and the agent's summarize path then
    treated that folder as a document."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_directory_is_refused_and_not_registered(self):
        folder = os.path.join(self.workspace_dir, "pdf_renders")
        os.makedirs(folder, exist_ok=True)
        meta = self.pipeline.process_file(folder, original_name="pdf_renders")
        self.assertEqual(meta.status, "error")
        self.assertIn("folder, not a file", meta.error)
        self.assertNotIn(meta.file_path, self.pipeline.metadata_store)


if __name__ == "__main__":
    unittest.main()
