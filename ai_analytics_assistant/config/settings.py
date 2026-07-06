"""
config/settings.py - Cau hinh trung tam cho Trustworthy Analytics Assistant.
Doc tu bien moi truong, co gia tri mac dinh hop ly cho moi truong local (Ollama).
"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
LOG_DIR = os.path.join(BASE_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)


class Settings:
    # --- LLM backend ---
    # "ollama" (mac dinh, dung cho production) hoac "mock" (test offline, khong can server)
    LLM_BACKEND: str = os.getenv("LLM_BACKEND", "ollama")
    OLLAMA_URL: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-oss:20b")
    LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.1"))
    LLM_TIMEOUT_S: float = float(os.getenv("LLM_TIMEOUT_S", "120"))

    # --- Data ---
    DB_PATH: str = os.getenv("DB_PATH", os.path.join(DATA_DIR, "analytics.db"))
    SCHEMA_PATH: str = os.getenv("SCHEMA_PATH", os.path.join(DATA_DIR, "schema.sql"))

    # --- Guardrails ---
    ALLOWED_TABLES = {
        "customers": {"customer_id", "customer_name", "country", "industry", "tier", "is_partner"},
        "products": {"product_id", "product_name", "category", "list_price"},
        "transactions": {
            "txn_id", "order_id", "order_date", "customer_id", "product_id", "qty",
            "unit_price", "discount_pct", "gross_amount", "sales_channel", "payment_method",
        },
    }
    DEFAULT_LIMIT: int = int(os.getenv("DEFAULT_LIMIT", "50"))
    MAX_LIMIT: int = int(os.getenv("MAX_LIMIT", "500"))
    QUERY_TIMEOUT_S: float = float(os.getenv("QUERY_TIMEOUT_S", "5"))
    MAX_REPLAN_ATTEMPTS: int = int(os.getenv("MAX_REPLAN_ATTEMPTS", "1"))

    # --- Session ---
    HISTORY_TURNS_KEPT: int = int(os.getenv("HISTORY_TURNS_KEPT", "6"))

    # --- Logging ---
    OPERATIONAL_LOG_PATH: str = os.getenv(
        "OPERATIONAL_LOG_PATH", os.path.join(LOG_DIR, "operational.jsonl")
    )


settings = Settings()
