# Kaalam: real-time operations control room

**Kaalam** (காலம், "time") is one platform for a small industrial business: inventory, customers, employee attendance and supply chain, with a live dashboard and alerts.

What makes it different is the **time view**. Drag one slider to:
- **Replay** the business at any minute in the last 24 hours (stock, alerts, orders, who was on duty), rebuilt from the record of every change.
- See it **live**: every update reaches every screen in about a second.
- See an **estimate** up to 12 hours ahead, for example "Order SO-1008 may be short by 10 pcs at 9:30 PM", shown as a likely range.

All data in the demo is **sample data** for a fictional business, *Velan Pump Spares, Coimbatore* (pump and motor spares, 2 branches).

---

## Run it (no installs, works offline)

Needs Python 3.9 or newer (already on macOS). No internet and no `pip install` needed.

```bash
python3 server.py --reset
```

Then open **http://localhost:8000**. The terminal also prints a link for phones on the same Wi-Fi or hotspot.

**Assistant (prototype):** press **Assistant** (top right), then **Speak** or type. Examples: "What needs attention?", "How many Ball Bearing 6203 do we have?", "Take out 5 Ball Bearing 6203", "Mark PO-2066 delivered", "Check in Murugan". Common commands work offline. Every change shows **Confirm / Cancel** first and runs with your own role. Other questions go to Claude (`claude-opus-5-5`) only if you run `pip3 install anthropic` and `ant auth login` (or set `ANTHROPIC_API_KEY`). Voice input needs Chrome or Safari on `localhost`.

**Online copy (Vercel):** the same app runs as one serverless function (`api/index.py`, `vercel.json`). There it starts with fresh sample data, refreshes screens every 5 s instead of live push, and changes last only while the server instance stays warm. Use the local run above for the full live demo.

New here? Press **Help** (top right) for a one-page guide: what each page is for, what the colours mean, and the words used.

- `--reset` loads fresh sample data: 14 days of history ending **now**. Run it (or use *Settings > Reset sample data*) just before a demo.
- Without `--reset` your saved data is kept.
- `--port 8080` changes the port.

QR images are made with macOS's built-in CoreImage (`tools/qr.swift`, compiled on first start). Everything else is Python standard library and SQLite.

### Demo accounts (sample)

| Username | PIN | Role | Sees |
|---|---|---|---|
| `manager` | 2222 | Manager (Priya) | Everything except admin settings |
| `staff` | 3333 | Store staff (Karthik), Ganapathy Warehouse | Stock in/out, check-in, notes, order stages. No costs. |
| `counter` | 4444 | Counter staff (Vijay), Peelamedu Counter | Same as staff, for branch 2 |
| `admin` | 1111 | Owner (Anand) | Everything, plus business profile, API key, reset |

---

## Demo flow (5 steps, about 3 minutes)

1. **Laptop, Priya (manager), Overview.** "Now (live)": the open problems under Needs attention. Point out the late bearing delivery (PO from Sakthi) and the Nila Pumps order due later today.
2. **Phone, Karthik (staff).** Scan the QR label for *Ball Bearing 6203-2Z*, choose *Stock out 20*, Save. Within a second the laptop shows a new **Low stock** alert, the cards change, and *Coming up* says **"Order SO-1008 may be short"**.
3. **Time bar.** Press **In 3 h**: the expected shortfall shows as a problem. Press **3 h ago**: the screen replays stock, alerts and staff as they were 3 hours ago. Press *Now*.
4. **Supplier link.** Open Sakthi's private link (Supply Chain > the late PO > Supplier link) on the phone. Set *expected delivery* to 1 hour from now with a note, Send. The laptop shows the update "by Sakthi Bearing Agencies (supplier link)", the late-order alert closes, and the order risk disappears because the estimate now counts the incoming 200 pcs.
5. **Reports.** Generated from live records: stock movement, attendance, pipeline, supplier on-time %, count accuracy and yesterday's forecast vs actual. Export CSV or print to PDF. Sign in as staff to show costs are hidden.

---

## Architecture

```
 Phone (QR / quick update)   Laptop (manager)   Supplier link (no login)   Billing / Tally add-on (REST API)
            \                       |                    |                           /
             +-----------------  HTTP JSON API (Python, server.py + kaalam/api.py)  -+
                                    |  checks sign-in, role and input
                                    v
                          SQLite database (data/kaalam.db)
               every change is a row: stock transactions, order stage history,
               attendance + audit trail, customer notes, activity log
                                    |
                 alert rules run after every write and every 30 s
                                    |
                 Server-Sent Events push "something changed" to every open screen
                                    v
         Overview / time view, alerts, reports refresh by themselves (plus a Refresh button and 15 s fallback)
```

| Layer | What we used |
|---|---|
| Frontend | One HTML page, plain JavaScript, hand-drawn SVG charts (no CDN, works offline) |
| Backend / API | Python standard library `http.server`, role checks on every endpoint |
| Real-time | Server-Sent Events (`/api/stream`), 30 s rule check, polling fallback |
| Database | SQLite (WAL), 19 tables |
| Analytics | SQL aggregation + a simple, explainable estimate (below) |
| Integration | REST API with API key (`POST /api/v1/stock`), outgoing webhook on new alerts, CSV import/export, supplier link, WhatsApp message link |

### How the replay works
Stock is never overwritten without a transaction. So the quantity at any past time = current quantity minus every change after that time. Alerts, order stages and attendance are rebuilt the same way from their own history.

### How the estimate works (and its limits)
- Normal use = average of the last 14 days for that weekday and hour.
- Adjusted by today's pace so far (damped, so one bulk issue does not swing it), and by the event calendar (e.g. festival x1.5).
- Booked sales orders are subtracted at their due time; on-time purchase orders are added at their expected time; late ones are not counted until they move.
- Shown as a range based on how much daily use varies. Reports show yesterday's estimate vs what actually happened.
- It is an estimate, not a promise. It cannot know about a sudden bulk order until it is recorded; when one happens, the "unusual movement" alert fires and the estimate recalculates from the new pace.

---

## Requirement coverage

| Problem statement | Where |
|---|---|
| Business profile, modules, roles, sample data | Settings (admin): profile, modules on/off; Users and roles table; SAMPLE DATA badge on every screen |
| Inventory: add/update/view, in/out/adjust, instant update, low-stock alert, history | Inventory, item page (history + chart), stock dialog, phone quick update |
| CRM: profiles, contact, interaction history, lead/enquiry/follow-up/status, notes, pending follow-ups | Customers, customer page, Overview follow-ups |
| Attendance: register, check-in/out, daily summary, correction with audit trail | Employees > Today, Correct (reason required, old/new values saved), Last 14 days |
| Dashboard: indicators, activity, alerts, auto refresh, filters | Overview (cards, Needs attention, Coming up / What happened, Stock watch) |
| Supply chain: orders, suppliers, stages Placed to Delivered, delayed highlight, latest update time | Supply Chain list + order page with stage timeline |
| Live updates: auto refresh + visible Refresh, notifications, priority + record, no duplicates | SSE + Refresh button + "Live / Updated" time; toasts; one open alert per problem |
| BI: cards, charts, date/category filters, last-updated, live vs sample | Reports |
| Adaptive responses (5 signals in the table) | Low stock + replenishment step; late order notifies owner; overdue follow-up; missing attendance for manager check; unusual movement "Cause not known, review" |
| Interface: navigation names, tables, search, filters, loading/empty/error states, mobile, role restriction | All screens |
| Bonus: QR, predictive alerts, follow-up reminders, supplier performance, multi-branch, export | All built |

### The three gaps we close
1. **No connection to Tally / GST / suppliers** → CSV import from Tally or Excel, GST rate per item and value with GST in exports, REST API + webhook, supplier status link with no login, WhatsApp reorder message.
2. **Staff might not record** → QR tap in 2 taps, stock taken out automatically when a sales order is dispatched (and added when a PO is delivered), "no movement" alert, shift count check of 3 items before closing a shift, stock accuracy %.
3. **Estimates can't see surprises** → 14-day weekday/hour history, event calendar, booked orders, spike alert at more than 2x normal with recalculation, range instead of one number, yesterday's estimate vs actual.

---

## Roles (checked on the server)

| Action | Staff | Manager | Admin |
|---|---|---|---|
| See dashboards and records, stock in/out, QR, notes, check-in/out, order stages, shift count | Yes | Yes | Yes |
| Adjust stock, add/edit items and customers, create orders, correct attendance, handle alerts, reports, export, costs, calendar, import | No | Yes | Yes |
| Business profile, modules, API key, webhook, reset, simulated activity | No | No | Yes |

Staff are limited to their own branch for stock changes and never receive costs or supplier links from the server.

---

## Files

```
server.py              start the app
kaalam/db.py           database schema and helpers
kaalam/api.py          all endpoints, roles, live updates, background checks
kaalam/alerts.py       alert rules (create once, close by themselves when fixed)
kaalam/forecast.py     the estimate
kaalam/snapshot.py     the time view (past / live / ahead)
kaalam/seed.py         sample data generator (deterministic)
static/                the web app (index.html, styles.css, js/)
tools/qr.swift         offline QR code generator (macOS CoreImage)
tests/test_app.py      end-to-end tests (see TESTS.md)
sample-data/           sample CSV for import
docs/cheatsheet.html   one-page pitch and demo sheet
```

## Known limitations
- No live Tally connection: Tally data comes in by CSV export, or a Tally add-on would call our REST API. We did not build that add-on.
- WhatsApp: we prepare the message and open WhatsApp; it does not send automatically. Sample supplier numbers are not real, so do not press send in the demo.
- The estimate is simple and explainable on purpose. It needs about 2 weeks of history per item to be useful, and it is shown as a range.
- PIN sign-in is fine for a prototype on a local network. A real deployment needs HTTPS, stronger passwords and session expiry.
- One SQLite file, one server. Fine for one business with a few branches; a larger rollout would move to PostgreSQL.
- Simulated activity (Settings, admin) is off by default. When on, every simulated entry is labelled "Simulated".

## Team contribution
_Fill in before submission: who did frontend, backend/data, real-time/testing, and the pitch._
