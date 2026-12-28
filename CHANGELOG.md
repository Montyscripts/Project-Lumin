# Changelog

All notable changes to the **LUMIN AI Agent** project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.2.0] - 2026-12-27

### 🖥️ A simpler face: the Muse-style layout

- **Sidebar, one clean column, one pill message bar**: Lumin now opens
  to a slim sidebar with your chats, a single centered conversation
  column, and one pill-shaped message bar at the bottom (+ menu,
  message field, mic, send). Everything you used before is still
  here — the power tools (Console, Diagnostics, the model drawer)
  now live in the + and ⋯ menus instead of crowding the screen.

### 🔎 Search answers actually find things now

- **Lookups land on real results**: asking "What's the price of a
  flight to Tokyo?" used to match pages about the word "price" and
  answer from those. Lumin now checks that the results are actually
  about your question and retries with the key terms when they're
  not — so you get flight results, not a grocery store.

### 🧠 DeepSeek joins the Cloud Brain

- **One more brain to pick**: DeepSeek is now a Cloud Brain choice
  alongside Gemini, ChatGPT, and Claude. Same deal as the others:
  optional, off by default, bring your own API key. Local models
  and web search keep working without it.

### ✅ The deep-audit fix pass: honest all the way down

- **You always know which model answered**: if your chosen model
  isn't installed and Lumin falls back to another one, the answer
  now says so — no more silent swaps. Every answer shows which
  brain wrote it.
- **Offline Mode means it now**: the Advanced "Offline Mode" toggle
  actually keeps inference and tools on your machine, instead of
  only changing how the voice works.
- **The installer tells the truth**: if a requirement is missing
  (Python 3.11–3.13, Node.js, or Ollama), setup now says so on the
  finish screen instead of offering a launch that can't work, and
  the launcher walks you through what's missing.
- **Docs corrected**: Python support is 3.11–3.13 everywhere (the
  README previously claimed 3.14, which does not work), spoken
  replies stay local by default (the cloud voice fallback now
  ships off), the README documents the Cloud Brain, and there's a
  note about the Windows SmartScreen prompt.

## [1.1.4] - 2026-12-22

### 🎛️ Visualizer quality is yours — and the orb belongs to the voice while it speaks

- **Starts on Low, stays where you put it**: the visualizer now starts
  on the Low quality tier on every machine and only changes when you
  change it in Settings. The automatic quality switching is removed
  entirely — no more mid-session tier transitions, no blank-flash
  glitch, and no lag from the app switching quality behind your back.
  If an older install had "Auto" saved, it now loads as Low.
- **Hands off while it's talking**: while the assistant is speaking,
  the visualizer can't be dragged or zoomed — it stays fully
  voice-reactive and belongs to the voice until the speech ends, then
  control hands straight back to you.

## [1.1.3] - 2026-12-22

### 🗣️ Smooth while speaking: no more fighting the visualizer mid-sentence

- **No more 60×/second re-renders during speech**: the speech progress
  timer used to re-render the whole app on every animation frame for
  the entire time the assistant was talking. It now only updates when
  the displayed time has actually moved (a tenth of a second) — the
  progress readout looks identical, and the frames are freed up for
  the visualizer and your input.
- **The visualizer yields to your hand**: while you drag or scroll the
  orb, the voice-reactive layer damps out within a few frames so the
  drag never fights the audio animation for the frame budget — even
  mid-speech. Let go and voice-reactivity blends back in over ~300ms,
  resuming with no snap or jump. Speech detection always uses the raw
  audio; only the visual drive is scaled.
- **Quality changes no longer flash blank**: switching quality tiers
  (including Auto stepping down under load) used to present a blank or
  black frame while the graphics pipeline rebuilt. Tier transitions
  are now seamless — shader recompiles are forced before the buffer is
  touched, the buffer only resizes when its size really changes, and
  a frame with the new configuration is rendered before the switch
  completes.

## [1.1.2] - 2026-12-22

### 🌀 Visualizer smoothness: the 3D orb and audio response glide

- **Particles rest while they're off**: the particle layer is off by
  default, but its 3,000-particle simulation kept running every frame
  anyway. It now only simulates while visible — same formations when you
  turn it on, zero cost when you don't.
- **Allocation-free render loop**: the frame loop no longer creates
  throwaway vectors, colors, and objects every frame (it was generating
  over a million short-lived objects per second), so the garbage
  collector stops hitching the animation.
- **Dragging stays light**: moving the camera used to re-render the
  entire app on every pointer move. Camera updates are now coalesced to
  once per animation frame, so playing with the visualizer feels direct
  instead of laggy.
- **Frame-rate-independent motion and audio**: drag rotation, zoom,
  camera easing, and the audio envelope followers (bass/mid/treble
  response) now advance by elapsed time instead of per-frame steps —
  motion and the equalizer response feel the same at 60fps and at the
  lower adaptive quality tiers.
- **Faster adaptive-quality step-down**: the FPS sampling window shrank
  from ~2.5s to ~1s, so Auto quality reacts within about a second of
  sustained sag instead of several seconds later.
- **No rendering into the hidden stage**: when the visualizer is hidden
  (Agent mode), the loop now skips the full composer pass instead of
  drawing into a 0×0 stage every frame.

## [1.1.1] - 2026-12-22

### ⚡ Voice latency: conversations answer at speaking speed

- **Model stays loaded**: every Ollama generate/load request now carries
  `keep_alive` (default `-1` — resident indefinitely), and the backend warms
  the chat model up at startup, so the first message of a session and every
  message after a pause skip the cold model-load cost entirely. Override
  with the `LUMIN_OLLAMA_KEEP_ALIVE` environment variable (seconds, `0`, or
  a duration like `30m`).
- **Streaming speech**: local replies stream token-by-token and are spoken
  sentence-by-sentence as they are written — Lumin starts talking after
  the first sentence instead of after the full reply plus a whole-reply
  TTS synthesis. Voice rules are unchanged: the microphone stays closed
  for the whole answer, only the Skip button cuts an answer (and discards
  every queued sentence), and the mic reopens only after speech has fully
  stopped. Turns whose text a post-generation guard can still replace
  (creative writing / persona stories, media answers) speak from the
  finished, guard-approved text — still sentence-by-sentence.
- **Context cap**: local chat requests now use `num_ctx` 4096 by default
  (smaller KV cache, faster prefill on consumer GPUs) unless a larger
  context is explicitly configured per call or via `LUMIN_NUM_CTX`.

## [1.0.0] - 2026-07-24

### 🚀 Production Release Candidate

#### Core AI Orchestrator & Local Routing (`core/agent.py`)
- **Dynamic Hybrid LLM Router**: Automatically routes queries to local Ollama models based on task domain:
  - Coding & Technical: `qwen2.5-coder:7b`, `codegemma:7b`
  - Vision & Image Reasoning: `minicpm-v:8b`, `qwen2.5vl:7b`, `llava:7b`
  - Document Analysis: `phi4-mini`, `qwen2.5:7b`
  - Writing & General: `gemma3:4b`, `llama3.2:3b`
- **Large File Structural Mapping**: Extracts class signatures, function definitions, imports, and code previews for files >12KB in under 20 seconds.
- **Multimodal Document Intelligence**: Native magic-header detection and extraction for PDF, DOCX, XLSX, PPTX, ZIP, and binary files.
- **Text Editor Scratchpad Trigger**: `fileinput` / `paste` / `longinput` commands open system native text editor for structured 8-section analysis.

#### 🎨 3D Web UI & Voice Experience (`src/`)
- **Real-Time GLSL Shaders**: Audio-reactive 3D sphere and animated background shaders built with Three.js and Lit Web Components.
- **Continuous Voice Conversation Mode**: Double-tap microphone activation with continuous turn handling and automated speech feedback guards.
- **Microphone Lock Manager**: Automatically pauses voice listening during speech synthesis output to prevent audio feedback loops.

#### 🔊 Speech Synthesis & Memory Engine
- **Microsoft Edge Neural Speech**: High-fidelity TTS voices (`en-US-JennyNeural`, `en-AU-NatashaNeural`, etc.).
- **LRU Audio Caching**: Hashes speech outputs to `tts_cache/` for instant playback of repeated phrases.
- **Semantic Memory Storage**: Multi-turn context tracking and long-term recall stored in `agent_memory.json`.

#### 🔌 Model Context Protocol (MCP) Dual-Role Engine (`tools/mcp_server.py`, `tools/mcp_client.py`)
- **Dual MCP Architecture**:
  - MCP Server mode exposes local desktop tools, file I/O, browser automation, and long-term memory to external hosts (Claude Desktop, Cursor, AI Studio).
  - MCP Client mode connects LUMIN to external tools (Runway Gen-3 video, ElevenLabs voice, Google Workspace, SQLite, GitHub).
- **JSON-RPC 2.0 Compliance**: Full handshake (`initialize`), tool discovery (`tools/list`), execution (`tools/call`), resource inspection (`resources/read`), and prompt template loading (`prompts/get`).
- **Resource Limits & Security**: 5 MB input payload cap, 2 MB output truncation, and path sandboxing.

#### 🛠️ Automated Setup & Developer Tools
- **One-Click Windows Installer**: Automated `install_windows.bat` with admin privilege elevation, dependency verification, and Ollama service bootstrapping.
- **Cross-Platform Launcher**: Shell scripts for Linux and macOS (`start_agent.sh`).
- **Production Multi-Stage Dockerfile**: Two-stage Docker build separating frontend node compilation from Python runtime with health checks.
- **Docker Compose**: Orchestrates `lumin-agent` and `ollama` with persistent volume management for models, memory, and audio cache.
