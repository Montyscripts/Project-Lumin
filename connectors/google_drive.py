#!/usr/bin/env python3
"""Google Workspace connector — direct Google Drive/Sheets REST APIs.

Moved here from the old MCP client: this was never an MCP server, it is a
plain REST wrapper. Behavior and messages are unchanged; API keys still
come from ``GOOGLE_API_KEY`` / ``GOOGLE_WORKSPACE_API_KEY`` or
``agent_config.json``.

Honest limits (unchanged from before): an API key only reaches files the
key's Google Cloud project can see — private Drive files need OAuth, which
this connector does not do yet. ``create_sheet_row`` appends via the
Sheets API and likewise only works on sheets shared to the key.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict

from connectors.base import BaseConnector


class GoogleWorkspaceConnector(BaseConnector):
    name = "google_workspace"
    label = "Google Workspace"
    category = "Productivity"
    description = "Search Google Drive files and append rows to Google Sheets. Needs a Google API key."
    api_key_env = ["GOOGLE_WORKSPACE_API_KEY", "GOOGLE_API_KEY", "GDRIVE_API_KEY"]
    tools = [
        {
            "name": "search_drive",
            "description": "Search user's Google Drive files by query string.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query keywords or file type."},
                },
            },
        },
        {
            "name": "create_sheet_row",
            "description": "Append row data into a Google Spreadsheet.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "spreadsheet_id": {"type": "string", "description": "Target Google Sheet ID."},
                    "row_values": {"type": "array", "items": {"type": "string"}, "description": "Array of cell values."},
                },
                "required": ["spreadsheet_id", "row_values"],
            },
        },
    ]

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        api_key = self.get_api_key()
        if not api_key:
            return self.needs_key_message()

        if tool_name == "create_sheet_row":
            sheet_id = arguments.get("spreadsheet_id", "")
            values = arguments.get("row_values", [])
            if not sheet_id or not isinstance(values, list):
                return {"error": True, "message": "create_sheet_row needs a spreadsheet_id and a row_values list."}
            req_url = (
                f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}"
                f"/values/A1:append?valueInputOption=RAW&key={api_key}"
            )
            payload = {"values": [values]}
            try:
                req_data = json.dumps(payload).encode("utf-8")
                req = urllib.request.Request(
                    req_url, data=req_data,
                    headers={"Content-Type": "application/json", "User-Agent": "LUMIN-Connector/1.0"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    return {
                        "success": True, "server": "Google Workspace MCP", "tool": tool_name,
                        "message": f"📊 [GOOGLE WORKSPACE MCP CLIENT] Row appended to sheet {sheet_id}.",
                        "data": {"spreadsheet_id": sheet_id, "updates": data.get("updates", {})},
                    }
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="ignore")
                return {
                    "error": True, "server": "Google Workspace MCP",
                    "message": f"❌ [GOOGLE API ERROR] HTTP {e.code} ({e.reason}): {err_body[:200]}. Appending needs a sheet shared to this API key (or OAuth for private sheets).",
                }
            except Exception as e:
                return {
                    "error": True, "server": "Google Workspace MCP",
                    "message": f"❌ [GOOGLE WORKSPACE NETWORK ERROR] Append failed: {e}",
                }

        query = arguments.get("query", "")
        q_param = urllib.parse.quote(f"name contains '{query}'" if query else "trashed = false")
        req_url = (
            f"https://www.googleapis.com/drive/v3/files?q={q_param}"
            f"&fields=files(id,name,mimeType,webViewLink)&key={api_key}"
        )
        try:
            req = urllib.request.Request(
                req_url, headers={"User-Agent": "LUMIN-Connector/1.0"}, method="GET"
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                files = data.get("files", [])
                matched = [
                    {
                        "title": f.get("name", "Untitled"),
                        "type": f.get("mimeType", "file"),
                        "link": f.get("webViewLink", f"https://drive.google.com/file/d/{f.get('id')}"),
                    }
                    for f in files[:10]
                ]
                return {
                    "success": True,
                    "server": "Google Workspace MCP",
                    "tool": tool_name,
                    "message": f"📂 [GOOGLE WORKSPACE MCP CLIENT] Found {len(matched)} matching Google Drive file(s).",
                    "data": {"matched_files": matched, "query": query},
                }
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")
            return {
                "error": True,
                "server": "Google Workspace MCP",
                "message": f"❌ [GOOGLE API ERROR] HTTP {e.code} ({e.reason}): {err_body[:200]}. Ensure Google Drive API is enabled for your API key.",
            }
        except Exception as e:
            return {
                "error": True,
                "server": "Google Workspace MCP",
                "message": f"❌ [GOOGLE WORKSPACE NETWORK ERROR] Query failed: {e}",
            }
