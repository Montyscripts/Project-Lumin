"""ToolResult-through-speech regression tests (Dec 17, 2026).

The user's live terminal log, Dec 17: every successful tool call printed
its formatted response and then immediately crashed the turn —

    User Input: open youtube
    >>> [TOOL START]: open_url
    >>> [TOOL END]: open_url (Status: SUCCESS)
    Agent Response: [SUCCESS] Tool 'open_url':
      • Completed:
        - Opened URL in default system web browser: https://www.youtube.com
    [System Error]: Core execution loop failure: expected string or
    bytes-like object, got 'ToolResult'

Same after "open google" and "open 1tube.org".

Root cause: _execute_single_intent returns execute_tool's raw
ToolResult unconverted (core/agent.py, the known-web-apps branch and
the raw-URL branch). process_query's direct-command path prints it
fine (f-string -> ToolResult.__str__), then hands the OBJECT to
play_speech_response, whose first step is _strip_tts_meta — a compiled
regex .sub("", text) — and re raises TypeError on a ToolResult. The
terminal loop's catch-all then printed the [System Error] line.

The fix renders any non-string to its display text at the top of
play_speech_response (the one funnel every spoken response passes
through), before the regex work. Displayed output is unchanged; the
error is gone.

These tests drive the real process_query direct-command path with the
registry stubbed to return a genuine ToolResult — the same object the
real open_url returns — for all three inputs from the user's log.
"""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.agent import LuminAgent
from tools.registry import ToolResult


def _open_url_result(url):
    return ToolResult(
        status="success",
        tool="open_url",
        completed=[f"Opened URL in default system web browser: {url}"],
        succeeded=f"Opened URL in default system web browser: {url}",
    )


class _ToolResultAgentCase(unittest.TestCase):
    """Base: a real LuminAgent whose registry returns real ToolResults
    for open_url, with local TTS playback disabled via the documented
    env switch so no audio stack is touched."""

    def setUp(self):
        self._env = patch.dict(os.environ, {"LUMIN_DISABLE_LOCAL_TTS": "1"})
        self._env.start()
        self.addCleanup(self._env.stop)
        tmp = tempfile.mkdtemp()
        self.agent = LuminAgent(
            memory_file=os.path.join(tmp, "agent_memory.json"))
        real_execute = self.agent.tool_registry.execute_tool

        def fake_execute(tool_name, *args, **kwargs):
            if tool_name == "open_url":
                return _open_url_result(args[0] if args else "")
            return real_execute(tool_name, *args, **kwargs)

        self.agent.tool_registry.execute_tool = fake_execute

    def run_query(self, text):
        buf = io.StringIO()
        with redirect_stdout(buf):
            result = self.agent.process_query(text)
        return result, buf.getvalue()


class TestToolResultDirectCommands(_ToolResultAgentCase):
    """The three inputs from the user's Dec 17 log."""

    def test_open_youtube_no_system_error(self):
        result, out = self.run_query("open youtube")
        self.assertNotIn("[System Error]", out)
        self.assertNotIn("Core execution loop failure", out)
        self.assertIn("Agent Response: [SUCCESS] Tool 'open_url':", out)
        self.assertIn(
            "Opened URL in default system web browser: "
            "https://www.youtube.com", out)
        self.assertIsInstance(result, ToolResult)

    def test_open_google_no_system_error(self):
        result, out = self.run_query("open google")
        self.assertNotIn("[System Error]", out)
        self.assertNotIn("Core execution loop failure", out)
        self.assertIn("Agent Response: [SUCCESS] Tool 'open_url':", out)
        self.assertIn(
            "Opened URL in default system web browser: "
            "https://www.google.com", out)

    def test_open_raw_url_no_system_error(self):
        result, out = self.run_query("open 1tube.org")
        self.assertNotIn("[System Error]", out)
        self.assertNotIn("Core execution loop failure", out)
        self.assertIn("Agent Response: [SUCCESS] Tool 'open_url':", out)
        self.assertIn("1tube.org", out)

    def test_display_text_unchanged(self):
        """The formatted block users see must stay byte-identical —
        the fix removes the error, not any of the tool output."""
        _, out = self.run_query("open youtube")
        self.assertIn(
            "[SUCCESS] Tool 'open_url':\n"
            "  • Completed:\n"
            "    - Opened URL in default system web browser: "
            "https://www.youtube.com",
            out,
        )


class TestPlaySpeechResponseAcceptsToolResult(_ToolResultAgentCase):
    """The boundary itself: speech must accept a ToolResult the same
    way it accepts a string."""

    def test_toolresult_does_not_raise(self):
        res = _open_url_result("https://www.youtube.com")
        # Must not raise TypeError (re on a ToolResult) or anything else.
        self.agent.play_speech_response(res)

    def test_plain_string_still_works(self):
        self.agent.play_speech_response("Opened YouTube for you.")

    def test_failed_toolresult_does_not_raise(self):
        res = ToolResult(
            status="failed", tool="open_url",
            failed="browser unavailable", error="browser unavailable",
        )
        self.agent.play_speech_response(res)


if __name__ == "__main__":
    unittest.main()
