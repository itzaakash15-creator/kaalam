"""Vercel entry point. Runs the same Kaalam app as server.py, as one serverless function.

Differences on Vercel (serverless):
- The database lives in /tmp and is filled with fresh sample data when an instance starts.
  Changes last while the instance is warm; a cold start begins again from sample data.
- Live push (Server-Sent Events) is not available, so screens refresh every 5 s instead.
- Time-based alert rules run at most every 30 s, on the next request (no background thread).
For the full live demo, run locally: python3 server.py --reset
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kaalam import alerts, seed  # noqa: E402
from kaalam.api import App, make_handler  # noqa: E402
from kaalam.db import Store  # noqa: E402
from kaalam.util import now  # noqa: E402

DB = os.environ.get("KAALAM_DB", "/tmp/kaalam/kaalam.db")
os.makedirs(os.path.dirname(DB), exist_ok=True)
store = Store(DB)
if not store.business():
    seed.seed(store)

kapp = App(store, ROOT, 443)
kapp.data_dir = os.path.dirname(DB)  # the project folder is read-only on Vercel
kapp.qr_bin = os.path.join(kapp.data_dir, "bin", "qrgen")
kapp.qr_ready = False
_Base = make_handler(kapp)
_last_check = [time.time()]


class handler(_Base):
    def _tick(self):
        if time.time() - _last_check[0] < 30:
            return
        _last_check[0] = time.time()
        try:
            with store.lock:
                alerts.evaluate(store, now())
                store.commit()
        except Exception:
            store.rollback()

    def stream(self, qs):
        # 204 tells the browser to stop retrying; the page then refreshes on a timer.
        self.send_response(204)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):
        self._tick()
        super().do_GET()

    def do_POST(self):
        self._tick()
        super().do_POST()
