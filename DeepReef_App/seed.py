"""Sample data for DeepReef.

On the first run (empty database) the server loads three demo accounts and a
set of example sightings, so the dashboard and map are never empty.

Demo accounts (all pre-verified):

    reef_diver      / reef12345      (diver)
    coral_watcher   / coral12345     (diver)
    dr_meera        / verify12345    (researcher)

Delete the data/ folder to start again, or run with DEEPREEF_SEED=0 to skip.
"""
import os
import shutil
import time
from datetime import datetime, timedelta, timezone

DEMO_USERS = [
    ("reef_diver", "reef@example.com", "diver", "reef12345"),
    ("coral_watcher", "coral@example.com", "diver", "coral12345"),
    ("dr_meera", "meera@example.com", "researcher", "verify12345"),
]

# (reporter, site_id, site_name, lat, lon, label, confidence, notes, days_ago, photo, verified_by)
DEMO_SIGHTINGS = [
    ("reef_diver", "kavaratti", "Kavaratti Atoll", 10.57, 72.64, "Bleached", 88,
     "Upper reef flat at 4 m: roughly a third of Acropora colonies fully white, the rest pale.",
     1, "sample_bleached.jpg", None),
    ("coral_watcher", "agatti", "Agatti Atoll", 10.85, 72.19, "Stressed", 76,
     "Branch tips paling on staghorn colonies, 6 m, good visibility.",
     2, "sample_stressed.jpg", "dr_meera"),
    ("reef_diver", "north_bay", "North Bay, Port Blair", 11.56, 92.73, "Healthy", 84,
     "Dense coral cover, many juvenile fish. No paling seen along the transect.",
     3, "sample_healthy_1.jpg", "dr_meera"),
    ("coral_watcher", "hare_island", "Hare Island, Gulf of Mannar", 8.75, 78.20, "Healthy", 81,
     "Good colour on massive Porites, some algal turf on the dead patches.",
     4, "sample_healthy_2.jpg", "dr_meera"),
    ("reef_diver", "netrani", "Netrani Island", 14.02, 74.33, "Healthy", 79,
     "Clear water, 12 m. Large school of fusiliers overhead.",
     5, None, None),
    ("coral_watcher", "bangaram", "Bangaram Atoll", 10.94, 72.28, "Bleached", 91,
     "Widespread paling on the lagoon side after two weeks of still, warm water.",
     6, "sample_bleached.jpg", "dr_meera"),
    ("reef_diver", "kadmat", "Kadmat Atoll", 11.22, 72.78, "Stressed", 72,
     "Partial paling on the shallowest bommies, 3 m.",
     7, "sample_stressed.jpg", None),
    ("coral_watcher", "narara", "Narara Reef, Gulf of Kachchh", 22.47, 69.08, "Healthy", 77,
     "Turbid water, coral cover on the artificial reefs looks good.",
     9, None, "dr_meera"),
    ("reef_diver", "agatti", "Agatti Atoll", 10.85, 72.19, "Healthy", 83,
     "Reference transect for comparison — colour normal for the season.",
     11, "sample_healthy_1.jpg", "dr_meera"),
    ("coral_watcher", "hare_island", "Hare Island, Gulf of Mannar", 8.75, 78.20, "Stressed", 68,
     "Sediment settling on the reef after heavy rain; some paling on the tips.",
     13, "sample_stressed.jpg", None),
]


def is_empty(db_path):
    import sqlite3
    if not os.path.exists(db_path):
        return True
    try:
        with sqlite3.connect(db_path) as conn:
            row = conn.execute("SELECT COUNT(*) FROM users").fetchone()
            return (row[0] if row else 0) == 0
    except Exception:                                  # noqa: BLE001
        return True


def seed_demo(db_path, hash_password, photo_dir, sample_dir):
    """Insert the demo accounts and sightings. Returns the number of sightings added."""
    import sqlite3

    if os.environ.get("DEEPREEF_SEED", "1") == "0":
        return 0
    if not is_empty(db_path):
        return 0

    os.makedirs(photo_dir, exist_ok=True)
    now = datetime.now(timezone.utc)
    user_ids = {}

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        for username, email, role, password in DEMO_USERS:
            salt, digest = hash_password(password)
            cur = conn.execute(
                "INSERT OR IGNORE INTO users (username, email, role, pw_salt, pw_hash, verified, created_at)"
                " VALUES (?,?,?,?,?,1,?)",
                (username, email, role, salt, digest,
                 now.strftime("%Y-%m-%d %H:%M UTC")))
            user_ids[username] = cur.lastrowid

        added = 0
        for (reporter, site_id, site_name, lat, lon, label, confidence,
             notes, days_ago, photo, verified_by) in DEMO_SIGHTINGS:
            photo_name = None
            if photo:
                src = os.path.join(sample_dir, photo)
                if os.path.isfile(src):
                    photo_name = "%s_%s" % (site_id, photo)
                    dst = os.path.join(photo_dir, photo_name)
                    if not os.path.exists(dst):
                        shutil.copyfile(src, dst)

            when = (now - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M UTC")
            conn.execute(
                "INSERT INTO sightings (user_id, reporter, site_id, site_name, lat, lon, label,"
                " confidence, notes, photo, verified, verified_by, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (user_ids.get(reporter, 1), reporter, site_id, site_name, lat, lon, label,
                 confidence, notes, photo_name, 1 if verified_by else 0, verified_by, when))
            added += 1
        conn.commit()

    print("  [seed] %d demo accounts and %d sample sightings loaded" % (len(DEMO_USERS), added))
    return added
