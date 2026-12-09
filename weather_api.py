"""WeatherAPI.com client dùng chung cho các phần 01–04."""

import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().with_name(".env")
WEATHER_API_URL = "https://api.weatherapi.com/v1"
CITY_ALIASES = {
    "hà nội": "Hanoi",
    "hải phòng": "Haiphong",
    "hồ chí minh": "Ho Chi Minh City",
    "tp. hồ chí minh": "Ho Chi Minh City",
    "đà nẵng": "Danang",
}


class WeatherAPIError(RuntimeError):
    """Lỗi cấu hình hoặc lỗi dịch vụ thời tiết có thể trả về cho client."""


def fetch_weather(city: str, *, forecast: bool = False) -> dict:
    """Lấy dữ liệu hiện tại, hoặc dự báo 3 ngày tính từ hôm nay."""
    city = city.strip()
    if not city:
        raise WeatherAPIError("Cần nhập tên thành phố.")

    key = os.getenv("WEATHERAPI_KEY") or dotenv_values(
        ENV_FILE, encoding="utf-8-sig"
    ).get("WEATHERAPI_KEY")
    if not key:
        raise WeatherAPIError("Thêm WEATHERAPI_KEY vào .env ở gốc repo.")

    params = {"key": key, "q": CITY_ALIASES.get(city.casefold(), city), "lang": "vi"}
    endpoint = "current.json"
    if forecast:
        endpoint = "forecast.json"
        params["days"] = "3"

    try:
        with urlopen(f"{WEATHER_API_URL}/{endpoint}?{urlencode(params)}", timeout=15) as response:
            return json.load(response)
    except HTTPError as exc:
        # URL chứa API key. Chỉ hiển thị trạng thái HTTP và mã lỗi công khai.
        try:
            with exc:
                error_code = json.load(exc).get("error", {}).get("code")
        except (OSError, ValueError, AttributeError):
            error_code = None
        if error_code == 1006:
            raise WeatherAPIError(f"WeatherAPI không tìm thấy thành phố {city}.") from None
        raise WeatherAPIError(f"WeatherAPI trả lỗi HTTP {exc.code}.") from None
    except (URLError, TimeoutError):
        raise WeatherAPIError("Không kết nối được với WeatherAPI.") from None
    except ValueError:
        raise WeatherAPIError("WeatherAPI trả dữ liệu JSON không hợp lệ.") from None


def current_weather_text(city: str) -> str:
    """Định dạng chuỗi get_weather cho các MCP client hiện có."""
    try:
        data = fetch_weather(city)["current"]
    except WeatherAPIError as exc:
        return f"{city}: {exc}"
    return f"{city}: {data['temp_c']:g}°C, {data['condition']['text']}"


def forecast_rows(report: dict) -> list[dict[str, str]]:
    """Các trường dự báo dùng chung cho function calling và MCP."""
    return [
        {
            "ngày": item["date"],
            "nhiệt_độ": f"{item['day']['mintemp_c']:g}°C - {item['day']['maxtemp_c']:g}°C",
            "thời_tiết": item["day"]["condition"]["text"],
            "độ_ẩm": f"{item['day']['avghumidity']:g}%",
            "khả_năng_mưa": f"{item['day']['daily_chance_of_rain']}%",
        }
        for item in report["forecast"]["forecastday"]
    ]
