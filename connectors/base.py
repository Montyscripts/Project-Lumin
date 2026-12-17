#!/usr/bin/env python3
"""Base class every LUMIN connector must subclass.

A connector wraps ONE external service behind a uniform interface:

- ``name``        — machine key, lowercase snake_case, e.g. ``"weather"``.
- ``label``       — human name shown in lists, e.g. ``"Open-Meteo Weather"``.
- ``category``    — grouping, e.g. ``"Weather"``, ``"Productivity"``.
- ``description`` — one plain sentence saying what the service does.
- ``tools``       — list of tool dicts: ``{"name", "description",
                    "inputSchema"}`` in MCP/JSON-Schema shape.
- ``api_key_env`` — env var names holding the service API key, in priority
                    order. Empty list means the service needs no key.
- ``config_key``  — key under ``agent_config.json`` -> ``"mcp_api_keys"``
                    where a saved key lives. Defaults to ``name``.

``call_tool(tool_name, arguments)`` must return a plain dict in one of two
shapes (the same shape the old MCP client used, so nothing downstream
changes)::

    {"success": True, "server": <label>, "tool": <tool>, "message": <str>,
     "data": {...}}

    {"error": True, "message": <str>}                       # something failed
    {"error": True, "need_key": True, "server": <label>,    # key missing
     "message": <str>}

Never raise for a bad service response — return the ``{"error": True}``
dict instead. Raising is reserved for programmer errors (bad arguments
you did not validate).
"""

import os
from typing import Any, Dict, List, Optional

from connectors.credentials import get_credential


class BaseConnector:
    """One external service, one uniform interface."""

    name: str = "example"
    label: str = "Example Connector"
    category: str = "Custom"
    description: str = "Example connector — replace me."
    tools: List[Dict[str, Any]] = []
    api_key_env: List[str] = []
    config_key: Optional[str] = None

    def __init__(self, base_dir: str):
        self.base_dir = base_dir

    # -- credentials ------------------------------------------------------
    def get_api_key(self) -> Optional[str]:
        """API key from env first, then agent_config.json ``mcp_api_keys``."""
        return get_credential(
            self.config_key or self.name, self.api_key_env, self.base_dir
        )

    def is_configured(self) -> bool:
        """True when the connector can actually run (no key needed, or key present)."""
        if not self.api_key_env:
            return True
        return self.get_api_key() is not None

    def needs_key_message(self, tool_hint: str = "") -> Dict[str, Any]:
        """Standard 'give me your key' reply, in the agent's voice."""
        env_hint = f" (env: {' or '.join(self.api_key_env)})" if self.api_key_env else ""
        return {
            "error": True,
            "need_key": True,
            "server": self.label,
            "message": (
                f"To use {self.label}, please provide your API key{env_hint}.\n\n"
                f"Type in chat: `Set {self.label} API key <YOUR_KEY_HERE>`\n"
                f"(Stored locally in agent_config.json and never shared outside your system)"
                + (f"\n\n{tool_hint}" if tool_hint else "")
            ),
        }

    # -- tools ------------------------------------------------------------
    def tool_names(self) -> List[str]:
        return [t["name"] for t in self.tools]

    def qualified_tool_name(self, tool_name: str) -> str:
        """The name this tool gets on the MCP server: ``<connector>_<tool>``."""
        return f"{self.name}_{tool_name}"

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute one of this connector's tools. Subclasses must override."""
        raise NotImplementedError(
            f"Connector '{self.name}' does not implement call_tool()."
        )
