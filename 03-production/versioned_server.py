"""MCP Server có Versioning — minh hoạ backward compatibility.

Khi tool thay đổi schema (thêm/bớt tham số, đổi kiểu trả về), client cũ
sẽ bị break nếu không có chiến lược versioning. Ví dụ này minh hoạ 3 kỹ thuật:

  1. Tool mới song song (get_weather_v2) — giữ tool cũ cho client legacy
  2. Tham số optional với default — thêm tính năng mà không break client cũ
  3. Server version trong metadata — client kiểm tra version trước khi gọi

Cách chạy:
    pip install -r ../requirements.txt
    python versioned_server.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from mcp.server.mcpserver import MCPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from weather_api import WeatherAPIError, current_weather_text, fetch_weather

SERVER_VERSION = "2.0.0"

mcp = MCPServer(
    "weather-v2",
    instructions=f"Weather MCP Server v{SERVER_VERSION}. "
    "Hỗ trợ get_weather (v1, backward compat) và get_weather_v2 (chi tiết hơn).",
)

# ── Tool v1 (giữ nguyên cho backward compatibility) ──────────────────
@mcp.tool()
def get_weather(city: str) -> str:
    """[v1] Lấy thời tiết hiện tại — trả chuỗi đơn giản. Deprecated, dùng get_weather_v2."""
    return current_weather_text(city)


# ── Tool v2 (thêm tính năng, không break v1) ─────────────────────────
@mcp.tool()
def get_weather_v2(
    city: str,
    include_forecast: bool = False,
    units: str = "celsius",
) -> str:
    """[v2] Lấy thời tiết chi tiết — JSON, hỗ trợ forecast và đơn vị đo.

    Args:
        city: Tên thành phố (ví dụ: Hanoi, Danang)
        include_forecast: Có trả thêm dự báo 2 ngày tới không (mặc định: False)
        units: Đơn vị nhiệt độ — "celsius" hoặc "fahrenheit" (mặc định: celsius)
    """
    try:
        report = fetch_weather(city, forecast=include_forecast)
    except WeatherAPIError as exc:
        return json.dumps(
            {"city": city, "error": str(exc), "api_version": "2.0"},
            ensure_ascii=False,
        )

    current = report["current"]
    unit_suffix = "f" if units == "fahrenheit" else "c"
    result: dict = {
        "api_version": "2.0",
        "city": city,
        "temp": current[f"temp_{unit_suffix}"],
        "units": units,
        "condition": current["condition"]["text"],
        "humidity": current["humidity"],
        "wind_speed_kmh": current["wind_kph"],
        "timestamp": datetime.fromtimestamp(current["last_updated_epoch"], timezone.utc).isoformat(),
    }
    if include_forecast:
        # Ngày đầu tiên là hôm nay; giao diện v2 trả hai ngày sau hôm nay.
        days = report["forecast"]["forecastday"][1:]
        result["forecast"] = [
            {
                "day": label,
                "temp": item["day"][f"avgtemp_{unit_suffix}"],
                "condition": item["day"]["condition"]["text"],
            }
            for label, item in zip(("tomorrow", "day_after"), days)
        ]

    return json.dumps(result, ensure_ascii=False)


# ── Resource: server metadata (client dùng để kiểm tra version) ──────
@mcp.resource("server://info")
def server_info() -> str:
    """Metadata của server — version, supported tools, deprecation notices."""
    return json.dumps(
        {
            "name": "weather-v2",
            "version": SERVER_VERSION,
            "deprecated_tools": ["get_weather"],
            "migration_guide": "Chuyển từ get_weather sang get_weather_v2. "
            "Tham số 'city' giữ nguyên, thêm include_forecast và units.",
        },
        ensure_ascii=False,
    )


if __name__ == "__main__":
    mcp.run()
