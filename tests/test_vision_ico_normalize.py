"""
ICO / non-PNG-JPEG vision normalization tests (Dec 27, 2026).

The live failure: with qwen2.5vl:7b INSTALLED, the owner attached
"Glossy Blue Planet Orbit Emblem.ico" and asked "what is this".
describe_image found the vision model, then handed Ollama the RAW
.ico path. Ollama's vision path can't ingest ICO bytes, generate
failed, the bare except swallowed it, and the fallback answered the
no-vision admission — "no vision-capable model is installed on
this machine" — a false claim about the user's machine. Locking
qwen2.5vl:7b and asking again produced the same wrong admission.
A PNG of the same logo had worked perfectly earlier that day; the
delta was purely the ICO format.

The rules pinned here:

1. Non-PNG/JPEG images are converted to a temp PNG (largest ICO
   frame) BEFORE the provider call, so an installed vision model
   actually sees them.
2. When a vision model IS installed but still can't read the file,
   the admission says THAT — never "no vision model is installed".
   Both admissions carry the shared marker so the agent's heal seam
   still recognizes them.
3. No vision model at all -> the original admission, unchanged.
4. PNG input passes through untouched (no conversion, same path).

All provider traffic is mocked — no network, no real Ollama.
"""

import os
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

from tools.registry import (
    ToolRegistry,
    is_vision_unavailable,
    is_vision_unreadable,
    normalize_image_for_vision,
)

REAL_DESCRIPTION = "A glossy blue planet with silver rings on a dark background."
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _make_ico(path):
    """A real multi-frame ICO (16/32/48) — the largest frame is the
    one the vision model should be shown."""
    img = Image.new("RGBA", (48, 48), (30, 100, 220, 255))
    img.save(path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])


def _make_png(path):
    Image.new("RGB", (8, 8), (200, 40, 40)).save(path, format="PNG")


def _make_bmp(path):
    Image.new("RGB", (10, 10), (40, 200, 40)).save(path, format="BMP")


def _vision_provider(capture, generate_side_effect=None, generate_result=REAL_DESCRIPTION):
    prov = MagicMock()
    prov.list_models.return_value = ["llama3.2:3b", "qwen2.5vl:7b"]

    def _generate(**kwargs):
        path = kwargs["image_path"]
        capture["path"] = path
        with open(path, "rb") as f:
            capture["head"] = f.read(8)
        capture["size"] = Image.open(path).size
        if generate_side_effect is not None:
            raise generate_side_effect
        return generate_result

    prov.generate.side_effect = _generate
    return prov


class TestIcoVisionNormalization(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.ico_path = os.path.join(self.temp_dir, "emblem.ico")
        _make_ico(self.ico_path)
        self.png_path = os.path.join(self.temp_dir, "logo.png")
        _make_png(self.png_path)
        self.registry = ToolRegistry(base_dir=self.temp_dir)

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    # (a) .ico + vision model present -> generate receives a PNG
    #     (largest frame), and its description is the answer.
    def test_ico_converted_to_png_before_vision_call(self):
        capture = {}
        prov = _vision_provider(capture)
        with patch("llm.providers.get_provider", return_value=prov):
            out = self.registry.describe_image(self.ico_path, "what is this")

        self.assertEqual(out, REAL_DESCRIPTION)
        self.assertNotEqual(capture["path"], self.ico_path)
        self.assertTrue(capture["head"].startswith(PNG_MAGIC))
        self.assertEqual(capture["size"], (48, 48))  # largest ICO frame
        # The temp PNG is cleaned up after the call.
        self.assertFalse(os.path.exists(capture["path"]))

    # (a2) BMP gets the same normalization — the flaw was never
    #      ICO-specific, it's any format Ollama can't ingest raw.
    def test_bmp_converted_to_png_before_vision_call(self):
        bmp_path = os.path.join(self.temp_dir, "pic.bmp")
        _make_bmp(bmp_path)
        capture = {}
        prov = _vision_provider(capture)
        with patch("llm.providers.get_provider", return_value=prov):
            out = self.registry.describe_image(bmp_path, "what is this")

        self.assertEqual(out, REAL_DESCRIPTION)
        self.assertTrue(capture["head"].startswith(PNG_MAGIC))

    # (b) Vision model present + generate raises -> admission is the
    #     'couldn't read this file' variant, NOT the no-model claim.
    def test_installed_model_failure_gives_unreadable_admission(self):
        capture = {}
        prov = _vision_provider(capture, generate_side_effect=RuntimeError("invalid image"))
        with patch("llm.providers.get_provider", return_value=prov):
            out = self.registry.describe_image(self.ico_path, "what is this")

        self.assertIn("couldn't read this file", out)
        self.assertIn("qwen2.5vl:7b is installed", out)
        self.assertNotIn("no vision-capable model is installed", out)
        # Both admissions share the marker, so the agent heal seam
        # still recognizes this as an admission (one retry max, and
        # the reason survives into the final answer).
        self.assertTrue(is_vision_unavailable(out))
        self.assertTrue(is_vision_unreadable(out))

    # (b2) A refusal from an installed vision model is also the
    #      unreadable variant — the model was there, it just didn't
    #      produce a description of this file.
    def test_installed_model_refusal_gives_unreadable_admission(self):
        capture = {}
        prov = _vision_provider(
            capture,
            generate_result=(
                "I'm sorry, but as per our guidelines, I cannot provide "
                "a description of any visual content."
            ),
        )
        with patch("llm.providers.get_provider", return_value=prov):
            out = self.registry.describe_image(self.ico_path, "what is this")

        self.assertNotIn("as per our guidelines", out.lower())
        self.assertTrue(is_vision_unreadable(out))
        self.assertNotIn("no vision-capable model is installed", out)

    # (c) No vision model -> the original admission, unchanged.
    def test_no_vision_model_keeps_original_admission(self):
        prov = MagicMock()
        prov.list_models.return_value = ["llama3.2:3b"]
        with patch("llm.providers.get_provider", return_value=prov):
            out = self.registry.describe_image(self.ico_path, "what is this")

        self.assertIn("no vision-capable model is installed", out)
        self.assertTrue(is_vision_unavailable(out))
        self.assertFalse(is_vision_unreadable(out))
        prov.generate.assert_not_called()

    # (d) PNG input passes through unconverted — the provider gets
    #     the original path, no temp file involved.
    def test_png_passes_through_unconverted(self):
        capture = {}
        prov = _vision_provider(capture)
        with patch("llm.providers.get_provider", return_value=prov):
            out = self.registry.describe_image(self.png_path, "what is this")

        self.assertEqual(out, REAL_DESCRIPTION)
        self.assertEqual(capture["path"], self.png_path)


class TestNormalizeHelper(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_png_and_jpeg_pass_through(self):
        png_path = os.path.join(self.temp_dir, "a.png")
        _make_png(png_path)
        self.assertEqual(normalize_image_for_vision(png_path), (png_path, None))

        jpg_path = os.path.join(self.temp_dir, "a.jpg")
        Image.new("RGB", (8, 8), (10, 10, 200)).save(jpg_path, format="JPEG")
        self.assertEqual(normalize_image_for_vision(jpg_path), (jpg_path, None))

    def test_ico_becomes_temp_png(self):
        ico_path = os.path.join(self.temp_dir, "a.ico")
        _make_ico(ico_path)
        send_path, tmp_path = normalize_image_for_vision(ico_path)
        try:
            self.assertEqual(send_path, tmp_path)
            self.assertNotEqual(send_path, ico_path)
            with open(send_path, "rb") as f:
                self.assertTrue(f.read(8).startswith(PNG_MAGIC))
            self.assertEqual(Image.open(send_path).size, (48, 48))
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_missing_file_returns_original(self):
        missing = os.path.join(self.temp_dir, "nope.ico")
        self.assertEqual(normalize_image_for_vision(missing), (missing, None))


if __name__ == "__main__":
    unittest.main()
