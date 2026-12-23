"""The Infinity tab against a fake Identity Provider and server directory: no real account, no outside service."""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DEVICE_KEY = "d.0a0a0a0a." + "1b" * 16


def ticket_for(seat, name="Kart_1"):
    """A seat ticket as the server signs it: prefix, the claims (base64url JSON) and the signature (here the seat)."""
    claims = base64.urlsafe_b64encode(json.dumps({"v": 1, "name": name}).encode()).rstrip(b"=").decode()
    return f"dkm1.{claims}.{seat}"
TOOLS = Path(os.environ.get("MK8_NATIVE_TOOLS") or ROOT / "local/native-tools")
# Stands in for the game: says what it was told, then runs until the test ends it.
GAME = """
use std::{env, fs, path::Path, thread, time::Duration};
fn main() {
    let keys = ["RECOMP_NET_BACKEND", "RECOMP_INFINITY_SERVER", "RECOMP_INFINITY_NAME", "RECOMP_NET_TLS_CA",
        "RECOMP_NET_ID_TOKEN_FILE", "RECOMP_INFINITY_FRIENDS", "RECOMP_INFINITY_SHOWN",
        "RECOMP_INFINITY_STATUS", "RECOMP_INFINITY_RACE", "SteamAppId", "SteamGameId",
        "ENABLE_VK_LAYER_VALVE_steam_fossilize_1", "DISABLE_VK_LAYER_VALVE_steam_fossilize_1",
        "MK8_INFINITY_GAMERTAG", "RECOMP_USER_NAME"];
    let told: Vec<_> = keys.iter().map(|k| env::var(k).unwrap_or_default()).collect();
    fs::write("told.tmp", told.join("\n")).unwrap();
    fs::rename("told.tmp", "told.txt").unwrap();
    while !Path::new("finish").exists() { thread::sleep(Duration::from_millis(50)); }
}
"""


class FakeInfinity(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server_port}"
        self.calls = []
        self.sign_in = {"state": "waiting"}
        self.presence = None  # (code): what refuses the account
        self.signed_in = False  # one sign-in at a time, as the Identity Provider takes
        self.taken = {"Taken"}
        self.servers = []
        self.line = 0  # players ahead
        self.seats = 0
        self.seat = None  # the id of the seat the server knows
        self.refused = None
        self.friends = []
        self.shown = []  # what the friends on the server show
        self.rooms = None  # the rooms the server lists; an older one does not
        self.ends = False  # the sign-in is over

    def view(self):
        seat = {"sessionId": self.seat, "nextPollMs": 1000, "state": "queued" if self.line else "seated"}
        return dict(seat, position=self.line) if self.line else dict(seat, ticket={"token": ticket_for(self.seat)})

    def called(self, path):
        return [body for seen, body in self.calls if seen == path]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def answer(self, status, body=None):
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def refuse(self, status, code):
        self.answer(status, {"error": {"code": code, "message": code}})

    def do_GET(self):
        fake = self.server
        if self.path == "/identity/v1/friends":
            if fake.ends:
                fake.ends, fake.signed_in = False, False  # the sign-in it ended is free again
                return self.refuse(401, "PRESENCE_NOT_FOUND")
            return self.answer(200, {"friends": fake.friends, "incoming": [], "outgoing": []})
        if self.path == "/seat/v1/status":
            return self.answer(200, {"lobbyEndpoint": "127.0.0.1:44300", "lobbyCa": "a certificate"})
        if self.path.startswith("/seat/v1/sessions/"):
            known = self.path.endswith(f"/{fake.seat}") and self.headers["Authorization"] == f"Bearer key{fake.seat}"
            return self.answer(200, fake.view()) if known else self.refuse(404, "SESSION_NOT_FOUND")
        self.answer(200, {"kind": "server", "items": fake.servers})

    def do_DELETE(self):
        self.server.calls.append(("DELETE " + self.path, self.headers["Authorization"]))
        if self.path == "/identity/v1/presence":
            self.server.signed_in = False
        self.answer(204)

    def do_PUT(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append(("PUT " + self.path, (self.headers["Authorization"], body)))
        if self.path.endswith("/presence"):
            return self.answer(200, {"friends": self.server.shown})
        if self.path.endswith("/game"):
            rooms = self.server.rooms
            return self.answer(404) if rooms is None else self.answer(200, {"known": True, "online": 3, "rooms": rooms})
        self.answer(204)

    def do_POST(self):
        fake = self.server
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        path = self.path.removeprefix("/identity/v1/")
        fake.calls.append((path, body))
        if path == "tokens":
            self.answer(200, {"token": "for " + body["aud"]})
        elif path == "/seat/v1/sessions":
            if fake.refused:
                return self.refuse(503, fake.refused)
            fake.seats += 1
            fake.seat = f"seat{fake.seats}"
            self.answer(201, dict(fake.view(), sessionKey="key" + fake.seat))
        elif path == "discord/oauth/begin":
            self.answer(200, {"code": "ABCD2345", "shownCode": "ABCD-2345", "url": fake.url + "/d/ABCD2345",
                              "pollToken": "0f" * 16, "expiresIn": 600, "interval": 1})
        elif path == "discord/oauth/poll":
            self.answer(200, fake.sign_in)
        elif path == "discord/oauth/finish":
            if body["name"] in fake.taken:
                self.refuse(409, "NAME_REGISTERED")
            else:
                self.answer(200, {"state": "done", "name": body["name"], "pin": "012345", "created": True})
        elif path == "presence":
            if fake.presence:
                self.refuse(403, fake.presence)
            elif fake.signed_in:
                self.refuse(409, "NAME_TAKEN")
            else:
                fake.signed_in = True
                self.answer(200, {"token": "session", "name": body["name"], "privacyAccepted": True,
                                  "privacyEnforced": False, "privacyVersion": "v1"})
        else:
            self.refuse(404, "NOT_FOUND")


class InfinityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="mk8-infinity-ui-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.fake = FakeInfinity()
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        self.addCleanup(self.fake.server_close)
        self.addCleanup(self.fake.shutdown)

    def launcher(self, name="a"):
        """A launcher of its own, with the account store shared by all of this test, on its Online page."""
        folder = self.folder / name
        env = {key: value for key, value in os.environ.items() if not key.startswith("MK8_NEXTENDO")}
        env.update(MK8_INFINITY_ACCOUNTS=self.fake.url, MK8_INFINITY_DIRECTORY=self.fake.url,
                   MK8_INFINITY_STORE=str(self.folder / "store"),
                   # What a Steam room leaves in the launcher.
                   SteamAppId="480", SteamGameId="480", ENABLE_VK_LAYER_VALVE_steam_fossilize_1="1")
        process = subprocess.Popen(
            [os.environ.get("MK8_LAUNCHER_EXE", str(ROOT / "target/release/Launcher.exe")),
             "--headless", "--data-dir", str(folder)], env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        self.addCleanup(process.wait, timeout=10)
        self.addCleanup(process.terminate)
        deadline = time.monotonic() + 15
        while not (folder / "launcher.json").exists():
            self.assertIsNone(process.poll())
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        self.url = json.loads((folder / "launcher.json").read_text())["url"]
        page = self.browser.new_page(locale="en-US")
        self.addCleanup(page.close)
        page.goto(self.url)
        page.locator('[data-tab="session"]').click()
        # Online opens on Steam: Infinity asks nothing of its services until it is chosen.
        expect(page.locator("#online-steam")).to_have_attribute("aria-pressed", "true")
        page.locator("#online-infinity").click()
        return page

    def post(self, page, path, body):
        token = page.locator('meta[name="mk8-token"]').get_attribute("content")
        return page.request.post(self.url + path, headers={"X-MK8-Token": token}, data=json.dumps(body)).json()

    def test_a_new_player_signs_in_with_discord_and_picks_a_gamertag(self):
        self.fake.servers = [
            {"name": "Someone's", "endpoint": self.fake.url, "identity": self.fake.url, "players": 1, "capacity": 8},
            {"name": "Official", "endpoint": self.fake.url, "identity": self.fake.url, "players": 3, "capacity": 50, "official": True},
            {"name": "Other accounts", "endpoint": self.fake.url, "identity": "https://id.example.net", "players": 1, "capacity": 50},
        ]
        page = self.launcher()
        profile = page.locator("#infinity-profile")
        expect(page.locator("#online-infinity")).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#online-steam")).to_be_visible()
        expect(profile).to_have_text("You are not signed in to Infinity.")
        expect(page.locator("#infinity-official-servers li")).to_have_text(["Official3/50Use this server"])
        expect(page.locator("#infinity-official-servers button")).to_be_disabled()
        community = page.locator("#infinity-community-servers li")
        expect(page.locator("#infinity-community summary")).to_have_text("Community servers (1)")
        expect(community).to_be_hidden()
        page.locator("#infinity-community summary").click()
        expect(community).to_be_visible()
        expect(community).to_have_text(["Someone's1/8Use this server"])
        page.wait_for_function("() => $('online-infinity').querySelector('img').naturalWidth > 0")

        page.locator("#infinity-login").click()
        expect(profile).to_have_text("Finish signing in in your browser. Code: ABCD-2345")
        expect(page.locator("#infinity-page")).to_have_attribute("href", self.fake.url + "/d/ABCD2345")
        self.fake.sign_in = {"state": "confirming"}
        expect(profile).to_have_text("Confirm in your browser that the code is ABCD-2345.")
        self.fake.sign_in = {"state": "choose", "suggested": "Taken", "discordName": "someone"}
        name = page.locator("#infinity-name")
        expect(name).to_have_value("Taken")
        page.locator("#infinity-create").click()
        expect(page.locator("#infinity-error")).to_have_text("This gamertag is already taken. Choose another.")
        self.assertFalse(self.post(page, "/api/infinity/name", {"name": "no spaces"})["ok"])
        name.fill("Kart_1")
        page.locator("#infinity-create").click()
        expect(profile).to_have_text("Playing as: Kart_1")
        # Back on the Play page, with the official server selected.
        expect(page.locator("#play")).to_be_visible()
        page.locator('[data-tab="session"]').click()
        expect(page.locator("#infinity-official-servers li")).to_have_text(["Official3/50Selected server"])
        expect(page.locator("#infinity-error")).to_be_hidden()
        expect(page.locator("#infinity-login")).to_be_hidden()
        self.assertEqual(self.fake.called("presence"), [{"name": "Kart_1", "pin": "012345"}])
        self.assertEqual(self.fake.called("DELETE /identity/v1/presence"), ["Bearer session"])

        # The secret never reaches the page, and on Windows the file does not show it.
        state = page.evaluate("api('infinity/state')")
        self.assertNotIn("012345", json.dumps(state))
        if os.name == "nt":
            self.assertNotIn(b"Kart_1", (self.folder / "store/accounts.dat").read_bytes())

        # Another game of the same user has the account, and loses it when this one signs out.
        other = self.launcher("b")
        expect(other.locator("#infinity-profile")).to_have_text("Playing as: Kart_1")
        page.locator("#infinity-logout").click()
        expect(profile).to_have_text("You are not signed in to Infinity.")
        expect(other.locator("#infinity-profile")).to_have_text("You are not signed in to Infinity.")

    def test_leaving_the_discord_server_asks_to_sign_in_again(self):
        page = self.launcher()
        done = {"state": "done", "name": "Kart_1", "deviceKey": DEVICE_KEY, "created": False}
        self.fake.sign_in = done
        self.fake.presence = "DISCORD_REQUIRED"
        page.locator("#infinity-login").click()
        error = page.locator("#infinity-error")
        expect(error).to_have_text("To play online, be in the Infinity Discord server and accept the rules. "
                                   "Sign in with Discord again.")
        expect(page.locator("#infinity-profile")).to_have_text("Account: Kart_1")
        self.fake.presence = None
        page.locator("#infinity-login").click()
        expect(page.locator("#infinity-profile")).to_have_text("Playing as: Kart_1")
        expect(error).to_be_hidden()
        self.assertTrue(all("mode" not in body for body in self.fake.called("discord/oauth/begin")))

    def test_a_gamertag_with_a_pin_is_tied_to_discord(self):
        page = self.launcher()
        self.fake.sign_in = {"state": "choose", "suggested": "Kart_1"}
        self.fake.presence = "DISCORD_REQUIRED"
        page.locator("#infinity-login").click()
        page.locator("#infinity-create").click()
        expect(page.locator("#infinity-profile")).to_have_text("Account: Kart_1")
        self.fake.sign_in = {"state": "done", "name": "Kart_1", "linked": True}
        self.fake.presence = None
        page.locator("#infinity-login").click()
        expect(page.locator("#infinity-profile")).to_have_text("Playing as: Kart_1")
        link = self.fake.called("discord/oauth/begin")[-1]
        self.assertEqual((link["mode"], link["name"], link["pin"]), ("link", "Kart_1", "012345"))

    def test_refused_and_cancelled_sign_ins(self):
        page = self.launcher()
        error = page.locator("#infinity-error")
        self.fake.sign_in = {"state": "failed", "code": "DISCORD_TOO_NEW"}
        page.locator("#infinity-login").click()
        expect(error).to_have_text("Your Discord account must be at least 7 days old.")
        self.assertFalse((self.folder / "store/accounts.dat").exists())
        self.fake.sign_in = {"state": "waiting"}
        page.locator("#infinity-login").click()
        page.locator("#infinity-cancel").click()
        expect(page.locator("#infinity-profile")).to_have_text("You are not signed in to Infinity.")
        self.fake.sign_in = {"state": "done", "name": "Kart_1", "deviceKey": DEVICE_KEY}
        page.wait_for_timeout(2500)
        self.assertFalse((self.folder / "store/accounts.dat").exists())

    def build(self, folder, infinity=False):
        """A prepared game that is only the stand-in."""
        source, game = self.folder / "game.rs", self.folder / "game.exe"
        source.write_text(GAME)
        subprocess.run(["rustc", str(source), "-o", str(game)], check=True, capture_output=True)
        dummy = self.folder / "input"
        dummy.write_bytes(b"authored")
        record = lambda p: {"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size}
        files = {key: record(dummy) for key in ("npdm", "main", "sdk", "subsdk0", "gamelib")}
        libraries = [TOOLS / "deps/packages/ucrt64/bin" / name for name in ("vulkan-1.dll", "SDL3.dll")]
        if not all(library.is_file() for library in libraries):
            self.skipTest("Prepared SDL/Vulkan required for launch preflight")
        for library in [*(TOOLS / "deps/dlls").glob("*.dll"), *libraries]:
            shutil.copyfile(library, self.folder / library.name)
            files[library.name] = record(self.folder / library.name)
        (folder / "game/extracted/romfs").mkdir(parents=True)
        (folder / "candidate.json").write_text(json.dumps({
            "schema": 2, "identity": "fixture", "profile": "mk8d-smm2-experimental", "gameplay_verified": False,
            "menu_themes_supported": True, "menu_light_themes_supported": True, "native_menu_palettes": True,
            "infinity_supported": infinity,
            "executable": record(game), "files": files, "data_root": str(folder / "game"), "shader_root": str(folder)}))

    def wait(self, condition, seconds=20):
        until = time.monotonic() + seconds
        while not condition():
            self.assertLess(time.monotonic(), until)
            time.sleep(0.05)

    @unittest.skipUnless(os.name == "nt", "the stand-in game is prepared for Windows")
    def test_play_on_infinity_is_its_own_button(self):
        def server(name, players, official):
            endpoint = self.fake.url if name == "Free" else f"https://{name.lower()}.example.net"
            return {"name": name, "endpoint": endpoint, "identity": self.fake.url, "players": players, "capacity": 2,
                    "official": official}
        self.fake.servers = [server("Full", 2, True), server("Free", 0, True), server("Ours", 0, False)]
        self.fake.sign_in = {"state": "done", "name": "Kart_1", "deviceKey": DEVICE_KEY}
        page = self.launcher()
        folder = self.folder / "a"
        self.assertTrue(self.post(page, "/api/mii/create", {"name": "Pilot", "color": 0, "gender": 0})["ok"])
        self.build(folder, infinity=True)
        page.locator('[data-tab="play"]').click()
        start, play = page.locator("#play-main"), page.locator("#play-infinity")
        name = page.locator("#play-server-name")
        # Start game needs no account; without one, Play says nothing about Infinity.
        expect(start).to_be_enabled()
        page.wait_for_function("() => infinityInfo")
        expect(page.locator("#play-server")).to_be_hidden()

        # The sign-in is in Online. After it: back, with the first official server that has a place.
        page.locator('[data-tab="session"]').click()
        page.locator("#infinity-login").click()
        expect(page.locator("#play")).to_be_visible()
        expect(name).to_have_text("Server: Free (0/2)")
        expect(play).to_have_text("Play on Infinity")
        expect(start).to_have_text("Start game")

        page.locator('[data-tab="session"]').click()
        page.locator("#infinity-logout").click()
        expect(page.locator("#infinity-login")).to_be_visible()
        page.locator('[data-tab="play"]').click()
        expect(page.locator("#play-server")).to_be_hidden()
        page.locator('[data-tab="session"]').click()
        page.locator("#infinity-login").click()
        expect(name).to_have_text("Server: Free (0/2)")

        # Another server, kept by the next launcher.
        page.locator("#play-server-change").click()
        expect(page.locator("#infinity-official-servers li")).to_have_text(["Full2/2Use this server", "Free0/2Selected server"])
        page.locator("#infinity-official-servers button").click()
        expect(page.locator("#play")).to_be_visible()
        expect(name).to_have_text("Server: Full (2/2)")
        self.assertEqual(json.loads((folder / "infinity-server.json").read_text()), "https://full.example.net")
        page.locator("#play-server-change").click()
        page.locator("#infinity-official-servers button").click()
        expect(name).to_have_text("Server: Free (0/2)")

        # Signed in: the game starts on it, from the Play page.
        play.click()
        self.wait((folder / "user-no-mii/told.txt").is_file)
        expect(start).to_have_text("Stop game")
        self.assertEqual(self.fake.called("tokens")[0], {"aud": self.fake.url})
        page.locator('[data-tab="session"]').click()
        expect(page.locator("#infinity-official-servers li")).to_have_text(["Full2/2Use this server", "Free0/2Connected"])
        (folder / "user-no-mii/finish").touch()
        expect(page.locator("#infinity-official-servers li").nth(1)).to_have_text("Free0/2Selected server")

    @unittest.skipUnless(os.name == "nt", "the stand-in game is prepared for Windows")
    def test_playing_on_a_server(self):
        self.fake.servers = [{"name": "Official", "endpoint": self.fake.url, "identity": self.fake.url, "capacity": 50}]
        self.fake.sign_in = {"state": "done", "name": "Kart_1", "deviceKey": DEVICE_KEY}
        page = self.launcher()
        folder = self.folder / "a"
        self.assertTrue(self.post(page, "/api/mii/create", {"name": "Pilot", "color": 0, "gender": 0})["ok"])
        expect(page.locator("#infinity-official-none")).to_have_text("No official servers are online right now.")
        page.locator("#infinity-community summary").click()
        row = page.locator("#infinity-community-servers li")
        entering, start = page.locator("#play-server-name"), page.locator("#play-main")
        play = page.locator("#play-infinity")
        page.locator("#infinity-login").click()
        # Nobody is sent to a community server they did not choose.
        expect(row.get_by_role("button", name="Use this server")).to_be_enabled()
        expect(page.locator("#session")).to_be_visible()

        # A game prepared before Infinity does not start.
        self.build(folder)
        refused = self.post(page, "/api/infinity/play", {"endpoint": self.fake.url})
        self.assertEqual((refused["ok"], self.fake.seats), (False, 0))
        candidate = json.loads((folder / "candidate.json").read_text())
        candidate["infinity_supported"] = True
        (folder / "candidate.json").write_text(json.dumps(candidate))
        self.assertFalse(self.post(page, "/api/infinity/play", {"endpoint": "https://elsewhere.example.net"})["ok"])

        page.locator('[data-tab="play"]').click()
        expect(entering).to_have_text("No server selected.")
        play.click()
        expect(page.locator("#notice")).to_have_text("Choose a server to play online.")
        row.get_by_role("button", name="Use this server").click()
        expect(entering).to_have_text("Server: Official (0/50)")

        self.fake.refused = "QUEUE_FULL"
        play.click()
        expect(page.locator("#play-server-error")).to_have_text("The server and its line are full. Try again later.")
        self.fake.refused = None

        # In line, out again, in line again, then in.
        self.fake.line = 2
        play.click()
        expect(entering).to_have_text("In line for Official: position 2")
        expect(page.locator("#play-server-error")).to_be_hidden()
        expect(play).to_have_text("Leave the line")
        expect(start).to_be_disabled()  # the seat's game is the one that starts
        play.click()
        expect(play).to_have_text("Play on Infinity")
        expect(start).to_be_enabled()
        self.wait(lambda: self.fake.called("DELETE /seat/v1/sessions/seat1") == ["Bearer keyseat1"])
        play.click()
        expect(entering).to_have_text("In line for Official: position 2")
        # The wait goes on while another page is open.
        page.locator('[data-tab="settings"]').click()
        self.fake.line = 0
        saves = folder / "user-no-mii"
        self.wait((saves / "told.txt").is_file)
        page.locator('[data-tab="session"]').click()
        expect(page.locator("#infinity-play")).to_have_text("Game running")
        expect(row).to_have_text("Official0/50Connected")
        self.assertEqual(self.fake.called("tokens")[0], {"aud": self.fake.url})
        self.assertEqual(self.fake.called("/seat/v1/sessions")[-1], {"identityToken": "for " + self.fake.url})
        told = (saves / "told.txt").read_text().split("\n")
        backend, server, name, certificates, ticket, friends, shown, status, race = told[:9]
        self.assertEqual(told[9:13], ["", "", "", "1"])  # Steam does not take the game for its test application
        # Others see the gamertag the server signed, not the Mii ("Pilot").
        self.assertEqual(told[13:], ["Kart_1", "Kart_1"])
        self.assertEqual((backend, server, name), ("infinity", "127.0.0.1:44300", "127.0.0.1"))
        self.assertEqual(Path(certificates).read_text(), "a certificate")
        self.assertEqual(Path(ticket).read_text(), ticket_for("seat2"))

        # Friends: who they are, where those on this server are, and where this player is for them.
        ana = 2681591406612245010
        activity = ("Bearer session", {"game": "deluxekartmp", "server": self.fake.url, "joinable": False})
        self.wait(lambda: self.fake.called("PUT /identity/v1/presence/activity") == [activity])
        self.wait(Path(friends).is_file)
        self.assertEqual(Path(friends).read_text(), "")
        room = b"GID\0005\0EnableJoin\0001".ljust(0xc0, b"\0").hex()
        Path(shown).write_text(room)
        exchanged = "PUT /seat/v1/sessions/seat2/presence"
        self.wait(lambda: self.fake.called(exchanged)[-1] == ("Bearer keyseat2", {"data": room}))
        self.fake.shown = [{"name": "Ana", "data": room}]
        self.fake.friends = [{"name": "Ana", "state": "playing", "game": "deluxekartmp"}, {"name": "Bia", "state": "offline"}]
        # The server's rooms for the game's menu, and the course this player races on for the server.
        self.wait(lambda: Path(status).is_file() and Path(status).read_text() == "player\tKart_1\nunlisted\n")
        self.fake.rooms = [{"yours": True, "code": "54321", "kind": "friend", "state": "racing", "players": 2,
                            "capacity": 8, "course": 27}]
        Path(race).write_text("27\n")
        played = "PUT /seat/v1/sessions/seat2/game"
        self.wait(lambda: self.fake.called(played)[-1] == ("Bearer keyseat2", {"course": 27}))
        self.wait(lambda: Path(status).read_text() == "player\tKart_1\nonline\t3\t1\n"
                  "room\tfriend\tracing\t2\t8\t1\t54321\tMario Kart Stadium\n")
        Path(race).write_text("0\n")
        self.wait(lambda: self.fake.called(played)[-1] == ("Bearer keyseat2", {"course": None}))
        self.fake.ends = True
        self.wait(lambda: f"{ana} 2 1 {room} Ana\n" in Path(friends).read_text() and " 0 0 - Bia\n" in Path(friends).read_text(), 60)

        # The server starts again: another seat, and its ticket for the game, asked for with the sign-in the friends
        # hold (the Identity Provider refuses a second one while the game runs).
        self.fake.seat = None
        self.wait(lambda: Path(ticket).read_text() == ticket_for("seat3"))
        self.wait(lambda: ("Bearer keyseat3", {"data": room}) in self.fake.called(exchanged.replace("seat2", "seat3")))

        (saves / "finish").touch()
        self.wait(lambda: self.fake.called("DELETE /seat/v1/sessions/seat3") == ["Bearer keyseat3"])
        expect(row).to_have_text("Official0/50Selected server")
        self.wait(lambda: not (folder / "infinity-session").exists())
        self.assertNotIn(ticket_for("seat").split(".")[1], (folder / "game.log").read_text())

    def test_nextendo_is_off(self):
        page = self.launcher()
        status = page.evaluate("api('status')")
        self.assertFalse(status["nextendo_available"])
        expect(page.locator("#online-nextendo")).to_be_disabled()
        expect(page.locator("#online-nextendo-panel")).to_be_hidden()
        refused = self.post(page, "/api/nextendo/trust", {"key": status["nextendo_game_key"]})
        self.assertFalse(refused["ok"])
        self.assertFalse((self.folder / "a/nextendo-trust.json").exists())


if __name__ == "__main__":
    unittest.main()
