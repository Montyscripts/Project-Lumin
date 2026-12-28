"""
Vision auto-pull + honesty floor tests (Dec 27, 2026).

The live failure: with only llama3.2:3b installed (a text-only
model), the owner attached the app's own logo and asked "what is
this an image of?" Lumin answered with a fabricated "Visual
Overview" — a cybernetic subject, orange and lime-green colors —
invented by the pixel-sampler fallback. It never saw the picture.

The owner's rule: a user who has never heard of a vision model
attaches a picture and gets a real answer. So:

1. An image turn with NO vision-capable model installed auto-pulls
   one (governor-aware choice), then the vision model answers.
2. If the pull fails / the machine is offline, the answer is a
   plain admission — never an invented description.
3. A vision model already installed means no pull, direct routing.
4. The exact live case (PNG, no extractable text, no vision model,
   pull unavailable) yields the admission only.
5. The honesty floor is generic: any file type the pipeline cannot
   actually read gets a plain admission, not placeholder content.

All Ollama traffic is mocked — no network.
"""

import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from core.agent import LuminAgent
from core.upload_pipeline import UploadPipeline
from tools.registry import ToolRegistry, vision_unavailable_text

# Minimal valid 1x1 PNG (no text, nothing to OCR).
PNG_1PX = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xff\xff?'
    b'\x00\x05\xfe\x02\xfe\xa7V\x01\x00\x00\x00\x00IEND\xaeB`\x82'
)

REAL_DESCRIPTION = "A glossy blue planet with silver rings on a dark background."


class _FakeGovernor:
    """Deterministic governor: the sandbox's real hardware profile
    must not decide which model a test expects to be pulled."""

    def __init__(self, sys_class="High-End Desktop Class", vision_ok=True):
        self._cls = sys_class
        self._vision_ok = vision_ok

    def classify_system_class(self, hw=None):
        return self._cls

    def is_feature_permitted(self, feature):
        return (self._vision_ok, "" if self._vision_ok else "denied by test governor")

    def is_model_allowed(self, model):
        return (True, "")

    def filter_allowed_models(self, models):
        return models


class _StubRegistry:
    """Tool registry stand-in returning a fixed describe_image text."""

    def __init__(self, text):
        self.text = text
        self.calls = []

    def execute_tool(self, tool_name, *args, **kwargs):
        self.calls.append((tool_name, args, kwargs))
        return self.text

    def _resolve_path(self, p):
        return os.path.abspath(p)


def _text_only_provider():
    prov = MagicMock()
    prov.list_models.return_value = ["llama3.2:3b"]
    return prov


class TestVisionAutoPull(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.img_path = os.path.join(self.temp_dir, "logo.png")
        with open(self.img_path, "wb") as f:
            f.write(PNG_1PX)

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _make_agent(self, models, governor=None):
        with patch.object(LuminAgent, "_init_mcp_server", return_value=None), \
             patch.object(LuminAgent, "_ensure_starter_model", return_value=None), \
             patch.object(LuminAgent, "_fetch_local_models", return_value=list(models)):
            agent = LuminAgent(memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        # Isolate from the repo's real agent_config.json.
        agent.config = {}
        agent.offline_mode = False
        agent.force_model = None
        agent.local_models = list(models)
        agent.resource_governor = governor or _FakeGovernor()
        return agent

    def _wire_pull(self, agent, state, succeed=True):
        """Install a fake _pull_model_background + dynamic model list.
        Returns the list of pulled model names."""
        pull_calls = []

        def fake_pull(name):
            pull_calls.append(name)
            if succeed:
                state["models"] = ["llama3.2:3b", name]
                return f"Model {name} is downloaded and ready."
            return (f"Couldn't pull {name} — check that Ollama is "
                    f"running and the name is right, then try again.")

        agent._pull_model_background = fake_pull
        agent._fetch_local_models = lambda: list(state["models"])
        return pull_calls

    # (a) Image turn, only a text model installed, AUTO -> auto-pull,
    #     vision model answers; never pulls twice.
    def test_auto_pull_on_first_image_turn(self):
        state = {"models": ["llama3.2:3b"]}
        agent = self._make_agent(["llama3.2:3b"])
        pull_calls = self._wire_pull(agent, state, succeed=True)
        agent.tool_registry = _StubRegistry(REAL_DESCRIPTION)

        text = agent._describe_image_for_turn(self.img_path, "what is this an image of?")
        self.assertEqual(pull_calls, ["qwen2.5vl:7b"])
        self.assertIn("glossy blue planet", text)

        # Second image turn: vision model now installed — no new pull.
        text2 = agent._describe_image_for_turn(self.img_path, "and this one?")
        self.assertEqual(pull_calls, ["qwen2.5vl:7b"])
        self.assertIn("glossy blue planet", text2)

    # Governor-aware choice: low-resource machines get moondream.
    def test_low_resource_governor_pulls_moondream(self):
        state = {"models": ["llama3.2:3b"]}
        agent = self._make_agent(
            ["llama3.2:3b"],
            governor=_FakeGovernor(sys_class="Laptop / Low-Resource Class"),
        )
        pull_calls = self._wire_pull(agent, state, succeed=True)
        agent.tool_registry = _StubRegistry(REAL_DESCRIPTION)

        agent._describe_image_for_turn(self.img_path, "what is this?")
        self.assertEqual(pull_calls, ["moondream"])

    # (b) Pull fails -> plain admission, no invented description.
    def test_pull_failure_gives_plain_admission(self):
        state = {"models": ["llama3.2:3b"]}
        agent = self._make_agent(["llama3.2:3b"])
        pull_calls = self._wire_pull(agent, state, succeed=False)
        agent.tool_registry = ToolRegistry(base_dir=self.temp_dir)

        with patch("llm.providers.get_provider", return_value=_text_only_provider()):
            text = agent._describe_image_for_turn(self.img_path, "what is this an image of?")

        self.assertEqual(pull_calls, ["qwen2.5vl:7b"])
        self.assertIn("can't look at this image yet", text.lower())
        self.assertNotIn("Visual Overview", text)
        self.assertNotIn("cybernetic", text.lower())

    # (c) Vision model already installed -> no pull, routed directly.
    def test_vision_model_already_installed_no_pull(self):
        state = {"models": ["llama3.2:3b", "qwen2.5vl:7b"]}
        agent = self._make_agent(["llama3.2:3b", "qwen2.5vl:7b"])
        pull_calls = self._wire_pull(agent, state, succeed=True)
        agent.tool_registry = _StubRegistry(REAL_DESCRIPTION)

        text = agent._describe_image_for_turn(self.img_path, "what is this an image of?")
        self.assertEqual(pull_calls, [])
        self.assertIn("glossy blue planet", text)

    # Offline Mode: no pull is attempted, admission is served.
    def test_offline_mode_blocks_pull(self):
        state = {"models": ["llama3.2:3b"]}
        agent = self._make_agent(["llama3.2:3b"])
        agent.offline_mode = True
        pull_calls = self._wire_pull(agent, state, succeed=True)

        self.assertIsNone(agent._ensure_vision_capability())
        self.assertEqual(pull_calls, [])

    # Governor denial: no pull either.
    def test_governor_denial_blocks_pull(self):
        state = {"models": ["llama3.2:3b"]}
        agent = self._make_agent(
            ["llama3.2:3b"], governor=_FakeGovernor(vision_ok=False))
        pull_calls = self._wire_pull(agent, state, succeed=True)

        self.assertIsNone(agent._ensure_vision_capability())
        self.assertEqual(pull_calls, [])

    # Lock interaction: a locked text model is disclosed when the
    # vision model answers the image instead.
    def test_locked_text_model_gets_disclosure(self):
        agent = self._make_agent(["llama3.2:3b", "qwen2.5vl:7b"])
        agent.force_model = "llama3.2:3b"
        agent.tool_registry = _StubRegistry(REAL_DESCRIPTION)

        text = agent._describe_image_for_turn(self.img_path, "what is this an image of?")
        self.assertIn("glossy blue planet", text)
        self.assertIn(
            "llama3.2:3b can't see pictures, so qwen2.5vl:7b looked at this one",
            text,
        )

    # Attachment seam: stored admission is replaced by the real
    # description once the auto-pull lands.
    def test_attachment_seam_heals_after_pull(self):
        state = {"models": ["llama3.2:3b"]}
        agent = self._make_agent(["llama3.2:3b"])
        self._wire_pull(agent, state, succeed=True)
        agent.tool_registry = _StubRegistry(REAL_DESCRIPTION)
        agent.upload_pipeline = SimpleNamespace(
            index_document_chunks=lambda *a, **k: None)
        meta = SimpleNamespace(
            file_path=self.img_path,
            original_name="logo.png",
            parsed_content=vision_unavailable_text("logo.png"),
            parsed_summary="Image Asset: logo.png (Not visually analyzed — no vision model available)",
        )

        agent._heal_image_attachment(self.img_path, [meta])

        self.assertEqual(meta.parsed_content, REAL_DESCRIPTION)
        self.assertIn("Visual Content Analyzed", meta.parsed_summary)
        self.assertEqual(agent.last_analyzed_image_description, REAL_DESCRIPTION)

    # The exact live route: "what is this an image of?" over a stored
    # image upload must return the admission plainly when no vision
    # model can be had — not a "grounded summary" of invented content.
    def test_grounded_path_serves_admission_not_fabrication(self):
        state = {"models": ["llama3.2:3b"]}
        agent = self._make_agent(["llama3.2:3b"])
        self._wire_pull(agent, state, succeed=False)
        admission = vision_unavailable_text("logo.png")
        agent.tool_registry = _StubRegistry(admission)
        meta = SimpleNamespace(
            file_type="image", file_path=self.img_path,
            parsed_content=admission,
        )
        agent.upload_pipeline = SimpleNamespace(
            get_recent_uploads=lambda limit=3: [meta],
            get_relevant_chunks=lambda *a, **k: admission,
        )
        agent.last_analyzed_content = admission

        out = agent._execute_single_intent("what is this an image of?")
        self.assertIsNotNone(out)
        self.assertIn("can't look at this image yet", out.lower())
        self.assertNotIn("grounded summary", out.lower())
        self.assertNotIn("Visual Overview", out)
        self.assertNotIn("cybernetic", out.lower())


class TestHonestyFloorPipeline(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.workspace_dir = os.path.join(self.temp_dir, "uploads")
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.img_path = os.path.join(self.temp_dir, "logo.png")
        with open(self.img_path, "wb") as f:
            f.write(PNG_1PX)

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    # (d) The exact live case through the real pipeline: PNG with no
    # extractable text + no vision model -> admission only, and the
    # summary must not claim the content was analyzed.
    def test_parse_image_no_vision_is_honest(self):
        registry = ToolRegistry(base_dir=self.temp_dir)
        pipeline = UploadPipeline(workspace_dir=self.workspace_dir, tool_registry=registry)
        try:
            with patch("llm.providers.get_provider", return_value=_text_only_provider()):
                meta = pipeline.process_file(self.img_path, original_name="logo.png")
        finally:
            pipeline.cleanup()

        self.assertEqual(meta.file_type, "image")
        self.assertIn("can't look at this image yet", meta.parsed_content.lower())
        self.assertNotIn("Visual Overview", meta.parsed_content)
        self.assertNotIn("cybernetic", meta.parsed_content.lower())
        self.assertNotIn("Visual Content Analyzed", meta.parsed_summary)
        self.assertIn("Not visually analyzed", meta.parsed_summary)

    # A vision model that refuses must not be quoted, and its refusal
    # must not be replaced by an invented description either.
    def test_describe_image_vision_refusal_falls_to_admission(self):
        registry = ToolRegistry(base_dir=self.temp_dir)
        prov = MagicMock()
        prov.list_models.return_value = ["qwen2.5vl:7b"]
        prov.generate.return_value = (
            "I'm sorry, but as per our guidelines, I cannot provide a "
            "description of any visual content."
        )
        with patch("llm.providers.get_provider", return_value=prov):
            res = registry.execute_tool("describe_image", self.img_path)
        res_str = res.output if hasattr(res, "output") else str(res)
        self.assertNotIn("as per our guidelines", res_str.lower())
        self.assertNotIn("Visual Overview", res_str)
        self.assertIn("can't look at this image yet", res_str.lower())

    # Generic floor: a file type with no real parser gets a plain
    # admission — never placeholder text masquerading as content.
    def test_parse_generic_unknown_type_admission(self):
        pipeline = UploadPipeline(workspace_dir=self.workspace_dir)
        try:
            dat_path = os.path.join(self.temp_dir, "data.dat")
            with open(dat_path, "wb") as f:
                f.write(b"\x00\x01\x02binaryblob")
            out = pipeline.parse_generic_file(dat_path)
        finally:
            pipeline.cleanup()
        self.assertIn("can't read this kind of file yet", out.lower())
        self.assertNotIn("registered in upload pipeline", out.lower())


if __name__ == "__main__":
    unittest.main()
