
"""
Minh họa FUNCTION CALLING thuần với Google Gemini SDK.

Tools:
    - get_weather: Lấy thời tiết hiện tại.
    - get_forecast: Dự báo thời tiết 3 ngày tính từ hôm nay.

Model chỉ QUYẾT ĐỊNH gọi tool nào.
App chịu trách nhiệm THỰC THI tool.

Cách chạy từ thư mục gốc repo:
    python -m pip install -r requirements.txt
    Thêm GEMINI_API_KEY và WEATHERAPI_KEY vào .env ở thư mục gốc repo.
    python ./01-function-calling/weather_function_calling.py
"""

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from weather_api import WeatherAPIError, fetch_weather, forecast_rows


# =========================================================
# 1. KHỞI TẠO GEMINI CLIENT
# =========================================================

load_dotenv(REPO_ROOT / ".env", encoding="utf-8-sig")
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

MODEL = "gemini-3.5-flash-lite"

SYSTEM_INSTRUCTION = (
    "Bạn là trợ lý thời tiết thân thiện, trả lời bằng tiếng Việt tự nhiên. "
    "Dùng emoji phù hợp (🌧️ 🌤️ 💨 💧). "
    "Tóm tắt ngắn gọn, dễ hiểu và đưa ra lời khuyên thực tế "
    "(ví dụ: mang ô, mặc áo mỏng, ...). "
    "Sử dụng get_weather khi người dùng hỏi thời tiết hiện tại. "
    "Sử dụng get_forecast khi người dùng hỏi dự báo thời tiết. "
    "Có thể sử dụng cả hai công cụ nếu cần thiết. "
    "Không tự bịa dữ liệu thời tiết. "
    "Nêu nguồn WeatherAPI.com và dùng đúng các ngày do công cụ trả về. "
    "Dự báo 3 ngày bao gồm cả hôm nay. Nếu công cụ trả lỗi, báo lỗi cho người dùng."
)


# =========================================================
# 2. ĐỊNH NGHĨA SCHEMA CỦA TOOLS
# =========================================================

get_weather_declaration = types.FunctionDeclaration(
    name="get_weather",
    description="Lấy thời tiết hiện tại của một thành phố",
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "city": types.Schema(
                type=types.Type.STRING,
                description="Tên thành phố",
                enum=["Hà Nội", "Hồ Chí Minh", "Đà Nẵng"],
            )
        },
        required=["city"],
    ),
)


get_forecast_declaration = types.FunctionDeclaration(
    name="get_forecast",
    description=(
        "Lấy dự báo thời tiết 3 ngày tính từ hôm nay "
        "của một thành phố. Bao gồm nhiệt độ, "
        "tình trạng thời tiết, độ ẩm và khả năng mưa."
    ),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "city": types.Schema(
                type=types.Type.STRING,
                description="Tên thành phố",
                enum=["Hà Nội", "Hồ Chí Minh", "Đà Nẵng"],
            )
        },
        required=["city"],
    ),
)


# Đăng ký cả hai tool sau khi đã định nghĩa schema

TOOLS = [
    types.Tool(
        function_declarations=[
            get_weather_declaration,
            get_forecast_declaration,
        ]
    )
]


# =========================================================
# 3. FUNCTION GET_WEATHER
# =========================================================

def get_weather(city: str) -> str:
    """Trả về thời tiết hiện tại từ WeatherAPI.com."""
    try:
        data = fetch_weather(city)["current"]
    except WeatherAPIError as exc:
        return json.dumps({"city": city, "error": str(exc)}, ensure_ascii=False)

    return json.dumps(
        {
            "city": city,
            "source": "WeatherAPI.com",
            "nhiệt_độ": f"{data['temp_c']:g}°C",
            "thời_tiết": data["condition"]["text"],
            "độ_ẩm": f"{data['humidity']}%",
            "gió": {
                "hướng": data["wind_dir"],
                "tốc_độ": f"{data['wind_kph']:g} km/h",
            },
        },
        ensure_ascii=False,
    )


# =========================================================
# 4. FUNCTION GET_FORECAST
# =========================================================

def get_forecast(city: str) -> str:
    """Trả về dự báo 3 ngày của WeatherAPI.com, gồm hôm nay."""
    try:
        data = fetch_weather(city, forecast=True)
    except WeatherAPIError as exc:
        return json.dumps({"city": city, "error": str(exc)}, ensure_ascii=False)

    return json.dumps(
        {"city": city, "source": "WeatherAPI.com", "forecast": forecast_rows(data)},
        ensure_ascii=False,
    )


# =========================================================
# 5. TOOL REGISTRY
# =========================================================

# Ánh xạ tên tool mà model yêu cầu với function Python thực tế

TOOL_REGISTRY = {
    "get_weather": get_weather,
    "get_forecast": get_forecast,
}


# =========================================================
# 6. FUNCTION CALLING LOOP
# =========================================================

def run(prompt: str) -> str:
    """
    Gửi prompt tới Gemini.
    Xử lý các yêu cầu function calling.
    Trả về câu trả lời cuối cùng.
    """

    contents: list[types.Content] = [
        types.Content(
            role="user",
            parts=[
                types.Part.from_text(text=prompt)
            ],
        )
    ]

    config = types.GenerateContentConfig(
        tools=TOOLS,
        system_instruction=SYSTEM_INSTRUCTION,
    )

    # Gọi model lần đầu tiên
    # Model quyết định có cần sử dụng tool hay không

    resp = client.models.generate_content(
        model=MODEL,
        contents=contents,
        config=config,
    )

    # Giới hạn số vòng gọi tool để tránh vòng lặp vô hạn

    max_iterations = 10
    iteration = 0

    while resp.function_calls:

        iteration += 1

        if iteration > max_iterations:
            return "Đã vượt quá số vòng gọi công cụ cho phép."

        print(f"\n--- Function Calling Round {iteration} ---")

        # Thêm phản hồi của model vào lịch sử hội thoại

        contents.append(resp.candidates[0].content)

        function_responses = []

        # Duyệt qua tất cả tool mà model yêu cầu

        for fc in resp.function_calls:

            print(f"  [model yêu cầu] {fc.name}({fc.args})")

            # Kiểm tra tool có tồn tại trong registry không

            if fc.name not in TOOL_REGISTRY:

                result = json.dumps(
                    {
                        "error": f"Tool {fc.name} không tồn tại"
                    },
                    ensure_ascii=False,
                )

            else:

                # App thực thi function tương ứng
                # Gemini không trực tiếp chạy function

                try:
                    result = TOOL_REGISTRY[fc.name](**(fc.args or {}))

                except Exception as e:
                    result = json.dumps(
                        {
                            "error": str(e)
                        },
                        ensure_ascii=False,
                    )

            print(f"  [app thực thi] -> {result}")

            # Đóng gói kết quả thực thi để trả lại model

            function_responses.append(
                types.Part.from_function_response(
                    name=fc.name,
                    response={"result": json.loads(result)},
                )
            )

        # Thêm kết quả tool vào lịch sử hội thoại

        contents.append(
            types.Content(
                role="user",
                parts=function_responses,
            )
        )

        # Gửi kết quả tool trở lại Gemini
        # Model có thể tiếp tục gọi tool hoặc trả lời người dùng

        resp = client.models.generate_content(
            model=MODEL,
            contents=contents,
            config=config,
        )

    # Khi model không yêu cầu gọi thêm tool
    # Trả về câu trả lời cuối cùng

    return resp.text or "Không nhận được câu trả lời từ model."


# =========================================================
# 7. CHẠY CHƯƠNG TRÌNH
# =========================================================

if __name__ == "__main__":

    question = (
        "Thời tiết hiện tại và dự báo 3 ngày tính từ hôm nay "
        "của Hà Nội, Hồ Chí Minh và Đà Nẵng như thế nào?"
    )

    print("=" * 60)
    print("GEMINI FUNCTION CALLING DEMO")
    print("=" * 60)

    print(f"\nUser: {question}\n")

    answer = run(question)

    print("\n" + "=" * 60)
    print("FINAL ANSWER")
    print("=" * 60)

    print(answer)
