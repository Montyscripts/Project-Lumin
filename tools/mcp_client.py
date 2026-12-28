#!/usr/bin/env python3
"""
================================================================================
  LUMIN AI AGENT — MODEL CONTEXT PROTOCOL (MCP) CLIENT LAYER
================================================================================
  Real JSON-RPC 2.0 Model Context Protocol (MCP) client for LUMIN.

  Two transports, both speaking the actual MCP spec:
  - Streamable HTTP — POSTs to an MCP server URL with the `initialize`
    handshake, `Mcp-Session-Id` tracking, and SSE response parsing.
  - stdio — spawns a local MCP server command (npx / uvx / python / node)
    and speaks newline-delimited JSON-RPC over its stdin/stdout.

  Plus the built-in API connectors (Runway, ElevenLabs, Google Workspace,
  SQLite). Those are NOT MCP servers — they are plain REST/local wrappers
  that now live in `connectors/` and are reached through the connector
  registry. They stay registered here under `"transport": "builtin"` so
  every existing chat command keeps working unchanged.
================================================================================
"""

import json
import os
import queue
import shlex
import subprocess
import threading
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from core.diagnostics import get_logger

logger = get_logger("mcp.client")

BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
CONFIG_PATH = os.path.join(BASE_DIR, "external_mcp_servers.json")

MCP_PROTOCOL_VERSION = "2024-11-05"
CLIENT_INFO = {"name": "lumin-mcp-client", "version": "1.1.0"}

# Services that are built-in connectors, not MCP servers. Their tool logic
# lives in connectors/; this table only maps the old preset keys to them.
BUILTIN_CONNECTORS = {
    "runway_video": "runway_video",
    "elevenlabs_audio": "elevenlabs_audio",
    "google_workspace": "google_workspace",
    "sqlite_database": "sqlite_database",
}

# Preset catalog shown when no config file exists yet. These are the
# built-in connectors (see above) — declared here so "List MCP connections"
# and "Connect MCP to Runway" work out of the box.
DEFAULT_PRESET_MCP_SERVERS = {
    "runway_video": {
        "name": "runway_video",
        "label": "Runway Gen-3 Video",
        "endpoint": "https://api.dev.runwayml.com/v1/image_to_video",
        "transport": "builtin",
        "description": "Generates cinematic AI video clips, motion graphics, and camera animations via Runway Gen-3.",
        "active": True,
        "category": "Video & Media",
        "tools": [
            {
                "name": "generate_video",
                "description": "Generates AI video clip from text prompt using Runway Gen-3.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "prompt": {"type": "string", "description": "Visual prompt describing video scene."},
                        "duration_sec": {"type": "integer", "description": "Duration in seconds (5 or 10).", "default": 5},
                        "aspect_ratio": {"type": "string", "description": "Aspect ratio (16:9 or 9:16).", "default": "16:9"},
                    },
                    "required": ["prompt"],
                },
            },
            {
                "name": "extend_video",
                "description": "Extends existing Runway video clip by N seconds.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "video_id": {"type": "string", "description": "Target video ID to extend."},
                        "extension_prompt": {"type": "string", "description": "Prompt for new continuation scene."},
                    },
                    "required": ["video_id", "extension_prompt"],
                },
            },
        ],
    },
    "elevenlabs_audio": {
        "name": "elevenlabs_audio",
        "label": "ElevenLabs Voice & Audio",
        "endpoint": "https://api.elevenlabs.io/v1/text-to-speech",
        "transport": "builtin",
        "description": "Ultra-realistic voice synthesis, voice cloning, and audio effect generation.",
        "active": True,
        "category": "Voice & Audio",
        "tools": [
            {
                "name": "synthesize_speech",
                "description": "Synthesizes emotive human speech with specified voice ID.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "Script text to speak."},
                        "voice_id": {"type": "string", "description": "Target voice model ID.", "default": "21m00Tcm4TlvDq8ikWAM"},
                    },
                    "required": ["text"],
                },
            },
            {
                "name": "generate_sound_effect",
                "description": "Creates custom studio sound effects from text descriptions.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "description": {"type": "string", "description": "Sound effect description (e.g. futuristic laser blast)."},
                    },
                },
            },
        ],
    },
    "google_workspace": {
        "name": "google_workspace",
        "label": "Google Workspace",
        "endpoint": "https://www.googleapis.com/drive/v3/files",
        "transport": "builtin",
        "description": "Access Google Docs, Sheets, Drive files, Calendar events, and Gmail workflows.",
        "active": True,
        "category": "Productivity",
        "tools": [
            {
                "name": "search_drive",
                "description": "Search user's Google Drive files by query string.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query keywords or file type."},
                    },
                },
            },
            {
                "name": "create_sheet_row",
                "description": "Append row data into a Google Spreadsheet.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "spreadsheet_id": {"type": "string", "description": "Target Google Sheet ID."},
                        "row_values": {"type": "array", "items": {"type": "string"}, "description": "Array of cell values."},
                    },
                    "required": ["spreadsheet_id", "row_values"],
                },
            },
        ],
    },
    "sqlite_database": {
        "name": "sqlite_database",
        "label": "SQLite / Local DB",
        "endpoint": "sqlite3://mcp_database.db",
        "transport": "builtin",
        "description": "Query, inspect, and update relational SQL databases directly via local SQLite engine.",
        "active": True,
        "category": "Database & Storage",
        "tools": [
            {
                "name": "execute_query",
                "description": "Execute SELECT or DML query on connected SQLite database.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "sql": {"type": "string", "description": "SQL statement to execute."},
                    },
                },
            },
            {
                "name": "describe_tables",
                "description": "List tables and column schemas in database.",
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
        ],
    },
}


class MCPTransportError(Exception):
    """The remote MCP server could not be reached or answered wrongly."""


class MCPTransport:
    """One MCP server connection, speaking real MCP over some transport."""

    def initialize(self) -> Dict[str, Any]:
        raise NotImplementedError

    def list_tools(self) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    def close(self):
        pass


class StreamableHTTPTransport(MCPTransport):
    """MCP over Streamable HTTP: POST JSON-RPC, session id, SSE replies.

    Implements the handshake a real MCP server requires: `initialize` first
    (with protocol version + client info), then `notifications/initialized`,
    then `tools/list` / `tools/call`. Replies may be plain JSON or an
    SSE stream — both are parsed.
    """

    def __init__(self, url: str, headers: Optional[Dict[str, str]] = None, timeout: float = 10.0):
        self.url = url
        self.headers = headers or {}
        self.timeout = timeout
        self.session_id: Optional[str] = None
        self._next_id = 1
        self._id_lock = threading.Lock()
        self._initialized = False

    def _next_request_id(self) -> int:
        with self._id_lock:
            rid = self._next_id
            self._next_id += 1
            return rid

    @staticmethod
    def _parse_sse(body: str) -> Dict[str, Any]:
        """Take the last usable JSON object out of an SSE stream."""
        last = None
        for line in body.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if not chunk or chunk == "[DONE]":
                continue
            try:
                last = json.loads(chunk)
            except json.JSONDecodeError:
                continue
        if last is None:
            raise MCPTransportError("Empty SSE response from MCP server.")
        return last

    def _post(self, payload: Dict[str, Any], timeout: Optional[float] = None) -> Dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "LUMIN-MCP-Client/1.0",
        }
        headers.update(self.headers)
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        req = urllib.request.Request(self.url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
                if sid:
                    self.session_id = sid
                body = resp.read().decode("utf-8")
                ctype = resp.headers.get("Content-Type", "")
                if "text/event-stream" in ctype:
                    return self._parse_sse(body)
                return json.loads(body) if body.strip() else {}
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")
            raise MCPTransportError(
                f"MCP server answered HTTP {e.code} ({e.reason}). "
                f"Is {self.url} really an MCP endpoint? {err_body[:200]}"
            )
        except urllib.error.URLError as e:
            raise MCPTransportError(f"Could not reach MCP server at {self.url}: {e.reason}")
        except json.JSONDecodeError as e:
            raise MCPTransportError(f"MCP server returned invalid JSON: {e}")

    def _request(self, method: str, params: Optional[Dict[str, Any]] = None,
                 timeout: Optional[float] = None) -> Dict[str, Any]:
        resp = self._post(
            {"jsonrpc": "2.0", "id": self._next_request_id(), "method": method, "params": params or {}},
            timeout=timeout,
        )
        if "error" in resp:
            err = resp["error"]
            raise MCPTransportError(
                f"MCP error {err.get('code', '?')}: {err.get('message', 'unknown error')}"
            )
        return resp.get("result", {})

    def _notify(self, method: str, params: Optional[Dict[str, Any]] = None):
        try:
            self._post({"jsonrpc": "2.0", "method": method, "params": params or {}})
        except Exception as e:
            logger.debug(f"MCP notification '{method}' failed (ignored): {e}")

    def initialize(self) -> Dict[str, Any]:
        result = self._request("initialize", {
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": CLIENT_INFO,
        })
        self._notify("notifications/initialized")
        self._initialized = True
        return result

    def list_tools(self) -> List[Dict[str, Any]]:
        if not self._initialized:
            self.initialize()
        return self._request("tools/list", {}).get("tools", [])

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if not self._initialized:
            self.initialize()
        return self._request(
            "tools/call", {"name": name, "arguments": arguments}, timeout=30.0
        )

    def close(self):
        self.session_id = None
        self._initialized = False


class StdioTransport(MCPTransport):
    """MCP over stdio: spawns a local MCP server command and speaks
    newline-delimited JSON-RPC over its stdin/stdout.

    This is how most real-world MCP servers run (e.g.
    ``npx -y @modelcontextprotocol/server-filesystem <dir>`` or
    ``uvx mcp-server-sqlite --db-path <file>``).
    """

    def __init__(self, command: List[str], env: Optional[Dict[str, str]] = None,
                 cwd: Optional[str] = None, timeout: float = 10.0):
        self.command = list(command)
        self.env = env or {}
        self.cwd = cwd
        self.timeout = timeout
        self._proc: Optional[subprocess.Popen] = None
        self._next_id = 1
        self._id_lock = threading.Lock()
        self._pending: Dict[int, "queue.Queue"] = {}
        self._reader_thread: Optional[threading.Thread] = None
        self._initialized = False

    def _ensure_started(self):
        if self._proc is not None and self._proc.poll() is None:
            return
        merged_env = dict(os.environ)
        merged_env.update(self.env)
        try:
            self._proc = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, bufsize=1, env=merged_env, cwd=self.cwd,
            )
        except FileNotFoundError:
            raise MCPTransportError(
                f"Could not start MCP server command — not found: {' '.join(self.command)}"
            )
        except Exception as e:
            raise MCPTransportError(f"Could not start MCP server command: {e}")
        self._reader_thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._reader_thread.start()

    def _reader_loop(self):
        try:
            for line in self._proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                mid = msg.get("id")
                if mid in self._pending:
                    self._pending[mid].put(msg)
        except Exception as e:
            logger.debug(f"MCP stdio reader ended: {e}")

    def _next_request_id(self) -> int:
        with self._id_lock:
            rid = self._next_id
            self._next_id += 1
            return rid

    def _request(self, method: str, params: Optional[Dict[str, Any]] = None,
                 timeout: Optional[float] = None) -> Dict[str, Any]:
        self._ensure_started()
        rid = self._next_request_id()
        q: "queue.Queue" = queue.Queue()
        self._pending[rid] = q
        payload = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}
        try:
            self._proc.stdin.write(json.dumps(payload) + "\n")
            self._proc.stdin.flush()
        except Exception as e:
            self._pending.pop(rid, None)
            raise MCPTransportError(f"Failed to write to MCP server stdin: {e}")
        try:
            resp = q.get(timeout=timeout or self.timeout)
        except queue.Empty:
            self._pending.pop(rid, None)
            raise MCPTransportError(f"Timed out waiting for MCP server to answer '{method}'.")
        self._pending.pop(rid, None)
        if "error" in resp:
            err = resp["error"]
            raise MCPTransportError(
                f"MCP error {err.get('code', '?')}: {err.get('message', 'unknown error')}"
            )
        return resp.get("result", {})

    def _notify(self, method: str, params: Optional[Dict[str, Any]] = None):
        self._ensure_started()
        payload = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        try:
            self._proc.stdin.write(json.dumps(payload) + "\n")
            self._proc.stdin.flush()
        except Exception as e:
            logger.debug(f"MCP stdio notification '{method}' failed (ignored): {e}")

    def initialize(self) -> Dict[str, Any]:
        result = self._request("initialize", {
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": CLIENT_INFO,
        })
        self._notify("notifications/initialized")
        self._initialized = True
        return result

    def list_tools(self) -> List[Dict[str, Any]]:
        if not self._initialized:
            self.initialize()
        return self._request("tools/list", {}).get("tools", [])

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if not self._initialized:
            self.initialize()
        return self._request(
            "tools/call", {"name": name, "arguments": arguments}, timeout=60.0
        )

    def close(self):
        self._initialized = False
        try:
            if self._proc is not None and self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
            if self._proc is not None:
                for stream in (self._proc.stdin, self._proc.stdout, self._proc.stderr):
                    try:
                        if stream is not None:
                            stream.close()
                    except Exception:
                        pass
        except Exception:
            pass
        self._proc = None


class MCPClientManager:
    """
    Manages external MCP Server connections for LUMIN (acting as an MCP Client).
    """

    def __init__(self, base_dir: str = BASE_DIR):
        self.base_dir = base_dir
        self.config_path = os.path.join(self.base_dir, "external_mcp_servers.json")
        self.agent_config_path = os.path.join(self.base_dir, "agent_config.json")
        self.servers: Dict[str, Dict[str, Any]] = {}
        self._transports: Dict[str, MCPTransport] = {}
        self._connectors = None
        # Offline gate injection point (Dec 27, 2026 re-audit C9):
        # the tool registry wires its own checker here; standalone
        # managers read the "offline_mode" key from agent_config.json.
        self.offline_checker = None
        # No-search gate injection point (v1.2.12, gate #9, FIX
        # A1): the registry wires its per-turn checker here too.
        # There is no config key to fall back to — the directive
        # lives for exactly one turn in the agent's state — so a
        # standalone manager (no registry wiring) is never gated.
        self.no_search_checker = None
        self._load_config()

    # -- offline gate (Dec 27, 2026 re-audit C9) ------------------------------
    def _offline_mode_on(self) -> bool:
        """True when Offline Mode is on — the same truth the tool
        registry's central gate reads."""
        checker = getattr(self, "offline_checker", None)
        if callable(checker):
            try:
                return bool(checker())
            except Exception:
                pass
        try:
            if os.path.exists(self.agent_config_path):
                with open(self.agent_config_path, "r", encoding="utf-8") as f:
                    return bool(json.load(f).get("offline_mode", False))
        except Exception:
            pass
        return False

    @staticmethod
    def _offline_message() -> str:
        try:
            from tools.registry import OFFLINE_MODE_MESSAGE
            return OFFLINE_MODE_MESSAGE
        except Exception:
            return (
                "Offline Mode is on — that needs the internet, so I "
                "didn't do it. Nothing was sent anywhere."
            )

    def _no_search_on(self) -> bool:
        """True when the current turn carries the user's explicit
        no-search directive — the registry's per-turn checker,
        injected above. No checker wired means no turn to bind."""
        checker = getattr(self, "no_search_checker", None)
        if callable(checker):
            try:
                return bool(checker())
            except Exception:
                return False
        return False

    @staticmethod
    def _target_is_network(target_key, target_server) -> bool:
        """True when a call to this resolved server leaves the
        machine: an HTTP transport, or a built-in connector
        other than the local sqlite database. Stdio servers
        run on this machine and stay local — the same
        transport rule both gates in call_remote_tool apply."""
        transport_kind = target_server.get("transport", "http")
        if transport_kind == "http":
            return True
        if transport_kind == "builtin":
            connector_name = BUILTIN_CONNECTORS.get(
                target_key, target_key)
            return connector_name != "sqlite_database"
        return False

    def is_network_target(self, server_name_or_key) -> bool:
        """True when a call to the named server would leave the
        machine (see _target_is_network). An UNRESOLVABLE
        server name is treated as network: the registry's
        pass-through gate asks this question before dispatch,
        and under an explicit no-search directive an
        undeterminable target must not be guessed local."""
        target_key, target_server = self._find_server(
            server_name_or_key)
        if not target_server:
            return True
        return self._target_is_network(target_key, target_server)

    @staticmethod
    def _no_search_message() -> str:
        try:
            from tools.registry import NO_SEARCH_MESSAGE
            return NO_SEARCH_MESSAGE
        except Exception:
            return (
                "You asked me not to search, so I didn't — that "
                "tool was not run and nothing was looked up."
            )

    # -- connectors (lazy) --------------------------------------------------
    @property
    def connectors(self):
        if self._connectors is None:
            try:
                from connectors.registry import ConnectorRegistry
                self._connectors = ConnectorRegistry(self.base_dir)
            except Exception as e:
                logger.warning(f"Failed to load ConnectorRegistry: {e}")
                self._connectors = False
        return self._connectors or None

    # -- config ---------------------------------------------------------------
    def _load_config(self):
        """Loads configured external MCP servers or initializes defaults."""
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict) and len(data) > 0:
                        self.servers = data
                        self._infer_transports()
                        return
            except Exception as e:
                logger.error(f"Error reading external_mcp_servers.json: {e}")

        # Fallback to default preset catalog if file missing, empty, or unparseable
        self.servers = json.loads(json.dumps(DEFAULT_PRESET_MCP_SERVERS))
        self._save_config()

    def _infer_transports(self):
        """Old config entries have no 'transport' — infer it from key/endpoint."""
        for key, entry in self.servers.items():
            if entry.get("transport"):
                continue
            endpoint = entry.get("endpoint", "")
            if key in BUILTIN_CONNECTORS or endpoint.startswith("sqlite3://"):
                entry["transport"] = "builtin"
            elif endpoint.startswith(("http://", "https://")):
                entry["transport"] = "http"
            else:
                entry["transport"] = "http"

    def _save_config(self):
        """Persists external MCP servers to JSON."""
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.servers, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save external_mcp_servers.json: {e}")

    # -- credentials (delegates to connectors.credentials) ---------------------
    def get_api_key(self, service_key: str) -> Optional[str]:
        """Retrieves API key for a service from env vars or agent_config.json."""
        from connectors.credentials import ENV_VAR_MAP, get_credential

        return get_credential(service_key, ENV_VAR_MAP.get(service_key, []), self.base_dir)

    def save_api_key(self, service_key: str, key_val: str) -> str:
        """Stores API key in local agent_config.json under mcp_api_keys."""
        from connectors.credentials import save_credential

        clean_key = service_key.lower().strip().replace(" ", "_")
        if "gemini" in clean_key or "cloud_brain" in clean_key or "cloud brain" in clean_key:
            canonical_key = "cloud_brain"
            label = "Cloud Brain (Gemini)"
        elif "runway" in clean_key:
            canonical_key = "runway_video"
            label = "Runway Gen-3 Video"
        elif "eleven" in clean_key or "voice" in clean_key or "speech" in clean_key:
            canonical_key = "elevenlabs_audio"
            label = "ElevenLabs Voice"
        elif "google" in clean_key or "workspace" in clean_key or "drive" in clean_key:
            canonical_key = "google_workspace"
            label = "Google Workspace"
        else:
            canonical_key = clean_key
            label = service_key

        if save_credential(canonical_key, key_val, self.base_dir):
            return f"✅ [MCP CREDENTIAL SAVED] Stored API key for {label} in local `agent_config.json` (local-only storage).\n\nReal MCP calls to {label} are now active!"
        return f"❌ Failed to save API key to agent_config.json."

    # -- registry ---------------------------------------------------------------
    def get_all_servers(self) -> Dict[str, Dict[str, Any]]:
        """Returns map of all registered external MCP servers."""
        return self.servers

    def get_all_tools(self) -> List[str]:
        """Every tool name from every active server.

        (Fixes a crash: core/agent.py calls this during tool validation and
        the method did not exist, raising AttributeError instead of a
        validation error.)
        """
        names: List[str] = []
        for key, server in self.servers.items():
            if not server.get("active", True):
                continue
            for tool in server.get("tools", []):
                name = tool.get("name")
                if name and name not in names:
                    names.append(name)
        return names

    def list_all_tools(self) -> List[Dict[str, Any]]:
        """Every tool from every active server, with its server attached."""
        out = []
        for key, server in self.servers.items():
            if not server.get("active", True):
                continue
            for tool in server.get("tools", []):
                entry = dict(tool)
                entry["server"] = key
                out.append(entry)
        return out

    def _make_transport(self, server: Dict[str, Any]) -> MCPTransport:
        """Build the right transport for a server entry."""
        transport = server.get("transport", "http")
        if transport == "stdio":
            command = server.get("command") or []
            if not command and server.get("endpoint"):
                command = shlex.split(server["endpoint"])
            return StdioTransport(
                command,
                env=server.get("env") or {},
                cwd=server.get("cwd"),
            )
        return StreamableHTTPTransport(
            server.get("endpoint", ""), headers=server.get("headers") or {}
        )

    def _get_transport(self, key: str, server: Dict[str, Any]) -> MCPTransport:
        cached = self._transports.get(key)
        if cached is not None:
            return cached
        transport = self._make_transport(server)
        self._transports[key] = transport
        return transport

    def _drop_transport(self, key: str):
        transport = self._transports.pop(key, None)
        if transport is not None:
            try:
                transport.close()
            except Exception:
                pass

    def discover_tools(self, key: str) -> List[Dict[str, Any]]:
        """Real discovery: initialize handshake + tools/list against a server.

        Raises MCPTransportError when the server cannot be reached or is not
        a real MCP server.
        """
        server = self.servers[key]
        transport = self._get_transport(key, server)
        try:
            tools = transport.list_tools()
        except MCPTransportError:
            self._drop_transport(key)
            raise
        server["tools"] = tools
        self._save_config()
        return tools

    def add_server(self, name: str, endpoint: str = "", description: str = "",
                   category: str = "Custom MCP", transport: Optional[str] = None,
                   command: Optional[List[str]] = None, args: Optional[List[str]] = None,
                   headers: Optional[Dict[str, str]] = None,
                   env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """Adds or updates an external MCP server endpoint.

        ``transport`` is ``"http"`` (Streamable HTTP URL in ``endpoint``) or
        ``"stdio"`` (local command in ``command``/``args`` or in ``endpoint``
        as a shell string, e.g. ``"npx -y @modelcontextprotocol/server-filesystem /tmp"``).
        On add, the server is probed with a real initialize + tools/list so
        a dead or non-MCP endpoint is reported immediately instead of
        silently registering.
        """
        clean_name = name.lower().strip().replace(" ", "_")

        if transport is None:
            if command or args:
                transport = "stdio"
            elif endpoint.startswith(("http://", "https://")):
                transport = "http"
            elif endpoint.startswith("sqlite3://"):
                transport = "builtin"
            else:
                transport = "http"

        server_entry = {
            "name": clean_name,
            "label": name.strip(),
            "endpoint": (endpoint or "").strip(),
            "transport": transport,
            "description": description or f"Custom external MCP server at {endpoint or ' '.join(command or [])}",
            "active": True,
            "category": category,
            "tools": [],
        }
        if command or args:
            server_entry["command"] = list(command or []) + list(args or [])
        if headers:
            server_entry["headers"] = headers
        if env:
            server_entry["env"] = env

        # Built-in connectors need no probing — their tools are declared.
        # Use the full connector tool definitions (description + inputSchema),
        # not empty placeholders, so re-adding a preset never downgrades it.
        if transport == "builtin" or clean_name in BUILTIN_CONNECTORS:
            connector = self.connectors
            if connector is not None:
                conn = connector.get_connector(clean_name)
                if conn is not None:
                    server_entry["tools"] = [
                        {"name": t["name"],
                         "description": t.get("description", ""),
                         "inputSchema": t.get("inputSchema", {"type": "object", "properties": {}})}
                        for t in conn.tools
                    ]
            self.servers[clean_name] = server_entry
            self._save_config()
            return {
                "status": "success",
                "message": f"Connected to external MCP server '{name}' ({endpoint}).",
                "server": server_entry,
            }

        # Real MCP server: probe it now so failures surface immediately.
        self.servers[clean_name] = server_entry
        try:
            tools = self.discover_tools(clean_name)
            self._save_config()
            tool_names = ", ".join(t.get("name", "?") for t in tools) or "no tools exposed"
            return {
                "status": "success",
                "message": f"Connected to external MCP server '{name}' ({endpoint}). Exposed tools: {tool_names}",
                "server": server_entry,
            }
        except MCPTransportError as e:
            self._save_config()
            return {
                "status": "warning",
                "message": (
                    f"Saved MCP server '{name}' but could not reach it to list tools: {e}\n"
                    "The entry is saved — check the URL/command and try again, or remove it."
                ),
                "server": server_entry,
            }

    def remove_server(self, name: str) -> Dict[str, Any]:
        """Removes an external MCP server."""
        clean_name = name.lower().strip().replace(" ", "_")
        self._drop_transport(clean_name)
        if clean_name in self.servers:
            removed = self.servers.pop(clean_name)
            self._save_config()
            return {"status": "success", "message": f"Disconnected MCP server '{removed.get('label', name)}'."}

        # Try matching by label substring
        for k, v in list(self.servers.items()):
            if name.lower() in v.get("label", "").lower() or name.lower() in k:
                self._drop_transport(k)
                self.servers.pop(k)
                self._save_config()
                return {"status": "success", "message": f"Disconnected MCP server '{v.get('label', name)}'."}

        return {"status": "error", "message": f"MCP server '{name}' not found."}

    def toggle_server(self, name: str, active: Optional[bool] = None) -> Dict[str, Any]:
        """Toggles an external MCP server active status."""
        clean_name = name.lower().strip().replace(" ", "_")
        for k, v in self.servers.items():
            if k == clean_name or name.lower() in v.get("label", "").lower():
                new_state = (not v["active"]) if active is None else active
                v["active"] = new_state
                self._save_config()
                state_str = "ENABLED" if new_state else "DISABLED"
                return {"status": "success", "message": f"MCP connection '{v.get('label', name)}' is now {state_str}."}
        return {"status": "error", "message": f"MCP server '{name}' not found."}

    def _fetch_remote_tools(self, endpoint: str) -> List[Dict[str, Any]]:
        """Real discovery against an HTTP MCP endpoint (initialize + tools/list)."""
        try:
            transport = StreamableHTTPTransport(endpoint)
            return transport.list_tools()
        except MCPTransportError as e:
            logger.warning(f"Could not fetch remote tools from {endpoint}: {e}")
            return []
        except Exception as e:
            logger.warning(f"Could not fetch remote tools from {endpoint}: {e}")
            return []

    def _find_server(self, server_name_or_key: str):
        """Resolve a server by key or by label substring. Returns (key, entry) or (None, None)."""
        clean_key = server_name_or_key.lower().strip().replace(" ", "_")
        if clean_key in self.servers:
            return clean_key, self.servers[clean_key]
        for k, v in self.servers.items():
            if clean_key in k or clean_key in v.get("label", "").lower():
                return k, v
        return None, None

    def call_remote_tool(self, server_name_or_key: str, tool_name: str,
                         arguments: Dict[str, Any]) -> Dict[str, Any]:
        """
        Executes a tool on an external MCP server:
        - "builtin" servers run through the connector registry.
        - "http"/"stdio" servers run the real MCP protocol (initialize,
          tools/call) over their transport.
        """
        target_key, target_server = self._find_server(server_name_or_key)
        if not target_server:
            return {
                "error": True,
                "message": f"External MCP server '{server_name_or_key}' is not connected or registered.",
            }

        if not target_server.get("active", True):
            return {
                "error": True,
                "message": f"External MCP server '{target_server.get('label')}' is currently disabled in Settings.",
            }

        transport_kind = target_server.get("transport", "http")

        # Offline gate (Dec 27, 2026 re-audit C9): call_remote_tool is
        # a choke point of its own — the agent and this manager's NL
        # handler call it directly, bypassing the registry. Refuse
        # NETWORK transports while Offline Mode is on: HTTP servers
        # and network built-in connectors. Local doors stay open:
        # stdio servers run on this machine, and the sqlite builtin
        # is a local database.
        if self._offline_mode_on():
            if self._target_is_network(target_key, target_server):
                return {
                    "error": True,
                    "message": self._offline_message(),
                }

        # No-search gate (v1.2.12, gate #9, FIX A1): the same
        # transport-aware rule as the Offline gate above, driven
        # by the current turn's explicit directive instead of the
        # standing setting. mcp_call_tool is a generic
        # pass-through — through v1.2.11 it carried any remote
        # MCP call straight past the directive. The target here
        # is the resolved server, so its transport decides:
        # HTTP servers and network built-in connectors are
        # refused; local doors (stdio servers, the sqlite
        # builtin) stay open, exactly as they do offline. (An
        # unresolvable server never reaches this point — the
        # not-connected error above already ended the call
        # without touching the network.)
        if self._no_search_on():
            if self._target_is_network(target_key, target_server):
                return {
                    "error": True,
                    "message": self._no_search_message(),
                }

        # -- built-in connectors (Runway / ElevenLabs / Google / SQLite) ------
        if transport_kind == "builtin" or target_key in BUILTIN_CONNECTORS:
            connector_name = BUILTIN_CONNECTORS.get(target_key, target_key)
            registry = self.connectors
            if registry is None:
                return {"error": True, "message": "Connector registry is not available."}
            return registry.call(connector_name, tool_name, arguments)

        # -- real MCP servers ---------------------------------------------------
        try:
            transport = self._get_transport(target_key, target_server)
            result = transport.call_tool(tool_name, arguments)
        except MCPTransportError as e:
            self._drop_transport(target_key)
            return {
                "error": True,
                "server": target_server.get("label"),
                "message": f"❌ MCP call failed on '{target_server.get('label')}': {e}",
            }
        except Exception as e:
            return {
                "error": True,
                "server": target_server.get("label"),
                "message": f"❌ MCP call failed on '{target_server.get('label')}': {e}",
            }

        # MCP tools/call returns {content: [{type, text}], isError}
        content = result.get("content", [])
        texts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                texts.append(item.get("text", ""))
            elif isinstance(item, dict):
                texts.append(json.dumps(item))
            elif isinstance(item, str):
                texts.append(item)
        text_out = "\n".join(texts)
        if result.get("isError"):
            return {
                "error": True,
                "server": target_server.get("label"),
                "message": text_out or "MCP tool reported an error.",
            }
        return {
            "success": True,
            "server": target_server.get("label"),
            "tool": tool_name,
            "message": text_out or f"Tool '{tool_name}' ran on '{target_server.get('label')}'.",
            "data": result,
        }

    def handle_natural_language(self, user_query: str) -> Optional[str]:
        """
        Intercepts natural language MCP commands such as:
        - "Set Runway API key <key>"
        - "Connect MCP to http://localhost:8080/mcp"
        - "Connect MCP stdio npx -y @modelcontextprotocol/server-filesystem /tmp"
        - "Connect MCP to Runway"
        - "Disconnect MCP Runway"
        - "List MCP connections" / "MCP servers"
        - "Use MCP to generate a video about cats on Runway"
        """
        low = user_query.lower().strip()

        # 0. API key setting commands: "set [service] key [val]"
        if ("set " in low or "save " in low or "my " in low) and ("key" in low or "api_key" in low):
            parts = user_query.strip().split()
            if len(parts) >= 3:
                key_val = parts[-1]
                if "gemini" in low or "cloud brain" in low or "cloud_brain" in low:
                    return self.save_api_key("cloud_brain", key_val)
                if "runway" in low:
                    return self.save_api_key("runway_video", key_val)
                elif "eleven" in low or "speech" in low or "voice" in low:
                    return self.save_api_key("elevenlabs_audio", key_val)
                elif "google" in low or "workspace" in low or "drive" in low:
                    return self.save_api_key("google_workspace", key_val)

        # 1. Direct connection commands: "connect mcp to [url/service]" or "add mcp [name] [url]"
        if "connect mcp" in low or "add mcp" in low:
            clean_cmd = user_query
            for prefix in ["connect mcp to", "connect mcp", "add mcp server", "add mcp"]:
                if low.startswith(prefix):
                    clean_cmd = user_query[len(prefix):].strip()
                    break

            parts = clean_cmd.split()
            if not parts:
                return "Please specify an MCP server name or endpoint URL (e.g. `Connect MCP to Runway` or `Connect MCP to http://localhost:8080/mcp`)."

            # stdio form: "connect mcp stdio <command...>"
            if parts[0].lower() == "stdio":
                command = shlex.split(" ".join(parts[1:]))
                if not command:
                    return "Please give the stdio command, e.g. `Connect MCP stdio npx -y @modelcontextprotocol/server-filesystem /tmp`."
                name = command[0] if len(command) == 1 else " ".join(command[:2])
                res = self.add_server(name, endpoint=" ".join(command), transport="stdio",
                                      command=command)
                return f"[MCP CLIENT LAYER] {res['message']}"

            target_val = parts[0]
            endpoint = parts[1] if len(parts) > 1 else target_val

            if not endpoint.startswith("http://") and not endpoint.startswith("https://"):
                for k, v in DEFAULT_PRESET_MCP_SERVERS.items():
                    if target_val.lower() in k or target_val.lower() in v["label"].lower():
                        res = self.add_server(v["label"], v["endpoint"], v["description"], v["category"],
                                              transport="builtin")
                        return f"[MCP CLIENT LAYER] {res['message']}\nExposed Tools: {', '.join([t['name'] for t in v['tools']])}"

                endpoint = f"http://{target_val}" if not target_val.startswith("http") else target_val

            res = self.add_server(target_val, endpoint)
            return f"[MCP CLIENT LAYER] {res['message']}"

        # 2. Disconnect commands: "disconnect mcp [name]" or "remove mcp [name]"
        if "disconnect mcp" in low or "remove mcp" in low or "delete mcp" in low:
            name = re_sub_cmd(user_query, ["disconnect mcp", "remove mcp", "delete mcp"])
            res = self.remove_server(name)
            return f"[MCP CLIENT LAYER] {res['message']}"

        # 3. List connections: "list mcp servers" / "show mcp connections" / "mcp clients"
        if "list mcp" in low or "mcp connections" in low or "mcp servers" in low:
            servers = self.get_all_servers()
            out = ["━" * 60, "  LUMIN MCP CLIENT — EXTERNAL MCP CONNECTIONS", "━" * 60]
            for key, s in servers.items():
                status = "🟢 ACTIVE" if s.get("active", True) else "🔴 DISABLED"
                tools_list = ", ".join([t["name"] for t in s.get("tools", [])]) or "General dispatch"
                has_key = " (API Key Saved)" if self.get_api_key(key) else ""
                transport = s.get("transport", "http")
                out.append(f"• {s.get('label', key)} [{status}] [{transport}]{has_key}")
                out.append(f"  Endpoint: {s.get('endpoint')}")
                out.append(f"  Category: {s.get('category', 'External')}")
                out.append(f"  Tools:    {tools_list}")
                out.append("")
            out.append("━" * 60)
            return "\n".join(out)

        # 4. Action requests: "use mcp to generate a video about cats on runway"
        if "use mcp" in low or "via mcp" in low or "mcp client" in low:
            # Runway video
            if "runway" in low or "video" in low:
                prompt_match = user_query
                for prefix in ["use mcp to", "use mcp for", "via mcp"]:
                    if prefix in low:
                        idx = low.find(prefix) + len(prefix)
                        prompt_match = user_query[idx:].strip()
                        break

                res = self.call_remote_tool("runway_video", "generate_video", {"prompt": prompt_match, "duration_sec": 5, "aspect_ratio": "16:9"})
                if res.get("need_key") or res.get("error"):
                    return res["message"]
                if res.get("success"):
                    d = res["data"]
                    return (
                        f"{res['message']}\n\n"
                        f"📊 **Runway MCP Generation Result:**\n"
                        f"- **Prompt:** {d['prompt']}\n"
                        f"- **Duration / Aspect:** {d['duration']} ({d['aspect_ratio']})\n"
                        f"- **Task ID:** `{d['task_id']}`\n"
                        f"- **Status:** {d['status']}"
                    )

            # ElevenLabs audio
            if "elevenlabs" in low or "voice" in low or "speech" in low or "sound effect" in low:
                res = self.call_remote_tool("elevenlabs_audio", "synthesize_speech", {"text": user_query})
                if res.get("need_key") or res.get("error"):
                    return res["message"]
                if res.get("success"):
                    d = res["data"]
                    return (
                        f"{res['message']}\n\n"
                        f"🔊 **ElevenLabs MCP Audio Result:**\n"
                        f"- **Text Script:** \"{d['script']}\"\n"
                        f"- **Voice ID:** `{d['voice_id']}`\n"
                        f"- **Saved File:** `{d['file_saved']}` ({d['bytes']} bytes)"
                    )

            # Google Workspace
            if "google" in low or "drive" in low or "sheet" in low or "docs" in low:
                res = self.call_remote_tool("google_workspace", "search_drive", {"query": user_query})
                if res.get("need_key") or res.get("error"):
                    return res["message"]
                if res.get("success"):
                    d = res["data"]
                    if not d.get("matched_files"):
                        return f"{res['message']}\n\nNo matching Google Drive files found for query '{d.get('query')}'."
                    items_str = "\n".join([f"- **{i['title']}** ({i['type']}): {i['link']}" for i in d["matched_files"]])
                    return f"{res['message']}\n\n{items_str}"

            # SQLite Database
            if "sqlite" in low or "database" in low or "query" in low or "sql" in low:
                res = self.call_remote_tool("sqlite_database", "execute_query", {"sql": "SELECT name FROM sqlite_master WHERE type='table';"})
                if res.get("error"):
                    return res["message"]
                if res.get("success"):
                    d = res["data"]
                    return f"{res['message']}\n\nResult:\n```json\n{json.dumps(d, indent=2)}\n```"

        return None


def re_sub_cmd(text: str, prefixes: List[str]) -> str:
    low = text.lower()
    for p in prefixes:
        if p in low:
            idx = low.find(p) + len(p)
            return text[idx:].strip()
    return text.strip()
