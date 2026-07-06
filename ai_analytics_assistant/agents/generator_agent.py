"""
agents/generator_agent.py

Vai tro: nhan du lieu da tong hop tu retriever_agent + intent tu QueryPlan,
sinh cau tra loi cuoi cung bang ngon ngu tu nhien (tieng Viet), streaming
tung token ve client (CLI / FastAPI SSE / Streamlit).
"""
import json
from typing import Any, AsyncIterator, Dict, Iterator, List

from config.settings import settings
from core.llm_model import llm

MAX_ROWS_IN_PROMPT = 30

ANSWER_PROMPT_TEMPLATE = """Ban la GENERATOR AGENT cua tro ly phan tich du lieu ban hang.
Hay tra loi cau hoi cua nguoi dung bang TIENG VIET, ro rang, ngan gon, dua HOAN TOAN
vao du lieu duoi day (khong duoc bia them so lieu ngoai du lieu nay).

Cau hoi: "{question}"
Y dinh (intent): {intent}
Do chi tiet (grain): {grain}
So dong du lieu: {row_count}

Du lieu (dang JSON, cot: {columns}):
{data_json}

Yeu cau khi tra loi:
- Neu du lieu la mot bang xep hang -> liet ke ro rang tung hang kem so lieu.
- Neu can, dua ra 1-2 cau nhan xet ngan gon.
- Khong the hien lai nguyen van cau SQL.
"""


def _rows_to_json(rows: List[Dict[str, Any]]) -> str:
    trimmed = rows[:MAX_ROWS_IN_PROMPT]
    return json.dumps(trimmed, ensure_ascii=False, default=str)


def _mock_answer(question: str, retrieval: Dict[str, Any]) -> str:
    """Cau tra loi templated, dung khi LLM_BACKEND=mock (test offline khong can Ollama)."""
    route = retrieval["route"]
    if route == "OTHER":
        return (
            "Câu hỏi này nằm ngoài phạm vi dữ liệu bán hàng mà tôi có thể truy vấn "
            "(khách hàng, sản phẩm, giao dịch). Vui lòng liên hệ bộ phận chuyên môn phù hợp."
        )
    if route == "NOT_ENOUGH_INFO":
        return (
            "Tôi không thể thực hiện yêu cầu này: "
            f"{retrieval.get('reason', 'thiếu thông tin hoặc vi phạm quy tắc an toàn truy vấn.')}"
        )
    rows = retrieval["rows"]
    cols = retrieval["columns"]
    if not rows:
        return "Không tìm thấy dữ liệu phù hợp với câu hỏi trong khoảng thời gian được yêu cầu."
    lines = [f"Kết quả cho: \"{question}\" ({len(rows)} dòng, các cột: {', '.join(cols)})"]
    for i, r in enumerate(rows[:MAX_ROWS_IN_PROMPT], start=1):
        parts = ", ".join(f"{k}={v}" for k, v in r.items())
        lines.append(f"{i}. {parts}")
    if len(rows) > MAX_ROWS_IN_PROMPT:
        lines.append(f"... và {len(rows) - MAX_ROWS_IN_PROMPT} dòng khác.")
    return "\n".join(lines)


def stream_answer(question: str, retrieval: Dict[str, Any]) -> Iterator[str]:
    if settings.LLM_BACKEND == "mock":
        yield _mock_answer(question, retrieval)
        return

    if retrieval["route"] == "OTHER":
        yield (
            "Câu hỏi này nằm ngoài phạm vi dữ liệu bán hàng mà tôi có thể truy vấn. "
            "Vui lòng liên hệ bộ phận chuyên môn phù hợp."
        )
        return
    if retrieval["route"] == "NOT_ENOUGH_INFO":
        yield f"Tôi không thể thực hiện yêu cầu này: {retrieval.get('reason', 'thiếu thông tin.')}"
        return

    plan = retrieval["plan"]
    prompt = ANSWER_PROMPT_TEMPLATE.format(
        question=question,
        intent=plan.intent,
        grain=plan.grain,
        row_count=retrieval.get("row_count", len(retrieval["rows"])),
        columns=", ".join(retrieval["columns"]),
        data_json=_rows_to_json(retrieval["rows"]),
    )
    yield from llm.stream(prompt)


async def astream_answer(question: str, retrieval: Dict[str, Any]) -> AsyncIterator[str]:
    if settings.LLM_BACKEND == "mock":
        yield _mock_answer(question, retrieval)
        return

    if retrieval["route"] == "OTHER":
        yield (
            "Câu hỏi này nằm ngoài phạm vi dữ liệu bán hàng mà tôi có thể truy vấn. "
            "Vui lòng liên hệ bộ phận chuyên môn phù hợp."
        )
        return
    if retrieval["route"] == "NOT_ENOUGH_INFO":
        yield f"Tôi không thể thực hiện yêu cầu này: {retrieval.get('reason', 'thiếu thông tin.')}"
        return

    plan = retrieval["plan"]
    prompt = ANSWER_PROMPT_TEMPLATE.format(
        question=question,
        intent=plan.intent,
        grain=plan.grain,
        row_count=retrieval.get("row_count", len(retrieval["rows"])),
        columns=", ".join(retrieval["columns"]),
        data_json=_rows_to_json(retrieval["rows"]),
    )
    async for chunk in llm.astream(prompt):
        yield chunk


def generate_answer_sync(question: str, retrieval: Dict[str, Any]) -> str:
    return "".join(stream_answer(question, retrieval))
