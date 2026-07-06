"""
agents/retriever_agent.py

Vai tro:
- Nhan QueryPlan (co sql) tu supervisor_agent.
- Ap dung Guardrails (core.sql_guard) TRUOC KHI thuc thi: read-only, 1 cau lenh,
  chi allowlist bang/cot, co LIMIT. Neu vi pham -> route NOT_ENOUGH_INFO
  (guardrail_blocked=True), KHONG bao gio thuc thi SQL do.
- Thuc thi qua core.db (SQLite mo read-only that su - lop bao ve thu 2).
- Kiem tra do chi tiet (grain): neu ket qua vi pham unique_key (co dong trung
  lap tren key mong doi) -> tu dong yeu cau supervisor lap lai ke hoach (auto-fix,
  toi da settings.MAX_REPLAN_ATTEMPTS lan) truoc khi bo cuoc.
- Neu la cau hoi dang xep hang/liet ke thuc the (grain la 1 nhom ID), dang ky
  cohort vao session_store de cac cau hoi follow-up tai su dung.
- Tong hop du lieu tra ve thanh dang gon, co mo ta, de generator_agent dung.
"""
import logging
import time
from typing import Any, Dict, List, Optional

from config.settings import settings
from core.db import run_readonly_query
from core.logging_utils import log_event
from core.plan import QueryPlan
from core.session_store import session_store
from core.sql_guard import validate_and_prepare

logger = logging.getLogger(__name__)

# grain -> cot dung lam key cohort khi dang ky (uu tien cot dau tien trong unique_key
# thuoc ve mot thuc the co the tham chieu lai duoc, vd customer_id / country)
COHORT_KEY_CANDIDATES = ["customer_id", "country", "category", "sales_channel", "product_id"]


def _check_duplicates(rows: List[Dict[str, Any]], unique_key: List[str]) -> bool:
    """Tra ve True neu KHONG co trung lap tren unique_key (grain hop le)."""
    if not unique_key or not rows:
        return True
    seen = set()
    for r in rows:
        key = tuple(r.get(k) for k in unique_key)
        if key in seen:
            return False
        seen.add(key)
    return True


def handle(session_id: str, question: str, plan: QueryPlan) -> Dict[str, Any]:
    t0 = time.perf_counter()

    if plan.route == "BLOCKED":
        log_event({"stage": "retriever", "session_id": session_id, "route": "BLOCKED",
                   "guardrail_blocked": True, "reason": plan.reasoning})
        return {
            "route": "NOT_ENOUGH_INFO",
            "guardrail_blocked": True,
            "reason": plan.reasoning or "Yeu cau bi chan boi chinh sach an toan.",
            "plan": plan,
            "rows": [],
            "columns": [],
        }

    if plan.route == "OTHER" or not plan.sql:
        return {
            "route": "OTHER",
            "guardrail_blocked": False,
            "reason": plan.reasoning or "Cau hoi ngoai pham vi du lieu ban hang.",
            "plan": plan,
            "rows": [],
            "columns": [],
        }

    # --- Guardrail truoc khi thuc thi ---
    guard = validate_and_prepare(plan.sql)
    if not guard.ok:
        log_event({"stage": "retriever", "session_id": session_id, "route": "BLOCKED",
                   "guardrail_blocked": True, "reason": guard.reason, "sql": plan.sql})
        return {
            "route": "NOT_ENOUGH_INFO",
            "guardrail_blocked": True,
            "reason": f"Guardrail chan cau SQL: {guard.reason}",
            "plan": plan,
            "rows": [],
            "columns": [],
        }

    result = run_readonly_query(guard.sql)
    if not result.ok:
        log_event({"stage": "retriever", "session_id": session_id, "error": result.error,
                   "sql": guard.sql, "latency_ms": result.latency_ms})
        return {
            "route": "NOT_ENOUGH_INFO",
            "guardrail_blocked": False,
            "reason": f"Loi khi thuc thi truy van: {result.error}",
            "plan": plan,
            "rows": [],
            "columns": [],
        }

    # --- Kiem tra grain / auto-replan (bonus) ---
    attempts = 0
    current_plan, current_result, current_guard_sql = plan, result, guard.sql
    while (
        not _check_duplicates(current_result.rows, current_plan.unique_key)
        and attempts < settings.MAX_REPLAN_ATTEMPTS
    ):
        attempts += 1
        logger.warning(
            f"[retriever] Grain violation on unique_key={current_plan.unique_key}, "
            f"re-planning (attempt {attempts})..."
        )
        from agents import supervisor_agent  # import cuc bo de tranh vong lap import

        hint_question = (
            f"{question}\n(LUU Y: ket qua truoc bi trung lap tren {current_plan.unique_key}, "
            f"phai GROUP BY dung theo tung thuc the truoc khi tra ve.)"
        )
        new_plan = supervisor_agent.build_plan(session_id, hint_question)
        if new_plan.route != "RETRIEVE" or not new_plan.sql:
            break
        new_guard = validate_and_prepare(new_plan.sql)
        if not new_guard.ok:
            break
        new_result = run_readonly_query(new_guard.sql)
        if not new_result.ok:
            break
        current_plan, current_result, current_guard_sql = new_plan, new_result, new_guard.sql

    grain_ok = _check_duplicates(current_result.rows, current_plan.unique_key)

    # --- Dang ky cohort cho cau hoi follow-up trong tuong lai ---
    cohort_id = None
    if current_plan.route == "RETRIEVE" and current_result.rows:
        key_col = next((c for c in COHORT_KEY_CANDIDATES if c in current_result.columns), None)
        if key_col:
            cohort = session_store.register_cohort(
                session_id=session_id,
                key_columns=[key_col],
                values=[{key_col: r.get(key_col)} for r in current_result.rows],
                source_question=question,
            )
            cohort_id = cohort.cohort_id

    latency_ms = (time.perf_counter() - t0) * 1000
    log_event({
        "stage": "retriever", "session_id": session_id, "route": "RETRIEVE",
        "guardrail_blocked": False, "row_count": current_result.row_count,
        "grain_ok": grain_ok, "replan_attempts": attempts, "latency_ms": latency_ms,
        "sql": current_guard_sql,
    })

    return {
        "route": "GENERATE",
        "guardrail_blocked": False,
        "reason": None,
        "plan": current_plan,
        "sql_executed": current_guard_sql,
        "rows": current_result.rows,
        "columns": current_result.columns,
        "row_count": current_result.row_count,
        "grain_ok": grain_ok,
        "replan_attempts": attempts,
        "cohort_id": cohort_id,
    }
