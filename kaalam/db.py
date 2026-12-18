"""SQLite storage. One shared connection guarded by a lock (local, single-machine app)."""
import json
import sqlite3
import threading

from .util import now, ts

SCHEMA = """
CREATE TABLE IF NOT EXISTS business(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL, industry TEXT NOT NULL, location TEXT NOT NULL,
  modules TEXT NOT NULL,
  sample_mode INTEGER NOT NULL DEFAULT 1,
  simulate INTEGER NOT NULL DEFAULT 0,
  api_key TEXT, webhook_url TEXT,
  created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS branches(
  id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES business(id),
  name TEXT NOT NULL, location TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES business(id),
  username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('admin','manager','staff')),
  branch_id INTEGER REFERENCES branches(id),
  pin_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);

CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS products(
  id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES business(id),
  branch_id INTEGER NOT NULL REFERENCES branches(id),
  sku TEXT NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL, unit TEXT NOT NULL,
  quantity REAL NOT NULL DEFAULT 0, reorder_level REAL NOT NULL DEFAULT 0,
  unit_cost REAL NOT NULL DEFAULT 0, gst_rate REAL NOT NULL DEFAULT 18,
  rack TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(branch_id, sku));

CREATE TABLE IF NOT EXISTS inventory_transactions(
  id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES products(id),
  type TEXT NOT NULL CHECK(type IN ('in','out','adjust')),
  quantity REAL NOT NULL, delta REAL NOT NULL, balance_after REAL NOT NULL,
  reason TEXT, ref_type TEXT, ref_id INTEGER,
  source TEXT NOT NULL DEFAULT 'web', user_id INTEGER REFERENCES users(id),
  timestamp TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_txn_prod_time ON inventory_transactions(product_id, timestamp);
CREATE INDEX IF NOT EXISTS ix_txn_time ON inventory_transactions(timestamp);

CREATE TABLE IF NOT EXISTS customers(
  id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES business(id),
  branch_id INTEGER NOT NULL REFERENCES branches(id),
  name TEXT NOT NULL, contact_person TEXT, phone TEXT, email TEXT, city TEXT,
  status TEXT NOT NULL CHECK(status IN ('lead','enquiry','follow_up','won','lost')),
  owner_user_id INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS interactions(
  id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id),
  user_id INTEGER REFERENCES users(id), kind TEXT NOT NULL, note TEXT NOT NULL,
  follow_up_date TEXT,
  status TEXT NOT NULL CHECK(status IN ('open','done','none')),
  created_at TEXT NOT NULL, completed_at TEXT);
CREATE INDEX IF NOT EXISTS ix_int_cust ON interactions(customer_id);

CREATE TABLE IF NOT EXISTS employees(
  id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES business(id),
  branch_id INTEGER NOT NULL REFERENCES branches(id),
  emp_code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, role_title TEXT,
  department TEXT NOT NULL, shift TEXT NOT NULL CHECK(shift IN ('A','B')),
  active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS attendance(
  id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL REFERENCES employees(id),
  date TEXT NOT NULL, check_in TEXT, check_out TEXT,
  status TEXT NOT NULL CHECK(status IN ('present','late','absent','leave')),
  source TEXT NOT NULL DEFAULT 'web', marked_at TEXT NOT NULL,
  UNIQUE(employee_id, date));
CREATE INDEX IF NOT EXISTS ix_att_date ON attendance(date);

CREATE TABLE IF NOT EXISTS attendance_audit(
  id INTEGER PRIMARY KEY, attendance_id INTEGER REFERENCES attendance(id),
  employee_id INTEGER NOT NULL REFERENCES employees(id), date TEXT NOT NULL,
  changed_by INTEGER REFERENCES users(id), old_value TEXT, new_value TEXT,
  reason TEXT NOT NULL, timestamp TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS suppliers(
  id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES business(id),
  name TEXT NOT NULL, contact_person TEXT, phone TEXT, city TEXT, category TEXT,
  token TEXT NOT NULL UNIQUE);

CREATE TABLE IF NOT EXISTS orders(
  id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES business(id),
  branch_id INTEGER NOT NULL REFERENCES branches(id),
  order_no TEXT NOT NULL UNIQUE,
  type TEXT NOT NULL CHECK(type IN ('purchase','sales')),
  supplier_id INTEGER REFERENCES suppliers(id), customer_id INTEGER REFERENCES customers(id),
  product_id INTEGER NOT NULL REFERENCES products(id), quantity REAL NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('Placed','Processing','Dispatched','In Transit','Delivered')),
  expected_delivery TEXT NOT NULL, owner_user_id INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, delivered_at TEXT,
  stock_posted INTEGER NOT NULL DEFAULT 0);

CREATE TABLE IF NOT EXISTS order_status_history(
  id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
  status TEXT NOT NULL, note TEXT, expected_delivery TEXT,
  updated_by_user_id INTEGER REFERENCES users(id), updated_by_label TEXT,
  timestamp TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_osh_order ON order_status_history(order_id, timestamp);

CREATE TABLE IF NOT EXISTS alerts(
  id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES business(id),
  branch_id INTEGER REFERENCES branches(id),
  type TEXT NOT NULL, record_type TEXT NOT NULL, record_id INTEGER NOT NULL,
  priority TEXT NOT NULL CHECK(priority IN ('high','medium','low')),
  title TEXT NOT NULL, detail TEXT, suggestion TEXT,
  owner_user_id INTEGER REFERENCES users(id),
  status TEXT NOT NULL CHECK(status IN ('open','acknowledged','resolved')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  acknowledged_at TEXT, acknowledged_by INTEGER REFERENCES users(id),
  resolved_at TEXT, resolved_by INTEGER REFERENCES users(id), resolution_note TEXT);
CREATE INDEX IF NOT EXISTS ix_alert_key ON alerts(type, record_type, record_id, status);

CREATE TABLE IF NOT EXISTS activity_log(
  id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES business(id),
  branch_id INTEGER, user_id INTEGER, actor_label TEXT,
  action TEXT NOT NULL, record_type TEXT NOT NULL, record_id INTEGER,
  summary TEXT NOT NULL, timestamp TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_act_time ON activity_log(timestamp);

CREATE TABLE IF NOT EXISTS count_checks(
  id INTEGER PRIMARY KEY, branch_id INTEGER NOT NULL REFERENCES branches(id),
  product_id INTEGER NOT NULL REFERENCES products(id), date TEXT NOT NULL, shift TEXT NOT NULL,
  expected_qty REAL NOT NULL, counted_qty REAL NOT NULL,
  user_id INTEGER REFERENCES users(id), timestamp TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS shift_closures(
  id INTEGER PRIMARY KEY, branch_id INTEGER NOT NULL REFERENCES branches(id),
  date TEXT NOT NULL, shift TEXT NOT NULL, closed_by INTEGER REFERENCES users(id),
  timestamp TEXT NOT NULL, UNIQUE(branch_id, date, shift));

CREATE TABLE IF NOT EXISTS calendar_events(
  id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES business(id),
  date TEXT NOT NULL, name TEXT NOT NULL, multiplier REAL NOT NULL DEFAULT 1,
  created_by INTEGER REFERENCES users(id), created_at TEXT NOT NULL);
"""

TABLES = [
    "calendar_events", "shift_closures", "count_checks", "activity_log", "alerts",
    "order_status_history", "orders", "suppliers", "attendance_audit", "attendance",
    "employees", "interactions", "customers", "inventory_transactions", "products",
    "sessions", "users", "branches", "business",
]


class Store:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # --- query helpers ---
    def q(self, sql, args=()):
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        r = self.conn.execute(sql, args).fetchone()
        return dict(r) if r else None

    def val(self, sql, args=()):
        r = self.conn.execute(sql, args).fetchone()
        return r[0] if r else None

    def ex(self, sql, args=()):
        return self.conn.execute(sql, args).lastrowid

    def many(self, sql, rows):
        self.conn.executemany(sql, rows)

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def wipe(self):
        self.conn.execute("PRAGMA foreign_keys=OFF")
        for t in TABLES:
            self.conn.execute("DROP TABLE IF EXISTS " + t)
        self.conn.commit()
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def business(self):
        return self.one("SELECT * FROM business ORDER BY id LIMIT 1")

    def modules(self):
        b = self.business()
        return set(json.loads(b["modules"])) if b else set()

    def log(self, action, record_type, record_id, summary, user=None, branch_id=None,
            when=None, actor_label=None):
        biz = self.business()
        self.ex(
            "INSERT INTO activity_log(business_id, branch_id, user_id, actor_label, action, record_type,"
            " record_id, summary, timestamp) VALUES(?,?,?,?,?,?,?,?,?)",
            (biz["id"], branch_id, user["id"] if user else None,
             actor_label or (user["display_name"] if user else "System"),
             action, record_type, record_id, summary, when or ts(now())))
