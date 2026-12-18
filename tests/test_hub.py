"""Unit tests for the Lumin connector hub.

Covers: connector registry discovery + qualified tools, the notes/weather/
news connectors (HTTP mocked), credential storage, the MCP client manager,
the real MCP transports (stdio + Streamable HTTP against fake servers),
the MCP server (tools/list + tools/call routing).
(defaults, judge parsing, cooldown, manual override, unavailable path).

No real microphone, Ollama, or network is used anywhere in this file.
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from connectors.registry import ConnectorRegistry
from connectors.credentials import get_credential, save_credential
from connectors.notes import NotesConnector
from connectors.weather import WeatherConnector
from connectors.news import NewsConnector
from tools.mcp_client import (
    MCPClientManager,
    MCPTransportError,
    StdioTransport,
    StreamableHTTPTransport,
)


def _temp_hub():
    """Temp base dir whose connectors/ is a symlink to the real package.

    The registry discovers connectors from <base_dir>/connectors, so the
    symlink lets tests run discovery against the real connector modules
    while all writes (notes, configs) land in the temp dir.
    """
    tmp = tempfile.mkdtemp(prefix="lumin-hub-test-")
    os.symlink(os.path.join(PROJECT_ROOT, "connectors"),
               os.path.join(tmp, "connectors"))
    return tmp


class _FakeResponse:
    """Minimal urlopen stand-in: a context manager returning canned bytes."""

    def __init__(self, payload):
        if isinstance(payload, (dict, list)):
            payload = json.dumps(payload).encode("utf-8")
        elif isinstance(payload, str):
            payload = payload.encode("utf-8")
        self._payload = payload

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# --------------------------------------------------------------------------
# Connector registry
# --------------------------------------------------------------------------
class TestConnectorRegistry(unittest.TestCase):
    def setUp(self):
        self.tmp = _temp_hub()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_discovers_builtin_and_preset_connectors(self):
        reg = ConnectorRegistry(self.tmp)
        names = {c["name"] for c in reg.list_connectors()}
        for expected in ("weather", "news", "notes", "runway_video",
                         "elevenlabs_audio", "google_workspace",
                         "sqlite_database"):
            self.assertIn(expected, names)

    def test_list_all_tools_have_qualified_names_and_schemas(self):
        reg = ConnectorRegistry(self.tmp)
        tools = reg.list_all_tools()
        by_qualified = {t["qualified_name"]: t for t in tools}
        self.assertIn("weather_get_current_weather", by_qualified)
        self.assertIn("notes_save_note", by_qualified)
        self.assertIn("news_search_hn", by_qualified)
        for t in tools:
            self.assertTrue(t["description"], f"{t['qualified_name']} has no description")
            self.assertIn("type", t["inputSchema"])
            self.assertEqual(t["qualified_name"],
                             f"{t['connector']}_{t['name']}")

    def test_call_qualified_unknown_returns_none(self):
        reg = ConnectorRegistry(self.tmp)
        self.assertIsNone(reg.call_qualified("nope_not_a_tool", {}))
        self.assertIsNone(reg.call_qualified("weather_not_a_tool", {}))

    def test_find_unique_tool(self):
        reg = ConnectorRegistry(self.tmp)
        self.assertEqual(reg.find_unique_tool("save_note"), "notes_save_note")
        # A name offered by nobody is not unique.
        self.assertIsNone(reg.find_unique_tool("definitely_not_a_tool"))

    def test_set_enabled_roundtrip(self):
        reg = ConnectorRegistry(self.tmp)
        self.assertTrue(reg.is_enabled("weather"))
        reg.set_enabled("weather", False)
        self.assertFalse(reg.is_enabled("weather"))
        self.assertNotIn("weather_get_current_weather",
                         {t["qualified_name"] for t in reg.list_all_tools()})


# --------------------------------------------------------------------------
# Notes connector (worked example)
# --------------------------------------------------------------------------
class TestNotesConnector(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lumin-notes-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.conn = NotesConnector(self.tmp)

    def test_save_list_search_roundtrip(self):
        saved = self.conn.call_tool("save_note", {"text": "Buy milk", "tags": ["groceries"]})
        self.assertTrue(saved.get("success"))
        saved2 = self.conn.call_tool("save_note", {"text": "Call grandma"})
        self.assertTrue(saved2.get("success"))

        listed = self.conn.call_tool("list_notes", {"limit": 5})
        self.assertTrue(listed.get("success"))
        texts = [n["text"] for n in listed["data"]["notes"]]
        self.assertIn("Buy milk", texts)
        self.assertIn("Call grandma", texts)

        found = self.conn.call_tool("search_notes", {"query": "milk"})
        self.assertTrue(found.get("success"))
        self.assertEqual(len(found["data"]["notes"]), 1)
        self.assertEqual(found["data"]["notes"][0]["text"], "Buy milk")

        missing = self.conn.call_tool("search_notes", {"query": "zebra"})
        self.assertEqual(missing["data"]["notes"], [])

    def test_notes_file_lives_in_base_dir(self):
        self.conn.call_tool("save_note", {"text": "hello"})
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "connector_notes.jsonl")))

    def test_unknown_tool_is_an_error(self):
        res = self.conn.call_tool("explode", {})
        self.assertTrue(res.get("error"))


# --------------------------------------------------------------------------
# Weather + news connectors (HTTP mocked)
# --------------------------------------------------------------------------
class TestWeatherConnector(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lumin-weather-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.conn = WeatherConnector(self.tmp)

    def test_get_current_weather(self):
        payload = {"current": {"temperature_2m": 72.5, "relative_humidity_2m": 40,
                               "wind_speed_10m": 8.0, "weather_code": 0}}
        with patch("urllib.request.urlopen", return_value=_FakeResponse(payload)):
            res = self.conn.call_tool("get_current_weather",
                                      {"latitude": 39.74, "longitude": -104.99,
                                       "place": "Denver"})
        self.assertTrue(res.get("success"))
        self.assertIn("72.5", res["message"])
        self.assertIn("Denver", res["message"])

    def test_missing_coordinates_is_an_error(self):
        res = self.conn.call_tool("get_current_weather", {})
        self.assertTrue(res.get("error"))

    def test_http_failure_is_an_error_not_a_crash(self):
        with patch("urllib.request.urlopen", side_effect=Exception("boom")):
            res = self.conn.call_tool("get_current_weather",
                                      {"latitude": 39.74, "longitude": -104.99})
        self.assertTrue(res.get("error"))


class TestNewsConnector(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lumin-news-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.conn = NewsConnector(self.tmp)

    def _urlopen_mock(self, request, timeout=10):
        url = request.full_url if hasattr(request, "full_url") else str(request)
        if "topstories" in url:
            return _FakeResponse([111, 222])
        if "/item/111.json" in url:
            return _FakeResponse({"id": 111, "title": "First story",
                                  "url": "https://example.com/1", "score": 42})
        if "/item/222.json" in url:
            return _FakeResponse({"id": 222, "title": "Second story",
                                  "url": "https://example.com/2", "score": 7})
        if "hn.algolia.com" in url:
            return _FakeResponse({"hits": [{"title": "Local AI wins",
                                            "url": "https://example.com/ai",
                                            "points": 99, "objectID": "1"}]})
        raise AssertionError(f"unexpected URL in test: {url}")

    def test_search_hn(self):
        with patch("urllib.request.urlopen", side_effect=self._urlopen_mock):
            res = self.conn.call_tool("search_hn", {"query": "local ai"})
        self.assertTrue(res.get("success"))
        self.assertIn("Local AI wins", res["message"])

    def test_top_stories(self):
        with patch("urllib.request.urlopen", side_effect=self._urlopen_mock):
            res = self.conn.call_tool("top_stories", {"limit": 2})
        self.assertTrue(res.get("success"))
        titles = [s["title"] for s in res["data"]["stories"]]
        self.assertEqual(titles, ["First story", "Second story"])

    def test_search_needs_a_query(self):
        res = self.conn.call_tool("search_hn", {"query": "   "})
        self.assertTrue(res.get("error"))


# --------------------------------------------------------------------------
# Credential storage
# --------------------------------------------------------------------------
class TestCredentials(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lumin-creds-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_env_var_wins_over_config(self):
        with open(os.path.join(self.tmp, "agent_config.json"), "w") as f:
            json.dump({"mcp_api_keys": {"runway_video": "config-key"}}, f)
        with patch.dict(os.environ, {"RUNWAY_API_KEY": "env-key"}):
            self.assertEqual(
                get_credential("runway_video", ["RUNWAY_API_KEY"], self.tmp),
                "env-key")

    def test_config_fallback_when_no_env(self):
        with open(os.path.join(self.tmp, "agent_config.json"), "w") as f:
            json.dump({"mcp_api_keys": {"runway_video": "config-key"}}, f)
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RUNWAY_API_KEY", None)
            os.environ.pop("RUNWAYML_API_KEY", None)
            self.assertEqual(
                get_credential("runway_video",
                               ["RUNWAY_API_KEY", "RUNWAYML_API_KEY"], self.tmp),
                "config-key")

    def test_missing_credential_returns_none(self):
        self.assertIsNone(get_credential("runway_video", ["RUNWAY_API_KEY"], self.tmp))

    def test_save_persists_and_mirrors_env(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RUNWAY_API_KEY", None)
            self.assertTrue(save_credential("runway_video", "sekrit", self.tmp))
            with open(os.path.join(self.tmp, "agent_config.json")) as f:
                cfg = json.load(f)
            self.assertEqual(cfg["mcp_api_keys"]["runway_video"], "sekrit")
            self.assertEqual(os.environ.get("RUNWAY_API_KEY"), "sekrit")
            self.assertEqual(
                get_credential("runway_video", ["RUNWAY_API_KEY"], self.tmp),
                "sekrit")


# --------------------------------------------------------------------------
# MCP client manager
# --------------------------------------------------------------------------
class TestMCPClientManager(unittest.TestCase):
    def setUp(self):
        self.tmp = _temp_hub()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_get_all_tools_does_not_crash_and_lists_presets(self):
        mgr = MCPClientManager(self.tmp)
        tools = mgr.get_all_tools()
        self.assertIsInstance(tools, list)
        self.assertIn("generate_video", tools)
        self.assertIn("synthesize_speech", tools)

    def test_readding_builtin_keeps_full_tool_definitions(self):
        # Regression test: add_server() used to overwrite preset tools with
        # empty descriptions and generic schemas.
        mgr = MCPClientManager(self.tmp)
        result = mgr.add_server("runway_video", transport="builtin")
        self.assertIn(result.get("status"), ("success", "warning"))
        tools = {t["name"]: t for t in mgr.servers["runway_video"]["tools"]}
        self.assertIn("generate_video", tools)
        self.assertTrue(tools["generate_video"]["description"])
        props = tools["generate_video"]["inputSchema"].get("properties", {})
        self.assertIn("prompt", props)


# --------------------------------------------------------------------------
# MCP transports against fake servers
# --------------------------------------------------------------------------
FAKE_MCP_SERVER_SCRIPT = '''\
import sys, json
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    req = json.loads(line)
    method = req.get("method")
    rid = req.get("id")
    if method == "initialize":
        print(json.dumps({"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "serverInfo": {"name": "fake-mcp", "version": "0.1"}}}), flush=True)
    elif method == "notifications/initialized":
        pass  # notification: no reply
    elif method == "tools/list":
        print(json.dumps({"jsonrpc": "2.0", "id": rid, "result": {"tools": [
            {"name": "echo", "description": "Echoes back.",
             "inputSchema": {"type": "object", "properties": {
                 "text": {"type": "string"}}}}]}}), flush=True)
    elif method == "tools/call":
        args = req.get("params", {}).get("arguments", {})
        print(json.dumps({"jsonrpc": "2.0", "id": rid, "result": {
            "content": [{"type": "text", "text": "echo: " + str(args.get("text", ""))}],
            "isError": False}}), flush=True)
    else:
        print(json.dumps({"jsonrpc": "2.0", "id": rid, "error": {
            "code": -32601, "message": "Method not found"}}), flush=True)
'''


class TestStdioTransport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lumin-stdio-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.script = os.path.join(self.tmp, "fake_mcp.py")
        with open(self.script, "w", encoding="utf-8") as f:
            f.write(FAKE_MCP_SERVER_SCRIPT)
        self.transport = StdioTransport(command=[sys.executable, self.script])
        self.addCleanup(self.transport.close)

    def test_initialize_list_and_call(self):
        result = self.transport.initialize()
        self.assertEqual(result["serverInfo"]["name"], "fake-mcp")
        tools = self.transport.list_tools()
        self.assertEqual([t["name"] for t in tools], ["echo"])
        called = self.transport.call_tool("echo", {"text": "hello"})
        self.assertFalse(called.get("isError"))
        self.assertIn("hello", called["content"][0]["text"])

    def test_unknown_method_raises_transport_error(self):
        with self.assertRaises(MCPTransportError):
            self.transport._request("nope/not-a-method")


class _FakeMCPHTTPHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(length) or b"{}")

    def do_POST(self):
        req = self._read_json()
        method = req.get("method")
        rid = req.get("id")
        if method == "initialize":
            body = json.dumps({"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": "2024-11-05", "capabilities": {},
                "serverInfo": {"name": "fake-http-mcp", "version": "0.1"}}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Mcp-Session-Id", "test-session-1")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif method == "notifications/initialized":
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif method == "tools/list":
            # SSE reply, exercising the SSE parse path.
            payload = json.dumps({"jsonrpc": "2.0", "id": rid, "result": {"tools": [
                {"name": "add", "description": "Adds two numbers.",
                 "inputSchema": {"type": "object", "properties": {
                     "a": {"type": "number"}, "b": {"type": "number"}}}}]}})
            body = ("event: message\ndata: " + payload + "\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif method == "tools/call":
            args = req.get("params", {}).get("arguments", {})
            total = args.get("a", 0) + args.get("b", 0)
            body = json.dumps({"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": str(total)}],
                "isError": False}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            body = json.dumps({"jsonrpc": "2.0", "id": rid, "error": {
                "code": -32601, "message": "Method not found"}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


class TestStreamableHTTPTransport(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeMCPHTTPHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)
        port = self.server.server_address[1]
        self.transport = StreamableHTTPTransport(f"http://127.0.0.1:{port}/mcp")
        self.addCleanup(self.transport.close)

    def test_initialize_tracks_session_id(self):
        result = self.transport.initialize()
        self.assertEqual(result["serverInfo"]["name"], "fake-http-mcp")
        self.assertEqual(self.transport.session_id, "test-session-1")

    def test_tools_list_parses_sse(self):
        tools = self.transport.list_tools()
        self.assertEqual([t["name"] for t in tools], ["add"])

    def test_tools_call_plain_json(self):
        called = self.transport.call_tool("add", {"a": 2, "b": 3})
        self.assertEqual(called["content"][0]["text"], "5")

    def test_unreachable_server_raises_transport_error(self):
        bad = StreamableHTTPTransport("http://127.0.0.1:1/mcp", timeout=2.0)
        with self.assertRaises(MCPTransportError):
            bad.initialize()


# --------------------------------------------------------------------------
# MCP server
# --------------------------------------------------------------------------
class TestMCPServer(unittest.TestCase):
    def setUp(self):
        self.tmp = _temp_hub()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        import tools.mcp_server as mcp_server_mod
        self._orig_base = mcp_server_mod.BASE_DIR
        mcp_server_mod.BASE_DIR = self.tmp
        self.addCleanup(setattr, mcp_server_mod, "BASE_DIR", self._orig_base)
        # Stub tool registry: connector tools route before it is consulted.
        self.server = mcp_server_mod.MCPServer(tool_registry=object())

    def test_initialize_handshake(self):
        res = self.server.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(res["result"]["serverInfo"]["name"], "lumin-mcp-server")
        self.assertEqual(res["result"]["protocolVersion"], "2024-11-05")

    def test_tools_list_includes_connector_tools(self):
        res = self.server.handle_request(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        names = {t["name"] for t in res["result"]["tools"]}
        self.assertIn("notes_save_note", names)
        self.assertIn("weather_get_current_weather", names)

    def test_tools_call_routes_notes_connector(self):
        saved = self.server.handle_request({"jsonrpc": "2.0", "id": 3,
                                            "method": "tools/call",
                                            "params": {"name": "notes_save_note",
                                                       "arguments": {"text": "hub test note"}}})
        self.assertFalse(saved["result"].get("isError"))
        listed = self.server.handle_request({"jsonrpc": "2.0", "id": 4,
                                             "method": "tools/call",
                                             "params": {"name": "notes_list_notes",
                                                        "arguments": {"limit": 5}}})
        self.assertFalse(listed["result"].get("isError"))
        body = listed["result"]["content"][0]["text"]
        self.assertIn("hub test note", body)

    def test_notification_returns_none(self):
        res = self.server.handle_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        self.assertIsNone(res)


if __name__ == "__main__":
    unittest.main()
