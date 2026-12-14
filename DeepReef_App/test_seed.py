"""Check that the sample data loads on a fresh database."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402
import seed    # noqa: E402

tmp = tempfile.mkdtemp(prefix="dr_seed_")
server.DB_PATH = os.path.join(tmp, "s.db")
server.PHOTO_DIR = os.path.join(tmp, "photos")
server.DATA_DIR = tmp
os.makedirs(server.PHOTO_DIR, exist_ok=True)

server.init_db()          # seeds on an empty database

import sqlite3
with sqlite3.connect(server.DB_PATH) as conn:
    users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    rows = conn.execute("SELECT COUNT(*) FROM sightings").fetchone()[0]
    verified = conn.execute("SELECT COUNT(*) FROM sightings WHERE verified=1").fetchone()[0]
    photos = conn.execute("SELECT COUNT(*) FROM sightings WHERE photo IS NOT NULL").fetchone()[0]

print("  users:", users, "| sightings:", rows, "| verified:", verified, "| with photos:", photos)
ok = users == 3 and rows == 10 and verified > 0 and photos > 0

# seeding again must not duplicate
server.init_db()
with sqlite3.connect(server.DB_PATH) as conn:
    again = conn.execute("SELECT COUNT(*) FROM sightings").fetchone()[0]
print("  after a second start:", again, "sightings")
ok = ok and again == 10

print("  PASS  sample data seeds once" if ok else "  FAIL  sample data")
sys.exit(0 if ok else 1)
