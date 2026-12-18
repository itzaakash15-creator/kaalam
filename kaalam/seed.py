"""SAMPLE DATA for a fictional Coimbatore pump & motor spares business.

All names, numbers and history below are generated for the demo and are labelled
as sample data in the app. History is generated backwards from "now" so the
present-day story (a late bearing delivery, an absent store-keeper, a big dealer
order due later today) is the same whenever the demo is reset.
"""
import bisect
import json
import random
import secrets
from datetime import timedelta

from . import alerts, forecast
from .util import ts, now as _now, hash_pin, SHIFTS, WORK_START, WORK_END, at_hour, qty

DAYS = 16  # 14 days for the forecast + yesterday for the accuracy check + spare
HOUR_W = {6: .03, 7: .05, 8: .07, 9: .09, 10: .09, 11: .08, 12: .06, 13: .05,
          14: .06, 15: .07, 16: .08, 17: .08, 18: .07, 19: .05, 20: .04, 21: .03}
WD = [1.05, 1.0, 1.1, 0.95, 1.08, 0.92, 0.7]  # Mon..Sun
OUT_REASONS = ["Counter sale", "Counter sale", "Dealer pickup", "Issued to service team", "Counter sale"]

USERS = [  # username, PIN, display name, role, branch index (None = all branches)
    ("admin", "1111", "Anand (Owner)", "admin", None),
    ("manager", "2222", "Priya (Manager)", "manager", None),
    ("staff", "3333", "Karthik (Store staff)", "staff", 1),
    ("counter", "4444", "Vijay (Counter staff)", "staff", 2),
]

SUPPLIERS = [  # name, contact, city, category
    ("Sakthi Bearing Agencies", "Ramesh", "Coimbatore", "Bearings"),
    ("Kongu Seals & Gaskets", "Geetha", "Tiruppur", "Seals"),
    ("Annai Copper Wires", "Suresh", "Salem", "Winding Wire"),
    ("Vel Electricals", "Mani", "Coimbatore", "Electrical"),
    ("Kovai Castings & Machining", "Babu", "Coimbatore", "Castings"),
]
CAT_SUP = {"Bearings": 0, "Seals": 1, "Winding Wire": 2, "Electrical": 3,
           "Castings": 4, "Machined Parts": 4, "Consumables": 4}

PRODUCTS = [  # branch, sku, name, category, unit, reorder, max, daily use, cost, gst, rack, step
    (1, "BRG-6203", "Ball Bearing 6203-2Z", "Bearings", "pcs", 60, 220, 70, 85, 18, "A1", 1),
    (1, "BRG-6204", "Ball Bearing 6204-2Z", "Bearings", "pcs", 50, 180, 45, 110, 18, "A1", 1),
    (1, "BRG-6305", "Ball Bearing 6305-2Z", "Bearings", "pcs", 30, 120, 20, 210, 18, "A2", 1),
    (1, "SEL-12", "Mechanical Seal 12 mm", "Seals", "pcs", 40, 160, 30, 140, 18, "A3", 1),
    (1, "SEL-16", "Mechanical Seal 16 mm", "Seals", "pcs", 30, 120, 22, 175, 18, "A3", 1),
    (1, "CW-22", "Copper Winding Wire 22 SWG", "Winding Wire", "kg", 25, 120, 18, 980, 18, "B1", 0.5),
    (1, "CW-24", "Copper Winding Wire 24 SWG", "Winding Wire", "kg", 20, 90, 12, 1010, 18, "B1", 0.5),
    (1, "CAP-36", "Run Capacitor 36 uF", "Electrical", "pcs", 40, 200, 35, 95, 18, "C1", 1),
    (1, "CAP-100", "Start Capacitor 100 uF", "Electrical", "pcs", 25, 120, 15, 120, 18, "C1", 1),
    (1, "IMP-1HP", "CI Impeller 1 HP", "Castings", "pcs", 15, 60, 8, 420, 18, "D1", 1),
    (1, "SFT-EN8", "Pump Shaft EN8", "Machined Parts", "pcs", 15, 60, 7, 380, 18, "D2", 1),
    (1, "CBL-4C", "Submersible Cable 4-core 2.5 sq mm", "Electrical", "m", 150, 800, 220, 62, 18, "E1", 5),
    (1, "VRN-1L", "Insulating Varnish", "Consumables", "L", 15, 60, 6, 290, 18, "F1", 0.5),
    (1, "GLD-8", "Gland Rope 8 mm", "Consumables", "kg", 8, 40, 3, 450, 18, "F2", 0.5),
    (2, "BRG-6203", "Ball Bearing 6203-2Z", "Bearings", "pcs", 25, 80, 18, 85, 18, "C-1", 1),
    (2, "SEL-12", "Mechanical Seal 12 mm", "Seals", "pcs", 15, 60, 9, 140, 18, "C-2", 1),
    (2, "CAP-36", "Run Capacitor 36 uF", "Electrical", "pcs", 20, 90, 14, 95, 18, "C-3", 1),
    (2, "CW-22", "Copper Winding Wire 22 SWG", "Winding Wire", "kg", 8, 35, 4, 980, 18, "C-4", 0.5),
    (2, "VRN-1L", "Insulating Varnish", "Consumables", "L", 6, 25, 2.5, 290, 18, "C-5", 0.5),
    (2, "CBL-4C", "Submersible Cable 4-core 2.5 sq mm", "Electrical", "m", 60, 300, 70, 62, 18, "C-6", 5),
]
STORY_QTY = {(1, "BRG-6203"): 72, (2, "VRN-1L"): 4}
QUIET_MIN = {(1, "CBL-4C"): 210}  # nothing recorded for 3.5 h -> "no movement" alert

CUSTOMERS = [  # name, contact, city, status, owner username, branch
    ("Nila Pumps & Motors", "Senthil Kumar", "Gandhipuram", "won", "manager", 1),
    ("Arun Agro Services", "Arun", "Pollachi", "follow_up", "manager", 1),
    ("Selvam Motor Rewinding Works", "Selvam", "Saibaba Colony", "won", "admin", 1),
    ("Green Field Borewells", "Prabhu", "Mettupalayam", "enquiry", "manager", 1),
    ("Deepam Engineering", "Dinesh", "Tiruppur", "lead", "admin", 1),
    ("Sri Kumaran Electricals", "Kumaran", "Udumalpet", "follow_up", "manager", 1),
    ("Coimbatore Farm Supplies", "Raja", "Annur", "lost", "manager", 1),
    ("Vetri Pump Service Centre", "Vetri", "Peelamedu", "won", "manager", 2),
    ("Malar Irrigation Systems", "Malarvizhi", "Karamadai", "enquiry", "admin", 1),
    ("Thamarai Motors", "Gopal", "Sulur", "lead", "manager", 2),
]

EMPLOYEES = [  # code, name, role title, department, shift, branch
    ("KP-101", "Murugan S", "Store-keeper", "Stores", "A", 1),
    ("KP-102", "Karthik R", "Store assistant", "Stores", "A", 1),
    ("KP-103", "Divya M", "Dispatch clerk", "Dispatch", "A", 1),
    ("KP-104", "Senthil K", "Driver", "Logistics", "A", 1),
    ("KP-105", "Lakshmi P", "Accounts", "Office", "A", 1),
    ("KP-106", "Rajesh V", "Sales executive", "Sales", "A", 1),
    ("KP-107", "Bala N", "Store assistant", "Stores", "B", 1),
    ("KP-108", "Kavya T", "Dispatch clerk", "Dispatch", "B", 1),
    ("KP-109", "Sathish G", "Loader", "Logistics", "B", 1),
    ("KP-110", "Anitha J", "Billing", "Office", "B", 1),
    ("KP-201", "Vijay A", "Counter sales", "Counter", "A", 2),
    ("KP-202", "Meena L", "Counter sales", "Counter", "A", 2),
    ("KP-203", "Prakash D", "Counter sales", "Counter", "B", 2),
    ("KP-204", "Revathi S", "Billing", "Counter", "B", 2),
]

HIST_SO = [  # branch, sku, qty, customer, days ago, hour, minute
    (1, "BRG-6203", 30, "Selvam Motor Rewinding Works", 5, 11, 20),
    (1, "CAP-36", 50, "Nila Pumps & Motors", 3, 10, 40),
    (1, "CW-22", 15, "Selvam Motor Rewinding Works", 8, 15, 10),
    (1, "CBL-4C", 300, "Green Field Borewells", 6, 12, 30),
    (1, "SEL-12", 25, "Arun Agro Services", 10, 16, 15),
    (1, "IMP-1HP", 10, "Malar Irrigation Systems", 4, 14, 45),
    (2, "BRG-6203", 12, "Vetri Pump Service Centre", 7, 11, 10),
]


def rstep(v, step):
    r = round(round(v / step) * step, 3)
    return int(r) if step >= 1 else r


def seed(store, now=None):
    rng = random.Random(1812)
    now = now or _now()
    today = now.date()
    start_day = today - timedelta(days=DAYS)
    start_dt = at_hour(start_day, 0)
    store.wipe()
    forecast.clear_cache()

    # --- business, branches, users ---
    biz = store.ex("INSERT INTO business(name, industry, location, modules, sample_mode, simulate, api_key, created_at)"
                   " VALUES(?,?,?,?,1,0,?,?)",
                   ("Velan Pump Spares", "Industrial distribution: pump & motor spares", "Coimbatore, Tamil Nadu",
                    json.dumps(["inventory", "customers", "employees", "supply_chain"]),
                    "kaalam_" + secrets.token_hex(12), ts(start_dt - timedelta(days=200))))
    br = {1: store.ex("INSERT INTO branches(business_id, name, location) VALUES(?,?,?)",
                      (biz, "Ganapathy Warehouse", "Ganapathy, Coimbatore")),
          2: store.ex("INSERT INTO branches(business_id, name, location) VALUES(?,?,?)",
                      (biz, "Peelamedu Counter", "Peelamedu, Coimbatore"))}
    users = {}
    for un, pin, name, role, b in USERS:
        uid = store.ex("INSERT INTO users(business_id, username, display_name, role, branch_id, pin_hash)"
                       " VALUES(?,?,?,?,?,?)", (biz, un, name, role, br[b] if b else None, hash_pin(pin)))
        users[un] = {"id": uid, "display_name": name}
    staff_of = {1: users["staff"], 2: users["counter"]}
    mgr = users["manager"]

    sup_ids = []
    for i, (name, contact, city, cat) in enumerate(SUPPLIERS):
        sup_ids.append(store.ex("INSERT INTO suppliers(business_id, name, contact_person, phone, city, category, token)"
                                " VALUES(?,?,?,?,?,?,?)",
                                (biz, name, contact, "+91 90000 1%04d" % (i + 1), city, cat, secrets.token_urlsafe(9))))

    cust = {}
    for i, (name, contact, city, status, owner, b) in enumerate(CUSTOMERS):
        created = ts(start_dt - timedelta(days=20 + i * 3))
        cust[name] = store.ex(
            "INSERT INTO customers(business_id, branch_id, name, contact_person, phone, email, city, status,"
            " owner_user_id, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (biz, br[b], name, contact, "+91 90000 2%04d" % (i + 1),
             name.lower().split()[0] + "@example.com", city, status, users[owner]["id"], created, created))

    emp = {}
    for code, name, title, dept, shift, b in EMPLOYEES:
        emp[code] = {"id": store.ex(
            "INSERT INTO employees(business_id, branch_id, emp_code, name, role_title, department, shift, created_at)"
            " VALUES(?,?,?,?,?,?,?,?)", (biz, br[b], code, name, title, dept, shift, ts(start_dt - timedelta(days=90)))),
            "name": name, "shift": shift, "branch": b, "code": code}

    cal = {(today - timedelta(days=9)).isoformat(): 0.5}
    store.ex("INSERT INTO calendar_events(business_id, date, name, multiplier, created_by, created_at) VALUES(?,?,?,?,?,?)",
             (biz, (today - timedelta(days=9)).isoformat(), "Local holiday", 0.5, mgr["id"],
              ts(start_dt)))
    store.ex("INSERT INTO calendar_events(business_id, date, name, multiplier, created_by, created_at) VALUES(?,?,?,?,?,?)",
             (biz, (today + timedelta(days=2)).isoformat(), "Agri season pre-orders", 1.3, mgr["id"],
              ts(now - timedelta(days=3))))

    # --- fixed events per product: historical sales dispatches and count-check adjustments ---
    fixed = {}
    so_specs = []
    for b, sku, q, cname, d_ago, hh, mm in HIST_SO:
        t = at_hour(today - timedelta(days=d_ago), hh, mm)
        key = ("so", len(so_specs))
        so_specs.append({"key": key, "branch": b, "sku": sku, "qty": q, "customer": cname, "dispatch": t,
                         "open": False})
        fixed.setdefault((b, sku), []).append({"t": t, "kind": "out", "qty": q, "delta": -q,
                                               "reason": "Dispatched against sales order", "source": "auto", "ref": key})
    vetri_dispatch = (now - timedelta(hours=2)).replace(second=0)
    key = ("so", len(so_specs))
    so_specs.append({"key": key, "branch": 2, "sku": "CAP-36", "qty": 20, "customer": "Vetri Pump Service Centre",
                     "dispatch": vetri_dispatch, "open": True})
    fixed.setdefault((2, "CAP-36"), []).append({"t": vetri_dispatch, "kind": "out", "qty": 20, "delta": -20,
                                                "reason": "Dispatched against sales order", "source": "auto", "ref": key})

    spec_by = {(p[0], p[1]): p for p in PRODUCTS}
    count_plan = []  # (time, branch, sku, delta, shift, date)
    for i in range(DAYS + 1):
        d = start_day + timedelta(days=i)
        for sh, (s0, s1) in SHIFTS.items():
            t_count = at_hour(d, s1) - timedelta(minutes=15)
            if t_count + timedelta(minutes=10) > now:
                continue
            for b in (1, 2):
                skus = [p[1] for p in PRODUCTS if p[0] == b]
                for sku in rng.sample(skus, 3):
                    step = spec_by[(b, sku)][11]
                    delta = -step * rng.choice([1, 2]) if rng.random() < 0.1 else 0
                    count_plan.append((t_count, b, sku, delta, sh, d))
                    if delta:
                        fixed.setdefault((b, sku), []).append(
                            {"t": t_count, "kind": "adjust", "qty": abs(delta), "delta": delta,
                             "reason": "Shift count check: physical count lower", "source": "count", "ref": None})

    # --- the demo story, sized to the time of day ---
    # A dealer order for 6203 bearings is due later today. Stock is enough right now, with a small
    # margin; one more bulk stock-out of 20 (the live demo tap) puts the order at risk.
    close = at_hour(today, 21, 30)
    cand = now + timedelta(hours=4)
    cand = cand.replace(minute=(cand.minute // 15) * 15, second=0)
    if now < at_hour(today, WORK_START):
        nila_due = at_hour(today, 10)
    elif cand <= close:
        nila_due = cand
    elif now + timedelta(minutes=90) <= close:
        nila_due = close
    else:
        nila_due = at_hour(today + timedelta(days=1), 8)  # stays inside the 12-hour forecast window
    use = _est_use(70, now, nila_due, cal)
    nila_qty, story_target = 40, 40 + use + 12
    if story_target < 66:
        story_target, nila_qty = 66, max(20, int(round(66 - use - 12)))
    elif story_target > 80:
        story_target, nila_qty = 80, max(20, int(round(80 - use - 12)))
    story = dict(STORY_QTY)
    story[(1, "BRG-6203")] = int(round(story_target))

    # --- generate stock history backwards from today's numbers ---
    prod_ids, prod_events, prod_open = {}, {}, {}
    for spec in PRODUCTS:
        b, sku, name, cat, unit, reorder, mx, daily, cost, gst, rack, step = spec
        target = story.get((b, sku), rstep(rng.uniform(reorder * 1.45, mx * 0.75), step))
        evs, opening = _gen_product(rng, spec, target, fixed.get((b, sku), []), QUIET_MIN.get((b, sku), 0),
                                    now, start_dt, cal)
        pid = store.ex(
            "INSERT INTO products(business_id, branch_id, sku, name, category, unit, quantity, reorder_level, unit_cost,"
            " gst_rate, rack, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (biz, br[b], sku, name, cat, unit, target, reorder, cost, gst, rack, ts(start_dt - timedelta(days=60)),
             ts(evs[-1]["t"]) if evs else ts(now)))
        prod_ids[(b, sku)] = pid
        prod_events[(b, sku)] = evs
        prod_open[(b, sku)] = opening

    # --- purchase orders behind every delivery, low-stock alert history ---
    orders = []
    alerts_rows = []
    for (b, sku), evs in prod_events.items():
        spec = spec_by[(b, sku)]
        reorder, unit, cat, name = spec[5], spec[4], spec[3], spec[2]
        bal_prev = prod_open[(b, sku)]
        last_cross, open_alert = None, None
        for ev in evs:
            if bal_prev > reorder >= ev["bal"]:
                last_cross = ev["t"]
                open_alert = {"type": "low_stock", "rtype": "product", "key": (b, sku), "branch": b,
                              "priority": "medium", "title": "Low stock: %s" % name,
                              "detail": "Fell to %s (reorder level %s)." % (qty(ev["bal"], unit), qty(reorder, unit)),
                              "created": ev["t"], "resolved": None}
                alerts_rows.append(open_alert)
            if open_alert and ev["bal"] > reorder:
                open_alert["resolved"] = ev["t"]
                open_alert["note"] = "Stock back above reorder level"
                open_alert = None
            if ev["kind"] == "in" and ev["ref"] == "po":
                deliv = ev["t"]
                if last_cross and last_cross < deliv - timedelta(hours=6):
                    created = last_cross + timedelta(minutes=rng.randint(10, 60))
                else:
                    created = deliv - timedelta(hours=rng.randint(26, 52))
                if rng.random() < 0.7:
                    expected = deliv + timedelta(hours=rng.randint(0, 6), minutes=rng.choice([0, 30]))
                else:
                    expected = deliv - timedelta(hours=rng.randint(3, 18))
                    if expected < created + timedelta(hours=4):
                        expected = deliv + timedelta(hours=1)
                po = {"type": "purchase", "branch": b, "sku": sku, "qty": ev["qty"], "supplier": CAT_SUP[cat],
                      "created": created, "expected": expected.replace(second=0), "delivered": deliv, "status": "Delivered"}
                span = deliv - created
                po["history"] = [("Placed", created, mgr, None), ("Processing", created + span * 0.12, None, "sup"),
                                 ("Dispatched", created + span * 0.5, None, "sup"),
                                 ("In Transit", created + span * 0.78, None, "sup"),
                                 ("Delivered", deliv, staff_of[b], "Goods received at store")]
                ev["po"] = po
                orders.append(po)
                if expected < deliv:
                    alerts_rows.append({"type": "delayed_order", "rtype": "order", "po": po, "branch": b,
                                        "priority": "high", "title": "Purchase order for %s was late" % name,
                                        "detail": "Expected %s." % expected.strftime("%d %b %H:%M"),
                                        "created": expected, "resolved": deliv, "note": "Order delivered"})
            bal_prev = ev["bal"]

    # --- historical and open sales orders ---
    for s in so_specs:
        d = s["dispatch"]
        created = d - timedelta(hours=rng.randint(20, 60)) if not s["open"] else now - timedelta(days=1)
        expected = d + timedelta(hours=rng.randint(4, 24)) if not s["open"] else (now + timedelta(hours=1)).replace(second=0)
        delivered = d + timedelta(hours=rng.randint(4, 20))
        so = {"type": "sales", "branch": s["branch"], "sku": s["sku"], "qty": s["qty"], "customer": s["customer"],
              "created": created, "expected": expected, "stock_posted": 1, "key": s["key"]}
        hist = [("Placed", created, mgr, None), ("Processing", created + (d - created) / 2, mgr, None),
                ("Dispatched", d, staff_of[s["branch"]], "Packed and dispatched"),
                ("In Transit", d + timedelta(minutes=15 if s["open"] else 40), staff_of[s["branch"]], None)]
        if not s["open"] and delivered < now:
            hist.append(("Delivered", delivered, staff_of[s["branch"]], "Delivered to customer"))
            so["status"], so["delivered"] = "Delivered", delivered
        else:
            so["status"], so["delivered"] = "In Transit", None
        so["history"] = hist
        s["order"] = so
        orders.append(so)

    # --- today's open orders (the demo story) ---
    def at(h_off, rnd=True):
        t = now + timedelta(hours=h_off)
        return t.replace(minute=(t.minute // 15) * 15, second=0) if rnd else t.replace(second=0)

    tomorrow11 = at_hour(today + timedelta(days=1), 11)
    open_specs = [
        {"type": "purchase", "branch": 1, "sku": "BRG-6203", "qty": 200, "supplier": 0,
         "created": now - timedelta(hours=20), "expected": now - timedelta(hours=2, minutes=40), "status": "In Transit",
         "history": [("Placed", now - timedelta(hours=20), mgr, "Restock before the Nila Pumps order"),
                     ("Processing", now - timedelta(hours=18), None, "sup"),
                     ("Dispatched", now - timedelta(hours=6), None, "sup"),
                     ("In Transit", now - timedelta(hours=4), None, "Vehicle left godown")]},
        {"type": "purchase", "branch": 1, "sku": "CW-22", "qty": 60, "supplier": 2,
         "created": now - timedelta(hours=30), "expected": tomorrow11, "status": "Dispatched",
         "history": [("Placed", now - timedelta(hours=30), mgr, None),
                     ("Processing", now - timedelta(hours=26), None, "sup"),
                     ("Dispatched", now - timedelta(hours=3), None, "sup")]},
        {"type": "purchase", "branch": 1, "sku": "SEL-16", "qty": 80, "supplier": 1,
         "created": now - timedelta(hours=8), "expected": at_hour(today + timedelta(days=2), 12), "status": "Processing",
         "history": [("Placed", now - timedelta(hours=8), mgr, None), ("Processing", now - timedelta(hours=5), None, "sup")]},
        {"type": "purchase", "branch": 1, "sku": "IMP-1HP", "qty": 40, "supplier": 4,
         "created": now - timedelta(hours=2), "expected": at_hour(today + timedelta(days=4), 12), "status": "Placed",
         "history": [("Placed", now - timedelta(hours=2), mgr, None)]},
        {"type": "sales", "branch": 1, "sku": "BRG-6203", "qty": nila_qty, "customer": "Nila Pumps & Motors",
         "created": now - timedelta(hours=26), "expected": nila_due, "status": "Processing", "stock_posted": 0,
         "history": [("Placed", now - timedelta(hours=26), mgr, "Confirmed on visit"),
                     ("Processing", now - timedelta(hours=3), users["staff"], "Picking list printed")]},
        {"type": "sales", "branch": 1, "sku": "CBL-4C", "qty": 120, "customer": "Green Field Borewells",
         "created": now - timedelta(hours=5), "expected": at_hour(today + timedelta(days=1), 12), "status": "Placed",
         "stock_posted": 0, "history": [("Placed", now - timedelta(hours=5), mgr, None)]},
    ]
    for o in open_specs:
        o["delivered"] = None
        orders.append(o)

    # number and insert orders
    orders.sort(key=lambda o: o["created"])
    nums = {"purchase": 2001, "sales": 1001}
    sup_names = [s[0] for s in SUPPLIERS]
    for o in orders:
        prefix = "PO-" if o["type"] == "purchase" else "SO-"
        o["no"] = prefix + str(nums[o["type"]])
        nums[o["type"]] += 1
        pid = prod_ids[(o["branch"], o["sku"])]
        last_t = max(h[1] for h in o["history"])
        oid = store.ex(
            "INSERT INTO orders(business_id, branch_id, order_no, type, supplier_id, customer_id, product_id, quantity,"
            " status, expected_delivery, owner_user_id, created_at, updated_at, delivered_at, stock_posted)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (biz, br[o["branch"]], o["no"], o["type"],
             sup_ids[o["supplier"]] if o["type"] == "purchase" else None,
             cust[o["customer"]] if o["type"] == "sales" else None,
             pid, o["qty"], o["status"], ts(o["expected"]), mgr["id"], ts(o["created"]), ts(last_t),
             ts(o["delivered"]) if o.get("delivered") else None,
             1 if o["status"] == "Delivered" or o.get("stock_posted") else 0))
        o["id"] = oid
        for st, t, u, note in o["history"]:
            label = (sup_names[o["supplier"]] + " (supplier link)") if note == "sup" else (u["display_name"] if u else "System")
            store.ex("INSERT INTO order_status_history(order_id, status, note, expected_delivery, updated_by_user_id,"
                     " updated_by_label, timestamp) VALUES(?,?,?,?,?,?,?)",
                     (oid, st, None if note == "sup" else note, ts(o["expected"]), u["id"] if u else None, label,
                      ts(t.replace(microsecond=0))))
            store.log("order_status", "order", oid, "%s moved to %s" % (o["no"], st), user=u, branch_id=br[o["branch"]],
                      when=ts(t.replace(microsecond=0)), actor_label=label)

    so_by_key = {s["key"]: s["order"] for s in so_specs}

    # --- insert stock transactions + activity ---
    txn_rows, act_rows = [], []
    for (b, sku), evs in prod_events.items():
        pid = prod_ids[(b, sku)]
        unit, name = spec_by[(b, sku)][4], spec_by[(b, sku)][2]
        for ev in evs:
            ref_type, ref_id, reason = None, None, ev["reason"]
            user = staff_of[b]
            if ev["kind"] == "in" and ev.get("po"):
                ref_type, ref_id = "order", ev["po"]["id"]
                reason = "Goods received against " + ev["po"]["no"]
            elif isinstance(ev["ref"], tuple):
                so = so_by_key[ev["ref"]]
                ref_type, ref_id = "order", so["id"]
                reason = "Dispatched against " + so["no"]
            typ = ev["kind"]
            txn_rows.append((pid, typ, ev["qty"], ev["delta"], ev["bal"], reason, ref_type, ref_id,
                             ev["source"], user["id"], ts(ev["t"])))
            verb = {"in": "Stock in", "out": "Stock out", "adjust": "Adjustment"}[typ]
            act_rows.append((biz, br[b], user["id"], user["display_name"], "stock_" + typ, "product", pid,
                             "%s: %s %s" % (verb, qty(ev["qty"], unit), name), ts(ev["t"])))
    store.many("INSERT INTO inventory_transactions(product_id, type, quantity, delta, balance_after, reason, ref_type,"
               " ref_id, source, user_id, timestamp) VALUES(?,?,?,?,?,?,?,?,?,?,?)", txn_rows)

    # --- count checks and shift closures ---
    closed = set()
    for t_count, b, sku, delta, sh, d in count_plan:
        evs = prod_events[(b, sku)]
        times = [e["t"] for e in evs]
        i = bisect.bisect_right(times, t_count)
        if delta:  # the adjustment event sits at t_count; system qty before it
            adj = [e for e in evs if e["t"] == t_count and e["kind"] == "adjust"]
            system = adj[0]["bal"] - adj[0]["delta"] if adj else (evs[i - 1]["bal"] if i else prod_open[(b, sku)])
        else:
            system = evs[i - 1]["bal"] if i else prod_open[(b, sku)]
        u = staff_of[b]
        store.ex("INSERT INTO count_checks(branch_id, product_id, date, shift, expected_qty, counted_qty, user_id, timestamp)"
                 " VALUES(?,?,?,?,?,?,?,?)", (br[b], prod_ids[(b, sku)], d.isoformat(), sh, system, system + delta,
                                              u["id"], ts(t_count)))
        act_rows.append((biz, br[b], u["id"], u["display_name"], "count_check", "product", prod_ids[(b, sku)],
                         "Count check %s: %s (%s)" % (sku, "matched" if not delta else "short by " + qty(-delta),
                                                      "shift " + sh), ts(t_count)))
        if (b, d, sh) not in closed:
            closed.add((b, d, sh))
            t_close = at_hour(d, SHIFTS[sh][1]) - timedelta(minutes=5)
            store.ex("INSERT INTO shift_closures(branch_id, date, shift, closed_by, timestamp) VALUES(?,?,?,?,?)",
                     (br[b], d.isoformat(), sh, u["id"], ts(t_close)))
            act_rows.append((biz, br[b], u["id"], u["display_name"], "shift_closed", "shift", None,
                             "Shift %s closed after count check" % sh, ts(t_close)))

    # --- attendance ---
    att_rows = []
    for i in range(DAYS + 1):
        d = start_day + timedelta(days=i)
        for code, e in emp.items():
            s0, s1 = SHIFTS[e["shift"]]
            start, end = at_hour(d, s0), at_hour(d, s1)
            if d == today:
                if now < start or code == "KP-101":
                    continue  # Murugan (store-keeper) has not checked in today
                ci = start + timedelta(minutes=24) if code == "KP-104" else start + timedelta(minutes=rng.randint(-12, 6))
                if ci > now:
                    continue
                co = end + timedelta(minutes=rng.randint(-5, 8)) if now >= end + timedelta(minutes=10) else None
                status = "late" if ci > start + timedelta(minutes=15) else "present"
                att_rows.append((e, d, ci, co, status, ci))
                continue
            r = rng.random()
            if code == "KP-108" and d == today - timedelta(days=1):
                r = 0.5
            if r < 0.05:
                att_rows.append((e, d, None, None, "absent", start + timedelta(minutes=60)))
                alerts_rows.append({"type": "missing_attendance", "rtype": "employee", "emp": e["id"], "branch": e["branch"],
                                    "priority": "medium", "title": "Attendance missing: %s" % e["name"],
                                    "detail": "No check-in for shift %s." % e["shift"],
                                    "created": start + timedelta(minutes=30), "resolved": start + timedelta(minutes=60),
                                    "note": "Marked absent by manager"})
            elif r < 0.08:
                att_rows.append((e, d, None, None, "leave", at_hour(d - timedelta(days=1), 17)))
            else:
                late = rng.random() < 0.05
                ci = start + timedelta(minutes=rng.randint(16, 40) if late else rng.randint(-14, 9))
                co = end + timedelta(minutes=rng.randint(-8, 12))
                if code == "KP-108" and d == today - timedelta(days=1):
                    co = at_hour(d, 22, 5)
                att_rows.append((e, d, ci, co, "late" if late else "present", ci))
    kavya_att = None
    for e, d, ci, co, status, marked in att_rows:
        aid = store.ex("INSERT INTO attendance(employee_id, date, check_in, check_out, status, source, marked_at)"
                       " VALUES(?,?,?,?,?,?,?)", (e["id"], d.isoformat(), ts(ci) if ci else None, ts(co) if co else None,
                                                  status, "kiosk" if ci else "manager", ts(marked)))
        bid = br[e["branch"]]
        if ci:
            act_rows.append((biz, bid, None, e["name"], "check_in", "employee", e["id"],
                             "%s checked in%s" % (e["name"], " (late)" if status == "late" else ""), ts(ci)))
        if co:
            act_rows.append((biz, bid, None, e["name"], "check_out", "employee", e["id"], "%s checked out" % e["name"], ts(co)))
        if status in ("absent", "leave"):
            act_rows.append((biz, bid, mgr["id"], mgr["display_name"], "attendance_marked", "employee", e["id"],
                             "%s marked %s" % (e["name"], status), ts(marked)))
        if e["code"] == "KP-108" and d == today - timedelta(days=1):
            kavya_att = (aid, e, d)
    if kavya_att:
        aid, e, d = kavya_att
        t_fix = at_hour(d, 22, 30)
        store.ex("INSERT INTO attendance_audit(attendance_id, employee_id, date, changed_by, old_value, new_value, reason,"
                 " timestamp) VALUES(?,?,?,?,?,?,?,?)",
                 (aid, e["id"], d.isoformat(), mgr["id"], json.dumps({"check_out": ts(at_hour(d, 21, 40))}),
                  json.dumps({"check_out": ts(at_hour(d, 22, 5))}),
                  "Gate scan was missed; confirmed with dispatch log.", ts(t_fix)))
        act_rows.append((biz, br[e["branch"]], mgr["id"], mgr["display_name"], "attendance_corrected", "employee", e["id"],
                         "Attendance corrected for %s (check-out 9:40 PM to 10:05 PM)" % e["name"], ts(t_fix)))

    # --- customer interactions ---
    def day(off, h, m=0):
        return at_hour(today + timedelta(days=off), h, m)

    soon = (now + timedelta(hours=3)).replace(minute=0, second=0)
    inter = [  # customer, created, kind, note, follow-up, status, completed, by
        ("Nila Pumps & Motors", day(-12, 11), "call", "Asked for the bearing and seal price list. Sent on WhatsApp.",
         day(-10, 11), "done", day(-10, 12), "manager"),
        ("Nila Pumps & Motors", day(-2, 16), "visit",
         "Confirmed order: %d x 6203 bearings. Wants delivery %s." % (nila_qty, nila_due.strftime("%d %b, %I:%M %p")),
         None, "none", None, "manager"),
        ("Arun Agro Services", day(-6, 12), "call", "Needs about 20 mechanical seals a month. Asked for 30-day credit.",
         day(-1, 11), "open", None, "manager"),
        ("Selvam Motor Rewinding Works", day(-8, 15), "visit", "Regular buyer of 22 and 24 SWG wire.", None, "none", None,
         "admin"),
        ("Selvam Motor Rewinding Works", day(-1, 17), "call", "Asked about the 24 SWG rate change.", day(2, 11), "open",
         None, "admin"),
        ("Green Field Borewells", day(-1, 10), "call", "Enquiry for 120 m of 4-core cable. Sent quote.", soon, "open",
         None, "manager"),
        ("Deepam Engineering", day(-9, 13), "email", "Met at trade fair. Interested in capacitors for new pump line.",
         day(-2, 16), "open", None, "admin"),
        ("Sri Kumaran Electricals", day(-3, 11), "call", "Comparing our price with another distributor.", day(1, 10),
         "open", None, "manager"),
        ("Coimbatore Farm Supplies", day(-14, 12), "visit", "Quoted for 1 HP impellers.", day(-11, 12), "done",
         day(-11, 12, 30), "manager"),
        ("Coimbatore Farm Supplies", day(-10, 15), "call", "Chose a local supplier on price. Marked lost.", None, "none",
         None, "manager"),
        ("Vetri Pump Service Centre", day(-1, 10), "call", "Order for 20 run capacitors (36 uF).", None, "none", None,
         "manager"),
        ("Malar Irrigation Systems", day(-5, 11), "visit", "Needs shaft and impeller sets for 1 HP pumps.", day(-4, 12),
         "done", day(-3, 15), "admin"),
        ("Thamarai Motors", day(-2, 12), "walk-in", "Walk-in enquiry for bearings.", day(3, 12), "open", None, "manager"),
    ]
    for cname, created, kind, note, fu, status, done, by in inter:
        if created > now:
            created = now - timedelta(minutes=30)
        iid = store.ex("INSERT INTO interactions(customer_id, user_id, kind, note, follow_up_date, status, created_at,"
                       " completed_at) VALUES(?,?,?,?,?,?,?,?)",
                       (cust[cname], users[by]["id"], kind, note, ts(fu) if fu else None, status, ts(created),
                        ts(done) if done else None))
        act_rows.append((biz, None, users[by]["id"], users[by]["display_name"], "note_added", "customer", cust[cname],
                         "Note for %s: %s" % (cname, note[:60]), ts(created)))
        if status == "done" and fu and done and done > fu:
            alerts_rows.append({"type": "overdue_followup", "rtype": "interaction", "iid": iid, "branch": 1,
                                "priority": "medium", "title": "Follow-up overdue: %s" % cname, "detail": note,
                                "created": fu, "resolved": done, "note": "Follow-up done"})

    # --- historical alerts ---
    for a in alerts_rows:
        if a["type"] == "low_stock":
            rid = prod_ids[a["key"]]
            title = a["title"] + " (%s)" % ("Ganapathy Warehouse" if a["branch"] == 1 else "Peelamedu Counter")
        elif a["type"] == "delayed_order":
            rid, title = a["po"]["id"], "Purchase order %s was late" % a["po"]["no"]
        elif a["type"] == "missing_attendance":
            rid, title = a["emp"], a["title"]
        else:
            rid, title = a["iid"], a["title"]
        created, resolved = a["created"], a["resolved"]
        ack = created + timedelta(minutes=rng.randint(5, 30))
        acked = resolved is None or ack < resolved
        aid = store.ex(
            "INSERT INTO alerts(business_id, branch_id, type, record_type, record_id, priority, title, detail, suggestion,"
            " owner_user_id, status, created_at, updated_at, acknowledged_at, acknowledged_by, resolved_at, resolution_note)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (biz, br[a["branch"]], a["type"], a["rtype"], rid, a["priority"], title, a["detail"], None, mgr["id"],
             "resolved" if resolved else ("acknowledged" if acked else "open"), ts(created),
             ts(resolved or created), ts(ack) if acked and ack <= now else None,
             mgr["id"] if acked and ack <= now else None, ts(resolved) if resolved else None, a.get("note")))
        act_rows.append((biz, br[a["branch"]], None, "System", "alert_created", "alert", aid, title, ts(created)))
        if resolved:
            act_rows.append((biz, br[a["branch"]], None, "System", "alert_resolved", "alert", aid, "Closed: " + title,
                             ts(resolved)))

    store.many("INSERT INTO activity_log(business_id, branch_id, user_id, actor_label, action, record_type, record_id,"
               " summary, timestamp) VALUES(?,?,?,?,?,?,?,?,?)", act_rows)
    store.commit()
    forecast.clear_cache()
    alerts.evaluate(store, now)
    store.commit()


def _est_use(daily, t0, t1, cal):
    total, t = 0.0, t0
    while t < t1:
        nxt = min(t1, t.replace(minute=0, second=0) + timedelta(hours=1))
        if WORK_START <= t.hour < WORK_END:
            total += daily * HOUR_W[t.hour] * WD[t.weekday()] * cal.get(t.date().isoformat(), 1.0) * \
                (nxt - t).total_seconds() / 3600.0
        t = nxt
    return total


def _gen_product(rng, spec, target, fixed, quiet_min, now, start_dt, cal):
    b, sku, name, cat, unit, reorder, mx, daily, cost, gst, rack, step = spec
    evs = []
    bal = float(target)
    t = now.replace(minute=0, second=0)
    quiet_from = now - timedelta(minutes=quiet_min) if quiet_min else None
    fixed = sorted(fixed, key=lambda e: e["t"])
    k = 0  # chain order, so events with the same timestamp stay in the right sequence
    while t >= start_dt:
        s, e = t, min(t + timedelta(hours=1), now)
        slot = [dict(f) for f in fixed if s <= f["t"] < e]
        working = WORK_START <= t.hour < WORK_END
        if working and e > s and not (quiet_from and e > quiet_from):
            frac = (e - s).total_seconds() / 3600.0
            exp = daily * HOUR_W[t.hour] * WD[t.weekday()] * cal.get(t.date().isoformat(), 1.0) * frac
            units = exp * rng.uniform(0.55, 1.45) / step
            n = int(units) + (1 if rng.random() < units - int(units) else 0)
            if n > 0:
                parts = min(n, 1 if n <= 2 else rng.choice([1, 2, 2, 3]))
                cuts = sorted(rng.sample(range(1, n), parts - 1)) if parts > 1 else []
                sizes = [y - x for x, y in zip([0] + cuts, cuts + [n])]
                span = (e - s).total_seconds()
                lo = 360 if span > 600 else 0
                for sz in sizes:
                    tt = (s + timedelta(seconds=rng.uniform(lo, max(lo + 1, span - 30)))).replace(microsecond=0)
                    if tt >= now:
                        tt = now - timedelta(seconds=rng.randint(30, 240))
                    q = rstep(sz * step, step)
                    slot.append({"t": tt, "kind": "out", "qty": q, "delta": -q,
                                 "reason": rng.choice(OUT_REASONS), "source": "web", "ref": None})
        slot.sort(key=lambda x: x["t"], reverse=True)
        for ev in slot:
            ev["bal"] = rstep(bal, step) if step >= 1 else round(bal, 3)
            bal -= ev["delta"]
            k += 1
            ev["seq"] = -k
        if bal > mx and working:
            before = rstep(rng.uniform(reorder * 0.55, reorder * 0.95), step)
            q = rstep(bal - before, step)
            if q > 0:
                k += 1
                slot.append({"t": s + timedelta(minutes=rng.randint(1, 5)), "kind": "in", "qty": q, "delta": q,
                             "reason": "Goods received", "source": "auto", "ref": "po",
                             "bal": rstep(bal, step) if step >= 1 else round(bal, 3), "seq": -k})
                bal -= q
        evs.extend(slot)
        t -= timedelta(hours=1)
    evs.sort(key=lambda x: (x["t"], x["seq"]))
    return evs, round(bal, 3)
