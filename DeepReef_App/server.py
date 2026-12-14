"""
DeepReef Portal - server
========================
A complete, self-contained backend using ONLY the Python standard library.

    python server.py            -> http://localhost:8000
    python server.py 3000       -> custom port

What it does
------------
* Serves the multi-page site (HTML/CSS/JS) from this folder.
* Accounts: sign-up with e-mail OTP verification, PBKDF2-hashed passwords,
  server-side sessions in an HttpOnly cookie. Roles: diver / researcher.
* Sightings: divers submit a photo + GPS + classifier result; researchers
  verify them from the dashboard; CSV export.
* Live data: proxies Google News RSS (coral news) and the Open-Meteo Marine
  API (sea-surface temperature) so the browser never hits a CORS wall.

Demo notes
----------
* No e-mail service is configured, so OTP codes are shown on screen and
  printed in this terminal (DEMO_OTP = True). Set DEMO_OTP = False and fill
  in SMTP_* below to send real e-mail instead.
* Everything is stored locally in data/deepreef.db (SQLite).
"""
import base64
import binascii
import hashlib
import hmac
import http.server
import json
import mimetypes
import os
import re
import secrets
import socketserver
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

# --------------------------------------------------------------------------
# CONFIG
# --------------------------------------------------------------------------
PORT = int(os.environ.get("PORT", 8000))
HOST = ""                      # "" = all interfaces
SESSION_DAYS = 7
OTP_MINUTES = 10
DEMO_OTP = True                # True: show OTP on screen + terminal (no e-mail)
MAX_BODY = 8 * 1024 * 1024     # 8 MB request limit (photos)

# Optional real e-mail delivery (only used when DEMO_OTP = False)
SMTP_HOST = ""
SMTP_PORT = 587
SMTP_USER = ""
SMTP_PASS = ""
SMTP_FROM = ""

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
PHOTO_DIR = os.path.join(DATA_DIR, "photos")
DB_PATH = os.path.join(DATA_DIR, "deepreef.db")

# Indian reef sites. mmm = approximate climatological summer maximum SST (deg C),
# used only for an INDICATIVE thermal-stress reading. Official alerts: INCOIS / NOAA CRW.
SITES = [
    {"id": "north_bay",   "name": "North Bay, Port Blair",     "region": "Andaman & Nicobar",  "lat": 11.5600, "lon": 92.7300, "mmm": 29.5},
    {"id": "agatti",      "name": "Agatti Atoll",              "region": "Lakshadweep",        "lat": 10.8500, "lon": 72.1900, "mmm": 29.8},
    {"id": "bangaram",    "name": "Bangaram Atoll",            "region": "Lakshadweep",        "lat": 10.9400, "lon": 72.2800, "mmm": 29.8},
    {"id": "kadmat",      "name": "Kadmat Atoll",              "region": "Lakshadweep",        "lat": 11.2200, "lon": 72.7800, "mmm": 29.8},
    {"id": "kavaratti",   "name": "Kavaratti Atoll",           "region": "Lakshadweep",        "lat": 10.5700, "lon": 72.6400, "mmm": 29.8},
    {"id": "hare_island", "name": "Hare Island, Gulf of Mannar", "region": "Tamil Nadu",       "lat": 8.7500,  "lon": 78.2000, "mmm": 29.5},
    {"id": "netrani",     "name": "Netrani Island",            "region": "Karnataka",          "lat": 14.0200, "lon": 74.3300, "mmm": 29.2},
    {"id": "narara",      "name": "Narara Reef, Gulf of Kachchh", "region": "Gujarat",         "lat": 22.4700, "lon": 69.0800, "mmm": 28.8},
]

_cache = {}
_cache_lock = threading.Lock()


def cached(key, ttl, producer):
    """Tiny in-memory TTL cache for outbound API calls."""
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    value = producer()
    with _cache_lock:
        _cache[key] = (now, value)
    return value


# --------------------------------------------------------------------------
# DATABASE
# --------------------------------------------------------------------------
def db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(seed=True):
    os.makedirs(PHOTO_DIR, exist_ok=True)
    with db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('diver','researcher')),
            pw_salt TEXT NOT NULL,
            pw_hash TEXT NOT NULL,
            verified INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS otps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            code TEXT NOT NULL,
            purpose TEXT NOT NULL,
            expires_at REAL NOT NULL,
            used INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            expires_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sightings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            reporter TEXT NOT NULL,
            site_id TEXT,
            site_name TEXT,
            lat REAL,
            lon REAL,
            label TEXT,
            confidence REAL,
            notes TEXT,
            photo TEXT,
            verified INTEGER NOT NULL DEFAULT 0,
            verified_by TEXT,
            created_at TEXT NOT NULL
        );
        """)

    if seed:
        try:
            import seed as seed_mod
            seed_mod.seed_demo(DB_PATH, hash_password, PHOTO_DIR,
                               os.path.join(ROOT, "sample_photos"))
        except Exception as exc:                      # noqa: BLE001
            print("  [seed] skipped:", exc)


# --------------------------------------------------------------------------
# HELPERS
# --------------------------------------------------------------------------
def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 200_000)
    return salt, digest.hex()


def check_password(password, salt, expected):
    _, digest = hash_password(password, salt)
    return hmac.compare_digest(digest, expected)


def make_otp():
    return "%06d" % secrets.randbelow(1000000)


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def send_mail(to_addr, subject, body):
    """Optional SMTP delivery. Returns True when sent."""
    if DEMO_OTP or not SMTP_HOST:
        return False
    try:
        import smtplib
        from email.mime.text import MIMEText
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = SMTP_FROM or SMTP_USER
        msg["To"] = to_addr
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as s:
            s.starttls()
            s.login(SMTP_USER, SMTP_PASS)
            s.sendmail(msg["From"], [to_addr], msg.as_string())
        return True
    except Exception as exc:                      # noqa: BLE001
        print("  [mail] could not send:", exc)
        return False


def fetch_url(url, timeout=15, headers=None):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "DeepReefPortal/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def safe_site(site_id):
    for s in SITES:
        if s["id"] == site_id:
            return s
    return None


# --------------------------------------------------------------------------
# LIVE DATA
# --------------------------------------------------------------------------
def live_sst(site_id):
    """Sea-surface temperature for a site + an indicative thermal-stress reading."""
    site = safe_site(site_id)
    if not site:
        return {"ok": False, "error": "unknown site"}

    def producer():
        url = ("https://marine-api.open-meteo.com/v1/marine?latitude=%s&longitude=%s"
               "&hourly=sea_surface_temperature&past_days=7&forecast_days=1&timezone=UTC"
               % (site["lat"], site["lon"]))
        try:
            raw = json.loads(fetch_url(url, timeout=15).decode("utf-8"))
            hourly = raw.get("hourly", {})
            times = hourly.get("time", [])
            temps = hourly.get("sea_surface_temperature", [])
            pairs = [(t, v) for t, v in zip(times, temps) if v is not None]
            if not pairs:
                return {"ok": False, "error": "no sea temperature data for this location"}
            latest_t, latest_v = pairs[-1]
            window = [v for _, v in pairs[-168:]]
            mean7 = sum(window) / len(window)
            peak = max(window)
            return {
                "ok": True,
                "sst": round(latest_v, 2),
                "mean7": round(mean7, 2),
                "peak7": round(peak, 2),
                "observed_at": latest_t,
                "mmm": site["mmm"],
            }
        except Exception as exc:                  # noqa: BLE001
            return {"ok": False, "error": "live sea-temperature service unavailable (%s)" % type(exc).__name__}

    out = dict(cached("sst:" + site_id, 1800, producer))
    out["site"] = site
    if out.get("ok"):
        hot = out["mean7"] - site["mmm"]
        if hot < 0.5:
            level, tone = "No stress", "ok"
        elif hot < 1.0:
            level, tone = "Watch", "watch"
        elif hot < 1.5:
            level, tone = "Warning", "warn"
        elif hot < 2.0:
            level, tone = "Alert Level 1", "alert"
        else:
            level, tone = "Alert Level 2", "alert"
        out["hotspot"] = round(hot, 2)
        out["stress"] = level
        out["tone"] = tone
        out["fetched_at"] = now_iso()
    return out


def live_news(fresh=False):
    """Headlines from Google News RSS (server-side, so no CORS problems)."""
    def producer():
        url = ("https://news.google.com/rss/search?q="
               + urllib.parse.quote('coral bleaching OR coral reef restoration OR coral reef India')
               + "&hl=en-IN&gl=IN&ceid=IN:en")
        try:
            raw = fetch_url(url, timeout=15)
            root = ET.fromstring(raw)
            items = []
            for item in root.iter("item"):
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "").strip()
                src_el = item.find("source")
                source = (src_el.text or "").strip() if src_el is not None else ""
                if title and link:
                    items.append({"title": title, "link": link, "published": pub, "source": source})
                if len(items) >= 12:
                    break
            return {"ok": True, "items": items, "fetched_at": now_iso()}
        except Exception as exc:                  # noqa: BLE001
            return {"ok": False, "error": "news service unavailable (%s)" % type(exc).__name__, "items": []}

    if fresh:
        return producer()
    return cached("news", 300, producer)


# --------------------------------------------------------------------------
# REQUEST HANDLER
# --------------------------------------------------------------------------
class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "DeepReefPortal/1.0"
    protocol_version = "HTTP/1.1"

    # ---------------- plumbing ----------------
    def log_message(self, fmt, *args):
        print("  [%s] %s" % (self.log_date_time_string(), fmt % args))

    def send_json(self, obj, status=200, cookie=None):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return {}
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise ValueError("payload too large")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:                          # noqa: BLE001
            raise ValueError("invalid JSON")

    def cookies(self):
        raw = self.headers.get("Cookie") or ""
        out = {}
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip()] = v.strip()
        return out

    def current_user(self):
        token = self.cookies().get("dr_session")
        if not token:
            return None
        with db() as conn:
            row = conn.execute(
                "SELECT u.id, u.username, u.role, u.email FROM sessions s "
                "JOIN users u ON u.id = s.user_id "
                "WHERE s.token = ? AND s.expires_at > ?", (token, time.time())).fetchone()
        return dict(row) if row else None

    def set_session(self, user_id):
        token = secrets.token_hex(32)
        exp = time.time() + SESSION_DAYS * 86400
        with db() as conn:
            conn.execute("INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                         (token, user_id, time.time(), exp))
        return "dr_session=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d" % (token, SESSION_DAYS * 86400)

    # ---------------- routing ----------------
    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def route(self, method):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query)
        try:
            if path.startswith("/api/"):
                self.api(method, path, query)
            else:
                self.static(path)
        except ValueError as exc:
            self.send_json({"ok": False, "error": str(exc)}, 400)
        except BrokenPipeError:
            pass
        except Exception as exc:                   # noqa: BLE001
            print("  [err]", type(exc).__name__, exc)
            self.send_json({"ok": False, "error": "server error"}, 500)

    # ---------------- static files ----------------
    def static(self, path):
        if path in ("/", ""):
            path = "/index.html"
        if path.startswith("/photos/"):
            base, folder = path[len("/photos/"):], PHOTO_DIR
        else:
            base, folder = path.lstrip("/"), ROOT
        full = os.path.realpath(os.path.join(folder, base))
        if not full.startswith(os.path.realpath(folder)) or not os.path.isfile(full):
            self.send_json({"ok": False, "error": "not found"}, 404)
            return
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as fh:
            body = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    # ---------------- API ----------------
    def api(self, method, path, query):
        # ---- account: sign up ----
        if path == "/api/signup" and method == "POST":
            data = self.read_json()
            username = (data.get("username") or "").strip()
            email = (data.get("email") or "").strip().lower()
            role = (data.get("role") or "").strip()
            password = data.get("password") or ""
            if not re.fullmatch(r"[A-Za-z0-9_.]{3,24}", username):
                return self.send_json({"ok": False, "error": "Username must be 3-24 letters, numbers, _ or ."}, 400)
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", email):
                return self.send_json({"ok": False, "error": "Please enter a valid e-mail address."}, 400)
            if role not in ("diver", "researcher"):
                return self.send_json({"ok": False, "error": "Choose a role: diver or researcher."}, 400)
            if len(password) < 8:
                return self.send_json({"ok": False, "error": "Password must be at least 8 characters."}, 400)
            with db() as conn:
                if conn.execute("SELECT 1 FROM users WHERE lower(username)=lower(?)", (username,)).fetchone():
                    return self.send_json({"ok": False, "error": "That username is already taken."}, 409)
                if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                    return self.send_json({"ok": False, "error": "An account with that e-mail already exists."}, 409)
                salt, digest = hash_password(password)
                cur = conn.execute(
                    "INSERT INTO users (username, email, role, pw_salt, pw_hash, verified, created_at) "
                    "VALUES (?,?,?,?,?,0,?)", (username, email, role, salt, digest, now_iso()))
                user_id = cur.lastrowid
            code = self.issue_otp(user_id)
            send_mail(email, "DeepReef verification code", "Your DeepReef verification code is %s (valid %d minutes)." % (code, OTP_MINUTES))
            print("  [otp] %s -> %s (%s)" % (username, code, role))
            return self.send_json({"ok": True, "username": username, "role": role,
                                   "demo_otp": code if DEMO_OTP else None,
                                   "expires_minutes": OTP_MINUTES})

        # ---- account: resend OTP ----
        if path == "/api/resend-otp" and method == "POST":
            data = self.read_json()
            username = (data.get("username") or "").strip()
            with db() as conn:
                row = conn.execute("SELECT id, email, verified FROM users WHERE lower(username)=lower(?)",
                                   (username,)).fetchone()
            if not row:
                return self.send_json({"ok": False, "error": "No account with that username."}, 404)
            if row["verified"]:
                return self.send_json({"ok": False, "error": "This account is already verified - please sign in."}, 400)
            code = self.issue_otp(row["id"])
            send_mail(row["email"], "DeepReef verification code", "Your code is %s." % code)
            print("  [otp] resend %s -> %s" % (username, code))
            return self.send_json({"ok": True, "demo_otp": code if DEMO_OTP else None})

        # ---- account: verify OTP ----
        if path == "/api/verify" and method == "POST":
            data = self.read_json()
            username = (data.get("username") or "").strip()
            code = (data.get("code") or "").strip()
            with db() as conn:
                user = conn.execute("SELECT id, role, verified FROM users WHERE lower(username)=lower(?)",
                                    (username,)).fetchone()
                if not user:
                    return self.send_json({"ok": False, "error": "No account with that username."}, 404)
                row = conn.execute(
                    "SELECT id FROM otps WHERE user_id=? AND code=? AND used=0 AND expires_at>? "
                    "ORDER BY id DESC LIMIT 1", (user["id"], code, time.time())).fetchone()
                if not row:
                    return self.send_json({"ok": False, "error": "That code is incorrect or has expired."}, 400)
                conn.execute("UPDATE otps SET used=1 WHERE id=?", (row["id"],))
                conn.execute("UPDATE users SET verified=1 WHERE id=?", (user["id"],))
            cookie = self.set_session(user["id"])
            return self.send_json({"ok": True, "role": user["role"], "redirect": self.home_for(user["role"])},
                                  cookie=cookie)

        # ---- account: login ----
        if path == "/api/login" and method == "POST":
            data = self.read_json()
            username = (data.get("username") or "").strip()
            password = data.get("password") or ""
            want_role = (data.get("role") or "").strip()
            with db() as conn:
                user = conn.execute(
                    "SELECT id, username, role, pw_salt, pw_hash, verified FROM users WHERE lower(username)=lower(?)",
                    (username,)).fetchone()
            if not user or not check_password(password, user["pw_salt"], user["pw_hash"]):
                return self.send_json({"ok": False, "error": "Incorrect username or password."}, 401)
            if not user["verified"]:
                return self.send_json({"ok": False, "error": "Your account is not verified yet.",
                                       "need_verify": True, "username": user["username"]}, 403)
            if want_role and want_role != user["role"]:
                return self.send_json({"ok": False, "error": "This account is registered as a %s, not a %s."
                                       % (user["role"], want_role)}, 403)
            cookie = self.set_session(user["id"])
            return self.send_json({"ok": True, "username": user["username"], "role": user["role"],
                                   "redirect": self.home_for(user["role"])}, cookie=cookie)

        # ---- account: logout / me ----
        if path == "/api/logout" and method == "POST":
            token = self.cookies().get("dr_session")
            if token:
                with db() as conn:
                    conn.execute("DELETE FROM sessions WHERE token=?", (token,))
            return self.send_json({"ok": True}, cookie="dr_session=; Path=/; Max-Age=0; SameSite=Lax")

        if path == "/api/me" and method == "GET":
            user = self.current_user()
            return self.send_json({"ok": bool(user), "user": user})

        # ---- reference data ----
        if path == "/api/sites" and method == "GET":
            return self.send_json({"ok": True, "sites": SITES})

        if path == "/api/sst" and method == "GET":
            site_id = (query.get("site") or [""])[0]
            return self.send_json(live_sst(site_id))

        if path == "/api/news" and method == "GET":
            fresh = bool(query.get("fresh"))
            return self.send_json(live_news(fresh=fresh))

        if path == "/api/stats" and method == "GET":
            with db() as conn:
                rows = conn.execute("SELECT label, COUNT(*) c FROM sightings GROUP BY label").fetchall()
                total = conn.execute("SELECT COUNT(*) c FROM sightings").fetchone()["c"]
                verified = conn.execute("SELECT COUNT(*) c FROM sightings WHERE verified=1").fetchone()["c"]
                users = conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
            counts = {r["label"] or "Unknown": r["c"] for r in rows}
            return self.send_json({"ok": True, "total": total, "verified": verified, "users": users,
                                   "counts": counts, "sites": len(SITES)})

        # ---- sightings ----
        if path == "/api/sightings" and method == "GET":
            user = self.current_user()
            if not user:
                return self.send_json({"ok": False, "error": "Please sign in."}, 401)
            with db() as conn:
                rows = conn.execute("SELECT * FROM sightings ORDER BY id DESC").fetchall()
            return self.send_json({"ok": True, "sightings": [dict(r) for r in rows]})

        if path == "/api/sightings" and method == "POST":
            user = self.current_user()
            if not user:
                return self.send_json({"ok": False, "error": "Please sign in to report a sighting."}, 401)
            if user["role"] != "diver":
                return self.send_json({"ok": False, "error": "Only diver accounts can submit sightings."}, 403)
            data = self.read_json()
            site = safe_site(data.get("site_id") or "")
            site_name = site["name"] if site else (data.get("site_name") or "Unknown site")
            lat = data.get("lat")
            lon = data.get("lon")
            if site:
                lat, lon = site["lat"], site["lon"]
            label = data.get("label") if data.get("label") in ("Healthy", "Stressed", "Bleached") else "Unclassified"
            try:
                confidence = float(data.get("confidence") or 0)
            except (TypeError, ValueError):
                confidence = 0.0
            notes = (data.get("notes") or "")[:1000]
            photo_name = None
            data_url = data.get("photo") or ""
            if data_url.startswith("data:image/"):
                try:
                    header, b64 = data_url.split(",", 1)
                    ext = "png" if "png" in header else "webp" if "webp" in header else "jpg"
                    raw = base64.b64decode(b64, validate=True)
                    if len(raw) > 6 * 1024 * 1024:
                        return self.send_json({"ok": False, "error": "Photo is too large (max ~6 MB)."}, 400)
                    photo_name = "%s.%s" % (uuid.uuid4().hex, ext)
                    with open(os.path.join(PHOTO_DIR, photo_name), "wb") as fh:
                        fh.write(raw)
                except (binascii.Error, ValueError):
                    return self.send_json({"ok": False, "error": "Photo could not be read."}, 400)
            with db() as conn:
                cur = conn.execute(
                    "INSERT INTO sightings (user_id, reporter, site_id, site_name, lat, lon, label, confidence,"
                    " notes, photo, verified, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,0,?)",
                    (user["id"], user["username"], site["id"] if site else None, site_name, lat, lon,
                     label, confidence, notes, photo_name, now_iso()))
                new_id = cur.lastrowid
            return self.send_json({"ok": True, "id": new_id})

        # ---- verify a sighting (researcher only) ----
        m = re.fullmatch(r"/api/sightings/(\d+)/verify", path)
        if m and method == "POST":
            user = self.current_user()
            if not user:
                return self.send_json({"ok": False, "error": "Please sign in."}, 401)
            if user["role"] != "researcher":
                return self.send_json({"ok": False, "error": "Only researchers can verify sightings."}, 403)
            sid = int(m.group(1))
            with db() as conn:
                cur = conn.execute("UPDATE sightings SET verified=1, verified_by=? WHERE id=?",
                                   (user["username"], sid))
                if cur.rowcount == 0:
                    return self.send_json({"ok": False, "error": "Sighting not found."}, 404)
            return self.send_json({"ok": True, "id": sid})

        # ---- CSV export (researcher only) ----
        if path == "/api/sightings.csv" and method == "GET":
            user = self.current_user()
            if not user or user["role"] != "researcher":
                return self.send_json({"ok": False, "error": "Researchers only."}, 403)
            with db() as conn:
                rows = conn.execute("SELECT id, created_at, reporter, site_name, lat, lon, label, confidence,"
                                    " verified, verified_by, notes, photo FROM sightings ORDER BY id").fetchall()
            lines = ["id,created_at,reporter,site,latitude,longitude,label,confidence,verified,verified_by,notes,photo"]
            for r in rows:
                vals = [r["id"], r["created_at"], r["reporter"], r["site_name"], r["lat"], r["lon"], r["label"],
                        r["confidence"], r["verified"], r["verified_by"] or "", (r["notes"] or "").replace("\n", " "),
                        r["photo"] or ""]
                lines.append(",".join('"%s"' % str(v).replace('"', '""') for v in vals))
            body = ("\r\n".join(lines) + "\r\n").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="deepreef_sightings.csv"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/health":
            return self.send_json({"ok": True, "time": now_iso()})

        return self.send_json({"ok": False, "error": "unknown endpoint"}, 404)

    # ---------------- small helpers ----------------
    def issue_otp(self, user_id):
        code = make_otp()
        with db() as conn:
            conn.execute("UPDATE otps SET used=1 WHERE user_id=? AND purpose='signup'", (user_id,))
            conn.execute("INSERT INTO otps (user_id, code, purpose, expires_at) VALUES (?,?,'signup',?)",
                         (user_id, code, time.time() + OTP_MINUTES * 60))
        return code

    @staticmethod
    def home_for(role):
        return "dashboard.html" if role == "researcher" else "report.html"


class ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    init_db()
    with ThreadingServer((HOST, PORT), Handler) as httpd:
        print("=" * 58)
        print("  DeepReef Portal running at  http://localhost:%d" % PORT)
        print("  Database: data/deepreef.db   Photos: data/photos/")
        print("  OTP mode: %s" % ("DEMO (code shown on screen)" if DEMO_OTP else "e-mail"))
        print("  Press Ctrl+C to stop")
        print("=" * 58)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
