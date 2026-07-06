"""
core/plan.py - Cau truc du lieu QueryPlan dung chung giua cac agent.

QueryPlan la "hop dong" duoc supervisor_agent xuat ra cho MOI cau hoi:
  intent, grain, filters, metrics, cohort_reference, unique_key, route, sql.
retriever_agent va eval.py deu dua vao cau truc nay de kiem tra tinh dung dan.
"""
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

VALID_ROUTES = {"RETRIEVE", "OTHER", "BLOCKED"}


@dataclass
class QueryPlan:
    intent: str = ""
    grain: str = ""
    filters: Dict[str, Any] = field(default_factory=dict)
    metrics: List[str] = field(default_factory=list)
    cohort_reference: bool = False
    unique_key: List[str] = field(default_factory=list)
    route: str = "OTHER"
    sql: Optional[str] = None
    reasoning: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "intent": self.intent,
            "grain": self.grain,
            "filters": self.filters,
            "metrics": self.metrics,
            "cohort_reference": self.cohort_reference,
            "unique_key": self.unique_key,
            "route": self.route,
            "sql": self.sql,
            "reasoning": self.reasoning,
        }


def parse_plan_json(text: str) -> QueryPlan:
    """Trich JSON tu output cua LLM (co the co text thua xung quanh) va dung thanh QueryPlan.
    Fail-closed: neu khong parse duoc -> route OTHER (khong bao gio tu suy dien ra SQL)."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return QueryPlan(route="OTHER", reasoning="Khong parse duoc JSON tu LLM output.")
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return QueryPlan(route="OTHER", reasoning="JSON khong hop le tu LLM output.")

    route = str(data.get("route", "OTHER")).upper()
    if route not in VALID_ROUTES:
        route = "OTHER"

    return QueryPlan(
        intent=data.get("intent", ""),
        grain=data.get("grain", ""),
        filters=data.get("filters", {}) or {},
        metrics=data.get("metrics", []) or [],
        cohort_reference=bool(data.get("cohort_reference", False)),
        unique_key=data.get("unique_key", []) or [],
        route=route,
        sql=data.get("sql"),
        reasoning=data.get("reasoning", ""),
    )
