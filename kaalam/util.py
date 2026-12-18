"""Small shared helpers: time, formatting, PIN hashing."""
import hashlib
import secrets
from datetime import datetime, timedelta, date

FMT = "%Y-%m-%dT%H:%M:%S"

# Two 8-hour shifts. The business works 06:00-22:00.
SHIFTS = {"A": (6, 14), "B": (14, 22)}
WORK_START = 6
WORK_END = 22


def now():
    return datetime.now().replace(microsecond=0)


def ts(dt):
    return dt.strftime(FMT)


def parse(s):
    """Parse 'YYYY-MM-DDTHH:MM[:SS]' or 'YYYY-MM-DD' (local time)."""
    if s is None:
        return None
    s = str(s).strip().replace(" ", "T")
    if len(s) == 10:
        return datetime.strptime(s, "%Y-%m-%d")
    if len(s) == 16:
        s += ":00"
    return datetime.strptime(s[:19], FMT)


def day_iso(d):
    return d.isoformat() if isinstance(d, date) else str(d)[:10]


def at_hour(d, hour, minute=0):
    return datetime(d.year, d.month, d.day, hour, minute)


def clock(dt):
    """2:40 PM style, used in alert text."""
    h = dt.hour % 12 or 12
    return "%d:%02d %s" % (h, dt.minute, "AM" if dt.hour < 12 else "PM")


def when(dt, ref=None):
    """'2:40 PM' if same day as ref, else '19 Dec, 2:40 PM'."""
    ref = ref or now()
    if dt.date() == ref.date():
        return clock(dt)
    if dt.date() == (ref - timedelta(days=1)).date():
        return "yesterday " + clock(dt)
    if dt.date() == (ref + timedelta(days=1)).date():
        return "tomorrow " + clock(dt)
    return "%d %s, %s" % (dt.day, dt.strftime("%b"), clock(dt))


def duration(td):
    mins = int(td.total_seconds() // 60)
    if mins < 60:
        return "%d min" % mins
    h, m = divmod(mins, 60)
    if h < 24:
        return "%d h %d min" % (h, m) if m else "%d h" % h
    d, h = divmod(h, 24)
    return "%d d %d h" % (d, h) if h else "%d d" % d


def qty(v, unit=""):
    if v is None:
        return "-"
    v = float(v)
    s = ("%d" % round(v)) if abs(v - round(v)) < 1e-9 else ("%.1f" % v)
    return (s + " " + unit).strip()


def hash_pin(pin, salt=None):
    salt = salt or secrets.token_hex(8)
    h = hashlib.pbkdf2_hmac("sha256", str(pin).encode(), salt.encode(), 60000).hex()
    return salt + "$" + h


def check_pin(pin, stored):
    try:
        salt, _ = stored.split("$", 1)
    except ValueError:
        return False
    return secrets.compare_digest(hash_pin(pin, salt), stored)
