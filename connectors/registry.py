#!/usr/bin/env python3
"""Connector registry — discovers, configures and calls connectors.

Discovery: every ``connectors/*.py`` file (except ``_``-prefixed files and
this package's own plumbing) that defines a ``BaseConnector`` subclass is
loaded automatically. No central list to update — drop a file in, it shows
up.

Configuration: ``connectors.json`` in the project root holds one entry per
connector, e.g. ``{"weather": {"enabled": true}}``. Missing file or missing
entry means "enabled". Nothing secret ever goes in this file — API keys
live in env vars or ``agent_config.json`` -> ``mcp_api_keys`` (see
``connectors/credentials.py``).

Qualified tool names: on the MCP server every connector tool is exposed as
``<connector>_<tool>`` (e.g. ``weather_get_current_weather``) so names can
never collide with built-in tools.
"""

import importlib.util
import json
import os
from typing import Any, Dict, List, Optional

from connectors.base import BaseConnector
from core.diagnostics import get_logger

logger = get_logger("connectors.registry")

# Files in connectors/ that are plumbing, not connectors.
_SKIP_FILES = {"__init__.py", "base.py", "credentials.py", "registry.py", "cli.py"}

DEFAULT_CONFIG = {
    "cloud_brain": {"enabled": True},
    "weather": {"enabled": True},
    "news": {"enabled": True},
    "notes": {"enabled": True},
    "runway_video": {"enabled": True},
    "elevenlabs_audio": {"enabled": True},
    "google_workspace": {"enabled": True},
    "sqlite_database": {"enabled": True},
}


class ConnectorRegistry:
    """Discovers connector modules and routes tool calls to them."""

    def __init__(self, base_dir: str):
        self.base_dir = base_dir
        self.config_path = os.path.join(base_dir, "connectors.json")
        self.connectors_dir = os.path.join(base_dir, "connectors")
        self._settings: Dict[str, Dict[str, Any]] = {}
        self._connectors: Dict[str, BaseConnector] = {}
        self._load_config()
        self._discover()

    # -- config -----------------------------------------------------------
    def _load_config(self):
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self._settings = data
                    return
            except Exception as e:
                logger.error(f"Error reading connectors.json: {e}")
        self._settings = json.loads(json.dumps(DEFAULT_CONFIG))
        self._save_config()

    def _save_config(self):
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self._settings, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save connectors.json: {e}")

    def is_enabled(self, name: str) -> bool:
        entry = self._settings.get(name)
        if isinstance(entry, dict):
            return entry.get("enabled", True) is not False
        return True

    def set_enabled(self, name: str, enabled: bool) -> Dict[str, Any]:
        if name not in self._connectors:
            return {"status": "error", "message": f"Connector '{name}' not found."}
        entry = self._settings.get(name) or {}
        entry["enabled"] = bool(enabled)
        self._settings[name] = entry
        self._save_config()
        state = "ENABLED" if enabled else "DISABLED"
        return {"status": "success", "message": f"Connector '{name}' is now {state}."}

    # -- discovery ----------------------------------------------------------
    def _discover(self):
        if not os.path.isdir(self.connectors_dir):
            return
        for fname in sorted(os.listdir(self.connectors_dir)):
            if not fname.endswith(".py") or fname.startswith("_"):
                continue
            if fname in _SKIP_FILES:
                continue
            mod_name = f"connectors.{fname[:-3]}"
            fpath = os.path.join(self.connectors_dir, fname)
            try:
                spec = importlib.util.spec_from_file_location(mod_name, fpath)
                if spec is None or spec.loader is None:
                    continue
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
            except Exception as e:
                logger.error(f"Failed to load connector module '{fname}': {e}")
                continue
            for attr in dir(module):
                obj = getattr(module, attr)
                if (
                    isinstance(obj, type)
                    and issubclass(obj, BaseConnector)
                    and obj is not BaseConnector
                    and obj.__module__ == mod_name
                ):
                    try:
                        instance = obj(self.base_dir)
                    except Exception as e:
                        logger.error(f"Failed to instantiate connector '{obj.__name__}': {e}")
                        continue
                    if not instance.name or instance.name in self._connectors:
                        continue
                    self._connectors[instance.name] = instance
                    logger.info(f"Loaded connector '{instance.name}' ({instance.label}).")

    # -- listing ------------------------------------------------------------
    def get_connector(self, name: str):
        """The connector instance for ``name``, or None if there is none."""
        return self._connectors.get(name)

    def list_connectors(self) -> List[Dict[str, Any]]:
        """One dict per connector: identity, status, and its tool names."""
        out = []
        for name in sorted(self._connectors):
            c = self._connectors[name]
            out.append(
                {
                    "name": c.name,
                    "label": c.label,
                    "category": c.category,
                    "description": c.description,
                    "enabled": self.is_enabled(name),
                    "configured": c.is_configured(),
                    "needs_key": bool(c.api_key_env) and not c.is_configured(),
                    "tools": c.tool_names(),
                }
            )
        return out

    def list_all_tools(self) -> List[Dict[str, Any]]:
        """Every tool from every enabled connector, with qualified names."""
        out = []
        for name in sorted(self._connectors):
            if not self.is_enabled(name):
                continue
            c = self._connectors[name]
            for tool in c.tools:
                out.append(
                    {
                        "connector": name,
                        "name": tool["name"],
                        "qualified_name": c.qualified_tool_name(tool["name"]),
                        "description": tool.get("description", ""),
                        "inputSchema": tool.get("inputSchema", {"type": "object", "properties": {}}),
                    }
                )
        return out

    # -- calling --------------------------------------------------------------
    def call(self, connector_name: str, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Call one tool on one connector. Returns the connector result dict."""
        connector = self._connectors.get(connector_name)
        if connector is None:
            return {"error": True, "message": f"Connector '{connector_name}' not found."}
        if not self.is_enabled(connector_name):
            return {
                "error": True,
                "message": f"Connector '{connector.label}' is currently disabled (see connectors.json).",
            }
        if tool_name not in connector.tool_names():
            return {
                "error": True,
                "message": f"Connector '{connector.label}' has no tool '{tool_name}'. "
                f"Available tools: {', '.join(connector.tool_names()) or 'none'}.",
            }
        try:
            return connector.call_tool(tool_name, arguments or {})
        except Exception as e:
            logger.error(f"Connector '{connector_name}' tool '{tool_name}' raised: {e}")
            return {"error": True, "message": f"Connector '{connector.label}' failed: {e}"}

    def call_qualified(self, qualified_name: str, arguments: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """Call by ``<connector>_<tool>`` name. Returns None if no match."""
        for name, connector in self._connectors.items():
            prefix = f"{name}_"
            if qualified_name.startswith(prefix):
                tool = qualified_name[len(prefix):]
                if tool in connector.tool_names():
                    return self.call(name, tool, arguments)
        return None

    def find_unique_tool(self, tool_name: str) -> Optional[str]:
        """Qualified name for a plain tool name, only if exactly one connector has it."""
        matches = [
            t["qualified_name"]
            for t in self.list_all_tools()
            if t["name"] == tool_name
        ]
        return matches[0] if len(matches) == 1 else None
