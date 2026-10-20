"""Real HTTP asset and empty-room checks; not rendered UI acceptance."""
import json
import re
import subprocess
from html.parser import HTMLParser
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

from arena import server
from arena.management import Management


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        path = attrs.get("src") if tag in {"script", "img"} else attrs.get("href") if tag == "link" else None
        if path and path.startswith("/static/"):
            self.paths.add(path)
            if tag == "script":
                self.scripts.append((path, "defer" in attrs))


class StaticHTTPTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.management = patch.object(server, "MANAGEMENT", Management(Path(self.directory.name) / "management.json"))
        self.management.start()
        self.rooms = patch.object(server, "ROOMS", {})
        self.rooms.start()
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), server.ArenaHandler)
        self.thread = Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.http.server_port}"

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join(timeout=2)
        self.rooms.stop()
        self.management.stop()
        self.directory.cleanup()

    def read(self, path, body=None, token=None):
        request = Request(self.origin + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
        with urlopen(request, timeout=10) as response:
            return response.status, response.headers.get_content_type(), response.read()

    def test_every_page_serves_its_referenced_assets_with_exact_content(self):
        pages = {"/": server.ArenaHandler.home_page, "/login": "login.html", "/manage": "manage.html",
                 "/room": "room.html", "/world": "world.html", "/world/trade": "room.html",
                 "/enterprise": "world-enterprise.html", "/manage/world": "world-organizer.html"}
        paths = set()
        for path, filename in pages.items():
            with self.subTest(page=path):
                status, content_type, body = self.read(path)
                self.assertEqual((status, content_type), (200, "text/html"))
                self.assertEqual(body, (server.STATIC / filename).read_bytes())
                parser = Assets()
                parser.feed(body.decode())
                paths.update(parser.paths)
        self.assertTrue({"/static/training-setup.js", "/static/room-recovery.js", "/static/training-operation.js"} <= paths)
        checked = set()
        while paths - checked:
            path = min(paths - checked)
            with self.subTest(asset=path):
                status, content_type, body = self.read(path)
                asset_path = Path(urlsplit(path).path)
                expected_type = {".js": "text/javascript", ".css": "text/css", ".png": "image/png", ".svg": "image/svg+xml"}[asset_path.suffix]
                self.assertEqual((status, content_type), (200, expected_type))
                self.assertEqual(body, (server.STATIC / asset_path.name).read_bytes())
                if content_type == "text/css":
                    paths.update(re.findall(r"url\(['\"]?(/static/[^'\"\s)]+)", body.decode()))
            checked.add(path)
        print(f"HTTP resource check: {len(pages)} page routes, {len(paths)} unique referenced assets; exact bytes and MIME types match.")

    def test_each_training_page_loads_operation_helper_before_its_consumer(self):
        pages = {"/login": "login.js", "/manage": "manage.js", "/room": "room.js",
                 "/world/trade": "room.js", "/world": "world.js",
                 "/enterprise": "world.js", "/manage/world": "world.js"}
        for path, consumer in pages.items():
            with self.subTest(page=path):
                _, _, body = self.read(path)
                parser = Assets()
                parser.feed(body.decode())
                scripts = [script for script, _ in parser.scripts]
                helper = "/static/training-operation.js"
                self.assertIn(helper, scripts)
                self.assertLess(scripts.index(helper), scripts.index("/static/" + consumer))
                self.assertTrue(dict(parser.scripts)[helper])
                self.assertTrue(dict(parser.scripts)["/static/" + consumer])

    def test_http_delivered_training_html_executes_all_original_scripts(self):
        bundles = []
        for route in ["/login", "/manage", "/room", "/world/trade", "/world", "/enterprise", "/manage/world"]:
            _, _, body = self.read(route)
            html = body.decode()
            parser = Assets()
            parser.feed(html)
            scripts = {path: self.read(path)[2].decode() for path, _ in parser.scripts}
            bundles.append({"route": route, "html": html, "scripts": scripts})
        result = subprocess.run(["node", "tests/page_boot_smoke.cjs"], input=json.dumps(bundles),
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.count("production script initialization OK:"), len(bundles))
        print(result.stdout.strip())

    def test_fresh_bootstrap_returns_organizer_views_without_a_room(self):
        status, _, raw = self.read("/api/manage/bootstrap", {"username": "fresh-teacher", "password": "synthetic-test-123"})
        self.assertEqual(status, 201)
        account = json.loads(raw)
        self.assertEqual(account["account"]["role"], "super_admin")
        for path in ["/api/manage/overview", "/api/world?view=organizer"]:
            with self.subTest(path=path):
                status, _, raw = self.read(path, token=account["token"])
                data = json.loads(raw)
                self.assertEqual(status, 200)
                self.assertIsNone(data["room"])
                self.assertEqual(data["account"]["username"], "fresh-teacher")
