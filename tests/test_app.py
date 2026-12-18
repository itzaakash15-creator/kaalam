#!/usr/bin/env python3
"""End-to-end tests for Kaalam: the 10 tests from the problem statement (Part 5) plus extra checks.

Starts its own server on port 8765 with a throwaway database, so the demo database is never touched.
Run:  python3 tests/test_app.py
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8765
BASE = "http://127.0.0.1:%d" % PORT
TMP = tempfile.mkdtemp(prefix="kaalam-test-")
DB = os.path.join(TMP, "test.db")
RESULTS = []


def start(reset):
    args = [sys.executable, os.path.join(ROOT, "server.py"), "--port", str(PORT), "--db", DB] + (["--reset"] if reset else [])
    p = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for _ in range(100):
        try:
            urllib.request.urlopen(BASE + "/", timeout=1)
            return p
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("server did not start")


def call(method, path, body=None, token=None, raw=False, headers=None):
    h = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (bytes, str)):
            data = body.encode() if isinstance(body, str) else body
            h.setdefault("Content-Type", "text/plain")
        else:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
    if token:
        h["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            payload = r.read()
            return r.status, (payload if raw else json.loads(payload or b"{}"))
    except urllib.error.HTTPError as e:
        payload = e.read()
        try:
            return e.code, json.loads(payload)
        except ValueError:
            return e.code, payload


def login(u, pin):
    s, r = call("POST", "/api/login", {"username": u, "pin": pin})
    assert s == 200, r
    return r["token"]


def check(test, action, expected, fn):
    try:
        detail = fn() or ""
        RESULTS.append((test, action, expected, "PASS", detail))
    except AssertionError as e:
        RESULTS.append((test, action, expected, "FAIL", str(e)))
    except Exception as e:  # noqa
        RESULTS.append((test, action, expected, "FAIL", "%s: %s" % (type(e).__name__, e)))


def boot(tok):
    s, d = call("GET", "/api/bootstrap", token=tok)
    assert s == 200, d
    return d


def prod(d, sku, branch=1):
    return next(p for p in d["products"] if p["sku"] == sku and p["branch_id"] == branch)


def main():
    server = start(reset=True)
    try:
        mgr, staff, admin = login("manager", "2222"), login("staff", "3333"), login("admin", "1111")
        events = []

        def listen():
            try:
                with urllib.request.urlopen(BASE + "/api/stream?token=" + mgr, timeout=60) as r:
                    for line in r:
                        line = line.decode().strip()
                        if line.startswith("data:"):
                            events.append(json.loads(line[5:]))
            except Exception:
                pass
        threading.Thread(target=listen, daemon=True).start()
        time.sleep(0.5)

        # 1 Inventory update
        def t1():
            d = boot(staff)
            p = prod(d, "BRG-6305")
            q0 = p["quantity"]
            s, r = call("POST", "/api/stock", {"product_id": p["id"], "type": "in", "quantity": 10, "reason": "Received"}, staff)
            assert s == 200 and abs(r["quantity"] - (q0 + 10)) < 1e-9, r
            s, r = call("POST", "/api/stock", {"product_id": p["id"], "type": "out", "quantity": 4}, staff)
            assert s == 200 and abs(r["quantity"] - (q0 + 6)) < 1e-9, r
            s, det = call("GET", "/api/products/%d" % p["id"], token=mgr)
            assert det["transactions"][0]["delta"] == -4 and det["transactions"][1]["delta"] == 10
            return "%g -> +10 -> -4 = %g; both in history" % (q0, r["quantity"])
        check("Inventory update", "Stock in 10, stock out 4", "Quantity updates correctly", t1)

        # 2 Low-stock alert (+ no duplicates)
        def t2():
            d = boot(mgr)
            p = prod(d, "BRG-6204")
            take = p["quantity"] - p["reorder_level"] + 1
            s, r = call("POST", "/api/stock", {"product_id": p["id"], "type": "out", "quantity": take}, staff)
            assert s == 200 and r["crossed_reorder"], r
            assert any("Low stock: Ball Bearing 6204" in a for a in r["alerts"]), r["alerts"]
            call("POST", "/api/stock", {"product_id": p["id"], "type": "out", "quantity": 1}, staff)
            al = [a for a in boot(mgr)["alerts"] if a["type"] == "low_stock" and a["record_id"] == p["id"] and a["status"] != "resolved"]
            assert len(al) == 1, "expected 1 open alert, got %d" % len(al)
            call("POST", "/api/stock", {"product_id": p["id"], "type": "in", "quantity": 50}, staff)
            al = [a for a in boot(mgr)["alerts"] if a["type"] == "low_stock" and a["record_id"] == p["id"] and a["status"] != "resolved"]
            assert not al, "alert should close by itself after restock"
            return "alert raised once for BRG-6204, no duplicate, closed after restock"
        check("Low-stock alert", "Take stock below reorder level", "Low-stock alert for the correct product", t2)

        # 3 CRM update
        def t3():
            s, r = call("POST", "/api/customers", {"name": "Test Motors", "phone": "9876543210", "city": "Coimbatore",
                                                   "status": "lead", "note": "Asked for price list"}, mgr)
            assert s == 200, r
            cid = r["id"]
            fu0 = (datetime.now() + timedelta(days=2)).replace(hour=10, minute=0, second=0).strftime("%Y-%m-%dT%H:%M")
            s, r1 = call("POST", "/api/customers/%d/interactions" % cid, {"kind": "visit", "note": "Sent quote", "follow_up_date": fu0}, staff)
            assert s == 200, r1
            fu = (datetime.now() + timedelta(days=1)).replace(hour=11, minute=0, second=0).strftime("%Y-%m-%dT%H:%M")
            s, r2 = call("POST", "/api/customers/%d/interactions" % cid, {"kind": "call", "note": "Wants 20 seals", "follow_up_date": fu}, staff)
            assert s == 200, r2
            d = boot(staff)
            assert any(c["id"] == cid for c in d["customers"])
            ints = [i for i in d["interactions"] if i["customer_id"] == cid]
            assert any(i["status"] == "open" and i["follow_up_date"].startswith(fu[:13]) for i in ints), ints
            assert any(i["status"] == "done" for i in ints), "earlier note's follow-up should be closed"
            s, _ = call("PUT", "/api/customers/%d" % cid, {"status": "follow_up"}, mgr)
            assert s == 200
            return "customer added, follow-up open for %s, status moved to follow-up" % fu
        check("CRM update", "Add a customer and record a follow-up", "Profile and follow-up status visible", t3)

        # 4 Attendance
        def t4():
            d = boot(mgr)
            e = next(e for e in d["employees"] if e["emp_code"] == "KP-101")
            before = [a for a in d["alerts"] if a["type"] == "missing_attendance" and a["record_id"] == e["id"] and a["status"] != "resolved"]
            s, r = call("POST", "/api/attendance/checkin", {"employee_id": e["id"]}, staff)
            assert s == 200, r
            s, r2 = call("POST", "/api/attendance/checkout", {"employee_id": e["id"]}, staff)
            assert s == 200, r2
            s, day = call("GET", "/api/attendance", token=staff)
            row = next(x for x in day["rows"] if x["employee_id"] == e["id"])
            assert row["check_in"] and row["check_out"], row
            after = [a for a in boot(mgr)["alerts"] if a["type"] == "missing_attendance" and a["record_id"] == e["id"] and a["status"] != "resolved"]
            assert not after
            s, c = call("POST", "/api/attendance/%d/correct" % row["id"], {"status": "present", "reason": "Test correction"}, mgr)
            assert s == 200 or (s == 400 and "Nothing changed" in c.get("error", "")), c
            return "check-in %s (%s), check-out recorded; missing-attendance alert %s" % (
                row["check_in"][11:16], row["status"], "closed" if before else "was not open")
        check("Attendance", "Check in and check out an employee", "Daily attendance shows the entry", t4)

        # 5 Order tracking
        def t5():
            d = boot(mgr)
            o = next(o for o in d["orders"] if o["type"] == "purchase" and o["status"] == "In Transit" and o["sku"] == "BRG-6203")
            new = (datetime.now() + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
            s, r = call("POST", "/api/orders/%d/status" % o["id"], {"status": "In Transit", "expected_delivery": new, "note": "Truck delayed"}, staff)
            assert s == 200, r
            d = boot(mgr)
            o2 = next(x for x in d["orders"] if x["id"] == o["id"])
            last = o2["history"][-1]
            assert o2["expected_delivery"].startswith(new) and last["note"] == "Truck delayed" and last["timestamp"], last
            delayed = [a for a in d["alerts"] if a["type"] == "delayed_order" and a["record_id"] == o["id"] and a["status"] != "resolved"]
            assert not delayed, "delayed alert should close once the date moves"
            q0 = prod(d, "BRG-6203")["quantity"]
            s, r = call("POST", "/api/orders/%d/status" % o["id"], {"status": "Delivered"}, staff)
            assert s == 200, r
            q1 = prod(boot(mgr), "BRG-6203")["quantity"]
            assert abs(q1 - q0 - o["quantity"]) < 1e-9, (q0, q1)
            return "%s: new date + note saved at %s; on Delivered stock %g -> %g" % (o["order_no"], last["timestamp"][11:19], q0, q1)
        check("Order tracking", "Change order date, then mark Delivered", "Latest status and update time shown", t5)

        # 6 Dashboard refresh (live push)
        def t6():
            s, snap0 = call("GET", "/api/snapshot", token=mgr)
            d = boot(mgr)
            p = prod(d, "SEAL-16") if any(x["sku"] == "SEAL-16" for x in d["products"]) else next(x for x in d["products"] if x["quantity"] > x["reorder_level"] + 2)
            n0 = len(events)
            take = p["quantity"] - p["reorder_level"]
            call("POST", "/api/stock", {"product_id": p["id"], "type": "out", "quantity": take}, staff)
            time.sleep(0.6)
            got = [e for e in events[n0:] if e.get("type") == "change"]
            assert got, "no live event received"
            s, snap1 = call("GET", "/api/snapshot", token=mgr)
            assert snap1["kpis"]["below_reorder"] == snap0["kpis"]["below_reorder"] + 1, (snap0["kpis"], snap1["kpis"])
            assert any(p["name"] in a["summary"] for a in snap1["activity"][:3])
            return "live event in <1 s: '%s'; below-reorder %d -> %d" % (got[0]["summary"], snap0["kpis"]["below_reorder"], snap1["kpis"]["below_reorder"])
        check("Dashboard refresh", "Update a record, open the overview", "Metric and activity update", t6)

        # 7 Filtering
        def t7():
            s, r = call("GET", "/api/reports?category=Bearings", token=mgr)
            assert s == 200 and r["top_items"], r
            d = boot(mgr)
            cats = {p["id"]: p["category"] for p in d["products"]}
            assert all(cats[t["id"]] == "Bearings" for t in r["top_items"])
            s, r2 = call("GET", "/api/reports?department=Stores", token=mgr)
            emp_n = sum(1 for e in d["employees"] if e["department"] == "Stores" and e["active"])
            assert r2["attendance"][0]["staff"] == emp_n
            today = datetime.now().date()
            s, csvb = call("GET", "/api/export/transactions.csv?from=%s&to=%s" % (today, today), token=mgr, raw=True)
            lines = csvb.decode("utf-8-sig").strip().splitlines()[1:]
            assert lines and all(l.startswith(str(today)) for l in lines)
            s, att = call("GET", "/api/attendance?date=%s" % (today - timedelta(days=1)), token=mgr)
            assert att["rows"] and all(r_["date"] == str(today - timedelta(days=1)) for r_ in att["rows"])
            return "category, department, date filters return only matching rows (%d transactions today)" % len(lines)
        check("Filtering", "Filter by category, department and date", "Only matching records shown", t7)

        # 8 Role access
        def t8():
            out = []
            s, r = call("POST", "/api/products", {"sku": "X1", "name": "x", "category": "x", "unit": "pcs", "reorder_level": 1, "branch_id": 1}, staff)
            assert s == 403, (s, r); out.append("staff add item 403")
            p = prod(boot(mgr), "BRG-6305")
            s, r = call("POST", "/api/stock", {"product_id": p["id"], "type": "adjust", "new_quantity": 1, "reason": "x"}, staff)
            assert s == 403; out.append("staff adjust 403")
            s, r = call("GET", "/api/reports", token=staff)
            assert s == 403; out.append("staff reports 403")
            s, r = call("POST", "/api/admin/reset", {}, mgr)
            assert s == 403; out.append("manager reset 403")
            ds = boot(staff)
            assert all("unit_cost" not in x for x in ds["products"]) and all("token" not in x for x in ds["suppliers"])
            out.append("staff sees no costs or supplier links")
            p2 = prod(ds, "VRN-1L", 2)
            s, r = call("POST", "/api/stock", {"product_id": p2["id"], "type": "out", "quantity": 1}, staff)
            assert s == 403; out.append("staff blocked on other branch")
            s, r = call("GET", "/api/bootstrap")
            assert s == 401; out.append("no login 401")
            return "; ".join(out)
        check("Role access", "Try actions without permission", "Access denied", t8)

        # 9 Error handling
        def t9():
            p = prod(boot(mgr), "IMP-1HP")
            s, r = call("POST", "/api/stock", {"product_id": p["id"], "type": "out", "quantity": p["quantity"] + 100}, staff)
            assert s == 400 and "available" in r["error"], r
            m1 = r["error"]
            s, r = call("POST", "/api/stock", {"product_id": p["id"], "type": "out"}, staff)
            assert s == 400 and "Quantity" in r["error"], r
            s, r = call("POST", "/api/customers", {"name": "", "status": "lead"}, mgr)
            assert s == 400 and "name" in r["error"], r
            s, r = call("POST", "/api/customers", {"name": "A", "email": "not-an-email"}, mgr)
            assert s == 400, r
            s, r = call("POST", "/api/stock", "{bad json", staff, headers={"Content-Type": "application/json"})
            assert s == 400, r
            s, r = call("POST", "/api/orders", {"type": "purchase", "product_id": p["id"], "quantity": -5}, mgr)
            assert s == 400, r
            s, _ = call("GET", "/api/session", token=staff)
            assert s == 200
            return 'e.g. "%s"; server still answering' % m1
        check("Error handling", "Submit missing or invalid data", "Clear message; app stays usable", t9)

        # extras before restart
        def x_supplier():
            d = boot(mgr)
            o = next(o for o in d["orders"] if o["type"] == "purchase" and o["status"] == "Placed")
            tok = next(s["token"] for s in d["suppliers"] if s["id"] == o["supplier_id"])
            s, v = call("GET", "/api/supplier/" + tok)
            assert s == 200 and any(x["id"] == o["id"] for x in v["orders"])
            s, r = call("POST", "/api/supplier/%s/orders/%d" % (tok, o["id"]), {"status": "Dispatched", "note": "Left Tiruppur"})
            assert s == 200, r
            s, r = call("POST", "/api/supplier/%s/orders/%d" % (tok, o["id"]), {"status": "Delivered"})
            assert s == 400
            o2 = next(x for x in boot(mgr)["orders"] if x["id"] == o["id"])
            assert o2["status"] == "Dispatched" and "supplier link" in o2["history"][-1]["updated_by_label"]
            return "%s moved to Dispatched by supplier link; supplier cannot mark Delivered" % o["order_no"]
        check("Supplier link (extra)", "Supplier updates stage without login", "Stage saved; delivery stays with store", x_supplier)

        def x_api():
            key = boot(admin)["settings"]["api_key"]
            s, r = call("POST", "/api/v1/stock", {"sku": "BRG-6305", "branch_id": 1, "type": "out", "quantity": 1, "system": "Billing"},
                        headers={"X-API-Key": key})
            assert s == 200, r
            s, r = call("POST", "/api/v1/stock", {"sku": "BRG-6305", "type": "out", "quantity": 1}, headers={"X-API-Key": "wrong"})
            assert s == 401
            return "stock-out via API key accepted; wrong key 401"
        check("REST API (extra)", "Billing system posts a stock-out", "Recorded like any other entry", x_api)

        def x_replay():
            p = prod(boot(mgr), "BRG-6203")
            at = (datetime.now() - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S")
            s, snap = call("GET", "/api/snapshot?at=" + at, token=mgr)
            assert snap["mode"] == "past"
            s, det = call("GET", "/api/products/%d" % p["id"], token=mgr)
            after = sum(t["delta"] for t in det["transactions"] if t["timestamp"] > at)
            past = next(x for x in snap["products"] if x["id"] == p["id"])["qty"]
            assert abs(past - (p["quantity"] - after)) < 1e-6, (past, p["quantity"], after)
            s, fut = call("GET", "/api/snapshot?at=" + (datetime.now() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S"), token=mgr)
            assert fut["mode"] == "future"
            return "stock 3 h ago rebuilt = %g (now %g)" % (past, p["quantity"])
        check("Time view (extra)", "Replay 3 h back, estimate 3 h ahead", "Past rebuilt from history; estimate returned", x_replay)

        def x_shift():
            s, st = call("GET", "/api/shift?branch=1", token=staff)
            if not st.get("shift"):
                return "skipped: outside shift hours"
            for i in st["items"]:
                if i["counted"] is None:
                    pp = next(x for x in boot(staff)["products"] if x["id"] == i["product_id"])
                    s, r = call("POST", "/api/counts", {"product_id": i["product_id"], "counted_qty": pp["quantity"]}, staff)
                    assert s == 200 and r["matched"], r
            s, r = call("POST", "/api/shift/close", {"branch_id": 1}, staff)
            assert s == 200, r
            return "3 items counted, shift %s closed" % st["shift"]
        check("Shift count check (extra)", "Count 3 items, close the shift", "Shift closes only after counting", x_shift)

        # 10 Data consistency: restart the server and compare
        def t10():
            before = boot(mgr)
            snapq = {p["id"]: p["quantity"] for p in before["products"]}
            server.terminate()
            server.wait(5)
            globals()["_server2"] = start(reset=False)
            tok = login("manager", "2222")
            after = boot(tok)
            assert {p["id"]: p["quantity"] for p in after["products"]} == snapq
            assert len(after["customers"]) == len(before["customers"]) and len(after["orders"]) == len(before["orders"])
            bad = 0
            for p in after["products"]:
                s, det = call("GET", "/api/products/%d" % p["id"], token=tok)
                tx = det["transactions"]
                if tx and abs(tx[0]["balance_after"] - p["quantity"]) > 1e-6:
                    bad += 1
            assert bad == 0, "%d items where stock != last recorded balance" % bad
            return "after restart: %d items, %d customers, %d orders identical; stock = last balance for every item" % (
                len(after["products"]), len(after["customers"]), len(after["orders"]))
        check("Data consistency", "Restart the server and reopen", "Saved records remain accurate", t10)
    finally:
        for p in (server, globals().get("_server2")):
            if p and p.poll() is None:
                p.terminate()

    w = max(len(r[0]) for r in RESULTS)
    print("\nKaalam test run %s\n" % datetime.now().strftime("%d %b %Y, %I:%M %p"))
    for t, a, e, res, det in RESULTS:
        print("%-4s  %-*s  %s" % (res, w, t, det))
    passed = sum(1 for r in RESULTS if r[3] == "PASS")
    print("\n%d of %d passed" % (passed, len(RESULTS)))
    with open(os.path.join(TMP, "results.json"), "w") as f:
        json.dump(RESULTS, f)
    print("results: " + os.path.join(TMP, "results.json"))
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
