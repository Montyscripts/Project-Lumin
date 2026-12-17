#!/usr/bin/env python3
"""Command-line front end for the connector registry.

Used by server.js (``GET /api/connectors`` and ``POST /api/connectors/call``)
and by humans checking a connector loads. Prints exactly one JSON object
to stdout; all logging goes to the log file, never stdout.

Usage:
    python -m connectors.cli list
    python -m connectors.cli call <connector> <tool> [arguments-json]
    python -m connectors.cli set-key <connector> [key]
    # arguments may also arrive on stdin as one JSON object.
"""

import json
import os
import sys

BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)


def _emit(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def cmd_list(registry):
    _emit({"success": True, "connectors": registry.list_connectors()})


def cmd_call(registry, argv):
    if len(argv) < 2:
        _emit({"error": True, "message": "Usage: call <connector> <tool> [arguments-json]"})
        return 2
    connector_name, tool_name = argv[0], argv[1]
    raw_args = argv[2] if len(argv) > 2 else ""
    if not raw_args and not sys.stdin.isatty():
        raw_args = sys.stdin.read()
    arguments = {}
    if raw_args and raw_args.strip():
        try:
            arguments = json.loads(raw_args)
        except json.JSONDecodeError as e:
            _emit({"error": True, "message": f"Arguments are not valid JSON: {e}"})
            return 2
    if not isinstance(arguments, dict):
        _emit({"error": True, "message": "Arguments must be a JSON object."})
        return 2
    _emit(registry.call(connector_name, tool_name, arguments))
    return 0


def cmd_set_key(registry, argv):
    """Save an API key: set-key <connector> [key].

    The key comes from argv[1] when a human runs it by hand, or from
    stdin as {"key": "..."} (how server.js sends it, so the key never
    appears in the process list). The key is never printed or logged,
    and the reply never echoes it back — only {"success": True,
    "connector": ..., "configured": True}. Only a connector that
    actually needs a key accepts one, so a typo can't create a stray
    entry in agent_config.json.
    """
    if not argv:
        _emit({"error": True, "message": "Usage: set-key <connector> [key]"})
        return 2
    connector_name = argv[0]
    key_val = argv[1] if len(argv) > 1 else ""
    key_provider = ""
    if not key_val and not sys.stdin.isatty():
        raw = sys.stdin.read()
        if raw and raw.strip():
            try:
                payload = json.loads(raw)
                key_val = payload.get("key", "")
                key_provider = str(payload.get("provider") or "")
            except json.JSONDecodeError:
                key_val = raw.strip()
    key_val = (key_val or "").strip()
    if not key_val:
        _emit({"error": True, "message": "An API key is required."})
        return 2
    connector = registry.get_connector(connector_name)
    if connector is None:
        _emit({"error": True, "message": f"Connector '{connector_name}' not found."})
        return 2
    if not connector.api_key_env:
        _emit({"error": True, "message": f"Connector '{connector.label}' needs no API key."})
        return 2
    from connectors.credentials import save_credential
    service_key = connector.config_key or connector.name
    # Cloud Brain keeps one key per provider (Dec 16, 2026): the
    # Settings UI passes {"provider": "openai"} etc. with the key, and
    # the key lands in that provider's own mcp_api_keys slot. Without
    # a provider it saves to the connector's default slot (Gemini).
    if connector_name == "cloud_brain" and key_provider:
        from connectors.cloud_brain import PROVIDERS
        meta = PROVIDERS.get(key_provider.lower())
        if meta:
            service_key = meta["key_slot"]
    if save_credential(service_key, key_val, BASE_DIR):
        _emit({"success": True, "connector": connector_name, "configured": True})
        return 0
    _emit({"error": True, "message": "Failed to save the API key."})
    return 1


def main(argv):
    from connectors.registry import ConnectorRegistry

    if not argv or argv[0] not in ("list", "call", "set-key"):
        _emit({"error": True, "message": "Usage: python -m connectors.cli <list|call|set-key> [args]"})
        return 2
    try:
        registry = ConnectorRegistry(BASE_DIR)
    except Exception as e:
        _emit({"error": True, "message": f"Could not load connector registry: {e}"})
        return 1
    if argv[0] == "list":
        cmd_list(registry)
        return 0
    if argv[0] == "set-key":
        return cmd_set_key(registry, argv[1:])
    return cmd_call(registry, argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
