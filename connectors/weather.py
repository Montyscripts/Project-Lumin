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


# US state codes -> names, so a qualifier like "Denver, CO" can match
# a geocoder result whose admin1 is the spelled-out "Colorado".
US_STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}

# Country qualifier spellings -> the country name the geocoder returns.
COUNTRY_ALIASES = {
    "uk": "united kingdom", "gb": "united kingdom",
    "great britain": "united kingdom", "england": "united kingdom",
    "scotland": "united kingdom", "wales": "united kingdom",
    "usa": "united states", "us": "united states",
    "united states of america": "united states", "america": "united states",
    "uae": "united arab emirates",
}


def _norm_place_text(value) -> str:
    return " ".join(str(value or "").strip().lower().replace(".", " ").split())


def _qualifier_matches(qualifier: str, result: Dict[str, Any]) -> bool:
    """True when one qualifier segment ("CO", "Colorado", "UK",
    "France") matches this result's country or admin1 region."""
    q = _norm_place_text(qualifier)
    if not q:
        return False
    country = _norm_place_text(result.get("country"))
    country_code = _norm_place_text(result.get("country_code"))
    admin1 = _norm_place_text(result.get("admin1"))
    if q in (country, country_code):
        return True
    if COUNTRY_ALIASES.get(q) and COUNTRY_ALIASES[q] == country:
        return True
    if q == admin1:
        return True
    state_name = US_STATE_NAMES.get(qualifier.strip().upper())
    if state_name and _norm_place_text(state_name) == admin1:
        return True
    return False


def pick_geocode_result(results, place: str):
    """Choose the geocoder result that actually matches the place the
    user named — not blindly the first hit (Dec 27 deep audit: the
    first-hit rule is how "Reading" could land in the wrong country).

    The place string may carry comma qualifiers ("Reading, UK",
    "Denver, CO"): the first segment is the name, the rest are
    qualifiers. Exact name matches beat partial ones, and a result
    matching a stated country/state qualifier beats one that doesn't.
    Ties keep the API's own relevance order (it ranks by importance),
    so an unqualified name behaves exactly as before.
    """
    if not results:
        return None
    segments = [s.strip() for s in str(place or "").split(",") if s.strip()]
    wanted_name = _norm_place_text(segments[0]) if segments else ""
    qualifiers = segments[1:] if len(segments) > 1 else []

    def score(result):
        total = 0
        name = _norm_place_text(result.get("name"))
        if wanted_name and name == wanted_name:
            total += 100
        elif wanted_name and name.startswith(wanted_name):
            total += 40
        elif wanted_name and wanted_name in name:
            total += 20
        for qual in qualifiers:
            if _qualifier_matches(qual, result):
                total += 60
        return total

    # Stable sort by score descending: equal scores keep API order.
    ranked = sorted(results, key=lambda r: -score(r))
    return ranked[0]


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
                    "days": {"type": "integer", "description": "Days ahead (1-16).", "default": 3},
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
            # Ask for several candidates and pick the one that matches
            # the name + stated qualifiers, instead of trusting the
            # first hit. The geocoder searches on the name segment;
            # comma qualifiers ("Denver, CO") are for ranking, and
            # sending them raw can defeat the name search.
            name_query = place.split(",")[0].strip() or place
            params = urllib.parse.urlencode(
                {"name": name_query, "count": 10, "language": "en", "format": "json"}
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
            best = pick_geocode_result(results, place)
            name = best.get("name", place)
            admin = best.get("admin1")
            country = best.get("country")
            # Never print the same name twice: a country-level result
            # repeats the place as its own country ("Egypt, Egypt")
            # and some cities repeat it as their region. Keep the
            # first occurrence of each distinct part (Dec 27, 2026).
            display_parts = []
            for part in (name, admin, country):
                if part and str(part).strip().lower() not in {
                    str(p).strip().lower() for p in display_parts
                }:
                    display_parts.append(part)
            display = ", ".join(display_parts)
            return {
                "success": True,
                "server": self.label,
                "tool": tool_name,
                "message": f"Found {display} at {best['latitude']}, {best['longitude']}.",
                "data": {
                    "place": display,
                    "name": name,
                    "admin1": admin,
                    "country": country,
                    "timezone": best.get("timezone"),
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
            if temp is None:
                # The service answered without the reading itself —
                # report that honestly instead of printing "None°F"
                # as if it were a temperature.
                return {"error": True, "message": "The weather service returned incomplete data (no current temperature)."}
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
            # Open-Meteo serves at most 16 forecast days. The window
            # used to be silently capped at 7 — a longer ask came back
            # short with no word about it. Now: honor up to the API's
            # real 16, and when the ask is longer than that, SAY the
            # result is capped instead of silently truncating.
            FORECAST_MAX_DAYS = 16
            days = arguments.get("days", 3)
            try:
                days_requested = int(days)
            except (TypeError, ValueError):
                days_requested = 3
            days = max(1, min(FORECAST_MAX_DAYS, days_requested))
            cap_note = ""
            if days_requested > FORECAST_MAX_DAYS:
                cap_note = (
                    f"Note: forecasts only go {FORECAST_MAX_DAYS} days out, "
                    f"so this shows {FORECAST_MAX_DAYS} of the {days_requested} days asked for."
                )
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
            message = f"{days}-day forecast for {place}:\n" + "\n".join(lines)
            if cap_note:
                message += f"\n{cap_note}"
            return {
                "success": True,
                "server": self.label,
                "tool": tool_name,
                "message": message,
                "data": {
                    "place": place,
                    "daily": daily,
                    "days_requested": days_requested,
                    "days_shown": days,
                    "cap_note": cap_note,
                },
            }

        return {"error": True, "message": f"Unknown weather tool '{tool_name}'."}
