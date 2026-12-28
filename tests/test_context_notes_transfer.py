"""Tests for the v1.2.1 context-notes transfer (Dec 27, 2026).

Two layers:

1. tools/profile_name_check.py — the one-shot script the server runs
   on an imported USER.md. It must agree with core/profile.py exactly
   (it IS core/profile.py): a one-word name ("Name: Jordan"), the
   shipped placeholder, and a missing Name line all yield name=None;
   a full name parses. This is the anti-trap check — the owner's
   pasted USER.md said "Name: Jordan" and "what is my name?" answered
   "I don't know" with no warning anywhere.

2. The live HTTP round-trip against a real staged server (node
   server.js in a temp copy, so the repo's own lumin_context/ is
   never touched): import lands byte-for-byte, export returns the
   same bytes, AGENTS.md lands in RULES.md, a replaced note leaves a
   timestamped backup, an empty import is refused with the saved
   note untouched, an unknown filename is skipped, and the USER
   name warning fires through the whole stack. Skipped when node
   is not on PATH.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME_CHECK_SCRIPT = os.path.join(PROJECT_ROOT, "tools", "profile_name_check.py")


def _run_name_check(text):
    with tempfile.NamedTemporaryFile(
            "w", suffix=".md", delete=False, encoding="utf-8") as fh:
        fh.write(text)
        path = fh.name
    try:
        proc = subprocess.run(
            [sys.executable, NAME_CHECK_SCRIPT, path],
            capture_output=True, text=True, timeout=30)
        return proc
    finally:
        os.unlink(path)


class TestProfileNameCheckScript(unittest.TestCase):
    def test_one_word_name_yields_null(self):
        proc = _run_name_check("- **Name**: Jordan\n- **Location**: Denver, CO\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertIsNone(out["name"])
        self.assertEqual(out["location"], "Denver, CO")

    def test_full_name_parses_with_location(self):
        proc = _run_name_check("- **Name**: Jordan Parker, 31, Denver, Colorado\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["name"], "Jordan Parker")
        self.assertEqual(out["location"], "Denver, Colorado")

    def test_placeholder_and_missing_name_yield_null(self):
        for text in ("- **Name**: <your full name>\n", "# USER\nno name line\n", ""):
            proc = _run_name_check(text)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIsNone(json.loads(proc.stdout)["name"], text)

    def test_missing_file_exits_nonzero(self):
        proc = subprocess.run(
            [sys.executable, NAME_CHECK_SCRIPT, "/nonexistent/USER.md"],
            capture_output=True, text=True, timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("profile_name_check", proc.stderr)


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(shutil.which("node"), "node is not on PATH")
class TestContextTransferServer(unittest.TestCase):
    """Live round-trip against a staged copy of the real server."""

    @classmethod
    def setUpClass(cls):
        # The staged server needs the Node packages (express) from
        # node_modules. Where they are not installed — e.g. a CI job
        # that runs pytest without `npm ci` — that is an environment
        # gap, not a failure: skip, like the suite's other
        # machine-dependent tests.
        if not os.path.isdir(os.path.join(PROJECT_ROOT, "node_modules",
                                          "express")):
            raise unittest.SkipTest(
                "node_modules/express not installed — transfer server "
                "tests need `npm ci` first")
        cls.tmp = tempfile.mkdtemp(prefix="lumin-transfer-test-")
        for name in ("server.js", "package.json",
                     "agent_config.example.json", "connectors.json"):
            shutil.copy2(os.path.join(PROJECT_ROOT, name),
                         os.path.join(cls.tmp, name))
        for name in ("server", "tools", "core", "dist"):
            shutil.copytree(
                os.path.join(PROJECT_ROOT, name),
                os.path.join(cls.tmp, name),
                ignore=shutil.ignore_patterns("__pycache__"))
        modules_src = os.path.join(PROJECT_ROOT, "node_modules")
        modules_dst = os.path.join(cls.tmp, "node_modules")
        try:
            os.symlink(modules_src, modules_dst, target_is_directory=True)
        except OSError:
            shutil.copytree(modules_src, modules_dst)
        cls.ctx = os.path.join(cls.tmp, "lumin_context")
        os.makedirs(cls.ctx)
        with open(os.path.join(cls.ctx, "USER.md"), "w", encoding="utf-8") as fh:
            fh.write("# USER.md\n- **Name**: <your full name>\n")
        with open(os.path.join(cls.ctx, "RULES.md"), "w", encoding="utf-8") as fh:
            fh.write("# RULES seed\n")

        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ)
        env.update({
            "PORT": str(cls.port),
            "NODE_ENV": "production",
            "DISABLE_HMR": "true",
            "LUMIN_KEEP_SERVER_ALIVE": "1",
        })
        cls.log_path = os.path.join(cls.tmp, "server-test.log")
        cls.log = open(cls.log_path, "wb")
        cls.proc = subprocess.Popen(
            ["node", "server.js"], cwd=cls.tmp, env=env,
            stdout=cls.log, stderr=subprocess.STDOUT,
            start_new_session=True)
        deadline = time.time() + 60
        while time.time() < deadline:
            if cls.proc.poll() is not None:
                break
            try:
                status, _ = cls._req("GET", "/api/context")
                if status == 200:
                    return
            except OSError:
                pass
            time.sleep(0.25)
        tail = ""
        try:
            with open(cls.log_path, encoding="utf-8", errors="replace") as fh:
                tail = fh.read()[-2000:]
        except OSError:
            pass
        raise RuntimeError(f"staged server did not come up.\n{tail}")

    @classmethod
    def tearDownClass(cls):
        try:
            os.killpg(os.getpgid(cls.proc.pid), 9)
        except Exception:
            pass
        try:
            cls.proc.wait(timeout=10)
        except Exception:
            pass
        cls.log.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def _req(cls, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            cls.base + path, data=data, method=method,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def _import(self, items):
        status, body = self._req("POST", "/api/context/import", {"items": items})
        self.assertEqual(status, 200, body[:400])
        return json.loads(body)["results"]

    def _read_note(self, name):
        with open(os.path.join(self.ctx, name), encoding="utf-8") as fh:
            return fh.read()

    # -- the round-trip -------------------------------------------------

    def test_import_then_export_returns_identical_bytes(self):
        content = "# USER.md\n- **Name**: Jordan Parker, 31, Denver, Colorado\n"
        (result,) = self._import([{"filename": "USER.md", "content": content}])
        self.assertEqual(result["status"], "imported")
        self.assertEqual(self._read_note("USER.md"), content)
        status, body = self._req("GET", "/api/context/export?note=user")
        self.assertEqual(status, 200)
        self.assertEqual(body.decode("utf-8"), content)

    def test_agents_md_lands_in_rules(self):
        content = "# Claude rules\n1. Honesty first.\n"
        (result,) = self._import([{"filename": "AGENTS.md", "content": content}])
        self.assertEqual(result["status"], "imported")
        self.assertEqual(result["file"], "RULES.md")
        self.assertEqual(self._read_note("RULES.md"), content)
        self.assertFalse(os.path.exists(os.path.join(self.ctx, "AGENTS.md")))

    def test_import_creates_timestamped_backup_of_replaced_note(self):
        self._import([{"filename": "MEMORY.md", "content": "# MEM v1\n"}])
        (result,) = self._import([{"filename": "MEMORY.md", "content": "# MEM v2\n"}])
        self.assertEqual(result["status"], "imported")
        backup = result.get("backup") or ""
        self.assertTrue(backup.startswith("MEMORY.md.bak-import-"), backup)
        self.assertEqual(self._read_note(backup), "# MEM v1\n")
        self.assertEqual(self._read_note("MEMORY.md"), "# MEM v2\n")

    def test_empty_import_is_refused_and_note_untouched(self):
        self._import([{"filename": "IDENTITY.md", "content": "# ID keep me\n"}])
        (result,) = self._import([{"filename": "IDENTITY.md", "content": "  \n"}])
        self.assertEqual(result["status"], "refused")
        self.assertEqual(self._read_note("IDENTITY.md"), "# ID keep me\n")

    def test_unknown_filename_is_skipped_by_name(self):
        (result,) = self._import([{"filename": "grocery-list.md", "content": "eggs"}])
        self.assertEqual(result["status"], "skipped")
        self.assertIn("grocery-list.md", result["message"])
        self.assertFalse(os.path.exists(os.path.join(self.ctx, "grocery-list.md")))

    def test_explicit_note_target_wins_over_filename(self):
        (result,) = self._import([{
            "filename": "draft-whatever.txt", "content": "# MEM draft\n",
            "note": "memory"}])
        self.assertEqual(result["status"], "imported")
        self.assertEqual(result["file"], "MEMORY.md")

    # -- the anti-trap name check, through the whole stack --------------

    def test_one_word_name_import_warns(self):
        (result,) = self._import([{
            "filename": "USER.md", "content": "- **Name**: Jordan\n"}])
        self.assertEqual(result["status"], "imported")
        self.assertIn("full name (first + last)", result.get("warning") or "")

    def test_full_name_import_has_no_warning(self):
        (result,) = self._import([{
            "filename": "USER.md",
            "content": "- **Name**: Jordan Parker\n"}])
        self.assertEqual(result["status"], "imported")
        self.assertFalse(result.get("warning"))

    def test_export_bad_note_is_a_plain_error(self):
        status, body = self._req("GET", "/api/context/export?note=bogus")
        self.assertEqual(status, 400)
        self.assertIn(b"not one of the four notes", body)


if __name__ == "__main__":
    unittest.main()
