#!/usr/bin/env python3
"""Cloud Brain connector — a frontier cloud LLM for the hard questions.

Lumin is local/offline by design, but when the user is online the hard
questions (deep conversation, research, complex reasoning) can go to a
powerful cloud model instead of the local 8B — it can actually teach,
not just give okay answers. Four providers are wired (Dec 16, 2026;
DeepSeek added Dec 27, 2026):
Google Gemini (the default, because its free tier costs nothing: a
free API key from Google AI Studio, no credit card, no payment),
OpenAI (ChatGPT), Anthropic (Claude) and DeepSeek. DeepSeek's API is
OpenAI-compatible, so it rides the OpenAI request/response plumbing
with its own base URL — see ``build_deepseek_request``. Each provider has its own
API key (``agent_config.json`` -> ``"mcp_api_keys"`` -> the
provider's slot) and its own model, both set in Settings → Cloud
Brain, and the top-left model selector can lock the chat to one
provider. The default provider for unlocked deep questions is
configurable (``agent_config.json`` -> ``"cloud_brain"`` ->
``"provider"``).

There is no public Muse API, so the cloud brain is a frontier model
via API, not Muse.

Verified Gemini API shape (Dec 16, 2026, Google's Gemini API docs):
- POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent
- header ``x-goog-api-key: <key>`` (header form, not ``?key=``, so the
  key never lands in a URL or a log)
- header ``Content-Type: application/json``
- body: ``{"contents": [{"role": "user", "parts": [{"text": ...}]}],
  "systemInstruction": {"parts": [{"text": ...}]},
  "generationConfig": {"temperature": ..., "maxOutputTokens": ...}}``
- reply text lives at ``candidates[0].content.parts[].text``; errors
  come back as ``{"error": {"code": N, "message": "...", "status": "..."}}``.

Verified OpenAI API shape (Dec 16, 2026, live dummy-key probe):
- POST https://api.openai.com/v1/chat/completions
- header ``Authorization: Bearer <key>``
- legacy models (GPT-4 era): body ``{"model": ..., "messages":
  [{"role": "system", ...}, {"role": "user", ...}], "temperature":
  ..., "max_tokens": ...}``
- reasoning-era models (GPT-5 / GPT-6 / o-series): the same messages,
  but ``max_completion_tokens`` instead of ``max_tokens``, NO
  ``temperature`` (OpenAI's GPT-6.2 migration guide: "When migrating
  Chat Completions requests, omit temperature, top_p, logprobs") and
  ``reasoning_effort`` (the guide's starting point is "medium"; the
  API rejects "none"). ``build_openai_request`` picks the shape from
  the model id — see ``_openai_reasoning_era``.
- reply text at ``choices[0].message.content``; a bad key returns
  HTTP 401 ``{"error": {"message": "Incorrect API key provided: ...",
  "code": "invalid_api_key"}}`` — that exact reply came back from
  api.openai.com for a dummy key, proving the shape reaches OpenAI.

Default-model staleness check (Dec 16, 2026, against the providers'
official docs — a shipped default dies silently when a provider
retires it, and the user just gets a 404):
- OpenAI: ``gpt-5`` was SHUT DOWN on Dec 11, 2026 (OpenAI's
  deprecations page); the named replacement is the GPT-6.2 family.
  Default is ``gpt-6.2-sol`` — the like-for-like successor at the
  same tier/price as gpt-5 (the GPT-6.2 guide: "Set model to
  gpt-6.2-astra or gpt-6.2-sol"; Astra is the premium step-up).
- Anthropic: ``claude-sonnet-4-5`` (Sonnet 4.5) was RETIRED on
  Nov 30, 2026 (Anthropic's model deprecations); the current Sonnet
  in Anthropic's models overview is ``claude-sonnet-5-5``, which is
  the default here. The user cannot live-test Claude (paid key), so
  this default has to be right blind — it is the ID Anthropic's own
  docs list as current, with no retirement announced.

Verified Anthropic API shape (Dec 16, 2026, live dummy-key probe):
- POST https://api.anthropic.com/v1/messages
- headers ``x-api-key: <key>`` and ``anthropic-version: 2023-06-01``
- body: ``{"model": ..., "max_tokens": ..., "system": ...,
  "messages": [{"role": "user", "content": ...}]}``
- reply text in the ``content`` blocks (``{"type": "text", "text":
  ...}``); a bad key returns HTTP 401 ``{"type": "error", "error":
  {"type": "authentication_error", "message": "invalid x-api-key"}}``
  — that exact reply came back from api.anthropic.com for a dummy key.

Default model: ``gemini-3.8-flash``. Google deprecated the 2.5 models
(``gemini-2.5-flash`` / ``gemini-2.5-pro``) effective Dec 1, 2026 and
names 3.8 Flash as the model for new projects — do NOT "fix" this back
to a 2.x name. The free tier is rate-limited (a few requests per
minute, a daily cap); the exact numbers show per project in AI Studio
and are not guaranteed, so this connector never states a fixed quota.

Lesson from the weather 400 bug (Dec 16, 2026): mocks can hide real
API errors. ``build_gemini_request`` / ``build_openai_request`` /
``build_anthropic_request`` are pure functions returning the exact
(url, headers, body) the connector sends, and the tests assert those
shapes against the documented APIs — not just that a mock returns
something.
"""

import json
import os
import re
import socket
import ssl
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple

from connectors.base import BaseConnector

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"

# Google's named model for new projects (Dec 1, 2026 deprecation of the
# 2.5 models). Do not "fix" this back to a 2.x name.
DEFAULT_MODEL = "gemini-3.8-flash"

# Providers the config accepts — all four are wired (DeepSeek added
# Dec 27, 2026; its API is OpenAI-compatible).
KNOWN_PROVIDERS = ("gemini", "openai", "anthropic", "deepseek")

OPENAI_API_URL = "https://api.openai.com/v1/chat/completions"
DEEPSEEK_API_URL = "https://api.deepseek.com/v1/chat/completions"
ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_OPENAI_MODEL = "gpt-6.2-sol"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"
DEFAULT_DEEPSEEK_MODEL = "deepseek-chat"

# Per-provider wiring: display label, org name (for error text), where
# its API key lives (agent_config.json -> "mcp_api_keys" slot + env
# vars), its default model, its API host (named in network errors) and
# where the user gets a key. Gemini's slot stays "cloud_brain" — that
# is where existing users' keys already live.
PROVIDERS = {
    "gemini": {
        "label": "Gemini",
        "org": "Google",
        "key_slot": "cloud_brain",
        "env": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
        "default_model": DEFAULT_MODEL,
        "host": "generativelanguage.googleapis.com",
        "key_hint": (
            "Get a free key at Google AI Studio "
            "(https://aistudio.google.com/apikey) — no credit card, "
            "no payment."
        ),
    },
    "openai": {
        "label": "ChatGPT",
        "org": "OpenAI",
        "key_slot": "cloud_openai",
        "env": ["OPENAI_API_KEY"],
        "default_model": DEFAULT_OPENAI_MODEL,
        "host": "api.openai.com",
        "key_hint": (
            "Get a key at OpenAI (https://platform.openai.com/api-keys)."
        ),
    },
    "anthropic": {
        "label": "Claude",
        "org": "Anthropic",
        "key_slot": "cloud_anthropic",
        "env": ["ANTHROPIC_API_KEY"],
        "default_model": DEFAULT_ANTHROPIC_MODEL,
        "host": "api.anthropic.com",
        "key_hint": (
            "Get a key at Anthropic "
            "(https://console.anthropic.com/settings/keys)."
        ),
    },
    "deepseek": {
        "label": "DeepSeek",
        "org": "DeepSeek",
        "key_slot": "cloud_deepseek",
        "env": ["DEEPSEEK_API_KEY"],
        "default_model": DEFAULT_DEEPSEEK_MODEL,
        "host": "api.deepseek.com",
        "key_hint": (
            "Get a key at DeepSeek "
            "(https://platform.deepseek.com/api_keys)."
        ),
    },
}


def provider_meta(provider: str) -> Dict[str, Any]:
    """Wiring for a provider name; unknown names fall back to Gemini."""
    return PROVIDERS.get(provider or "gemini", PROVIDERS["gemini"])

# Model names go straight into the request path, so only plain model
# ids are accepted — anything else is rejected with a clear error
# instead of producing a confusing 404 from Google.
_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

DEFAULT_MAX_OUTPUT_TOKENS = 2048
DEFAULT_TEMPERATURE = 0.7
REQUEST_TIMEOUT_SECONDS = 60


def build_gemini_request(
    model: str,
    api_key: str,
    prompt: str,
    system_instruction: str = "",
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    temperature: float = DEFAULT_TEMPERATURE,
) -> Tuple[str, Dict[str, str], bytes]:
    """Build the exact HTTP request the Gemini API expects.

    Returns ``(url, headers, body_bytes)``. Pure function — no network
    — so tests can assert the request shape against the documented API.
    """
    url = f"{GEMINI_API_BASE}/models/{model}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
        # Same User-Agent as the weather connector: urllib's default
        # "Python-urllib/3.x" is the one request in the app that carried
        # it, and on Dec 16, 2026 the Gemini call failed on the user's
        # Windows machine while Bing (Mozilla/5.0) and Open-Meteo
        # (LUMIN-Connector/1.0) worked in the same session — a
        # middlebox or AV web shield that filters script user-agents
        # would break exactly this call and nothing else. A named agent
        # removes that variable.
        "User-Agent": "LUMIN-Connector/1.0",
    }
    body: Dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
        },
    }
    if system_instruction and system_instruction.strip():
        body["systemInstruction"] = {"parts": [{"text": system_instruction}]}
    return url, headers, json.dumps(body).encode("utf-8")


def parse_gemini_response(data: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """Extract the reply text from a generateContent response.

    Real shape: ``{"candidates": [{"content": {"parts": [{"text": ...}]}}]}``.
    Returns ``(text, None)`` on success or ``(None, error)`` — never raises.
    """
    if not isinstance(data, dict):
        return None, "Gemini returned a response I couldn't read. Try again in a bit."
    candidates = data.get("candidates") or []
    if not candidates:
        feedback = data.get("promptFeedback") or {}
        reason = feedback.get("blockReason")
        if reason:
            return None, (
                f"Gemini refused the prompt ({reason}). "
                "Try rephrasing it."
            )
        return None, "Gemini returned no answer. Try again in a bit."
    first = candidates[0] if isinstance(candidates[0], dict) else {}
    parts = (first.get("content") or {}).get("parts") or []
    text = "".join(
        p.get("text", "") for p in parts if isinstance(p, dict)
    ).strip()
    if not text:
        finish = first.get("finishReason")
        if finish and finish != "STOP":
            return None, f"Gemini stopped without an answer ({finish}). Try again in a bit."
        return None, "Gemini returned an empty answer. Try again in a bit."
    return text, None


def _openai_reasoning_era(model: str) -> bool:
    """True for OpenAI's reasoning-era model ids (GPT-5, GPT-6 and the
    o-series). Those models reject the legacy Chat Completions shape:
    per OpenAI's GPT-6.2 migration guide, requests must omit
    ``temperature``/``top_p``/``logprobs`` and cap output with
    ``max_completion_tokens`` (``max_tokens`` is unsupported). GPT-4
    era and older ids keep the legacy shape they were built for."""
    m = (model or "").strip().lower()
    if m.startswith(("o1", "o3", "o4")):
        return True
    if m.startswith("gpt-"):
        ver = m[4:].split("-")[0].split(".")[0]
        return ver.isdigit() and int(ver) >= 5
    return False


def build_openai_request(
    model: str,
    api_key: str,
    prompt: str,
    system_instruction: str = "",
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    temperature: float = DEFAULT_TEMPERATURE,
    api_url: str = OPENAI_API_URL,
) -> Tuple[str, Dict[str, str], bytes]:
    """Build the exact HTTP request the OpenAI chat completions API
    expects. Returns ``(url, headers, body_bytes)`` — pure, no network.

    ``api_url`` is the one seam the OpenAI-compatible providers
    (DeepSeek) differ on: same body shape, different base URL.
    """
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        # Same named User-Agent as every other connector call (see the
        # Gemini builder for why urllib's default is never sent).
        "User-Agent": "LUMIN-Connector/1.0",
    }
    messages = []
    if system_instruction and system_instruction.strip():
        messages.append({"role": "system", "content": system_instruction})
    messages.append({"role": "user", "content": prompt})
    body: Dict[str, Any] = {"model": model, "messages": messages}
    if _openai_reasoning_era(model):
        # Reasoning-era shape (GPT-5/GPT-6/o-series), per OpenAI's
        # GPT-6.2 migration guide: no temperature/top_p, the output
        # cap is max_completion_tokens, and reasoning_effort starts
        # at "medium" (the API rejects "none").
        body["max_completion_tokens"] = max_output_tokens
        body["reasoning_effort"] = "medium"
    else:
        body["temperature"] = temperature
        body["max_tokens"] = max_output_tokens
    return api_url, headers, json.dumps(body).encode("utf-8")


def build_deepseek_request(
    model: str,
    api_key: str,
    prompt: str,
    system_instruction: str = "",
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    temperature: float = DEFAULT_TEMPERATURE,
) -> Tuple[str, Dict[str, str], bytes]:
    """Build the exact HTTP request the DeepSeek chat API expects.

    DeepSeek's API is OpenAI-compatible (same messages body, same
    ``choices[0].message.content`` reply), so this is the OpenAI
    builder pointed at DeepSeek's base URL. ``deepseek-chat`` is not
    a reasoning-era id, so it takes the legacy body shape
    (``temperature`` + ``max_tokens``) its API expects.
    """
    return build_openai_request(
        model, api_key, prompt, system_instruction,
        max_output_tokens, temperature, api_url=DEEPSEEK_API_URL,
    )


def parse_openai_response(
    data: Dict[str, Any],
    label: str = "ChatGPT",
) -> Tuple[Optional[str], Optional[str]]:
    """Extract the reply text from a chat completions response.

    Real shape: ``{"choices": [{"message": {"content": ...}}]}``.
    Returns ``(text, None)`` or ``(None, error)`` — never raises.
    Shared by every OpenAI-compatible provider; ``label`` names the
    provider in error text so a DeepSeek failure never calls itself
    ChatGPT (Dec 27, 2026 audit M4).
    """
    if not isinstance(data, dict):
        return None, f"{label} returned a response I couldn't read. Try again in a bit."
    choices = data.get("choices") or []
    if not choices:
        return None, f"{label} returned no answer. Try again in a bit."
    first = choices[0] if isinstance(choices[0], dict) else {}
    text = str(((first.get("message") or {}).get("content") or "")).strip()
    if not text:
        finish = first.get("finish_reason")
        if finish and finish != "stop":
            return None, f"{label} stopped without an answer ({finish}). Try again in a bit."
        return None, f"{label} returned an empty answer. Try again in a bit."
    return text, None


def build_anthropic_request(
    model: str,
    api_key: str,
    prompt: str,
    system_instruction: str = "",
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    temperature: float = DEFAULT_TEMPERATURE,
) -> Tuple[str, Dict[str, str], bytes]:
    """Build the exact HTTP request the Anthropic messages API
    expects. Returns ``(url, headers, body_bytes)`` — pure, no network.
    ``max_tokens`` is required by the Anthropic API, and the system
    prompt is a top-level field, not a message.
    """
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": ANTHROPIC_VERSION,
        "User-Agent": "LUMIN-Connector/1.0",
    }
    body: Dict[str, Any] = {
        "model": model,
        "max_tokens": max_output_tokens,
        "temperature": temperature,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system_instruction and system_instruction.strip():
        body["system"] = system_instruction
    return ANTHROPIC_API_URL, headers, json.dumps(body).encode("utf-8")


def parse_anthropic_response(data: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """Extract the reply text from a messages API response.

    Real shape: ``{"content": [{"type": "text", "text": ...}, ...]}``.
    Returns ``(text, None)`` or ``(None, error)`` — never raises.
    """
    if not isinstance(data, dict):
        return None, "Claude returned a response I couldn't read. Try again in a bit."
    blocks = data.get("content") or []
    text = "".join(
        str(b.get("text", "")) for b in blocks
        if isinstance(b, dict) and b.get("type") == "text"
    ).strip()
    if not text:
        stop = data.get("stop_reason")
        if stop and stop != "end_turn":
            return None, f"Claude stopped without an answer ({stop}). Try again in a bit."
        return None, "Claude returned an empty answer. Try again in a bit."
    return text, None


def _provider_error_message(provider: str, err: urllib.error.HTTPError) -> str:
    """Pull the human message out of a provider error body. All four
    providers return ``{"error": {"message": ...}}`` (Anthropic nests
    it the same way under its ``error`` object), so one parser serves
    all of them.

    Status codes are mapped TRUTHFULLY (Dec 27, 2026 deep audit —
    DeepSeek's 402 insufficient-balance used to be answered with
    "check your key", and every 403 was labelled a key problem):
    - 402 → out of balance/credit: add funds. It is never a key issue.
    - 401 → the key itself is not valid (the exact words the agent's
      fallback note listens for).
    - 403 → forbidden: the key authenticated but lacks permission
      (model access, API not enabled, region/org restriction) — a
      different fix from a bad key, so it is never labelled one.
    - 429 → rate limit.
    Falls back to the same status mapping when the body is another
    shape, so an unparseable 402 still names the balance."""
    meta = provider_meta(provider)
    label, org = meta["label"], meta["org"]
    msg = ""
    try:
        raw = err.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        msg = ((data.get("error") or {}).get("message") or "").strip()
    except Exception:
        msg = ""
    detail = f": {msg}" if msg else ""
    if err.code == 402:
        return (
            f"{label} is out of balance/credit (HTTP 402{detail}). "
            f"Add funds to your {org} account or check its billing, "
            "then ask again. Your local model still works meanwhile."
        )
    if err.code == 401:
        return (
            f"{label} API key not valid{detail} (HTTP 401). "
            "Paste a fresh key in Settings → Cloud Brain."
        )
    if err.code == 403:
        return (
            f"{label} refused the request as forbidden (HTTP 403{detail}). "
            "The key was accepted but doesn't have permission for this — "
            "usually the model isn't enabled for the account, the API "
            f"isn't turned on, or {org} restricts it. Check the "
            f"{org} console for this key's access; a new key only helps "
            "if the old one was revoked."
        )
    if err.code == 429:
        extra = (
            " The free tier only allows a few requests per minute —"
            if provider == "gemini"
            else ""
        )
        return (
            f"{label} rate limit hit ({msg}).{extra} Wait a bit "
            "and ask again. Your local model still works meanwhile."
        )
    if msg:
        return f"{label} API error: {msg} (HTTP {err.code})."
    return f"{label} API error: HTTP {err.code}."


def _gemini_error_message(err: urllib.error.HTTPError) -> str:
    """Gemini-flavoured wrapper kept for the original call sites/tests."""
    return _provider_error_message("gemini", err)


class _UnreadableResponseError(Exception):
    """A provider (or something between us and it) answered with a
    reply that isn't valid JSON. Raised by _post so a garbled reply is
    never mistaken for a network failure — it needs a different fix."""


def _classify_network_error(exc: BaseException, provider: str = "gemini") -> str:
    """Turn a urllib/socket failure into a plain message naming the
    cause and what to do about it.

    The note the user saw on Dec 16, 2026 — "I couldn't reach Gemini.
    Check your internet connection" — hid the real cause: the
    connector wrapped every failure into one generic "Could not
    reach". Bing and Open-Meteo worked on the same machine in the
    same session, so the failure was specific to the provider's API
    host — DNS, a refused or reset connection, a certificate
    problem, a timeout, or a proxy — and each needs a different fix.
    The API key never appears here: it travels in a header, never in
    a URL or an exception.
    """
    meta = provider_meta(provider)
    label, org, host = meta["label"], meta["org"], meta["host"]
    # urlopen wraps transport errors in URLError; the real cause is
    # in .reason (or the exception itself when raised directly).
    cause = getattr(exc, "reason", exc)
    text = f"{cause}".strip()
    low = text.lower()
    detail = text if len(text) <= 120 else text[:117] + "…"

    # DNS: the machine couldn't turn the provider's address into an IP.
    if (
        isinstance(cause, socket.gaierror)
        or "getaddrinfo" in low
        or "name resolution" in low
        or "name or service not known" in low
        or "11001" in low
    ):
        return (
            f"Could not reach {label}: DNS lookup failed for "
            f"{host} "
            f"({detail}). Your computer couldn't find {org}'s address — "
            "check your DNS settings, or try another network, and ask again."
        )
    # Refused: something actively said no (firewall / AV web shield).
    if (
        isinstance(cause, ConnectionRefusedError)
        or "connection refused" in low
        or "10061" in low
    ):
        return (
            f"Could not reach {label}: the connection was refused "
            f"({detail}). Something on your computer or network is blocking "
            f"{org}'s API — check your firewall or antivirus web shield, "
            "and ask again."
        )
    # Reset: the connection was dropped mid-flight.
    if (
        isinstance(cause, ConnectionResetError)
        or "connection reset" in low
        or "10054" in low
    ):
        return (
            f"Could not reach {label}: the connection was reset "
            f"({detail}). Your network dropped the connection to {org} — "
            "check your connection and ask again."
        )
    # No route: the network can't reach the provider's servers at all.
    if "no route to" in low or "host unreachable" in low or "10065" in low:
        return (
            f"Could not reach {label}: no route to {org}'s servers "
            f"({detail}). Your network can't reach {org} at all right "
            "now — check your connection and ask again."
        )
    # Timeout (socket.timeout is an OSError subclass; TimeoutError too).
    if isinstance(cause, (socket.timeout, TimeoutError)) or "timed out" in low:
        return (
            f"Could not reach {label}: the request timed out after "
            f"{REQUEST_TIMEOUT_SECONDS} seconds. {org} was too slow to "
            "answer — check your connection and ask again."
        )
    # SSL / certificate: the handshake failed, or the provider's
    # identity couldn't be verified.
    if isinstance(cause, ssl.SSLError) or "certificate" in low or "ssl" in low:
        return (
            f"Could not reach {label}: {org}'s security certificate could "
            f"not be verified ({detail}). Check for antivirus TLS "
            "interception or an out-of-date system certificate store, "
            "and ask again."
        )
    # Proxy: urllib routes through a configured proxy that failed.
    if "proxy" in low:
        return (
            f"Could not reach {label}: a proxy blocked the connection "
            f"({detail}). Check your proxy settings — or turn the proxy "
            "off for local apps — and ask again."
        )
    # Unclassified failure: the user still gets one plain sentence —
    # the exception class and raw OS detail are never shown (they are
    # debugging material, and a raw error in the chat reads as a bug).
    import logging

    logging.getLogger(__name__).warning(
        "cloud brain network error (%s): %s: %s",
        provider, type(exc).__name__, detail,
    )
    return (
        f"Could not reach the {label} API. Check your connection "
        "and ask again."
    )


class CloudBrainConnector(BaseConnector):
    name = "cloud_brain"
    label = "Cloud Brain"
    category = "AI"
    description = (
        "A frontier cloud LLM for the hard questions — deep "
        "conversation, research, complex reasoning — when Lumin is "
        "online. Providers: Google Gemini (free tier), OpenAI "
        "(ChatGPT), Anthropic (Claude) and DeepSeek, each with its "
        "own key and model. The local model handles everything offline."
    )
    api_key_env = ["GEMINI_API_KEY", "GOOGLE_API_KEY"]
    config_key = "cloud_brain"
    tools = [
        {
            "name": "chat",
            "description": "Ask the cloud brain one question and get a frontier-model answer. Needs an API key for the chosen provider (Gemini is free from Google AI Studio) and an internet connection.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "description": "The question or prompt for the cloud brain."},
                    "system_instruction": {"type": "string", "description": "Optional system instruction (persona, rules) for this turn."},
                    "provider": {"type": "string", "description": "Optional provider override: gemini, openai, anthropic or deepseek. Defaults to the configured provider."},
                    "model": {"type": "string", "description": "Optional model override for the chosen provider."},
                    "max_output_tokens": {"type": "integer", "description": "Max reply length in tokens.", "default": 2048},
                    "temperature": {"type": "number", "description": "Creativity 0-1 (0.7 default).", "default": 0.7},
                },
                "required": ["prompt"],
            },
        },
        {
            "name": "status",
            "description": "Report the cloud brain setup: enabled, the default provider/model, and per provider whether an API key is saved. No network call.",
            "inputSchema": {"type": "object", "properties": {}},
        },
    ]

    # -- config -----------------------------------------------------------
    def _cloud_config(self) -> Dict[str, Any]:
        """Provider/models/enabled from agent_config.json -> "cloud_brain".

        Defaults: enabled False (the user turns it on deliberately),
        provider "gemini", and each provider at its default model. The
        legacy flat ``"model"`` key still works — it names the model
        for the configured provider (existing configs only ever had
        Gemini there); the newer ``"models"`` dict sets each
        provider's model individually.
        """
        models = {name: meta["default_model"] for name, meta in PROVIDERS.items()}
        cfg: Dict[str, Any] = {
            "enabled": False,
            "provider": "gemini",
            "models": dict(models),
            "model": models["gemini"],
        }
        path = os.path.join(self.base_dir, "agent_config.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = (json.load(f) or {}).get("cloud_brain") or {}
            if isinstance(raw, dict):
                provider = str(raw.get("provider") or "gemini").lower()
                if provider in KNOWN_PROVIDERS:
                    cfg["provider"] = provider
                legacy_model = str(raw.get("model") or "").strip()
                if legacy_model:
                    models[cfg["provider"]] = legacy_model
                raw_models = raw.get("models")
                if isinstance(raw_models, dict):
                    for name in KNOWN_PROVIDERS:
                        val = str(raw_models.get(name) or "").strip()
                        if val:
                            models[name] = val
                cfg["enabled"] = bool(raw.get("enabled", False))
        except Exception:
            pass
        cfg["models"] = models
        cfg["model"] = models[cfg["provider"]]
        return cfg

    # -- keys ---------------------------------------------------------------
    def get_provider_key(self, provider: str) -> Optional[str]:
        """The API key saved for one provider (its own slot + env vars)."""
        from connectors.credentials import get_credential

        meta = provider_meta(provider)
        return get_credential(meta["key_slot"], meta["env"], self.base_dir)

    def provider_configured(self, provider: str) -> bool:
        """True when that provider has an API key saved."""
        return self.get_provider_key(provider) is not None

    def is_configured(self) -> bool:
        """True when the DEFAULT provider has a key (registry compat)."""
        return self.provider_configured(self._cloud_config()["provider"])

    def _post(self, url: str, headers: Dict[str, str], body: bytes,
              provider: str = "gemini") -> Dict[str, Any]:
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            raw = resp.read().decode("utf-8")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            # A middlebox (filter, captive portal, AV web shield) can
            # answer with an HTML block page and HTTP 200 — the network
            # worked, the reply is unreadable. Never report that as a
            # network failure: it needs a different fix.
            label = provider_meta(provider)["label"]
            raise _UnreadableResponseError(
                f"{label} answered with a reply that isn't valid JSON — "
                "something on your network may be intercepting the "
                "connection (a filter, captive portal or antivirus web "
                "shield). Check that and ask again."
            )

    # -- tools ------------------------------------------------------------
    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name == "status":
            cfg = self._cloud_config()
            providers = {
                name: {
                    "configured": self.provider_configured(name),
                    "model": cfg["models"][name],
                }
                for name in KNOWN_PROVIDERS
            }
            configured = providers[cfg["provider"]]["configured"]
            state = "enabled" if cfg["enabled"] else "off"
            key_state = "API key saved" if configured else "no API key saved"
            return {
                "success": True,
                "server": self.label,
                "tool": tool_name,
                "message": (
                    f"Cloud Brain: {state}, provider {cfg['provider']}, "
                    f"model {cfg['model']}, {key_state}."
                ),
                "data": {
                    "enabled": cfg["enabled"],
                    "provider": cfg["provider"],
                    "model": cfg["model"],
                    "models": cfg["models"],
                    "configured": configured,
                    "providers": providers,
                },
            }

        if tool_name != "chat":
            return {"error": True, "message": f"Unknown cloud brain tool '{tool_name}'."}

        cfg = self._cloud_config()
        if not cfg["enabled"]:
            return {
                "error": True,
                "message": (
                    "The Cloud Brain is off. Turn it on in Settings → "
                    "Cloud Brain (and save an API key for the provider "
                    "you want there) and I'll use it for the hard "
                    "questions when you're online."
                ),
            }

        provider = str(arguments.get("provider") or cfg["provider"]).lower()
        if provider not in KNOWN_PROVIDERS:
            provider = cfg["provider"]
        meta = provider_meta(provider)
        label = meta["label"]

        model = str(arguments.get("model") or "").strip() or cfg["models"][provider]
        if not _MODEL_NAME_RE.match(model or ""):
            return {
                "error": True,
                "message": f"Cloud Brain model name '{model}' doesn't look like a real {label} model id.",
            }

        api_key = self.get_provider_key(provider)
        if not api_key:
            return {
                "error": True,
                "need_key": True,
                "server": self.label,
                "message": (
                    f"No {label} API key is saved yet. Paste your {label} "
                    "key in Settings → Cloud Brain and I'll use "
                    f"{label} right away. {meta['key_hint']}"
                ),
            }

        prompt = str(arguments.get("prompt") or "").strip()
        if not prompt:
            return {"error": True, "message": "The cloud brain needs a question to answer."}
        system_instruction = str(arguments.get("system_instruction") or "")
        try:
            max_tokens = int(arguments.get("max_output_tokens") or DEFAULT_MAX_OUTPUT_TOKENS)
            max_tokens = max(1, min(8192, max_tokens))
        except (TypeError, ValueError):
            max_tokens = DEFAULT_MAX_OUTPUT_TOKENS
        try:
            temperature = float(arguments.get("temperature") if arguments.get("temperature") is not None else DEFAULT_TEMPERATURE)
            temperature = max(0.0, min(1.0, temperature))
        except (TypeError, ValueError):
            temperature = DEFAULT_TEMPERATURE

        if provider == "openai":
            url, headers, body = build_openai_request(
                model, api_key, prompt, system_instruction, max_tokens, temperature
            )
            parser = parse_openai_response
        elif provider == "deepseek":
            url, headers, body = build_deepseek_request(
                model, api_key, prompt, system_instruction, max_tokens, temperature
            )
            parser = lambda data: parse_openai_response(data, label="DeepSeek")
        elif provider == "anthropic":
            url, headers, body = build_anthropic_request(
                model, api_key, prompt, system_instruction, max_tokens, temperature
            )
            parser = parse_anthropic_response
        else:
            url, headers, body = build_gemini_request(
                model, api_key, prompt, system_instruction, max_tokens, temperature
            )
            parser = parse_gemini_response
        try:
            data = self._post(url, headers, body, provider)
        except urllib.error.HTTPError as e:
            return {"error": True, "message": _provider_error_message(provider, e)}
        except _UnreadableResponseError as e:
            return {"error": True, "message": str(e)}
        except Exception as e:
            # Name the actual cause (DNS, refused, reset, timeout,
            # certificate, proxy) instead of one generic "could not
            # reach" — each needs a different fix.
            return {"error": True, "message": _classify_network_error(e, provider)}

        text, parse_error = parser(data)
        if parse_error:
            return {"error": True, "message": parse_error}
        return {
            "success": True,
            "server": self.label,
            "tool": tool_name,
            "message": text,
            "data": {"provider": provider, "model": model, "text": text},
        }
