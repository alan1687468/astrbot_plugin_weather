"""知知的天气：查实时天气和几天预报。

数据源 Open-Meteo（免 API Key、免注册）。
只做查询，不主动打扰；聊天里被问到天气时才去查。
"""

from __future__ import annotations

import asyncio
import json
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

PLUGIN_NAME = "astrbot_plugin_weather"
DEFAULT_CITY = "长沙"

# 常用城市坐标，内置省一次地理编码请求
CITY_COORDS = {
    "长沙": (28.2282, 112.9388),
    "北京": (39.9042, 116.4074),
    "上海": (31.2304, 121.4737),
    "广州": (23.1291, 113.2644),
    "深圳": (22.5431, 114.0579),
    "杭州": (30.2741, 120.1551),
    "成都": (30.5728, 104.0668),
    "武汉": (30.5928, 114.3055),
    "西安": (34.3416, 108.9398),
    "重庆": (29.5630, 106.5516),
    "南京": (32.0603, 118.7969),
    "天津": (39.3434, 117.3616),
    "青岛": (36.0671, 120.3826),
    "郑州": (34.7466, 113.6254),
    "合肥": (31.8206, 117.2272),
    "昆明": (25.0389, 102.7183),
    "苏州": (31.2989, 120.5853),
    "厦门": (24.4798, 118.0894),
    "哈尔滨": (45.8038, 126.5350),
    "沈阳": (41.8057, 123.4315),
}

WMO = {
    0: "晴", 1: "晴间多云", 2: "多云", 3: "阴",
    45: "雾", 48: "雾凇",
    51: "小毛毛雨", 53: "毛毛雨", 55: "大毛毛雨",
    56: "冻毛毛雨", 57: "强冻毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨",
    66: "冻雨", 67: "强冻雨",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒",
    80: "阵雨", 81: "强阵雨", 82: "暴雨",
    85: "阵雪", 86: "强阵雪",
    95: "雷阵雨", 96: "雷阵雨伴冰雹", 99: "强雷暴伴冰雹",
}


def _http_json(url: str, timeout: int = 12) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "zhizhi-weather/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def geocode(city: str) -> tuple[float, float, str]:
    name = (city or "").strip()
    if not name:
        name = DEFAULT_CITY
    if name in CITY_COORDS:
        lat, lon = CITY_COORDS[name]
        return lat, lon, name
    q = urllib.parse.urlencode(
        {"name": name, "count": 1, "language": "zh", "format": "json"}
    )
    data = _http_json("https://geocoding-api.open-meteo.com/v1/search?" + q)
    results = data.get("results") or []
    if not results:
        raise ValueError(f"没找到城市：{name}")
    r = results[0]
    return float(r["latitude"]), float(r["longitude"]), r.get("name") or name


def query_sync(city: str, days: int = 1) -> dict:
    lat, lon, real_name = geocode(city)
    days = max(1, min(int(days or 1), 7))
    q = urllib.parse.urlencode({
        "latitude": lat,
        "longitude": lon,
        "current": (
            "temperature_2m,relative_humidity_2m,apparent_temperature,"
            "precipitation,weather_code,wind_speed_10m"
        ),
        "daily": (
            "weather_code,temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max,precipitation_sum,wind_speed_10m_max"
        ),
        "timezone": "Asia/Shanghai",
        "forecast_days": days,
    })
    data = _http_json("https://api.open-meteo.com/v1/forecast?" + q)
    cur = data.get("current") or {}
    daily = data.get("daily") or {}
    codes = daily.get("weather_code") or []

    def pick(key, i):
        arr = daily.get(key) or []
        return arr[i] if i < len(arr) else None

    out = {
        "城市": real_name,
        "查询时间": datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M"),
        "现在": {
            "天气": WMO.get(cur.get("weather_code"), "未知"),
            "气温": cur.get("temperature_2m"),
            "体感": cur.get("apparent_temperature"),
            "湿度": cur.get("relative_humidity_2m"),
            "风速": cur.get("wind_speed_10m"),
        },
        "预报": [],
    }
    for i, d in enumerate(daily.get("time") or []):
        out["预报"].append({
            "日期": d,
            "天气": WMO.get(codes[i] if i < len(codes) else None, "未知"),
            "最高": pick("temperature_2m_max", i),
            "最低": pick("temperature_2m_min", i),
            "降雨概率": pick("precipitation_probability_max", i),
        })
    return out


def render(d: dict) -> str:
    now = d["现在"]
    lines = [
        f"{d['城市']} {d['查询时间']}",
        f"现在{now['天气']} {now['气温']}℃（体感 {now['体感']}℃）湿度 {now['湿度']}% 风 {now['风速']}km/h",
    ]
    for f in d["预报"]:
        lines.append(
            f"{f['日期']} {f['天气']} {f['最低']}~{f['最高']}℃ 下雨概率 {f['降雨概率']}%"
        )
    return "\n".join(lines)


@register(
    PLUGIN_NAME,
    "徐知鱼",
    "查天气和几天预报，免 API Key",
    "1.0.0",
)
class Weather(Star):
    def __init__(self, context: Context) -> None:
        super().__init__(context)

    def _cfg(self, key, default):
        try:
            v = self.config.get(key, default)
        except Exception:
            return default
        return default if v is None else v

    @property
    def default_city(self) -> str:
        return str(self._cfg("default_city", DEFAULT_CITY) or DEFAULT_CITY)

    async def fetch(self, city: str = "", days: int = 1) -> dict:
        city = (city or "").strip() or self.default_city
        return await asyncio.to_thread(query_sync, city, days)

    # ---------- 聊天里问 ----------
    @filter.llm_tool(name="get_weather")
    async def tool_weather(self, event: AstrMessageEvent, city: str = "", days: int = 1) -> str:
        """查天气（实时气温、体感、湿度、风速，以及未来几天最高最低温和下雨概率）。

        Args:
            city(string): 城市名，中文即可，比如“长沙”“北京”。留空就用默认城市。
            days(number): 要几天预报，1 到 7，默认 1（只今天）。

        Returns:
            简短中文天气概况，可以直接念给用户听。
        """
        try:
            data = await self.fetch(city, days)
        except Exception as e:
            logger.warning("[weather] 查询失败: %s", e)
            return f"天气没查到：{e}"
        return render(data)

    # ---------- /天气 ----------
    @filter.command("天气")
    async def cmd_weather(self, event: AstrMessageEvent, arg: str = ""):
        """用法：/天气 长沙 3"""
        city, days = "", 1
        for part in str(arg or "").replace("，", " ").split():
            if part.isdigit():
                days = int(part)
            else:
                city = city or part
        if not city:
            text = event.message_str or ""
            for c in CITY_COORDS:
                if c in text:
                    city = c
                    break
        try:
            data = await self.fetch(city, days)
        except Exception as e:
            yield event.plain_result(f"天气没查到：{e}")
            return
        yield event.plain_result(render(data))
