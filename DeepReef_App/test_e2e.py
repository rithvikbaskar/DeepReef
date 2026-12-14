"""End-to-end test of the DeepReef portal backend (runs a real server in-process)."""
import json
import os
import shutil
import tempfile
import threading
import urllib.request
import urllib.error
import http.cookiejar
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

TMP = tempfile.mkdtemp(prefix="dr_test_")
server.DB_PATH = os.path.join(TMP, "test.db")
server.PHOTO_DIR = os.path.join(TMP, "photos")
server.DATA_DIR = TMP
os.makedirs(server.PHOTO_DIR, exist_ok=True)
server.init_db(seed=False)   # the tests start from an empty database

PORT = 8099
httpd = server.ThreadingServer(("", PORT), server.Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
BASE = "http://localhost:%d" % PORT

results = []


def check(name, cond, extra=""):
    results.append((name, bool(cond), extra))
    print(("  PASS  " if cond else "  FAIL  ") + name + (("  -> " + str(extra)) if extra and not cond else ""))


def client():
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)), jar


def get(op, path):
    try:
        with op.open(BASE + path, timeout=20) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def post(op, path, payload):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with op.open(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except Exception:
            return e.code, {}


# 1x1 white PNG
PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
       "/x8AAwMCAO+ip1sAAAAASUVORK5CYII=")

print("\n--- static + reference ---")
code, body, _ = get(client()[0], "/")
check("GET / serves the home page", code == 200 and b"DeepReef" in body, code)
code, body, _ = get(client()[0], "/css/style.css")
check("GET /css/style.css", code == 200 and b"--accent" in body, code)
code, body, _ = get(client()[0], "/js/common.js")
check("GET /js/common.js", code == 200, code)
code, body, _ = get(client()[0], "/api/sites")
check("GET /api/sites returns 8 Indian reefs", code == 200 and len(json.loads(body)["sites"]) == 8, code)
code, body, _ = get(client()[0], "/../../etc/passwd")
check("path traversal blocked", code in (400, 404), code)

print("\n--- login required for records ---")
anon, _ = client()
code, body, _ = get(anon, "/api/sightings")
check("reading records requires login", code == 401, code)
code, res = post(anon, "/api/sightings", {"site_id": "agatti", "label": "Healthy",
                                          "confidence": 70, "photo": PNG})
check("uploading a record requires login", code == 401, res)

print("\n--- diver: signup -> OTP -> login ---")
diver, diver_jar = client()
code, res = post(diver, "/api/signup", {"username": "rithvik", "email": "rithvik@example.com",
                                        "role": "diver", "password": "reefpass123"})
check("signup accepted", code == 200 and res.get("ok"), res)
otp = res.get("demo_otp")
check("OTP issued (demo mode)", bool(otp) and len(otp) == 6, otp)

code, res = post(diver, "/api/login", {"username": "rithvik", "password": "reefpass123"})
check("login blocked before verification", code == 403 and res.get("need_verify"), res)

code, res = post(diver, "/api/verify", {"username": "rithvik", "code": "000000" if otp != "000000" else "111111"})
check("wrong OTP rejected", code == 400, res)

code, res = post(diver, "/api/verify", {"username": "rithvik", "code": otp})
check("correct OTP verifies + sets session", code == 200 and res.get("role") == "diver", res)
check("session cookie stored", any(c.name == "dr_session" for c in diver_jar), [c.name for c in diver_jar])

code, res = post(diver, "/api/signup", {"username": "rithvik", "email": "other@example.com",
                                        "role": "diver", "password": "reefpass123"})
check("duplicate username rejected", code == 409, res)
code, res = post(diver, "/api/signup", {"username": "short", "email": "bad", "role": "diver", "password": "x"})
check("invalid input rejected", code == 400, res)

print("\n--- diver: submit a sighting ---")
code, res = post(diver, "/api/sightings", {"site_id": "agatti", "label": "Bleached",
                                           "confidence": 82, "notes": "Pale colony at 6 m", "photo": PNG})
check("sighting saved", code == 200 and res.get("id"), res)
sight_id = res.get("id")

code, body, _ = get(diver, "/api/sightings")
rows = json.loads(body).get("sightings", [])
check("sighting listed", code == 200 and len(rows) == 1, rows)
check("site coordinates resolved from site id", rows and abs(rows[0]["lat"] - 10.85) < 0.01, rows and rows[0]["lat"])
photo = rows[0]["photo"] if rows else None
code, body, _ = get(diver, "/photos/" + (photo or "missing.jpg"))
check("uploaded photo served", code == 200 and body[:4] == b"\x89PNG", code)

code, res = post(diver, "/api/sightings/" + str(sight_id) + "/verify", {})
check("diver cannot verify (role gate)", code == 403, res)

print("\n--- researcher: verify + export ---")
resr, res_jar = client()
code, res = post(resr, "/api/signup", {"username": "vasundhara", "email": "guide@example.com",
                                       "role": "researcher", "password": "coralpass99"})
otp2 = res.get("demo_otp")
code, res = post(resr, "/api/verify", {"username": "vasundhara", "code": otp2})
check("researcher verified", code == 200 and res.get("role") == "researcher", res)
check("researcher redirects to dashboard", res.get("redirect") == "dashboard.html", res)

code, res = post(resr, "/api/sightings/" + str(sight_id) + "/verify", {})
check("researcher can verify", code == 200, res)

code, body, _ = get(resr, "/api/sightings")
row = json.loads(body)["sightings"][0]
check("record marked verified with verifier name", row["verified"] == 1 and row["verified_by"] == "vasundhara", row)

code, body, _ = get(resr, "/api/sightings.csv")
check("CSV export for researcher", code == 200 and b"site,latitude" in body, code)
code, body, _ = get(diver, "/api/sightings.csv")
check("CSV blocked for diver", code == 403, code)

code, body, _ = get(client()[0], "/api/stats")
stats = json.loads(body)
check("stats reflect the record", stats["total"] == 1 and stats["verified"] == 1 and stats["users"] == 2, stats)

code, res = post(resr, "/api/sightings", {"site_id": "netrani", "label": "Healthy",
                                          "confidence": 70, "notes": "x", "photo": PNG})
check("researcher cannot submit a sighting (diver-only)", code == 403, res)

print("\n--- role mismatch + logout ---")
code, res = post(diver, "/api/login", {"username": "rithvik", "password": "reefpass123", "role": "researcher"})
check("diver cannot sign in as researcher", code == 403, res)
code, res = post(diver, "/api/login", {"username": "rithvik", "password": "wrongpass"})
check("wrong password rejected", code == 401, res)

code, res = post(diver, "/api/logout", {})
code, res, _ = get(diver, "/api/me")
check("logout clears the session", json.loads(res)["ok"] is False, res)

print("\n--- live data services ---")
code, body, _ = get(client()[0], "/api/news")
news = json.loads(body)
check("news endpoint responds (ok or graceful failure)",
      code == 200 and ("items" in news), {k: news.get(k) for k in ("ok", "error")})
if news.get("ok"):
    check("news contains real headlines", len(news["items"]) > 0, len(news.get("items", [])))

code, body, _ = get(client()[0], "/api/sst?site=agatti")
sst = json.loads(body)
check("sst endpoint responds gracefully", code == 200 and "ok" in sst, {k: sst.get(k) for k in ("ok", "error", "sst")})
if sst.get("ok"):
    check("sst includes stress classification", sst.get("stress") and sst.get("tone"), sst.get("stress"))

print("\n" + "=" * 52)
passed = sum(1 for _, ok, _ in results if ok)
print("  %d / %d checks passed" % (passed, len(results)))
print("=" * 52)
for name, ok, extra in results:
    if not ok:
        print("  FAILED:", name, extra)

httpd.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if passed == len(results) else 1)
