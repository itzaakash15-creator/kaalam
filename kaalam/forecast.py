"""Stock forecast. Plain, explainable maths (no black box):

expected use per hour = average use in that hour over the last 14 days
                        x weekday factor x calendar-event factor x today's pace
then booked sales orders are subtracted at their due time and on-time purchase
orders are added at their expected time. The range comes from how much daily
use has varied over the last 14 days.
"""
import math
from collections import defaultdict
from datetime import timedelta, date

from .util import parse, ts, WORK_START, WORK_END, at_hour

HISTORY_DAYS = 14
STEP_MIN = 15
HORIZON_H = 12

_cache = {}


def clear_cache():
    _cache.clear()


def cal_map(store, d0, d1):
    m = defaultdict(lambda: 1.0)
    for r in store.q("SELECT date, multiplier FROM calendar_events WHERE date>=? AND date<=?",
                     (d0.isoformat(), d1.isoformat())):
        m[r["date"]] *= max(0.0, float(r["multiplier"]))
    return m


def model(store, pid, end_day):
    """Usage pattern from the 14 full days before end_day."""
    key = (pid, end_day.isoformat())
    if key in _cache:
        return _cache[key]
    start_day = end_day - timedelta(days=HISTORY_DAYS)
    rows = store.q(
        "SELECT timestamp, quantity FROM inventory_transactions WHERE product_id=? AND type='out'"
        " AND (ref_type IS NULL OR ref_type!='order') AND timestamp>=? AND timestamp<?",
        (pid, start_day.isoformat() + "T00:00:00", end_day.isoformat() + "T00:00:00"))
    cal = cal_map(store, start_day, end_day)
    by_dh = defaultdict(float)
    for r in rows:
        t = r["timestamp"]
        by_dh[(t[:10], int(t[11:13]))] += r["quantity"]
    profile = [0.0] * 24
    daily = {}
    for i in range(HISTORY_DAYS):
        d = (start_day + timedelta(days=i)).isoformat()
        mult = cal[d] if cal[d] > 0 else 1.0
        tot = 0.0
        for h in range(24):
            v = by_dh.get((d, h), 0.0) / mult
            profile[h] += v
            tot += v
        daily[d] = tot
    profile = [v / HISTORY_DAYS for v in profile]
    totals = list(daily.values())
    mean = sum(totals) / len(totals) if totals else 0.0
    if mean > 0:
        var = sum((x - mean) ** 2 for x in totals) / len(totals)
        cv = min(0.6, max(0.08, (var ** 0.5) / mean))
        wd = []
        for dow in range(7):
            vals = [v for d, v in daily.items() if date.fromisoformat(d).weekday() == dow]
            f = (sum(vals) / len(vals)) / mean if vals else 1.0
            wd.append(min(1.4, max(0.6, f)))
    else:
        cv, wd = 0.2, [1.0] * 7
    res = {"profile": profile, "wd": wd, "cv": cv, "daily_mean": mean}
    _cache[key] = res
    return res


def expected_between(m, cal, t0, t1):
    total = 0.0
    t = t0
    while t < t1:
        nxt = min(t1, t.replace(minute=0, second=0) + timedelta(hours=1))
        frac = (nxt - t).total_seconds() / 3600.0
        total += m["profile"][t.hour] * frac * m["wd"][t.weekday()] * cal[t.date().isoformat()]
        t = nxt
    return total


def actual_out(store, pid, t0, t1):
    return store.val(
        "SELECT COALESCE(SUM(quantity),0) FROM inventory_transactions WHERE product_id=? AND type='out'"
        " AND (ref_type IS NULL OR ref_type!='order') AND timestamp>? AND timestamp<=?",
        (pid, ts(t0), ts(t1)))


def pace(store, pid, m, cal, now):
    """Today's use vs normal so far. Damped so one bulk issue does not swing it wildly."""
    start = at_hour(now.date(), WORK_START)
    if now <= start + timedelta(minutes=45):
        return 1.0, 0.0, 0.0
    exp = expected_between(m, cal, start, now)
    act = actual_out(store, pid, start, now)
    if exp < 2:
        return 1.0, act, exp
    ratio = act / exp
    return max(0.6, min(2.0, 1 + 0.5 * (ratio - 1))), act, exp


def short(x, p):
    """Shortfall to show: whole numbers for countable units (nobody is short by 7.3 bearings)."""
    if p.get("unit") in ("pcs", "set", "box", "nos"):
        return float(math.ceil(x - 1e-9))
    return round(x, 1)


def product_forecast(store, p, now, pending_orders, horizon_h=HORIZON_H):
    m = model(store, p["id"], now.date())
    end = now + timedelta(hours=horizon_h)
    cal = cal_map(store, now.date(), end.date())
    pc, act, exp = pace(store, p["id"], m, cal, now)
    mine = [o for o in pending_orders if o["product_id"] == p["id"]]
    booked = sorted([o for o in mine if o["type"] == "sales" and not o["stock_posted"]],
                    key=lambda o: o["expected_delivery"])
    incoming = sorted([o for o in mine if o["type"] == "purchase" and parse(o["expected_delivery"]) > now],
                      key=lambda o: o["expected_delivery"])
    late_in = [o for o in mine if o["type"] == "purchase" and parse(o["expected_delivery"]) <= now]

    q0 = float(p["quantity"])
    cv = m["cv"]
    booked_cum = 0.0
    inc_cum = 0.0
    risk = []
    for o in booked:  # already overdue: counted straight away
        if parse(o["expected_delivery"]) <= now:
            avail = q0 - booked_cum
            if avail < o["quantity"]:
                risk.append({"order_id": o["id"], "order_no": o["order_no"], "due": o["expected_delivery"],
                             "quantity": o["quantity"], "shortfall": short(o["quantity"] - max(0, avail), p)})
            booked_cum += o["quantity"]
    pts = [{"t": ts(now), "mid": round(max(q0 - booked_cum, 0), 2),
            "low": round(max(q0 - booked_cum, 0), 2), "high": round(max(q0 - booked_cum, 0), 2)}]
    cons = 0.0
    runout = now if q0 - booked_cum <= 0 else None
    reorder_at = None
    prev = now
    steps = int(horizon_h * 60 // STEP_MIN)
    for i in range(1, steps + 1):
        t = now + timedelta(minutes=STEP_MIN * i)
        cons += expected_between(m, cal, prev, t) * pc
        for o in incoming:
            d = parse(o["expected_delivery"])
            if prev < d <= t:
                inc_cum += o["quantity"]
        for o in booked:
            d = parse(o["expected_delivery"])
            if prev < d <= t:
                avail = q0 - booked_cum + inc_cum - cons
                if avail < o["quantity"]:
                    risk.append({"order_id": o["id"], "order_no": o["order_no"], "due": o["expected_delivery"],
                                 "quantity": o["quantity"], "shortfall": short(o["quantity"] - max(0, avail), p)})
                booked_cum += o["quantity"]
        base = q0 - booked_cum + inc_cum
        mid = base - cons
        if runout is None and mid <= 0:
            runout = t
        if reorder_at is None and q0 > p["reorder_level"] and mid <= p["reorder_level"]:
            reorder_at = t
        pts.append({"t": ts(t), "mid": round(max(mid, 0), 2),
                    "low": round(max(base - cons * (1 + cv), 0), 2),
                    "high": round(max(base - cons * (1 - cv), 0), 2)})
        prev = t
    return {
        "points": pts,
        "runout_at": ts(runout) if runout else None,
        "reorder_at": ts(reorder_at) if reorder_at else None,
        "pace": round(pc, 2), "pace_actual": round(act, 2), "pace_expected": round(exp, 2),
        "cv": round(cv, 3), "daily_mean": round(m["daily_mean"], 2),
        "next_4h": round(expected_between(m, cal, now, now + timedelta(hours=4)) * pc, 2),
        "booked": [{"order_id": o["id"], "order_no": o["order_no"], "due": o["expected_delivery"],
                    "quantity": o["quantity"]} for o in booked],
        "incoming": [{"order_id": o["id"], "order_no": o["order_no"], "due": o["expected_delivery"],
                      "quantity": o["quantity"]} for o in incoming],
        "late_incoming": [{"order_id": o["id"], "order_no": o["order_no"], "due": o["expected_delivery"],
                           "quantity": o["quantity"]} for o in late_in],
        "at_risk": risk,
    }


def point_at(fc, t):
    """Forecast value at time t (nearest step at or before t)."""
    best = fc["points"][0]
    for pt in fc["points"]:
        if pt["t"] <= ts(t):
            best = pt
        else:
            break
    return best


def accuracy_yesterday(store, products, now):
    """How close yesterday's forecast (made from the 14 days before it) was to what really happened."""
    y = now.date() - timedelta(days=1)
    cal = cal_map(store, y, y)
    rows = []
    for p in products:
        m = model(store, p["id"], y)
        f = expected_between(m, cal, at_hour(y, WORK_START), at_hour(y, WORK_END))
        a = actual_out(store, p["id"], at_hour(y, 0), at_hour(y, 23, 59))
        if a <= 0 and f <= 0:
            continue
        acc = max(0.0, 1 - abs(f - a) / a) if a > 0 else 0.0
        rows.append({"product_id": p["id"], "name": p["name"], "unit": p["unit"], "branch_id": p["branch_id"],
                     "forecast": round(f, 1), "actual": round(a, 1), "accuracy": round(acc * 100, 1)})
    overall = round(sum(r["accuracy"] for r in rows) / len(rows), 1) if rows else None
    return {"date": y.isoformat(), "overall": overall, "items": rows}
