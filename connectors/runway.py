#!/usr/bin/env python3
"""Runway Gen-3 video connector — direct Runway REST API.

Moved here from the old MCP client: this was never an MCP server, it is a
plain REST wrapper, and it now lives with the other connectors where it
belongs. Behavior and messages are unchanged; API keys still come from
``RUNWAY_API_KEY`` / ``RUNWAYML_API_KEY`` or ``agent_config.json``.
"""

import json
import urllib.error
import urllib.request
from typing import Any, Dict

from connectors.base import BaseConnector


class RunwayVideoConnector(BaseConnector):
    name = "runway_video"
    label = "Runway Gen-3 Video"
    category = "Video & Media"
    description = "Generates cinematic AI video clips via Runway Gen-3. Needs a Runway API key."
    api_key_env = ["RUNWAY_API_KEY", "RUNWAYML_API_KEY"]
    tools = [
        {
            "name": "generate_video",
            "description": "Generates AI video clip from text prompt using Runway Gen-3.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "description": "Visual prompt describing video scene."},
                    "duration_sec": {"type": "integer", "description": "Duration in seconds (5 or 10).", "default": 5},
                    "aspect_ratio": {"type": "string", "description": "Aspect ratio (16:9 or 9:16).", "default": "16:9"},
                },
                "required": ["prompt"],
            },
        },
        {
            "name": "extend_video",
            "description": "Extends existing Runway video clip by N seconds.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "video_id": {"type": "string", "description": "Target video ID to extend."},
                    "extension_prompt": {"type": "string", "description": "Prompt for new continuation scene."},
                },
                "required": ["video_id", "extension_prompt"],
            },
        },
    ]

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        api_key = self.get_api_key()
        if not api_key:
            return self.needs_key_message()

        if tool_name == "extend_video":
            return {
                "error": True,
                "message": "Runway video extension is not wired to the Runway API yet — "
                "generate_video works; extend_video is declared but unimplemented.",
            }

        prompt = arguments.get("prompt", "a cinematic motion clip")
        duration = arguments.get("duration_sec", 5)
        aspect = arguments.get("aspect_ratio", "16:9")
        req_url = "https://api.dev.runwayml.com/v1/image_to_video"
        payload = {
            "promptText": prompt,
            "model": "gen3a_turbo",
            "duration": duration if isinstance(duration, int) else 5,
            "ratio": aspect if aspect in ("16:9", "9:16", "1:1") else "16:9",
        }
        try:
            req_data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                req_url,
                data=req_data,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "X-Runway-Version": "2024-11-06",
                    "User-Agent": "LUMIN-Connector/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                task_id = data.get("id") or data.get("uuid") or "rwy_gen3_live"
                return {
                    "success": True,
                    "server": "Runway Gen-3 Video MCP",
                    "tool": tool_name,
                    "message": "🎬 [RUNWAY MCP CLIENT] Task submitted to Runway Gen-3 engine!",
                    "data": {
                        "task_id": task_id,
                        "prompt": prompt,
                        "status": data.get("status", "PENDING"),
                        "aspect_ratio": aspect,
                        "duration": f"{duration}s",
                        "raw_response": data,
                    },
                }
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")
            return {
                "error": True,
                "server": "Runway Gen-3 Video MCP",
                "message": f"❌ [RUNWAY MCP API ERROR] HTTP {e.code} ({e.reason}): {err_body[:200]}. Please check your Runway API key and account quota.",
            }
        except Exception as e:
            return {
                "error": True,
                "server": "Runway Gen-3 Video MCP",
                "message": f"❌ [RUNWAY MCP NETWORK ERROR] Failed to reach Runway API at {req_url}: {e}",
            }
