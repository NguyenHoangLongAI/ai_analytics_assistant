"""
core/logging_utils.py - Ghi log van hanh co ban (JSONL): do tre tung buoc,
so dong du lieu, loai loi (neu co). Phuc vu debug va giam sat toi thieu.
"""
import json
import time
from typing import Any, Dict

from config.settings import settings


def log_event(event: Dict[str, Any]) -> None:
    event = dict(event)
    event.setdefault("ts", time.time())
    try:
        with open(settings.OPERATIONAL_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    except Exception:
        # Logging khong bao gio duoc lam sap he thong chinh
        pass
