# Bài tập Agent Runtime — R1, R2, R3

Liên hệ slide **Durable execution** và **Bẫy LangGraph interrupt**; code mẫu
[`04-platform/4e-durable-runtime`](../../04-platform/4e-durable-runtime)
(`idempotency_demo.py`, `langgraph_interrupt.py`).

Ba bài đi theo một mạch:

```
R1  Tự viết durable execution: ghi journal từng bước, crash thì replay
     └─ kẽ hở: chết SAU khi gọi API, TRƯỚC khi ghi journal → gọi API lần hai
R2  Đóng kẽ hở bằng idempotency ledger: ghi ý định trước, đối soát khi retry
R3  Áp dụng với LangGraph: interrupt() chờ người duyệt, checkpoint SQLite, side effect đúng một lần
```

Trong mọi bài, "restart" được mô phỏng bằng cách mở **object mới trên cùng file SQLite**:
những gì chỉ nằm trong RAM sẽ mất, những gì đã ghi xuống DB thì còn.

---

## R1 — Tự viết durable execution (15 điểm)

**File:** `r1-durable-journal/durable.py` · **Tự chấm:** `cd r1-durable-journal && pytest -v`

Đây là ý tưởng cốt lõi bên dưới Temporal, Restate, DBOS. Workflow mẫu `order_workflow` đã viết sẵn:

```python
placed_at   = run.now()
reservation = run.step("reserve_stock",   services.reserve_stock,   order_id)
payment     = run.step("charge_card",     services.charge_card,     order_id)
shipment    = run.step("create_shipment", services.create_shipment, order_id)
```

| TODO | Yêu cầu |
|---|---|
| R1.1 `__init__` | tạo bảng journal nếu chưa có — khoá `(run_id, seq)` |
| R1.2 `step(name, fn, *args)` | bước thứ `seq` **đã có** trong journal: tên khớp → trả kết quả đã lưu, **không gọi `fn`**; tên khác → `NonDeterminismError`. **Chưa có**: gọi `fn`; lỗi → để lỗi bay ra, **không ghi gì**; thành công → ghi JSON, commit, trả về |
| R1.3 `now()` | thời điểm hiện tại, nhưng **đi qua journal** — replay ra đúng giá trị cũ |
| R1.4 `history()` | danh sách `(seq, name)` của run |

Lưu ý: giá trị trả về lần đầu phải **giống hệt** lúc replay (tuple `(1, 2)` qua JSON thành `[1, 2]` — cả hai lần đều phải là `[1, 2]`).

Chạy tay sau khi làm xong: `python durable.py` (mô phỏng crash ở bước `create_shipment` rồi chạy lại).

**Câu hỏi thảo luận**
1. Vì sao code workflow không được gọi `time.time()`, `random()` hay đọc DB trực tiếp mà phải đi qua `step`?
2. Bạn deploy bản mới đổi thứ tự hai bước trong lúc còn run cũ đang dở. Chuyện gì xảy ra? Temporal xử lý bằng cách nào (gợi ý: workflow versioning / patching)?
3. Chỉ ra chính xác thời điểm crash khiến `charge_card` bị gọi **hai lần** dù đã có journal.

**Trả lời**

1. Kết quả từ đồng hồ, số ngẫu nhiên hoặc truy vấn DB có thể đổi giữa lần đầu và lúc replay. Đưa lời gọi qua `step` để ghi kết quả và đọc lại đúng giá trị cũ. Nhờ vậy nhánh điều khiển của workflow vẫn nhất quán.
2. Nếu bước đã ghi ở vị trí đó mang tên khác, run hiện tại báo `NonDeterminismError`. Temporal có thể giữ run cũ trên bản worker tương thích hoặc dùng `workflow.patched()` để phát lại nhánh cũ theo event history. [Versioning trong Temporal Python SDK](https://docs.temporal.io/develop/python/workflows/versioning)
3. Cửa sổ lỗi bắt đầu khi API thanh toán đã ghi nhận giao dịch và kết thúc khi kết quả của `charge_card` được commit vào journal. Nếu worker chết trong khoảng đó, replay thấy bước chưa có bản ghi và gọi API lại.

---

## R2 — Idempotency ledger & đối soát (15 điểm)

**File:** `r2-idempotency-ledger/ledger.py` · **Tự chấm:** `cd r2-idempotency-ledger && pytest -v`

`PaymentAPI` (đã viết sẵn) giống Stripe: nhớ idempotency key **24 giờ**, có `find_by_reference(key)` để đối soát.

| TODO | Yêu cầu |
|---|---|
| R2.1 `make_key(workflow_id, step)` | **tất định** — retry ra đúng key cũ; khác bước / khác workflow → khác key |
| R2.2–R2.5 `Ledger` | bảng `ledger(key, payload, status, result)` trong SQLite; `get`, `put_pending`, `mark_done` |
| R2.6 `issue_refund_once(...)` | hoàn tiền **đúng một lần** cho mỗi key, theo bảng dưới |

| Ledger đang có | Làm gì |
|---|---|
| chưa có key | `put_pending` (**trước** khi gọi API) → `api.refund(..., idempotency_key=key)` → `mark_done` |
| key có, payload khác | `IdempotencyConflict`, không gọi API |
| `done` | trả `result` đã lưu, không gọi API |
| `pending` (lần trước chết giữa chừng) | `find_by_reference(key)`: thấy → `mark_done` + trả về; không thấy → gọi API rồi `mark_done` |

Test mô phỏng: worker chết **sau** khi API đã hoàn tiền rồi retry sau 3 ngày (API đã quên key);
mạng lỗi **trước** khi gọi API; mở lại ledger từ file như process mới.

**Câu hỏi thảo luận**
1. Vì sao phải ghi `pending` **trước** khi gọi API? Nếu ghi sau thì crash ở đâu làm hỏng?
2. API của đối tác không có `find_by_reference`. Bạn còn cách nào để đối soát?
3. Vì sao "cùng key, khác số tiền" phải là lỗi chứ không lặng lẽ trả kết quả cũ?

**Trả lời**

1. Bản ghi `pending` đã commit cho lần retry biết có yêu cầu đang dở và cần đối soát. Nếu ghi sau, worker có thể chết ngay sau khi API đã hoàn tiền. Khi đó ledger trống và lần thử lại có thể gửi một yêu cầu hoàn tiền mới sau khi TTL của API hết hạn.
2. Có thể dùng webhook giao dịch, báo cáo đối soát hoặc lịch sử giao dịch có cùng mã tham chiếu của mình. Nếu đối tác thiếu dữ liệu để ghép chắc chắn, giữ giao dịch ở `pending` và chuyển sang đối soát thủ công.
3. Một key xác định một yêu cầu với mã đơn và số tiền cụ thể. Trả kết quả cũ cho số tiền mới sẽ che giấu xung đột và báo sai số tiền thực tế đã hoàn.

---

## R3 — LangGraph: duyệt hoàn tiền qua restart (20 điểm)

**File:** `r3-langgraph-approval/approval_graph.py` · **Tự chấm:** `cd r3-langgraph-approval && pytest -v`

```
                       ┌── amount <= 0 ───────────────────────────► END  status "invalid"
  START ─► validate ───┼── amount <= THRESHOLD ─► refund ─────────► END  status "refunded"
                       └── lớn hơn ─► notify ─► approval ─┬ approve ─► refund
                                                          └ khác ────► reject ─► END  status "rejected"
```

| Yêu cầu | Chi tiết |
|---|---|
| Tên node | đúng `validate`, `notify`, `approval`, `refund`, `reject` (test kiểm tra `next == ("approval",)`) |
| `thread_config(user_id, handle)` | `{"configurable": {"thread_id": "<user_id>:<handle>"}}` — hai người cùng handle không đụng nhau |
| `approval` | `interrupt({"order_id": …, "amount": …})`; quyết định `"approve"` (không phân biệt hoa thường, bỏ khoảng trắng) → duyệt; còn lại → từ chối |
| Side effect | `notifier.send` và `payments.refund` chạy **đúng một lần** dù resume, restart |
| `refund` | gửi `idempotency_key = "<thread_id>:refund"` (lấy `thread_id` từ `config`) và trả `{"status": "refunded", "refund_id": …}` |

Nhớ bẫy trong `langgraph_interrupt.py`: khi resume, **node chứa `interrupt()` chạy lại từ đầu**.

Test mô phỏng restart bằng `SqliteSaver` mới trên cùng file DB, và một ca worker chết **ngay trong node `refund`**
sau khi API đã hoàn tiền — graph được chạy tiếp bằng `graph.invoke(None, config)`.

**Câu hỏi thảo luận**
1. Đặt `notifier.send` ngay trước `interrupt()` trong node `approval` thì test nào hỏng, vì sao?
2. Checkpoint của LangGraph lưu **sau** mỗi node. Vậy ai bảo vệ việc hoàn tiền khi worker chết giữa node `refund`?
3. So sánh cách R1 (journal theo bước) và LangGraph (checkpoint theo node) chia ranh giới "đã xong".

**Trả lời**

1. Test duyệt qua restart sẽ thấy thông báo lặp. `Command(resume=...)` chạy lại node `approval` từ đầu nên lệnh gửi đặt trước `interrupt()` sẽ chạy thêm lần nữa. Đặt nó trong node `notify` để checkpoint ghi nhận node đó đã hoàn thành trước khi chờ duyệt. [Interrupts trong LangGraph](https://docs.langchain.com/oss/python/langgraph/interrupts#rules-of-interrupts)
2. Node `refund` gửi lại cùng key `<thread_id>:refund`. API thanh toán dùng key đó để trả giao dịch đã có khi node chạy lại. Nếu API quên key sau TTL, cần đối soát như R2.
3. R1 hoàn tất một `step` khi kết quả JSON của vị trí đó đã được commit. LangGraph lưu trạng thái graph tại ranh giới thực thi các node. Khi resume một node đã interrupt, node đó chạy lại từ đầu. Side effect xảy ra trước khi ghi bền vẫn cần cơ chế chống lặp phù hợp với dịch vụ bên ngoài.
