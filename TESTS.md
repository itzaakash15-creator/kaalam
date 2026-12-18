# Test results

Run: `python3 tests/test_app.py`. It starts its own server on port 8765 with a throwaway database, so the demo data is not touched.

**Last run: 18 Dec 2026, 6:54 PM. Result: 14 of 14 passed.**

## The 10 tests from the problem statement (Part 5)

| # | Test | What the script does | Result | Evidence from the run |
|---|---|---|---|---|
| 1 | Inventory update | Stock in 10, then stock out 4 | PASS | 62 → +10 → −4 = 68; both rows in history |
| 2 | Low-stock alert | Take an item below its reorder level, take one more, then restock | PASS | Alert raised once for BRG-6204, no duplicate, closed by itself after restock |
| 3 | CRM update | Add a customer, add two notes with follow-ups, change status | PASS | Customer added; newest follow-up open for 19 Dec 11:00; earlier one closed; status moved to Follow-up |
| 4 | Attendance | Check in and check out an employee who was missing | PASS | Check-in at 6:54 PM marked late; check-out saved; missing-attendance alert closed |
| 5 | Order tracking | Change a late PO's expected date with a note, then mark Delivered | PASS | New date and note saved with time 18:54:38; late alert closed; stock 66 → 266 on delivery |
| 6 | Dashboard refresh | Update stock while a live connection is open, then reopen the overview | PASS | Live event received in under 1 s; "below reorder" card 1 → 2; activity shows the entry |
| 7 | Filtering | Filter reports by category and department; export by date; attendance by date | PASS | Only matching rows returned (275 stock movements for today's date filter) |
| 8 | Role access | Staff tries add item, adjust, reports; manager tries reset; staff tries other branch; no sign-in | PASS | 403 for each; staff responses contain no costs or supplier links; 401 without sign-in |
| 9 | Error handling | Take out more than in stock, missing quantity, empty name, bad email, bad JSON, negative order | PASS | Clear messages, e.g. "Only 23 pcs available. You can't take out 123 pcs."; server still answering |
| 10 | Data consistency | Stop and restart the server, sign in again, compare everything | PASS | 20 items, 11 customers, 78 orders identical; for every item, stock = last recorded balance |

## Extra checks

| Test | Result | Evidence |
|---|---|---|
| Supplier link | PASS | PO moved to Dispatched by the supplier with no login; supplier cannot mark Delivered |
| REST API | PASS | Stock-out sent with API key accepted; wrong key rejected (401) |
| Time view | PASS | Stock 3 hours ago rebuilt from history = 83 (now 60); estimate returned for 3 hours ahead |
| Shift count check | PASS | 3 items counted, shift closed only after all were counted |

## Checked by hand in the browser (18 Dec 2026)

- Sign-in page, demo account buttons, SAMPLE DATA label.
- Phone screen (375 px wide): item list, stock out 20 for Ball Bearing 6203-2Z, saved screen with "below reorder level".
- Laptop overview updated by itself within a second: 2 new alerts, cards changed, pop-up notice, "Order SO-1008 may be short" in Coming up.
- Time bar at "In 3 h" shows expected problems with "Expected" label; banner and "Back to live" work.
- Item page chart (24 h recorded + 12 h estimate), history, late-delivery note.
- Supply Chain list with stage bars and late labels; Employees (today, shift count check); Customers; Reports charts; Settings (phone QR, roles table); supplier page on phone.
- Issues found and fixed during these checks: shift query error on Employees, cards wrapping on small laptops, demo buttons overflowing on phones, report chart text too small, branch filter carried over between users, supplier page order.

## Not tested
- Real phones over a hotspot (tested with a phone-sized browser window on the same laptop). Test on the actual phone before the demo.
- Webhook delivery to a real external URL (needs internet).
- Printing labels on paper.
