#!/usr/bin/env python3
"""ElevenLabs voice connector — direct ElevenLabs REST API.

Moved here from the old MCP client: this was never an MCP server, it is a
plain REST wrapper. Behavior and messages are unchanged; API keys still
come from ``ELEVENLABS_API_KEY`` or ``agent_config.json``.
"""

import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict

from connectors.base import BaseConnector


class ElevenLabsAudioConnector(BaseConnector):
    name = "elevenlabs_audio"
    label = "ElevenLabs Voice"
    category = "Voice & Audio"
    description = "Ultra-realistic voice synthesis and sound effects via ElevenLabs. Needs an ElevenLabs API key."
    api_key_env = ["ELEVENLABS_API_KEY", "ELEVEN_LABS_API_KEY"]
    tools = [
        {
            "name": "synthesize_speech",
            "description": "Synthesizes emotive human speech with specified voice ID.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Script text to speak."},
                    "voice_id": {"type": "string", "description": "Target voice model ID.", "default": "21m00Tcm4TlvDq8ikWAM"},
                },
                "required": ["text"],
            },
        },
        {
            "name": "generate_sound_effect",
            "description": "Creates custom studio sound effects from text descriptions.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "description": {"type": "string", "description": "Sound effect description (e.g. futuristic laser blast)."},
                },
            },
        },
    ]

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        api_key = self.get_api_key()
        if not api_key:
            return self.needs_key_message()

        text = arguments.get("text") or arguments.get("description", "Hello from LUMIN agent")
        voice_id = arguments.get("voice_id", "21m00Tcm4TlvDq8ikWAM")
        req_url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
        payload = {
            "text": text,
            "model_id": "eleven_monolingual_v1",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        }
        try:
            req_data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                req_url,
                data=req_data,
                headers={
                    "xi-api-key": api_key,
                    "Content-Type": "application/json",
                    "Accept": "audio/mpeg",
                    "User-Agent": "LUMIN-Connector/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                audio_bytes = resp.read()
                out_path = os.path.join(self.base_dir, "elevenlabs_speech.mp3")
                with open(out_path, "wb") as f:
                    f.write(audio_bytes)
                return {
                    "success": True,
                    "server": "ElevenLabs Voice MCP",
                    "tool": tool_name,
                    "message": f"🎙️ [ELEVENLABS MCP CLIENT] Speech synthesized & saved ({len(audio_bytes)} bytes)!",
                    "data": {
                        "script": text,
                        "voice_id": voice_id,
                        "file_saved": out_path,
                        "bytes": len(audio_bytes),
                    },
                }
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")
            return {
                "error": True,
                "server": "ElevenLabs Voice MCP",
                "message": f"❌ [ELEVENLABS API ERROR] HTTP {e.code} ({e.reason}): {err_body[:200]}. Check your xi-api-key.",
            }
        except Exception as e:
            return {
                "error": True,
                "server": "ElevenLabs Voice MCP",
                "message": f"❌ [ELEVENLABS NETWORK ERROR] Failed to synthesize audio: {e}",
            }
