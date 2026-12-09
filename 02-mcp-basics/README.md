# 02 — MCP Basics (Server + Client)

Cùng tool `get_weather`, nhưng giờ tách ra **MCP server độc lập**. Server tự công bố
tool qua giao thức MCP; bất kỳ client nào (Claude Code, Cursor, hoặc `weather_client.py`)
cũng cắm vào dùng được — không cần biết code bên trong.

```
weather_client.py                       weather_server.py
┌─────────────┐    giao thức MCP    ┌─────────────────┐
│  list_tools │ ──────────────────▶ │ @mcp.tool()     │
│  call_tool  │ ◀────────────────── │ get_weather()   │
└─────────────┘     stdio           └─────────────────┘
```

## Cách chạy

MCP server đọc `WEATHERAPI_KEY` từ `.env` ở gốc repo. Client gọi thời tiết hiện tại cho ba thành phố và dự báo ba ngày tính từ hôm nay cho Hà Nội.

```bash
pip install -r ../requirements.txt
python weather_client.py     # client tự khởi động weather_server.py
```

Ví dụ đầu ra. Số liệu thay đổi theo WeatherAPI.

```
Tools server cung cấp:
  - get_weather: Lấy thời tiết hiện tại của một thành phố.
  - get_forecast: Lấy dự báo 3 ngày tính từ hôm nay từ WeatherAPI.com.

call_tool get_weather(city='Hanoi'):
  -> Hanoi: 25.6°C, Mưa lác đác gần đây

call_tool get_forecast(city='Hanoi'):
Dự báo cho Hanoi (WeatherAPI.com)
2026-12-09 — Mưa lác đác gần đây, 22.3°C - 30.3°C, độ ẩm 79%, khả năng mưa 55%
```

## Chạy nhanh với Google ADK

Từ gốc repo, chạy lệnh PowerShell sau. `uv` chuẩn bị thư viện, còn ADK tự khởi động MCP server qua STDIO. Demo dùng `gemini-3.5-flash-lite` cùng hai key đã cấu hình trong `.env` ở gốc repo.

```powershell
uv run --python 3.13 --with-requirements .\02-mcp-basics\requirements-adk.txt python .\02-mcp-basics\weather_adk.py
```

Lệnh mẫu hỏi thời tiết hiện tại và dự báo ba ngày của Hà Nội. Truyền một câu hỏi trong dấu ngoặc kép sau tên file để đổi câu hỏi. [Tài liệu Google ADK về MCP](https://adk.dev/tools-custom/mcp-tools/)

## Files

| File | Mô tả |
|---|---|
| `weather_server.py` | MCP server — `@mcp.tool()` tự sinh schema từ type hints + docstring |
| `weather_client.py` | MCP client — `list_tools` + `call_tool` qua stdio transport |
| `weather_adk.py` | Google ADK dùng Gemini gọi các tool từ cùng MCP server |

---

## MCP là gì? Giải thích đơn giản

### Phép so sánh: ổ cắm điện chuẩn

```
KHÔNG CÓ MCP (mỗi nhà 1 kiểu ổ cắm)
══════════════════════════════════════

  Quạt ──[phích A]──▶ Ổ cắm nhà 1       ← Quạt chỉ dùng được ở nhà 1
  Quạt ──[phích B]──▶ Ổ cắm nhà 2       ← Phải đổi phích cho nhà 2
  Quạt ──[phích C]──▶ Ổ cắm nhà 3       ← Lại đổi phích cho nhà 3

  Mỗi nhà 1 kiểu ổ → mua thiết bị phải xem nhà dùng ổ gì


CÓ MCP (chuẩn hoá ổ cắm)
══════════════════════════

  Quạt  ──┐                    ┌── Nhà 1
  Tivi  ──┼── ổ cắm chuẩn ──   ├── Nhà 2
  Máy lạnh┘                    └── Nhà 3

  Viết tool 1 lần → mọi AI app dùng được
  Viết client 1 lần → mọi tool server cắm vào được
```

### 3 bước MCP hoạt động

```
Bước 1 — KHÁM PHÁ: "Anh có tool gì?"
══════════════════════════════════════

  Client                          Server
    │                               │
    │── "list_tools()" ───────────▶ │
    │                               │  Server tự trả lời:
    │                               │  "Tôi có get_weather(city: str)"
    │◀── [{name, description,  ──── │  Schema SINH TỰ ĐỘNG
    │      parameters}]             │  từ type hints + docstring
    │                               │

  So sánh Function Calling:
    FC:  Developer viết schema THỦ CÔNG 15+ dòng
    MCP: @mcp.tool() → schema TỰ SINH từ type hints


Bước 2 — GỌI TOOL: "Cho tôi thời tiết HN"
═══════════════════════════════════════════

  Client                          Server
    │                               │
    │── call_tool("get_weather", ─▶ │
    │    {"city": "Hanoi"})         │
    │                               │  SERVER thực thi hàm
    │                               │  get_weather("Hanoi")
    │◀── "Hanoi: 29°C, mưa" ──────  │
    │                               │

  So sánh Function Calling:
    FC:  APP phải tự chạy hàm
    MCP: SERVER chạy — client không cần biết code bên trong


Bước 3 — TÁI SỬ DỤNG: viết 1 lần, dùng mọi nơi
═════════════════════════════════════════════════

                     ┌── Claude Code
                     │      "list_tools → get_weather"
  weather_server.py ─┼── Cursor
                     │      "list_tools → get_weather"
                     ├── Gemini CLI
                     │      "list_tools → get_weather"
                     └── App tự viết
                            "list_tools → get_weather"

  1 server phục vụ N client — không sửa dòng code nào
```

---

## So sánh code: Function Calling vs MCP

### Khai báo tool

```
Function Calling (01):                    MCP (02):
30 dòng schema viết tay                   4 dòng, tự sinh schema

types.FunctionDeclaration(                @mcp.tool()
  name="get_weather",                     def get_weather(city: str) -> str:
  description="Lấy thời tiết...",             """Lấy thời tiết..."""
  parameters=types.Schema(                    return f"{city}: 29°C"
    type=types.Type.OBJECT,
    properties={                           ✅ Schema tự sinh từ:
      "city": types.Schema(                   city: str    → type: string
        type=types.Type.STRING,               -> str       → return type
        description="Tên thành phố"           docstring    → description
      )
    },
    required=["city"],
  ),
)
```

### Nơi thực thi

```
Function Calling:                          MCP:
Mọi thứ trong 1 file                      Tách server / client

┌── weather_app.py ──────────┐             ┌── server.py ─────────┐
│                            │             │  @mcp.tool()         │
│  schema = {...}            │             │  def get_weather():  │
│  def get_weather(): ...    │             │      ...             │
│  model.generate(...)       │             └──────────────────────┘
│  result = get_weather()    │                       ▲
│                            │                       │ MCP
└────────────────────────────┘                       │
                                           ┌── client.py ─────────┐
App = schema + hàm + model                 │  list_tools()        │
    = làm hết mọi thứ                      │  call_tool()         │
                                           └──────────────────────┘

                                           Client chỉ biết giao thức
                                           Server chỉ biết logic tool
```

### Thêm tool mới

```
Function Calling:                          MCP:

  App A: thêm schema + hàm                  Server: thêm 1 hàm @mcp.tool()
  App B: copy schema + hàm                  Client A: không đổi (tự khám phá)
  App C: copy schema + hàm                  Client B: không đổi
                                            Client C: không đổi
  3 chỗ phải sửa                             1 chỗ phải sửa
```

---

## Khác biệt so với Function Calling thuần

| | 01-function-calling | 02-mcp-basics |
|---|---|---|
| Khai báo schema | Viết tay `FunctionDeclaration` | `@mcp.tool()` tự sinh |
| Nơi thực thi tool | Trong app gọi model | Trong MCP server riêng |
| Khám phá tool | Hard-code danh sách | `list_tools()` tại runtime |
| Dùng lại ở app khác | Copy code | Cắm thêm client |

---

## MCP trong thực tế: kết hợp với LLM

Ví dụ trên gọi MCP trực tiếp, còn server dùng WeatherAPI lấy số liệu. Trong production, MCP có thể kết hợp với Function Calling:

```
┌──────────────────────────────────────────────────────────┐
│                    Luồng đầy đủ                          │
│                                                          │
│  User: "Thời tiết HN?"                                   │
│    │                                                     │
│    ▼                                                     │
│  AI Client (Claude, Cursor...)                           │
│    │                                                     │
│    ├─ 1. list_tools() ──▶ MCP Server                     │
│    │◀── "có get_weather"                                 │
│    │                                                     │
│    ├─ 2. Gửi prompt + tool list cho LLM                  │
│    │◀── LLM dùng FUNCTION CALLING:                       │
│    │    "gọi get_weather(city='HN')"                     │
│    │                                                     │
│    ├─ 3. call_tool("get_weather") ──▶ MCP Server         │
│    │◀── "HN: 29°C, mưa"                                  │
│    │                                                     │
│    ├─ 4. Gửi kết quả cho LLM tổng hợp                    │
│    │◀── "HN 29°C, mưa, nhớ mang ô!"                      │
│    │                                                     │
│    ▼                                                     │
│  User nhận câu trả lời                                   │
│                                                          │
│  Function Calling = LLM quyết định gọi tool nào (bước 2) │
│  MCP = giao thức kết nối client ↔ server (bước 1, 3)     │
│  → Chúng BỔ SUNG cho nhau, không thay thế                │
└──────────────────────────────────────────────────────────┘
```

---

## Đăng ký server với AI client

**Claude Code** (làm 1 lần, dùng mãi):

```bash
claude mcp add weather -- python /đường/dẫn/tới/weather_server.py
```

**Gemini CLI**:

```bash
# Thêm vào ~/.gemini/settings.json
"mcpServers": {
  "weather": {
    "command": "python",
    "args": ["/đường/dẫn/tới/weather_server.py"]
  }
}
```

Bước tiếp theo: [03-production/](../03-production/) — Auth, Tool Registry, Versioning.
