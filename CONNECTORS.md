# 🔌 LUMIN Connector Hub

Lumin is a **hub**, not a single-purpose bot. Anything that speaks MCP, exposes a small HTTP API, or can be wrapped in a Python module can plug into it — and anything that speaks MCP or HTTP can talk *to* Lumin.

This guide covers the three ways things connect:

1. **MCP client** — Lumin connects *out* to any MCP server (tools, data sources, apps).
2. **MCP server** — any MCP-compatible client (Claude Desktop, Cursor, …) connects *in* to Lumin and uses its tools.
3. **Connector plugins** — small Python modules that wrap a REST API or a local data source into Lumin tools.
4. **REST API** — the HTTP endpoints behind the local auth token, for anything with an HTTP client on this machine.


> **Security first.** Connecting more things never means exposing Lumin unauthenticated. The server binds loopback (`127.0.0.1`) only — local-only, no remote access. The local token (`.lumin_token`) is a defense-in-depth layer. See [SECURITY.md](SECURITY.md).

---

## Hub at a glance

```
External MCP server (HTTP or stdio) ──MCP──▶ Lumin MCP client ──▶ agent tools
                                                │
Local REST API / data source ──connector──▶ ConnectorRegistry
                                                │
MCP client (Claude Desktop, Cursor) ──MCP──▶ Lumin MCP server (stdio or HTTP bridge)
                                                │
Any HTTP client on this machine ──REST──▶ server.js /api/*
```

---

## 1. MCP client — Lumin connects out

The MCP client lives in `tools/mcp_client.py` and speaks the real Model Context Protocol (spec version `2024-11-05`): an `initialize` handshake, `notifications/initialized`, session IDs, and `tools/list` / `tools/call` over two transports.

### Transports

| Transport | Use when | Example |
|---|---|---|
| **Streamable HTTP** | The server has an HTTP endpoint | `https://mcp.example.com/mcp` |
| **stdio** | The server is a local command | `npx -y @modelcontextprotocol/server-filesystem /data` |
| **builtin** | It is one of the built-in connectors below | Runway, ElevenLabs, Google Workspace, SQLite |

### Configuring servers

Servers are stored in `external_mcp_servers.json` in the project root. Each entry has a `name`, an `endpoint`, a `transport` (`http`, `stdio`, or `builtin`), and transport-specific fields:

```json
{
  "my-files": {
    "name": "my-files",
    "endpoint": "stdio://npx -y @modelcontextprotocol/server-filesystem /home/caleb/docs",
    "transport": "stdio",
    "command": "npx",
    "args": ["-y", "@modelcontextprotocol/server-filesystem", "/home/caleb/docs"],
    "enabled": true
  },
  "weather-api": {
    "name": "weather-api",
    "endpoint": "https://mcp.example.com/mcp",
    "transport": "http",
    "headers": { "Authorization": "Bearer <your key>" },
    "enabled": true
  }
}
```

You rarely need to edit this file by hand — use the chat commands below, or the UI's MCP section.

### Chat commands

```
List MCP connections
Connect MCP to https://mcp.example.com/mcp
Connect MCP stdio npx -y @modelcontextprotocol/server-filesystem /home/caleb/docs
Disconnect MCP my-files
Use MCP to generate a video about cats on Runway
```

**Probing on connect.** When you add a real HTTP or stdio server, Lumin immediately runs `initialize` + `tools/list` against it. If the server doesn't answer, the entry is still saved — but you get a clear warning explaining why, instead of a dead server silently sitting in the list.

### Calling a remote tool

The agent validates remote tool names against what the server actually advertised (`get_all_tools()`), then dispatches the call over the right transport and converts the MCP content blocks back into Lumin's normal tool-result shape. Tool results from MCP servers are treated like any other tool result: they can be used in a reply, shown in the UI, or chained into the next agent step.

---

## 2. MCP server — clients connect in to Lumin

`tools/mcp_server.py` is a real MCP server over stdio. It exposes Lumin's built-in tools **and** every connector tool (see §3) as MCP tools with qualified names — `<connector>_<tool>`, e.g. `weather_get_current_weather`, `notes_save_note`.

### Over stdio (Claude Desktop, Cursor, …)

```bash
python -m tools.mcp_server
```

Claude Desktop config (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "lumin": {
      "command": "python",
      "args": ["-m", "tools.mcp_server"],
      "cwd": "C:\\path\\to\\Project-Lumin"
    }
  }
}
```

### Over HTTP

The web server bridges MCP over plain HTTP. Send a JSON-RPC request to:

```
POST /api/mcp
```

`GET /api/mcp` answers `405` with an explanation. Notifications (requests with no `id`) get a `202` with no body. A single request is proxied to the stdio server with a 30-second timeout; the bridge respawns the process if it exits, and is killed when the server shuts down.

```bash
curl -X POST http://localhost:3000/api/mcp \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

---

## 3. Connector plugins — wrap anything as a Lumin tool

A **connector** is one Python module in `connectors/` plus, optionally, one entry in `connectors.json`. It wraps a REST API, a local file, or a database and exposes its actions as tools with MCP/JSON-Schema definitions. The agent, the MCP server, the CLI, and the REST API all use the same registry, so a connector works everywhere at once.

### Built-in connectors

| Connector | Tools | Needs a key? |
|---|---|---|
| `cloud_brain` | `chat`, `status` | Yes — `GEMINI_API_KEY` (free from Google AI Studio) |
| `weather` | `get_current_weather`, `get_forecast` | No — Open-Meteo, free |
| `news` | `search_hn`, `top_stories` | No — Hacker News API, free |
| `notes` | `save_note`, `list_notes`, `search_notes` | No — local JSONL file |
| `runway_video` | `generate_video`, `extend_video` | Yes — `RUNWAY_API_KEY` |
| `elevenlabs_audio` | `synthesize_speech`, `generate_sound_effect` | Yes — `ELEVENLABS_API_KEY` |
| `google_workspace` | `search_drive`, `create_sheet_row` | Yes — `GOOGLE_API_KEY` |
| `sqlite_database` | `execute_query`, `describe_tables` | No — local `mcp_database.db` |

### Cloud Brain — a frontier model when you're online

Lumin is local/offline by design, but when the user is online the hard questions — deep conversation, research, complex reasoning — can go to a powerful cloud model instead of the local 8B, so it can actually teach, not just give okay answers. The default provider is **Google Gemini**, because its free tier costs nothing: a free API key from Google AI Studio, no credit card, no payment.

There is no public Muse API, so the cloud brain is a frontier model via API, not Muse.

**How to get a free key (2 minutes):**

1. Open https://aistudio.google.com/apikey and sign in with a Google account.
2. Click **Create API key** (a new Google Cloud project is created for you — free).
3. Paste the key in Lumin: Settings → **Cloud Brain** → *Gemini API key* → Save. Or type in chat: `Set Gemini API key <your key>`. Or set the `GEMINI_API_KEY` environment variable before starting Lumin.

The key is stored only on this computer (`agent_config.json` → `mcp_api_keys`), never shown back, and only ever sent to Google.

**How routing decides local vs cloud:**

| Question | Brain |
|---|---|
| Casual chat ("hey", "how was your day") | Local — the fast 3B is quicker than a cloud round-trip |
| Deep conversation ("what do you think about free will") | Cloud, when online |
| Research / factual questions (searches first, then the answer is written from real sources) | Cloud writes the grounded answer, when online |
| Complex reasoning | Cloud, when online |
| Code, files, documents, images, writing, system tasks | Local — the cloud model cannot touch local files |
| Anything, when offline | Local — and it says so plainly |

**How you can tell which brain answered:** cloud answers end with a tag line — `*— Cloud brain (Gemini gemini-3.8-flash) · online*`. If the cloud brain was enabled but unreachable or offline, the local model answers and a note says so plainly. If the cloud brain is off, there is no note — you chose local-only.

**Cost note (free tier):** the Gemini free tier is $0 and never expires, but it is rate-limited — a few requests per minute and a daily cap. Your exact limits show per project in AI Studio and are not guaranteed; Google has cut them without notice before. If a call hits the limit, Lumin tells you to wait a bit — the local model still works meanwhile. Going over the free tier does not silently start charging you: paid use needs billing enabled on the Google Cloud project, which Lumin never does.

**Provider switching:** all three providers are wired — Gemini, OpenAI (ChatGPT) and Anthropic (Claude). Each has its own API key (`agent_config.json` → `mcp_api_keys` → `cloud_brain` / `cloud_openai` / `cloud_anthropic`, saved per provider in Settings → Cloud Brain) and its own model (`cloud_brain` → `models` → per provider; the flat `model` key names the default provider's model). The default provider for unlocked hard questions is `cloud_brain` → `provider`. The top-left model selector can also lock the chat to one provider ("Cloud Brain (ChatGPT)" etc.) — a locked provider answers every conversational turn, and if its key is missing Lumin says so plainly and the local model answers.

**Honest limits:**

- The cloud brain is only as good as the model behind it. The default is Gemini; picking Claude in the selector routes to Anthropic's Claude API — a frontier model via API, not the Muse app.
- Free-tier rate limits mean the cloud brain can say "wait a bit" on a busy day; the local model is the fallback.
- The 2.5 Gemini models were deprecated Dec 1, 2026 — the default model is `gemini-3.8-flash`, Google's named model for new projects. Don't switch back to a 2.x name.
- Like any cloud service, your prompts go to the provider you picked when the cloud brain answers (Google's terms say free-tier prompts may be used to improve their models). Offline turns never leave the machine.

### Honest limits

- **Runway `extend_video`** is not wired to the Runway API yet — it says so instead of silently generating a new video.
- **Google Workspace** uses an API key. That reaches files/sheets shared with that key's Google Cloud project; private files need OAuth, which is not implemented.
- **SQLite** runs the SQL you give it against the local database file — only point it at a database you trust.

### The connector interface

Every connector subclasses `connectors.base.BaseConnector`:

```python
from connectors.base import BaseConnector

class MyConnector(BaseConnector):
    name = "my_service"            # unique id, used in qualified tool names
    label = "My Service"           # display name
    category = "productivity"
    description = "What this connector does."
    api_key_env = "MY_SERVICE_API_KEY"   # None if no key is needed
    tools = [                        # MCP / JSON-Schema shaped
        {
            "name": "do_thing",
            "description": "Do the thing.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "What to do."},
                },
                "required": ["text"],
            },
        }
    ]

    def call_tool(self, tool_name, arguments):
        if tool_name == "do_thing":
            # ... call the API, read a file, query a DB ...
            return {"success": True, "server": self.name, "tool": tool_name,
                    "message": "Done.", "data": {...}}
        return {"error": True, "message": f"Unknown tool: {tool_name}"}
```

Rules:

- **Discovery is automatic.** Any `connectors/*.py` module is imported; every `BaseConnector` subclass defined in it is registered. Files starting with `_` are skipped (`_template.py` is the copy-paste starting point).
- **Tool names are qualified** as `<connector>_<tool>` (e.g. `weather_get_current_weather`) so two connectors can offer the same tool name without colliding. Plain names work too, when only one connector provides them.
- **Result shape** (kept compatible with the MCP client): success is `{"success": True, "server":…, "tool":…, "message":…, "data": {...}}`; failure is `{"error": True, "message":…}`; a missing API key is `{"error": True, "need_key": True, "server":…, "message":…}`.
- **Credentials**: environment variables win. Otherwise the key is read from `agent_config.json` → `mcp_api_keys`. Keys saved through the UI or chat land there and are also mirrored into the environment for the running process. Never hardcode a key in a connector module.

### Enabling / disabling connectors

`connectors.json` in the project root maps connector names to `true`/`false`. A connector with no entry is enabled by default.

```json
{
  "weather": true,
  "news": true,
  "notes": true,
  "runway_video": true,
  "elevenlabs_audio": true,
  "google_workspace": true,
  "sqlite_database": true
}
```

### Testing a connector from the command line

```bash
python -m connectors.cli list
python -m connectors.cli call weather get_current_weather '{"latitude": 36.15, "longitude": -95.99}'
echo '{"query": "local ai"}' | python -m connectors.cli call news search_hn
```

`cli list` prints the registry; `cli call` prints exactly one JSON object — the result dict above. Arguments come from the last CLI argument or from stdin as one JSON object.

---

## 4. How to connect something new — worked example

The `notes` connector is the worked example: a local-only connector with no API key, no network, and three tools. Here is how it was built, step by step.

**Step 1 — Copy the template.**

```bash
cp connectors/_template.py connectors/notes.py
```

**Step 2 — Fill in the metadata and tools.** The notes connector defines `name = "notes"`, `label = "Local Notes"`, `category = "productivity"`, `api_key_env = None` (nothing secret needed), and three tools: `save_note` (takes `text` and optional `tags`), `list_notes` (takes `limit`), and `search_notes` (takes `query`). Each tool has a JSON-Schema `inputSchema` so the agent and MCP clients know exactly what to pass.

**Step 3 — Implement `call_tool`.** Each tool is a small local operation: `save_note` appends one JSON object per line to `connector_notes.jsonl` in the project root; `list_notes` reads the last N lines back; `search_notes` scans them for a case-insensitive match. No network, no key, no setup. Return the standard result dict — `{"success": True, "server": "notes", "tool": "save_note", "message": "Note saved.", "data": {"note": {...}}}`.

**Step 4 — Test it with the CLI.**

```bash
python -m connectors.cli call notes save_note '{"text": "Buy milk", "tags": ["groceries"]}'
python -m connectors.cli call notes list_notes '{}'
python -m connectors.cli call notes search_notes '{"query": "milk"}'
```

**Step 5 — Use it.** It is already live: the agent can call `notes_save_note` in chat, the MCP server exposes it to Claude Desktop / Cursor, and `POST /api/connectors/call` exposes it over HTTP. To disable it later, set `"notes": false` in `connectors.json`.

That is the whole pattern. A REST-API connector is the same shape, with `call_tool` doing one HTTP request per tool and `api_key_env` naming the environment variable for the key (see `connectors/weather.py` for a keyless HTTP example and `connectors/runway.py` for a keyed one).

---

## 5. REST API reference

Base URL: `http://localhost:3000` by default. All routes below are under `/api`, so the local token and rate limiting apply: **loopback requests are exempt; any non-loopback request must present the token** as `Authorization: Bearer <token>`, an `X-Lumin-Token` header, or `?token=<token>`. JSON bodies are capped at 10 MB; single file uploads at 100 MB.

| Method & path | What it does |
|---|---|
| `GET /api/config` | Current agent config (safe keys only) |
| `POST /api/config` | Update config — **allowlist only**; safety-critical keys (`unrestricted_mode`, `auto_approve`, `auto_approve_destructive`, `bypass_denylist`) are rejected with 403 |
| `GET /api/connectors` | List connectors and their tools |
| `POST /api/connectors/call` | Call a connector tool: `{"connector": "weather", "tool": "get_current_weather", "arguments": {...}}` |
| `POST /api/connectors/set-key` | Save a connector API key: `{"connector": "cloud_brain", "key": "..."}` — the key is never echoed back |
| `POST /api/mcp` | MCP server bridge (JSON-RPC request; see §2) |
| `GET /api/mcp` | `405` — explains that MCP speaks JSON-RPC over POST |
| `GET /api/models` | Installed Ollama models |
| `POST /api/models/pull` | Pull a model (real progress; fails honestly if Ollama is down) |
| `POST /api/models/switch` · `/load` · `/unload` | Switch / load / unload a model |
| `POST /api/chat` | Chat with the agent over HTTP |
| `POST /api/tts` | Synthesize speech |
| `POST /api/context` · `GET /api/context` | Read / update conversation context |
| `GET /api/skills` · `POST /api/skills` · `POST /api/skills/record` | Skill library |
| `POST /api/upload` · `/api/upload-batch` · `/api/uploads/cleanup` | File uploads |
| `GET /api/diagnostics/logs` | Server logs |
| `POST /api/shutdown` | Stop the agent and server |
| `POST /api/client/heartbeat` · `/api/client/disconnect` | Client presence beacons |

---

