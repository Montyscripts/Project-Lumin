"""LUMIN connector hub — pluggable connectors for external services.

A connector is one small module that wraps one external service (a web API,
a local database, a file store, anything) behind a uniform interface so the
agent, the MCP server, and the HTTP API can all call it the same way.

To add a new service, copy ``connectors/_template.py`` to a new file in
this folder, fill in the three blanks, and add one line to
``connectors.json``. See CONNECTORS.md for the worked example.
"""

from connectors.base import BaseConnector
from connectors.registry import ConnectorRegistry

__all__ = ["BaseConnector", "ConnectorRegistry"]
