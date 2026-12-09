"""Demo Google ADK dùng AgentRouter (A3) để gọi các agent A2A của A1 và A2."""

import argparse
import asyncio
import os
from pathlib import Path

import httpx
from a2a.helpers import get_data_parts, get_message_text
from a2a.types import Task, TaskState
from dotenv import dotenv_values
from google.adk.agents import Agent
from google.adk.models import Gemini
from google.adk.runners import InMemoryRunner
from google.adk.tools import ToolContext
from google.genai import errors, types

from router import AgentRouter

APP_NAME = "a2a_logistics_demo"
MODEL = "gemini-3.5-flash-lite"
ENV_FILE = Path(__file__).resolve().parents[3] / ".env"
DEFAULT_PROMPT = "Tra cứu vận đơn VD-1001. Cho tôi trạng thái, vị trí và ngày giao dự kiến."
PENDING_TASK = "pending_reschedule_task"


def task_result(task: Task) -> dict:
    return {
        "task_id": task.id,
        "state": TaskState.Name(task.status.state).removeprefix("TASK_STATE_"),
        "message": get_message_text(task.status.message) if task.status.HasField("message") else "",
        "data": [data for artifact in task.artifacts for data in get_data_parts(artifact.parts)],
    }


def build_agent(router: AgentRouter, model: Gemini) -> Agent:
    async def track_shipment(tracking_id: str) -> dict:
        """Tra cứu vận đơn bằng mã tracking_id dạng VD-1001."""
        return task_result(await router.delegate("shipping.track", tracking_id))

    async def reschedule_shipment(message: str, tool_context: ToolContext) -> dict:
        """Đổi lịch giao hàng. Lượt đầu gửi mã VD-..., lượt trả lời gửi ngày mới YYYY-MM-DD."""
        pending = tool_context.state.get(PENDING_TASK)
        if pending:
            task = await router.reply(Task(**pending), message)
        else:
            task = await router.delegate("shipping.reschedule", message)

        tool_context.state[PENDING_TASK] = (
            {"id": task.id, "context_id": task.context_id}
            if task.status.state == TaskState.TASK_STATE_INPUT_REQUIRED
            else None
        )
        return task_result(task)

    return Agent(
        name="logistics",
        model=model,
        instruction=(
            "Bạn là trợ lý Logistics. Gọi track_shipment khi được hỏi tra cứu vận đơn "
            "và reschedule_shipment khi được yêu cầu đổi lịch. Gửi yêu cầu đổi lịch vào tool "
            "ngay khi có mã VD, rồi dùng câu hỏi từ tool để hỏi ngày mới. Với lượt trả lời "
            "của người dùng cho task đang chờ, gọi lại reschedule_shipment với nguyên câu trả lời. "
            "Dừng gọi tool sau khi có kết quả và trả lời bằng tiếng Việt dựa trên kết quả đó."
        ),
        tools=[track_shipment, reschedule_shipment],
    )


async def run(prompts: list[str], shipping_url: str, reschedule_url: str) -> None:
    api_key = os.getenv("GEMINI_API_KEY") or dotenv_values(
        ENV_FILE, encoding="utf-8-sig"
    ).get("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("Thêm GEMINI_API_KEY vào file .env ở gốc repo.")

    router = AgentRouter()
    try:
        await router.discover([shipping_url, reschedule_url])
        if router.unreachable:
            raise SystemExit(f"Hãy khởi động agent A2A tại {', '.join(router.unreachable)}.")

        async with httpx.AsyncClient(timeout=30.0) as model_http:
            model = Gemini(
                model=MODEL,
                client_kwargs={
                    "api_key": api_key,
                    "vertexai": False,
                    "http_options": types.HttpOptions(httpx_async_client=model_http),
                },
            )
            agent = build_agent(router, model)
            async with InMemoryRunner(agent=agent, app_name=APP_NAME) as runner:
                session = await runner.session_service.create_session(
                    app_name=APP_NAME, user_id="local_demo"
                )
                for prompt in prompts:
                    print(f"Bạn: {prompt}")
                    message = types.Content(role="user", parts=[types.Part.from_text(text=prompt)])
                    async for event in runner.run_async(
                        user_id=session.user_id, session_id=session.id, new_message=message
                    ):
                        for call in event.get_function_calls():
                            print(f"[ADK → A2A] {call.name}")
                        for response in event.get_function_responses():
                            result = response.response or {}
                            if "task_id" in result:
                                print(f"[A2A] {result['state']} · task_id={result['task_id']}")
                        if event.is_final_response() and event.content:
                            for part in event.content.parts or []:
                                if part.text and not part.thought:
                                    print(f"Logistics: {part.text}")
    finally:
        await router.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shipping-url", default="http://127.0.0.1:9101")
    parser.add_argument("--reschedule-url", default="http://127.0.0.1:9102")
    parser.add_argument("prompts", nargs="*", help="Mỗi câu trong dấu ngoặc kép là một lượt chat.")
    args = parser.parse_args()
    try:
        asyncio.run(run(args.prompts or [DEFAULT_PROMPT], args.shipping_url, args.reschedule_url))
    except errors.APIError as exc:
        raise SystemExit(f"Gemini API trả lỗi HTTP {exc.code} ({exc.status}).") from None


if __name__ == "__main__":
    main()
