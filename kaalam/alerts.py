"""Alert rules (PDF Part 2, section 4). One open alert per problem: no duplicates.

Condition alerts (low stock, late order, overdue follow-up, missing attendance) close by
themselves when the problem is fixed. Review alerts (no movement, unusual movement) are
closed by a manager after checking. We never state a cause we cannot prove.
"""
import json
import threading
import urllib.request
from collections import defaultdict
from datetime import timedelta

from . import forecast
from .util import parse, ts, clock, when, duration, qty, SHIFTS, WORK_START, WORK_END, at_hour

REVIEW_TYPES = {"no_movement", "unusual_movement"}
SUPPRESS = {"no_movement": timedelta(hours=3), "unusual_movement": timedelta(hours=2)}
AUTO_NOTE = {
    "low_stock": "Stock is back above the order-more level",
    "delayed_order": "Order delivered or date updated",
    "overdue_followup": "Follow-up done or rescheduled",
    "missing_attendance": "Attendance recorded",
    "no_movement": "Stock movement recorded",
    "unusual_movement": "Closed after 4 hours",
}


def last_cross_time(store, p):
    rows = store.q("SELECT timestamp, balance_after, delta FROM inventory_transactions WHERE product_id=?"
                   " ORDER BY timestamp DESC, id DESC LIMIT 300", (p["id"],))
    for r in rows:
        before = r["balance_after"] - r["delta"]
        if r["balance_after"] <= p["reorder_level"] < before:
            return parse(r["timestamp"])
    return None


def manager_id(store):
    return store.val("SELECT id FROM users WHERE role='manager' AND active=1 ORDER BY id LIMIT 1") or \
        store.val("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1")


def desired_alerts(store, now):
    mods = store.modules()
    mgr = manager_id(store)
    out = {}
    branches = {b["id"]: b["name"] for b in store.q("SELECT id, name FROM branches")}
    pending = store.q("SELECT * FROM orders WHERE status!='Delivered'")

    if "inventory" in mods:
        cal = forecast.cal_map(store, now.date() - timedelta(days=1), now.date())
        for p in store.q("SELECT * FROM products"):
            where = branches.get(p["branch_id"], "")
            m = forecast.model(store, p["id"], now.date())
            if p["quantity"] <= p["reorder_level"]:
                fc = forecast.product_forecast(store, p, now, pending)
                since = last_cross_time(store, p) or parse(p["updated_at"])
                runout = parse(fc["runout_at"]) if fc["runout_at"] else None
                high = p["quantity"] <= 0 or (runout and runout - now <= timedelta(hours=4)) or fc["at_risk"]
                bits = ["%s left. Order more at %s." % (qty(p["quantity"], p["unit"]), qty(p["reorder_level"], p["unit"]))]
                if p["quantity"] <= 0:
                    bits = ["Out of stock. Order more at %s." % qty(p["reorder_level"], p["unit"])]
                elif runout:
                    bits.append("At the current pace it runs out around %s." % when(runout, now))
                for r in fc["at_risk"]:
                    bits.append("Order %s (%s) may be short by %s." % (r["order_no"], qty(r["quantity"], p["unit"]),
                                                                       qty(r["shortfall"], p["unit"])))
                if fc["late_incoming"]:
                    bits.append("The supplier order %s is late." % ", ".join(o["order_no"] for o in fc["late_incoming"]))
                out[("low_stock", "product", p["id"])] = dict(
                    branch_id=p["branch_id"], priority="high" if high else "medium",
                    title="Low stock: %s (%s)" % (p["name"], where), detail=" ".join(bits),
                    suggestion="Order more: check if an order from the supplier is already on the way, or place a new one.",
                    owner=mgr, since=since)
            # No movement recorded for 3 hours while this item normally moves.
            if WORK_START + 3 <= now.hour < WORK_END:
                last = store.val("SELECT MAX(timestamp) FROM inventory_transactions WHERE product_id=?", (p["id"],))
                last_t = parse(last) if last else None
                if last_t is None or last_t < now - timedelta(hours=3):
                    exp3 = forecast.expected_between(m, cal, now - timedelta(hours=3), now)
                    if exp3 >= 6:
                        since = (last_t + timedelta(hours=3)) if last_t else now
                        out[("no_movement", "product", p["id"])] = dict(
                            branch_id=p["branch_id"], priority="low",
                            title="No movement recorded: %s (%s)" % (p["name"], where),
                            detail="Nothing recorded for %s. Normally about %s is used in 3 hours."
                                   % (duration(now - last_t) if last_t else "today", qty(round(exp3), p["unit"])),
                            suggestion="Check the rack and confirm entries are being recorded.",
                            owner=mgr, since=min(since, now))
            # Sudden change: far more taken in the last hour than normal.
            out60 = forecast.actual_out(store, p["id"], now - timedelta(hours=1), now)
            exp60 = forecast.expected_between(m, cal, now - timedelta(hours=1), now)
            if out60 >= 8 and out60 >= max(2 * exp60, exp60 + 5):
                last_out = store.val("SELECT MAX(timestamp) FROM inventory_transactions WHERE product_id=? AND type='out'",
                                     (p["id"],))
                out[("unusual_movement", "product", p["id"])] = dict(
                    branch_id=p["branch_id"], priority="medium",
                    title="Unusual movement: %s (%s)" % (p["name"], where),
                    detail="%s taken out in the last hour. Normal for this hour is about %s. Cause not known."
                           % (qty(out60, p["unit"]), qty(round(exp60), p["unit"])),
                    suggestion="Check these entries before acting. The cause is not known yet.",
                    owner=mgr, since=parse(last_out) if last_out else now)

    if "supply_chain" in mods:
        for o in pending:
            exp = parse(o["expected_delivery"])
            if exp >= now:
                continue
            p = store.one("SELECT name, unit, branch_id FROM products WHERE id=?", (o["product_id"],))
            last = store.one("SELECT status, timestamp FROM order_status_history WHERE order_id=?"
                             " ORDER BY timestamp DESC, id DESC LIMIT 1", (o["id"],))
            if o["type"] == "purchase":
                party = store.val("SELECT name FROM suppliers WHERE id=?", (o["supplier_id"],))
                what = "Supplier order %s from %s" % (o["order_no"], party)
                sug = "Call the supplier and update the expected date. Stock may run low."
            else:
                party = store.val("SELECT name FROM customers WHERE id=?", (o["customer_id"],))
                what = "Customer order %s for %s" % (o["order_no"], party)
                sug = "Tell the customer and update the dispatch plan."
            out[("delayed_order", "order", o["id"])] = dict(
                branch_id=o["branch_id"], priority="high",
                title="%s is late" % what,
                detail="%s %s. Expected %s, now %s late. Last update: %s at %s." % (
                    qty(o["quantity"], p["unit"]), p["name"], when(exp, now), duration(now - exp),
                    last["status"] if last else o["status"], when(parse(last["timestamp"]), now) if last else "-"),
                suggestion=sug, owner=o["owner_user_id"] or mgr, since=exp)

    if "customers" in mods:
        rows = store.q("SELECT i.*, c.name AS cname, c.owner_user_id, c.branch_id FROM interactions i"
                       " JOIN customers c ON c.id=i.customer_id WHERE i.status='open' AND i.follow_up_date<?",
                       (ts(now),))
        for r in rows:
            due = parse(r["follow_up_date"])
            out[("overdue_followup", "interaction", r["id"])] = dict(
                branch_id=r["branch_id"], priority="medium",
                title="Follow-up overdue: %s" % r["cname"],
                detail="Was due %s (%s ago). Last note: \"%s\"" % (when(due, now), duration(now - due), r["note"]),
                suggestion="Call or visit, then add a note or set a new date.",
                owner=r["owner_user_id"] or mgr, since=due)

    if "employees" in mods:
        today = now.date().isoformat()
        have = {r["employee_id"] for r in store.q("SELECT employee_id FROM attendance WHERE date=?", (today,))}
        for e in store.q("SELECT * FROM employees WHERE active=1"):
            s0, _ = SHIFTS[e["shift"]]
            start = at_hour(now.date(), s0)
            if now >= start + timedelta(minutes=30) and e["id"] not in have:
                out[("missing_attendance", "employee", e["id"])] = dict(
                    branch_id=e["branch_id"], priority="medium",
                    title="Attendance missing: %s" % e["name"],
                    detail="%s, shift %s started at %s. No check-in recorded." % (e["role_title"] or e["department"],
                                                                                 e["shift"], clock(start)),
                    suggestion="Verify with the team, then mark present, absent or leave.",
                    owner=mgr, since=start + timedelta(minutes=30))
    return out


def evaluate(store, now, notify=None):
    """Bring stored alerts in line with current conditions. Returns {'created': [...], 'resolved': [...]}"""
    biz = store.business()
    desired = desired_alerts(store, now)
    existing = store.q("SELECT * FROM alerts WHERE status IN ('open','acknowledged')")
    by_key = {(a["type"], a["record_type"], a["record_id"]): a for a in existing}
    created, resolved = [], []
    for key, d in desired.items():
        a = by_key.get(key)
        if a:
            if (a["priority"], a["title"], a["detail"]) != (d["priority"], d["title"], d["detail"]):
                store.ex("UPDATE alerts SET priority=?, title=?, detail=?, suggestion=?, updated_at=? WHERE id=?",
                         (d["priority"], d["title"], d["detail"], d["suggestion"], ts(now), a["id"]))
            continue
        if key[0] in SUPPRESS:
            recent = store.val("SELECT COUNT(*) FROM alerts WHERE type=? AND record_type=? AND record_id=?"
                               " AND status='resolved' AND resolved_at>?",
                               (key[0], key[1], key[2], ts(now - SUPPRESS[key[0]])))
            if recent:
                continue
        since = min(d["since"], now) if d["since"] else now
        aid = store.ex(
            "INSERT INTO alerts(business_id, branch_id, type, record_type, record_id, priority, title, detail,"
            " suggestion, owner_user_id, status, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?, 'open', ?, ?)",
            (biz["id"], d["branch_id"], key[0], key[1], key[2], d["priority"], d["title"], d["detail"],
             d["suggestion"], d["owner"], ts(since), ts(now)))
        store.log("alert_created", "alert", aid, "Alert: " + d["title"], branch_id=d["branch_id"], when=ts(since))
        created.append({"id": aid, "type": key[0], "priority": d["priority"], "title": d["title"],
                        "detail": d["detail"], "owner_user_id": d["owner"]})
    for key, a in by_key.items():
        if key in desired:
            continue
        if key[0] == "unusual_movement" and parse(a["created_at"]) > now - timedelta(hours=4):
            continue  # stays until a manager reviews it (or 4 hours pass)
        store.ex("UPDATE alerts SET status='resolved', resolved_at=?, updated_at=?, resolution_note=? WHERE id=?",
                 (ts(now), ts(now), AUTO_NOTE.get(key[0], "Condition cleared"), a["id"]))
        store.log("alert_resolved", "alert", a["id"], "Closed: " + a["title"], branch_id=a["branch_id"], when=ts(now))
        resolved.append({"id": a["id"], "title": a["title"]})
    store.commit()
    if created and biz and biz.get("webhook_url"):
        _send_webhook(biz["webhook_url"], created)
    return {"created": created, "resolved": resolved}


def _send_webhook(url, alerts):
    def run():
        try:
            body = json.dumps({"event": "alerts.created", "alerts": alerts}).encode()
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=4).read()
        except Exception:
            pass  # offline or bad URL: the in-app alert still works
    threading.Thread(target=run, daemon=True).start()
