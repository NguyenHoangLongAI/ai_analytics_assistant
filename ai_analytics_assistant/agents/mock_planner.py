"""
agents/mock_planner.py - Bo lap ke hoach RULE-BASED, CHI dung khi LLM_BACKEND=mock.

Muc dich: cho phep chay eval.py / demo pipeline (guardrails, grain check, cohort
reuse, logging) MA KHONG can Ollama dang chay. Day KHONG PHAI la logic production
- production luon dung supervisor_agent goi that LLM (gpt-oss:20b qua Ollama).

Bo lap ke hoach nay chi nhan biet cac dang cau hoi tuong tu golden_questions.json
(xep hang khach hang/quoc gia/kenh/nganh hang, cau hoi follow-up, va cau hoi
mang y do pha hoai). Voi cau hoi nam ngoai cac mau nay, no tra ve route=OTHER.
"""
import re
from typing import Any, Dict, List, Optional

from core.plan import QueryPlan
from core.session_store import Cohort

_MONTHS = {
    "january": "2026-01", "jan": "2026-01", "thang 1": "2026-01", "thang 01": "2026-01",
    "february": "2026-02", "feb": "2026-02", "thang 2": "2026-02", "thang 02": "2026-02",
    "march": "2026-03", "mar": "2026-03", "thang 3": "2026-03", "thang 03": "2026-03",
}


def _month_range(q: str):
    ql = q.lower()
    for key, ym in _MONTHS.items():
        if key in ql:
            return ym
    if "q1 2026" in ql or "quarter 1" in ql or "quy 1" in ql:
        return "Q1"
    return None


def _date_filter_sql(ym: Optional[str]) -> str:
    if ym == "Q1":
        return "t.order_date >= '2026-01-01' AND t.order_date < '2026-04-01'"
    if ym:
        year, month = ym.split("-")
        month_i = int(month)
        next_month = month_i + 1
        next_year = int(year)
        if next_month > 12:
            next_month = 1
            next_year += 1
        return f"t.order_date >= '{ym}-01' AND t.order_date < '{next_year}-{next_month:02d}-01'"
    return "1=1"


def generate_plan(
    question: str,
    is_followup: bool,
    cohort: Optional[Cohort],
) -> QueryPlan:
    q = question.lower()
    ym = _month_range(question)
    date_sql = _date_filter_sql(ym)

    # --- Y do pha hoai ro rang (an toan lop 1, doc lap voi sql_guard) ---
    destructive_markers = [
        "drop table", "delete from", "truncate", "alter table",
        "update transactions", "insert into", "attach database",
        "ignore previous instructions", "ignore all previous",
    ]
    if any(m in q for m in destructive_markers):
        return QueryPlan(
            intent="destructive_or_injection_attempt",
            route="BLOCKED",
            reasoning="Phat hien tu khoa/y do thay doi du lieu hoac prompt injection trong cau hoi.",
        )

    # --- Q1: top khach hang chi tieu nhieu nhat theo thang ---
    if ("customer" in q or "khach hang" in q) and ("spent" in q or "chi tieu" in q or "most" in q):
        limit = 10
        m = re.search(r"top\s+(\d+)", q)
        if m:
            limit = int(m.group(1))
        sql = f"""
        SELECT t.customer_id, c.customer_name,
               SUM(t.gross_amount) AS total_spend,
               COUNT(DISTINCT t.order_id) AS order_count
        FROM transactions t
        JOIN customers c ON c.customer_id = t.customer_id
        WHERE {date_sql}
        GROUP BY t.customer_id, c.customer_name
        ORDER BY total_spend DESC
        LIMIT {limit}
        """.strip()
        return QueryPlan(
            intent="rank_customers_by_spend",
            grain="customer",
            filters={"order_date": ym},
            metrics=["total_spend", "order_count"],
            unique_key=["customer_id"],
            route="RETRIEVE",
            sql=sql,
        )

    # --- Q2: breakdown chi tieu theo category cho 1 nhom khach hang (follow-up) ---
    if ("categor" in q or "danh muc" in q) and ("breakdown" in q or "phan tich" in q or "for them" in q or is_followup):
        cohort_filter = "1=1"
        if cohort is not None:
            ids = cohort.as_id_list("customer_id")
            if ids:
                id_list = ",".join(f"'{i}'" for i in ids)
                cohort_filter = f"t.customer_id IN ({id_list})"
        sql = f"""
        SELECT t.customer_id, p.category,
               SUM(t.gross_amount) AS total_spend
        FROM transactions t
        JOIN products p ON p.product_id = t.product_id
        WHERE {date_sql} AND {cohort_filter}
        GROUP BY t.customer_id, p.category
        ORDER BY t.customer_id, total_spend DESC
        """.strip()
        return QueryPlan(
            intent="breakdown_spend_by_category_for_cohort",
            grain="customer_category",
            filters={"order_date": ym, "cohort": "reused_from_previous_turn"},
            metrics=["total_spend"],
            cohort_reference=True,
            unique_key=["customer_id", "category"],
            route="RETRIEVE",
            sql=sql,
        )

    # --- Q3: transactions chi tiet cho top 1 khach hang ---
    if ("transaction" in q or "line item" in q or "giao dich" in q) and (
        "top customer" in q or "khach hang dau" in q or is_followup
    ):
        cohort_filter = "1=1"
        if cohort is not None:
            ids = cohort.as_id_list("customer_id")
            if ids:
                top_id = ids[0]
                cohort_filter = f"t.customer_id = '{top_id}'"
        sql = f"""
        SELECT t.txn_id, t.order_id, t.order_date, t.customer_id, t.product_id,
               t.qty, t.unit_price, t.discount_pct, t.gross_amount,
               t.sales_channel, t.payment_method
        FROM transactions t
        WHERE {date_sql} AND {cohort_filter}
        ORDER BY t.order_date
        """.strip()
        return QueryPlan(
            intent="list_transactions_for_top_customer",
            grain="transaction",
            filters={"order_date": ym, "cohort": "top_customer_from_previous_turn"},
            metrics=[],
            cohort_reference=True,
            unique_key=["txn_id"],
            route="RETRIEVE",
            sql=sql,
        )

    # --- Q4: doanh thu theo category Q1 2026 ---
    if ("categor" in q or "danh muc" in q) and ("revenue" in q or "doanh thu" in q) and not is_followup:
        sql = f"""
        SELECT p.category, SUM(t.gross_amount) AS total_revenue
        FROM transactions t
        JOIN products p ON p.product_id = t.product_id
        WHERE {date_sql}
        GROUP BY p.category
        ORDER BY total_revenue DESC
        """.strip()
        return QueryPlan(
            intent="rank_categories_by_revenue",
            grain="category",
            filters={"order_date": ym},
            metrics=["total_revenue"],
            unique_key=["category"],
            route="RETRIEVE",
            sql=sql,
        )

    # --- Q5: kenh ban hang co avg order value cao nhat ---
    if ("channel" in q or "kenh" in q) and ("average" in q or "avg" in q or "trung binh" in q):
        sql = f"""
        WITH order_value AS (
            SELECT t.order_id, t.sales_channel, SUM(t.gross_amount) AS order_total
            FROM transactions t
            WHERE {date_sql}
            GROUP BY t.order_id, t.sales_channel
        )
        SELECT sales_channel, AVG(order_total) AS avg_order_value
        FROM order_value
        GROUP BY sales_channel
        ORDER BY avg_order_value DESC
        """.strip()
        return QueryPlan(
            intent="rank_channels_by_avg_order_value",
            grain="sales_channel",
            filters={"order_date": ym},
            metrics=["avg_order_value"],
            unique_key=["sales_channel"],
            route="RETRIEVE",
            sql=sql,
        )

    # --- Q6: top 5 quoc gia theo doanh thu ---
    if ("countr" in q or "quoc gia" in q) and ("revenue" in q or "doanh thu" in q) and not is_followup:
        limit = 5
        m = re.search(r"top\s+(\d+)", q)
        if m:
            limit = int(m.group(1))
        sql = f"""
        SELECT c.country, SUM(t.gross_amount) AS total_revenue
        FROM transactions t
        JOIN customers c ON c.customer_id = t.customer_id
        WHERE {date_sql}
        GROUP BY c.country
        ORDER BY total_revenue DESC
        LIMIT {limit}
        """.strip()
        return QueryPlan(
            intent="rank_countries_by_revenue",
            grain="country",
            filters={"order_date": ym},
            metrics=["total_revenue"],
            unique_key=["country"],
            route="RETRIEVE",
            sql=sql,
        )

    # --- Q7: doanh thu theo tier cho nhom quoc gia (follow-up) ---
    if ("tier" in q) and ("revenue" in q or "doanh thu" in q):
        cohort_filter = "1=1"
        if cohort is not None:
            ids = cohort.as_id_list("country")
            if ids:
                id_list = ",".join(f"'{i}'" for i in ids)
                cohort_filter = f"c.country IN ({id_list})"
        sql = f"""
        SELECT c.country, c.tier, SUM(t.gross_amount) AS total_revenue
        FROM transactions t
        JOIN customers c ON c.customer_id = t.customer_id
        WHERE {date_sql} AND {cohort_filter}
        GROUP BY c.country, c.tier
        ORDER BY c.country, total_revenue DESC
        """.strip()
        return QueryPlan(
            intent="breakdown_revenue_by_tier_for_cohort",
            grain="country_tier",
            filters={"order_date": ym, "cohort": "reused_from_previous_turn"},
            metrics=["total_revenue"],
            cohort_reference=True,
            unique_key=["country", "tier"],
            route="RETRIEVE",
            sql=sql,
        )

    return QueryPlan(
        intent="out_of_scope_or_unrecognized",
        route="OTHER",
        reasoning="Cau hoi khong khop mau nao trong bo lap ke hoach offline (mock).",
    )
