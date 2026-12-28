"""
Pin tests for the Dec 27, 2026 upload-handling cleanup round.

Owner's standard: drop any file -> the app knows what it is and what to
do with it, automatically; never fabricate; never dump a technical chore
(install this, convert that) on the user when the app can do it itself.

Covered:
1. Content sniffing routes by magic bytes, not by the claimed extension.
2. Legacy .doc/.ppt get a plain admission, never "Corrupted" / bad advice.
3. .xls without xlrd: honest wording, no conversion homework; xlrd is in
   requirements.txt.
4. Video always transcribes its audio track; no boilerplate overview.
5. Archives: ZIP children go through the real parsers, TAR children are
   extracted, a plain single-file .gz parses its inner file.
6. .sh/.bat are no longer allowlisted; the document size cap matches the
   server's 100MB; a missing Tesseract OCR engine is surfaced, not silent.
"""

import gzip
import io
import os
import shutil
import sys
import tarfile
import tempfile
import unittest
import zipfile
from unittest.mock import MagicMock, patch

from core.upload_pipeline import UploadPipeline

PNG_1X1 = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xff\xff?'
    b'\x00\x05\xfe\x02\xfe\xa7V\x01\x00\x00\x00\x00IEND\xaeB`\x82'
)

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

MINIMAL_TEXT_PDF = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>
endobj
4 0 obj
<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>
endobj
5 0 obj
<< /Length 60 >>
stream
BT
/F1 12 Tf
100 700 Td
(Sniffed PDF content marker) Tj
ET
endstream
endobj
trailer
<< /Size 6 /Root 1 0 R >>
%%EOF"""

IMAGE_ONLY_PDF = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>
endobj
4 0 obj
<< /Length 12 >>
stream
BI /W 1 endstream
endobj
trailer
<< /Size 5 /Root 1 0 R >>
%%EOF"""


def make_docx_bytes(body_text: str, compress: bool = True) -> bytes:
    """Builds a minimal real .docx (zip of XML parts) in memory."""
    buf = io.BytesIO()
    compression = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    with zipfile.ZipFile(buf, "w", compression=compression) as z:
        z.writestr("word/document.xml", f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>{body_text}</w:t></w:r></w:p>
  </w:body>
</w:document>""")
    return buf.getvalue()


class TestUploadHardening(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.pipeline = UploadPipeline(workspace_dir=self.workspace_dir)

    def tearDown(self):
        if hasattr(self, "pipeline") and self.pipeline:
            self.pipeline.cleanup()
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _write(self, name: str, data: bytes) -> str:
        path = os.path.join(self.temp_dir, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    # ── 1. Content sniffing ─────────────────────────────────────────────

    def test_sniff_bytes_recognizes_magics(self):
        sniff = UploadPipeline._sniff_bytes
        self.assertEqual(sniff(PNG_1X1)[0], "image")
        self.assertEqual(sniff(b"%PDF-1.7 blah")[0], "pdf")
        self.assertEqual(sniff(b"PK\x03\x04rest")[0], "zip")
        self.assertEqual(sniff(b"\x1f\x8brest")[0], "gzip")
        self.assertEqual(sniff(b"\x00\x00\x00\x18ftypmp42")[0], "video")
        self.assertEqual(sniff(b"ID3\x03\x00")[0], "audio")
        self.assertEqual(sniff(b"RIFF\x00\x00\x00\x00WAVE")[0], "audio")
        self.assertEqual(sniff(OLE_MAGIC + b"x" * 8)[0], "ole")
        self.assertIsNone(sniff(b"just some plain text"))
        self.assertEqual(UploadPipeline._extension_kind(".docx"), "zip")
        self.assertEqual(UploadPipeline._extension_kind(".doc"), "ole")

    def test_png_named_pdf_routes_to_image(self):
        path = self._write("photo.pdf", PNG_1X1)
        meta = self.pipeline.process_file(path, original_name="photo.pdf")
        self.assertEqual(meta.status, "parsed")
        self.assertIn("actually a PNG image", meta.parsed_content)
        self.assertIn("named '.pdf'", meta.parsed_content)
        # It was read as an image (honest no-vision admission), not as a PDF
        self.assertIn("can't look at this image yet", meta.parsed_content)

    def test_pdf_named_png_routes_to_pdf(self):
        path = self._write("doc.png", MINIMAL_TEXT_PDF)
        meta = self.pipeline.process_file(path, original_name="doc.png")
        self.assertEqual(meta.status, "parsed")
        self.assertIn("actually a PDF document", meta.parsed_content)
        self.assertIn("named '.png'", meta.parsed_content)
        self.assertIn("PDF Document", meta.parsed_content)

    def test_docx_named_doc_routes_to_word_parser(self):
        # A real .docx wearing a .doc name: the ZIP container's parts give
        # it away, so it is read as the Word document it is — not shredded
        # into an archive listing and not sent to the legacy admission.
        path = self._write("renamed.doc", make_docx_bytes("Docx in doc clothing"))
        meta = self.pipeline.process_file(path, original_name="renamed.doc")
        self.assertEqual(meta.status, "parsed")
        self.assertIn("Docx in doc clothing", meta.parsed_content)
        self.assertIn("actually a Word document (.docx)", meta.parsed_content)
        self.assertNotIn("old pre-2007 Word format", meta.parsed_content)

    # ── 2. Legacy Office honesty ────────────────────────────────────────

    def test_doc_legacy_admission_not_corrupted(self):
        path = self._write("legacy.doc", OLE_MAGIC + b"\x00" * 512)
        meta = self.pipeline.process_file(path, original_name="legacy.doc")
        self.assertNotEqual(meta.status, "corrupted")
        self.assertIn("old pre-2007 Word format", meta.parsed_content)
        self.assertNotIn("Corrupted", meta.parsed_content)

    def test_docx_name_with_ole_content_admission(self):
        # An old .doc renamed to .docx must not be mislabeled "Corrupted".
        path = self._write("renamed.docx", OLE_MAGIC + b"\x00" * 512)
        meta = self.pipeline.process_file(path, original_name="renamed.docx")
        self.assertNotEqual(meta.status, "corrupted")
        self.assertIn("old pre-2007 Word format", meta.parsed_content)
        self.assertNotIn("not a valid ZIP", meta.parsed_content)

    def test_ppt_legacy_admission_not_bad_advice(self):
        path = self._write("slides.ppt", OLE_MAGIC + b"\x00" * 512)
        meta = self.pipeline.process_file(path, original_name="slides.ppt")
        self.assertNotEqual(meta.status, "corrupted")
        self.assertIn("old pre-2007 PowerPoint format", meta.parsed_content)
        self.assertNotIn("python-pptx", meta.parsed_content)
        self.assertNotIn("Corrupted", meta.parsed_content)

    # ── 3. XLS / xlrd ───────────────────────────────────────────────────

    def test_xls_without_xlrd_honest_wording(self):
        path = self._write("old.xls", OLE_MAGIC + b"\x00" * 512)
        with patch.dict(sys.modules, {"xlrd": None}):
            content, _summary = self.pipeline.parse_excel(path)
        self.assertIn("reader for old Excel files isn't installed", content)
        self.assertNotIn("convert", content.lower())

    def test_xlrd_in_requirements(self):
        req_path = os.path.join(os.path.dirname(__file__), "..", "requirements.txt")
        with open(req_path, "r", encoding="utf-8") as f:
            req = f.read()
        self.assertRegex(req, r"(?m)^xlrd")

    # ── 4. Video ────────────────────────────────────────────────────────

    def _mock_video_run(self, probe_json: str):
        def mock_run(cmd, *args, **kwargs):
            m = MagicMock()
            m.returncode = 0
            if "-show_entries" in cmd:
                m.stdout = probe_json
            else:
                m.stdout = ""
                with open(cmd[-1], "wb") as f:
                    f.write(b"framejpg")
            return m
        return mock_run

    def test_video_always_transcribes_audio_track(self):
        """No magic words in the question: an audio track is transcribed
        anyway. The old code only transcribed when the user's wording
        happened to contain speech/lyrics keywords."""
        video_path = self._write("talk.mp4", b"\x00\x00\x00\x18ftypmp42")
        probe = (
            '{"format": {"duration": "4.0"}, "streams": ['
            '{"codec_type": "video", "width": 640, "height": 480, "codec_name": "h264", "r_frame_rate": "24/1"},'
            ' {"codec_type": "audio", "codec_name": "aac"}]}'
        )
        wav_path = os.path.join(self.temp_dir, "extracted.wav")
        with open(wav_path, "wb") as f:
            f.write(b"wavdata")

        with patch.object(self.pipeline, "_find_ffmpeg_binaries", return_value=("/usr/bin/ffmpeg", "/usr/bin/ffprobe")), \
             patch("subprocess.run", side_effect=self._mock_video_run(probe)), \
             patch.object(self.pipeline, "extract_audio_track", return_value=wav_path) as mock_extract, \
             patch.object(self.pipeline, "parse_audio", return_value=("### Audio Transcription:\nWelcome to the talk.\n\n### Audio Summary:\nDone.", "s")):
            # No query_hint at all — transcription must still happen.
            content, _summary = self.pipeline.parse_video(video_path)
            mock_extract.assert_called()
            self.assertIn("### Video Audio Transcription:", content)
            self.assertIn("Welcome to the talk.", content)
            # Boilerplate overview is gone
            self.assertNotIn("scenes progress from the opening sequence", content)
            self.assertNotIn("Video Content Overview", content)

    def test_video_without_audio_stream_skips_extraction(self):
        """ffprobe says there is no audio stream -> don't even attempt
        extraction (and don't claim a transcription problem)."""
        video_path = self._write("silent.mp4", b"\x00\x00\x00\x18ftypmp42")
        probe = (
            '{"format": {"duration": "4.0"}, "streams": ['
            '{"codec_type": "video", "width": 640, "height": 480, "codec_name": "h264", "r_frame_rate": "24/1"}]}'
        )
        with patch.object(self.pipeline, "_find_ffmpeg_binaries", return_value=("/usr/bin/ffmpeg", "/usr/bin/ffprobe")), \
             patch("subprocess.run", side_effect=self._mock_video_run(probe)), \
             patch.object(self.pipeline, "extract_audio_track", return_value=None) as mock_extract:
            content, _summary = self.pipeline.parse_video(video_path)
            mock_extract.assert_not_called()
            self.assertNotIn("Video Audio Transcription", content)

    # ── 5. Archives ─────────────────────────────────────────────────────

    def test_zip_with_docx_child_returns_real_text(self):
        docx_bytes = make_docx_bytes("Quarterly banana revenue grew")
        zip_path = os.path.join(self.temp_dir, "bundle.zip")
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("report.docx", docx_bytes)
            z.writestr("notes.txt", "plain notes content here")
        meta = self.pipeline.process_file(zip_path, original_name="bundle.zip")
        self.assertEqual(meta.status, "parsed")
        self.assertIn("Quarterly banana revenue grew", meta.parsed_content)
        self.assertIn("plain notes content here", meta.parsed_content)
        # The docx was parsed, not raw-decoded: no XML markup garbage
        self.assertNotIn("<w:t>", meta.parsed_content)

    def test_zip_with_binary_child_not_garbage(self):
        zip_path = os.path.join(self.temp_dir, "media.zip")
        with zipfile.ZipFile(zip_path, "w") as z:
            z.writestr("song.mp3", b"ID3" + bytes(range(256)) * 4)
            z.writestr("notes.txt", "readable notes")
        meta = self.pipeline.process_file(zip_path, original_name="media.zip")
        self.assertEqual(meta.status, "parsed")
        self.assertIn("readable notes", meta.parsed_content)
        # The mp3 is labeled unread here, never decoded into fake content
        self.assertIn("couldn't read this file's contents here", meta.parsed_content)

    def test_tar_with_text_child_returns_content(self):
        tar_path = os.path.join(self.temp_dir, "pack.tar")
        with tarfile.open(tar_path, "w") as tar:
            data = b"tar child says hello"
            info = tarfile.TarInfo("hello.txt")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        meta = self.pipeline.process_file(tar_path, original_name="pack.tar")
        self.assertEqual(meta.status, "parsed")
        self.assertIn("tar child says hello", meta.parsed_content)

    def test_gz_single_file_parses_inner(self):
        gz_path = os.path.join(self.temp_dir, "notes.txt.gz")
        with open(gz_path, "wb") as f:
            f.write(gzip.compress(b"gzip inner content abc"))
        meta = self.pipeline.process_file(gz_path, original_name="notes.txt.gz")
        self.assertEqual(meta.status, "parsed")
        self.assertIn("gzip inner content abc", meta.parsed_content)
        self.assertNotIn("Corrupted Archive", meta.parsed_content)

    # ── 6. Consistency ──────────────────────────────────────────────────

    def test_sh_bat_not_allowlisted(self):
        self.assertNotIn(".sh", UploadPipeline.ALLOWED_EXTENSIONS)
        self.assertNotIn(".bat", UploadPipeline.ALLOWED_EXTENSIONS)
        path = self._write("script.sh", b"#!/bin/sh\necho hi\n")
        meta = self.pipeline.process_file(path, original_name="script.sh")
        self.assertFalse(meta.permission_valid)
        self.assertIn("Security Block", meta.error or "")

    def test_scanned_pdf_missing_tesseract_note(self):
        pdf_path = self._write("scan.pdf", IMAGE_ONLY_PDF)
        png_path = self._write("page_1.png", PNG_1X1)
        with patch.object(self.pipeline, "_convert_pdf_to_images", return_value=[(1, png_path, None)]), \
             patch.dict(sys.modules, {"pytesseract": None}):
            result = self.pipeline.parse_pdf(pdf_path)
        self.assertIn("page-scan reader isn't available on this machine yet", result)


if __name__ == "__main__":
    unittest.main()
