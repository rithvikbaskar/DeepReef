# DeepReef Portal

A multi-page web application for coral reef monitoring in India: formal
reference material on coral bleaching and coral restoration, live sea-temperature
conditions and news, and a complete account system with photograph-based
sightings that researchers verify.

**Student:** Rithvik Basker — Dept. of AIML, Dr. N.G.P. Arts and Science College, Coimbatore.

---

## 1. Run it

Requires **Python 3.8 or newer** and nothing else — the server uses only the
standard library.

```
python server.py
```

The site opens at **http://localhost:8000**. On Windows, if `python` is not
recognised, use `py server.py`, or double-click **run_windows.bat**.

In VS Code: open this folder, press **F5** (the run configuration is included),
or open a terminal and run `python server.py`.

To use a different port: `python server.py 3000`.

---

## 2. Accounts

| Action | Where |
|---|---|
| Sign in **or** create an account | One account page (`login.html`) — choose Diver or Researcher at the top, then sign in, or switch to "Create an account" on the same page |
| Sign out | **Logout** (appears in the menu once signed in) |

The menu's "Diver Login", "Researcher Login" and "Create Diver / Researcher Account"
entries all open that same page, pre-selected to the right role and mode.

Registration works like this:

1. You choose a username, e-mail, role and password (minimum 8 characters).
2. The server creates the account as **unverified** and issues a six-digit code.
3. You enter the code; only then does the account become active and a session start.
4. Passwords are stored as PBKDF2-SHA256 hashes with a per-user salt — never in plain text.

**About the OTP:** no e-mail service is configured on this machine, so the code
is displayed on the verification screen and printed in the terminal. This is
deliberate "demo mode" so the flow is testable offline. To send real e-mail,
open `server.py`, set `DEMO_OTP = False` and fill in the `SMTP_*` values
(for example a Gmail app password). Nothing else needs to change.

Roles are enforced on the server, not just in the interface:

| | Diver | Researcher |
|---|---|---|
| Report a sighting (page + API) | yes, once signed in | no — sent to the dashboard |
| Researcher dashboard | no — sent to reporting | yes |
| Verify records | no | yes |
| CSV export | no | yes |

After signing in, the app sends you to your own section, and the menu only shows the
entries that belong to your role.

**Nothing can be uploaded or read without an account.** A signed-out visitor to the report
page sees a sign-in notice and the form is locked; the API answers 401 for both uploading
and listing records, so the rule holds even if someone calls the endpoints directly.

---

## 3. What the site contains

Layout follows a classic conservation-site pattern: a photographic hero with the title
over it, a top navigation bar, centred section headings and a contact footer.

Two themes: **light** (daylight water) and **dark** (deep water), switched with the button
in the header. The choice is remembered, and the first visit follows the operating
system's light/dark setting. Both themes use the photograph in `assets/hero.jpg`.

| Page | Purpose |
|---|---|
| `index.html` | Live reef pulse (sea-surface temperature per site), a news ticker, the latest headlines, statistics and quick actions |
| `news.html` | Full news feed with refresh and auto-update |
| `report.html` | Diver workflow: choose site, upload photograph, automatic indicative classification, field notes, submit |
| `dashboard.html` | Researcher workflow: statistics, map of records, verification buttons, CSV export |
| `login.html`, `signup.html` | Accounts, with OTP verification |

The hamburger menu (three lines, top right) opens the navigation drawer on every page.

### Ambient reef and interaction

Every page has a quiet underwater layer behind the content: fish drifting across the
page, coral fronds along the bottom edge and slow bubbles. It is drawn on a canvas
at low opacity so the text stays readable.

- **Your pointer is a shark everywhere** — the native cursor is hidden on every page and the
  shark follows your mouse instead. The fish scatter from it and it eats any fish it catches
  (they respawn from the edges). Clicks, typing, links and menus all work normally: the shark
  is drawn on a transparent layer that ignores the pointer.
- **Click anywhere in the water** and a burst of bubbles rises where you clicked.
- **Scroll** and sections fade in; the statistics on the home and dashboard pages count up.
- **Cards lift** slightly on hover.
- **Motion on/off** — a small button at the bottom right stops or restarts every
  animation. The choice is remembered, and the site also respects the operating
  system's "reduce motion" setting.

---

## 4. Live data — what is real and what is not

- **Sea-surface temperature** is fetched live from the Open-Meteo Marine API for
  each of the eight reef sites. It is compared with an approximate summer
  maximum to give an *indicative* thermal-stress reading (No stress / Watch /
  Warning / Alert Level 1 / Alert Level 2). This is a simplified indicator, not
  an official alert — INCOIS and NOAA Coral Reef Watch issue those.
- **News headlines** come from Google News RSS, fetched by the server (which is
  why there are no CORS problems), trimmed to short titles and cached for 5 minutes.
  The home page refreshes them automatically every 5 minutes, whenever you return to the
  tab, and on demand with the **↻ Refresh** button (which bypasses the cache).
- The home page refreshes both every 10 minutes.
- If the machine is offline, both sections degrade gracefully: the news list
  says it is unavailable, and the temperature cards fall back to the reference
  summer maximum, clearly labelled as such. The science pages work fully offline.
- **The classifier** in `report.html` is a colour/texture heuristic (pale,
  low-saturation images read as bleached). It is clearly labelled as indicative.
  Replacing it with a trained CNN changes only the classification step — the
  record format, storage and dashboard stay the same.

---

## 5. Project structure

```
DeepReef_Portal/
├── server.py            # whole backend: static files, API, SQLite, sessions, OTP
├── index.html           # home: live conditions, news, statistics
├── bleaching.html       # coral bleaching briefing
├── restoration.html     # coral restoration briefing
├── report.html          # submit a sighting
├── dashboard.html       # researcher verification dashboard
├── login.html           # account page: sign in OR create account, with OTP
├── signup.html          # legacy link — redirects to login.html?mode=signup
├── css/style.css        # design system
├── js/
│   ├── aquarium.js      # ambient fish, coral, bubbles + shark cursor
│   ├── common.js        # drawer menu, session, reveal, count-up, helpers
│   ├── home.js          # live conditions, news, stats
│   ├── auth.js          # login + signup + OTP
│   ├── report.js        # photo handling, classifier, submit
│   └── dashboard.js     # table, verification, map, export
├── test_e2e.py          # 31 automated end-to-end checks (optional)
├── run_windows.bat      # double-click launcher for Windows
├── .vscode/launch.json  # F5 run configuration
└── README.md
```

Runtime files created on first run: `data/deepreef.db` (SQLite database) and
`data/photos/` (uploaded photographs).

---

## 6. Data and reset

All records live in `data/deepreef.db`. To start fresh, stop the server and
delete the `data` folder — it is recreated on the next run. To keep a copy of
the records, sign in as a researcher and use **Export CSV** first.

API summary (all JSON, same origin):

```
POST /api/signup            {username, email, role, password}
POST /api/verify            {username, code}
POST /api/resend-otp        {username}
POST /api/login             {username, password, role?}
POST /api/logout
GET  /api/me
GET  /api/sites             eight Indian reef sites
GET  /api/sst?site=<id>     live sea temperature + indicative stress
GET  /api/news              live coral headlines
GET  /api/stats             counts for the home page
GET  /api/sightings         (signed in)
POST /api/sightings         (signed in) {site_id, label, confidence, notes, photo}
POST /api/sightings/<id>/verify   (researcher)
GET  /api/sightings.csv     (researcher)
```

---

## 7. Testing

```
python test_e2e.py
```

Runs the server in-process against a temporary database and checks 31
behaviours: sign-up, OTP issue and rejection, verification, session cookies,
role gating in both directions, photo upload and serving, verification, CSV
export, statistics, logout, path-traversal protection, and the live endpoints.

---

## 8. Before you rely on this for real data

This is a working model, not a hardened deployment. For production use:

- Serve over HTTPS (a reverse proxy such as nginx or Caddy), not plain HTTP.
- Turn off `DEMO_OTP` and configure SMTP so codes are mailed, not displayed.
- Move from SQLite to a managed database if several people will use it at once.
- Add rate limiting on login and OTP endpoints, and password reset by e-mail.
- Take backups of `data/` (or the database) on a schedule.
- Obtain the required permits before encouraging any field restoration activity;
  Indian reefs are protected under the Wildlife (Protection) Act and coastal
  regulation rules.

---

## 9. Sources used for the reference pages

- NOAA Coral Reef Watch — global bleaching status; 5 km HotSpot / DHW / Bleaching
  Alert Area products.
- NOAA NESDIS — "World's fourth mass coral bleaching event likely ended in 2025" (June 2026).
- GCRMN — statement on the fourth global event (2026).
- Ministry of Earth Sciences / PIB — Lok Sabha reply on the fourth global
  bleaching event (December 2024): region-wise bleaching and recovery, INCOIS and
  NCCR roles, coral translocation figures.
- Mongabay India — "How are degraded coral reefs restored in India?" (May 2026):
  reef area by region, Gulf of Mannar programme figures, Kavaratti nursery
  results, Mithapur outcomes.
- Journal of Threatened Taxa (2024) — Kavaratti coral nursery study.
