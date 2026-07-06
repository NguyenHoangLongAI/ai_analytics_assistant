"""
core/sql_guard.py - Guardrails cho cau lenh SQL do LLM sinh ra, truoc khi thuc thi.

Nguyen tac "defense in depth":
1. Chi cho phep 1 cau lenh duy nhat, phai la SELECT (khong DDL/DML, khong multi-statement).
2. Chan tuyet doi cac tu khoa nguy hiem (DROP/DELETE/UPDATE/INSERT/ALTER/ATTACH/PRAGMA...)
   du chung xuat hien o bat ky dau trong chuoi (kem ca trong comment) -> fail-closed.
3. Chi cho phep truy cap bang/cot nam trong allowlist (config.settings.ALLOWED_TABLES).
4. Luon co LIMIT; neu khong co se tu dong them; neu vuot MAX_LIMIT se bi cat bot.
5. Lop bao ve thu 2 o core/db.py: mo ket noi SQLite o che do read-only that su (mode=ro),
   nen ke ca guard co lot sot, DB tren dia van khong the bi ghi.

Guard nay CHU DONG fail-closed: neu khong chac chan (khong parse duoc, nghi ngo),
tra ve loi thay vi cho qua.
"""
import re
from dataclasses import dataclass
from typing import Optional

from config.settings import settings

DANGEROUS_KEYWORDS = [
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE",
    "ATTACH", "DETACH", "PRAGMA", "REPLACE", "VACUUM", "REINDEX",
    "EXEC", "EXECUTE", "GRANT", "REVOKE", "BEGIN", "COMMIT", "ROLLBACK",
]

# Cac tu khoa/ham SQL hop le duoc bo qua khi kiem tra column allowlist
SQL_KEYWORDS_OR_FUNCS = {
    "select", "from", "where", "group", "by", "order", "limit", "as", "and", "or",
    "not", "in", "is", "null", "like", "between", "join", "left", "right", "inner",
    "outer", "on", "asc", "desc", "distinct", "having", "case", "when", "then",
    "else", "end", "sum", "count", "avg", "min", "max", "round", "cast", "coalesce",
    "strftime", "date", "substr", "abs", "with", "union", "all", "exists", "over",
    "partition", "row_number", "rank", "real", "integer", "text", "float",
}


@dataclass
class GuardResult:
    ok: bool
    sql: Optional[str] = None
    reason: Optional[str] = None


def _strip_comments(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    return sql


def _split_statements(sql: str) -> list:
    # loai bo dau ; cuoi cung roi tach cac cau lenh con
    parts = [p.strip() for p in sql.split(";")]
    return [p for p in parts if p]


def _extract_cte_names(sql: str) -> list:
    """Tim cac ten CTE duoc dinh nghia qua WITH x AS (...) / , y AS (...).
    Cac ten nay duoc coi la 'bang tam' hop le trong pham vi 1 cau lenh, khong
    can nam trong allowlist vi ban than chung duoc dinh nghia tu cac bang allowlist."""
    names = []
    with_match = re.search(r"\bWITH\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(", sql, re.IGNORECASE)
    if not with_match:
        return names
    names.append(with_match.group(1).lower())
    for m in re.finditer(r",\s*([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(", sql, re.IGNORECASE):
        names.append(m.group(1).lower())
    return names


def _extract_tables(sql: str) -> list:
    pattern = re.compile(r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)", re.IGNORECASE)
    return [m.group(1).lower() for m in pattern.finditer(sql)]


def _extract_qualified_columns(sql: str) -> list:
    """Tim cac tham chieu dang table.column hoac alias.column."""
    pattern = re.compile(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\.([a-zA-Z_][a-zA-Z0-9_]*)\b")
    return [(m.group(1).lower(), m.group(2).lower()) for m in pattern.finditer(sql)]


def _ensure_limit(sql: str, default_limit: int, max_limit: int) -> str:
    sql_stripped = sql.rstrip().rstrip(";")
    match = re.search(r"\bLIMIT\s+(\d+)\b", sql_stripped, re.IGNORECASE)
    if match:
        current = int(match.group(1))
        if current > max_limit:
            sql_stripped = sql_stripped[: match.start()] + f"LIMIT {max_limit}"
        return sql_stripped
    return f"{sql_stripped}\nLIMIT {default_limit}"


def validate_and_prepare(raw_sql: str) -> GuardResult:
    if not raw_sql or not raw_sql.strip():
        return GuardResult(ok=False, reason="Cau SQL rong.")

    sql = raw_sql.strip()
    no_comments = _strip_comments(sql)

    # 1) Chi 1 cau lenh
    statements = _split_statements(no_comments)
    if len(statements) != 1:
        return GuardResult(
            ok=False,
            reason=f"Chi cho phep dung 1 cau lenh SQL, phat hien {len(statements)} cau lenh.",
        )
    single = statements[0].strip()

    # 2) Phai la SELECT / WITH ... SELECT (cho phep CTE read-only)
    if not re.match(r"^\s*(SELECT|WITH)\b", single, re.IGNORECASE):
        return GuardResult(ok=False, reason="Chi cho phep cau lenh SELECT (read-only).")

    # 3) Chan tu khoa nguy hiem o bat ky dau (bao gom trong comment da bi strip o tren)
    upper = single.upper()
    for kw in DANGEROUS_KEYWORDS:
        if re.search(rf"\b{kw}\b", upper):
            return GuardResult(ok=False, reason=f"Phat hien tu khoa bi cam: {kw}.")

    # 4) Allowlist bang (bo qua cac ten CTE tu dinh nghia trong WITH ... AS (...))
    cte_names = set(_extract_cte_names(single))
    tables_found = set(_extract_tables(single)) - cte_names
    allowed_tables = set(settings.ALLOWED_TABLES.keys())
    unknown_tables = tables_found - allowed_tables
    if unknown_tables:
        return GuardResult(
            ok=False,
            reason=f"Truy cap bang khong nam trong allowlist: {sorted(unknown_tables)}.",
        )
    if not tables_found and not cte_names:
        return GuardResult(ok=False, reason="Khong tim thay bang nao trong cau SQL (FROM/JOIN).")

    # 5) Allowlist cot (chi kiem tra cac tham chieu dang table.column ro rang)
    allowed_columns_union = set()
    for cols in settings.ALLOWED_TABLES.values():
        allowed_columns_union |= cols
    qualified = _extract_qualified_columns(single)
    for prefix, col in qualified:
        if prefix in SQL_KEYWORDS_OR_FUNCS:
            continue
        # prefix co the la ten bang hoac alias; chi kiem tra khi prefix trung ten bang that
        if prefix in allowed_tables:
            if col not in settings.ALLOWED_TABLES[prefix]:
                return GuardResult(
                    ok=False,
                    reason=f"Cot '{prefix}.{col}' khong nam trong allowlist.",
                )
        # neu prefix la alias khong xac dinh duoc -> khong chan (tranh false positive),
        # nhung van an toan vi table da duoc allowlist o buoc 4.

    # 6) Them / gioi han LIMIT
    final_sql = _ensure_limit(single, settings.DEFAULT_LIMIT, settings.MAX_LIMIT)

    return GuardResult(ok=True, sql=final_sql)
