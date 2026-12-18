"""Time view: the business as it was at any past minute, right now, or as expected up to 12 hours ahead."""
from datetime import timedelta

from . import forecast
from .util import parse, ts, when, qty, SHIFTS, at_hour

PRIO = {"high": 0, "medium": 1, "low": 2}


def _status(q, reorder):
    if q <= 0:
        return "out"
    if q <= reorder:
        return "low"
    return "ok"


def build(store, at, now, branch_id=None, can_cost=False):
    if abs((at - now).total_seconds()) < 60:
        mode, at = "live", now
    elif at < now:
        mode = "past"
    else:
        mode = "future"
        at = min(at, now + timedelta(hours=forecast.HORIZON_H))
    T = ts(at)

    def bf(rows, key="branch_id"):
        return [r for r in rows if branch_id is None or r.get(key) == branch_id]

    branches = {b["id"]: b["name"] for b in store.q("SELECT id, name FROM branches")}
    products = bf(store.q("SELECT * FROM products ORDER BY name"))
    pending = store.q("SELECT * FROM orders WHERE status!='Delivered'")
    fcs = {}

    # ---------- stock ----------
    plist = []
    if mode == "past":
        deltas = {r["product_id"]: r["s"] for r in store.q(
            "SELECT product_id, SUM(delta) s FROM inventory_transactions WHERE timestamp>? GROUP BY product_id", (T,))}
        for p in products:
            if p["created_at"] > T:
                continue
            q = round(p["quantity"] - (deltas.get(p["id"]) or 0), 3)
            plist.append(_prow(p, branches, q, q, q, None))
    else:
        for p in products:
            fc = forecast.product_forecast(store, p, now, pending)
            fcs[p["id"]] = fc
            if mode == "live":
                plist.append(_prow(p, branches, p["quantity"], p["quantity"], p["quantity"], fc))
            else:
                pt = forecast.point_at(fc, at)
                plist.append(_prow(p, branches, pt["mid"], pt["low"], pt["high"], fc))
    rank = {"out": 0, "low": 1, "ok": 2}
    plist.sort(key=lambda r: (rank[r["status"]], r["runout_at"] or "9999", r["name"]))

    # ---------- alerts ----------
    if mode == "past":
        rows = store.q("SELECT * FROM alerts WHERE created_at<=? AND (resolved_at IS NULL OR resolved_at>?)", (T, T))
        for a in rows:
            a["status"] = "acknowledged" if a["acknowledged_at"] and a["acknowledged_at"] <= T else "open"
    else:
        rows = store.q("SELECT * FROM alerts WHERE status IN ('open','acknowledged')")
    alist = bf(rows)
    for a in alist:
        a["expected"] = False
    if mode == "future":
        open_keys = {(a["type"], a["record_id"]) for a in alist}
        for r in plist:
            fc = fcs[r["id"]]
            if r["status"] != "ok" and ("low_stock", r["id"]) not in open_keys:
                t_cross = fc["runout_at"] if r["status"] == "out" else fc["reorder_at"]
                alist.append({"id": None, "expected": True, "type": "low_stock", "record_type": "product",
                              "record_id": r["id"], "branch_id": r["branch_id"],
                              "priority": "high" if r["status"] == "out" else "medium",
                              "title": "Expected %s: %s (%s)" % ("to run out" if r["status"] == "out" else "low stock",
                                                                 r["name"], r["branch"]),
                              "detail": "Estimate: about %s left by then%s." % (
                                  qty(round(r["qty"], 1), r["unit"]),
                                  (", crossing the line around " + when(parse(t_cross), now)) if t_cross else ""),
                              "status": "expected", "created_at": t_cross or T})
            for risk in fc["at_risk"]:
                if risk["due"] <= T:
                    alist.append({"id": None, "expected": True, "type": "order_risk", "record_type": "order",
                                  "record_id": risk["order_id"], "branch_id": r["branch_id"], "priority": "high",
                                  "title": "Order %s may be short" % risk["order_no"],
                                  "detail": "Needs %s of %s at %s. Estimated shortfall: %s." % (
                                      qty(risk["quantity"], r["unit"]), r["name"], when(parse(risk["due"]), now),
                                      qty(risk["shortfall"], r["unit"])),
                                  "status": "expected", "created_at": risk["due"]})
    alist.sort(key=lambda a: (PRIO.get(a["priority"], 3), a["created_at"]))

    # ---------- attendance ----------
    D = at.date()
    emps = bf(store.q("SELECT * FROM employees WHERE active=1 ORDER BY shift, name"))
    att = {r["employee_id"]: r for r in store.q("SELECT * FROM attendance WHERE date=?", (D.isoformat(),))}
    people = []
    counts = {"on_duty": 0, "expected": 0, "left": 0, "absent": 0, "leave": 0, "not_in": 0, "off_shift": 0, "late": 0}
    for e in emps:
        s0, s1 = SHIFTS[e["shift"]]
        start, end = at_hour(D, s0), at_hour(D, s1)
        r = att.get(e["id"])
        state = "off_shift"
        if r and r["status"] in ("absent", "leave") and (mode == "future" or r["marked_at"] <= T):
            state = r["status"]
        elif mode == "future":
            if start <= at < end:
                if r and r["check_in"] and not r["check_out"]:
                    state = "on_duty"
                elif r and r["check_out"]:
                    state = "left"
                else:
                    state = "expected" if now < start else "not_in"
            elif at >= end:
                state = "left" if (r and r["check_in"]) else ("off_shift" if now < start else "not_in")
        else:
            if r and r["check_in"] and r["check_in"] <= T:
                state = "left" if (r["check_out"] and r["check_out"] <= T) else "on_duty"
            elif start <= at:
                state = "not_in"
        if r and r["status"] == "late" and r["check_in"] and (mode == "future" or r["check_in"] <= T):
            counts["late"] += 1
        counts[state] += 1
        people.append({"id": e["id"], "name": e["name"], "department": e["department"], "shift": e["shift"],
                       "role_title": e["role_title"], "branch_id": e["branch_id"], "state": state,
                       "check_in": r["check_in"] if r else None, "check_out": r["check_out"] if r else None})

    # ---------- orders ----------
    all_orders = bf(store.q("SELECT o.*, p.name AS product, p.unit, s.name AS supplier, c.name AS customer FROM orders o"
                            " JOIN products p ON p.id=o.product_id LEFT JOIN suppliers s ON s.id=o.supplier_id"
                            " LEFT JOIN customers c ON c.id=o.customer_id ORDER BY o.expected_delivery"))
    olist = []
    if mode == "past":
        hist = {}
        for h in store.q("SELECT * FROM order_status_history WHERE timestamp<=? ORDER BY timestamp, id", (T,)):
            hist[h["order_id"]] = h
        for o in all_orders:
            h = hist.get(o["id"])
            if not h or o["created_at"] > T:
                continue
            exp = h["expected_delivery"] or o["expected_delivery"]
            if h["status"] == "Delivered" and h["timestamp"] < ts(at - timedelta(hours=24)):
                continue
            olist.append(_orow(o, h["status"], exp, h["status"] != "Delivered" and exp < T, False))
    else:
        for o in all_orders:
            if o["status"] == "Delivered":
                if o["delivered_at"] and o["delivered_at"] >= ts(now - timedelta(hours=24)) and mode == "live":
                    olist.append(_orow(o, o["status"], o["expected_delivery"], False, False))
                continue
            late = o["expected_delivery"] < ts(now)
            olist.append(_orow(o, o["status"], o["expected_delivery"], late, mode == "future" and o["expected_delivery"] <= T))

    # ---------- follow-ups ----------
    frows = store.q("SELECT i.*, c.name AS customer, c.branch_id FROM interactions i JOIN customers c ON c.id=i.customer_id"
                    " WHERE i.follow_up_date IS NOT NULL AND i.created_at<=? ORDER BY i.follow_up_date", (T if mode != "future" else ts(now),))
    flist = []
    for i in bf(frows):
        open_at = i["status"] == "open" or (i["status"] == "done" and i["completed_at"] and i["completed_at"] > T and mode == "past")
        if not open_at:
            continue
        due = i["follow_up_date"]
        if due < T:
            state = "overdue"
        elif due[:10] == T[:10] or (mode == "future" and due <= T):
            state = "due"
        else:
            continue
        flist.append({"id": i["id"], "customer_id": i["customer_id"], "customer": i["customer"], "due": due,
                      "state": state, "note": i["note"]})

    # ---------- activity / coming up ----------
    activity = []
    if mode != "future":
        act = store.q("SELECT * FROM activity_log WHERE timestamp<=? ORDER BY timestamp DESC, id DESC LIMIT 60", (T,))
        activity = [a for a in act if branch_id is None or a["branch_id"] in (None, branch_id)][:14]
    upcoming = [] if mode == "past" else _upcoming(store, now, at, plist, fcs, olist, emps, att, flist, branch_id)

    kp = {
        "below_reorder": sum(1 for r in plist if r["status"] != "ok"),
        "out_of_stock": sum(1 for r in plist if r["status"] == "out"),
        "items": len(plist),
        "open_alerts": len(alist),
        "high_alerts": sum(1 for a in alist if a["priority"] == "high"),
        "on_duty": counts["on_duty"] + counts["expected"],
        "staff_total": len(emps),
        "absent": counts["absent"] + counts["leave"],
        "not_in": counts["not_in"],
        "late_orders": sum(1 for o in olist if o["delayed"]),
        "open_orders": sum(1 for o in olist if o["status"] != "Delivered"),
        "followups_due": len(flist),
        "followups_overdue": sum(1 for f in flist if f["state"] == "overdue"),
    }
    if can_cost:
        cost = {p["id"]: p["unit_cost"] for p in products}
        kp["stock_value"] = round(sum(max(0, r["qty"]) * cost.get(r["id"], 0) for r in plist))
    return {"mode": mode, "at": T, "now": ts(now), "branch_id": branch_id, "kpis": kp, "products": plist,
            "alerts": alist, "people": people, "attendance": counts, "orders": olist, "followups": flist,
            "activity": activity, "upcoming": upcoming, "horizon_h": forecast.HORIZON_H}


def _prow(p, branches, q, low, high, fc):
    return {"id": p["id"], "sku": p["sku"], "name": p["name"], "unit": p["unit"], "category": p["category"],
            "branch_id": p["branch_id"], "branch": branches.get(p["branch_id"], ""), "rack": p["rack"],
            "reorder_level": p["reorder_level"], "qty": q, "low": low, "high": high,
            "status": _status(q, p["reorder_level"]),
            "runout_at": fc["runout_at"] if fc else None, "reorder_at": fc["reorder_at"] if fc else None,
            "pace": fc["pace"] if fc else None, "at_risk": fc["at_risk"] if fc else []}


def _orow(o, status, expected, delayed, due_by):
    return {"id": o["id"], "order_no": o["order_no"], "type": o["type"], "branch_id": o["branch_id"],
            "party": o["supplier"] if o["type"] == "purchase" else o["customer"], "product": o["product"],
            "quantity": o["quantity"], "unit": o["unit"], "status": status, "expected": expected,
            "delayed": delayed, "due_by": due_by}


def _upcoming(store, now, at, plist, fcs, olist, emps, att, flist, branch_id):
    horizon = now + timedelta(hours=forecast.HORIZON_H)
    ev = []
    for r in plist:
        fc = fcs.get(r["id"])
        if not fc:
            continue
        if fc["reorder_at"]:
            ev.append((fc["reorder_at"], "medium", "stock", r["id"],
                       "%s (%s) runs low" % (r["name"], r["branch"])))
        if fc["runout_at"] and parse(fc["runout_at"]) > now:
            ev.append((fc["runout_at"], "high", "stock", r["id"], "%s (%s) expected to run out" % (r["name"], r["branch"])))
        for risk in fc["at_risk"]:
            ev.append((max(risk["due"], ts(now)), "high", "order", risk["order_id"],
                       "Order %s needs %s, may be short by %s" % (risk["order_no"], qty(risk["quantity"], r["unit"]),
                                                                  qty(risk["shortfall"], r["unit"]))))
        for inc in fc["incoming"]:
            if parse(inc["due"]) <= horizon:
                ev.append((inc["due"], "info", "order", inc["order_id"],
                           "%s arriving: %s of %s" % (inc["order_no"], qty(inc["quantity"], r["unit"]), r["name"])))
    risky = {(e[3]) for e in ev if e[2] == "order" and e[1] == "high"}
    for o in olist:
        if o["type"] == "sales" and o["status"] != "Delivered" and now < parse(o["expected"]) <= horizon and o["id"] not in risky:
            ev.append((o["expected"], "info", "order", o["id"], "%s due for %s (%s %s)" % (
                o["order_no"], o["party"], qty(o["quantity"], o["unit"]), o["product"])))
    for sh, (s0, s1) in SHIFTS.items():
        for d in (now.date(), (now + timedelta(days=1)).date()):
            t = at_hour(d, s0)
            if now < t <= horizon:
                n = sum(1 for e in emps if e["shift"] == sh and not (
                    d == now.date() and att.get(e["id"]) and att[e["id"]]["status"] in ("absent", "leave")))
                ev.append((ts(t), "info", "shift", None, "Shift %s starts: %d staff scheduled" % (sh, n)))
    for f in flist:
        if parse(f["due"]) > now:
            ev.append((f["due"], "info", "followup", f["customer_id"], "Follow-up due: %s" % f["customer"]))
    for c in store.q("SELECT * FROM calendar_events WHERE date>=? AND date<=?",
                     (now.date().isoformat(), horizon.date().isoformat())):
        t = c["date"] + "T06:00:00"
        if t > ts(now):
            ev.append((t, "info", "calendar", c["id"], "%s (demand x%s)" % (c["name"], ("%g" % c["multiplier"]))))
    ev.sort(key=lambda e: e[0])
    T = ts(at)
    return [{"t": e[0], "severity": e[1], "kind": e[2], "record_id": e[3], "text": e[4], "by_selected": e[0] <= T}
            for e in ev]
