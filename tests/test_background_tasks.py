"""Tests for the Dec 15, 2026 background-multitasking fix round.

The user wants to hold a conversation with Lumin while it does things in
the background: a long task (search, model pull, file work) starts in the
background, the user keeps talking, and the result is delivered when it's
ready — instead of the user waiting in silence.

These tests pin the contract:
* starting a task returns immediately (the conversation is not blocked);
* a new message is answered while the task is still running;
* the completed result is delivered exactly once, on a later turn;
* failures are captured as a failed task, never raised into the chat;
* "what's running?" / "is my search done?" reports live status;
* model-pull requests are recognised as background work too.

No real network, Ollama, or microphone is used anywhere in this file.
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.agent import Agent
from core.background_tasks import BackgroundTaskManager


def _wait_until(predicate, timeout=10.0, interval=0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


# --------------------------------------------------------------------------
# The manager on its own
# --------------------------------------------------------------------------
class TestBackgroundTaskManager(unittest.TestCase):
    def setUp(self):
        self.mgr = BackgroundTaskManager()

    def test_start_returns_immediately_while_work_runs(self):
        started = threading.Event()
        finished = threading.Event()

        def slow_job():
            started.set()
            finished.wait(timeout=5)
            return "slow result"

        t0 = time.time()
        task_id = self.mgr.start("slow job", slow_job)
        self.assertLess(time.time() - t0, 0.5, "start() must not block")
        self.assertTrue(started.wait(timeout=2))
        task = self.mgr.get(task_id)
        self.assertEqual(task.status, "running")
        self.assertEqual(task.label, "slow job")
        finished.set()
        self.assertTrue(_wait_until(
            lambda: self.mgr.get(task_id).status == "done"))
        self.assertEqual(self.mgr.get(task_id).result, "slow result")

    def test_completed_result_is_collected_exactly_once(self):
        task_id = self.mgr.start("quick job", lambda: "done-result")
        self.assertTrue(_wait_until(
            lambda: self.mgr.get(task_id).status == "done"))
        first = self.mgr.collect_completed()
        self.assertEqual([t.task_id for t in first], [task_id])
        self.assertEqual(first[0].result, "done-result")
        # Second collection delivers nothing — no duplicate deliveries.
        self.assertEqual(self.mgr.collect_completed(), [])

    def test_failure_is_captured_not_raised(self):
        def boom():
            raise RuntimeError("kaboom")

        task_id = self.mgr.start("failing job", boom)
        self.assertTrue(_wait_until(
            lambda: self.mgr.get(task_id).status == "failed"))
        task = self.mgr.get(task_id)
        self.assertIn("kaboom", task.error)
        delivered = self.mgr.collect_completed()
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0].status, "failed")

    def test_status_summary_lists_running_and_done(self):
        gate = threading.Event()
        self.mgr.start("waiting job", lambda: gate.wait(timeout=5) or "x")
        quick = self.mgr.start("quick job", lambda: "y")
        self.assertTrue(_wait_until(
            lambda: self.mgr.get(quick).status == "done"))
        summary = self.mgr.status_summary()
        self.assertIn("waiting job", summary)
        self.assertIn("still running", summary)
        self.assertIn("quick job", summary)
        self.assertIn("done", summary)
        gate.set()

    def test_status_summary_with_no_tasks(self):
        self.assertIn("No background tasks", self.mgr.status_summary())

    def test_unknown_task_is_none(self):
        self.assertIsNone(self.mgr.get("task-999"))


# --------------------------------------------------------------------------
# The agent flow: start in background, keep talking, get the result
# --------------------------------------------------------------------------
class TestAgentBackgroundFlow(unittest.TestCase):
    def setUp(self):
        # Tmp memory file: a bare Agent() writes turns into the repo's
        # real agent_memory.json, polluting the working copy.
        self.temp_dir = tempfile.mkdtemp()
        self.agent = Agent(memory_file=os.path.join(self.temp_dir, "agent_memory.json"))

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_conversation_continues_while_task_runs(self):
        """The exact scenario from the report: start a slow search in the
        background, keep talking, get the result when it's ready."""
        started = threading.Event()

        def slow_research(query, model):
            started.set()
            time.sleep(1.0)
            return f"Research done: {query}"

        with patch.object(self.agent, "_handle_grounded_research_query",
                          side_effect=slow_research):
            # Start: must answer at once, not after the 1s job.
            t0 = time.time()
            ack = self.agent.process_query(
                "research quantum computers in the background")
            self.assertLess(time.time() - t0, 1.0,
                            "background start blocked the conversation")
            self.assertIn("background", ack.lower())
            self.assertIn("task-1", ack)
            self.assertTrue(started.wait(timeout=2))

            # While it runs: a status question is answered, not queued.
            status = self.agent.process_query("what's running?")
            self.assertIn("still running", status)
            self.assertIn("task-1", status)

            # When it finishes: the result is delivered on the next turn.
            self.assertTrue(_wait_until(
                lambda: self.agent.background_tasks.get("task-1").status == "done"))
            delivered = self.agent._collect_background_deliveries()
            self.assertEqual(len(delivered), 1)
            self.assertIn("Research done: quantum computers", delivered[0])
            # Delivered once only.
            self.assertEqual(self.agent._collect_background_deliveries(), [])

    def test_background_delivery_is_printed_on_next_turn(self):
        """A finished job's result is handed to the user at the top of the
        next process_query turn, before the new message is answered."""
        import io
        from contextlib import redirect_stdout

        def slow_research(query, model):
            time.sleep(0.5)
            return "background answer here"

        with patch.object(self.agent, "_handle_grounded_research_query",
                          side_effect=slow_research):
            self.agent.process_query("research black holes in the background")
            self.assertTrue(_wait_until(
                lambda: self.agent.background_tasks.get("task-1").status == "done"))
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.agent.process_query("what's running?")
            printed = buf.getvalue()
            self.assertIn("background answer here", printed)
            # The delivery comes before the status answer in the same turn.
            self.assertLess(printed.index("background answer here"),
                            printed.index("Background tasks:"))

    def test_status_query_with_no_tasks(self):
        out = self.agent.process_query("what's running?")
        self.assertIn("No background tasks", out)

    def test_background_request_detection(self):
        req = self.agent._extract_background_request(
            "research quantum computers in the background")
        self.assertEqual(req, {"kind": "research", "query": "quantum computers"})
        req = self.agent._extract_background_request(
            "pull llama3.2:3b in the background")
        self.assertEqual(req, {"kind": "model_pull", "model": "llama3.2:3b"})
        req = self.agent._extract_background_request(
            "search for cheap flights while I keep talking")
        self.assertEqual(req["kind"], "research")
        self.assertIn("cheap flights", req["query"])
        self.assertIsNone(self.agent._extract_background_request(
            "research quantum computers"))
        self.assertEqual(
            self.agent._extract_background_request("keep working on that"),
            {"kind": "empty"})

    def test_background_status_query_detection(self):
        for q in ("what's running?", "is my search done?",
                  "check on my task", "any updates"):
            self.assertTrue(self.agent._is_background_status_query(q),
                            f"missed status query: {q}")
        self.assertFalse(self.agent._is_background_status_query(
            "how was your day"))

    def test_model_pull_background_uses_ollama_pull_endpoint(self):
        """The background pull POSTs to Ollama /api/pull (same endpoint the
        /api/models/pull route uses) and reports success."""
        seen = {}

        class _FakeResp:
            status = 200

            def read(self):
                return json.dumps({"status": "success"}).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(req, timeout=600):
            seen["url"] = req.full_url
            seen["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResp()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            with patch.object(self.agent, "_fetch_local_models",
                              return_value=["llama3.2:3b"]):
                result = self.agent._pull_model_background("llama3.2:3b")
        self.assertTrue(seen["url"].endswith("/api/pull"))
        self.assertEqual(seen["body"]["name"], "llama3.2:3b")
        self.assertIn("downloaded and ready", result)


if __name__ == "__main__":
    unittest.main()
