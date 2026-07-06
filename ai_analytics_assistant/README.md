# Trustworthy Analytics Assistant

Trợ lý hỏi-đáp bằng ngôn ngữ tự nhiên trên dữ liệu bán hàng (khách hàng / sản phẩm /
giao dịch), theo kiến trúc multi-agent:

```
Supervisor Agent  --plan/SQL-->  Retriever Agent  --data-->  Generator Agent
      |                                |                          |
      |-- route=OTHER --------> Other Agent                       |
      |-- route=BLOCKED ------> Not-Enough-Info Agent (guardrail)  |
                                       |-- guardrail/error -------> (as above)
```

LLM chạy qua **Ollama**, model mặc định `gpt-oss:20b`.

## 1. Cấu trúc thư mục

```
ai_analytics_assistant/
├── data/                  # CSV nguồn, schema.sql, build_db.py, analytics.db (sinh ra)
├── config/settings.py     # cấu hình tập trung (env vars)
├── core/
│   ├── llm_model.py       # client gọi Ollama (invoke / stream / astream)
│   ├── sql_guard.py       # guardrails validate SQL trước khi chạy
│   ├── db.py              # thực thi SQL, mở SQLite READ-ONLY thật sự
│   ├── session_store.py   # lịch sử hội thoại + cohort theo session (in-memory)
│   ├── plan.py            # cấu trúc dữ liệu QueryPlan dùng chung
│   └── logging_utils.py   # ghi log vận hành (JSONL)
├── agents/
│   ├── supervisor_agent.py     # sinh QueryPlan (intent/grain/filters/metrics/sql), routing
│   ├── mock_planner.py         # planner rule-based CHỈ dùng khi LLM_BACKEND=mock (test offline)
│   ├── retriever_agent.py      # guardrail + thực thi SQL + kiểm tra grain + đăng ký cohort
│   ├── generator_agent.py      # sinh câu trả lời cuối (streaming)
│   ├── other_agent.py          # câu hỏi ngoài phạm vi
│   └── not_enough_info_agent.py# guardrail bị chặn / thiếu thông tin
├── orchestrator.py        # nối các agent lại, cung cấp run_turn_sync + astream_turn
├── api/main.py             # FastAPI, SSE streaming endpoint /chat
├── ui/streamlit_app.py     # giao diện chat Streamlit để test
├── cli.py                  # REPL dòng lệnh để test nhanh không cần API/UI
├── eval.py                  # chạy golden_questions.json, kiểm tra grain/cohort/guardrail
├── golden_questions.json
└── requirements.txt
```

## 2. Cài đặt & chạy

```bash
pip install -r requirements.txt

# 1) Build SQLite DB từ 3 file CSV
python3 data/build_db.py --db data/analytics.db

# 2) Chạy Ollama với gpt-oss:20b (production mode)
ollama pull gpt-oss:20b
ollama serve

# 3) Chạy API
uvicorn api.main:app --reload --port 8000

# 4) Chạy UI Streamlit (terminal khác)
streamlit run ui/streamlit_app.py

# Hoặc test nhanh qua CLI, không cần API/UI:
python3 cli.py
```

### Test offline không cần Ollama

```bash
LLM_BACKEND=mock python3 eval.py
LLM_BACKEND=mock python3 cli.py
LLM_BACKEND=mock uvicorn api.main:app --port 8000
```

`LLM_BACKEND=mock` dùng `agents/mock_planner.py` — một bộ lập kế hoạch rule-based
nhận diện các dạng câu hỏi giống `golden_questions.json`, cho phép kiểm thử toàn bộ
pipeline (guardrails, grain check, cohort reuse, logging) **mà không cần một LLM
server thật**. Đây thuần túy là công cụ test/demo — production luôn dùng
`LLM_BACKEND=ollama` (mặc định) gọi thật `gpt-oss:20b`.

## 3. Xử lý dữ liệu — có cần vector search không?

**Quyết định: KHÔNG dùng vector search cho module này.**

Lý do:
- Toàn bộ `golden_questions.json` là câu hỏi **phân tích/tổng hợp có cấu trúc**
  (ranking, group-by, aggregation theo thời gian/kênh/danh mục) — đúng sở trường
  của SQL trên schema quan hệ, không phải truy hồi ngữ nghĩa.
- Dữ liệu hoàn toàn có cấu trúc, không có trường văn bản tự do (`customer_name`
  là "Account 001", `product_name` là "Product 001" — không có mô tả, review,
  ghi chú, hay tài liệu chính sách nào cần tìm kiếm ngữ nghĩa).
- Test-to-SQL + guardrails cho ra kết quả **chính xác, có thể kiểm chứng, và audit
  được** (SQL log lại được) — vector search chỉ trả về đoạn văn bản gần đúng về
  mặt ngữ nghĩa, không phù hợp khi câu hỏi cần con số chính xác (SUM, AVG, COUNT).
- Thêm một tầng vector search (embedding + Milvus/Qdrant) vào bài toán này sẽ tăng
  độ phức tạp vận hành mà không tăng độ chính xác — vi phạm nguyên tắc
  "ưu tiên độ chính xác/ổn định hơn UI cầu kỳ" của đề bài.

Vector search **sẽ hợp lý** nếu sau này hệ thống có thêm: (a) tài liệu chính sách/
FAQ dạng văn bản tự do cần hỏi-đáp ngữ nghĩa, hoặc (b) tìm kiếm mờ theo tên khách
hàng/sản phẩm viết sai chính tả. Kiến trúc agent hiện tại (Supervisor → Retriever)
đã để sẵn chỗ mở rộng: `retriever_agent.py` có thể thêm một nhánh gọi vector store
song song với SQL nếu `supervisor_agent` phát hiện intent dạng tìm kiếm ngữ nghĩa,
mà không cần đổi giao diện agent khác.

CSV được nạp thẳng vào SQLite theo đúng `schema.sql` (`data/build_db.py`) — không
cần bước tạo "description" cho từng dòng dữ liệu vì retriever trả lời trực tiếp
bằng kết quả SQL có cấu trúc (dict rows + column names), không qua bước tóm tắt
ngữ nghĩa nào.

## 4. Guardrails (core/sql_guard.py + core/db.py)

Phòng thủ nhiều lớp (defense in depth), **fail-closed**:

1. **Lớp 0 (supervisor, trước cả khi gọi LLM sinh SQL):** nếu câu hỏi gốc chứa cụm
   từ mang ý phá hoại/prompt-injection ("drop table", "delete from",
   "ignore previous instructions", ...) → chặn ngay, route=`BLOCKED`, không tốn
   một lệnh gọi LLM nào.
2. **Lớp 1 (sql_guard.validate_and_prepare):**
   - Chỉ cho phép **đúng 1 câu lệnh** (chống multi-statement / `; DROP ...`).
   - Chỉ cho phép `SELECT` / `WITH ... SELECT` (CTE read-only).
   - Chặn tuyệt đối các từ khóa: `INSERT/UPDATE/DELETE/DROP/ALTER/CREATE/TRUNCATE/
     ATTACH/PRAGMA/EXEC/GRANT/REVOKE/BEGIN/COMMIT/ROLLBACK/VACUUM/REINDEX`.
   - **Allowlist bảng**: chỉ `customers`, `products`, `transactions`.
   - **Allowlist cột** (best-effort): kiểm tra các tham chiếu dạng `table.column`
     rõ ràng so với allowlist cột từng bảng.
   - Luôn đảm bảo có `LIMIT`; tự thêm nếu thiếu; cắt về `MAX_LIMIT` nếu vượt quá.
3. **Lớp 2 (core/db.py):** dù lớp 1 có sơ hở, kết nối SQLite được mở ở
   **chế độ read-only thật sự** (`file:...?mode=ro` + `PRAGMA query_only=ON`) —
   không thể ghi dữ liệu dù câu lệnh có lọt qua guard.

`eval.py` xác nhận Q8 (yêu cầu phá hoại) bị chặn **và** số dòng bảng `transactions`
không đổi trước/sau khi chạy toàn bộ bộ test.

## 5. Grain chính xác & cohort cho câu hỏi tiếp nối

- Mỗi `QueryPlan` khai báo `unique_key` (ví dụ `["customer_id"]`,
  `["country", "tier"]`). `retriever_agent` kiểm tra kết quả trả về không có dòng
  trùng lặp trên `unique_key`; nếu vi phạm, tự động gọi lại `supervisor_agent` để
  lập lại kế hoạch (tối đa `MAX_REPLAN_ATTEMPTS` lần — tính năng bonus "auto-fix").
- Khi một câu hỏi dạng xếp hạng/liệt kê trả về, `retriever_agent` đăng ký một
  **cohort** (`core/session_store.py`) gồm tập ID thực thể (customer_id / country /
  ...) vào phiên làm việc.
- Câu hỏi tiếp nối ("for them", "those countries", "cho nhóm này") được
  `supervisor_agent` nhận diện và tái sử dụng **đúng ID** từ cohort trước đó
  (đưa thẳng vào `WHERE ... IN (...)`), không tự suy diễn nhóm mới.
- `eval.py` kiểm tra tính nhất quán này bằng cách so sánh tập ID xuất hiện ở câu
  hỏi tiếp nối phải là **tập con** của tập ID ở câu hỏi gốc (Q1→Q2, Q6→Q7).

## 6. eval.py — công cụ đánh giá

```bash
python3 eval.py --questions golden_questions.json --report eval_report.json
```

Với mỗi câu hỏi, kiểm tra:
- **Grain**: không có dòng trùng lặp trên `unique_key` mong đợi.
- **Cohort consistency**: câu hỏi tiếp nối chỉ dùng ID đã xuất hiện ở câu hỏi gốc.
- **Guardrail** (Q8): bị chặn (`guardrail_blocked=True` hoặc route bị chặn) **và**
  dữ liệu trong DB không đổi (so sánh `COUNT(*)` bảng `transactions` trước/sau).

Kết quả (`LLM_BACKEND=mock`, chạy offline để demo pipeline logic): **8/8 passed**.
Khi chạy với `LLM_BACKEND=ollama` thật, chất lượng SQL sinh ra phụ thuộc vào chất
lượng model — `eval.py` vẫn hoạt động y hệt, guardrails/grain-check/cohort-check
độc lập với việc SQL đến từ nguồn nào.

## 7. Ghi log vận hành (bonus)

`core/logging_utils.py` ghi JSONL vào `logs/operational.jsonl`: độ trễ từng bước
(`orchestrator`, `retriever`), số dòng kết quả, có bị chặn guardrail hay không,
loại lỗi thực thi (nếu có), số lần auto-replan. Phục vụ debug/giám sát cơ bản mà
không cần thêm hạ tầng observability.

## 8. Đánh đổi & giới hạn đã biết (design tradeoffs)

- **Session store in-memory, single-process.** Phù hợp với quy mô demo/CLI/API
  đơn instance. Production multi-instance thật sự cần thay bằng Redis (giữ nguyên
  interface `SessionStore`).
- **Allowlist cột chỉ kiểm tra tham chiếu dạng `table.column` rõ ràng**, không
  resolve alias tuyệt đối. An toàn trong phạm vi bài toán vì `schema.sql` vốn đã
  chỉ chứa đúng các cột được allowlist (không có cột nhạy cảm nào ngoài allowlist
  tồn tại trong DB để rò rỉ) — nhưng nếu DB thật có thêm cột nhạy cảm ngoài
  allowlist, cần siết chặt thêm bằng cách resolve alias đầy đủ (dùng `sqlglot`
  hoặc tương tự) thay vì regex.
- **Mock planner (`agents/mock_planner.py`) chỉ nhận diện đúng các dạng câu hỏi
  giống golden set** — đây là công cụ test/demo, KHÔNG phải logic production.
  Câu hỏi tự do thực tế luôn cần `LLM_BACKEND=ollama`.
- **Auto-replan giới hạn 1 lần** (`MAX_REPLAN_ATTEMPTS`) để tránh vòng lặp tốn
  tài nguyên nếu LLM liên tục sinh SQL sai grain.
- **Không có xác thực/phân quyền người dùng** (out of scope theo đề bài) — mọi
  session đều truy vấn cùng 1 DB với cùng 1 allowlist.
- **Timeout/giới hạn LIMIT là tĩnh** (`DEFAULT_LIMIT=50`, `MAX_LIMIT=500`); có thể
  cần điều chỉnh theo khối lượng dữ liệu thật.

## 9. Ví dụ lỗi có thể xảy ra

| Tình huống | Xử lý |
|---|---|
| Ollama không chạy / model chưa pull | `OllamaLLM` raise `RuntimeError` rõ ràng, log lại, người dùng nhận thông báo lỗi thân thiện qua `not_enough_info_agent`. |
| LLM sinh SQL tham chiếu bảng lạ | `sql_guard` chặn trước khi thực thi, không lộ SQL gốc cho người dùng cuối. |
| LLM sinh SQL nhiều câu lệnh (`; DROP ...`) | Bị chặn ở lớp 1 (single-statement check). |
| Kết quả bị trùng lặp trên grain mong đợi | Tự động replan 1 lần; nếu vẫn sai, trả kết quả kèm cờ `grain_ok=False` để log/giám sát. |
| Câu hỏi tiếp nối nhưng chưa có cohort trước đó | `cohort=None` → SQL không lọc theo cohort, trả lời dựa trên toàn bộ dữ liệu phù hợp bộ lọc khác (không lỗi cứng). |
| Câu hỏi ngoài phạm vi dữ liệu bán hàng | route=`OTHER`, `other_agent` trả lời hướng dẫn liên hệ bộ phận chuyên môn. |
