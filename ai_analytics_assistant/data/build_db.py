"""
build_db.py - Nap 3 file CSV (customers, products, transactions) vao SQLite
theo dung schema.sql. Chay lai an toan (idempotent): xoa db cu neu ton tai.

Usage:
    python data/build_db.py [--db data/analytics.db]
"""
import argparse
import csv
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build(db_path: str):
    if os.path.exists(db_path):
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    schema_path = os.path.join(HERE, "schema.sql")
    with open(schema_path, encoding="utf-8") as f:
        cur.executescript(f.read())

    customers = load_csv(os.path.join(HERE, "customers.csv"))
    products = load_csv(os.path.join(HERE, "products.csv"))
    transactions = load_csv(os.path.join(HERE, "transactions.csv"))

    cur.executemany(
        "INSERT INTO customers (customer_id, customer_name, country, industry, tier, is_partner) "
        "VALUES (:customer_id, :customer_name, :country, :industry, :tier, :is_partner)",
        customers,
    )
    cur.executemany(
        "INSERT INTO products (product_id, product_name, category, list_price) "
        "VALUES (:product_id, :product_name, :category, :list_price)",
        products,
    )
    cur.executemany(
        "INSERT INTO transactions (txn_id, order_id, order_date, customer_id, product_id, qty, "
        "unit_price, discount_pct, gross_amount, sales_channel, payment_method) "
        "VALUES (:txn_id, :order_id, :order_date, :customer_id, :product_id, :qty, "
        ":unit_price, :discount_pct, :gross_amount, :sales_channel, :payment_method)",
        transactions,
    )

    conn.commit()

    n_cust = cur.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    n_prod = cur.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    n_txn = cur.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    conn.close()

    print(f"[build_db] DB created at {db_path}")
    print(f"[build_db] customers={n_cust} products={n_prod} transactions={n_txn}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=os.path.join(HERE, "analytics.db"))
    args = parser.parse_args()
    build(args.db)
    sys.exit(0)
