"""HTTP API + static files + live updates (Server-Sent Events). Python standard library only."""
import csv
import hashlib
import io
import json
import mimetypes
import os
import queue
import random
import re
import secrets
import socket
import subprocess
import threading
import time
import traceback
from datetime import timedelta
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

from . import alerts, assistant, forecast, seed, snapshot
from .util import now, ts, parse, qty, when, SHIFTS, WORK_START, WORK_END, at_hour, check_pin

ROLE_RANK = {"staff": 1, "manager": 2, "admin": 3}
STAGES = ["Placed", "Processing", "Dispatched", "In Transit", "Delivered"]
MODULES = ["inventory", "customers", "employees", "supply_chain"]
CUSTOMER_STATUS = ["lead", "enquiry", "follow_up", "won", "lost"]


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


class Raw:
    def __init__(self, body, ctype, filename=None):
        self.body, self.ctype, self.filename = body, ctype, filename


def bad(msg):
    raise ApiError(400, msg)


def num(v, name, minimum=None, allow_zero=True):
    try:
        f = float(v)
    except (TypeError, ValueError):
        bad("%s must be a number." % name)
    if f != f or f in (float("inf"), float("-inf")):
        bad("%s must be a number." % name)
    if minimum is not None and (f < minimum or (not allow_zero and f == 0)):
        bad("%s must be %s %s." % (name, "more than" if not allow_zero else "at least", ("%g" % minimum)))
    return f


def text(v, name, required=True, max_len=300):
    s = ("" if v is None else str(v)).strip()
    if required and not s:
        bad("Please enter %s." % name)
    return s[:max_len]


def when_input(v, name):
    try:
        t = parse(v)
    except (TypeError, ValueError):
        t = None
    if t is None:
        bad("Please pick a valid %s." % name)
    return t


def lan_ip():
    for target in ("10.255.255.255", "192.168.1.1", "8.8.8.8"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((target, 1))
            ip = s.getsockname()[0]
            s.close()
            if not ip.startswith("127."):
                return ip
        except OSError:
            pass
    return "127.0.0.1"


class Hub:
    """Fan-out of live events to every open browser (Server-Sent Events)."""

    def __init__(self):
        self.clients = set()
        self.lock = threading.Lock()
        self.version = 0

    def subscribe(self):
        q = queue.Queue(maxsize=200)
        with self.lock:
            self.clients.add(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            self.clients.discard(q)

    def publish(self, event):
        with self.lock:
            self.version += 1
            event["v"] = self.version
            for q in list(self.clients):
                try:
                    q.put_nowait(event)
                except queue.Full:
                    pass


class App:
    def __init__(self, store, root, port):
        self.store = store
        self.root = root
        self.static_dir = os.path.join(root, "static")
        self.data_dir = os.path.join(root, "data")
        self.port = port
        self.hub = Hub()
        self.qr_bin = os.path.join(self.data_dir, "bin", "qrgen")
        self.qr_ready = os.path.exists(self.qr_bin)
        self.routes = []
        r = self.routes.append
        r(("POST", r"/api/login", self.login, "public"))
        r(("POST", r"/api/logout", self.logout, "staff"))
        r(("GET", r"/api/session", self.session, "staff"))
        r(("GET", r"/api/bootstrap", self.bootstrap, "staff"))
        r(("GET", r"/api/snapshot", self.snapshot, "staff"))
        r(("GET", r"/api/products/(\d+)", self.product_detail, "staff"))
        r(("POST", r"/api/products", self.product_create, "manager"))
        r(("PUT", r"/api/products/(\d+)", self.product_update, "manager"))
        r(("POST", r"/api/stock", self.stock, "staff"))
        r(("POST", r"/api/customers", self.customer_create, "manager"))
        r(("PUT", r"/api/customers/(\d+)", self.customer_update, "manager"))
        r(("POST", r"/api/customers/(\d+)/interactions", self.interaction_add, "staff"))
        r(("POST", r"/api/interactions/(\d+)/done", self.interaction_done, "staff"))
        r(("POST", r"/api/interactions/(\d+)/reschedule", self.interaction_reschedule, "staff"))
        r(("POST", r"/api/employees", self.employee_create, "manager"))
        r(("GET", r"/api/attendance", self.attendance_day, "staff"))
        r(("POST", r"/api/attendance/checkin", self.checkin, "staff"))
        r(("POST", r"/api/attendance/checkout", self.checkout, "staff"))
        r(("POST", r"/api/attendance/mark", self.attendance_mark, "manager"))
        r(("POST", r"/api/attendance/(\d+)/correct", self.attendance_correct, "manager"))
        r(("GET", r"/api/attendance/audit", self.attendance_audit, "manager"))
        r(("POST", r"/api/orders", self.order_create, "manager"))
        r(("POST", r"/api/orders/(\d+)/status", self.order_status, "staff"))
        r(("GET", r"/api/supplier/([\w-]+)", self.supplier_view, "public"))
        r(("POST", r"/api/supplier/([\w-]+)/orders/(\d+)", self.supplier_update, "public"))
        r(("POST", r"/api/alerts/(\d+)/ack", self.alert_ack, "manager"))
        r(("POST", r"/api/alerts/(\d+)/resolve", self.alert_resolve, "manager"))
        r(("GET", r"/api/shift", self.shift_status, "staff"))
        r(("POST", r"/api/counts", self.count_add, "staff"))
        r(("POST", r"/api/shift/close", self.shift_close, "staff"))
        r(("POST", r"/api/calendar", self.calendar_add, "manager"))
        r(("DELETE", r"/api/calendar/(\d+)", self.calendar_delete, "manager"))
        r(("GET", r"/api/reports", self.reports, "manager"))
        r(("GET", r"/api/export/(\w+)\.csv", self.export, "manager"))
        r(("POST", r"/api/import/products", self.import_products, "manager"))
        r(("PUT", r"/api/business", self.business_update, "admin"))
        r(("PUT", r"/api/admin/settings", self.settings_update, "admin"))
        r(("POST", r"/api/admin/apikey", self.apikey_new, "admin"))
        r(("POST", r"/api/admin/reset", self.reset_demo, "admin"))
        r(("POST", r"/api/v1/stock", self.external_stock, "public"))
        r(("GET", r"/api/network", self.network, "staff"))
        r(("POST", r"/api/assistant", self.assistant, "staff"))
        r(("GET", r"/api/assistant", self.assistant_status, "staff"))
        self.routes = [(m, re.compile("^" + p + "$"), f, role) for m, p, f, role in self.routes]

    # ------------------------------------------------------------------ helpers
    def auth(self, headers, qs):
        token = None
        h = headers.get("Authorization", "")
        if h.startswith("Bearer "):
            token = h[7:].strip()
        token = token or qs.get("token")
        if not token:
            raise ApiError(401, "Please sign in.")
        u = self.store.one("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND u.active=1",
                           (token,))
        if not u:
            raise ApiError(401, "Your session has ended. Please sign in again.")
        u.pop("pin_hash", None)
        return u

    def changed(self, kind, summary, user=None):
        """After every write: re-check alert rules, save, push a live update to every screen."""
        res = alerts.evaluate(self.store, now())
        self.store.commit()
        self.hub.publish({"type": "change", "kind": kind, "summary": summary,
                          "by": user["display_name"] if user else "System", "at": ts(now()),
                          "alerts": [{"title": a["title"], "priority": a["priority"], "owner_user_id": a["owner_user_id"]}
                                     for a in res["created"]],
                          "resolved": [a["title"] for a in res["resolved"]]})
        return res

    def branch_name(self, bid):
        return self.store.val("SELECT name FROM branches WHERE id=?", (bid,)) or ""

    def product(self, pid):
        p = self.store.one("SELECT * FROM products WHERE id=?", (pid,))
        if not p:
            raise ApiError(404, "That item was not found.")
        return p

    def need_module(self, m):
        if m not in self.store.modules():
            bad("The %s module is turned off in Settings." % m.replace("_", " "))

    def strip_cost(self, user, rows):
        if ROLE_RANK[user["role"]] >= 2:
            return rows
        for r in rows:
            r.pop("unit_cost", None)
        return rows

    def pending_orders(self):
        return self.store.q("SELECT * FROM orders WHERE status!='Delivered'")

    def current_shift(self, t):
        for sh, (s0, s1) in SHIFTS.items():
            if s0 <= t.hour < s1:
                return sh
        return None

    # ------------------------------------------------------------------ auth
    def login(self, user, body, qs, args):
        un = text(body.get("username"), "your username").lower()
        pin = text(body.get("pin"), "your PIN")
        u = self.store.one("SELECT * FROM users WHERE username=? AND active=1", (un,))
        if not u or not check_pin(pin, u["pin_hash"]):
            raise ApiError(401, "Username or PIN is not correct.")
        token = secrets.token_urlsafe(24)
        self.store.ex("INSERT INTO sessions(token, user_id, created_at) VALUES(?,?,?)", (token, u["id"], ts(now())))
        self.store.commit()
        u.pop("pin_hash")
        return {"token": token, "user": u}

    def logout(self, user, body, qs, args):
        self.store.ex("DELETE FROM sessions WHERE user_id=? AND token=?", (user["id"], qs.get("_token", "")))
        self.store.commit()
        return {"ok": True}

    def session(self, user, body, qs, args):
        return {"user": user}

    def network(self, user, body, qs, args):
        ip = lan_ip()
        return {"ip": ip, "port": self.port, "base_url": "http://%s:%d" % (ip, self.port), "qr": self.qr_ready}

    # ------------------------------------------------------------------ bootstrap
    def bootstrap(self, user, body, qs, args):
        st = self.store
        t = now()
        biz = st.business()
        mgr = ROLE_RANK[user["role"]] >= 2
        pending = self.pending_orders()
        products = st.q("SELECT * FROM products ORDER BY name")
        for p in products:
            fc = forecast.product_forecast(st, p, t, pending)
            p["forecast"] = {k: fc[k] for k in ("runout_at", "reorder_at", "pace", "pace_actual", "pace_expected",
                                                 "at_risk", "next_4h", "daily_mean", "booked", "incoming",
                                                 "late_incoming")}
        self.strip_cost(user, products)
        customers = st.q("SELECT * FROM customers ORDER BY name")
        interactions = st.q("SELECT i.*, u.display_name AS by_name FROM interactions i LEFT JOIN users u"
                            " ON u.id=i.user_id ORDER BY i.created_at DESC")
        orders = st.q("SELECT o.*, p.name AS product, p.unit, p.sku, s.name AS supplier, c.name AS customer FROM orders o"
                      " JOIN products p ON p.id=o.product_id LEFT JOIN suppliers s ON s.id=o.supplier_id"
                      " LEFT JOIN customers c ON c.id=o.customer_id ORDER BY o.created_at DESC")
        hist = {}
        for h in st.q("SELECT * FROM order_status_history ORDER BY timestamp, id"):
            hist.setdefault(h["order_id"], []).append(h)
        for o in orders:
            o["history"] = hist.get(o["id"], [])
        suppliers = st.q("SELECT * FROM suppliers ORDER BY name")
        if not mgr:
            for s in suppliers:
                s.pop("token", None)
        al = st.q("SELECT * FROM alerts WHERE status IN ('open','acknowledged') OR resolved_at>? ORDER BY created_at DESC",
                  (ts(t - timedelta(hours=48)),))
        out = {
            "server_time": ts(t), "version": self.hub.version,
            "business": {k: biz[k] for k in ("id", "name", "industry", "location", "sample_mode", "simulate")},
            "modules": json.loads(biz["modules"]),
            "branches": st.q("SELECT * FROM branches ORDER BY id"),
            "users": st.q("SELECT id, username, display_name, role, branch_id, active FROM users ORDER BY id"),
            "products": products, "customers": customers, "interactions": interactions,
            "employees": st.q("SELECT * FROM employees ORDER BY branch_id, shift, name"),
            "attendance_today": st.q("SELECT * FROM attendance WHERE date=?", (t.date().isoformat(),)),
            "suppliers": suppliers, "orders": orders, "alerts": al,
            "activity": st.q("SELECT * FROM activity_log ORDER BY timestamp DESC, id DESC LIMIT 40"),
            "calendar": st.q("SELECT * FROM calendar_events WHERE date>=? ORDER BY date",
                             ((t - timedelta(days=14)).date().isoformat(),)),
            "shifts": {sh: list(v) for sh, v in SHIFTS.items()},
            "current_shift": self.current_shift(t),
            "qr": self.qr_ready,
        }
        if user["role"] == "admin":
            out["settings"] = {"api_key": biz["api_key"], "webhook_url": biz["webhook_url"] or ""}
        return out

    def snapshot(self, user, body, qs, args):
        t = now()
        at = when_input(qs["at"], "time") if qs.get("at") else t
        branch = int(qs["branch"]) if qs.get("branch") else None
        if at < t - timedelta(days=14):
            bad("You can look back up to 14 days.")
        return snapshot.build(self.store, at, t, branch, can_cost=ROLE_RANK[user["role"]] >= 2)

    # ------------------------------------------------------------------ inventory
    def product_detail(self, user, body, qs, args):
        st, t = self.store, now()
        p = self.product(int(args[0]))
        txns = st.q("SELECT x.*, u.display_name AS by_name FROM inventory_transactions x LEFT JOIN users u ON"
                    " u.id=x.user_id WHERE x.product_id=? ORDER BY x.timestamp DESC, x.id DESC LIMIT 150", (p["id"],))
        start = t - timedelta(hours=24)
        recent = st.q("SELECT timestamp, delta FROM inventory_transactions WHERE product_id=? AND timestamp>?",
                      (p["id"], ts(start)))
        # balance at time pt = current quantity - sum(delta of transactions after pt)
        pts = []
        for k in range(96, -1, -1):
            pt = t - timedelta(minutes=15 * k)
            after = sum(x["delta"] for x in recent if x["timestamp"] > ts(pt))
            pts.append({"t": ts(pt), "qty": round(p["quantity"] - after, 3)})
        fc = forecast.product_forecast(st, p, t, self.pending_orders())
        counts = st.q("SELECT * FROM count_checks WHERE product_id=? ORDER BY timestamp DESC LIMIT 10", (p["id"],))
        orders = st.q("SELECT o.*, s.name AS supplier, c.name AS customer FROM orders o LEFT JOIN suppliers s ON"
                      " s.id=o.supplier_id LEFT JOIN customers c ON c.id=o.customer_id WHERE o.product_id=?"
                      " ORDER BY o.created_at DESC LIMIT 12", (p["id"],))
        self.strip_cost(user, [p])
        return {"product": p, "transactions": txns, "past": pts, "forecast": fc, "counts": counts, "orders": orders,
                "branch": self.branch_name(p["branch_id"])}

    def _product_fields(self, body, partial=False):
        f = {}
        if not partial or "name" in body:
            f["name"] = text(body.get("name"), "the item name", max_len=80)
        if not partial or "category" in body:
            f["category"] = text(body.get("category"), "a category", max_len=40)
        if not partial or "unit" in body:
            f["unit"] = text(body.get("unit"), "a unit (pcs, kg, m, L)", max_len=10)
        if not partial or "reorder_level" in body:
            f["reorder_level"] = num(body.get("reorder_level"), "Reorder level", 0)
        if "unit_cost" in body or not partial:
            f["unit_cost"] = num(body.get("unit_cost", 0) or 0, "Unit cost", 0)
        if "gst_rate" in body or not partial:
            f["gst_rate"] = num(body.get("gst_rate", 18) if body.get("gst_rate") not in (None, "") else 18, "GST rate", 0)
            if f["gst_rate"] > 28:
                bad("GST rate must be 28% or less.")
        if "rack" in body or not partial:
            f["rack"] = text(body.get("rack"), "rack", required=False, max_len=20)
        return f

    def product_create(self, user, body, qs, args):
        self.need_module("inventory")
        st, t = self.store, now()
        sku = text(body.get("sku"), "the SKU", max_len=30).upper()
        branch = int(num(body.get("branch_id"), "Branch", 1))
        if not st.one("SELECT id FROM branches WHERE id=?", (branch,)):
            bad("Pick a branch.")
        if st.one("SELECT id FROM products WHERE branch_id=? AND sku=?", (branch, sku)):
            bad("SKU %s already exists in this branch." % sku)
        f = self._product_fields(body)
        q0 = num(body.get("quantity", 0) or 0, "Opening quantity", 0)
        pid = st.ex("INSERT INTO products(business_id, branch_id, sku, name, category, unit, quantity, reorder_level,"
                    " unit_cost, gst_rate, rack, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (st.business()["id"], branch, sku, f["name"], f["category"], f["unit"], q0, f["reorder_level"],
                     f["unit_cost"], f["gst_rate"], f["rack"], ts(t), ts(t)))
        if q0 > 0:
            st.ex("INSERT INTO inventory_transactions(product_id, type, quantity, delta, balance_after, reason, source,"
                  " user_id, timestamp) VALUES(?,?,?,?,?,?,?,?,?)",
                  (pid, "in", q0, q0, q0, "Opening stock", "web", user["id"], ts(t)))
        st.log("product_created", "product", pid, "Item added: %s (%s)" % (f["name"], sku), user, branch)
        self.changed("product", "Item added: " + f["name"], user)
        return {"id": pid}

    def product_update(self, user, body, qs, args):
        st, t = self.store, now()
        p = self.product(int(args[0]))
        f = self._product_fields(body, partial=True)
        if not f:
            bad("Nothing to update.")
        sets = ", ".join("%s=?" % k for k in f) + ", updated_at=?"
        st.ex("UPDATE products SET %s WHERE id=?" % sets, tuple(f.values()) + (ts(t), p["id"]))
        changes = ", ".join("%s %s" % (k.replace("_", " "), f[k]) for k in f if str(f[k]) != str(p.get(k)))
        st.log("product_updated", "product", p["id"], "Item updated: %s (%s)" % (p["name"], changes or "no change"),
               user, p["branch_id"])
        self.changed("product", "Item updated: " + p["name"], user)
        return {"ok": True}

    def record_stock(self, p, typ, q, reason, source, user, ref=None, label=None, new_qty=None):
        st, t = self.store, now()
        if typ == "adjust":
            delta = round(new_qty - p["quantity"], 3)
            amount = abs(delta)
            if delta == 0:
                bad("The count matches the system. Nothing to adjust.")
        elif typ == "in":
            delta, amount = q, q
        else:
            if q > p["quantity"] + 1e-9:
                bad("Only %s available. You can't take out %s." % (qty(p["quantity"], p["unit"]), qty(q, p["unit"])))
            delta, amount = -q, q
        bal = round(p["quantity"] + delta, 3)
        tid = st.ex("INSERT INTO inventory_transactions(product_id, type, quantity, delta, balance_after, reason, ref_type,"
                    " ref_id, source, user_id, timestamp) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (p["id"], typ, amount, delta, bal, reason, ref[0] if ref else None, ref[1] if ref else None,
                     source, user["id"] if user else None, ts(t)))
        st.ex("UPDATE products SET quantity=?, updated_at=? WHERE id=?", (bal, ts(t), p["id"]))
        verb = {"in": "Stock in", "out": "Stock out", "adjust": "Adjustment"}[typ]
        summary = "%s: %s %s%s" % (verb, ("+" if delta > 0 and typ == "adjust" else "") + qty(delta if typ == "adjust" else amount, p["unit"]),
                                    p["name"], " (QR)" if source == "qr" else "")
        st.log("stock_" + typ, "product", p["id"], summary, user, p["branch_id"], actor_label=label)
        return tid, bal, summary

    def stock(self, user, body, qs, args):
        self.need_module("inventory")
        p = self.product(int(num(body.get("product_id"), "Item", 1)))
        typ = body.get("type")
        if typ not in ("in", "out", "adjust"):
            bad("Choose stock in, stock out or adjustment.")
        if user["branch_id"] and user["role"] == "staff" and p["branch_id"] != user["branch_id"]:
            raise ApiError(403, "This item belongs to another branch.")
        reason = text(body.get("reason"), "a reason", required=False, max_len=120)
        source = "qr" if body.get("source") == "qr" else "web"
        if typ == "adjust":
            if ROLE_RANK[user["role"]] < 2:
                raise ApiError(403, "Only a manager can adjust stock. Use stock in or stock out.")
            if not reason:
                bad("Please give a reason for the adjustment.")
            new_q = num(body.get("new_quantity"), "Counted quantity", 0)
            tid, bal, summary = self.record_stock(p, typ, None, reason, source, user, new_qty=new_q)
        else:
            q = num(body.get("quantity"), "Quantity", 0, allow_zero=False)
            tid, bal, summary = self.record_stock(p, typ, q, reason or ("Received" if typ == "in" else "Issued"),
                                                  source, user)
        was_ok = p["quantity"] > p["reorder_level"]
        res = self.changed("stock", summary, user)
        return {"transaction_id": tid, "quantity": bal, "unit": p["unit"], "name": p["name"],
                "crossed_reorder": was_ok and bal <= p["reorder_level"], "reorder_level": p["reorder_level"],
                "alerts": [a["title"] for a in res["created"]]}

    # ------------------------------------------------------------------ customers
    def customer_create(self, user, body, qs, args):
        self.need_module("customers")
        st, t = self.store, now()
        name = text(body.get("name"), "the customer name", max_len=80)
        status = body.get("status") or "lead"
        if status not in CUSTOMER_STATUS:
            bad("Pick a valid status.")
        phone = text(body.get("phone"), "a phone number", required=False, max_len=20)
        if phone and not re.match(r"^[+0-9 ()-]{6,20}$", phone):
            bad("Phone number can only contain digits, spaces and +.")
        email = text(body.get("email"), "email", required=False, max_len=80)
        if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            bad("Email address does not look right.")
        branch = int(num(body.get("branch_id") or 1, "Branch", 1))
        cid = st.ex("INSERT INTO customers(business_id, branch_id, name, contact_person, phone, email, city, status,"
                    " owner_user_id, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (st.business()["id"], branch, name, text(body.get("contact_person"), "", False, 60), phone, email,
                     text(body.get("city"), "", False, 60), status, user["id"], ts(t), ts(t)))
        st.log("customer_created", "customer", cid, "Customer added: " + name, user, branch)
        if body.get("note"):
            self._add_note(cid, user, body)
        self.changed("customer", "Customer added: " + name, user)
        return {"id": cid}

    def customer_update(self, user, body, qs, args):
        st, t = self.store, now()
        c = st.one("SELECT * FROM customers WHERE id=?", (int(args[0]),))
        if not c:
            raise ApiError(404, "Customer not found.")
        f = {}
        for k, lab, ml in (("name", "the customer name", 80), ("contact_person", "", 60), ("phone", "", 20),
                           ("email", "", 80), ("city", "", 60)):
            if k in body:
                f[k] = text(body[k], lab, required=(k == "name"), max_len=ml)
        if "status" in body:
            if body["status"] not in CUSTOMER_STATUS:
                bad("Pick a valid status.")
            f["status"] = body["status"]
        if not f:
            bad("Nothing to update.")
        st.ex("UPDATE customers SET %s, updated_at=? WHERE id=?" % ", ".join("%s=?" % k for k in f),
              tuple(f.values()) + (ts(t), c["id"]))
        msg = "Customer updated: %s" % c["name"]
        if "status" in f and f["status"] != c["status"]:
            msg = "%s moved from %s to %s" % (c["name"], c["status"].replace("_", " "), f["status"].replace("_", " "))
        st.log("customer_updated", "customer", c["id"], msg, user, c["branch_id"])
        self.changed("customer", msg, user)
        return {"ok": True}

    def _add_note(self, cid, user, body):
        st, t = self.store, now()
        note = text(body.get("note"), "a note", max_len=500)
        kind = body.get("kind") or "call"
        if kind not in ("call", "visit", "email", "whatsapp", "meeting", "walk-in"):
            bad("Pick how you contacted the customer.")
        fu = None
        if body.get("follow_up_date"):
            fu = when_input(body["follow_up_date"], "follow-up date")
            if fu < t - timedelta(minutes=5):
                bad("Follow-up date should be in the future.")
        # contacting the customer completes their earlier pending follow-ups
        st.ex("UPDATE interactions SET status='done', completed_at=? WHERE customer_id=? AND status='open'", (ts(t), cid))
        iid = st.ex("INSERT INTO interactions(customer_id, user_id, kind, note, follow_up_date, status, created_at)"
                    " VALUES(?,?,?,?,?,?,?)", (cid, user["id"], kind, note, ts(fu) if fu else None,
                                               "open" if fu else "none", ts(t)))
        c = st.one("SELECT name, branch_id FROM customers WHERE id=?", (cid,))
        st.log("note_added", "customer", cid, "Note for %s: %s" % (c["name"], note[:60]), user, c["branch_id"])
        return iid

    def interaction_add(self, user, body, qs, args):
        self.need_module("customers")
        cid = int(args[0])
        if not self.store.one("SELECT id FROM customers WHERE id=?", (cid,)):
            raise ApiError(404, "Customer not found.")
        iid = self._add_note(cid, user, body)
        self.changed("customer", "Customer note added", user)
        return {"id": iid}

    def interaction_done(self, user, body, qs, args):
        st, t = self.store, now()
        i = st.one("SELECT i.*, c.name FROM interactions i JOIN customers c ON c.id=i.customer_id WHERE i.id=?",
                   (int(args[0]),))
        if not i:
            raise ApiError(404, "Follow-up not found.")
        if i["status"] != "open":
            bad("This follow-up is already closed.")
        st.ex("UPDATE interactions SET status='done', completed_at=? WHERE id=?", (ts(t), i["id"]))
        st.log("followup_done", "customer", i["customer_id"], "Follow-up done: " + i["name"], user)
        self.changed("customer", "Follow-up done: " + i["name"], user)
        return {"ok": True}

    def interaction_reschedule(self, user, body, qs, args):
        st, t = self.store, now()
        i = st.one("SELECT i.*, c.name FROM interactions i JOIN customers c ON c.id=i.customer_id WHERE i.id=?",
                   (int(args[0]),))
        if not i:
            raise ApiError(404, "Follow-up not found.")
        fu = when_input(body.get("follow_up_date"), "new date")
        if fu < t:
            bad("Pick a time in the future.")
        st.ex("UPDATE interactions SET follow_up_date=?, status='open' WHERE id=?", (ts(fu), i["id"]))
        st.log("followup_moved", "customer", i["customer_id"], "Follow-up moved to %s: %s" % (when(fu, t), i["name"]), user)
        self.changed("customer", "Follow-up rescheduled", user)
        return {"ok": True}

    # ------------------------------------------------------------------ employees & attendance
    def employee_create(self, user, body, qs, args):
        self.need_module("employees")
        st, t = self.store, now()
        code = text(body.get("emp_code"), "the employee ID", max_len=20).upper()
        if st.one("SELECT id FROM employees WHERE emp_code=?", (code,)):
            bad("Employee ID %s is already used." % code)
        shift = body.get("shift")
        if shift not in SHIFTS:
            bad("Pick shift A or B.")
        branch = int(num(body.get("branch_id") or 1, "Branch", 1))
        name = text(body.get("name"), "the employee name", max_len=60)
        eid = st.ex("INSERT INTO employees(business_id, branch_id, emp_code, name, role_title, department, shift, created_at)"
                    " VALUES(?,?,?,?,?,?,?,?)", (st.business()["id"], branch, code, name,
                                                 text(body.get("role_title"), "", False, 40),
                                                 text(body.get("department"), "a department", max_len=40), shift, ts(t)))
        st.log("employee_created", "employee", eid, "Employee registered: %s (%s)" % (name, code), user, branch)
        self.changed("employee", "Employee registered: " + name, user)
        return {"id": eid}

    def attendance_day(self, user, body, qs, args):
        st = self.store
        d = when_input(qs.get("date") or now().date().isoformat(), "date").date()
        rows = st.q("SELECT * FROM attendance WHERE date=?", (d.isoformat(),))
        audit = []
        if ROLE_RANK[user["role"]] >= 2:
            audit = st.q("SELECT a.*, u.display_name AS by_name, e.name AS employee FROM attendance_audit a"
                         " LEFT JOIN users u ON u.id=a.changed_by JOIN employees e ON e.id=a.employee_id"
                         " WHERE a.date=? ORDER BY a.timestamp DESC", (d.isoformat(),))
        trend = []
        for k in range(13, -1, -1):
            dd = (d - timedelta(days=k)).isoformat()
            r = st.one("SELECT SUM(status IN ('present','late')) p, SUM(status='late') l, SUM(status='absent') a,"
                       " SUM(status='leave') v FROM attendance WHERE date=?", (dd,))
            trend.append({"date": dd, "present": r["p"] or 0, "late": r["l"] or 0, "absent": r["a"] or 0, "leave": r["v"] or 0})
        return {"date": d.isoformat(), "rows": rows, "audit": audit, "trend": trend}

    def _employee(self, eid):
        e = self.store.one("SELECT * FROM employees WHERE id=? AND active=1", (eid,))
        if not e:
            raise ApiError(404, "Employee not found.")
        return e

    def checkin(self, user, body, qs, args):
        self.need_module("employees")
        st, t = self.store, now()
        e = self._employee(int(num(body.get("employee_id"), "Employee", 1)))
        d = t.date().isoformat()
        r = st.one("SELECT * FROM attendance WHERE employee_id=? AND date=?", (e["id"], d))
        if r and r["check_in"]:
            bad("%s already checked in at %s." % (e["name"], when(parse(r["check_in"]), t)))
        if r and r["status"] in ("absent", "leave"):
            bad("%s is marked %s today. A manager can correct this." % (e["name"], r["status"]))
        start = at_hour(t.date(), SHIFTS[e["shift"]][0])
        status = "late" if t > start + timedelta(minutes=15) else "present"
        st.ex("INSERT INTO attendance(employee_id, date, check_in, status, source, marked_at) VALUES(?,?,?,?,?,?)",
              (e["id"], d, ts(t), status, "web", ts(t)))
        st.log("check_in", "employee", e["id"], "%s checked in%s" % (e["name"], " (late)" if status == "late" else ""),
               user, e["branch_id"])
        self.changed("attendance", "%s checked in" % e["name"], user)
        return {"status": status, "time": ts(t)}

    def checkout(self, user, body, qs, args):
        self.need_module("employees")
        st, t = self.store, now()
        e = self._employee(int(num(body.get("employee_id"), "Employee", 1)))
        r = st.one("SELECT * FROM attendance WHERE employee_id=? AND date=?", (e["id"], t.date().isoformat()))
        if not r or not r["check_in"]:
            bad("%s has not checked in today." % e["name"])
        if r["check_out"]:
            bad("%s already checked out at %s." % (e["name"], when(parse(r["check_out"]), t)))
        st.ex("UPDATE attendance SET check_out=? WHERE id=?", (ts(t), r["id"]))
        st.log("check_out", "employee", e["id"], "%s checked out" % e["name"], user, e["branch_id"])
        self.changed("attendance", "%s checked out" % e["name"], user)
        return {"time": ts(t)}

    def attendance_mark(self, user, body, qs, args):
        st, t = self.store, now()
        e = self._employee(int(num(body.get("employee_id"), "Employee", 1)))
        status = body.get("status")
        if status not in ("absent", "leave"):
            bad("Mark as absent or leave.")
        d = when_input(body.get("date") or t.date().isoformat(), "date").date().isoformat()
        reason = text(body.get("reason"), "a reason", required=False, max_len=200) or "Marked by manager"
        r = st.one("SELECT * FROM attendance WHERE employee_id=? AND date=?", (e["id"], d))
        if r:
            old = {k: r[k] for k in ("status", "check_in", "check_out")}
            st.ex("UPDATE attendance SET status=?, check_in=NULL, check_out=NULL, marked_at=? WHERE id=?",
                  (status, ts(t), r["id"]))
            aid = r["id"]
        else:
            old = {"status": "not recorded"}
            aid = st.ex("INSERT INTO attendance(employee_id, date, status, source, marked_at) VALUES(?,?,?,?,?)",
                        (e["id"], d, status, "manager", ts(t)))
        st.ex("INSERT INTO attendance_audit(attendance_id, employee_id, date, changed_by, old_value, new_value, reason,"
              " timestamp) VALUES(?,?,?,?,?,?,?,?)", (aid, e["id"], d, user["id"], json.dumps(old),
                                                     json.dumps({"status": status}), reason, ts(t)))
        st.log("attendance_marked", "employee", e["id"], "%s marked %s" % (e["name"], status), user, e["branch_id"])
        self.changed("attendance", "%s marked %s" % (e["name"], status), user)
        return {"ok": True}

    def attendance_correct(self, user, body, qs, args):
        st, t = self.store, now()
        r = st.one("SELECT * FROM attendance WHERE id=?", (int(args[0]),))
        if not r:
            raise ApiError(404, "Attendance entry not found.")
        e = self._employee(r["employee_id"])
        reason = text(body.get("reason"), "a reason for the correction", max_len=200)
        new = {}
        for k in ("check_in", "check_out"):
            if body.get(k):
                v = when_input(body[k], k.replace("_", "-") + " time")
                if v.date().isoformat() != r["date"] and not (k == "check_out" and v.date().isoformat() > r["date"]):
                    bad("Times must be on %s." % r["date"])
                new[k] = ts(v)
            elif k in body and body[k] in ("", None):
                new[k] = None
        status = body.get("status") or r["status"]
        if status not in ("present", "late", "absent", "leave"):
            bad("Pick a valid status.")
        new["status"] = status
        ci = new.get("check_in", r["check_in"])
        co = new.get("check_out", r["check_out"])
        if status in ("present", "late") and not ci:
            bad("Present or late needs a check-in time.")
        if ci and co and co < ci:
            bad("Check-out must be after check-in.")
        old = {k: r[k] for k in new}
        if old == new:
            bad("Nothing changed.")
        st.ex("UPDATE attendance SET check_in=?, check_out=?, status=?, marked_at=? WHERE id=?",
              (ci if status in ("present", "late") else None, co if status in ("present", "late") else None, status,
               ts(t), r["id"]))
        st.ex("INSERT INTO attendance_audit(attendance_id, employee_id, date, changed_by, old_value, new_value, reason,"
              " timestamp) VALUES(?,?,?,?,?,?,?,?)",
              (r["id"], e["id"], r["date"], user["id"], json.dumps(old), json.dumps(new), reason, ts(t)))
        st.log("attendance_corrected", "employee", e["id"], "Attendance corrected for %s" % e["name"], user, e["branch_id"])
        self.changed("attendance", "Attendance corrected for " + e["name"], user)
        return {"ok": True}

    def attendance_audit(self, user, body, qs, args):
        return {"rows": self.store.q(
            "SELECT a.*, u.display_name AS by_name, e.name AS employee FROM attendance_audit a LEFT JOIN users u ON"
            " u.id=a.changed_by JOIN employees e ON e.id=a.employee_id ORDER BY a.timestamp DESC LIMIT 50")}

    # ------------------------------------------------------------------ orders / supply chain
    def order_create(self, user, body, qs, args):
        self.need_module("supply_chain")
        st, t = self.store, now()
        typ = body.get("type")
        if typ not in ("purchase", "sales"):
            bad("Choose a purchase order or a sales order.")
        p = self.product(int(num(body.get("product_id"), "Item", 1)))
        q = num(body.get("quantity"), "Quantity", 0, allow_zero=False)
        exp = when_input(body.get("expected_delivery"), "expected delivery time")
        if exp < t:
            bad("Expected delivery should be in the future.")
        sup = cus = None
        if typ == "purchase":
            sup = st.one("SELECT * FROM suppliers WHERE id=?", (int(num(body.get("supplier_id"), "Supplier", 1)),))
            if not sup:
                bad("Pick a supplier.")
        else:
            cus = st.one("SELECT * FROM customers WHERE id=?", (int(num(body.get("customer_id"), "Customer", 1)),))
            if not cus:
                bad("Pick a customer.")
        prefix = "PO-" if typ == "purchase" else "SO-"
        last = st.val("SELECT MAX(CAST(SUBSTR(order_no, 4) AS INTEGER)) FROM orders WHERE type=?", (typ,)) or \
            (2000 if typ == "purchase" else 1000)
        no = prefix + str(last + 1)
        oid = st.ex("INSERT INTO orders(business_id, branch_id, order_no, type, supplier_id, customer_id, product_id,"
                    " quantity, status, expected_delivery, owner_user_id, created_at, updated_at)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (st.business()["id"], p["branch_id"], no, typ, sup["id"] if sup else None,
                     cus["id"] if cus else None, p["id"], q, "Placed", ts(exp), user["id"], ts(t), ts(t)))
        note = text(body.get("note"), "", False, 200) or None
        st.ex("INSERT INTO order_status_history(order_id, status, note, expected_delivery, updated_by_user_id,"
              " updated_by_label, timestamp) VALUES(?,?,?,?,?,?,?)",
              (oid, "Placed", note, ts(exp), user["id"], user["display_name"], ts(t)))
        party = sup["name"] if sup else cus["name"]
        st.log("order_created", "order", oid, "%s placed: %s %s (%s)" % (no, qty(q, p["unit"]), p["name"], party),
               user, p["branch_id"])
        self.changed("order", "%s placed" % no, user)
        return {"id": oid, "order_no": no}

    def _move_order(self, o, status, note, exp, user, label):
        st, t = self.store, now()
        if status not in STAGES:
            bad("Pick a valid stage.")
        cur = STAGES.index(o["status"])
        new = STAGES.index(status)
        if new < cur:
            bad("An order can't move back from %s to %s." % (o["status"], status))
        if o["status"] == "Delivered":
            bad("This order is already delivered.")
        if new == cur and not exp:
            bad("The order is already %s." % status)
        p = self.product(o["product_id"])
        posted = o["stock_posted"]
        if o["type"] == "sales" and not posted and new >= STAGES.index("Dispatched"):
            if p["quantity"] < o["quantity"]:
                bad("Only %s of %s in stock. This order needs %s." % (qty(p["quantity"], p["unit"]), p["name"],
                                                                      qty(o["quantity"], p["unit"])))
            self.record_stock(p, "out", o["quantity"], "Dispatched against " + o["order_no"], "auto", user,
                              ref=("order", o["id"]), label=label)
            posted = 1
        if o["type"] == "purchase" and not posted and status == "Delivered":
            self.record_stock(p, "in", o["quantity"], "Goods received against " + o["order_no"], "auto", user,
                              ref=("order", o["id"]), label=label)
            posted = 1
        exp_v = ts(exp) if exp else o["expected_delivery"]
        st.ex("UPDATE orders SET status=?, expected_delivery=?, updated_at=?, delivered_at=?, stock_posted=? WHERE id=?",
              (status, exp_v, ts(t), ts(t) if status == "Delivered" else None, posted, o["id"]))
        st.ex("INSERT INTO order_status_history(order_id, status, note, expected_delivery, updated_by_user_id,"
              " updated_by_label, timestamp) VALUES(?,?,?,?,?,?,?)",
              (o["id"], status, note, exp_v, user["id"] if user else None, label, ts(t)))
        msg = "%s moved to %s" % (o["order_no"], status) if new != cur else \
            "%s expected date changed to %s" % (o["order_no"], when(exp, t))
        st.log("order_status", "order", o["id"], msg, user, o["branch_id"], actor_label=label)
        return msg

    def order_status(self, user, body, qs, args):
        self.need_module("supply_chain")
        o = self.store.one("SELECT * FROM orders WHERE id=?", (int(args[0]),))
        if not o:
            raise ApiError(404, "Order not found.")
        exp = when_input(body["expected_delivery"], "expected delivery") if body.get("expected_delivery") else None
        msg = self._move_order(o, body.get("status") or o["status"], text(body.get("note"), "", False, 200) or None,
                               exp, user, user["display_name"])
        self.changed("order", msg, user)
        return {"ok": True}

    def _supplier(self, token):
        s = self.store.one("SELECT * FROM suppliers WHERE token=?", (token,))
        if not s:
            raise ApiError(404, "This supplier link is not valid.")
        return s

    def supplier_view(self, user, body, qs, args):
        s = self._supplier(args[0])
        orders = self.store.q(
            "SELECT o.id, o.order_no, o.quantity, o.status, o.expected_delivery, o.created_at, o.delivered_at,"
            " p.name AS product, p.unit, p.sku, b.name AS branch FROM orders o JOIN products p ON p.id=o.product_id"
            " JOIN branches b ON b.id=o.branch_id WHERE o.supplier_id=? AND o.type='purchase'"
            " AND (o.status!='Delivered' OR o.delivered_at>?) ORDER BY o.status='Delivered', o.expected_delivery",
            (s["id"], ts(now() - timedelta(days=3))))
        return {"supplier": {"name": s["name"], "contact_person": s["contact_person"]},
                "business": self.store.business()["name"], "orders": orders, "server_time": ts(now())}

    def supplier_update(self, user, body, qs, args):
        s = self._supplier(args[0])
        o = self.store.one("SELECT * FROM orders WHERE id=? AND supplier_id=? AND type='purchase'", (int(args[1]), s["id"]))
        if not o:
            raise ApiError(404, "Order not found for this supplier.")
        status = body.get("status") or o["status"]
        if status == "Delivered":
            bad("Delivery is confirmed by the store when goods arrive.")
        exp = when_input(body["expected_delivery"], "expected delivery") if body.get("expected_delivery") else None
        msg = self._move_order(o, status, text(body.get("note"), "", False, 200) or None, exp, None,
                               s["name"] + " (supplier link)")
        self.changed("order", msg + " (by supplier)")
        return {"ok": True}

    # ------------------------------------------------------------------ alerts
    def _alert(self, aid):
        a = self.store.one("SELECT * FROM alerts WHERE id=?", (aid,))
        if not a:
            raise ApiError(404, "Alert not found.")
        if a["status"] == "resolved":
            bad("This alert is already closed.")
        return a

    def alert_ack(self, user, body, qs, args):
        st, t = self.store, now()
        a = self._alert(int(args[0]))
        if a["status"] == "acknowledged":
            bad("Someone is already handling this.")
        st.ex("UPDATE alerts SET status='acknowledged', acknowledged_at=?, acknowledged_by=?, owner_user_id=?,"
              " updated_at=? WHERE id=?", (ts(t), user["id"], user["id"], ts(t), a["id"]))
        st.log("alert_ack", "alert", a["id"], "Handling: " + a["title"], user, a["branch_id"])
        self.changed("alert", "Handling: " + a["title"], user)
        return {"ok": True}

    def alert_resolve(self, user, body, qs, args):
        st, t = self.store, now()
        a = self._alert(int(args[0]))
        if a["type"] not in alerts.REVIEW_TYPES:
            bad("This alert closes by itself when the problem is fixed.")
        note = text(body.get("note"), "a short note on what you checked", max_len=200)
        st.ex("UPDATE alerts SET status='resolved', resolved_at=?, resolved_by=?, resolution_note=?, updated_at=?"
              " WHERE id=?", (ts(t), user["id"], note, ts(t), a["id"]))
        st.log("alert_resolved", "alert", a["id"], "Reviewed and closed: " + a["title"], user, a["branch_id"])
        self.changed("alert", "Closed: " + a["title"], user)
        return {"ok": True}

    # ------------------------------------------------------------------ shift count check
    def _shift_items(self, branch_id, d, shift):
        prods = self.store.q("SELECT id FROM products WHERE branch_id=? ORDER BY id", (branch_id,))
        seed_v = int(hashlib.sha256(("%s|%s|%s" % (branch_id, d, shift)).encode()).hexdigest(), 16) % (10 ** 8)
        ids = [p["id"] for p in prods]
        return random.Random(seed_v).sample(ids, min(3, len(ids)))

    def shift_status(self, user, body, qs, args):
        st, t = self.store, now()
        branch = int(qs.get("branch") or user["branch_id"] or 1)
        shift = self.current_shift(t)
        d = t.date().isoformat()
        if not shift:
            return {"shift": None, "branch_id": branch, "message": "No shift is running now (open 6 AM to 10 PM)."}
        items = self._shift_items(branch, d, shift)
        done = {c["product_id"]: c for c in st.q("SELECT * FROM count_checks WHERE branch_id=? AND date=? AND shift=?",
                                                 (branch, d, shift))}
        closed = st.one("SELECT c.*, u.display_name AS by_name FROM shift_closures c LEFT JOIN users u ON"
                        " u.id=c.closed_by WHERE c.branch_id=? AND c.date=? AND c.shift=?", (branch, d, shift))
        out = []
        for pid in items:
            p = st.one("SELECT id, name, sku, unit, rack, quantity FROM products WHERE id=?", (pid,))
            c = done.get(pid)
            out.append({"product_id": pid, "name": p["name"], "sku": p["sku"], "unit": p["unit"], "rack": p["rack"],
                        "counted": c["counted_qty"] if c else None, "expected": c["expected_qty"] if c else None,
                        "matched": (abs(c["counted_qty"] - c["expected_qty"]) < 1e-9) if c else None})
        week = st.one("SELECT COUNT(*) n, SUM(ABS(counted_qty-expected_qty)<0.0001) m FROM count_checks WHERE"
                      " branch_id=? AND date>=?", (branch, (t.date() - timedelta(days=7)).isoformat()))
        s0, s1 = SHIFTS[shift]
        return {"shift": shift, "branch_id": branch, "date": d, "start": ts(at_hour(t.date(), s0)),
                "end": ts(at_hour(t.date(), s1)), "items": out, "closed": closed,
                "accuracy_7d": round(100.0 * (week["m"] or 0) / week["n"], 1) if week["n"] else None}

    def count_add(self, user, body, qs, args):
        self.need_module("inventory")
        st, t = self.store, now()
        p = self.product(int(num(body.get("product_id"), "Item", 1)))
        counted = num(body.get("counted_qty"), "Counted quantity", 0)
        shift = self.current_shift(t)
        if not shift:
            bad("Count checks happen during a shift (6 AM to 10 PM).")
        d = t.date().isoformat()
        if st.one("SELECT id FROM count_checks WHERE product_id=? AND date=? AND shift=?", (p["id"], d, shift)):
            bad("%s was already counted this shift." % p["name"])
        st.ex("INSERT INTO count_checks(branch_id, product_id, date, shift, expected_qty, counted_qty, user_id, timestamp)"
              " VALUES(?,?,?,?,?,?,?,?)", (p["branch_id"], p["id"], d, shift, p["quantity"], counted, user["id"], ts(t)))
        matched = abs(counted - p["quantity"]) < 1e-9
        st.log("count_check", "product", p["id"], "Count check %s: %s" % (
            p["sku"], "matched" if matched else "system %s, counted %s" % (qty(p["quantity"], p["unit"]),
                                                                          qty(counted, p["unit"]))), user, p["branch_id"])
        if not matched:
            self.record_stock(p, "adjust", None, "Shift count check", "count", user, new_qty=counted)
        self.changed("count", "Count check: " + p["name"], user)
        return {"matched": matched, "system": p["quantity"], "counted": counted}

    def shift_close(self, user, body, qs, args):
        st, t = self.store, now()
        branch = int(num(body.get("branch_id") or user["branch_id"] or 1, "Branch", 1))
        shift = self.current_shift(t)
        if not shift:
            bad("No shift is running now.")
        d = t.date().isoformat()
        need = self._shift_items(branch, d, shift)
        have = {c["product_id"] for c in st.q("SELECT product_id FROM count_checks WHERE branch_id=? AND date=? AND shift=?",
                                              (branch, d, shift))}
        left = [pid for pid in need if pid not in have]
        if left:
            bad("Count the %d remaining item%s before closing the shift." % (len(left), "" if len(left) == 1 else "s"))
        if st.one("SELECT id FROM shift_closures WHERE branch_id=? AND date=? AND shift=?", (branch, d, shift)):
            bad("This shift is already closed.")
        st.ex("INSERT INTO shift_closures(branch_id, date, shift, closed_by, timestamp) VALUES(?,?,?,?,?)",
              (branch, d, shift, user["id"], ts(t)))
        st.log("shift_closed", "shift", None, "Shift %s closed after count check" % shift, user, branch)
        self.changed("shift", "Shift %s closed" % shift, user)
        return {"ok": True}

    # ------------------------------------------------------------------ calendar
    def calendar_add(self, user, body, qs, args):
        st, t = self.store, now()
        d = when_input(body.get("date"), "date").date()
        if d < t.date():
            bad("Pick today or a future date.")
        name = text(body.get("name"), "the event name", max_len=60)
        m = num(body.get("multiplier"), "Demand change", 0.1)
        if m > 3:
            bad("Demand change must be between 0.1x and 3x.")
        cid = st.ex("INSERT INTO calendar_events(business_id, date, name, multiplier, created_by, created_at)"
                    " VALUES(?,?,?,?,?,?)", (st.business()["id"], d.isoformat(), name, m, user["id"], ts(t)))
        forecast.clear_cache()
        st.log("calendar_added", "calendar", cid, "Calendar: %s on %s (demand x%g)" % (name, d.isoformat(), m), user)
        self.changed("calendar", "Calendar event added: " + name, user)
        return {"id": cid}

    def calendar_delete(self, user, body, qs, args):
        st = self.store
        c = st.one("SELECT * FROM calendar_events WHERE id=?", (int(args[0]),))
        if not c:
            raise ApiError(404, "Event not found.")
        st.ex("DELETE FROM calendar_events WHERE id=?", (c["id"],))
        forecast.clear_cache()
        st.log("calendar_removed", "calendar", c["id"], "Calendar event removed: " + c["name"], user)
        self.changed("calendar", "Calendar event removed", user)
        return {"ok": True}

    # ------------------------------------------------------------------ reports
    def _range(self, qs):
        t = now()
        d1 = when_input(qs["to"], "end date").date() if qs.get("to") else t.date()
        d0 = when_input(qs["from"], "start date").date() if qs.get("from") else d1 - timedelta(days=13)
        if d0 > d1:
            bad("Start date must be before end date.")
        if (d1 - d0).days > 60:
            bad("Pick a range of 60 days or less.")
        return d0, d1

    def reports(self, user, body, qs, args):
        st, t = self.store, now()
        d0, d1 = self._range(qs)
        branch = int(qs["branch"]) if qs.get("branch") else None
        cat = qs.get("category") or None
        dept = qs.get("department") or None
        lo, hi = d0.isoformat() + "T00:00:00", (d1 + timedelta(days=1)).isoformat() + "T00:00:00"
        days = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]

        pf, pa = "", []
        if branch:
            pf += " AND p.branch_id=?"
            pa.append(branch)
        if cat:
            pf += " AND p.category=?"
            pa.append(cat)
        mv = {d: {"date": d, "in": 0.0, "out": 0.0} for d in days}
        for r in st.q("SELECT SUBSTR(x.timestamp,1,10) d, x.type, SUM(x.quantity*p.unit_cost) v FROM inventory_transactions x"
                      " JOIN products p ON p.id=x.product_id WHERE x.timestamp>=? AND x.timestamp<? AND x.type!='adjust'"
                      + pf + " GROUP BY d, x.type", [lo, hi] + pa):
            if r["d"] in mv:
                mv[r["d"]][r["type"]] = round(r["v"] or 0)
        top = st.q("SELECT p.id, p.name, p.unit, p.branch_id, SUM(x.quantity) q, SUM(x.quantity*p.unit_cost) v FROM"
                   " inventory_transactions x JOIN products p ON p.id=x.product_id WHERE x.type='out' AND x.timestamp>=?"
                   " AND x.timestamp<?" + pf + " GROUP BY p.id ORDER BY v DESC LIMIT 8", [lo, hi] + pa)

        ef, ea = "", []
        if branch:
            ef += " AND e.branch_id=?"
            ea.append(branch)
        if dept:
            ef += " AND e.department=?"
            ea.append(dept)
        staff_n = st.val("SELECT COUNT(*) FROM employees e WHERE active=1" + ef, ea) or 0
        att = []
        for d in days:
            r = st.one("SELECT SUM(a.status IN ('present','late')) p, SUM(a.status='late') l, SUM(a.status='absent') ab,"
                       " SUM(a.status='leave') lv FROM attendance a JOIN employees e ON e.id=a.employee_id WHERE a.date=?"
                       + ef, [d] + ea)
            present = r["p"] or 0
            att.append({"date": d, "present": present, "late": r["l"] or 0, "absent": r["ab"] or 0,
                        "leave": r["lv"] or 0, "staff": staff_n,
                        "rate": round(100.0 * present / staff_n, 1) if staff_n else None})

        cf, ca = "", []
        if branch:
            cf, ca = " WHERE branch_id=?", [branch]
        pipe = {s: 0 for s in CUSTOMER_STATUS}
        for r in st.q("SELECT status, COUNT(*) n FROM customers" + cf + " GROUP BY status", ca):
            pipe[r["status"]] = r["n"]
        of, oa = "", []
        if branch:
            of, oa = " AND branch_id=?", [branch]
        stages = {s: {"purchase": 0, "sales": 0} for s in STAGES}
        for r in st.q("SELECT status, type, COUNT(*) n FROM orders WHERE (status!='Delivered' OR delivered_at>=?)" + of +
                      " GROUP BY status, type", [lo] + oa):
            stages[r["status"]][r["type"]] = r["n"]
        late_now = st.val("SELECT COUNT(*) FROM orders WHERE status!='Delivered' AND expected_delivery<?" + of,
                          [ts(t)] + oa)
        sup = []
        for s in st.q("SELECT * FROM suppliers ORDER BY name"):
            rows = st.q("SELECT expected_delivery, delivered_at FROM orders WHERE supplier_id=? AND status='Delivered'"
                        " AND delivered_at>=? AND delivered_at<?" + of, [s["id"], lo, hi] + oa)
            if not rows:
                sup.append({"supplier": s["name"], "delivered": 0, "on_time": None, "avg_delay_h": None})
                continue
            on = sum(1 for r in rows if r["delivered_at"] <= r["expected_delivery"])
            delays = [(parse(r["delivered_at"]) - parse(r["expected_delivery"])).total_seconds() / 3600 for r in rows
                      if r["delivered_at"] > r["expected_delivery"]]
            sup.append({"supplier": s["name"], "delivered": len(rows), "on_time": round(100.0 * on / len(rows), 1),
                        "avg_delay_h": round(sum(delays) / len(delays), 1) if delays else 0})
        af, aa = "", []
        if branch:
            af, aa = " AND branch_id=?", [branch]
        fix = []
        for r in st.q("SELECT type, COUNT(*) n, AVG((julianday(resolved_at)-julianday(created_at))*24) h FROM alerts"
                      " WHERE status='resolved' AND resolved_at>=? AND resolved_at<?" + af + " GROUP BY type", [lo, hi] + aa):
            fix.append({"type": r["type"], "count": r["n"], "avg_hours": round(r["h"] or 0, 1)})
        cnt = st.one("SELECT COUNT(*) n, SUM(ABS(counted_qty-expected_qty)<0.0001) m FROM count_checks WHERE date>=?"
                     " AND date<=?" + af, [d0.isoformat(), d1.isoformat()] + aa)
        prods = st.q("SELECT * FROM products" + (" WHERE branch_id=?" if branch else ""), [branch] if branch else [])
        if cat:
            prods = [p for p in prods if p["category"] == cat]
        acc = forecast.accuracy_yesterday(st, prods, t)
        value = round(sum(p["quantity"] * p["unit_cost"] for p in prods))
        rates = [a["rate"] for a in att if a["rate"] is not None]
        delivered = [s for s in sup if s["delivered"]]
        on_all = sum(s["on_time"] * s["delivered"] for s in delivered) / sum(s["delivered"] for s in delivered) if delivered else None
        return {
            "from": d0.isoformat(), "to": d1.isoformat(), "generated_at": ts(t),
            "summary": {"stock_value": value, "items_below_reorder": sum(1 for p in prods if p["quantity"] <= p["reorder_level"]),
                        "avg_attendance": round(sum(rates) / len(rates), 1) if rates else None,
                        "open_orders": sum(v["purchase"] + v["sales"] for k, v in stages.items() if k != "Delivered"),
                        "late_orders": late_now, "supplier_on_time": round(on_all, 1) if on_all is not None else None,
                        "count_accuracy": round(100.0 * (cnt["m"] or 0) / cnt["n"], 1) if cnt["n"] else None,
                        "forecast_accuracy": acc["overall"]},
            "movement": list(mv.values()), "top_items": top, "attendance": att, "pipeline": pipe, "stages": stages,
            "suppliers": sup, "time_to_fix": fix, "forecast_accuracy": acc,
            "categories": sorted({p["category"] for p in st.q("SELECT category FROM products")}),
            "departments": sorted({e["department"] for e in st.q("SELECT department FROM employees")}),
        }

    def export(self, user, body, qs, args):
        st = self.store
        kind = args[0]
        d0, d1 = self._range(qs)
        lo, hi = d0.isoformat() + "T00:00:00", (d1 + timedelta(days=1)).isoformat() + "T00:00:00"
        branch = int(qs["branch"]) if qs.get("branch") else None
        bw = " AND x.branch_id=%d" % branch if branch else ""
        queries = {
            "inventory": ("SELECT b.name AS branch, x.sku, x.name, x.category, x.unit, x.quantity, x.reorder_level,"
                          " x.unit_cost, x.gst_rate, ROUND(x.quantity*x.unit_cost,2) AS stock_value,"
                          " ROUND(x.quantity*x.unit_cost*(1+x.gst_rate/100.0),2) AS value_with_gst, x.rack, x.updated_at"
                          " FROM products x JOIN branches b ON b.id=x.branch_id WHERE 1=1" + bw + " ORDER BY b.id, x.name", []),
            "transactions": ("SELECT t.timestamp, b.name AS branch, x.sku, x.name, t.type, t.quantity, t.delta, t.balance_after,"
                             " t.reason, t.source, u.display_name AS recorded_by FROM inventory_transactions t JOIN products x"
                             " ON x.id=t.product_id JOIN branches b ON b.id=x.branch_id LEFT JOIN users u ON u.id=t.user_id"
                             " WHERE t.timestamp>=? AND t.timestamp<?" + bw + " ORDER BY t.timestamp", [lo, hi]),
            "customers": ("SELECT x.name, x.contact_person, x.phone, x.email, x.city, x.status, b.name AS branch,"
                          " x.updated_at FROM customers x JOIN branches b ON b.id=x.branch_id WHERE 1=1" + bw, []),
            "attendance": ("SELECT a.date, e.emp_code, e.name, e.department, e.shift, a.status, a.check_in, a.check_out"
                           " FROM attendance a JOIN employees e ON e.id=a.employee_id WHERE a.date>=? AND a.date<=?"
                           + (" AND e.branch_id=%d" % branch if branch else "") + " ORDER BY a.date, e.emp_code",
                           [d0.isoformat(), d1.isoformat()]),
            "orders": ("SELECT x.order_no, x.type, x.status, p.sku, p.name AS item, x.quantity, s.name AS supplier,"
                       " c.name AS customer, x.expected_delivery, x.delivered_at, x.created_at FROM orders x JOIN products p"
                       " ON p.id=x.product_id LEFT JOIN suppliers s ON s.id=x.supplier_id LEFT JOIN customers c ON"
                       " c.id=x.customer_id WHERE x.created_at<?" + bw + " AND (x.status!='Delivered' OR x.delivered_at>=?)"
                       " ORDER BY x.created_at", [hi, lo]),
            "alerts": ("SELECT x.created_at, x.priority, x.type, x.title, x.detail, x.status, x.acknowledged_at,"
                       " x.resolved_at, x.resolution_note FROM alerts x WHERE x.created_at>=? AND x.created_at<?" + bw +
                       " ORDER BY x.created_at", [lo, hi]),
        }
        if kind not in queries:
            raise ApiError(404, "Unknown export.")
        sql, a = queries[kind]
        rows = st.q(sql, a)
        buf = io.StringIO()
        w = csv.writer(buf)
        if rows:
            w.writerow(rows[0].keys())
            for r in rows:
                w.writerow(r.values())
        else:
            w.writerow(["No rows for this filter"])
        st.log("export", "report", None, "Exported %s (%s to %s)" % (kind, d0.isoformat(), d1.isoformat()), user)
        st.commit()
        return Raw(buf.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8",
                   "kaalam-%s-%s-to-%s.csv" % (kind, d0.isoformat(), d1.isoformat()))

    def import_products(self, user, body, qs, args):
        self.need_module("inventory")
        st, t = self.store, now()
        raw = body.get("_raw") or body.get("csv") or ""
        if not raw.strip():
            bad("The file is empty.")
        reader = csv.DictReader(io.StringIO(raw.lstrip("﻿")))
        need = {"sku", "name", "category", "unit", "quantity", "reorder_level"}
        cols = {c.strip().lower() for c in (reader.fieldnames or [])}
        missing = need - cols
        if missing:
            bad("Missing columns: %s. Download the template to see the format." % ", ".join(sorted(missing)))
        branches = {b["name"].lower(): b["id"] for b in st.q("SELECT * FROM branches")}
        bids = set(branches.values())
        added = updated = 0
        errors = []
        for n, row in enumerate(reader, start=2):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            try:
                b = row.get("branch", "")
                bid = branches.get(b.lower()) or (int(b) if b.isdigit() and int(b) in bids else None) or min(bids)
                sku = text(row.get("sku"), "SKU", max_len=30).upper()
                q = num(row.get("quantity"), "quantity", 0)
                f = self._product_fields(row)
                p = st.one("SELECT * FROM products WHERE branch_id=? AND sku=?", (bid, sku))
                if p:
                    st.ex("UPDATE products SET name=?, category=?, unit=?, reorder_level=?, unit_cost=?, gst_rate=?, rack=?,"
                          " updated_at=? WHERE id=?", (f["name"], f["category"], f["unit"], f["reorder_level"],
                                                       f["unit_cost"], f["gst_rate"], f["rack"], ts(t), p["id"]))
                    if abs(q - p["quantity"]) > 1e-9:
                        p = self.product(p["id"])
                        self.record_stock(p, "adjust", None, "Imported from CSV", "import", user, new_qty=q)
                    updated += 1
                else:
                    pid = st.ex("INSERT INTO products(business_id, branch_id, sku, name, category, unit, quantity,"
                                " reorder_level, unit_cost, gst_rate, rack, created_at, updated_at)"
                                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (st.business()["id"], bid, sku, f["name"], f["category"], f["unit"], q,
                                 f["reorder_level"], f["unit_cost"], f["gst_rate"], f["rack"], ts(t), ts(t)))
                    if q > 0:
                        st.ex("INSERT INTO inventory_transactions(product_id, type, quantity, delta, balance_after, reason,"
                              " source, user_id, timestamp) VALUES(?,?,?,?,?,?,?,?,?)",
                              (pid, "in", q, q, q, "Opening stock (CSV import)", "import", user["id"], ts(t)))
                    added += 1
            except ApiError as e:
                errors.append("Row %d: %s" % (n, e.msg))
        st.log("import", "product", None, "CSV import: %d added, %d updated, %d errors" % (added, updated, len(errors)), user)
        self.changed("import", "Items imported from CSV", user)
        return {"added": added, "updated": updated, "errors": errors[:20]}

    # ------------------------------------------------------------------ admin
    def business_update(self, user, body, qs, args):
        st = self.store
        f = {"name": text(body.get("name"), "the business name", max_len=80),
             "industry": text(body.get("industry"), "the industry type", max_len=80),
             "location": text(body.get("location"), "the location", max_len=80)}
        mods = body.get("modules")
        if not isinstance(mods, list) or not mods or any(m not in MODULES for m in mods):
            bad("Keep at least one module turned on.")
        st.ex("UPDATE business SET name=?, industry=?, location=?, modules=? WHERE id=?",
              (f["name"], f["industry"], f["location"], json.dumps(mods), st.business()["id"]))
        st.log("business_updated", "business", None, "Business profile updated", user)
        self.changed("business", "Business profile updated", user)
        return {"ok": True}

    def settings_update(self, user, body, qs, args):
        st = self.store
        b = st.business()
        url = text(body.get("webhook_url", b["webhook_url"] or ""), "", False, 300)
        if url and not re.match(r"^https?://", url):
            bad("Webhook URL must start with http:// or https://")
        sim = 1 if body.get("simulate", b["simulate"]) else 0
        st.ex("UPDATE business SET webhook_url=?, simulate=? WHERE id=?", (url or None, sim, b["id"]))
        st.log("settings_updated", "business", None, "Settings updated (simulated activity %s)" % ("on" if sim else "off"), user)
        self.changed("settings", "Settings updated", user)
        return {"ok": True}

    def apikey_new(self, user, body, qs, args):
        k = "kaalam_" + secrets.token_hex(12)
        self.store.ex("UPDATE business SET api_key=?", (k,))
        self.store.log("apikey", "business", None, "API key regenerated", user)
        self.store.commit()
        return {"api_key": k}

    def assistant(self, user, body, qs, args):
        return assistant.handle(self, user, body)

    def assistant_status(self, user, body, qs, args):
        return assistant.status()

    def reset_demo(self, user, body, qs, args):
        seed.seed(self.store)
        u = self.store.one("SELECT * FROM users WHERE username=?", (user["username"],))
        token = secrets.token_urlsafe(24)
        self.store.ex("INSERT INTO sessions(token, user_id, created_at) VALUES(?,?,?)", (token, u["id"], ts(now())))
        self.store.commit()
        self.hub.publish({"type": "reset", "summary": "Sample data was reset", "at": ts(now())})
        u.pop("pin_hash")
        return {"token": token, "user": u}

    def external_stock(self, user, body, qs, args):
        """Integration endpoint for other systems (billing, POS, Tally add-on): X-API-Key header."""
        st = self.store
        key = body.get("_api_key") or ""
        if not key or key != st.business()["api_key"]:
            raise ApiError(401, "Missing or wrong API key.")
        sku = text(body.get("sku"), "sku", max_len=30).upper()
        bid = int(num(body.get("branch_id") or 1, "branch_id", 1))
        p = st.one("SELECT * FROM products WHERE sku=? AND branch_id=?", (sku, bid))
        if not p:
            raise ApiError(404, "No item with SKU %s in branch %d." % (sku, bid))
        typ = body.get("type")
        if typ not in ("in", "out"):
            bad("type must be 'in' or 'out'.")
        q = num(body.get("quantity"), "quantity", 0, allow_zero=False)
        sysuser = {"id": None, "display_name": "API: " + text(body.get("system") or "external system", "", False, 40)}
        tid, bal, summary = self.record_stock(p, typ, q, text(body.get("reason"), "", False, 120) or "Recorded via API",
                                              "api", None, label=sysuser["display_name"])
        self.changed("stock", summary + " (API)", None)
        return {"ok": True, "transaction_id": tid, "quantity": bal}

    # ------------------------------------------------------------------ background jobs
    def start_background(self):
        threading.Thread(target=self._ticker, daemon=True).start()
        threading.Thread(target=self._simulator, daemon=True).start()
        threading.Thread(target=self._build_qr, daemon=True).start()

    def _ticker(self):
        """Time-based rules (an order becoming late, a follow-up becoming overdue) are re-checked every 30 s."""
        while True:
            time.sleep(30)
            try:
                with self.store.lock:
                    res = alerts.evaluate(self.store, now())
                if res["created"] or res["resolved"]:
                    self.hub.publish({"type": "change", "kind": "alerts", "summary": "Alerts updated", "by": "System",
                                      "at": ts(now()), "resolved": [a["title"] for a in res["resolved"]],
                                      "alerts": [{"title": a["title"], "priority": a["priority"],
                                                  "owner_user_id": a["owner_user_id"]} for a in res["created"]]})
            except Exception:
                traceback.print_exc()

    def _simulator(self):
        """Optional, clearly labelled simulated stock movement (Settings > Simulated activity)."""
        rng = random.Random()
        while True:
            time.sleep(rng.uniform(50, 90))
            try:
                with self.store.lock:
                    b = self.store.business()
                    t = now()
                    if not b or not b["simulate"] or not (WORK_START <= t.hour < WORK_END):
                        continue
                    prods = self.store.q("SELECT * FROM products WHERE NOT (sku='BRG-6203' AND branch_id=1)"
                                         " AND quantity>reorder_level")
                    if not prods:
                        continue
                    p = rng.choice(prods)
                    step = 5 if p["unit"] == "m" else (0.5 if p["unit"] in ("kg", "L") else 1)
                    q = step * rng.randint(1, 3)
                    if q > p["quantity"]:
                        continue
                    _, _, summary = self.record_stock(p, "out", q, "Simulated activity (sample)", "simulated", None,
                                                      label="Simulated activity")
                    self.changed("stock", summary + " (simulated)", None)
            except Exception:
                traceback.print_exc()

    def _build_qr(self):
        if self.qr_ready:
            return
        src = os.path.join(self.root, "tools", "qr.swift")
        try:
            os.makedirs(os.path.dirname(self.qr_bin), exist_ok=True)
            subprocess.run(["swiftc", "-O", src, "-o", self.qr_bin], check=True, timeout=300,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.qr_ready = os.path.exists(self.qr_bin)
        except Exception:
            self.qr_ready = False

    def qr_png(self, data):
        if not self.qr_ready:
            return None
        h = hashlib.sha256(data.encode()).hexdigest()[:20]
        path = os.path.join(self.data_dir, "qr", h + ".png")
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            try:
                subprocess.run([self.qr_bin, data, path], check=True, timeout=20,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                return None
        with open(path, "rb") as f:
            return f.read()


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Kaalam/1.0"

        def log_message(self, fmt, *a):
            pass  # keep the terminal quiet during the demo

        def do_GET(self):
            self.dispatch("GET")

        def do_POST(self):
            self.dispatch("POST")

        def do_PUT(self):
            self.dispatch("PUT")

        def do_DELETE(self):
            self.dispatch("DELETE")

        def send_json(self, status, obj):
            body = json.dumps(obj, default=str).encode()
            self.send_raw(status, body, "application/json; charset=utf-8")

        def send_raw(self, status, body, ctype, filename=None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if filename:
                self.send_header("Content-Disposition", 'attachment; filename="%s"' % filename)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the browser moved on before the reply arrived

        def read_body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 5 * 1024 * 1024:
                raise ApiError(413, "That upload is too large (5 MB max).")
            raw = self.rfile.read(n) if n else b""
            ctype = self.headers.get("Content-Type", "")
            if "json" in ctype:
                try:
                    data = json.loads(raw.decode("utf-8") or "{}")
                except ValueError:
                    raise ApiError(400, "The request was not valid JSON.")
                if not isinstance(data, dict):
                    raise ApiError(400, "The request was not valid JSON.")
                return data
            return {"_raw": raw.decode("utf-8", errors="replace")}

        def dispatch(self, method):
            u = urlparse(self.path)
            path = u.path
            qs = {k: v[0] for k, v in parse_qs(u.query).items()}
            if path == "/api/stream":
                return self.stream(qs)
            if path == "/api/qr":
                data = qs.get("data", "")[:500]
                png = app.qr_png(data) if data else None
                if png is None:
                    return self.send_json(503, {"error": "QR codes are still being prepared. Try again in a minute."})
                return self.send_raw(200, png, "image/png")
            if path.startswith("/api/"):
                for m, rx, fn, role in app.routes:
                    if m != method:
                        continue
                    mt = rx.match(path)
                    if not mt:
                        continue
                    try:
                        body = self.read_body() if method in ("POST", "PUT", "DELETE") else {}
                        if path == "/api/v1/stock":
                            body["_api_key"] = self.headers.get("X-API-Key", "")
                        with app.store.lock:
                            user = None
                            if role != "public":
                                user = app.auth(self.headers, qs)
                                if ROLE_RANK[user["role"]] < ROLE_RANK[role]:
                                    raise ApiError(403, "Your role (%s) can't do this. Ask a %s." % (
                                        user["role"], "manager" if role == "manager" else "admin"))
                            if fn == app.logout:
                                h = self.headers.get("Authorization", "")
                                qs["_token"] = h[7:] if h.startswith("Bearer ") else ""
                            res = fn(user, body, qs, mt.groups())
                        if isinstance(res, assistant.Later):  # slow work (Claude call) runs without the lock
                            res = res.run()
                    except ApiError as e:
                        with app.store.lock:
                            app.store.rollback()
                        return self.send_json(e.status, {"error": e.msg})
                    except Exception:
                        traceback.print_exc()
                        with app.store.lock:
                            app.store.rollback()
                        return self.send_json(500, {"error": "Something went wrong on the server. Please try again."})
                    if isinstance(res, Raw):
                        return self.send_raw(200, res.body, res.ctype, res.filename)
                    return self.send_json(200, res)
                return self.send_json(404, {"error": "Not found."})
            return self.static(path)

        def static(self, path):
            if path in ("/", "/index.html") or not os.path.splitext(path)[1]:
                path = "/index.html"
            full = os.path.normpath(os.path.join(app.static_dir, path.lstrip("/")))
            if not full.startswith(app.static_dir) or not os.path.isfile(full):
                return self.send_raw(404, b"Not found", "text/plain")
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            with open(full, "rb") as f:
                self.send_raw(200, f.read(), ctype)

        def stream(self, qs):
            try:
                with app.store.lock:
                    user = app.auth(self.headers, qs)
            except ApiError as e:
                return self.send_json(e.status, {"error": e.msg})
            q = app.hub.subscribe()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()
                self.wfile.write(("retry: 2000\ndata: %s\n\n" % json.dumps(
                    {"type": "hello", "v": app.hub.version, "user": user["display_name"]})).encode())
                self.wfile.flush()
                while True:
                    try:
                        ev = q.get(timeout=15)
                        self.wfile.write(("data: %s\n\n" % json.dumps(ev, default=str)).encode())
                    except queue.Empty:
                        self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                app.hub.unsubscribe(q)

    return Handler
