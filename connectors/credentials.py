#!/usr/bin/env python3
"""Credential storage for connectors — one place, one rule.

Rule: environment variables win, ``agent_config.json`` -> ``"mcp_api_keys"``
is the fallback. Keys are stored locally only, never logged, never sent
anywhere except to the service they belong to.

This is the same storage the old MCP client used, so keys users already
saved keep working unchanged.
"""

import json
import os
from typing import List, Optional

from core.diagnostics import get_logger

logger = get_logger("connectors.credentials")

# Canonical env var names per service key (first match wins).
ENV_VAR_MAP = {
    "cloud_brain": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
    "cloud_openai": ["OPENAI_API_KEY"],
    "cloud_anthropic": ["ANTHROPIC_API_KEY"],
    "runway_video": ["RUNWAY_API_KEY", "RUNWAYML_API_KEY"],
    "elevenlabs_audio": ["ELEVENLABS_API_KEY", "ELEVEN_LABS_API_KEY"],
    "google_workspace": ["GOOGLE_WORKSPACE_API_KEY", "GOOGLE_API_KEY", "GDRIVE_API_KEY"],
    "openweather": ["OPENWEATHER_API_KEY", "OPEN_WEATHER_API_KEY"],
}


def get_credential(service_key: str, env_vars: List[str], base_dir: str) -> Optional[str]:
    """Return the stored credential for a service, or None."""
    for env_name in env_vars or []:
        val = os.environ.get(env_name)
        if val and val.strip():
            return val.strip()

    config_path = os.path.join(base_dir, "agent_config.json")
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            keys = cfg.get("mcp_api_keys", {})
            if isinstance(keys, dict) and service_key in keys:
                val = keys[service_key]
                if val and str(val).strip():
                    return str(val).strip()
        except Exception as e:
            logger.error(f"Error reading mcp_api_keys from agent_config.json: {e}")
    return None


def save_credential(service_key: str, key_val: str, base_dir: str) -> bool:
    """Store a credential in agent_config.json -> ``mcp_api_keys``.

    Returns True on success. Also mirrors the value into os.environ for
    the process lifetime so callers that read env vars see it immediately.
    """
    config_path = os.path.join(base_dir, "agent_config.json")
    cfg = {}
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            cfg = {}

    if "mcp_api_keys" not in cfg or not isinstance(cfg["mcp_api_keys"], dict):
        cfg["mcp_api_keys"] = {}

    clean_val = key_val.strip()
    cfg["mcp_api_keys"][service_key] = clean_val

    try:
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        for env_name in ENV_VAR_MAP.get(service_key, []):
            os.environ[env_name] = clean_val
        return True
    except Exception as e:
        logger.error(f"Failed to save API key for '{service_key}': {e}")
        return False
