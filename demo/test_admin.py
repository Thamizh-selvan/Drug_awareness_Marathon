from io import BytesIO
from secrets import token_urlsafe
import time
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine, insert, select, update

from demo.admin import PASSWORD_HASHER, attempts, sessions
from demo.app import create_app
from demo.razorpay_payments import entries, refunds


@pytest.fixture
def admin_site(tmp_path):
    password = token_urlsafe(32)
    database = tmp_path / "admin.sqlite3"
    environment = {"ADMIN_PASSWORD_HASH": PASSWORD_HASHER.hash(password), "RENDER_EXTERNAL_HOSTNAME": ""}
    with patch.dict("os.environ", environment):
        with TestClient(create_app(database), headers={"X-Demo-Request": "1", "Origin": "http://testserver"}) as client:
            yield client, password, database


def test_admin_session_requires_password_and_csrf(admin_site):
    client, password, database = admin_site
    assert client.get("/api/admin/session").status_code == 401
    assert client.post("/api/admin/login", json={"password": "wrong"}).status_code == 401
    login = client.post("/api/admin/login", json={"password": password})
    assert login.status_code == 200
    assert "HttpOnly" in login.headers["set-cookie"]
    assert "SameSite=strict" in login.headers["set-cookie"]
    assert "no-store" in login.headers["cache-control"]
    assert client.get("/api/admin/session").status_code == 200
    assert client.post("/api/admin/logout").status_code == 403
    rejected = client.post("/api/admin/logout", headers={"X-Admin-CSRF": login.json()["csrf"], "Origin": "https://evil.example"})
    assert rejected.status_code == 403
    assert "no-store" in rejected.headers["cache-control"]
    assert "frame-ancestors 'none'" in rejected.headers["content-security-policy"]
    token = client.cookies.get("event_admin_local")
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        stored = connection.execute(select(sessions)).mappings().one()
        assert stored["token_hash"] != token
        assert password not in str(stored)
    engine.dispose()
    assert client.post("/api/admin/logout", headers={"X-Admin-CSRF": login.json()["csrf"]}).status_code == 204
    client.cookies.set("event_admin_local", token)
    assert client.get("/api/admin/session").status_code == 401


def test_login_attempts_are_limited_and_origin_required(admin_site):
    client, password, _ = admin_site
    assert client.post("/api/admin/login", json={"password": password}, headers={"Origin": "https://evil.example"}).status_code == 403
    for _ in range(5):
        assert client.post("/api/admin/login", json={"password": "incorrect"}).status_code == 401
    limited = client.post("/api/admin/login", json={"password": password}, headers={"X-Forwarded-For": "203.0.113.20"})
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


def test_session_expiry_and_fail_closed_configuration(admin_site, tmp_path):
    client, password, database = admin_site
    assert client.post("/api/admin/login", json={"password": password}).status_code == 200
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(update(sessions).values(last_seen=0))
    engine.dispose()
    assert client.get("/api/admin/session").status_code == 401
    with engine.connect() as connection:
        assert connection.execute(select(sessions)).first() is None
    assert client.post("/api/admin/login", json={"password": password}).status_code == 200
    with engine.begin() as connection:
        connection.execute(update(sessions).values(created_at=0, last_seen=time.time()))
    assert client.get("/api/admin/session").status_code == 401
    engine.dispose()
    with patch.dict("os.environ", {"ADMIN_PASSWORD_HASH": ""}):
        with TestClient(create_app(tmp_path / "disabled.sqlite3")) as disabled:
            assert disabled.get("/api/admin/session").status_code == 503
            assert disabled.get("/api/admin/registrations").status_code == 503
            assert disabled.post("/api/admin/export", headers={"X-Demo-Request": "1"}).status_code == 503


def seed_registrations(client, database):
    client.get("/api/demo/config")
    simulator = client.post("/api/demo/registrations", json={"name": "Simulator Runner", "phone": "+919000090000", "category": "3k", "shirt_size": "28", "request_key": str(uuid4()), "demo_only": True})
    assert simulator.status_code == 201
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(insert(entries).values(id=str(uuid4()), owner_hash="private-owner", request_key=str(uuid4()), name='=HYPERLINK("https://example.com")', email="runner@example.com", phone="+919000090001", category="7k", shirt_size="50", amount_paise=30000, currency="INR", order_id="order_admin_fixture", payment_id="pay_admin_fixture", status="PARTIALLY_REFUNDED", bib_number=1, created_at="2026-11-30T00:00:00+00:00"))
        connection.execute(insert(refunds).values(id="rfnd_admin_fixture", payment_id="pay_admin_fixture", amount=10000))
    engine.dispose()


def test_all_data_and_excel_are_protected_and_filtered(admin_site):
    client, password, database = admin_site
    seed_registrations(client, database)
    assert client.get("/api/admin/registrations").status_code == 401
    assert client.post("/api/admin/export").status_code == 401
    login = client.post("/api/admin/login", json={"password": password}).json()
    listed = client.get("/api/admin/registrations").json()
    assert listed["total"] == 2
    assert {row["source"] for row in listed["items"]} == {"razorpay", "simulator"}
    assert "owner_hash" not in str(listed) and "request_key" not in str(listed)
    assert client.get("/api/admin/registrations?query=9000090001").json()["total"] == 1
    assert client.get("/api/admin/registrations?query=%25").json()["total"] == 0
    assert client.get("/api/admin/registrations?query=%27%20OR%201%3D1--").json()["total"] == 0
    assert client.get("/api/admin/registrations?source=simulator&category=7k").json()["total"] == 0
    assert len(client.get("/api/admin/registrations?page_size=1&page=2").json()["items"]) == 1
    assert client.get("/api/admin/registrations?page_size=5000").status_code == 422
    assert client.post("/api/admin/export").status_code == 403
    exported = client.post("/api/admin/export?source=razorpay&category=7k&shirt_size=50&status=PARTIALLY_REFUNDED", headers={"X-Admin-CSRF": login["csrf"]})
    assert exported.status_code == 200
    assert "spreadsheetml.sheet" in exported.headers["content-type"]
    assert "no-store" in exported.headers["cache-control"]
    workbook = load_workbook(BytesIO(exported.content))
    sheet = workbook.active
    assert sheet.max_row == 2
    assert sheet["C2"].value.startswith("=HYPERLINK")
    assert sheet["C2"].data_type == "s"
    assert sheet["E2"].value == "+919000090001"
    assert sheet["H2"].value == 300
    assert sheet["O2"].value == 100
    workbook.close()


def test_throttle_persists_and_password_rotation_invalidates_sessions(admin_site):
    client, password, database = admin_site
    login = client.post("/api/admin/login", json={"password": password})
    old_token = client.cookies.get("event_admin_local")
    replacement = token_urlsafe(32)
    with patch.dict("os.environ", {"ADMIN_PASSWORD_HASH": PASSWORD_HASHER.hash(replacement)}):
        with TestClient(create_app(database), headers={"X-Demo-Request": "1", "Origin": "http://testserver"}) as restarted:
            restarted.cookies.set("event_admin_local", old_token)
            assert restarted.get("/api/admin/session").status_code == 401
    for _ in range(4):
        assert client.post("/api/admin/login", json={"password": "wrong"}).status_code == 401
    with TestClient(create_app(database), headers={"X-Demo-Request": "1", "Origin": "http://testserver"}) as restarted:
        assert restarted.post("/api/admin/login", json={"password": password}).status_code == 429
    assert client.get("/api/admin/session").status_code == 401
    assert client.post("/api/admin/logout", headers={"X-Admin-CSRF": login.json()["csrf"]}).status_code == 401


def test_hosted_cookie_security_and_admin_page_headers(admin_site):
    _, password, database = admin_site
    origin = "https://admin-preview.onrender.com"
    with patch.dict("os.environ", {"RENDER_EXTERNAL_HOSTNAME": "admin-preview.onrender.com"}):
        with TestClient(create_app(database), base_url=origin, headers={"X-Demo-Request": "1", "Origin": origin}) as hosted:
            login = hosted.post("/api/admin/login", json={"password": password})
            assert login.status_code == 200
            cookie = login.headers["set-cookie"]
            assert "__Host-event_admin=" in cookie and "Secure" in cookie and "HttpOnly" in cookie
            assert "Domain=" not in cookie
            page = hosted.get("/admin")
            assert page.status_code == 200
            assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
            assert "unsafe-inline" not in page.headers["content-security-policy"]
            assert page.headers["referrer-policy"] == "no-referrer"
            assert "noindex" in page.headers["x-robots-tag"]
            assert "Strict-Transport-Security" in page.headers
            assert hosted.get("/.env.admin-credentials.json").status_code == 404
            for path in ("/admin.css", "/admin.js", "/admin-download.svg", "/admin-logout.svg", "/admin-details.svg"):
                assert hosted.get(path).status_code == 200


def test_invalid_password_payloads_and_global_throttle(admin_site):
    client, password, database = admin_site
    for body in ({"password": ["secret"]}, {"password": "x" * 257}, [], {}):
        response = client.post("/api/admin/login", json=body)
        assert response.status_code == 400
        assert "secret" not in response.text
    assert client.post("/api/admin/login", content=b"x" * 4097, headers={"Content-Type": "application/json"}).status_code == 413
    assert client.post("/api/admin/login", content=b'{"password": "\\ud800"}', headers={"Content-Type": "application/json"}).status_code == 401
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(insert(attempts), [{"client_hash": str(index), "created_at": time.time()} for index in range(20)])
    engine.dispose()
    assert client.post("/api/admin/login", json={"password": password}).status_code == 429


def test_setup_creates_only_strong_hash_and_refuses_accidental_rotation(tmp_path):
    import importlib.util
    import json
    from pathlib import Path
    from dotenv import dotenv_values
    specification = importlib.util.spec_from_file_location("admin_setup", Path(__file__).resolve().parents[1] / "scripts/configure-admin.py")
    setup = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(setup)
    script = tmp_path / "scripts" / "configure-admin.py"
    with patch.object(setup, "__file__", str(script)), patch("sys.argv", [str(script)]):
        setup.main()
        password = json.loads((tmp_path / ".env.admin-credentials.json").read_text())["password"]
        saved = dotenv_values(tmp_path / ".env")
        assert len(password) >= 40
        assert PASSWORD_HASHER.verify(saved["ADMIN_PASSWORD_HASH"], password)
        assert password not in (tmp_path / ".env").read_text()
        with pytest.raises(SystemExit):
            setup.main()