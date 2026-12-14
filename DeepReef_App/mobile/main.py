"""
DeepReef — mobile application (Python + Kivy)
=============================================

The same features as the website, in one Python app:
    * sign in / create an account (with OTP verification)
    * home screen with live sea temperature and coral headlines
    * report a sighting with a photograph from the phone
    * researcher dashboard to verify records

It talks to the DeepReef server (server.py in the web folder), so start that
first:

        python server.py          # in the web folder

Then run this app:

        python main.py            # desktop / Antigravity / VS Code

On Android, build it with Buildozer (see README_MOBILE.md).

Demo accounts loaded by the server:
        reef_diver    / reef12345      (diver)
        coral_watcher / coral12345     (diver)
        dr_meera      / verify12345    (researcher)
"""
import base64
import http.cookiejar
import io
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request

from kivy.app import App
from kivy.clock import Clock
from kivy.properties import BooleanProperty, ListProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen, ScreenManager

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
DEFAULT_CONFIG = {"base_url": "http://localhost:8000"}


# ----------------------------------------------------------------------------
# configuration
# ----------------------------------------------------------------------------
def load_config():
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as fh:
                data = json.load(fh)
            if data.get("base_url"):
                return data
        except Exception:                      # noqa: BLE001
            pass
    return dict(DEFAULT_CONFIG)


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2)
    except Exception:                          # noqa: BLE001
        pass


# ----------------------------------------------------------------------------
# API client — plain urllib, so there is nothing extra to install
# ----------------------------------------------------------------------------
class ApiError(Exception):
    pass


class Api:
    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))
        self.user = None

    def _request(self, path, method="GET", payload=None, timeout=20):
        url = self.base_url + path
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                body = resp.read()
        except urllib.error.HTTPError as exc:
            body = exc.read()
            try:
                info = json.loads(body)
            except Exception:                  # noqa: BLE001
                raise ApiError("Server error (%s)" % exc.code)
            raise ApiError(info.get("error") or "Request failed")
        except urllib.error.URLError as exc:
            raise ApiError("Cannot reach the server — is server.py running? (%s)" % exc.reason)
        except Exception as exc:               # noqa: BLE001
            raise ApiError("Network error: %s" % exc)

        try:
            return json.loads(body)
        except Exception:                      # noqa: BLE001
            raise ApiError("Unexpected reply from the server")

    # -- account -------------------------------------------------------------
    def me(self):
        res = self._request("/api/me")
        self.user = res.get("user") if res.get("ok") else None
        return self.user

    def login(self, username, password, role):
        res = self._request("/api/login", "POST",
                            {"username": username, "password": password, "role": role})
        self.user = {"username": res["username"], "role": res["role"]}
        return res

    def signup(self, username, email, role, password):
        return self._request("/api/signup", "POST",
                             {"username": username, "email": email,
                              "role": role, "password": password})

    def verify(self, username, code):
        res = self._request("/api/verify", "POST", {"username": username, "code": code})
        self.user = {"username": username, "role": res.get("role")}
        return res

    def logout(self):
        self._request("/api/logout", "POST", {})
        self.user = None

    # -- data ----------------------------------------------------------------
    def sites(self):
        return self._request("/api/sites").get("sites", [])

    def sst(self, site_id):
        return self._request("/api/sst?site=" + urllib.parse.quote(site_id))

    def news(self, fresh=False):
        return self._request("/api/news" + ("?fresh=1" if fresh else ""))

    def stats(self):
        return self._request("/api/stats")

    def sightings(self):
        return self._request("/api/sightings").get("sightings", [])

    def add_sighting(self, site_id, label, confidence, notes, photo_b64):
        return self._request("/api/sightings", "POST",
                             {"site_id": site_id, "label": label, "confidence": confidence,
                              "notes": notes, "photo": photo_b64})

    def verify_sighting(self, sid):
        return self._request("/api/sightings/%d/verify" % sid, "POST", {})


# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------
def classify_image(path):
    """Same colour heuristic as the website: pale + unsaturated reads as bleached."""
    try:
        from PIL import Image
    except Exception:                          # noqa: BLE001
        return "Unclassified", 0
    try:
        img = Image.open(path).convert("RGB")
    except Exception:                          # noqa: BLE001
        return "Unclassified", 0
    img.thumbnail((160, 160))
    pixels = list(img.getdata())
    n = sum_v = sum_s = pale = 0.0
    for r, g, b in pixels:
        r, g, b = r / 255.0, g / 255.0, b / 255.0
        mx, mn = max(r, g, b), min(r, g, b)
        if mx < 0.15:
            continue
        s = 0 if mx == 0 else (mx - mn) / mx
        n += 1
        sum_v += mx
        sum_s += s
        if mx > 0.72 and s < 0.22:
            pale += 1
    if not n:
        return "Unclassified", 0
    mean_v, mean_s, pale_share = sum_v / n, sum_s / n, pale / n
    if mean_v > 0.68 and (mean_s < 0.28 or pale_share > 0.22):
        return "Bleached", int(min(95, 68 + (0.30 - mean_s) * 120 + pale_share * 40))
    if mean_v > 0.58 and mean_s < 0.40:
        return "Stressed", int(min(90, 62 + (0.42 - mean_s) * 110))
    return "Healthy", int(min(95, 70 + mean_s * 70))


def file_to_data_url(path, max_side=1000):
    from PIL import Image
    img = Image.open(path).convert("RGB")
    scale = min(1.0, max_side / max(img.size))
    if scale < 1.0:
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def run_async(fn, on_done=None, on_error=None):
    """Run a network call off the UI thread and report back on it."""
    def worker():
        try:
            result = fn()
        except Exception as exc:               # noqa: BLE001
            if on_error:
                Clock.schedule_once(lambda *_: on_error(str(exc)), 0)
            return
        if on_done:
            Clock.schedule_once(lambda *_: on_done(result), 0)

    threading.Thread(target=worker, daemon=True).start()


# ----------------------------------------------------------------------------
# screens
# ----------------------------------------------------------------------------
class LoginScreen(Screen):
    busy = BooleanProperty(False)
    message = StringProperty("")
    mode = StringProperty("signin")     # signin | signup | otp
    pending_user = StringProperty("")

    # small helpers so the code reads plainly
    def text_of(self, key):
        return self.ids[key].ids.inp.text

    def spinner_of(self, key):
        return self.ids[key].ids.spin.text

    def do_login(self):
        username = self.text_of("username").strip()
        password = self.text_of("password")
        role = self.spinner_of("role")
        if not username or not password:
            self.message = "Enter your username and password."
            return
        self.busy = True
        self.message = "Signing in…"
        api = App.get_running_app().api

        def done(res):
            self.busy = False
            self.message = ""
            App.get_running_app().on_signed_in(res.get("role"))

        def fail(msg):
            self.busy = False
            self.message = msg

        run_async(lambda: api.login(username, password, role), done, fail)

    def do_signup(self):
        username = self.text_of("su_username").strip()
        email = self.text_of("su_email").strip()
        password = self.text_of("su_password")
        role = self.spinner_of("su_role")
        if not username or not email or len(password) < 8:
            self.message = "Fill in username, e-mail and a password of 8+ characters."
            return
        self.busy = True
        self.message = "Creating account…"
        api = App.get_running_app().api

        def done(res):
            self.busy = False
            self.pending_user = res["username"]
            self.mode = "otp"
            otp = res.get("demo_otp")
            self.message = ("Demo code: %s" % otp) if otp else "Code sent by e-mail."
            if otp:
                self.ids.otp.ids.inp.text = otp

        def fail(msg):
            self.busy = False
            self.message = msg

        run_async(lambda: api.signup(username, email, role, password), done, fail)

    def do_verify(self):
        code = self.text_of("otp").strip()
        if len(code) != 6:
            self.message = "Enter the six-digit code."
            return
        self.busy = True
        api = App.get_running_app().api

        def done(res):
            self.busy = False
            self.message = ""
            App.get_running_app().on_signed_in(res.get("role"))

        def fail(msg):
            self.busy = False
            self.message = msg

        run_async(lambda: api.verify(self.pending_user, code), done, fail)


class HomeScreen(Screen):
    conditions = ListProperty([])
    headlines = ListProperty([])
    conditions_data = ListProperty([])
    headlines_data = ListProperty([])
    greeting = StringProperty("")
    status = StringProperty("")

    def on_pre_enter(self, *_):
        api = App.get_running_app().api
        if api.user:
            self.greeting = "Signed in as %s (%s)" % (api.user["username"], api.user["role"])
        else:
            self.greeting = "Not signed in — sign in to report sightings"
        self.load()

    def load(self):
        api = App.get_running_app().api
        self.status = "Loading…"

        def fetch():
            sites = api.sites()
            rows = []
            for site in sites:
                data = api.sst(site["id"])
                if data.get("ok"):
                    rows.append({"name": site["name"], "region": site["region"],
                                 "temp": "%.1f °C" % data["sst"], "stress": data.get("stress", "")})
                else:
                    rows.append({"name": site["name"], "region": site["region"],
                                 "temp": "—", "stress": "no live reading"})
            news = api.news()
            return rows, news.get("items", [])[:6]

        def done(result):
            self.conditions, self.headlines = result
            self.conditions_data = [{
                "text": "%s  ·  %s\n%s   %s" % (c["name"], c["region"], c["temp"], c["stress"]),
                "font_size": "12sp", "color": (0.08, 0.18, 0.24, 1), "halign": "left",
                "text_size": (400, None), "size_hint_y": None, "height": 46,
            } for c in self.conditions]
            self.headlines_data = [{
                "text": h.get("title", ""),
                "font_size": "11sp", "color": (0.10, 0.22, 0.28, 1), "halign": "left",
                "text_size": (400, None), "size_hint_y": None, "height": 56,
            } for h in self.headlines]
            self.status = "Updated"

        def fail(msg):
            self.status = "Offline"
            self.greeting = msg

        run_async(fetch, done, fail)


class ReportScreen(Screen):
    sites = ListProperty([])
    site_names = ListProperty([])
    photo_path = StringProperty("")
    photo_name = StringProperty("")
    label = StringProperty("—")
    confidence = StringProperty("")
    message = StringProperty("")
    busy = BooleanProperty(False)

    def on_pre_enter(self, *_):
        if self.sites:
            return
        api = App.get_running_app().api

        def done(rows):
            self.sites = rows
            self.site_names = ["%s — %s" % (s["name"], s["region"]) for s in rows]

        run_async(api.sites, done, lambda m: setattr(self, "message", m))

    def choose_photo(self):
        content = BoxLayout(orientation="vertical", spacing=6, padding=6)
        chooser = FileChooserListView(path=os.path.expanduser("~"),
                                      filters=["*.jpg", "*.jpeg", "*.png"])
        content.add_widget(chooser)
        row = BoxLayout(size_hint_y=None, height=48, spacing=6)
        cancel = Button(text="Cancel")
        pick = Button(text="Use photo")
        row.add_widget(cancel)
        row.add_widget(pick)
        content.add_widget(row)
        popup = Popup(title="Choose a photograph", content=content, size_hint=(0.95, 0.9))

        def take(*_):
            if chooser.selection:
                self.set_photo(chooser.selection[0])
            popup.dismiss()

        pick.bind(on_release=take)
        cancel.bind(on_release=lambda *_: popup.dismiss())
        popup.open()

    def set_photo(self, path):
        self.photo_path = path
        self.photo_name = os.path.basename(path)
        try:
            self.label, conf = classify_image(path)
            self.confidence = "%d%% confidence" % conf
        except Exception:                      # noqa: BLE001
            self.label, self.confidence = "Unclassified", ""

    def submit(self):
        api = App.get_running_app().api
        site_text = self.ids.site.ids.spin.text
        notes = self.ids.notes.ids.inp.text.strip()

        if not api.user:
            self.message = "Sign in first — only signed-in divers can report."
            return
        if api.user["role"] != "diver":
            self.message = "Only diver accounts can report sightings."
            return
        if site_text not in self.site_names:
            self.message = "Choose the reef site."
            return
        if not self.photo_path:
            self.message = "Add a photograph."
            return

        site = self.sites[self.site_names.index(site_text)]
        confidence = 0
        if self.confidence:
            try:
                confidence = int(self.confidence.split("%")[0])
            except ValueError:
                confidence = 0

        self.busy = True
        self.message = "Uploading…"

        def work():
            payload = file_to_data_url(self.photo_path)
            return api.add_sighting(site["id"], self.label, confidence, notes, payload)

        def done(res):
            self.busy = False
            self.message = "Saved as record #%s — awaiting verification." % res.get("id")
            self.ids.notes.ids.inp.text = ""
            self.photo_path = ""
            self.photo_name = ""
            self.label = "—"
            self.confidence = ""

        def fail(msg):
            self.busy = False
            self.message = msg

        run_async(work, done, fail)


class DashboardScreen(Screen):
    rows = ListProperty([])
    rows_data = ListProperty([])
    status = StringProperty("")

    def on_pre_enter(self, *_):
        self.load()

    def load(self):
        api = App.get_running_app().api
        if not api.user:
            self.status = "Sign in as a researcher to see records."
            self.rows, self.rows_data = [], []
            return
        if api.user["role"] != "researcher":
            self.status = "This screen is for researcher accounts."
            self.rows, self.rows_data = [], []
            return
        self.status = "Loading records…"

        def done(rows):
            self.rows = rows
            self.rows_data = [{
                "sid": str(r["id"]), "site": r.get("site_name") or "—",
                "label": r.get("label") or "—",
                "confidence": "%d%%" % (r.get("confidence") or 0),
                "reporter": r.get("reporter") or "",
                "verified": "Verified" if r.get("verified") else "Pending",
                "screen": self,
            } for r in rows]
            self.status = "%d records" % len(rows)

        run_async(api.sightings, done, lambda m: setattr(self, "status", m))

    def verify(self, sid):
        api = App.get_running_app().api

        def done(_res):
            self.load()

        run_async(lambda: api.verify_sighting(int(sid)), done,
                  lambda m: setattr(self, "status", m))


class SettingsScreen(Screen):
    message = StringProperty("")

    def on_pre_enter(self, *_):
        self.ids.base_url.ids.inp.text = App.get_running_app().api.base_url

    def save(self):
        url = self.ids.base_url.ids.inp.text.strip().rstrip("/")
        if not url.startswith("http"):
            self.message = "The address should start with http://"
            return
        app = App.get_running_app()
        app.api = Api(url)
        save_config({"base_url": url})
        self.message = "Saved. Sign in again if needed."


# ----------------------------------------------------------------------------
# app
# ----------------------------------------------------------------------------
class DeepReefApp(App):
    title = "DeepReef"

    def build(self):
        self.api = Api(load_config()["base_url"])
        self.sm = ScreenManager()
        for cls, name in ((LoginScreen, "login"), (HomeScreen, "home"),
                          (ReportScreen, "report"), (DashboardScreen, "dashboard"),
                          (SettingsScreen, "settings")):
            self.sm.add_widget(cls(name=name))
        return self.sm

    def on_signed_in(self, role):
        """After login: researchers land on the dashboard, divers on home."""
        self.sm.current = "dashboard" if role == "researcher" else "home"

    def do_logout(self):
        run_async(self.api.logout,
                  lambda _r: setattr(self.sm, "current", "login"),
                  lambda _m: setattr(self.sm, "current", "login"))

    def go(self, screen):
        self.sm.current = screen


if __name__ == "__main__":
    DeepReefApp().run()
