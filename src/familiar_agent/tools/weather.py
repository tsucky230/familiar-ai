"""Weather tool — Open-Meteo (free, no API key required)."""

from __future__ import annotations

import asyncio
import json
import logging
import urllib.request
from urllib.parse import urlencode

logger = logging.getLogger(__name__)

_WMO_CODE: dict[int, str] = {
    0: "快晴", 1: "晴れ", 2: "一部曇り", 3: "曇り",
    45: "霧", 48: "霧",
    51: "霧雨（弱）", 53: "霧雨", 55: "霧雨（強）",
    61: "雨（弱）", 63: "雨", 65: "雨（強）",
    71: "雪（弱）", 73: "雪", 75: "雪（強）", 77: "霰",
    80: "にわか雨（弱）", 81: "にわか雨", 82: "にわか雨（強）",
    85: "にわか雪", 86: "にわか雪（強）",
    95: "雷雨", 96: "雷雨（強）", 99: "雷雨（激しい）",
}

_WEEKDAYS = ["月", "火", "水", "木", "金", "土", "日"]


def _wmo(code: int) -> str:
    return _WMO_CODE.get(code, f"不明({code})")


def _fetch_weather_sync(lat: float, lon: float, city: str) -> str:
    params = urlencode({
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,weathercode,windspeed_10m,relative_humidity_2m",
        "daily": "weathercode,temperature_2m_max,temperature_2m_min,precipitation_sum",
        "timezone": "Asia/Tokyo",
        "forecast_days": 4,
    })
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    with urllib.request.urlopen(url, timeout=10) as resp:
        data = json.loads(resp.read())

    cur = data["current"]
    daily = data["daily"]

    lines = [
        f"【{city}の天気】",
        f"現在: {_wmo(cur['weathercode'])} {cur['temperature_2m']}°C "
        f"湿度{cur['relative_humidity_2m']}% 風速{cur['windspeed_10m']}km/h",
        "",
        "予報:",
    ]
    from datetime import date as _date
    today = _date.today()
    for i, d in enumerate(daily["time"]):
        dt = _date.fromisoformat(d)
        label = "今日" if i == 0 else "明日" if i == 1 else f"{_WEEKDAYS[dt.weekday()]}曜"
        hi = daily["temperature_2m_max"][i]
        lo = daily["temperature_2m_min"][i]
        rain = daily["precipitation_sum"][i]
        sky = _wmo(daily["weathercode"][i])
        lines.append(f"  {label}({d[5:]}): {sky} 最高{hi}°C 最低{lo}°C 降水{rain}mm")

    return "\n".join(lines)


class WeatherTool:
    def __init__(self, lat: float, lon: float, city: str) -> None:
        self.lat = lat
        self.lon = lon
        self.city = city

    def get_tool_definitions(self) -> list[dict]:
        return [
            {
                "name": "get_weather",
                "description": (
                    f"Get current weather and 4-day forecast for {self.city}. "
                    "Returns temperature, weather condition, humidity, wind, and precipitation."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                },
            }
        ]

    async def call(self, tool_name: str, tool_input: dict) -> tuple[str, None]:
        if tool_name == "get_weather":
            try:
                result = await asyncio.to_thread(
                    _fetch_weather_sync, self.lat, self.lon, self.city
                )
                return result, None
            except Exception as e:
                return f"天気取得失敗: {e}", None
        return f"Unknown tool: {tool_name}", None
