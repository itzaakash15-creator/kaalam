#!/usr/bin/env python3
"""Kaalam - real-time operations control room.

Run:  python3 server.py            (opens on http://localhost:8000)
      python3 server.py --reset    (fresh sample data, same demo story)
      python3 server.py --port 8080
No installs needed: Python 3.9+ standard library and SQLite only. Works offline.
"""
import argparse
import os
import sys
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from kaalam import seed  # noqa: E402
from kaalam.api import App, make_handler, lan_ip  # noqa: E402
from kaalam.db import Store  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Kaalam operations server")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "kaalam.db"))
    ap.add_argument("--reset", action="store_true", help="replace all data with fresh sample data")
    args = ap.parse_args()

    # Take the port first, so a second copy never touches the data of one already running.
    holder = {}
    try:
        httpd = ThreadingHTTPServer(("0.0.0.0", args.port), lambda *a: holder["h"](*a))
    except OSError as e:
        if e.errno in (48, 98):  # address already in use (macOS, Linux)
            print("\n  Port %d is already in use. Kaalam may already be running:" % args.port)
            print("  open http://localhost:%d" % args.port)
            print("  To restart it, press Ctrl+C in the window where it runs, then run this again.")
            print("  Or use another port:  python3 server.py --port %d\n" % (args.port + 1))
            sys.exit(1)
        raise
    httpd.daemon_threads = True

    os.makedirs(os.path.dirname(args.db), exist_ok=True)
    store = Store(args.db)
    if args.reset or not store.business():
        print("Loading sample data ...")
        seed.seed(store)

    app = App(store, ROOT, args.port)
    app.start_background()
    holder["h"] = make_handler(app)
    ip = lan_ip()
    print("\n  Kaalam is running.")
    print("  On this laptop:     http://localhost:%d" % args.port)
    if not ip.startswith("127."):
        print("  On phones (same Wi-Fi / hotspot):  http://%s:%d" % (ip, args.port))
    print("  Demo sign-in: manager / 2222   staff / 3333   admin / 1111   counter / 4444")
    print("  Press Ctrl+C to stop.\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
