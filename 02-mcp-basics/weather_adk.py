"""Hỏi thời tiết bằng Gemini và Google ADK, qua MCP server của phần 02."""

import argparse
import asyncio
import os
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values
from google.adk.agents import Agent
from google.adk.models import Gemini
from google.adk.runners import InMemoryRunner
from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
from google.genai import errors, types
from mcp import StdioServerParameters

HERE = Path(__file__).resolve().parent
APP_NAME = "weather_mcp_demo"
MODEL = "gemini-3.5-flash-lite"
DEFAULT_PROMPT = "Cho tôi thời tiết hiện tại và dự báo 3 ngày tính từ hôm nay ở Hà Nội."


async def run(prompt: str) -> None:
    env = dotenv_values(HERE.parent / ".env", encoding="utf-8-sig")
    gemini_key = os.getenv("GEMINI_API_KEY") or env.get("GEMINI_API_KEY")
    weather_key = os.getenv("WEATHERAPI_KEY") or env.get("WEATHERAPI_KEY")
    if not gemini_key or not weather_key:
        raise SystemExit("Cần GEMINI_API_KEY và WEATHERAPI_KEY trong .env ở gốc repo.")

    weather_tools = McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=sys.executable,
                args=[str(HERE / "weather_server.py")],
                env={"WEATHERAPI_KEY": weather_key},
            ),
            timeout=20,
        ),
        tool_filter=["get_weather", "get_forecast"],
    )
    async with httpx.AsyncClient(timeout=35) as model_http:
        agent = Agent(
            name="weather",
            model=Gemini(
                model=MODEL,
                client_kwargs={
                    "api_key": gemini_key,
                    "vertexai": False,
                    "http_options": types.HttpOptions(httpx_async_client=model_http),
                },
            ),
            instruction=(
                "Trả lời bằng tiếng Việt. Dùng get_weather cho thời tiết hiện tại "
                "và get_forecast cho dự báo. Dự báo gồm ba ngày tính từ hôm nay. "
                "Nêu nguồn WeatherAPI.com và báo rõ nếu công cụ trả lỗi."
            ),
            tools=[weather_tools],
        )
        async with InMemoryRunner(app_name=APP_NAME, agent=agent) as runner:
            session = await runner.session_service.create_session(
                app_name=APP_NAME, user_id="local_weather"
            )
            message = types.Content(role="user", parts=[types.Part.from_text(text=prompt)])
            async for event in runner.run_async(
                user_id=session.user_id, session_id=session.id, new_message=message
            ):
                for call in event.get_function_calls():
                    print(f"[MCP] {call.name}")
                if event.is_final_response() and event.content:
                    for part in event.content.parts or []:
                        if part.text and not part.thought:
                            print(part.text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt", nargs="?", default=DEFAULT_PROMPT)
    try:
        asyncio.run(run(parser.parse_args().prompt))
    except errors.APIError as exc:
        raise SystemExit(f"Gemini API trả lỗi HTTP {exc.code} ({exc.status}).") from None


if __name__ == "__main__":
    main()
