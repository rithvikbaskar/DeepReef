# DeepReef — mobile app (Python / Kivy)

A single Python application that does everything the website does:

* sign in, or create an account with OTP verification
* home screen with live sea temperature and coral headlines
* report a sighting using a photo from the phone
* researcher dashboard to verify records

It talks to the same backend as the website, so **start the server first**.

---

## Run it on a computer (Antigravity, VS Code, terminal)

1. Start the server, from the folder above this one:

   ```
   python server.py
   ```

2. Install the two dependencies (once):

   ```
   pip install -r requirements.txt
   ```

3. Start the app, from this `mobile` folder:

   ```
   python main.py
   ```

A phone-sized window opens. Sign in with a demo account:

| username | password | role |
|---|---|---|
| reef_diver | reef12345 | diver |
| coral_watcher | coral12345 | diver |
| dr_meera | verify12345 | researcher |

---

## Run it on an Android phone

### Option A — Buildozer (produces an APK)

On a Linux machine or WSL:

```
pip install buildozer cython
buildozer -v android debug
```

The APK lands in `bin/`. Copy it to the phone and install it. `buildozer.spec`
in this folder is already configured (INTERNET permission, portrait, SDK 33).

### Option B — Pydroid 3 (no build step)

Install Pydroid 3 on the phone, open `main.py` inside it, install the `kivy` and
`pillow` packages from Pydroid's pip menu, then press Run.

---

## Pointing the app at your server

The app defaults to `http://localhost:8000`, which works when the app and the
server run on the same computer.

On a phone, the phone must reach the computer:

1. Find the computer's local address, e.g. `192.168.1.5` (Windows: `ipconfig`).
2. In the app: **Server settings → Server address**, enter
   `http://192.168.1.5:8000`, press **Save**.
3. Keep both on the same Wi-Fi, and allow Python through the computer's firewall.

The setting is stored in `config.json` next to `main.py`.

---

## How the code is arranged

```
main.py        the whole app: API client, screens, classifier
deepreef.kv    the look of every screen (Kivy language)
config.json    the server address (created on first run)
icon.png       app icon used when building for Android
```

* `Api` — a small HTTP client using `urllib`, with a cookie jar for the session
* `LoginScreen`, `HomeScreen`, `ReportScreen`, `DashboardScreen`, `SettingsScreen`
* `classify_image()` — the same colour heuristic the website uses
* `run_async()` — runs network calls on a background thread so the UI stays smooth

Nothing else needs installing, and no API keys are used.
