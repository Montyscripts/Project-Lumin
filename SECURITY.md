# Security Policy & Guidelines

## 🛡️ Overview

**LUMIN AI Agent** is built from the ground up as a **local-first** application. All AI model inference, document parsing, speech recognition, audio synthesis, and long-term memory storage execute locally on your machine or private infrastructure.

Security and user privacy are fundamental pillars of the LUMIN architecture.

---

## 🔒 Security Architecture & Defensive Controls

1. **Local-First Privacy Guarantee**:
   - Primary AI inference runs via local Ollama instances. Zero user prompts, audio recordings, or documents leave your local device unless you explicitly configure external MCP client endpoints.
2. **Path Sandboxing & Directory Isolation**:
   - `ToolRegistry` (`tools/registry.py`) and the MCP server (`tools/mcp_server.py`) enforce strict path resolution controls using canonical path checks (`os.path.realpath`).
   - When `unrestricted_mode: false` is configured in `agent_config.json`, file access is strictly bound to allowed workspace directories.
3. **Payload & Resource Controls**:
   - The MCP JSON-RPC server enforces a maximum input payload limit of **5 MB** per argument and truncates response payloads at **2 MB** to mitigate memory exhaustion or denial-of-service risks.
4. **Execution Safeguards**:
   - Destructive operations (such as raw shell execution or file deletion) can require explicit terminal confirmation or be toggled via `auto_approve_destructive` in configuration.

---

## 🚨 Reporting a Vulnerability

If you discover a security vulnerability within LUMIN AI Agent, please report it responsibly rather than opening a public issue on GitHub.

### How to Report:
- **Email**: Send vulnerability details to `security@project-lumin.ai` (or use GitHub Security Advisories).
- **Required Information**:
  - Clear description of the issue and potential security impact.
  - Step-by-step reproduction guide or proof-of-concept (PoC).
  - Affected components (`core/agent.py`, `tools/mcp_server.py`, `server.js`, etc.).
  - Recommended fix or mitigation if available.

### SLA & Response Schedule:
- **Acknowledgement**: Within 48 hours of receipt.
- **Status Updates**: Every 3–5 business days until patch verification.
- **Public Disclosure**: Following patch validation and release in a v1.x update.

---

## 🔑 Local API Authentication

`server.js` binds **loopback only (`127.0.0.1`)** — only processes on the same machine can reach the API. There is no bind-all option and no remote access: remote access was removed Dec 16, 2026.

- **Local token**: on first start the server generates a random 64-hex-character token and stores it in `.lumin_token` (file mode `0600`, git-ignored). The token is never logged.
- **When it is required**: every non-loopback request to `/api/*` and the `/api/terminal` WebSocket upgrade must present the token, as `Authorization: Bearer <token>`, an `X-Lumin-Token` header, or a `?token=` query parameter (the query form exists because browsers cannot set headers on a WebSocket upgrade or a `sendBeacon` call). Loopback requests from the same machine are exempt — the web UI is served by this server on the same machine, so the loopback interface is the trust boundary.
- **Getting the token**: read `.lumin_token` in the project folder.
- **Config safety**: `POST /api/config` accepts only an allowlist of safe keys (`tts_voice`, `tts_enabled`, `tts_engine`, `tts_allow_cloud_fallback`, `force_model`, `router_suggestions`, `ffmpeg_path`, `ffprobe_path`, `user_system_prompt`, `enable_mcp`, `cloud_brain`). Safety-critical keys (`unrestricted_mode`, `auto_approve`, `auto_approve_destructive`, `bypass_denylist`) are rejected with HTTP 403 and can only be changed by editing `agent_config.json` directly.
- **MCP & connector endpoints**: `POST /api/mcp` (the MCP server bridge) and `POST /api/connectors/call` sit under `/api/*`, so they follow the same rule — loopback is exempt, any non-loopback caller must present the token. Connecting more things to Lumin never means exposing it without authentication.
- **Payload limits**: JSON bodies are capped at 10 MB; single file uploads at 100 MB.

---

## ⚙️ Hardening Guidelines for Deployments

1. **Set `unrestricted_mode: false`** when hosting LUMIN in multi-user environments or untrusted host contexts.
2. **Environment Variables**: Store optional external API keys or credentials in `.env` files rather than hardcoding in JSON configurations.
3. **Localhost Binding**: The web and WebSocket servers bind `127.0.0.1` only. There is no bind-all option and no remote access. Keep `.lumin_token` private.
4. **Ollama Port**: Ollama's API (port 11434) has no authentication of its own, so it stays localhost-only — the Docker Compose file binds it to `127.0.0.1`, and it should never be published to a LAN or the internet.

---

Thank you for helping keep LUMIN AI Agent secure and privacy-focused!
