import tempfile
import sqlite3
import xml.etree.ElementTree as ET
import unittest
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from demo.app import COOKIE, create_app


class CheckoutTests(unittest.TestCase):
    def test_v2_loops_and_medal_assets(self):
        config = self.client.get('/api/event').json()
        self.assertEqual(config['contacts'][0]['name_en'], 'Annamalai')
        namespace = {'gpx': 'http://www.topografix.com/GPX/1/1'}
        for category, route in config['routes'].items():
            self.assertNotIn('start', route)
            self.assertNotIn('finish', route)
            data = self.client.get(route['geojson']).json()
            line = next(feature for feature in data['features'] if feature['geometry']['type'] == 'LineString')
            expected = [route['start_finish']['lng'], route['start_finish']['lat']]
            self.assertEqual(line['geometry']['coordinates'][0][:2], expected)
            self.assertEqual(line['geometry']['coordinates'][-1][:2], expected)
            self.assertEqual(line['properties']['distance_m'], route['distance_m'])
            flags = [feature for feature in data['features'] if feature['geometry']['type'] == 'Point' and 'START / FINISH' in feature['properties']['name']]
            self.assertEqual(len(flags), 1)
            track = ET.fromstring(self.client.get(route['gpx']).content).findall('.//gpx:trkpt', namespace)
            self.assertEqual(track[0].attrib, track[-1].attrib)
        for key in ('image', 'fallback'):
            self.assertEqual(self.client.get(config['medal'][key]).status_code, 200)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.database = Path(self.temporary.name) / "test.sqlite3"
        self.client = TestClient(create_app(self.database), headers={"X-Demo-Request": "1"})
        self.client.__enter__()
        self.client.get("/api/demo/config")

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temporary.cleanup()

    def payload(self):
        return {"name": "Demo Runner", "phone": "+919000090000", "category": "3k", "shirt_size": "36", "request_key": str(uuid4()), "demo_only": True}

    def order(self):
        response = self.client.post("/api/demo/registrations", json=self.payload())
        self.assertEqual(response.status_code, 201)
        return response.json()

    def test_success_is_persistent_and_idempotent(self):
        order = self.order()
        url = f"/api/demo/registrations/{order['id']}/payment"
        paid = self.client.post(url, json={"outcome": "success"}).json()
        self.assertTrue(paid["bib"].startswith("DEMO-"))
        self.assertEqual(self.client.post(url, json={"outcome": "success"}).json(), paid)
        self.assertEqual(self.client.post(url, json={"outcome": "failed"}).status_code, 409)
        token = self.client.cookies.get(COOKIE)
        with TestClient(create_app(self.database)) as reopened:
            reopened.cookies.set(COOKIE, token)
            self.assertEqual(reopened.get("/api/demo/registrations").json()[0], paid)

    def test_failed_and_cancelled_never_issue_bib(self):
        for outcome in ("failed", "cancelled"):
            order = self.order()
            result = self.client.post(f"/api/demo/registrations/{order['id']}/payment", json={"outcome": outcome})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["status"], outcome)
            self.assertIsNone(result.json()["bib"])

    def test_concurrent_duplicate_registration(self):
        payload = self.payload()
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda _: self.client.post("/api/demo/registrations", json=payload), range(4)))
        self.assertTrue(all(response.status_code == 201 for response in responses))
        self.assertEqual(len({response.json()["id"] for response in responses}), 1)
        self.assertEqual(len(self.client.get("/api/demo/registrations").json()), 1)

    def test_validation_and_server_owned_amount(self):
        for invalid in ({"name": "  "}, {"phone": "123"}, {"category": "missing"}, {"shirt_size": "M"}, {"shirt_size": "52"}, {"demo_only": False}, {"amount_paise": 1}):
            self.assertEqual(self.client.post("/api/demo/registrations", json={**self.payload(), **invalid}).status_code, 422)
        self.assertEqual(self.order()["amount_paise"], self.client.get("/api/demo/config").json()["amount_paise"])
        seven = self.client.post("/api/demo/registrations", json={**self.payload(), "category": "7k", "shirt_size": "50"}).json()
        self.assertEqual(seven["amount_paise"], 30000)
        self.assertEqual(seven["phone"], "+919000090000")
        pricing = self.client.get("/pricing").text
        self.assertIn("3K: INR 250", pricing)
        self.assertIn("7K: INR 300", pricing)
        self.assertEqual(self.client.get("/api/event").json()["registration"]["tshirt_sizes"], [str(size) for size in range(28, 51, 2)])

    def test_legacy_database_adds_phone_without_losing_entries(self):
        order = self.order()
        with closing(sqlite3.connect(self.database)) as connection:
            connection.execute("ALTER TABLE demo_registrations DROP COLUMN phone")
            connection.execute("ALTER TABLE test_registrations DROP COLUMN phone")
            connection.commit()
        with TestClient(create_app(self.database)) as reopened:
            reopened.cookies.set(COOKIE, self.client.cookies.get(COOKIE))
            restored = reopened.get("/api/demo/registrations").json()[0]
            self.assertEqual(restored["id"], order["id"])
            self.assertEqual(restored["phone"], "")
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertIn("phone", {column[1] for column in connection.execute("PRAGMA table_info(test_registrations)")})

    def test_session_isolation_and_cross_origin_rejection(self):
        order = self.order()
        with TestClient(create_app(self.database), headers={"X-Demo-Request": "1"}) as stranger:
            stranger.get("/api/demo/config")
            self.assertEqual(stranger.get("/api/demo/registrations").json(), [])
            self.assertEqual(stranger.post(f"/api/demo/registrations/{order['id']}/payment", json={"outcome": "success"}).status_code, 404)
        rejected = self.client.post("/api/demo/registrations", json=self.payload(), headers={"Origin": "https://example.com"})
        self.assertEqual(rejected.status_code, 403)

    def test_clear_own_data_and_do_not_serve_database(self):
        self.order()
        self.assertEqual(self.client.delete("/api/demo/registrations").status_code, 204)
        self.assertEqual(self.client.get("/api/demo/registrations").json(), [])
        self.assertEqual(self.client.get("/demo.sqlite3").status_code, 404)

    def test_render_https_cookie_origin_and_hostname(self):
        hostname = "track-deploy-test.onrender.com"
        origin = f"https://{hostname}"
        with patch.dict("os.environ", {"RENDER_EXTERNAL_HOSTNAME": hostname}):
            application = create_app(self.database)
        with TestClient(application, base_url=origin, headers={"X-Demo-Request": "1", "Origin": origin}) as hosted:
            response = hosted.get("/api/demo/config")
            self.assertTrue(response.json()["ephemeral_storage"])
            self.assertIn("Secure", response.headers["set-cookie"])
            self.assertEqual(hosted.post("/api/demo/registrations", json=self.payload()).status_code, 201)
            proxied = hosted.post(f"http://{hostname}/api/demo/registrations", json=self.payload(), headers={"Cookie": f"{COOKIE}={hosted.cookies.get(COOKIE)}"})
            self.assertEqual(proxied.status_code, 201)
            self.assertEqual(hosted.post("/api/demo/registrations", json=self.payload(), headers={"Origin": "https://example.com"}).status_code, 403)
            self.assertEqual(hosted.get("/api/health", headers={"Host": "other.onrender.com"}).status_code, 400)
            del hosted.headers["Origin"]
            self.assertEqual(hosted.post("/api/demo/registrations", json=self.payload()).status_code, 403)

    def test_route_downloads_preserve_original_files(self):
        root = Path(__file__).resolve().parents[1] / "frontend/public/routes"
        for category in ("3k", "7k"):
            for extension, media_type in (("gpx", "application/gpx+xml"), ("geojson", "application/geo+json")):
                filename = f"{category}.{extension}"
                response = self.client.get(f"/routes/{filename}")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.content, (root / filename).read_bytes())
                self.assertIn(media_type, response.headers["content-type"])
                self.assertIn(filename, response.headers["content-disposition"])
        for filename in ("demo.sqlite3", ".env", "app.py", "other.geojson", "%2E%2E%2Fdemo.sqlite3"):
            self.assertEqual(self.client.get(f"/routes/{filename}").status_code, 404)

    def test_map_documents_allow_origin_only_cross_site_referrer(self):
        for path in ("/", "/wireframe.html"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["referrer-policy"], "strict-origin-when-cross-origin")

    def test_internal_documents_are_not_public_assets(self):
        for path in ("/design.md", "/research.md", "/event-rules.html", "/confirmation-email.html", "/admin.html", "/README.md", "/openapi.json"):
            self.assertEqual(self.client.get(path).status_code, 404, path)
        for path in ("/site-content.js", "/razorpay-checkout.js", "/route-map.js", "/i18n/ta.js", "/admin.js", "/mascot.svg"):
            self.assertEqual(self.client.get(path).status_code, 200, path)
        home = self.client.get("/").text
        for internal in ("design.md", "research.md", "route-gpx", "route-geojson", "Association profile pending", "Pledge count: awaiting launch", "event-copy fixture", "About / draft outline"):
            self.assertNotIn(internal, home)

    def test_render_rejects_wildcard_hostname(self):
        with patch.dict("os.environ", {"RENDER_EXTERNAL_HOSTNAME": "*.onrender.com"}):
            with self.assertRaises(ValueError):
                create_app(self.database)

    def test_official_channels_are_prominent_and_current(self):
        html = self.client.get("/").text
        self.assertIn('aria-label="Official event channels"', html)
        self.assertIn('href="https://www.instagram.com/ak_aura26/"', html)
        self.assertIn('href="https://whatsapp.com/channel/0029VbEFGYQ1XqubJbDyAC21"', html)
        self.assertIn("Instagram @ak_aura26", html)
        self.assertNotIn("adhithakarikaln_aura", html)
        self.assertLess(html.index('class="event-updates"'), html.index('<section id="lanes"'))

    def test_public_brand_config_and_validation(self):
        from backend.app.config.models import Contact, Organiser
        from pydantic import ValidationError
        config = self.client.get("/api/event").json()
        self.assertEqual(len(config["contacts"]), 3)
        self.assertEqual(set(config["routes"]), {"3k", "7k"})
        self.assertNotIn("demo", config)
        self.assertEqual(self.client.get(config["organiser"]["logo"]).status_code, 200)
        with self.assertRaises(ValidationError):
            Contact.model_validate({**config["contacts"][0], "phone": "9159540139"})
        with self.assertRaises(ValidationError):
            Organiser.model_validate({**config["organiser"], "instagram_url": "not-a-url"})

    def test_config_rejects_missing_assets(self):
        from backend.app.config.models import EventConfig
        import yaml
        root = Path(__file__).resolve().parents[1]
        config = EventConfig.model_validate(yaml.safe_load((root / "backend/app/config/event.yaml").read_text(encoding="utf-8")))
        config.organiser.logo = "/brand/missing.png"
        with self.assertRaises(ValueError):
            config.check_assets(root / "frontend/public")

    def test_confirmed_rules_and_prizes_are_public(self):
        rules = self.client.get("/terms").text
        for expected in ("all ages", "under 15", "aged 15 and above", "over 60", "participants with disabilities", "two separate eligibility groups", "T-shirt colours", "6:00 AM IST", "Sundaram Hospital", "non-refundable", "duplicate or erroneous", "No cash amount", "Registration closing updates", "physical original or a digital copy", "Aadhaar", "WhatsApp"):
            self.assertIn(expected, rules)
        self.assertIn('data-start="2026-12-27T06:00:00+05:30"', rules)
        self.assertIn('"startDate": "2026-12-27T06:00:00+05:30"', rules)
        self.assertEqual(self.client.get("/api/event").json()["event"]["start_time"], "06:00")
        self.assertNotIn("7:00 AM", rules)
        self.assertIn('id="bib-number">AK 260000', rules)
        self.assertNotIn("Govt. Higher Secondary School Ground", rules)
        home = self.client.get("/").text
        for amount in ("5,000", "3,500", "2,000", "7,000", "3,000"):
            self.assertIn("INR " + amount, home)
        self.assertIn('name="test-tshirt_name"', home)
        self.assertNotIn('name="aadhaar"', home)

    def test_render_shared_write_limit_keeps_health_available(self):
        hostname = "track-limit-test.onrender.com"
        origin = f"https://{hostname}"
        with patch.dict("os.environ", {"RENDER_EXTERNAL_HOSTNAME": hostname}):
            application = create_app(self.database)
        with TestClient(application, base_url=origin, headers={"X-Demo-Request": "1", "Origin": origin}) as hosted:
            hosted.get("/api/demo/config")
            self.assertEqual(hosted.post("/api/demo/registrations", json=self.payload()).status_code, 201)
            missing_payment = f"/api/demo/registrations/{uuid4()}/payment"
            for attempt in range(59):
                self.assertEqual(hosted.post(missing_payment, json={"outcome": "success"}).status_code, 404, attempt)
            self.assertEqual(hosted.delete("/api/demo/registrations").status_code, 429)
            self.assertEqual(hosted.get("/api/health").status_code, 200)

    def test_render_registrations_preserve_replay_and_clear_without_cap(self):
        with closing(sqlite3.connect(self.database)) as connection:
            connection.executemany("INSERT INTO demo_registrations (id, owner_hash, request_key, name, phone, category, category_label, shirt_size, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       [(str(uuid4()), "capacity-fixture", str(uuid4()), "Capacity Runner", "+919000090000", "3k", "3K", "36", "2026-12-01") for _ in range(1000)])
            connection.commit()
        hostname = "track-cap-test.onrender.com"
        origin = f"https://{hostname}"
        with patch.dict("os.environ", {"RENDER_EXTERNAL_HOSTNAME": hostname}):
            application = create_app(self.database)
        with TestClient(application, base_url=origin, headers={"X-Demo-Request": "1", "Origin": origin}) as hosted:
            hosted.get("/api/demo/config")
            payload = self.payload()
            first = hosted.post("/api/demo/registrations", json=payload)
            self.assertEqual(first.status_code, 201)
            self.assertEqual(hosted.post("/api/demo/registrations", json=payload).json(), first.json())
            self.assertEqual(hosted.post("/api/demo/registrations", json=self.payload()).status_code, 201)
            self.assertEqual(hosted.delete("/api/demo/registrations").status_code, 204)
            self.assertEqual(hosted.post("/api/demo/registrations", json=self.payload()).status_code, 201)


if __name__ == "__main__":
    unittest.main()