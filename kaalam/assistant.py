"""Assistant: answers questions about the business and prepares changes, by voice or typing.

Two engines:
- Built-in: understands common commands in plain English. No internet needed. Tried first.
- Claude: for any other question, used only when the `anthropic` package is installed and a
  credential is set (`ant auth login` or ANTHROPIC_API_KEY). Otherwise the built-in engine answers.

The assistant never changes data itself. It returns proposed changes; the app shows each one with
Confirm / Cancel and, on Confirm, calls the normal API with the user's own sign-in, so the same role
checks apply as when clicking buttons.
"""
import json
import re
from datetime import timedelta

from . import snapshot
from .util import now, ts, parse, qty, when

MODEL = "claude-opus-5-5"
PROTO = ("This is a prototype. Right now I handle the common commands. Full answers to any question can be switched on by connecting the Claude API.")
STAGES = ["Placed", "Processing", "Dispatched", "In Transit", "Delivered"]
PAGES = {"overview": "overview", "inventory": "inventory", "stock": "inventory", "items": "inventory",
         "customers": "customers", "employees": "employees", "staff": "employees", "attendance": "employees",
         "supply": "supply", "supply chain": "supply", "orders": "supply", "reports": "reports", "settings": "settings"}
UNITS = r"(?:pcs|pieces|piece|nos|numbers|kg|kgs|kilos?|m|metres?|meters?|l|litres?|liters?|box(?:es)?|sets?)"


class Later:
    """Work to run after the database lock is released (the Claude call can take a few seconds)."""
    def __init__(self, fn):
        self.fn = fn

    def run(self):
        return self.fn()


# ---------------------------------------------------------------- matching helpers
def _words(s):
    return re.findall(r"[a-z0-9]+", (s or "").lower())


STOP = {"the", "of", "a", "an", "to", "for", "in", "at", "we", "do", "have", "has", "is", "are", "how", "many", "much",
        "stock", "please", "our", "from", "item", "items", "left", "there", "with", "and", "what", "s", "it"}


def match(rows, text, label=lambda r: r["name"], extra=lambda r: ""):
    """Rows whose name best matches the words in text. Numbers in the text must match."""
    q = [w for w in _words(text) if w not in STOP and not re.fullmatch(UNITS, w)]
    if not q:
        return []
    scored = []
    for r in rows:
        hay = " ".join(_words(label(r) + " " + extra(r)))
        hw = set(hay.split())
        if any(w.isdigit() and not any(w in h for h in hw) for w in q):
            continue
        s = sum(2 if w in hw else (1 if len(w) >= 3 and w in hay else 0) for w in q)
        if s:
            scored.append((s, r))
    if not scored:
        return []
    top = max(s for s, _ in scored)
    return [r for s, r in scored if s == top]


def prefer_branch(rows, user, branch):
    b = branch or (user["branch_id"] if user["role"] == "staff" else None)
    if b:
        mine = [r for r in rows if r.get("branch_id") == b]
        if mine:
            return mine
    return rows


# ---------------------------------------------------------------- actions (run by the app on Confirm)
def act_stock(p, direction, q, reason=None):
    verb = "Take out" if direction == "out" else "Add"
    return {"label": "%s %s %s (%s)" % (verb, qty(q, p["unit"]), p["name"], p["branch"]),
            "method": "POST", "path": "/api/stock",
            "body": {"product_id": p["id"], "type": direction, "quantity": q,
                     "reason": reason or ("Issued (assistant)" if direction == "out" else "Received (assistant)")},
            "done": "%s: now %%s." % p["name"]}


def act_order(o, stage, note=None):
    return {"label": "Move %s to %s" % (o["order_no"], stage), "method": "POST",
            "path": "/api/orders/%d/status" % o["id"], "body": {"status": stage, "note": note or "Updated by voice"},
            "done": "%s is now %s." % (o["order_no"], stage)}


def act_attendance(e, action):
    word = "Check in" if action == "check_in" else "Check out"
    return {"label": "%s %s" % (word, e["name"]), "method": "POST",
            "path": "/api/attendance/%s" % ("checkin" if action == "check_in" else "checkout"),
            "body": {"employee_id": e["id"]}, "done": "%s: %s done." % (e["name"], word.lower())}


def act_note(c, note, follow_up=None):
    b = {"kind": "call", "note": note}
    if follow_up:
        b["follow_up_date"] = follow_up
    return {"label": "Add note for %s: \"%s\"" % (c["name"], note[:80]), "method": "POST",
            "path": "/api/customers/%d/interactions" % c["id"], "body": b, "done": "Note saved for %s." % c["name"]}


# ---------------------------------------------------------------- data
def load(app, user, branch):
    st, t = app.store, now()
    snap = snapshot.build(st, t, t, branch, can_cost=user["role"] != "staff")
    emps = st.q("SELECT * FROM employees WHERE active=1")
    if branch:
        emps = [e for e in emps if e["branch_id"] == branch]
    custs = st.q("SELECT * FROM customers")
    orders = st.q("SELECT o.*, p.name AS product, p.unit FROM orders o JOIN products p ON p.id=o.product_id")
    return {"t": t, "snap": snap, "emps": emps, "custs": custs, "orders": orders, "biz": st.business()}


def say_list(items, n=3):
    items = list(items)
    if not items:
        return ""
    head = items[:n]
    more = len(items) - len(head)
    return "; ".join(head) + (". And %d more." % more if more > 0 else ".")


# ---------------------------------------------------------------- built-in engine
def builtin(text, user, branch, d):
    s = text.strip().lower().rstrip("?.! ")
    s = re.sub(r"^(hey|hi|ok|okay|please|kaalam|can you|could you)[, ]+", "", s)
    snap, t = d["snap"], d["t"]
    prods = snap["products"]

    if re.fullmatch(r"(help|what can you do|how do i use (this|you)|commands)", s):
        return {"reply": "You can ask me things like: what needs attention, how many Ball Bearing 6203 do we have, "
                         "who is not checked in, any late orders, who should I call. Or tell me to make a change: "
                         "take out 5 Ball Bearing 6203, mark PO-2066 delivered, check in Murugan, "
                         "add note for Deepam Engineering: called, will order Monday. I always ask before changing anything."}

    m = re.match(r"^(?:open|go to|show(?: me)?|take me to)\s+(?:the\s+)?(.+?)(?:\s+page)?$", s)
    if m and m.group(1) in PAGES:
        pg = PAGES[m.group(1)]
        return {"reply": "Opening %s." % pg.replace("supply", "supply chain"), "go": "#/" + pg}

    # stock out / in
    m = re.match(r"^(?:take out|took out|remove|removed|issue|issued|sold|sell|used|use|stock out|out|minus|reduce)\s+"
                 r"(\d+(?:\.\d+)?)\s*" + UNITS + r"?\s*(?:of\s+)?(.+)$", s)
    direction = "out"
    if not m:
        m = re.match(r"^(?:add|added|received|receive|got|stock in|put in|in|plus)\s+(\d+(?:\.\d+)?)\s*" + UNITS +
                     r"?\s*(?:of\s+)?(.+?)(?:\s+(?:to|into)\s+stock)?$", s)
        direction = "in"
    if m:
        q = float(m.group(1))
        hits = prefer_branch(match(prods, m.group(2), extra=lambda r: r["sku"]), user, branch)
        if not hits:
            return {"reply": "I couldn't find an item called \"%s\". Try the name on the label." % m.group(2)}
        acts = [act_stock(p, direction, q) for p in hits[:3]]
        if direction == "out":
            for p, a in zip(hits, acts):
                if q > p["qty"]:
                    a["warn"] = "Only %s in stock." % qty(p["qty"], p["unit"])
        msg = "Please confirm." if len(acts) == 1 else "I found it in more than one place. Pick one."
        return {"reply": msg, "actions": acts}

    # order stage
    m = re.search(r"\b(po|so)[\s-]?(\d{3,5})\b", s)
    stage = next((st for st in STAGES if st.lower() in s), None)
    if m:
        no = "%s-%s" % (m.group(1).upper(), m.group(2))
        o = next((x for x in d["orders"] if x["order_no"] == no), None)
        if not o:
            return {"reply": "I couldn't find order %s." % no}
        if stage and re.search(r"\b(mark|move|set|update|change|is|now|has been|got)\b|" + stage.lower() + r"$", s):
            if o["status"] == "Delivered":
                return {"reply": "%s was already delivered." % no}
            return {"reply": "Please confirm.", "actions": [act_order(o, stage)]}
        late = o["status"] != "Delivered" and parse(o["expected_delivery"]) < t
        return {"reply": "%s: %s %s, %s. %s %s." % (
            no, qty(o["quantity"], o["unit"]), o["product"], o["status"],
            "It was due" if late else ("Delivered, expected" if o["status"] == "Delivered" else "Due"),
            when(parse(o["expected_delivery"]), t)) + (" It is late." if late else ""), "go": "#/supply/%d" % o["id"]}

    # attendance
    m = re.match(r"^(?:mark\s+)?(?:check(?:ed)?[\s-]?(in|out))\s+(.+)$", s) or \
        re.match(r"^(.+?)\s+(?:has\s+)?(?:checked|check)[\s-]?(in|out)$", s)
    if m and re.match(r"^(who|whom|is|has|have|did|anyone|any|not|how)\b", s):
        m = None
    if m:
        a, who = (m.group(1), m.group(2)) if m.group(1) in ("in", "out") else (m.group(2), m.group(1))
        hits = match(d["emps"], who)
        if not hits:
            return {"reply": "I couldn't find an employee called \"%s\"." % who}
        return {"reply": "Please confirm.", "actions": [act_attendance(e, "check_" + a) for e in hits[:3]]}

    # customer note
    m = re.match(r"^(?:add\s+)?(?:a\s+)?note\s+(?:for|to|on)\s+(.+?)\s*(?:[:,\-]| saying | that )\s*(.+)$", s)
    if m:
        hits = match(d["custs"], m.group(1))
        if not hits:
            return {"reply": "I couldn't find a customer called \"%s\"." % m.group(1)}
        note = text.strip()[-len(m.group(2)):].strip()
        return {"reply": "Please confirm.", "actions": [act_note(c, note) for c in hits[:2]]}

    # ---- questions
    if re.search(r"\b(how many|how much|stock of|quantity of|do we have|is there|left of|level of)\b", s):
        item = re.sub(r"\b(how many|how much|stock of|quantity of|do we have|is there|left of|level of|in stock|right now|now)\b", " ", s)
        hits = match(prods, item, extra=lambda r: r["sku"])
        if hits:
            parts = []
            for p in hits[:3]:
                bit = "%s at %s: %s" % (p["name"], p["branch"], qty(p["qty"], p["unit"]))
                if p["status"] != "ok":
                    bit += ", running low"
                if p.get("at_risk"):
                    bit += ", order %s may be short" % p["at_risk"][0]["order_no"]
                elif p.get("runout_at"):
                    bit += ", may run out around %s" % when(parse(p["runout_at"]), t)
                parts.append(bit)
            r = {"reply": say_list(parts)}
            if len(hits) == 1:
                r["go"] = "#/item/%d" % hits[0]["id"]
            return r

    if re.search(r"\b(attention|problem|problems|alert|alerts|urgent|wrong|issues?|summary|status|today)\b", s) and \
            not re.search(r"\b(order|deliver|call|follow|absent|staff)\b", s):
        al = snap["alerts"]
        if not al:
            return {"reply": "Nothing needs attention right now. Everything looks fine."}
        return {"reply": "%d things need attention. %s" % (len(al), say_list(a["title"] for a in al)), "go": "#/overview"}

    if re.search(r"\b(absent|not checked in|not in|missing|who is (in|at work|working|on duty)|attendance|present)\b", s):
        ppl = snap["people"]
        missing = [p["name"] for p in ppl if p["state"] in ("not_in",)]
        away = [p["name"] for p in ppl if p["state"] in ("absent", "leave")]
        on = [p for p in ppl if p["state"] == "on_duty"]
        r = "%d staff at work." % len(on)
        r += (" Not checked in yet: %s" % say_list(missing, 5)) if missing else " Everyone due has checked in."
        if away:
            r += " Absent or on leave: %s" % say_list(away, 5)
        return {"reply": r, "go": "#/employees"}

    if re.search(r"\b(late|delayed|overdue)\b", s) and re.search(r"\b(order|orders|deliver|delivery|deliveries|supplier)\b", s):
        late = [o for o in snap["orders"] if o["delayed"]]
        if not late:
            return {"reply": "No orders are late."}
        return {"reply": "%d late: %s" % (len(late), say_list("%s, %s %s %s %s" % (
            o["order_no"], qty(o["quantity"], o["unit"]), o["product"], "from" if o["type"] == "purchase" else "for", o["party"]) for o in late)), "go": "#/supply"}

    if re.search(r"\b(call|follow[\s-]?ups?|contact|ring)\b", s):
        f = snap["followups"]
        if not f:
            return {"reply": "No customers to call right now."}
        return {"reply": "Call: %s" % say_list("%s (%s)" % (x["customer"], "overdue" if x["state"] == "overdue" else "due today")
                                               for x in f), "go": "#/customers"}

    if re.search(r"\b(low|running out|run out|short|reorder|order more|buy)\b", s):
        low = [p for p in prods if p["status"] != "ok"]
        soon = [e for e in snap["upcoming"] if e.get("severity") == "high"]
        parts = ["%s at %s, %s left" % (p["name"], p["branch"], qty(p["qty"], p["unit"])) for p in low]
        r = ("Running low: %s" % say_list(parts)) if parts else "Nothing is running low right now."
        if soon:
            r += " Coming up: %s" % say_list(e["text"] for e in soon)
        return {"reply": r}

    if re.search(r"\b(coming up|next|later|tonight|upcoming|expect)\b", s):
        up = snap["upcoming"][:4]
        if not up:
            return {"reply": "Nothing expected in the next 12 hours."}
        return {"reply": "Next: %s" % say_list("%s %s" % (when(parse(e["t"]), t), e["text"]) for e in up)}
    return None


# ---------------------------------------------------------------- Claude engine
TOOLS = [
    {"name": "propose_stock_change", "strict": True,
     "description": "Propose recording stock coming in or going out for one item. The user confirms before it is saved.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["product_id", "direction", "quantity", "reason"],
                      "properties": {"product_id": {"type": "integer"}, "direction": {"type": "string", "enum": ["in", "out"]},
                                     "quantity": {"type": "number"}, "reason": {"type": "string"}}}},
    {"name": "propose_order_stage", "strict": True,
     "description": "Propose moving an order to a new stage. The user confirms before it is saved.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["order_id", "stage", "note"],
                      "properties": {"order_id": {"type": "integer"}, "stage": {"type": "string", "enum": STAGES},
                                     "note": {"type": "string"}}}},
    {"name": "propose_attendance", "strict": True,
     "description": "Propose checking an employee in or out now. The user confirms before it is saved.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["employee_id", "action"],
                      "properties": {"employee_id": {"type": "integer"},
                                     "action": {"type": "string", "enum": ["check_in", "check_out"]}}}},
    {"name": "propose_customer_note", "strict": True,
     "description": "Propose adding a note to a customer, with an optional follow-up time (ISO 8601 local time, or empty).",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["customer_id", "note", "follow_up"],
                      "properties": {"customer_id": {"type": "integer"}, "note": {"type": "string"},
                                     "follow_up": {"type": "string"}}}},
    {"name": "open_page", "strict": True, "description": "Open a page of the app for the user.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["page"],
                      "properties": {"page": {"type": "string", "enum": sorted(set(PAGES.values()))}}}},
]

SYSTEM = """You are the voice assistant inside Kaalam, an operations app for a small industrial business.
Your replies are read aloud, so answer in one to three short, plain sentences. No lists, no markdown, no emoji.
Answer only from the business data below. If the data does not say, say you don't know. Never invent numbers.
Do not claim a cause for a problem unless the data shows it.
To change anything, call one of the propose_ tools with ids from the data, and say in a few words what you
prepared. Nothing is saved until the user presses Confirm. Never say a change is done.
The user is {who}, role {role}.{costs}
"""


def context_text(d):
    snap, t = d["snap"], d["t"]
    L = ["Business: %s, %s. Now: %s. All data is sample data for a demo." % (d["biz"]["name"], d["biz"]["location"], ts(t))]
    L.append("ITEMS (id | name | code | branch | in stock | order more at | status | estimate):")
    for p in snap["products"]:
        est = ""
        if p.get("at_risk"):
            est = "order %s may be short by %s" % (p["at_risk"][0]["order_no"], qty(p["at_risk"][0]["shortfall"], p["unit"]))
        elif p.get("runout_at"):
            est = "may run out around " + p["runout_at"]
        elif p.get("reorder_at"):
            est = "runs low around " + p["reorder_at"]
        L.append("%d | %s | %s | %s | %s | %s | %s | %s" % (p["id"], p["name"], p["sku"], p["branch"], qty(p["qty"], p["unit"]),
                                                       qty(p["reorder_level"], p["unit"]), p["status"], est))
    L.append("PROBLEMS OPEN: " + (" || ".join("%s: %s %s" % (a["priority"], a["title"], a.get("detail") or "") for a in snap["alerts"]) or "none"))
    L.append("ORDERS NOT DELIVERED (id | number | type | party | qty item | stage | due | late):")
    for o in snap["orders"]:
        if o["status"] != "Delivered":
            L.append("%d | %s | %s | %s | %s %s | %s | %s | %s" % (o["id"], o["order_no"], "buying from supplier" if o["type"] == "purchase"
                     else "customer order", o["party"], qty(o["quantity"], o["unit"]), o["product"], o["status"], o["expected"],
                     "LATE" if o["delayed"] else ""))
    L.append("EMPLOYEES (id | name | shift | today):")
    state = {p["employee_id"] if "employee_id" in p else p.get("id"): p["state"] for p in snap["people"]}
    for e in d["emps"]:
        L.append("%d | %s | %s | %s" % (e["id"], e["name"], e["shift"], state.get(e["id"], "")))
    L.append("CUSTOMERS (id | name | status): " + "; ".join("%d | %s | %s" % (c["id"], c["name"], c["status"]) for c in d["custs"]))
    L.append("CUSTOMERS TO CALL: " + ("; ".join("%s %s %s" % (f["customer"], f["state"], f["due"]) for f in snap["followups"]) or "none"))
    L.append("COMING UP (next 12 h): " + ("; ".join("%s %s" % (e["t"], e["text"]) for e in snap["upcoming"][:12]) or "nothing"))
    return "\n".join(L)


def claude_ready():
    try:
        import anthropic  # noqa: F401  (optional: pip install anthropic)
        return True
    except ImportError:
        return False


def ask_claude(text, history, user, d):
    """One request to Claude. Returns a result dict, or None when Claude can't be reached."""
    try:
        import anthropic
    except ImportError:
        return None
    system = SYSTEM.format(who=user["display_name"], role=user["role"],
                           costs="" if user["role"] != "staff" else " Never mention costs or prices.") + "\n" + context_text(d)
    msgs = []
    for h in (history or [])[-8:]:
        if h.get("role") in ("user", "assistant") and isinstance(h.get("text"), str) and h["text"].strip():
            msgs.append({"role": h["role"], "content": h["text"][:1000]})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    msgs.append({"role": "user", "content": text})
    args = dict(model=MODEL, max_tokens=8000, system=system, tools=TOOLS, messages=msgs)
    try:
        client = anthropic.Anthropic()
        try:
            resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                                               output_config={"effort": "low"}, **args)
        except TypeError:  # an older SDK without these parameters
            resp = client.messages.create(**args)
    except anthropic.APIConnectionError:
        return {"reply": "I can't reach Claude right now (no internet). I can still do the common commands. Say help to hear them.",
                "engine": "built-in"}
    except anthropic.AuthenticationError:
        return {"reply": PROTO, "engine": "built-in"}
    except anthropic.RateLimitError:
        return {"reply": "Claude is busy right now. Try again in a minute.", "engine": "built-in"}
    except anthropic.APIStatusError as e:
        return {"reply": "Claude returned an error (%s). Try again." % e.status_code, "engine": "built-in"}
    except Exception as e:  # e.g. no credentials found at all
        return {"reply": PROTO, "engine": "built-in"}
    if resp.stop_reason == "refusal":
        return {"reply": "I can't help with that one.", "engine": "claude"}
    reply, acts, go = [], [], None
    prods = {p["id"]: p for p in d["snap"]["products"]}
    orders = {o["id"]: o for o in d["orders"]}
    emps = {e["id"]: e for e in d["emps"]}
    custs = {c["id"]: c for c in d["custs"]}
    for b in resp.content:
        if b.type == "text" and b.text.strip():
            reply.append(b.text.strip())
        elif b.type == "tool_use":
            x = b.input if isinstance(b.input, dict) else {}
            try:
                if b.name == "propose_stock_change" and x.get("product_id") in prods and float(x["quantity"]) > 0:
                    acts.append(act_stock(prods[x["product_id"]], x["direction"], float(x["quantity"]), x.get("reason")))
                elif b.name == "propose_order_stage" and x.get("order_id") in orders and x.get("stage") in STAGES:
                    acts.append(act_order(orders[x["order_id"]], x["stage"], x.get("note")))
                elif b.name == "propose_attendance" and x.get("employee_id") in emps:
                    acts.append(act_attendance(emps[x["employee_id"]], x["action"]))
                elif b.name == "propose_customer_note" and x.get("customer_id") in custs and x.get("note"):
                    acts.append(act_note(custs[x["customer_id"]], x["note"], (x.get("follow_up") or "")[:16] or None))
                elif b.name == "open_page" and x.get("page") in PAGES.values():
                    go = "#/" + x["page"]
            except (KeyError, TypeError, ValueError):
                continue
    out = {"reply": " ".join(reply) or ("Please confirm." if acts else "Done."), "actions": acts, "engine": "claude"}
    if go:
        out["go"] = go
    return out


# ---------------------------------------------------------------- entry point
def handle(app, user, body):
    text = (body.get("text") or "").strip()[:500]
    if not text:
        return {"reply": "I didn't hear anything. Try again.", "engine": "built-in"}
    branch = body.get("branch")
    branch = int(branch) if str(branch or "").isdigit() else None
    d = load(app, user, branch)
    r = builtin(text, user, branch, d)
    if r:
        r.setdefault("engine", "built-in")
        r.setdefault("actions", [])
        return r
    if not claude_ready():
        return {"reply": PROTO, "engine": "built-in", "actions": []}
    history = body.get("history") or []

    def later():
        res = ask_claude(text, history, user, d)
        return res or {"reply": PROTO, "engine": "built-in", "actions": []}
    return Later(later)


def status():
    return {"claude": claude_ready(), "model": MODEL}
