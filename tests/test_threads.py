"""
Tests for persistent conversation threads (Dec 15, 2026).

The user wants long intellectual conversations stored on disk — not a
temp file (lost on restart), the full thread, not just semantic
snippets. Text is tiny: a lifetime of conversations is a few GB at
most, so his 2TB drive is more than enough. The real limit is the
model's 4096-token context window, so long threads are carried as a
running summary + kept messages verbatim + recent turns.

The fixes guarded by these tests:
1. Every turn is appended to a persistent thread in agent_memory.json
   (built on the existing memory system, not a replacement), and a
   fresh MemoryManager loading the same file sees the full thread —
   the conversation survives restarts.
2. Deleting a message removes it from disk for good — re-reading the
   file shows it gone, and the live short-term context loses it too.
3. Keeping (pinning) a message guarantees it survives trimming and
   summarization: pinned messages stay in the short-term context
   verbatim while older unpinned turns are compressed away.
4. The running summary preserves the THREAD of a discussion
   (positions, open questions, claims/counterclaims), not just facts.
5. The web UI's edits are picked up: refresh_threads_from_disk sees
   a message deleted by another writer and drops it from memory.
6. Thread chat commands (list / new / open / delete / keep) work
   through the agent.
"""

import json
import os
import tempfile
import unittest

from core.agent import LuminAgent
from memory.manager import MemoryManager


class ThreadTestBase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.memfile = os.path.join(self.tmpdir.name, "agent_memory.json")
        self.mm = MemoryManager(filepath=self.memfile, client=None)

    def tearDown(self):
        self.tmpdir.cleanup()

    def _read_file(self):
        with open(self.memfile, "r", encoding="utf-8") as f:
            return json.load(f)

    def _add_turns(self, mm, n, prefix="turn"):
        for i in range(n):
            mm.add_context("user", f"{prefix} user {i}: what do you think about free will")
            mm.add_context("ai", f"{prefix} ai {i}: here is a thoughtful reply about free will")


class TestThreadPersistence(ThreadTestBase):
    def test_turns_create_and_persist_a_thread(self):
        self._add_turns(self.mm, 3)
        self.assertTrue(self.mm.active_thread_id)
        data = self._read_file()
        self.assertIn("threads", data)
        thread = data["threads"][self.mm.active_thread_id]
        self.assertEqual(len(thread["messages"]), 6)
        self.assertEqual(thread["messages"][0]["speaker"], "user")
        self.assertTrue(all(m.get("id") for m in thread["messages"]))

    def test_thread_survives_restart(self):
        self._add_turns(self.mm, 3)
        tid = self.mm.active_thread_id
        mm2 = MemoryManager(filepath=self.memfile, client=None)
        self.assertIn(tid, mm2.threads)
        self.assertEqual(len(mm2.threads[tid]["messages"]), 6)
        self.assertEqual(mm2.active_thread_id, tid)

    def test_new_thread_archives_the_old_one(self):
        self._add_turns(self.mm, 2)
        old_id = self.mm.active_thread_id
        new = self.mm.new_thread()
        self.assertNotEqual(new["id"], old_id)
        self.assertEqual(len(self.mm.short_term_context), 0)
        # The old thread is still on disk with all its messages.
        data = self._read_file()
        self.assertEqual(len(data["threads"][old_id]["messages"]), 4)
        self.assertEqual(len(data["threads"]), 2)

    def test_open_thread_resumes_where_it_left_off(self):
        self._add_turns(self.mm, 2, prefix="first")
        first_id = self.mm.active_thread_id
        self.mm.new_thread()
        self._add_turns(self.mm, 1, prefix="second")
        opened = self.mm.open_thread(first_id)
        self.assertEqual(opened["id"], first_id)
        self.assertEqual(self.mm.active_thread_id, first_id)
        texts = [m["text"] for m in self.mm.short_term_context]
        self.assertTrue(any("first user 0" in t for t in texts))
        self.assertFalse(any("second user 0" in t for t in texts))

    def test_list_threads_newest_first(self):
        self._add_turns(self.mm, 1, prefix="a")
        first = self.mm.active_thread_id
        self.mm.new_thread("Second thread")
        listed = self.mm.list_threads()
        self.assertEqual(len(listed), 2)
        self.assertEqual(listed[0]["title"], "Second thread")
        self.assertTrue(listed[0]["active"])
        self.assertEqual(listed[1]["id"], first)
        self.assertEqual(listed[1]["message_count"], 2)


class TestThreadDeleteAndKeep(ThreadTestBase):
    def test_delete_message_removes_it_from_disk_for_good(self):
        self._add_turns(self.mm, 2)
        thread = self.mm.threads[self.mm.active_thread_id]
        victim = thread["messages"][1]
        self.assertTrue(self.mm.delete_thread_message(thread["id"], victim["id"]))
        data = self._read_file()
        ids = [m["id"] for m in data["threads"][thread["id"]]["messages"]]
        self.assertNotIn(victim["id"], ids)
        # And the live short-term context loses it too.
        live_ids = [m.get("id") for m in self.mm.short_term_context]
        self.assertNotIn(victim["id"], live_ids)
        self.assertEqual(len(data["threads"][thread["id"]]["messages"]), 3)

    def test_delete_message_by_position_number(self):
        self._add_turns(self.mm, 2)
        tid = self.mm.active_thread_id
        self.assertTrue(self.mm.delete_thread_message(tid, "2"))
        self.assertEqual(len(self.mm.threads[tid]["messages"]), 3)

    def test_delete_unknown_message_returns_false(self):
        self._add_turns(self.mm, 1)
        self.assertFalse(self.mm.delete_thread_message(self.mm.active_thread_id, "nope-nope"))

    def test_delete_section_removes_a_range(self):
        self._add_turns(self.mm, 3)
        tid = self.mm.active_thread_id
        removed = self.mm.delete_thread_section(tid, 2, 4)
        self.assertEqual(removed, 3)
        self.assertEqual(len(self.mm.threads[tid]["messages"]), 3)
        data = self._read_file()
        self.assertEqual(len(data["threads"][tid]["messages"]), 3)

    def test_delete_whole_thread(self):
        self._add_turns(self.mm, 1)
        tid = self.mm.active_thread_id
        self.assertTrue(self.mm.delete_thread(tid))
        data = self._read_file()
        self.assertNotIn(tid, data["threads"])
        # A fresh active thread takes its place.
        self.assertIsNotNone(self.mm.active_thread_id)
        self.assertNotEqual(self.mm.active_thread_id, tid)

    def test_kept_message_survives_compression(self):
        # 12 turns = 24 messages > the 20-message window, so the
        # short-term context compresses (slides, no LLM client).
        self._add_turns(self.mm, 12)
        thread = self.mm.threads[self.mm.active_thread_id]
        kept = thread["messages"][2]
        self.assertTrue(self.mm.pin_thread_message(thread["id"], kept["id"], True))
        # Force another compression pass.
        self.mm.compress_context()
        live = [m for m in self.mm.short_term_context if m.get("id") == kept["id"]]
        self.assertEqual(len(live), 1)
        self.assertTrue(live[0]["pinned"])
        # And the kept message is still on disk, pinned.
        data = self._read_file()
        on_disk = [m for m in data["threads"][thread["id"]]["messages"] if m["id"] == kept["id"]]
        self.assertEqual(len(on_disk), 1)
        self.assertTrue(on_disk[0]["pinned"])

    def test_unpin_releases_a_message(self):
        self._add_turns(self.mm, 1)
        thread = self.mm.threads[self.mm.active_thread_id]
        mid = thread["messages"][0]["id"]
        self.assertTrue(self.mm.pin_thread_message(thread["id"], mid, True))
        self.assertTrue(self.mm.pin_thread_message(thread["id"], mid, False))
        self.assertFalse(self.mm.threads[thread["id"]]["messages"][0]["pinned"])

    def test_formatted_context_leads_with_kept_messages(self):
        self._add_turns(self.mm, 2)
        thread = self.mm.threads[self.mm.active_thread_id]
        kept = thread["messages"][0]
        self.mm.pin_thread_message(thread["id"], kept["id"], True)
        ctx = self.mm.get_formatted_context()
        self.assertIn("KEPT BY USER", ctx)
        self.assertIn(kept["text"], ctx)
        # The kept message appears once (in the kept block, not repeated
        # in the recent dialogue).
        self.assertEqual(ctx.count(kept["text"]), 1)

    def test_thread_context_carries_summary_and_recent(self):
        self._add_turns(self.mm, 2)
        self.mm.summary = "We discussed free will and determinism."
        ctx = self.mm.get_thread_context()
        self.assertIn("free will and determinism", ctx)
        self.assertIn("RECENT DIALOGUE", ctx)


class TestThreadExternalEdits(ThreadTestBase):
    def test_refresh_picks_up_a_ui_delete(self):
        self._add_turns(self.mm, 2)
        tid = self.mm.active_thread_id
        victim_id = self.mm.threads[tid]["messages"][0]["id"]
        # Simulate the web UI deleting a message: edit the file directly.
        data = self._read_file()
        data["threads"][tid]["messages"] = [
            m for m in data["threads"][tid]["messages"] if m["id"] != victim_id
        ]
        with open(self.memfile, "w", encoding="utf-8") as f:
            json.dump(data, f)
        changed = self.mm.refresh_threads_from_disk()
        self.assertTrue(changed)
        ids = [m["id"] for m in self.mm.threads[tid]["messages"]]
        self.assertNotIn(victim_id, ids)

    def test_save_does_not_resurrect_a_ui_delete(self):
        self._add_turns(self.mm, 2)
        tid = self.mm.active_thread_id
        victim_id = self.mm.threads[tid]["messages"][0]["id"]
        data = self._read_file()
        data["threads"][tid]["messages"] = [
            m for m in data["threads"][tid]["messages"] if m["id"] != victim_id
        ]
        with open(self.memfile, "w", encoding="utf-8") as f:
            json.dump(data, f)
        # Our next save (a new turn) must keep the UI delete gone.
        self.mm.add_context("user", "one more turn")
        data = self._read_file()
        ids = [m["id"] for m in data["threads"][tid]["messages"]]
        self.assertNotIn(victim_id, ids)
        # ...while still saving our own new turn.
        self.assertTrue(any("one more turn" in m["text"] for m in data["threads"][tid]["messages"]))

    def test_summary_preserves_the_discussion_thread(self):
        # The compression summary prompt must ask for the thread of the
        # discussion (positions, open questions), not just facts.
        import inspect
        from memory.manager import MemoryManager as MM

        source = inspect.getsource(MM.compress_context)
        self.assertIn("open questions", source)
        self.assertIn("positions", source)
        self.assertIn("claims and counterclaims", source)


class TestThreadChatCommands(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.memfile = os.path.join(self.tmpdir.name, "agent_memory.json")
        self.agent = LuminAgent(memory_file=self.memfile)

    def tearDown(self):
        self.tmpdir.cleanup()

    def _turns(self, n):
        for i in range(n):
            self.agent.memory_manager.add_context("user", f"user turn {i} about free will")
            self.agent.memory_manager.add_context("ai", f"ai turn {i} about free will")

    def test_list_and_new_thread_commands(self):
        self._turns(1)
        out = self.agent._handle_thread_command("list threads")
        self.assertIn("Your threads:", out)
        out = self.agent._handle_thread_command("new thread")
        self.assertIn("Started a new thread", out)
        self.assertEqual(len(self.agent.memory_manager.list_threads()), 2)

    def test_show_open_delete_keep_commands(self):
        self._turns(2)
        out = self.agent._handle_thread_command("show thread")
        self.assertIn("Thread:", out)
        self.assertIn("1. USER:", out)
        out = self.agent._handle_thread_command("keep message 1")
        self.assertIn("Kept message 1", out)
        out = self.agent._handle_thread_command("delete message 2")
        self.assertIn("Deleted message 2", out)
        self.assertEqual(len(self.agent.memory_manager.threads[self.agent.memory_manager.active_thread_id]["messages"]), 3)

    def test_delete_section_command(self):
        self._turns(3)
        out = self.agent._handle_thread_command("delete messages 2-3")
        self.assertIn("Deleted 2 messages", out)

    def test_open_thread_command(self):
        self._turns(1)
        first = self.agent.memory_manager.active_thread_id
        self.agent._handle_thread_command("new thread")
        out = self.agent._handle_thread_command("open thread 2")
        self.assertIn("Opened thread", out)
        self.assertEqual(self.agent.memory_manager.active_thread_id, first)

    def test_combined_commands_execute_for_real(self):
        # Dec 16, 2026: the user typed exactly "list threads, keep message 1,
        # delete message 2" and the router sent it to the LLM, which
        # narrated a FAKE thread list. The combined command must be
        # intercepted and executed for real — list the real threads,
        # actually keep message 1, actually delete message 2.
        self._turns(2)
        mm = self.agent.memory_manager
        tid = mm.active_thread_id
        before = len(mm.threads[tid]["messages"])
        out = self.agent._handle_thread_command("list threads, keep message 1, delete message 2")
        self.assertIn("Your threads:", out)
        self.assertIn("Kept message 1", out)
        self.assertIn("Deleted message 2", out)
        # Message 1 is really pinned, message 2 is really gone from disk.
        messages = mm.threads[tid]["messages"]
        self.assertEqual(len(messages), before - 1)
        self.assertTrue(messages[0].get("pinned"))
        with open(self.memfile, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(len(data["threads"][tid]["messages"]), before - 1)

    def test_combined_commands_with_and(self):
        self._turns(2)
        out = self.agent._handle_thread_command("keep message 1 and delete message 2")
        self.assertIn("Kept message 1", out)
        self.assertIn("Deleted message 2", out)

    def test_batch_with_a_non_command_part_is_not_intercepted(self):
        # A comma in ordinary conversation must never be hijacked: if
        # ANY part is not a thread command, the whole query falls through
        # to normal processing (returns None here).
        self._turns(1)
        out = self.agent._handle_thread_command("list threads, what do you think about free will")
        self.assertIsNone(out)
        out = self.agent._handle_thread_command("tell me a joke, keep message 1")
        self.assertIsNone(out)

    def test_single_commands_still_work_unchanged(self):
        self._turns(1)
        out = self.agent._handle_thread_command("list threads")
        self.assertIn("Your threads:", out)
        out = self.agent._handle_thread_command("show thread")
        self.assertIn("Thread:", out)

    def test_unknown_thread_command_returns_none(self):
        self.assertIsNone(self.agent._handle_thread_command("what is the capital of France"))
        self.assertIsNone(self.agent._handle_thread_command("how was your day"))


class TestThreadCommandPreviews(unittest.TestCase):
    """Dec 16, 2026 (evening): the user ran 'list threads, keep message 1,
    delete message 2' and got 'Kept message 1' / 'Deleted message 2'
    with no message content — he could not tell whether the right
    messages were kept or deleted. Replies must show a preview of the
    actual message and name the thread it belongs to. And the
    single-thread list said \"Say 'open thread 2'\" when no thread 2
    existed."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.memfile = os.path.join(self.tmpdir.name, "agent_memory.json")
        self.agent = LuminAgent(memory_file=self.memfile)

    def tearDown(self):
        self.tmpdir.cleanup()

    def _turns(self, n):
        for i in range(n):
            self.agent.memory_manager.add_context("user", f"user turn {i} about free will")
            self.agent.memory_manager.add_context("ai", f"ai turn {i} about free will")

    def test_combined_keep_delete_shows_previews_and_thread(self):
        self._turns(2)
        mm = self.agent.memory_manager
        tid = mm.active_thread_id
        title = mm.threads[tid]["title"]
        out = self.agent._handle_thread_command("list threads, keep message 1, delete message 2")
        # The reply shows WHAT was kept and deleted, not just numbers.
        self.assertIn("user turn 0 about free will", out)
        self.assertIn("ai turn 0 about free will", out)
        self.assertIn(f"'{title}'", out)
        # And it really happened on disk: message 1 pinned, message 2 gone.
        messages = mm.threads[tid]["messages"]
        self.assertTrue(messages[0].get("pinned"))
        with open(self.memfile, "r", encoding="utf-8") as f:
            data = json.load(f)
        texts = [m["text"] for m in data["threads"][tid]["messages"]]
        self.assertIn("user turn 0 about free will", texts)
        self.assertNotIn("ai turn 0 about free will", texts)

    def test_single_thread_list_never_mentions_thread_2(self):
        self._turns(1)
        out = self.agent._handle_thread_command("list threads")
        self.assertNotIn("open thread 2", out)
        self.assertIn("new thread", out)

    def test_multi_thread_list_points_at_a_real_thread(self):
        self._turns(1)
        self.agent._handle_thread_command("new thread")
        out = self.agent._handle_thread_command("list threads")
        # Two threads now: the fresh active one is #1, the old one is
        # #2 — "open thread 2" is real here, so the hint may say it.
        self.assertIn("open thread 2", out)
        self.assertIn("Your threads:", out)

    def test_delete_section_shows_previews(self):
        self._turns(3)
        out = self.agent._handle_thread_command("delete messages 2-3")
        self.assertIn("Deleted 2 messages", out)
        # Messages 2-3 are "ai turn 0" and "user turn 1" — the reply
        # shows both, so the user can see what went away.
        self.assertIn("ai turn 0 about free will", out)
        self.assertIn("user turn 1 about free will", out)


if __name__ == "__main__":
    unittest.main()
