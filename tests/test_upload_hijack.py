"""
Tests for the upload-hijack fix (Dec 16, 2026).

The user asked "what do you think about free will" with a code file sitting
in the upload workspace from an earlier turn. The agent answered with a
code review of the file instead of answering about free will. Two
separate failures combined:

1. DEEP DETECTION was NOT the problem: the working copy classifies
   "what do you think about free will" as deep and routes to the 8B.
   The user's log (Task='other' -> llama3.2:3b, "fast response") matches
   the pre-deep-fix build exactly — he was running the old build, not
   the Dec 15 ~20:08 HUB zip. The end-to-end test below pins the
   correct behavior so a regression is caught here, not on his machine.
2. UPLOAD PIPELINE HIJACK was a live bug: the workspace search fired
   on any query containing "what" whenever a file existed, and the
   file content was prepended to the prompt (file first, question
   last), so the small model latched onto the file. Same class of bug
   as the old "video" confusion.

The fixes guarded by these tests:
1. The workspace search fires ONLY when the question actually refers
   to a file (file-anchored references), never on bare question words.
2. The implicit follow-up injection fires ONLY on file-anchored
   references (bare "about"/"it"/"who" no longer qualify).
3. Whenever file context IS injected, the user's question leads the
   prompt and the file is labeled reference material to use only if
   the question is about it.
4. The no-models video override fires only when the question is about
   the video.
5. The turn's task is classified from the QUESTION, not from the
   attachment file names: a ".txt" attachment plus the word "what"
   used to force document_analysis, so a deep question lost its deep
   routing (and its 8B model) to a document model.
"""

import io
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from core.agent import LuminAgent
from core.upload_pipeline import UploadMetadata, UploadPipeline


class TestUploadHijack(unittest.TestCase):
    MARKER = "ZEBRA_MARKER_HIJACK_TEST"
    VIDEO_MARKER = "VIDEO_MARKER_HIJACK_TEST"

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.uploads_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.uploads_dir, exist_ok=True)
        self._patches = [
            patch.object(LuminAgent, "_init_mcp_server", return_value=None),
            patch.object(LuminAgent, "_ensure_starter_model", return_value=None),
            patch.object(
                LuminAgent, "_fetch_local_models",
                return_value=["dolphin3:latest", "llama3.1:8b", "llama3.2:3b"],
            ),
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        self.agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json")
        )
        # Point the upload pipeline at a tmp workspace so tests never
        # touch the repo's real uploads/ directory.
        self.agent.upload_pipeline = UploadPipeline(workspace_dir=self.uploads_dir)
        self.agent.tool_registry.upload_pipeline = self.agent.upload_pipeline
        self.agent.local_models = ["dolphin3:latest", "llama3.1:8b", "llama3.2:3b"]
        # This VM has little RAM, so the resource governor's RAM-based
        # cap filters the 8B models out and the deep path would fall
        # back to the 3B. The user's machine (32 GB) allows them, so the
        # tests must too — otherwise they cannot prove the 8B is
        # actually selected on a deep turn.
        if getattr(self.agent, "resource_governor", None) is not None:
            self.agent.resource_governor.filter_allowed_models = (
                lambda models: list(models)
            )
        self.agent.ollama_client.generate_content = MagicMock(
            return_value="canned answer"
        )
        self.agent.play_speech_response = MagicMock()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _seed_stale_file(self, content=None, name="notes.txt"):
        path = os.path.join(self.temp_dir, name)
        with open(path, "w") as f:
            f.write(content or f"{self.MARKER} alpha beta gamma")
        return self.agent.upload_pipeline.process_file(path, original_name=name)

    def _run(self, query, **kwargs):
        old_stdout = sys.stdout
        sys.stdout = buffer = io.StringIO()
        try:
            result = self.agent.process_query(query, **kwargs)
        finally:
            sys.stdout = old_stdout
        return result, buffer.getvalue()

    def _prompt(self):
        return self.agent.ollama_client.generate_content.call_args.kwargs["prompt"]

    def _model(self):
        return self.agent.ollama_client.generate_content.call_args.kwargs["model"]

    def test_stale_file_does_not_hijack_deep_question(self):
        """The user's exact failure: a stale file in the workspace must not
        override an unrelated deep question, and the question must still
        route to the 8B thinking partner (not the fast 3B)."""
        self._seed_stale_file()
        _, out = self._run("what do you think about free will")
        self.assertNotIn(self.MARKER, self._prompt())
        self.assertIn(self._model(), ("dolphin3:latest", "llama3.1:8b"))
        self.assertIn("deep conversation", out)

    def test_file_question_still_uses_uploaded_file(self):
        """The gate must not over-correct: a question that IS about the
        file still gets the file's content."""
        self._seed_stale_file()
        self._run("summarize this document")
        self.assertIn(self.MARKER, self._prompt())

    def test_archive_questions_still_use_workspace(self):
        """Archive questions from the existing suite keep working."""
        self._seed_stale_file(name="plan.txt")
        self._run("What files are inside this archive and what do the text documents say?")
        # The file is a plain text file, not an archive, so the workspace
        # search still returns it as the most recent upload.
        self.assertIn(self.MARKER, self._prompt())

    def test_implicit_followup_does_not_fire_on_about(self):
        """A file analyzed in an earlier turn, then removed from the
        workspace, must not be pulled back in by the word "about" in an
        unrelated question."""
        meta = self._seed_stale_file()
        self.agent.upload_pipeline.metadata_store.clear()
        self.agent.last_analyzed_file = meta.file_path
        self.agent.last_analyzed_content = meta.parsed_content
        self._run("what do you think about free will")
        self.assertNotIn(self.MARKER, self._prompt())

    def test_implicit_followup_still_fires_on_file_reference(self):
        """Same setup, but a follow-up that actually refers to the file
        still gets its content."""
        meta = self._seed_stale_file()
        self.agent.upload_pipeline.metadata_store.clear()
        self.agent.last_analyzed_file = meta.file_path
        self.agent.last_analyzed_content = meta.parsed_content
        self._run("explain it")
        self.assertIn(self.MARKER, self._prompt())

    def test_same_turn_upload_puts_question_first(self):
        """A file uploaded in the same turn is still provided as context,
        but the user's question leads the prompt and the file is labeled
        reference material to ignore unless the question is about it."""
        path = os.path.join(self.temp_dir, "notes.txt")
        with open(path, "w") as f:
            f.write(f"{self.MARKER} alpha beta gamma")
        _, out = self._run(
            "what do you think about free will",
            attachments_input=[{
                "path": path, "name": "notes.txt",
                "mimeType": "text/plain", "type": "file",
            }],
        )
        prompt = self._prompt()
        self.assertIn("ignore the reference material", prompt)
        self.assertLess(
            prompt.index("what do you think about free will"),
            prompt.index(self.MARKER),
        )
        self.assertIn(self._model(), ("dolphin3:latest", "llama3.1:8b"))
        # The attachment must not flip the task: the question is a deep
        # open-chat question, not a document task.
        self.assertIn("Task='other'", out)
        self.assertNotIn("Task='document_analysis'", out)

    def test_same_turn_file_question_still_routes_to_document(self):
        """Guard against over-correction: a same-turn upload whose
        question IS about the file still routes as a document task and
        still gets the file's content."""
        path = os.path.join(self.temp_dir, "notes.txt")
        with open(path, "w") as f:
            f.write(f"{self.MARKER} alpha beta gamma")
        _, out = self._run(
            "summarize this document",
            attachments_input=[{
                "path": path, "name": "notes.txt",
                "mimeType": "text/plain", "type": "file",
            }],
        )
        self.assertIn(self.MARKER, self._prompt())
        self.assertIn("Task='document_analysis'", out)

    def test_no_models_video_override_needs_file_question(self):
        """With no models installed, a video sitting in the session used
        to override EVERY question. It may only answer a question that
        is actually about the video."""
        meta = UploadMetadata(
            upload_id="vid1", original_name="clip.mp4", safe_name="clip.mp4",
            file_path=os.path.join(self.uploads_dir, "clip.mp4"), file_size=123,
            mime_type="video/mp4", file_type="video", upload_time="2026-12-16",
            file_hash="abc123",
            parsed_content=f"{self.VIDEO_MARKER} keyframe analysis",
        )
        self.agent.upload_pipeline.metadata_store["vid1"] = meta
        self.agent.local_models = []
        with patch.object(LuminAgent, "_fetch_local_models", return_value=[]):
            _, out = self._run("what do you think about free will")
            self.assertNotIn(self.VIDEO_MARKER, out)
            _, out2 = self._run("describe this video")
            self.assertIn(self.VIDEO_MARKER, out2)

    def test_file_reference_gate(self):
        """Unit-level pin of the gate: bare question words never count,
        file-anchored references always do."""
        agent = self.agent
        no_ref = [
            "what do you think about free will",
            "what is consciousness",
            "how was your day",
            "what is the capital of France",
            "summarize the French Revolution",
            "what is the weather in Denver",
            "what did they say",
            "who won the World Series",
            "how do I fix my bike",
        ]
        yes_ref = [
            "summarize this document",
            "analyze the file",
            "what files are inside this archive",
            "what do the text documents say",
            "list the contents of this archive",
            "who has the highest salary in the spreadsheet",
            "explain it",
            "describe this video",
            "transcribe it",
            "compare these files",
        ]
        for q in no_ref:
            self.assertFalse(agent._query_references_uploaded_file(q), q)
        for q in yes_ref:
            self.assertTrue(agent._query_references_uploaded_file(q), q)


if __name__ == "__main__":
    unittest.main()
