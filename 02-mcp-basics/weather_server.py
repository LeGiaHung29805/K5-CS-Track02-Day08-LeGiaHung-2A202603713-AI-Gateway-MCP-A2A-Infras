"""MCP server công bố `get_weather` và `get_forecast` dùng WeatherAPI.com.

Khác với function calling: tool nằm ở một server ĐỘC LẬP. Server tự "khai
báo" tool của mình; bất kỳ MCP client nào (Claude Code, Claude Desktop,
Cursor, hoặc weather_client.py) cũng cắm vào dùng được mà không cần biết
code bên trong.

Schema của tool được TỰ ĐỘNG sinh ra từ type hints + docstring.

Chạy trực tiếp:
    pip install -r ../requirements.txt
    Thêm WEATHERAPI_KEY vào .env ở gốc repo.
    python weather_server.py

Đăng ký với Claude Code (làm 1 lần, dùng mãi):
    claude mcp add weather -- python /đường/dẫn/tới/weather_server.py
"""
import sys
from pathlib import Path

from mcp.server.mcpserver import MCPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from weather_api import WeatherAPIError, current_weather_text, fetch_weather, forecast_rows

mcp = MCPServer("weather")


@mcp.tool()
def get_weather(city: str) -> str:
    """Lấy thời tiết hiện tại của một thành phố."""
    return current_weather_text(city)


@mcp.tool()
def get_forecast(city: str) -> str:
    """Lấy dự báo 3 ngày tính từ hôm nay từ WeatherAPI.com."""
    try:
        data = fetch_weather(city, forecast=True)
    except WeatherAPIError as exc:
        return f"{city}: {exc}"

    lines = [f"Dự báo cho {city} (WeatherAPI.com)"]
    for row in forecast_rows(data):
        lines.append(
            f"{row['ngày']} — {row['thời_tiết']}, {row['nhiệt_độ']}, "
            f"độ ẩm {row['độ_ẩm']}, khả năng mưa {row['khả_năng_mưa']}"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    mcp.run()  # mặc định chạy qua stdio
