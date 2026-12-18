#!/usr/bin/env python3
"""Weather connector — Open-Meteo (free, no API key needed).

Example connector #1: a plain public HTTP API with no credentials.
Proves the "no key required" pattern.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict

from connectors.base import BaseConnector

WEATHER_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog", 51: "Light drizzle",
    53: "Moderate drizzle", 55: "Dense drizzle", 56: "Light freezing drizzle",
    57: "Dense freezing drizzle", 61: "Slight rain", 63: "Moderate rain",
    65: "Heavy rain", 66: "Light freezing rain", 67: "Heavy freezing rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow",
    77: "Snow grains", 80: "Slight rain showers", 81: "Moderate rain showers",
    82: "Violent rain showers", 85: "Slight snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


class WeatherConnector(BaseConnector):
    name = "weather"
    label = "Open-Meteo Weather"
    category = "Weather"
    description = "Current weather and forecasts for any latitude/longitude. Free, no API key."
    api_key_env = []
    tools = [
        {
            "name": "geocode_place",
            "description": "Turn a place name (city, town) into latitude/longitude using Open-Meteo's free geocoder. Use this first when the user names a place instead of coordinates.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "place": {"type": "string", "description": "Place name, e.g. 'Denver, CO'."},
                },
                "required": ["place"],
            },
        },
        {
            "name": "get_current_weather",
            "description": "Current temperature, feels-like temperature, wind, humidity, and conditions at a latitude/longitude.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "latitude": {"type": "number", "description": "Latitude, e.g. 39.74 for Denver."},
                    "longitude": {"type": "number", "description": "Longitude, e.g. -104.99 for Denver."},
                    "place": {"type": "string", "description": "Optional place name for display."},
                },
                "required": ["latitude", "longitude"],
            },
        },
        {
            "name": "get_forecast",
            "description": "Daily high/low temperatures and conditions for the next N days.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "latitude": {"type": "number", "description": "Latitude."},
                    "longitude": {"type": "number", "description": "Longitude."},
                    "days": {"type": "integer", "description": "Days ahead (1-7).", "default": 3},
                    "place": {"type": "string", "description": "Optional place name for display."},
                },
                "required": ["latitude", "longitude"],
            },
        },
    ]

    def _fetch(self, url: str) -> Dict[str, Any]:
        req = urllib.request.Request(
            url, headers={"User-Agent": "LUMIN-Connector/1.0"}, method="GET"
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name == "geocode_place":
            place = str(arguments.get("place") or "").strip()
            if not place:
                return {"error": True, "message": "Geocoding needs a place name."}
            params = urllib.parse.urlencode(
                {"name": place, "count": 1, "language": "en", "format": "json"}
            )
            try:
                data = self._fetch(
                    f"https://geocoding-api.open-meteo.com/v1/search?{params}"
                )
            except urllib.error.HTTPError as e:
                return {"error": True, "message": f"Geocoding API error: HTTP {e.code}."}
            except Exception as e:
                return {"error": True, "message": "Could not reach the geocoding service."}
            results = data.get("results") or []
            if not results:
                return {"error": True, "message": f"Could not find a place called '{place}'."}
            best = results[0]
            name = best.get("name", place)
            admin = best.get("admin1")
            country = best.get("country")
            display = ", ".join(p for p in (name, admin, country) if p)
            return {
                "success": True,
                "server": self.label,
                "tool": tool_name,
                "message": f"Found {display} at {best['latitude']}, {best['longitude']}.",
                "data": {
                    "place": display,
                    "latitude": best["latitude"],
                    "longitude": best["longitude"],
                },
            }

        try:
            lat = float(arguments["latitude"])
            lon = float(arguments["longitude"])
        except (KeyError, TypeError, ValueError):
            return {"error": True, "message": "Weather needs a latitude and longitude (numbers)."}

        place = arguments.get("place") or f"{lat}, {lon}"

        if tool_name == "get_current_weather":
            url = (
                "https://api.open-meteo.com/v1/forecast?"
                f"latitude={lat}&longitude={lon}&current=temperature_2m,"
                # NOTE: the Open-Meteo `current` variable is `apparent_temperature`
                # (no `_2m` suffix). `apparent_temperature_2m` is not a valid
                # current variable and the API rejects the whole request with
                # HTTP 400 (Dec 16, 2026 live failure: "Invalid value ... from
                # invalid String value apparent_temperature_2m").
                "apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code"
                "&temperature_unit=fahrenheit&wind_speed_unit=mph"
            )
            try:
                data = self._fetch(url)
            except urllib.error.HTTPError as e:
                return {"error": True, "message": f"Weather API error: HTTP {e.code}."}
            except Exception as e:
                return {"error": True, "message": "Could not reach the weather service."}
            cur = data.get("current", {})
            code = cur.get("weather_code")
            temp = cur.get("temperature_2m")
            feels = cur.get("apparent_temperature")
            feels_txt = f", feels like {feels}°F" if feels is not None else ""
            return {
                "success": True,
                "server": self.label,
                "tool": tool_name,
                "message": f"Weather for {place}: {temp}°F{feels_txt}, "
                f"{WEATHER_CODES.get(code, 'unknown conditions')}, "
                f"wind {cur.get('wind_speed_10m')} mph, "
                f"humidity {cur.get('relative_humidity_2m')}%.",
                "data": {"place": place, "current": cur},
            }

        if tool_name == "get_forecast":
            days = arguments.get("days", 3)
            try:
                days = max(1, min(7, int(days)))
            except (TypeError, ValueError):
                days = 3
            params = urllib.parse.urlencode({
                "latitude": lat, "longitude": lon,
                "daily": "temperature_2m_max,temperature_2m_min,weather_code",
                "temperature_unit": "fahrenheit", "forecast_days": days,
                "timezone": "auto",
            })
            try:
                data = self._fetch(f"https://api.open-meteo.com/v1/forecast?{params}")
            except urllib.error.HTTPError as e:
                return {"error": True, "message": f"Weather API error: HTTP {e.code}."}
            except Exception as e:
                return {"error": True, "message": "Could not reach the weather service."}
            daily = data.get("daily", {})
            lines = []
            dates = daily.get("time", [])
            for i, date in enumerate(dates):
                hi = daily.get("temperature_2m_max", [None] * len(dates))[i]
                lo = daily.get("temperature_2m_min", [None] * len(dates))[i]
                code = daily.get("weather_code", [None] * len(dates))[i]
                lines.append(f"{date}: {lo}–{hi}°F, {WEATHER_CODES.get(code, 'unknown')}")
            return {
                "success": True,
                "server": self.label,
                "tool": tool_name,
                "message": f"{days}-day forecast for {place}:\n" + "\n".join(lines),
                "data": {"place": place, "daily": daily},
            }

        return {"error": True, "message": f"Unknown weather tool '{tool_name}'."}
