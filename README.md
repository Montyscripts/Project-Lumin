<div align="center">
  <img
    src="assets/lumin_logo.png"
    alt="Lumin icon"
    width="256"
  />
  <h1 align="center">Lumin</h1>
  <h4 align="center">A local AI that talks back like a person, stays quiet like a wingman, and tells you when it doesn't know.</h4>
</div>

<div align="center">

[![Status](https://img.shields.io/badge/Status-Early%20Prototype-orange)](https://github.com/Montyscripts/Project-Lumin)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python: 3.11–3.13](https://img.shields.io/badge/Python-3.11--3.13-3776AB.svg?logo=python&logoColor=white)](https://python.org)
[![Node.js: 20+](https://img.shields.io/badge/Node.js-20+-339933.svg?logo=nodedotjs&logoColor=white)](https://nodejs.org)
[![Ollama: Local Inference](https://img.shields.io/badge/Ollama-Local--First-black.svg?logo=ollama&logoColor=white)](https://ollama.com)
[![Model Context Protocol](https://img.shields.io/badge/MCP-Experimental-7057ff.svg)](#-model-context-protocol-dual-mcp-engine)
[![Platform: Windows | Linux | macOS | Docker](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20Docker-blueviolet.svg)](#-quick-start)

**Lumin is a local-first AI desktop companion — a voice assistant, 3D audio visualizer, and coding agent that runs entirely on your own hardware, with local models via Ollama. No account required: it runs locally by default, and the optional cloud features stay off until you turn them on.**

> **Current status**: Early prototype. The core features work on the author's machine; cross-platform reliability and polish are still limited. This is not a production-ready product.

[Quick Start](#-quick-start) • [Why star this?](#-why-star-this) • [Current Capabilities](#-current-capabilities) • [Cloud Brain](#-cloud-brain-optional) • [Interface & Modes](#-workspace-modes) • [Dual MCP Engine](#-model-context-protocol-dual-mcp-engine) • [System Architecture](#-system-architecture-the-4-pillars) • [Roadmap](#-roadmap--current-status) • [Contributing](#-contributing--community)

---
</div>

## ⭐ Why star this?

Most local LLM projects give you a chat box and a model. Lumin is built around a different idea — **an AI that behaves like a good one should**:

| What makes it different | How it works |
|---|---|
| **🙅 Honest offline** | When Lumin is offline and can't verify something, it says so plainly — *"I can't verify this offline, go online and ask me again"* — instead of inventing a forecast, a fact, or a link. No hallucinated answers, no fake confidence. |
| **⚡ Fast, direct chat** | Casual chat runs on a small, fast local model (`llama3.2:3b` by default) so "how was your day" gets a short, first-person answer in seconds on CPU — not a 20-second essay. Bigger models stay for the hard work (code, reasoning, writing). |
| **🔌 Connect-anything hub** | A real MCP client *and* MCP server, plus a plugin system. Connect Lumin to any MCP server, let Claude Desktop or Cursor use Lumin's tools, or wrap any API as a connector. Built-ins include weather (Open-Meteo, no key), news, notes, Runway, ElevenLabs, Google Workspace, and SQLite. |
| **🧵 Talk while it works** | Long tasks run in the background while the conversation keeps going. Ask it to research something, keep talking, and it brings the result back when it's done — instead of making you wait in silence. |
| **🎛️ Models you can manage** | Pick the active model per task from inside the app, or type any model name and install it right there — it pulls from Ollama with real progress and becomes usable immediately. No terminal required. |
| **🎨 3D audio-reactive interface** | A Three.js GLSL sphere that reacts to your voice and its own speech, with bloom post-processing and a cinema mode. It looks alive while you talk. |

**In one line:** most local AI projects answer questions. Lumin is trying to be an AI you'd actually enjoy using — fast, honest, quiet when it should be, and connected to whatever you want.

<div align="center">

  <p><strong>✨ Inspiration</strong></p>
  <p>A short Star Trek: Strange New Worlds meme GIF.</p>
  <img src="assets/lumin-demo.gif" alt="LUMIN Demo" width="900">

  <br>
  <hr>
  <br>

  <p><strong>🚀 Install</strong></p>
  <p>Requires Python 3.11–3.13, Node.js 20+, and Ollama (pull a model like <code>llama3.2:3b</code>).<br>
  From download to running in under a minute once those are installed.</p>
  <img src="assets/Install - Lumin - Tut.gif" alt="Lumin Install" width="900">

  <br>
  <hr>
  <br>

  <p><strong>🎨 Styles</strong></p>
  <p>Different visual styles and looks of the 3D interface.<br>
  Feel free to try customizing your own.</p>
  <img src="assets/Show - Lumin - Styles.gif" alt="Lumin Styles" width="900">

  <br>
  <hr>
  <br>

  <p><strong>🎬 1-Min Showcase</strong></p>
  <p>Live demo of voice + tools in action.</p>
  <img src="assets/1 min - Showcase - Lumin - Prompts.gif" alt="Lumin 1-Min Showcase" width="900">
  <p><em>
  Who are you in one clear sentence?<br>
  Open Gmail in the browser right now.<br>
  Open YouTube, search for “Star Trek intro”, then click the first video and play it.<br>
  Analyze the attached PDF accurately. Respond only as a wise old grandfather explaining it simply.<br>
  Summarize everything we have talked about in this conversation so far in 4 short bullets.
  </em></p>

</div>

## 💡 Why Lumin?

Most voice assistants send your voice to the cloud, answer slowly, and can't touch your desktop. Lumin is built on a different idea: everything runs locally, for developers who want privacy and real desktop control:

1. **Local-First Engine** — Runs via Ollama with dynamic model routing (`qwen2.5-coder`, `llama3.2`, `phi4-mini`, `gemma3`, `minicpm-v`). No required cloud API keys — everything runs locally unless you choose to turn on an optional cloud feature (like the Cloud Brain below). Casual chat defaults to the fast `llama3.2:3b`; heavier models handle code, reasoning, and writing.
2. **Honest by design** — Factual questions are grounded in web search with source links. Offline, Lumin says it doesn't know instead of guessing. It never invents facts, dates, prices, or links.
3. **Audio-Reactive 3D Visualizer** — A Three.js GLSL vertex-deformed sphere with custom fragment shaders and bloom post-processing that responds to microphone input and TTS audio streams.
4. **Voice Pipeline** — Conversational voice with STT, Edge-TTS neural speech, and basic feedback handling during playback. Continuous duplex mode exists but is still fragile.
5. **First-Class Context Workspace** — File-backed markdown store (`lumin_context/USER.md`, `IDENTITY.md`, `RULES.md`, `MEMORY.md`) injected into reasoning cycles, so Lumin remembers who you are across sessions.
6. **Reusable Skills Registry** — Structured capability packs with natural-language and 1-click style triggers (Morning Brief, Daily Status, Diagnostics, Research, and custom packs).
7. **Developer & Coding Tools** — File editing, basic AST structural extraction, shell execution, and live terminal streaming. Advanced autonomous coding features are still early.
8. **Connector Hub & Dual MCP** — A real MCP client (Streamable HTTP and stdio transports) and MCP server (stdio and an HTTP bridge), plus a pluggable connector system so any service can plug into Lumin. See [CONNECTORS.md](CONNECTORS.md).
9. **Background multitasking** — Long tasks run on background threads while the conversation keeps going; results are delivered the moment they're ready.

---

## ⚡ Current Capabilities

| Capability                        | Current Status     | Description                                                                 |
|-----------------------------------|--------------------|-----------------------------------------------------------------------------|
| **Fast casual chat**              | Working            | `llama3.2:3b` default for chat — short, first-person answers in seconds on CPU. Greetings can never route to the wrong model. |
| **Honest offline**                | Working            | Offline + can't verify = a plain "I can't verify this offline" — never a made-up answer or invented link. |
| **Web-grounded research**         | Working            | Factual questions search the web first and answer from the results, with source links cited. |
| **Background multitasking**       | Working            | Long tasks run in the background; keep talking and the result comes back when it's done. |
| **In-app model management**       | Working            | Pick the active model per task, or type any model name to install it from inside the app (real pull progress, auto-activates). Models you download or create in Ollama yourself show up too — hit **Rescan** in the model picker and they appear in the list, no restart needed. |
| **Local-First Voice Agent**       | Working            | Microphone STT + Edge-TTS with caching. Tap the mic on the Voice tab for a hands-free voice call: talk to the visualizer, it answers out loud, talk over it to interrupt, and the whole conversation lands in the chat history. |
| **3D Audio-Reactive Visualizer**  | Working            | Three.js WebGL canvas with GLSL audio-reactive sphere, particles, lighting, and bloom. The sphere dances to the agent's voice only, and rendering quality adapts to your hardware — full quality on capable machines, lighter tiers on older ones. |
| **Ollama Auto-Router**            | Working            | Task-based routing to different local models for coding, vision, documents, and general chat. |
| **First-Class Context Layer**     | Working            | Persistent markdown workspace (`USER.md`, `IDENTITY.md`, `RULES.md`, `MEMORY.md`) with disk sync. |
| **Skills System**                 | Working            | Reusable capability packs with natural-language and simple triggers. |
| **Tool Registry**                 | Working            | File I/O, basic AST mapping, terminal execution, and simple browser tools. |
| **Live Terminal & Dev Console**   | Working            | Real-time WebSocket terminal streaming and subprocess management. |
| **Dual MCP Engine**               | Experimental       | Real MCP client (Streamable HTTP + stdio) and MCP server (stdio + HTTP bridge), plus a pluggable connector system. New in this build; not yet hardened. |
| **Universal File & Doc Parser**   | Working            | Extraction support for PDF, DOCX, XLSX, PPTX, text files, and ZIP archives. |
| **Cross-platform reliability**    | Limited            | Primarily validated on the author’s Windows setup. Expect rough edges elsewhere. |

---

## ☁️ Cloud Brain (Optional)

Lumin runs fully on local models — but if you want a bigger brain for the hard questions, the **Cloud Brain** lets you route chats to a hosted model instead:

- **Off by default.** Nothing changes until you turn it on in Settings and add your own API key.
- **Your pick of provider**: **Gemini**, **ChatGPT** (OpenAI), **Claude** (Anthropic), or **DeepSeek**.
- **Bring your own key.** You pay your provider directly; Lumin only sends requests while the Cloud Brain is on.
- **Local still works without it.** Local models, web search, voice, and every tool keep working with the Cloud Brain off — it's an extra brain, not a requirement.

Picking models stays simple either way: download or create a model in Ollama, hit **Rescan** in the model picker, and it appears in the list — no restart needed.

---

## 💻 Workspace Modes

Lumin provides three primary workspace modes plus an ambient presentation mode:

```
+-----------------------------------------------------------------------------------------------+
|  [VOICE MODE]          |  [AGENT MODE]         |  [SETTINGS PANEL]                            |
|  - 3D sphere center    |  - Split workspace    |  - Context & Skills Workspace                |
|  - Real-time audio FFT |  - Chat & task stream |  - Voice catalog & Edge-TTS                  |
|  - Live STT transcript |  - Live Terminal logs |  - Ollama models & routing                   |
|  - Neural voice output |  - File & code tools  |  - 3D shader params & MCP server config      |
+-----------------------------------------------------------------------------------------------+
```

* **Voice Mode**: Minimalist stage centered on the 3D reactive sphere with live conversational transcripts and hands-free microphone interaction.
* **Agent Mode**: Engineering-oriented workspace with chat history, subtask tracking, file previews, and live terminal.
* **Settings**: Configuration for Context Workspace (`lumin_context/`), Skills Registry, voice selection, Ollama models, wake words, 3D graphics quality, and MCP servers.
* **Cinema Mode (`Esc` / `H`)**: Ambient presentation mode that maximizes the 3D visualization and hides UI chrome.

---

## 🚀 Quick Start

### Requirements (install these first)

| Requirement | Version | Download |
|-------------|---------|----------|
| **Python** | 3.11, 3.12, or 3.13 | [python.org](https://www.python.org/downloads/) |
| **Node.js** | LTS (20+) | [nodejs.org](https://nodejs.org/) |
| **Ollama** | Latest | [ollama.com](https://ollama.com/) |

> **Important**: Python 3.11–3.13 is supported. Python 3.14 is **not** supported yet (it breaks NumPy) — see [docs/INSTALLATION.md](docs/INSTALLATION.md).  
> After installing Ollama, pull a starter model:  
> `ollama pull llama3.2:3b`

---

### 1. Windows (Recommended)

**Option A — Setup Installer (easiest)**

1. Install the three requirements above (plus the [Microsoft Visual C++ Redistributable (x64)](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) — the installer checks for Ollama and the VC++ runtime before installing and tells you in plain language if either is missing).
2. Download and run the latest `LUMIN_Setup_v*.exe` from the [Releases](https://github.com/Montyscripts/Project-Lumin/releases) page (or build it yourself from a fresh clone — see *Building the installer* below).
3. After installation, launch **LUMIN** from the Start Menu or desktop shortcut (the shortcut runs `start_app.bat`).
4. The app opens at **http://localhost:3000**.

**Building the installer (from a fresh clone)**

Everything the installer packages either ships in this repo or is built by the build script — no file from the author's machine is needed:

```cmd
git clone https://github.com/Montyscripts/Project-Lumin.git
cd Project-Lumin
installer\build_installer.bat
```

`build_installer.bat` verifies every payload source in `installer/lumin.iss` exists, rebuilds the web page into `dist/` with npm if it is missing (the prebuilt `dist/` is committed, so this is normally a no-op), then compiles with Inno Setup 6 (install it from [jrsoftware.org](https://jrsoftware.org/isdl.php) if the script says it is missing). The result is `dist_installer\LUMIN_Setup_v1.2.33.exe`.

> **Windows SmartScreen note**: the installer isn't code-signed yet, so Windows may show a "Windows protected your PC" prompt when you run it. Click **More info**, then **Run anyway** to continue — that's expected for now.

**Option B — From source**

```cmd
git clone https://github.com/Montyscripts/Project-Lumin.git
cd Project-Lumin

install_windows.bat
start_app.bat
```

`install_windows.bat` creates the Python virtual environment and installs frontend packages.  
It does **not** install Python, Node.js, or Ollama — those must already be present.

**Daily use**

| Script | Purpose |
|--------|---------|
| `start_app.bat` | Normal silent launch |
| `start_app_debug.bat` | Foreground console with live logs |
| `start_agent.bat` | CLI-only agent |
| `stop_app.bat` | Stop background services |

---

### 2. Linux & macOS

```bash
# 1. Install prerequisites
#    Python 3.11–3.13, Node.js 20+, Ollama

# 2. Clone and set up
git clone https://github.com/Montyscripts/Project-Lumin.git
cd Project-Lumin

python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

npm install
npm run build                     # or npm run dev for development

# 3. Pull a model (if you haven't already)
ollama pull llama3.2:3b

# 4. Launch
# Terminal 1 – agent
python agent.py

# Terminal 2 – web UI
npm run dev
# or: node server.js
```

Open **http://localhost:3000** in a modern browser.

---

### 3. Docker (Experimental)

```bash
docker-compose up -d
docker-compose logs -f lumin-agent
```

Access the UI at **http://localhost:3000**.

> GPU passthrough for NVIDIA is available in `docker-compose.yml` but still experimental.

---

### ✅ Try this first (60 seconds)

Once it's running, these three questions show what Lumin is about:

1. **"How was your day?"** — a short, human answer in seconds, not a meta-essay about AI.
2. **"What's the weather in Denver right now?"** — a real answer from the built-in weather connector, not a guess.
3. **Turn off Wi-Fi, then ask "What's the latest news?"** — Lumin says it can't verify that offline instead of making something up.

If those three land, you get the idea. If any of them doesn't, [open an issue](https://github.com/Montyscripts/Project-Lumin/issues) — that's the fastest way to make it better.

---

## 🔌 Model Context Protocol (Dual MCP Engine)

Lumin's connector hub speaks real MCP (JSON-RPC 2.0). The client connects out to any MCP server over Streamable HTTP or stdio; the server exposes Lumin's own tools to any MCP-compatible client over stdio or an HTTP bridge. A plugin system (`connectors/`) wraps ordinary APIs and local services the same way. See [CONNECTORS.md](CONNECTORS.md) for the full guide.

```
                       ┌─────────────────────────┐
                       │   External MCP Hosts    │
                       │ Claude Desktop / Cursor │
                       └────────────┬────────────┘
                                    │ (JSON-RPC 2.0 stdio/SSE)
                                    ▼
                         ╔═════════════════════╗
                         ║   LUMIN MCP SERVER  ║
                         ║  Exposes Desktop    ║
                         ║  Tools & Ollama LLM ║
                         ╠═════════════════════╣
                         ║   LUMIN MCP CLIENT  ║
                         ║  Consumes Remote    ║
                         ║  APIs & Toolsets    ║
                         ╚══════════╤══════════╝
                                    │
                                    ▼
                       ┌─────────────────────────┐
                       │  External MCP Services  │
                       │  GitHub, SQLite, APIs   │
                       └─────────────────────────┘
```

* **Run Lumin as an MCP Server** for Claude Desktop or Cursor:

  ```json
  {
    "mcpServers": {
      "lumin": {
        "command": "python",
        "args": ["-m", "tools.mcp_server"],
        "cwd": "/path/to/Project-Lumin"
      }
    }
  }
  ```

* **Connect Lumin to External MCP Servers**: Add a server in `external_mcp_servers.json` or through the Settings panel — an HTTP URL for Streamable HTTP, or a command (e.g. `npx -y @modelcontextprotocol/server-filesystem <dir>`) for stdio. Lumin probes the server on connect, so a dead endpoint is reported instead of silently registered. Ordinary APIs can also plug in as connectors in `connectors/` — see [CONNECTORS.md](CONNECTORS.md).

This part of the system works, but it is still early and not fully hardened for production use.

---

## 🧱 System Architecture (The 4 Pillars)

```
Project-Lumin/
├── lumin_context/            # Pillar 2: First-Class Context Workspace
│   ├── USER.md               # User identity, technical background & goals
│   ├── IDENTITY.md           # Lumin tone, persona & behavioral directives
│   ├── RULES.md              # Operational boundaries, safety & output rules
│   ├── MEMORY.md             # Durable facts & persistent knowledge
│   └── SKILLS/
│       └── registry.json     # Pillar 3: Registered reusable capability packs
├── core/                     # Pillar 4: Runtime Harness & Execution Loop
│   ├── agent.py              # Orchestration loop, state machine & routing
│   ├── router.py             # Task-based intent router & model selector
│   ├── runtime_context.py    # Dynamic prompt context injection
│   ├── resource_governor.py  # Sandboxing policy & resource monitor
│   ├── capabilities.py       # Capability registry & diagnostics
│   ├── background_tasks.py   # Background tasks: talk while Lumin works
│   └── writing.py            # Longform text & structured documentation
├── connectors/               # Connector hub: pluggable service connectors
│   ├── registry.py           # Discovery, config & routing for connectors
│   ├── base.py               # Base class every connector subclasses
│   ├── weather.py            # Example: Open-Meteo (no key)
│   ├── news.py               # Example: Hacker News (no key)
│   └── notes.py              # Example: local notes (no network)
├── llm/                      # Pillar 1: Model Brain & Inference
│   └── client.py             # Ollama local inference client
├── audio/
│   ├── tts_cache.py          # Edge-TTS voice synthesizer with LRU cache
│   └── local_tts.py          # Local fallback speech synthesis
├── memory/
│   └── manager.py            # Ephemeral session context & semantic memory
├── tools/
│   ├── registry.py           # Core tools: File I/O, Selenium, Shell & AST
│   ├── mcp_server.py         # JSON-RPC 2.0 MCP Server implementation
│   └── mcp_client.py         # MCP Client for remote tool integration
├── src/
│   ├── main.tsx              # Lit reactive single-page application
│   ├── visual-3d.tsx         # Three.js 3D sphere canvas with GLSL shaders
│   ├── backdrop-shader.ts    # Raymarched ambient backdrop shader
│   ├── services/
│   │   ├── context-manager.ts
│   │   ├── skills-manager.ts
│   │   ├── settings-manager.ts
│   │   └── agent-websocket.ts
│   └── components/
│       ├── chat-message-list.ts
│       ├── terminal-panel.ts
│       ├── visualizer-controls.ts
│       ├── model-selector.ts
│       ├── status-bar.ts
│       └── settings/
├── server.js                 # Node.js API server & WebSocket bridge
├── docs/                     # Architecture, commands, troubleshooting
├── docker-compose.yml
└── package.json
```

---

## 💻 Hardware & Local Inference Guidance

| Hardware Tier         | Memory   | GPU / VRAM          | Recommended Models & Workflows              | Realistic Capabilities                              |
|-----------------------|----------|---------------------|---------------------------------------------|-----------------------------------------------------|
| **Laptop / Entry**    | 8–16 GB  | CPU Only / Integrated | `llama3.2:3b`, `phi4-mini`                  | Basic voice conversation, simple shell tasks        |
| **Mid-Range Desktop** | 16–32 GB | 6–10 GB VRAM        | `qwen2.5-coder:7b`, `llama3.2:3b`           | Coding help, document work, research                |
| **Enthusiast**        | 32–64 GB | 12–16 GB VRAM       | `qwen2.5-coder:14b`, `minicpm-v:8b`         | Heavier multimodal and agent workloads              |
| **Workstation**       | 64+ GB   | 24+ GB VRAM         | Larger coder + vision models                | More ambitious multi-step agent pipelines           |

Results vary significantly with model size, quantization, and system load.

---

## 📍 Roadmap & Current Status

**Currently working / mostly working**
* [x] Task-driven dynamic Ollama model routing (fast 3B model for chat, bigger models for hard tasks)
* [x] Fast, direct casual chat — short first-person answers, no meta-narration
* [x] Honest offline — says "I don't know" instead of hallucinating
* [x] Web-grounded research answers with source links
* [x] Background multitasking — talk while Lumin works
* [x] In-app model management — install any model by name, from inside the app
* [x] Live markdown context workspace (`lumin_context/`)
* [x] Basic skills system
* [x] 3D audio-reactive GLSL visualizer
* [x] Core voice pipeline (STT + Edge-TTS)
* [x] File, document, and terminal tools
* [x] Connector hub: real MCP client/server plus a plugin system for any service
* [x] Automated test suites (Python `pytest` + Node) passing — run them for the current counts

**Still early / needs significant work**
* [ ] Reliable continuous duplex voice (echo cancellation, barge-in, robust turn-taking)
* [ ] Clean cross-platform installation experience
* [ ] Stronger coding agent capabilities and multi-file editing
* [ ] Better error handling, recovery, and observability
* [ ] Performance and resource usage under sustained load
* [ ] Local multimodal speech-to-speech
* [ ] Native mobile / PWA companion

Near-term focus is improving reliability and install experience rather than adding many new features.

---

## 🤝 Contributing & Community

This is currently a solo experimental project. Feedback, bug reports, and focused pull requests are welcome — especially around:

* Installation and platform issues
* Voice pipeline robustness
* Code structure and maintainability
* Test coverage

1. Fork the repository.
2. Create your feature branch (`git checkout -b feature/amazing-feature`).
3. Commit your changes (`git commit -m 'feat: add amazing feature'`).
4. Push to the branch (`git push origin feature/amazing-feature`).
5. Open a Pull Request.

Please read [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) before submitting code. Open an issue before large changes so direction can be discussed.

---

## 📬 Contact

Questions, feedback, or issues about Lumin?  

**Email me:** [maxscriptsfeedback@gmail.com](https://mail.google.com/mail/?view=cm&fs=1&to=maxscriptsfeedback@gmail.com)


## 📄 License

This project is open-source software licensed under the [**MIT License**](LICENSE).

---

**Final note**  
Lumin is an exploration of local voice, agent, and visualization design. It is not a polished or production-ready system yet — expect rough edges. Feedback that improves reliability and clarity is more valuable right now than feature requests.
