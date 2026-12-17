#!/usr/bin/env python3
"""Notes connector — plain local notes, no network at all.

Example connector #3 (and the worked example in CONNECTORS.md): a
fully local service that stores data on disk. Proves the "no API, just
local state" pattern. Notes live in ``connector_notes.jsonl`` next to the
project (git-ignored), one JSON object per line.
"""

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List

from connectors.base import BaseConnector


class NotesConnector(BaseConnector):
    name = "notes"
    label = "Local Notes"
    category = "Productivity"
    description = "Save, list, and search short notes stored locally on this machine. No network, no key."
    api_key_env = []
    tools = [
        {
            "name": "save_note",
            "description": "Save a short note with an optional tag.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "The note text."},
                    "tag": {"type": "string", "description": "Optional tag, e.g. 'idea'."},
                },
                "required": ["text"],
            },
        },
        {
            "name": "list_notes",
            "description": "List the most recent saved notes.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max notes (1-20).", "default": 5},
                },
            },
        },
        {
            "name": "search_notes",
            "description": "Search saved notes for a word or phrase.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Word or phrase to find."},
                },
                "required": ["query"],
            },
        },
    ]

    @property
    def _notes_path(self) -> str:
        return os.path.join(self.base_dir, "connector_notes.jsonl")

    def _read_all(self) -> List[Dict[str, Any]]:
        if not os.path.exists(self._notes_path):
            return []
        notes = []
        with open(self._notes_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    notes.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return notes

    def _append(self, note: Dict[str, Any]):
        with open(self._notes_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(note) + "\n")

    @staticmethod
    def _fmt(note: Dict[str, Any]) -> str:
        tag = f" [{note['tag']}]" if note.get("tag") else ""
        return f"- {note.get('created', '')} {note.get('text', '')}{tag}"

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name == "save_note":
            text = (arguments.get("text") or "").strip()
            if not text:
                return {"error": True, "message": "Cannot save an empty note."}
            note = {
                "text": text,
                "tag": (arguments.get("tag") or "").strip(),
                "created": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            }
            try:
                self._append(note)
            except OSError as e:
                return {"error": True, "message": f"Could not save the note: {e}"}
            return {
                "success": True, "server": self.label, "tool": tool_name,
                "message": f"Note saved: \"{text}\"",
                "data": {"note": note},
            }

        if tool_name == "list_notes":
            try:
                limit = max(1, min(20, int(arguments.get("limit", 5))))
            except (TypeError, ValueError):
                limit = 5
            notes = self._read_all()[-limit:]
            if not notes:
                return {
                    "success": True, "server": self.label, "tool": tool_name,
                    "message": "No notes saved yet.",
                    "data": {"notes": []},
                }
            return {
                "success": True, "server": self.label, "tool": tool_name,
                "message": "Recent notes:\n" + "\n".join(self._fmt(n) for n in reversed(notes)),
                "data": {"notes": notes},
            }

        if tool_name == "search_notes":
            query = (arguments.get("query") or "").strip().lower()
            if not query:
                return {"error": True, "message": "Search needs a word or phrase."}
            found = [n for n in self._read_all()
                     if query in n.get("text", "").lower()
                     or query in n.get("tag", "").lower()]
            if not found:
                return {
                    "success": True, "server": self.label, "tool": tool_name,
                    "message": f"No notes match '{query}'.",
                    "data": {"query": query, "notes": []},
                }
            return {
                "success": True, "server": self.label, "tool": tool_name,
                "message": f"Notes matching '{query}':\n" + "\n".join(self._fmt(n) for n in found),
                "data": {"query": query, "notes": found},
            }

        return {"error": True, "message": f"Unknown notes tool '{tool_name}'."}
