"""Tests for the Dec 16, 2026 Cloud Brain connector.

Lumin is local/offline by design, but when the user is online the hard
questions (deep conversation, research, complex reasoning) can go to a
frontier cloud model (Google Gemini, free tier) instead of the local 8B
— it can actually teach, not just give okay answers. There is no public
Muse API, so the cloud brain is a frontier model via API, not Muse.

These tests pin the build:
* the request sent to Google matches the documented Gemini API shape
  exactly (endpoint, x-goog-api-key header, JSON body) — the weather
  400 bug (Dec 16, 2026) happened because mocks never validated the
  parameter names, so this test asserts the real request shape;
* a real-shaped Gemini response is parsed (candidates[0].content.
  parts[].text) and a real-shaped error body is reported cleanly;
* a missing key, a disabled brain, an unwired provider and a bad model
  name all fail honestly, with no network call and no raise;
* routing: deep/research/complex questions go to the cloud when online,
  casual chat and local-tool tasks stay local, and offline (or a failed
  cloud call) falls back to the local model with a plain note;
* cloud answers carry the label, so the user can tell which brain replied.

No real network is used anywhere in this file (urlopen is mocked), and
no test writes to the repo's real agent_config.json.
"""

import io
import json
import os
import shutil
import socket
import ssl
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from connectors.cloud_brain import (
    DEFAULT_ANTHROPIC_MODEL,
    DEFAULT_MODEL,
    DEFAULT_OPENAI_MODEL,
    CloudBrainConnector,
    build_anthropic_request,
    build_gemini_request,
    build_openai_request,
    parse_anthropic_response,
    parse_gemini_response,
    parse_openai_response,
)
from core.agent import Agent


# A payload shaped exactly like a real generateContent response.
REAL_GEMINI_RESPONSE = {
    "candidates": [{
        "content": {
            "parts": [{"text": "Free will is a real tension between determinism and choice."}],
            "role": "model",
        },
        "finishReason": "STOP",
        "index": 0,
    }],
    "usageMetadata": {
        "promptTokenCount": 12,
        "candidatesTokenCount": 8,
        "totalTokenCount": 20,
    },
    "modelVersion": "gemini-3.8-flash",
}

REAL_GEMINI_ERROR_BODY = {
    "error": {
        "code": 400,
        "message": "API key not valid. Please pass a valid API key.",
        "status": "INVALID_ARGUMENT",
    }
}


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


class _CapturingUrlopen:
    """urlopen fake that records the Request and returns a canned reply."""

    def __init__(self, payload):
        self.payload = payload
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        return _FakeResponse(self.payload)


def _http_error(url, code, body):
    return urllib.error.HTTPError(
        url, code, "error", {},
        io.BytesIO(json.dumps(body).encode("utf-8")),
    )


def _write_config(tmpdir, cloud_brain=None, keys=None):
    cfg = {}
    if cloud_brain is not None:
        cfg["cloud_brain"] = cloud_brain
    if keys is not None:
        cfg["mcp_api_keys"] = keys
    with open(os.path.join(tmpdir, "agent_config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    return tmpdir


def _enabled_config(tmpdir, model=DEFAULT_MODEL, provider="gemini"):
    return _write_config(
        tmpdir,
        cloud_brain={"enabled": True, "provider": provider, "model": model},
        keys={"cloud_brain": "test-key-123"},
    )


# --------------------------------------------------------------------------
# Request shape — the anti-400 test
# --------------------------------------------------------------------------
class TestGeminiRequestShape(unittest.TestCase):
    """The exact request must match the documented Gemini API.

    The weather 400 bug happened because the old mock never validated
    the parameter name (apparent_temperature_2m is not a real variable).
    This test captures the real request and asserts every part of it
    against the documented shape, so a wrong name/endpoint/header fails
    here instead of live.
    """

    def test_build_gemini_request_matches_documented_api(self):
        url, headers, body = build_gemini_request(
            "gemini-3.8-flash", "test-key-123",
            "What is free will?",
            system_instruction="You are LUMIN.",
        )
        self.assertEqual(
            url,
            "https://generativelanguage.googleapis.com/v1beta/models/"
            "gemini-3.8-flash:generateContent",
        )
        # The key goes in the header, never in the URL (no ?key=).
        self.assertNotIn("key=", url)
        self.assertNotIn("test-key-123", url)
        self.assertEqual(headers["x-goog-api-key"], "test-key-123")
        self.assertEqual(headers["Content-Type"], "application/json")
        # Named agent, not urllib's default "Python-urllib/3.x" (Dec 16,
        # 2026: the Gemini call failed on Windows while Bing and weather
        # — both with named agents — worked in the same session).
        self.assertEqual(headers["User-Agent"], "LUMIN-Connector/1.0")

        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["contents"][0]["parts"][0]["text"], "What is free will?")
        self.assertEqual(payload["contents"][0]["role"], "user")
        self.assertEqual(
            payload["systemInstruction"]["parts"][0]["text"], "You are LUMIN."
        )
        self.assertEqual(payload["generationConfig"]["temperature"], 0.7)
        self.assertEqual(payload["generationConfig"]["maxOutputTokens"], 2048)

    def test_request_without_system_instruction_omits_it(self):
        _url, _headers, body = build_gemini_request(
            "gemini-3.8-flash", "k", "Hello."
        )
        payload = json.loads(body.decode("utf-8"))
        self.assertNotIn("systemInstruction", payload)
        self.assertEqual(payload["contents"][0]["parts"][0]["text"], "Hello.")

    def test_chat_sends_the_documented_request(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _enabled_config(tmpdir)
            conn = CloudBrainConnector(tmpdir)
            capture = _CapturingUrlopen(REAL_GEMINI_RESPONSE)
            with patch.dict(os.environ, {}, clear=False):
                with patch("urllib.request.urlopen", capture):
                    res = conn.call_tool("chat", {"prompt": "What is free will?"})
            self.assertTrue(res.get("success"), res)
            self.assertEqual(len(capture.requests), 1)
            req = capture.requests[0]
            self.assertEqual(
                req.full_url,
                "https://generativelanguage.googleapis.com/v1beta/models/"
                "gemini-3.8-flash:generateContent",
            )
            headers = {k.lower(): v for k, v in req.header_items()}
            self.assertEqual(headers.get("x-goog-api-key"), "test-key-123")
            self.assertEqual(headers.get("content-type"), "application/json")
            payload = json.loads(req.data.decode("utf-8"))
            self.assertEqual(
                payload["contents"][0]["parts"][0]["text"],
                "What is free will?",
            )
            # The key must never appear in the URL.
            self.assertNotIn("test-key-123", req.full_url)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


# --------------------------------------------------------------------------
# Response parsing — real API shapes
# --------------------------------------------------------------------------
class TestGeminiResponseParsing(unittest.TestCase):
    def test_real_response_shape_extracts_text(self):
        text, err = parse_gemini_response(REAL_GEMINI_RESPONSE)
        self.assertIsNone(err)
        self.assertEqual(
            text, "Free will is a real tension between determinism and choice."
        )

    def test_blocked_prompt_reports_the_reason(self):
        text, err = parse_gemini_response({
            "candidates": [],
            "promptFeedback": {"blockReason": "SAFETY"},
        })
        self.assertIsNone(text)
        self.assertIn("SAFETY", err)

    def test_empty_candidates_is_a_clean_error(self):
        text, err = parse_gemini_response({"candidates": []})
        self.assertIsNone(text)
        self.assertTrue(err)

    def test_multi_part_text_is_joined(self):
        text, err = parse_gemini_response({
            "candidates": [{"content": {"parts": [
                {"text": "Hello "}, {"text": "world."},
            ]}}],
        })
        self.assertIsNone(err)
        self.assertEqual(text, "Hello world.")


class TestGeminiErrorBodies(unittest.TestCase):
    def test_real_400_error_body_reports_the_api_message(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _enabled_config(tmpdir)
            conn = CloudBrainConnector(tmpdir)
            err = _http_error(
                "https://generativelanguage.googleapis.com/v1beta/models/"
                "gemini-3.8-flash:generateContent",
                400, REAL_GEMINI_ERROR_BODY,
            )
            with patch("urllib.request.urlopen", side_effect=err):
                res = conn.call_tool("chat", {"prompt": "Hi."})
            self.assertTrue(res.get("error"))
            self.assertIn("API key not valid", res["message"])
            self.assertNotIn("traceback", res["message"].lower())
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_429_names_the_rate_limit(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _enabled_config(tmpdir)
            conn = CloudBrainConnector(tmpdir)
            err = _http_error(
                "https://generativelanguage.googleapis.com/v1beta/models/"
                "gemini-3.8-flash:generateContent",
                429,
                {"error": {"code": 429, "message": "Quota exceeded.", "status": "RESOURCE_EXHAUSTED"}},
            )
            with patch("urllib.request.urlopen", side_effect=err):
                res = conn.call_tool("chat", {"prompt": "Hi."})
            self.assertTrue(res.get("error"))
            self.assertIn("rate limit", res["message"].lower())
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_unreachable_api_is_a_clean_error(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _enabled_config(tmpdir)
            conn = CloudBrainConnector(tmpdir)
            with patch("urllib.request.urlopen",
                       side_effect=urllib.error.URLError("no route to host")):
                res = conn.call_tool("chat", {"prompt": "Hi."})
            self.assertTrue(res.get("error"))
            self.assertIn("Could not reach", res["message"])
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


# --------------------------------------------------------------------------
# Network error classification (Dec 16, 2026): the cloud brain reported
# "couldn't reach Gemini" while Bing and weather worked on the same
# machine — the failure was specific to Google's API host, and the old
# generic message hid whether it was DNS, refused, reset, timeout,
# certificate, proxy, or a garbled reply from a middlebox. Each failure
# must now name its own cause and fix, and the key must never appear.
# --------------------------------------------------------------------------
class TestGeminiNetworkErrors(unittest.TestCase):
    def _call_with_urlopen_failure(self, failure):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-net-")
        try:
            _enabled_config(tmpdir)
            conn = CloudBrainConnector(tmpdir)
            with patch("urllib.request.urlopen", side_effect=failure):
                return conn.call_tool("chat", {"prompt": "Hi."})
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_dns_failure_names_dns(self):
        res = self._call_with_urlopen_failure(
            urllib.error.URLError(
                socket.gaierror(-3, "Temporary failure in name resolution")
            )
        )
        self.assertTrue(res.get("error"))
        self.assertIn("DNS lookup failed", res["message"])
        self.assertNotIn("test-key-123", res["message"])

    def test_windows_dns_failure_names_dns(self):
        res = self._call_with_urlopen_failure(
            urllib.error.URLError(OSError(11001, "getaddrinfo failed"))
        )
        self.assertIn("DNS lookup failed", res["message"])

    def test_connection_refused_names_firewall(self):
        res = self._call_with_urlopen_failure(
            urllib.error.URLError(
                ConnectionRefusedError(111, "Connection refused")
            )
        )
        self.assertTrue(res.get("error"))
        self.assertIn("connection was refused", res["message"])
        self.assertIn("firewall", res["message"])

    def test_windows_connection_refused(self):
        res = self._call_with_urlopen_failure(
            urllib.error.URLError(OSError(
                10061,
                "No connection could be made because the target machine "
                "actively refused it",
            ))
        )
        self.assertIn("connection was refused", res["message"])

    def test_connection_reset_names_reset(self):
        res = self._call_with_urlopen_failure(
            urllib.error.URLError(
                ConnectionResetError(104, "Connection reset by peer")
            )
        )
        self.assertIn("connection was reset", res["message"])

    def test_timeout_names_timeout(self):
        res = self._call_with_urlopen_failure(
            urllib.error.URLError(socket.timeout("timed out"))
        )
        self.assertIn("timed out", res["message"])

    def test_ssl_certificate_failure_names_certificate(self):
        res = self._call_with_urlopen_failure(
            urllib.error.URLError(ssl.SSLCertVerificationError(
                1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed"
            ))
        )
        self.assertIn("certificate", res["message"].lower())
        self.assertIn("certifi", res["message"])

    def test_proxy_failure_names_proxy(self):
        res = self._call_with_urlopen_failure(
            urllib.error.URLError("Cannot connect to proxy.")
        )
        self.assertIn("proxy", res["message"].lower())

    def test_no_route_names_no_route(self):
        res = self._call_with_urlopen_failure(
            urllib.error.URLError("no route to host")
        )
        self.assertIn("no route to Google's servers", res["message"])

    def test_garbled_reply_is_not_a_network_error(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-net-")
        try:
            _enabled_config(tmpdir)
            conn = CloudBrainConnector(tmpdir)
            with patch("urllib.request.urlopen",
                       return_value=_FakeResponse(
                           "<html><body>Blocked</body></html>")):
                res = conn.call_tool("chat", {"prompt": "Hi."})
            self.assertTrue(res.get("error"))
            self.assertIn("isn't valid JSON", res["message"])
            self.assertNotIn("Could not reach", res["message"])
            self.assertNotIn("test-key-123", res["message"])
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


# --------------------------------------------------------------------------
# OpenAI + Anthropic providers (Dec 16, 2026) — wired for real, each
# with its own key slot and model. The request shapes below were
# verified live against api.openai.com / api.anthropic.com with dummy
# keys: both returned their real 401 invalid-key errors, proving the
# shapes reach the providers.
# --------------------------------------------------------------------------
REAL_OPENAI_RESPONSE = {
    "choices": [{
        "message": {"role": "assistant", "content": "ChatGPT says hello."},
        "finish_reason": "stop",
        "index": 0,
    }],
    "model": "gpt-5",
}

REAL_ANTHROPIC_RESPONSE = {
    "content": [{"type": "text", "text": "Claude says hello."}],
    "stop_reason": "end_turn",
    "model": "claude-sonnet-4-5",
}

# The exact error bodies the live dummy-key probes got back.
REAL_OPENAI_401 = {
    "error": {
        "message": "Incorrect API key provided: sk-dummy. You can find your API key at https://platform.openai.com/account/api-keys.",
        "type": "invalid_request_error",
        "code": "invalid_api_key",
        "param": None,
    }
}

REAL_ANTHROPIC_401 = {
    "type": "error",
    "error": {"type": "authentication_error", "message": "invalid x-api-key"},
    "request_id": "req_test",
}


def _provider_config(tmpdir, provider, model, key_slot, key="test-provider-key"):
    return _write_config(
        tmpdir,
        cloud_brain={"enabled": True, "provider": provider,
                     "models": {provider: model}},
        keys={key_slot: key},
    )


class TestOpenAIAnthropicProviders(unittest.TestCase):
    def test_build_openai_request_matches_documented_api(self):
        # gpt-5 is a reasoning-era id: per OpenAI's migration docs its
        # Chat Completions shape caps output with max_completion_tokens
        # and omits temperature (the legacy shape is pinned for a
        # GPT-4-era id in test_dec16_retest_fixes.py).
        url, headers, body = build_openai_request(
            "gpt-5", "sk-test", "Hello?", "Be brief.", 128, 0.5)
        self.assertEqual(url, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer sk-test")
        self.assertEqual(headers["User-Agent"], "LUMIN-Connector/1.0")
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["model"], "gpt-5")
        self.assertEqual(data["messages"][0], {"role": "system", "content": "Be brief."})
        self.assertEqual(data["messages"][1], {"role": "user", "content": "Hello?"})
        self.assertEqual(data["max_completion_tokens"], 128)
        self.assertNotIn("max_tokens", data)
        self.assertNotIn("temperature", data)

    def test_build_anthropic_request_matches_documented_api(self):
        url, headers, body = build_anthropic_request(
            "claude-sonnet-4-5", "sk-ant-test", "Hello?", "Be brief.", 128, 0.5)
        self.assertEqual(url, "https://api.anthropic.com/v1/messages")
        self.assertEqual(headers["x-api-key"], "sk-ant-test")
        self.assertEqual(headers["anthropic-version"], "2023-06-01")
        self.assertEqual(headers["User-Agent"], "LUMIN-Connector/1.0")
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["model"], "claude-sonnet-4-5")
        self.assertEqual(data["max_tokens"], 128)
        self.assertEqual(data["system"], "Be brief.")
        self.assertEqual(data["messages"], [{"role": "user", "content": "Hello?"}])

    def test_parse_openai_and_anthropic_responses(self):
        text, err = parse_openai_response(REAL_OPENAI_RESPONSE)
        self.assertIsNone(err)
        self.assertEqual(text, "ChatGPT says hello.")
        text, err = parse_anthropic_response(REAL_ANTHROPIC_RESPONSE)
        self.assertIsNone(err)
        self.assertEqual(text, "Claude says hello.")
        text, err = parse_openai_response({"choices": []})
        self.assertIsNone(text)
        self.assertTrue(err)
        text, err = parse_anthropic_response({"content": []})
        self.assertIsNone(text)
        self.assertTrue(err)

    def test_openai_chat_roundtrip(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _provider_config(tmpdir, "openai", DEFAULT_OPENAI_MODEL, "cloud_openai")
            conn = CloudBrainConnector(tmpdir)
            capture = _CapturingUrlopen(REAL_OPENAI_RESPONSE)
            with patch("urllib.request.urlopen", capture):
                res = conn.call_tool("chat", {"prompt": "Hi."})
            self.assertTrue(res.get("success"), res)
            self.assertEqual(res["data"]["provider"], "openai")
            self.assertEqual(res["data"]["text"], "ChatGPT says hello.")
            req = capture.requests[0]
            self.assertEqual(req.full_url, "https://api.openai.com/v1/chat/completions")
            self.assertEqual(req.get_header("Authorization"), "Bearer test-provider-key")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_anthropic_chat_roundtrip(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _provider_config(tmpdir, "anthropic", DEFAULT_ANTHROPIC_MODEL, "cloud_anthropic")
            conn = CloudBrainConnector(tmpdir)
            capture = _CapturingUrlopen(REAL_ANTHROPIC_RESPONSE)
            with patch("urllib.request.urlopen", capture):
                res = conn.call_tool("chat", {"prompt": "Hi."})
            self.assertTrue(res.get("success"), res)
            self.assertEqual(res["data"]["provider"], "anthropic")
            self.assertEqual(res["data"]["text"], "Claude says hello.")
            req = capture.requests[0]
            self.assertEqual(req.full_url, "https://api.anthropic.com/v1/messages")
            self.assertEqual(req.get_header("X-api-key"), "test-provider-key")
            self.assertEqual(req.get_header("Anthropic-version"), "2023-06-01")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_openai_401_names_the_invalid_key(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _provider_config(tmpdir, "openai", DEFAULT_OPENAI_MODEL, "cloud_openai")
            conn = CloudBrainConnector(tmpdir)
            err = _http_error("https://api.openai.com/v1/chat/completions", 401, REAL_OPENAI_401)
            with patch("urllib.request.urlopen", side_effect=err):
                res = conn.call_tool("chat", {"prompt": "Hi."})
            self.assertTrue(res.get("error"))
            self.assertIn("API key not valid", res["message"])
            self.assertIn("Incorrect API key provided", res["message"])
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_anthropic_401_names_the_invalid_key(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _provider_config(tmpdir, "anthropic", DEFAULT_ANTHROPIC_MODEL, "cloud_anthropic")
            conn = CloudBrainConnector(tmpdir)
            err = _http_error("https://api.anthropic.com/v1/messages", 401, REAL_ANTHROPIC_401)
            with patch("urllib.request.urlopen", side_effect=err):
                res = conn.call_tool("chat", {"prompt": "Hi."})
            self.assertTrue(res.get("error"))
            self.assertIn("API key not valid", res["message"])
            self.assertIn("invalid x-api-key", res["message"])
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_status_reports_each_provider(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _provider_config(tmpdir, "gemini", DEFAULT_MODEL, "cloud_brain")
            conn = CloudBrainConnector(tmpdir)
            res = conn.call_tool("status", {})
            providers = res["data"]["providers"]
            self.assertTrue(providers["gemini"]["configured"])
            self.assertFalse(providers["openai"]["configured"])
            self.assertFalse(providers["anthropic"]["configured"])
            self.assertEqual(providers["openai"]["model"], DEFAULT_OPENAI_MODEL)
            self.assertEqual(providers["anthropic"]["model"], DEFAULT_ANTHROPIC_MODEL)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


# --------------------------------------------------------------------------
# Honest failures — no key, off, per-provider keys, bad model
# --------------------------------------------------------------------------
class TestCloudBrainHonestFailures(unittest.TestCase):
    def test_missing_key_asks_for_one(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _write_config(tmpdir, cloud_brain={
                "enabled": True, "provider": "gemini", "model": DEFAULT_MODEL,
            })
            conn = CloudBrainConnector(tmpdir)
            env = {k: v for k, v in os.environ.items()
                   if k not in ("GEMINI_API_KEY", "GOOGLE_API_KEY")}
            with patch.dict(os.environ, env, clear=True):
                with patch("urllib.request.urlopen") as fake_open:
                    res = conn.call_tool("chat", {"prompt": "Hi."})
                    fake_open.assert_not_called()
            self.assertTrue(res.get("error"))
            self.assertTrue(res.get("need_key"))
            self.assertIn("aistudio.google.com", res["message"])
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_disabled_brain_says_how_to_turn_it_on(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _write_config(tmpdir, cloud_brain={
                "enabled": False, "provider": "gemini", "model": DEFAULT_MODEL,
            }, keys={"cloud_brain": "test-key-123"})
            conn = CloudBrainConnector(tmpdir)
            with patch("urllib.request.urlopen") as fake_open:
                res = conn.call_tool("chat", {"prompt": "Hi."})
                fake_open.assert_not_called()
            self.assertTrue(res.get("error"))
            self.assertIn("off", res["message"].lower())
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_openai_without_its_own_key_asks_for_the_openai_key(self):
        # OpenAI is wired (Dec 16, 2026) — but a Gemini key does not
        # unlock it: each provider has its own key slot. With only the
        # Gemini key saved, an OpenAI call asks for the ChatGPT key and
        # never touches the network.
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _enabled_config(tmpdir, provider="openai")
            conn = CloudBrainConnector(tmpdir)
            env = {k: v for k, v in os.environ.items()
                   if k not in ("OPENAI_API_KEY",)}
            with patch.dict(os.environ, env, clear=True):
                with patch("urllib.request.urlopen") as fake_open:
                    res = conn.call_tool("chat", {"prompt": "Hi."})
                    fake_open.assert_not_called()
            self.assertTrue(res.get("error"))
            self.assertTrue(res.get("need_key"))
            self.assertIn("ChatGPT", res["message"])
            self.assertIn("platform.openai.com", res["message"])
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_bad_model_name_is_rejected_before_any_network(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _enabled_config(tmpdir, model="../evil")
            conn = CloudBrainConnector(tmpdir)
            with patch("urllib.request.urlopen") as fake_open:
                res = conn.call_tool("chat", {"prompt": "Hi."})
                fake_open.assert_not_called()
            self.assertTrue(res.get("error"))
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_status_reports_setup_without_network(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _enabled_config(tmpdir)
            conn = CloudBrainConnector(tmpdir)
            with patch("urllib.request.urlopen") as fake_open:
                res = conn.call_tool("status", {})
                fake_open.assert_not_called()
            self.assertTrue(res.get("success"))
            data = res["data"]
            self.assertEqual(data["provider"], "gemini")
            self.assertEqual(data["model"], DEFAULT_MODEL)
            self.assertTrue(data["enabled"])
            self.assertTrue(data["configured"])
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_env_key_beats_config(self):
        tmpdir = tempfile.mkdtemp(prefix="lumin-cloud-brain-")
        try:
            _enabled_config(tmpdir)
            conn = CloudBrainConnector(tmpdir)
            capture = _CapturingUrlopen(REAL_GEMINI_RESPONSE)
            with patch.dict(os.environ, {"GEMINI_API_KEY": "env-key-999"}):
                with patch("urllib.request.urlopen", capture):
                    res = conn.call_tool("chat", {"prompt": "Hi."})
            self.assertTrue(res.get("success"), res)
            headers = {k.lower(): v for k, v in capture.requests[0].header_items()}
            self.assertEqual(headers.get("x-goog-api-key"), "env-key-999")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


# --------------------------------------------------------------------------
# Registry discovery
# --------------------------------------------------------------------------
class TestCloudBrainRegistry(unittest.TestCase):
    def test_connector_is_discovered_with_chat_and_status(self):
        from connectors.registry import ConnectorRegistry
        reg = ConnectorRegistry(PROJECT_ROOT)
        names = {c["name"] for c in reg.list_connectors()}
        self.assertIn("cloud_brain", names)
        entry = [c for c in reg.list_connectors() if c["name"] == "cloud_brain"][0]
        self.assertIn("chat", entry["tools"])
        self.assertIn("status", entry["tools"])
        by_qualified = {t["qualified_name"] for t in reg.list_all_tools()}
        self.assertIn("cloud_brain_chat", by_qualified)


# --------------------------------------------------------------------------
# Routing: which brain answers
# --------------------------------------------------------------------------
class _FakeRegistry:
    """Stand-in for ConnectorRegistry with a canned cloud_brain.chat."""

    def __init__(self, chat_result):
        self.chat_result = chat_result

    def is_enabled(self, name):
        return True

    def call(self, connector, tool, arguments):
        if connector == "cloud_brain" and tool == "chat":
            return self.chat_result
        return {"error": True, "message": "no such tool"}


class TestCloudBrainRouting(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="lumin-cloud-brain-agent-")
        # Tmp memory file: a bare Agent() writes turns into the repo's
        # real memory file — the video-refusal test used to pollute it
        # on every full-suite run.
        self.agent = Agent(memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.agent.cloud_brain_config = {
            "enabled": True, "provider": "gemini", "model": DEFAULT_MODEL,
        }

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _wanted(self, key="test-key-123"):
        patcher = patch(
            "connectors.credentials.get_credential",
            return_value=key,
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        return self.agent._cloud_brain_wanted()

    def test_wanted_when_enabled_with_key(self):
        self.assertTrue(self._wanted())

    def test_not_wanted_when_disabled(self):
        self.agent.cloud_brain_config["enabled"] = False
        self.assertFalse(self._wanted())

    def test_not_wanted_without_key(self):
        self.assertFalse(self._wanted(key=None))

    def test_deep_question_is_a_cloud_question(self):
        self.assertTrue(self.agent._is_cloud_brain_question(
            "what do you think about free will", "other", True))

    def test_research_is_a_cloud_question(self):
        self.assertTrue(self.agent._is_cloud_brain_question(
            "what is the capital of France", "research", False))

    def test_casual_greeting_is_never_a_cloud_question(self):
        self.assertFalse(self.agent._is_cloud_brain_question("hey", "other", False))
        self.assertFalse(self.agent._is_cloud_brain_question(
            "how was your day", "other", False))

    def test_local_tool_tasks_never_go_to_the_cloud(self):
        self.assertFalse(self.agent._is_cloud_brain_question(
            "write a python function to sort a list", "coding", False))
        self.assertFalse(self.agent._is_cloud_brain_question(
            "summarize this pdf", "document_analysis", False))
        self.assertFalse(self.agent._is_cloud_brain_question(
            "what is in this image", "image_analysis", False))
        self.assertFalse(self.agent._is_cloud_brain_question(
            "list the files in my project", "file_ops", False))

    def test_label_names_the_cloud_brain(self):
        label = self.agent._cloud_brain_label()
        self.assertIn("Cloud brain", label)
        self.assertIn("Gemini", label)
        self.assertIn(DEFAULT_MODEL, label)

    def test_cloud_turn_returns_a_labeled_reply(self):
        self._wanted()
        cloud_text = "Free will is the tension between determinism and choice."
        self.agent._get_connector_registry = lambda: _FakeRegistry({
            "success": True, "server": "Cloud Brain (Gemini)",
            "tool": "chat", "message": cloud_text,
            "data": {"provider": "gemini", "model": DEFAULT_MODEL, "text": cloud_text},
        })
        with patch.object(self.agent, "_check_internet_available", return_value=True):
            reply, note = self.agent._try_cloud_brain_turn(
                "what do you think about free will", "other", True, "", "", "dolphin3"
            )
        self.assertIsNone(note)
        self.assertIn("Free will is the tension", reply)
        self.assertIn("Cloud brain", reply)
        self.assertIn(DEFAULT_MODEL, reply)

    def test_offline_falls_back_with_a_plain_note(self):
        self._wanted()
        with patch.object(self.agent, "_check_internet_available", return_value=False):
            reply, note = self.agent._try_cloud_brain_turn(
                "what do you think about free will", "other", True, "", "", "dolphin3"
            )
        self.assertIsNone(reply)
        self.assertIsNotNone(note)
        self.assertIn("offline", note.lower())

    def test_failed_cloud_call_falls_back_with_a_plain_note(self):
        self._wanted()
        self.agent._get_connector_registry = lambda: _FakeRegistry({
            "error": True, "message": "Gemini API error: HTTP 400.",
        })
        with patch.object(self.agent, "_check_internet_available", return_value=True):
            reply, note = self.agent._try_cloud_brain_turn(
                "what do you think about free will", "other", True, "", "", "dolphin3"
            )
        self.assertIsNone(reply)
        self.assertIsNotNone(note)
        # Dec 16, 2026: the note must say WHY it failed, not just that
        # the local model stepped in — a generic note is undiagnosable.
        self.assertIn("http 400", note.lower())
        self.assertIn("settings → cloud brain", note.lower())
        self.assertNotEqual(note, self.agent._CLOUD_BRAIN_FAILED_NOTE)

    def test_casual_question_never_tries_the_cloud(self):
        self._wanted()
        self.agent._get_connector_registry = lambda: _FakeRegistry({
            "success": True, "message": "should never be called",
            "data": {"text": "should never be called"},
        })
        with patch.object(self.agent, "_check_internet_available", return_value=True):
            reply, note = self.agent._try_cloud_brain_turn(
                "hey", "other", False, "", "", "llama3.2:3b"
            )
        self.assertIsNone(reply)
        self.assertIsNone(note)


# --------------------------------------------------------------------------
# Selector provider locks (Dec 16, 2026): "cloud_brain:<provider>" locks
# route conversational turns to that provider, name it in the label,
# and a missing key earns a plain paste-the-key note — never silence.
# --------------------------------------------------------------------------
class _CapturingRegistry:
    """Registry stand-in that records the cloud_brain.chat arguments."""

    def __init__(self):
        self.calls = []

    def is_enabled(self, name):
        return True

    def call(self, connector, tool, arguments):
        self.calls.append((connector, tool, dict(arguments)))
        return {
            "success": True,
            "server": "Cloud Brain",
            "tool": "chat",
            "message": "A cloud answer.",
            "data": {"provider": arguments.get("provider"),
                     "model": arguments.get("model"),
                     "text": "A cloud answer."},
        }


class TestCloudBrainProviderLocks(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="lumin-cloud-brain-locks-")
        self.agent = Agent(memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.agent.cloud_brain_config = {
            "enabled": True,
            "provider": "gemini",
            "model": DEFAULT_MODEL,
            "models": {
                "gemini": DEFAULT_MODEL,
                "openai": DEFAULT_OPENAI_MODEL,
                "anthropic": DEFAULT_ANTHROPIC_MODEL,
            },
        }
        # Keep config writes inside the tmp dir, never the repo config.
        self.agent.config_path = os.path.join(self.temp_dir, "agent_config.json")
        self.agent.config = {}

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _patch_key(self, value):
        patcher = patch(
            "connectors.credentials.get_credential", return_value=value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_cloud_target_follows_the_lock(self):
        self.agent.force_model = "cloud_brain:anthropic"
        self.assertEqual(self.agent._cloud_target(),
                         ("anthropic", DEFAULT_ANTHROPIC_MODEL))
        self.agent.force_model = "cloud_brain:openai"
        self.assertEqual(self.agent._cloud_target(),
                         ("openai", DEFAULT_OPENAI_MODEL))
        self.agent.force_model = "cloud_brain"
        self.assertEqual(self.agent._cloud_target(),
                         ("gemini", DEFAULT_MODEL))
        self.agent.force_model = None
        self.assertEqual(self.agent._cloud_target(),
                         ("gemini", DEFAULT_MODEL))

    def test_locked_provider_is_a_cloud_question_but_tools_stay_local(self):
        self.agent.force_model = "cloud_brain:openai"
        self.assertTrue(self.agent._is_cloud_brain_question(
            "what is consciousness", "other", False))
        self.assertFalse(self.agent._is_cloud_brain_question(
            "write a sort function", "coding", False))

    def test_label_names_the_locked_provider(self):
        self.agent.force_model = "cloud_brain:openai"
        label = self.agent._cloud_brain_label()
        self.assertIn("ChatGPT", label)
        self.assertIn(DEFAULT_OPENAI_MODEL, label)

    def test_locked_turn_without_key_returns_the_paste_key_note(self):
        self.agent.force_model = "cloud_brain:openai"
        self._patch_key(None)
        reply, note = self.agent._try_cloud_brain_turn(
            "what is consciousness", "other", False, "", "", None)
        self.assertIsNone(reply)
        self.assertIn("no ChatGPT API key is saved yet", note)
        self.assertIn("Settings → Cloud Brain", note)

    def test_locked_turn_with_key_calls_that_provider(self):
        self.agent.force_model = "cloud_brain:anthropic"
        self._patch_key("sk-ant-test")
        registry = _CapturingRegistry()
        self.agent._connector_registry = registry
        self.addCleanup(lambda: setattr(self.agent, "_connector_registry", None))
        with patch.object(self.agent, "_check_internet_available", return_value=True):
            reply, note = self.agent._try_cloud_brain_turn(
                "what is consciousness", "other", False, "", "", None)
        self.assertIsNotNone(reply)
        self.assertIn("Claude", reply)
        self.assertEqual(len(registry.calls), 1)
        args = registry.calls[0][2]
        self.assertEqual(args["provider"], "anthropic")
        self.assertEqual(args["model"], DEFAULT_ANTHROPIC_MODEL)

    def test_model_command_locks_each_provider(self):
        self._patch_key("k")
        res = self.agent._handle_meta_command("model chatgpt")
        self.assertEqual(self.agent.force_model, "cloud_brain:openai")
        self.assertIn("ChatGPT", res)
        res = self.agent._handle_meta_command("model switch cloud_brain:anthropic")
        self.assertEqual(self.agent.force_model, "cloud_brain:anthropic")
        self.assertIn("Claude", res)
        res = self.agent._handle_meta_command("model auto")
        self.assertIsNone(self.agent.force_model)

    def test_lock_display_names_provider(self):
        self.agent.force_model = "cloud_brain:openai"
        self.assertEqual(self.agent._model_lock_display(),
                         f"Cloud Brain (ChatGPT {DEFAULT_OPENAI_MODEL})")


# --------------------------------------------------------------------------
# End to end through process_query — pins the hook wiring, not just the
# helper. (The first version of this file only tested _try_cloud_brain_
# turn directly, and a smoke run showed the deep hook is the part that
# can silently not fire — here it is exercised for real.)
# --------------------------------------------------------------------------
class TestCloudBrainProcessQuery(unittest.TestCase):
    CLOUD_TEXT = "Free will is the tension between determinism and choice."

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="lumin-cloud-brain-agent-")
        self.agent = Agent(memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.agent.cloud_brain_config = {
            "enabled": True, "provider": "gemini", "model": DEFAULT_MODEL,
        }
        # process_query refreshes cloud_brain config from the real
        # agent_config.json each turn; freeze it so the instance value
        # above survives (in production the real file holds the section,
        # set via Settings).
        self.agent._refresh_cloud_brain_config_from_config = lambda: None
        self.agent.play_speech_response = lambda text: None
        self.calls = []

        class CountingRegistry:
            def __init__(outer, test):
                outer.test = test
            def is_enabled(outer, name):
                return True
            def call(outer, connector, tool, arguments):
                outer.test.calls.append((connector, tool))
                return {"success": True, "server": "Cloud Brain (Gemini)",
                        "tool": "chat", "message": TestCloudBrainProcessQuery.CLOUD_TEXT,
                        "data": {"provider": "gemini", "model": DEFAULT_MODEL,
                                 "text": TestCloudBrainProcessQuery.CLOUD_TEXT}}

        self.agent._get_connector_registry = lambda: CountingRegistry(self)
        self._cred = patch(
            "connectors.credentials.get_credential", return_value="test-key-123"
        )
        self._cred.start()
        self._net = patch.object(
            self.agent, "_check_internet_available", return_value=True
        )
        self._net.start()

    def tearDown(self):
        self._cred.stop()
        self._net.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_deep_question_reaches_the_cloud_brain(self):
        reply = self.agent.process_query("what do you think about free will")
        self.assertIsNotNone(reply)
        self.assertIn(self.CLOUD_TEXT, reply)
        self.assertIn("Cloud brain", reply)
        self.assertIn(DEFAULT_MODEL, reply)
        self.assertEqual(self.calls, [("cloud_brain", "chat")])

    def test_casual_question_never_calls_the_cloud(self):
        self.agent.process_query("hey")
        self.assertEqual(self.calls, [])


# --------------------------------------------------------------------------
# CLI set-key — the key is never echoed back
# --------------------------------------------------------------------------
class TestCloudBrainSetKeyCli(unittest.TestCase):
    def setUp(self):
        from connectors.registry import ConnectorRegistry
        self.registry = ConnectorRegistry(PROJECT_ROOT)

    def test_set_key_saves_without_echoing_the_key(self):
        from connectors import cli
        saved = {}

        def fake_save(service_key, key_val, base_dir):
            saved["service_key"] = service_key
            saved["key_val"] = key_val
            return True

        with patch("connectors.credentials.save_credential", fake_save):
            with patch("sys.stdin", io.StringIO('{"key": "test-key-123"}')):
                out = io.StringIO()
                with patch("sys.stdout", out):
                    code = cli.cmd_set_key(self.registry, ["cloud_brain"])
        self.assertEqual(code, 0)
        result = json.loads(out.getvalue())
        self.assertTrue(result.get("success"))
        self.assertEqual(saved["service_key"], "cloud_brain")
        self.assertEqual(saved["key_val"], "test-key-123")
        # The reply never contains the key itself.
        self.assertNotIn("test-key-123", out.getvalue())

    def test_set_key_with_provider_saves_to_that_providers_slot(self):
        from connectors import cli
        saved = {}

        def fake_save(service_key, key_val, base_dir):
            saved["service_key"] = service_key
            saved["key_val"] = key_val
            return True

        with patch("connectors.credentials.save_credential", fake_save):
            with patch("sys.stdin", io.StringIO('{"key": "sk-ant-xyz", "provider": "anthropic"}')):
                out = io.StringIO()
                with patch("sys.stdout", out):
                    code = cli.cmd_set_key(self.registry, ["cloud_brain"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out.getvalue()).get("success"))
        self.assertEqual(saved["service_key"], "cloud_anthropic")
        self.assertEqual(saved["key_val"], "sk-ant-xyz")
        self.assertNotIn("sk-ant-xyz", out.getvalue())

    def test_set_key_rejects_unknown_connector(self):
        from connectors import cli
        with patch("sys.stdin", io.StringIO('{"key": "x"}')):
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = cli.cmd_set_key(self.registry, ["not_a_connector"])
        self.assertEqual(code, 2)
        self.assertTrue(json.loads(out.getvalue()).get("error"))

    def test_set_key_rejects_a_keyless_connector(self):
        from connectors import cli
        with patch("sys.stdin", io.StringIO('{"key": "x"}')):
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = cli.cmd_set_key(self.registry, ["weather"])
        self.assertEqual(code, 2)
        self.assertTrue(json.loads(out.getvalue()).get("error"))


# --------------------------------------------------------------------------
# Failure surfacing (Dec 16, 2026): the cloud brain was ON with a saved
# key, the consciousness question fell back, and the generic note said
# nothing about WHY — so nobody could tell whether the key, the model,
# the rate limit or the network was at fault. The note must now carry
# the actual reason in plain words, with a fix hint, and the error must
# be logged (never the key).
# --------------------------------------------------------------------------
class TestCloudBrainFailureSurfacesError(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="lumin-cloud-brain-fail-")
        self.agent = Agent(memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.agent.cloud_brain_config = {
            "enabled": True, "provider": "gemini", "model": DEFAULT_MODEL,
        }
        self.agent._refresh_cloud_brain_config_from_config = lambda: None
        self.agent.play_speech_response = lambda text: None
        self.failure_message = "Gemini API error: API key not valid. Please pass a valid API key. (HTTP 400)."

        class FailingRegistry:
            def __init__(outer, test):
                outer.test = test
            def is_enabled(outer, name):
                return True
            def call(outer, connector, tool, arguments):
                return {"success": False, "error": True,
                        "message": outer.test.failure_message}

        self.agent._get_connector_registry = lambda: FailingRegistry(self)
        self._cred = patch(
            "connectors.credentials.get_credential", return_value="test-key-123"
        )
        self._cred.start()
        self._net = patch.object(
            self.agent, "_check_internet_available", return_value=True
        )
        self._net.start()

    def tearDown(self):
        self._cred.stop()
        self._net.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _try_deep_turn(self):
        return self.agent._try_cloud_brain_turn(
            "what do you think about consciousness",
            "other", True, "", "", "llama3.1:8b",
        )

    def test_invalid_key_surfaces_the_reason(self):
        reply, note = self._try_deep_turn()
        self.assertIsNone(reply)
        self.assertIsNotNone(note)
        self.assertIn("API key isn't valid", note)
        self.assertIn("Settings → Cloud Brain", note)
        self.assertNotEqual(note, self.agent._CLOUD_BRAIN_FAILED_NOTE)

    def test_rate_limit_surfaces_the_reason(self):
        self.failure_message = "Gemini API error: Quota exceeded for quota metric 'GenerateContent Requests' (HTTP 429)."
        reply, note = self._try_deep_turn()
        self.assertIsNone(reply)
        self.assertIn("rate limit", note)

    def test_unreachable_api_surfaces_the_reason(self):
        self.failure_message = "Could not reach the Gemini API: [Errno -3] Temporary failure in name resolution"
        reply, note = self._try_deep_turn()
        self.assertIsNone(reply)
        self.assertIn("couldn't reach Gemini", note)

    def test_dns_failure_note_names_dns(self):
        self.failure_message = (
            "Could not reach Gemini: DNS lookup failed for "
            "generativelanguage.googleapis.com ([Errno -3] Temporary failure "
            "in name resolution). Your computer couldn't find Google's "
            "address — check your DNS settings, or try another network, and ask again."
        )
        reply, note = self._try_deep_turn()
        self.assertIsNone(reply)
        self.assertIn("couldn't reach Gemini", note)
        self.assertIn("DNS", note)

    def test_refused_note_names_firewall(self):
        self.failure_message = (
            "Could not reach Gemini: the connection was refused "
            "([WinError 10061] No connection could be made because the "
            "target machine actively refused it). Something on your computer "
            "or network is blocking Google's API — check your firewall or "
            "antivirus web shield, and ask again."
        )
        reply, note = self._try_deep_turn()
        self.assertIsNone(reply)
        self.assertIn("refused", note)
        self.assertIn("firewall", note)

    def test_timeout_note_names_timeout(self):
        self.failure_message = (
            "Could not reach Gemini: the request timed out after 60 seconds. "
            "Google was too slow to answer — check your connection and ask again."
        )
        reply, note = self._try_deep_turn()
        self.assertIsNone(reply)
        self.assertIn("timed out", note)

    def test_certificate_note_names_certificate(self):
        self.failure_message = (
            "Could not reach Gemini: Google's security certificate could not "
            "be verified ([SSL: CERTIFICATE_VERIFY_FAILED] certificate verify "
            "failed). Update Python's certificates (pip install -U certifi) "
            "or check for antivirus TLS interception, and ask again."
        )
        reply, note = self._try_deep_turn()
        self.assertIsNone(reply)
        self.assertIn("certificate", note)
        self.assertIn("certifi", note)

    def test_proxy_note_names_proxy(self):
        self.failure_message = (
            "Could not reach Gemini: a proxy blocked the connection (Cannot "
            "connect to proxy.). Check your proxy settings — or turn the "
            "proxy off for local apps — and ask again."
        )
        reply, note = self._try_deep_turn()
        self.assertIsNone(reply)
        self.assertIn("proxy", note)

    def test_garbled_reply_note_names_interception(self):
        self.failure_message = (
            "Gemini answered with a reply that isn't valid JSON — something "
            "on your network may be intercepting the connection (a filter, "
            "captive portal or antivirus web shield). Check that and ask again."
        )
        reply, note = self._try_deep_turn()
        self.assertIsNone(reply)
        self.assertIn("unreadable", note)

    def test_unknown_error_is_quoted_not_swallowed(self):
        self.failure_message = "Gemini API error: something strange happened (HTTP 500)."
        reply, note = self._try_deep_turn()
        self.assertIsNone(reply)
        self.assertIn("something strange happened", note)
        self.assertIn("Settings → Cloud Brain", note)

    def test_failed_note_never_contains_the_key(self):
        # The note must never leak the API key, even if an error message
        # somehow echoed it.
        note = self.agent._cloud_brain_failed_note("API key not valid. Please pass a valid API key.")
        self.assertNotIn("test-key-123", note)


if __name__ == "__main__":
    unittest.main()
