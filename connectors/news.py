#!/usr/bin/env python3
"""News connector — Hacker News public API (free, no API key needed).

Example connector #2: a read-only search over a public API.
Proves the "search an outside service" pattern.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict

from connectors.base import BaseConnector

HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search"
HN_TOP_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
HN_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{}.json"


class NewsConnector(BaseConnector):
    name = "news"
    label = "Hacker News"
    category = "News & Search"
    description = "Search Hacker News stories and list the current top stories. Free, no API key."
    api_key_env = []
    tools = [
        {
            "name": "search_hn",
            "description": "Search Hacker News stories by keyword.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search keywords."},
                    "limit": {"type": "integer", "description": "Max results (1-10).", "default": 5},
                },
                "required": ["query"],
            },
        },
        {
            "name": "top_stories",
            "description": "List the current top Hacker News stories.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max stories (1-10).", "default": 5},
                },
            },
        },
    ]

    def _fetch_json(self, url: str):
        req = urllib.request.Request(
            url, headers={"User-Agent": "LUMIN-Connector/1.0"}, method="GET"
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _fmt(self, item: Dict[str, Any]) -> str:
        title = item.get("title", "Untitled")
        url = item.get("url") or f"https://news.ycombinator.com/item?id={item.get('objectID', '')}"
        points = item.get("points", "?")
        return f"- {title} ({points} pts): {url}"

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        try:
            limit = max(1, min(10, int(arguments.get("limit", 5))))
        except (TypeError, ValueError):
            limit = 5

        if tool_name == "search_hn":
            query = (arguments.get("query") or "").strip()
            if not query:
                return {"error": True, "message": "News search needs a query."}
            url = HN_SEARCH_URL + "?" + urllib.parse.urlencode(
                {"query": query, "hitsPerPage": limit, "tags": "story"}
            )
            try:
                data = self._fetch_json(url)
            except urllib.error.HTTPError as e:
                return {"error": True, "message": f"Hacker News API error: HTTP {e.code}."}
            except Exception as e:
                return {"error": True, "message": f"Could not reach Hacker News: {e}"}
            hits = data.get("hits", [])
            if not hits:
                return {
                    "success": True, "server": self.label, "tool": tool_name,
                    "message": f"No Hacker News stories found for '{query}'.",
                    "data": {"query": query, "stories": []},
                }
            lines = [self._fmt(h) for h in hits]
            return {
                "success": True, "server": self.label, "tool": tool_name,
                "message": f"Top {len(lines)} Hacker News results for '{query}':\n" + "\n".join(lines),
                "data": {"query": query, "stories": hits},
            }

        if tool_name == "top_stories":
            try:
                ids = self._fetch_json(HN_TOP_URL)[:limit]
            except urllib.error.HTTPError as e:
                return {"error": True, "message": f"Hacker News API error: HTTP {e.code}."}
            except Exception as e:
                return {"error": True, "message": f"Could not reach Hacker News: {e}"}
            stories = []
            for item_id in ids:
                try:
                    item = self._fetch_json(HN_ITEM_URL.format(item_id))
                    stories.append(
                        {"title": item.get("title"), "url": item.get("url"),
                         "points": item.get("score"),
                         "objectID": item.get("id")}
                    )
                except Exception:
                    continue
            lines = [self._fmt(s) for s in stories]
            return {
                "success": True, "server": self.label, "tool": tool_name,
                "message": "Top Hacker News stories right now:\n" + "\n".join(lines),
                "data": {"stories": stories},
            }

        return {"error": True, "message": f"Unknown news tool '{tool_name}'."}
