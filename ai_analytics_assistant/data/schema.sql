-- Trustworthy Analytics Assistant - Sample Schema (SQLite)

CREATE TABLE customers (
  customer_id TEXT PRIMARY KEY,
  customer_name TEXT NOT NULL,
  country TEXT,
  industry TEXT,
  tier TEXT,
  is_partner INTEGER
);

CREATE TABLE products (
  product_id TEXT PRIMARY KEY,
  product_name TEXT NOT NULL,
  category TEXT,
  list_price REAL
);

-- Transactional table at LINE-ITEM grain (multiple rows per order)
CREATE TABLE transactions (
  txn_id TEXT PRIMARY KEY,
  order_id TEXT NOT NULL,
  order_date DATE NOT NULL,
  customer_id TEXT NOT NULL,
  product_id TEXT NOT NULL,
  qty INTEGER NOT NULL,
  unit_price REAL NOT NULL,
  discount_pct REAL,
  gross_amount REAL NOT NULL,
  sales_channel TEXT,
  payment_method TEXT,
  FOREIGN KEY(customer_id) REFERENCES customers(customer_id),
  FOREIGN KEY(product_id) REFERENCES products(product_id)
);

-- Helpful indexes
CREATE INDEX idx_txn_order_date ON transactions(order_date);
CREATE INDEX idx_txn_customer ON transactions(customer_id);
CREATE INDEX idx_txn_product ON transactions(product_id);
