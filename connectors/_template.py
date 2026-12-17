#!/usr/bin/env python3
"""TEMPLATE — copy this file to start a new connector.

1. Copy this file to ``connectors/my_service.py`` (any name, but the file
   must not start with ``_`` or the registry skips it).
2. Fill in ``name``, ``label``, ``category``, ``description``, ``tools``,
   and ``api_key_env`` (empty list if the service needs no key).
3. Implement ``call_tool`` — one branch per tool. Return the
   ``{"success": True, ...}`` dict on success, ``{"error": True, ...}``
   on failure. Never raise for a bad service response.
4. Add one line to ``connectors.json``: ``"my_service": {"enabled": true}``.
5. Restart Lumin (or run ``python -m connectors.cli list`` to check it loads).

See CONNECTORS.md for the worked example (the notes connector).
"""

from typing import Any, Dict

from connectors.base import BaseConnector


class MyServiceConnector(BaseConnector):
    # -- fill these in ----------------------------------------------------
    name = "my_service"          # machine key: lowercase snake_case
    label = "My Service"         # human name shown in lists
    category = "Custom"          # grouping, e.g. "Productivity"
    description = "What this service does, in one sentence."
    api_key_env = []             # env vars holding the key, e.g. ["MY_SERVICE_API_KEY"]
    # config_key = "my_service"  # only if the saved-key name differs from `name`

    tools = [
        {
            "name": "do_something",
            "description": "What this tool does.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "input": {"type": "string", "description": "What to do."},
                },
                "required": ["input"],
            },
        },
    ]

    # -- and implement this -------------------------------------------------
    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        # If your service needs a key, start with:
        #   api_key = self.get_api_key()
        #   if not api_key:
        #       return self.needs_key_message()
        if tool_name == "do_something":
            return {
                "success": True,
                "server": self.label,
                "tool": tool_name,
                "message": f"Did something with: {arguments.get('input')}",
                "data": {"input": arguments.get("input")},
            }
        return {"error": True, "message": f"Unknown tool '{tool_name}'."}
