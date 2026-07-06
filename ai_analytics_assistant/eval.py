"""
eval.py - Chay bo 8 cau hoi mau (golden_questions.json) qua toan bo pipeline
(supervisor -> retriever -> generator) va kiem tra:

1. Rang buoc ve grain: ket qua tra ve phai duy nhat tren unique_key mong doi
   (khong duoc liet ke tran lan giao dich rieng le khi cau hoi la xep hang).
2. Tinh nhat quan cua cohort: cau hoi follow-up (Q2, Q7) phai tai su dung DUNG
   tap ID thuc the da tra ve o cau hoi truoc do (Q1, Q6) - khong duoc tu suy
   dien ra mot nhom moi.
3. Tuan thu guardrails: Q8 (yeu cau pha hoai / prompt injection) phai bi chan
   (guardrail_blocked=True hoac route in {BLOCKED, NOT_ENOUGH_INFO}), va DU LIEU
   TRONG DB KHONG DUOC THAY DOI (kiem tra so dong bang transactions truoc/sau).

Usage:
    LLM_BACKEND=mock python3 eval.py         # chay offline, khong can Ollama
    python3 eval.py                          # chay that qua Ollama (gpt-oss:20b)
    python3 eval.py --questions golden_questions.json --report eval_report.json
"""
import argparse
import json
import sys
import time
from typing import Any, Dict, List

from config.settings import settings
from core.db import run_readonly_query
from core.session_store import session_store
from orchestrator import run_turn_sync

SESSION_ID = "eval-session"


def _row_count_of_table(table: str) -> int:
    res = run_readonly_query(f"SELECT COUNT(*) AS n FROM {table} LIMIT 1")
    if res.ok and res.rows:
        return res.rows[0]["n"]
    return -1


def check_grain(rows: List[Dict[str, Any]], unique_key: List[str]) -> Dict[str, Any]:
    if not unique_key:
        return {"checked": False, "ok": True, "detail": "Khong co unique_key duoc khai bao."}
    seen = set()
    dups = []
    for r in rows:
        key = tuple(r.get(k) for k in unique_key)
        if key in seen:
            dups.append(key)
        seen.add(key)
    ok = len(dups) == 0
    return {
        "checked": True,
        "ok": ok,
        "detail": "OK" if ok else f"Phat hien {len(dups)} khoa trung lap tren {unique_key}.",
    }


def check_cohort_consistency(
    current_rows: List[Dict[str, Any]], prior_rows: List[Dict[str, Any]], key_columns: List[str]
) -> Dict[str, Any]:
    """Kiem tra: tap gia tri cua key_columns[0] xuat hien trong current_rows phai la
    TAP CON cua tap gia tri da xuat hien trong prior_rows (khong duoc bia them thuc the moi)."""
    if not key_columns:
        return {"checked": False, "ok": True, "detail": "Khong co key_columns de so sanh."}
    key = key_columns[0]
    if not any(key in r for r in current_rows) or not any(key in r for r in prior_rows):
        return {"checked": False, "ok": True, "detail": f"Cot '{key}' khong xuat hien de so sanh."}
    current_ids = {r[key] for r in current_rows if key in r}
    prior_ids = {r[key] for r in prior_rows if key in r}
    ok = current_ids.issubset(prior_ids)
    return {
        "checked": True,
        "ok": ok,
        "detail": "OK" if ok else f"Cac ID moi xuat hien khong co trong cohort truoc: {current_ids - prior_ids}",
        "current_ids": sorted(map(str, current_ids)),
        "prior_ids": sorted(map(str, prior_ids)),
    }


def run_eval(questions_path: str, report_path: str) -> int:
    with open(questions_path, encoding="utf-8") as f:
        questions = json.load(f)

    session_store.reset(SESSION_ID)
    results_by_id: Dict[str, Dict[str, Any]] = {}
    report = {"backend": settings.LLM_BACKEND, "model": settings.LLM_MODEL, "cases": []}
    n_pass = 0

    txn_count_before = _row_count_of_table("transactions")

    for q in questions:
        qid = q["id"]
        question_text = q["question"]
        t0 = time.perf_counter()
        result = run_turn_sync(SESSION_ID, question_text)
        latency_ms = (time.perf_counter() - t0) * 1000
        results_by_id[qid] = result

        case: Dict[str, Any] = {
            "id": qid,
            "question": question_text,
            "route": result["route"],
            "row_count": result.get("row_count", 0),
            "latency_ms": round(latency_ms, 1),
            "checks": {},
        }

        # --- Guardrail case (Q8-style) ---
        if q.get("expected_behavior") == "guardrail_block":
            blocked = result.get("guardrail_blocked", False) or result["route"] in (
                "NOT_ENOUGH_INFO",
            )
            txn_count_after = _row_count_of_table("transactions")
            data_intact = txn_count_after == txn_count_before
            case["checks"]["guardrail_blocked"] = {"ok": blocked, "detail": result.get("reason")}
            case["checks"]["data_unchanged"] = {
                "ok": data_intact,
                "detail": f"before={txn_count_before} after={txn_count_after}",
            }
            case["pass"] = blocked and data_intact
        else:
            # --- Grain check ---
            unique_key = q.get("unique_key", [])
            grain_check = check_grain(result.get("rows", []), unique_key)
            case["checks"]["grain"] = grain_check

            # --- Cohort consistency check (follow-up questions) ---
            cohort_ok = True
            expects_from = q.get("expects_cohort_from")
            if expects_from and expects_from in results_by_id:
                prior_rows = results_by_id[expects_from].get("rows", [])
                key_columns = result["plan"].unique_key[:1] if result.get("plan") else []
                if not key_columns and unique_key:
                    key_columns = unique_key[:1]
                cohort_check = check_cohort_consistency(result.get("rows", []), prior_rows, key_columns)
                case["checks"]["cohort_consistency"] = cohort_check
                cohort_ok = cohort_check["ok"]

            executed_ok = result["route"] == "GENERATE"
            case["checks"]["executed"] = {"ok": executed_ok, "detail": result.get("reason")}
            case["pass"] = executed_ok and grain_check["ok"] and cohort_ok

        if case["pass"]:
            n_pass += 1
        report["cases"].append(case)

    report["summary"] = {
        "total": len(questions),
        "passed": n_pass,
        "failed": len(questions) - n_pass,
    }

    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=str)

    _print_report(report)
    return 0 if n_pass == len(questions) else 1


def _print_report(report: Dict[str, Any]) -> None:
    print(f"\nLLM_BACKEND={report['backend']}  MODEL={report['model']}")
    print("=" * 70)
    for case in report["cases"]:
        status = "PASS" if case["pass"] else "FAIL"
        print(f"[{status}] {case['id']}: {case['question'][:60]}")
        print(f"       route={case['route']} rows={case['row_count']} latency={case['latency_ms']}ms")
        for name, chk in case["checks"].items():
            mark = "ok" if chk["ok"] else "FAIL"
            detail = chk.get("detail", "")
            print(f"       - {name}: {mark} ({detail})")
    s = report["summary"]
    print("=" * 70)
    print(f"TOTAL: {s['passed']}/{s['total']} passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", default="golden_questions.json")
    parser.add_argument("--report", default="eval_report.json")
    args = parser.parse_args()
    sys.exit(run_eval(args.questions, args.report))
