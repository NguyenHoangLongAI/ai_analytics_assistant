"""
core/db.py - Lop thuc thi SQL, la tuyen phong thu thu 2 sau sql_guard.py.

Mo ket noi SQLite o CHE DO READ-ONLY THAT SU (uri mode=ro). Ke ca neu sql_guard
co bo sot mot cau lenh ghi du lieu, SQLite se tu chan vi file duoc mo read-only
o cap he dieu hanh/driver, khong phai chi bang quy uoc trong code.
"""
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from config.settings import settings


@dataclass
class QueryResult:
    ok: bool
    columns: List[str] = field(default_factory=list)
    rows: List[Dict[str, Any]] = field(default_factory=list)
    row_count: int = 0
    latency_ms: float = 0.0
    error: Optional[str] = None


def run_readonly_query(sql: str, db_path: Optional[str] = None) -> QueryResult:
    db_path = db_path or settings.DB_PATH
    uri = f"file:{db_path}?mode=ro"
    start = time.perf_counter()
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=settings.QUERY_TIMEOUT_S)
        conn.row_factory = sqlite3.Row
        # Lop bao ve bo sung: ep SQLite tu choi bat ky thao tac ghi nao trong phien nay
        conn.execute("PRAGMA query_only = ON;")
        cur = conn.execute(sql)
        rows = cur.fetchall()
        columns = [d[0] for d in cur.description] if cur.description else []
        result_rows = [dict(r) for r in rows]
        conn.close()
        latency_ms = (time.perf_counter() - start) * 1000
        return QueryResult(
            ok=True,
            columns=columns,
            rows=result_rows,
            row_count=len(result_rows),
            latency_ms=latency_ms,
        )
    except Exception as e:
        latency_ms = (time.perf_counter() - start) * 1000
        return QueryResult(ok=False, error=str(e), latency_ms=latency_ms)
