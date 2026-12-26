from io import BytesIO
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import runpy
from secrets import token_urlsafe
import time
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from dotenv import dotenv_values
import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine, insert, select, update

from demo.admin import CashBatch, PASSWORD_HASHER, attempts, audit, cash_batches, event_day, postal_states, seed_postal_states, sessions
from demo.app import create_app, payments as demo_payments, registrations as demo_entries
from demo.razorpay_payments import bibs, entries, jobs, numbers, refunds
from demo.test_razorpay import PARTICIPANT_RULES

ORGANISER_TEST_PASSWORD = "event-fixture-passphrase"

@pytest.fixture
def admin_site(tmp_path):
    password = token_urlsafe(32)
    database = tmp_path / "admin.sqlite3"
    environment = {"ADMIN_PASSWORD_HASH": PASSWORD_HASHER.hash(password), "ORGANISER_PASSWORD_HASH": PASSWORD_HASHER.hash(ORGANISER_TEST_PASSWORD), "RENDER_EXTERNAL_HOSTNAME": ""}
    with patch.dict("os.environ", environment):
        with TestClient(create_app(database), headers={"X-Demo-Request": "1", "Origin": "http://testserver"}) as client:
            yield client, password, database


def test_admin_location_filters_and_full_result_counts(admin_site):
    client, password, database = admin_site
    assert client.get("/api/admin/registrations", params={"state": "tamil nadu"}).status_code == 401
    engine = create_engine(f"sqlite:///{database}")
    reference = json.loads((Path(__file__).resolve().parents[1] / "backend/app/config/india-postal-states.json").read_text(encoding="utf-8"))
    ambiguous_pin = reference["ambiguous_pincodes"][0]
    with engine.begin() as connection:
        seed_postal_states(connection)
        assert connection.scalar(select(postal_states.c.state).where(postal_states.c.pincode == "636109")) == "Tamil Nadu"
        assert connection.scalar(select(postal_states.c.state).where(postal_states.c.pincode == ambiguous_pin)) is None
        for index, (district, pincode, status) in enumerate([
            ("Salem", "636109", "CONFIRMED"), (" SALEM ", "636109", "PENDING"),
            ("Bengaluru", "560001", "PAID_CASH"), ("", "999999", "FAILED"),
            ("", ambiguous_pin, "FAILED"),
        ]):
            connection.execute(insert(entries).values(id=str(uuid4()), owner_hash="location-fixture", request_key=str(uuid4()), name=f"Location Runner {index}", email="location@example.com", phone="+919000090000", category="3k", shirt_size="36", amount_paise=25000, currency="INR", district=district, pincode=pincode, status=status, payment_mode="live", payment_method="cash" if status == "PAID_CASH" else "razorpay", created_at="2026-12-19T00:00:00+00:00"))
    client.headers["X-Admin-CSRF"] = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    result = client.get("/api/admin/registrations", params={"page_size": 1}).json()
    assert result["total"] == 5 and len(result["items"]) == 1
    assert {item["value"]: item["count"] for item in result["locations"]["districts"]} == {"salem": 2, "bengaluru": 1, "__unknown__": 2}
    assert {item["value"]: item["count"] for item in result["locations"]["states"]} == {"tamil nadu": 2, "karnataka": 1, "__unknown__": 2}
    for filters, expected in [({"district": "sAlEm"}, 2), ({"state": "Tamil Nadu"}, 2), ({"state": "tamil nadu", "status": "PENDING"}, 1), ({"state": "karnataka", "source": "cash"}, 1), ({"district": "salem", "state": "karnataka"}, 0), ({"state": "__unknown__"}, 2), ({"district": "%"}, 0), ({"query": "Location Runner 0"}, 1)]:
        response = client.get("/api/admin/registrations", params=filters)
        assert response.status_code == 200
        filtered = response.json()
        assert filtered["total"] == expected
        assert sum(item["count"] for item in filtered["locations"]["states"]) == expected
        assert sum(item["count"] for item in filtered["locations"]["districts"]) == expected
        assert len(filtered["location_options"]["states"]) == 3
    exported = client.post("/api/admin/export", params={"state": "karnataka"})
    assert exported.status_code == 200
    workbook = load_workbook(BytesIO(exported.content), read_only=True)
    rows = list(workbook.active.values)
    assert len(rows) == 2
    assert rows[1][rows[0].index("State / UT (PIN reference)")] == "Karnataka"
    workbook.close()
    engine.dispose()


def test_on_spot_cash_minimal_fields_and_shared_numbers(admin_site):
    client, password, database = admin_site
    payload = {"request_key": str(uuid4()), "name": "Quick Runner", "tshirt_name": "  Quick Runner  ", "category": "7k", "phone": "+919000090000", "cash_received": True}
    endpoint = "/api/admin/on-spot-registrations"
    assert client.post(endpoint, json=payload).status_code == 401
    csrf = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    assert client.post(endpoint, json=payload).status_code == 403
    client.headers["X-Admin-CSRF"] = csrf
    for changes in ({"cash_received": False}, {"cash_received": "true"}, {"phone": "123"}, {"category": "10k"}, {"tshirt_name": "   "}, {"tshirt_name": "bad\nname"}, {"amount_paise": 1}):
        assert client.post(endpoint, json={**payload, **changes}).status_code == 422
    normal = client.post("/api/admin/cash-registrations", json=cash_payload()).json()
    assert normal["participants"][0]["registration_number"] == "AK 260001"
    with patch("demo.razorpay_payments.datetime", wraps=datetime) as clock:
        clock.now.return_value = datetime(2026, 12, 27, tzinfo=timezone.utc)
        assert client.get("/api/payments/config").json()["registration_open"] is False
        result = client.post(endpoint, json=payload)
    assert result.status_code == 201
    saved = result.json()
    assert saved["registration_number"] == "AK 260002" and saved["total_paise"] == 30000
    assert client.post(endpoint, json=payload).json() == saved
    assert client.post(endpoint, json={**payload, "name": "Changed Runner"}).status_code == 409
    next_result = client.post(endpoint, json={**payload, "request_key": str(uuid4()), "category": "3k"}).json()
    assert next_result["registration_number"] == "AK 260003" and next_result["total_paise"] == 25000
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        row = connection.execute(select(entries).where(entries.c.id == saved["id"])).mappings().one()
        assert row["status"] == "PAID_CASH" and row["payment_method"] == "cash"
        assert row["tshirt_name"] == payload["tshirt_name"]
        for field in ("email", "shirt_size", "date_of_birth", "prize_division", "district", "pincode", "policy_version", "policy_accepted_at"):
            assert row[field] == ""
        assert row["is_differently_abled"] is None and row["guardian_consent"] is False and row["rules_acknowledged"] is False
        assert len(connection.execute(select(audit).where(audit.c.action == "on_spot_cash_created")).all()) == 2
    listed = next(item for item in client.get("/api/admin/registrations").json()["items"] if item["id"] == saved["id"])
    assert listed["registration_number"] == saved["registration_number"] and listed["race_day_age"] is None
    assert listed["can_delete"] is False
    assert client.post("/api/admin/export").status_code == 200
    for kind, expected in (("contacts", (payload["name"], payload["phone"])), ("tshirts", (payload["tshirt_name"], "", saved["registration_number"]))):
        response = client.post("/api/admin/export", params={"export_type": kind, "query": saved["registration_number"]})
        assert response.status_code == 200
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        values = list(workbook.active.values)
        assert len(values) == 2 and tuple(value or "" for value in values[1]) == expected
        workbook.close()
    client.headers["X-Organiser-CSRF"] = client.post("/api/organiser/login", json={"password": ORGANISER_TEST_PASSWORD}).json()["csrf"]
    organiser = client.get("/api/organiser/event-day", params={"number": "0002"}).json()
    assert organiser["items"][0]["id"] == saved["id"] and organiser["items"][0]["tshirt_name"] == payload["tshirt_name"]
    engine.dispose()


def test_admin_cash_registration_remains_open_after_public_cutoff(admin_site):
    client, password, _ = admin_site
    with patch("demo.razorpay_payments.datetime", wraps=datetime) as clock:
        clock.now.return_value = datetime(2026, 12, 22, tzinfo=timezone.utc)
        assert client.get("/api/payments/config").json()["registration_open"] is False
        session = client.post("/api/admin/login", json={"password": password}).json()
        client.headers["X-Admin-CSRF"] = session["csrf"]
        response = client.post("/api/admin/cash-registrations", json=cash_payload())
        assert response.status_code == 201
        assert response.json()["participants"][0]["registration_number"]


@pytest.mark.parametrize("created,affected", [(datetime(2026, 12, 22, 18, 29, 59, tzinfo=timezone.utc), False), (datetime(2026, 12, 22, 18, 30, tzinfo=timezone.utc), True), (datetime(2026, 12, 23), True)])
def test_cash_printing_notice_uses_registration_date(admin_site, created, affected):
    client, password, _ = admin_site
    client.headers["X-Admin-CSRF"] = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    with patch("demo.admin.datetime", wraps=datetime) as clock:
        clock.now.return_value = created
        response = client.post("/api/admin/cash-registrations", json=cash_payload())
        assert response.status_code == 201
    participant_id = response.json()["participants"][0]["id"]
    participant = next(item for item in client.get("/api/admin/registrations").json()["items"] if item["id"] == participant_id)
    assert bool(participant["tshirt_printing_notice"]) is affected
    if affected:
        assert "without personalised name printing" in participant["tshirt_printing_notice"]


def test_event_day_lookup_and_independent_audited_statuses(admin_site):
    client, password, database = admin_site
    assert client.get("/api/organiser/event-day?number=0001").status_code == 401
    session = client.post("/api/admin/login", json={"password": password}).json()
    client.headers["X-Admin-CSRF"] = session["csrf"]
    participant = client.post("/api/admin/cash-registrations", json=cash_payload()).json()["participants"][0]
    assert client.get("/api/organiser/event-day").status_code == 401
    organiser = client.post("/api/organiser/login", json={"password": ORGANISER_TEST_PASSWORD}).json()
    client.headers["X-Organiser-CSRF"] = organiser["csrf"]
    suffix = participant["registration_number"].replace(" ", "")[-4:]
    endpoint = f"/api/organiser/event-day/{participant['id']}"
    lookup = f"/api/organiser/event-day?number={suffix}"
    initial = client.get(lookup).json()
    assert initial["totals"] == {"participants": 1, "tshirt_given": 0, "goodies_given": 0, "attended": 0}
    item = initial["items"][0]
    assert item["revision"] == 0
    payload = {"revision": 0, "registration_revision": item["registration_revision"], "tshirt_given": True, "goodies_given": False, "attended": False}
    assert client.patch(endpoint, json=payload, headers={"X-Organiser-CSRF": ""}).status_code == 403
    assert client.patch(endpoint, json=payload, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.patch(endpoint, json={**payload, "attended": "true"}).status_code == 422
    response = client.patch(endpoint, json=payload)
    assert response.status_code == 200
    saved = response.json()
    assert saved["tshirt_given"] is True and saved["tshirt_given_at"]
    assert saved["goodies_given"] is False and saved["attended"] is False
    assert saved["revision"] == 1
    assert client.patch(endpoint, json=payload).status_code == 409
    payload["revision"] = 1
    assert client.patch(endpoint, json=payload).json()["revision"] == 1
    payload.update(goodies_given=True, attended=True)
    saved = client.patch(endpoint, json=payload).json()
    assert saved["revision"] == 2 and saved["attended_at"] and saved["goodies_given_at"]
    assert saved["tshirt_given_at"] == response.json()["tshirt_given_at"]
    payload.update(revision=2, tshirt_given=False)
    corrected = client.patch(endpoint, json=payload).json()
    assert corrected["revision"] == 3 and corrected["tshirt_given_at"] is None
    assert corrected["goodies_given"] is True and corrected["attended"] is True
    assert client.get(lookup).json()["totals"] == {"participants": 1, "tshirt_given": 0, "goodies_given": 1, "attended": 1}
    assert client.get("/api/organiser/event-day?number=9999").json()["items"] == []
    assert len(client.get("/api/organiser/event-day").json()["items"]) == 1
    for number in ("1", "001", "00001", "AK260001", "9000090000", "name", "%25"):
        assert client.get(f"/api/organiser/event-day?number={number}").status_code == 422
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        history = connection.execute(select(audit).where(audit.c.action == "event_day_updated").order_by(audit.c.id)).mappings().all()
        assert len(history) == 3
        assert json.loads(history[-1]["fields"])["tshirt_given_at"] == {"before": response.json()["tshirt_given_at"], "after": None}
        assert connection.scalar(select(entries.c.status).where(entries.c.id == participant["id"])) == "PAID_CASH"
        assert connection.scalar(select(entries.c.revision).where(entries.c.id == participant["id"])) == item["registration_revision"]
        assert connection.scalar(select(event_day.c.revision)) == 3
    with engine.begin() as connection:
        connection.execute(update(entries).where(entries.c.id == participant["id"]).values(revision=2))
    assert client.patch(endpoint, json={**payload, "revision": 3}).status_code == 409
    with TestClient(create_app(database), headers={"X-Demo-Request": "1", "Origin": "http://testserver"}) as restarted:
        assert restarted.post("/api/organiser/login", json={"password": ORGANISER_TEST_PASSWORD}).status_code == 200
        restored = restarted.get(lookup).json()["items"][0]
        assert restored["revision"] == 3
        assert restored["tshirt_given"] is False
        assert restored["goodies_given"] is True and restored["attended"] is True
    engine.dispose()


@pytest.mark.parametrize("status,mode,has_number,eligible", [
    ("CONFIRMED", "live", True, True), ("CONFIRMED", "test", True, False),
    ("PENDING", "live", True, False), ("REFUNDED", "live", True, False),
    ("CONFIRMED", "live", False, False),
])
def test_event_day_requires_paid_real_entry_and_issued_number(admin_site, status, mode, has_number, eligible):
    client, password, database = admin_site
    identifier = str(uuid4())
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(insert(entries).values(id=identifier, owner_hash="event-fixture", request_key=str(uuid4()), name="Event Runner", email="event@example.com", phone="+919000090000", category="3k", shirt_size="36", amount_paise=25000, currency="INR", status=status, payment_mode=mode, created_at="2026-12-21T00:00:00+00:00"))
        if has_number:
            connection.execute(insert(numbers).values(registration_id=identifier, code="AK260813"))
    session = client.post("/api/organiser/login", json={"password": ORGANISER_TEST_PASSWORD}).json()
    client.headers["X-Organiser-CSRF"] = session["csrf"]
    result = client.get("/api/organiser/event-day?number=0813").json()
    assert len(result["items"]) == int(eligible)
    assert len(client.get("/api/organiser/event-day", params={"phone": "9000090000"}).json()["items"]) == int(eligible)
    assert result["totals"]["participants"] == int(eligible)
    response = client.patch(f"/api/organiser/event-day/{identifier}", json={"revision": 0, "registration_revision": 1, "tshirt_given": False, "goodies_given": True, "attended": False})
    assert response.status_code == (200 if eligible else 404)
    engine.dispose()


def test_organiser_phone_lookup_returns_all_exact_matches(admin_site):
    client, _, database = admin_site
    endpoint = "/api/organiser/event-day"
    assert client.get(endpoint, params={"phone": "9000090000"}).status_code == 401
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        for index, phone in enumerate(["+919000090000", "9000090000", "+919000090001"]):
            identifier = str(uuid4())
            connection.execute(insert(entries).values(id=identifier, owner_hash="phone-fixture", request_key=str(uuid4()), name=f"Runner {index}", tshirt_name=f"  Print {index}  ", email="event@example.com", phone=phone, category="3k", shirt_size="36", amount_paise=25000, currency="INR", status="CONFIRMED", payment_mode="live", created_at="2026-12-23T08:00:00+00:00"))
            connection.execute(insert(numbers).values(registration_id=identifier, code=f"AK 26081{index}"))
    assert client.post("/api/organiser/login", json={"password": ORGANISER_TEST_PASSWORD}).status_code == 200
    for phone in ("9000090000", "+919000090000"):
        response = client.get(endpoint, params={"phone": phone})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store, private"
        result = response.json()
        assert result["total"] == 2 and result["totals"]["participants"] == 3
        assert [(item["registration_number"], item["name"], item["tshirt_name"]) for item in result["items"]] == [(f"AK 26081{index}", f"Runner {index}", f"  Print {index}  ") for index in range(2)]
    assert client.get(endpoint, params={"phone": "9000090000", "number": "0811"}).json()["total"] == 1
    assert client.get(endpoint, params={"phone": "9000090000", "category": "7k"}).json()["total"] == 0
    assert client.get(endpoint, params={"phone": "9000090000", "tshirt": "given"}).json()["total"] == 0
    assert client.get(endpoint, params={"phone": "9000090000", "page_size": 1, "page": 2}).json()["items"][0]["name"] == "Runner 1"
    assert client.get(endpoint, params={"phone": "9000099999"}).json()["items"] == []
    for phone in ("90000", "90000900000", "1234567890", "919000090000", "%", "Runner", ""):
        assert client.get(endpoint, params={"phone": phone}).status_code == 422
    engine.dispose()


def test_organiser_filters_counts_and_pagination(admin_site):
    client, password, _ = admin_site
    admin = client.post("/api/admin/login", json={"password": password}).json()
    client.headers["X-Admin-CSRF"] = admin["csrf"]
    participants = client.post("/api/admin/cash-registrations", json=cash_payload(3)).json()["participants"]
    login = client.post("/api/organiser/login", json={"password": ORGANISER_TEST_PASSWORD}).json()
    client.headers["X-Organiser-CSRF"] = login["csrf"]
    endpoint = "/api/organiser/event-day"
    assert client.patch(f"{endpoint}/{participants[0]['id']}", json={"revision": 0, "registration_revision": 1, "tshirt_given": True, "goodies_given": False, "attended": False}).status_code == 200
    all_records = client.get(endpoint).json()
    assert all_records["totals"] == {"participants": 3, "tshirt_given": 1, "goodies_given": 0, "attended": 0}
    assert all_records["pending"] == {"tshirt_given": 2, "goodies_given": 3, "attended": 3}
    pending = client.get(endpoint, params={"tshirt": "pending", "page_size": 1}).json()
    assert pending["total"] == 2 and len(pending["items"]) == 1
    assert pending["items"][0]["tshirt_given"] is False
    second = client.get(endpoint, params={"tshirt": "pending", "page_size": 1, "page": 2}).json()
    assert second["items"][0]["id"] != pending["items"][0]["id"]
    assert client.get(endpoint, params={"tshirt": "given", "attendance": "pending"}).json()["total"] == 1
    assert client.get(endpoint, params={"goodies": "given"}).json()["total"] == 0
    assert client.get(endpoint, params={"category": "7k"}).json()["totals"]["participants"] == 1
    assert client.get(endpoint, params={"tshirt": "invalid"}).status_code == 422
    assert client.get(endpoint, params={"page_size": 101}).status_code == 422
    assert client.get(endpoint).headers["cache-control"] == "no-store, private"


def test_organiser_page_contains_no_admin_controls(admin_site):
    client, _, _ = admin_site
    response = client.get("/organiser")
    assert response.status_code == 200
    assert 'src="/organiser.js"' in response.text
    assert 'name="tshirt"' in response.text and 'value="pending"' in response.text
    for value in ('id="export"', 'id="new-cash"', 'id="delete-selected"', 'href="/admin"'):
        assert value not in response.text
    assert response.headers["x-robots-tag"] == "noindex, nofollow, noarchive"
    assert 'id="event-day-tab"' not in client.get("/admin").text


def test_organiser_access_cannot_unlock_admin(admin_site):
    client, password, _ = admin_site
    assert client.post("/api/organiser/login", json={"password": password}).status_code == 401
    login = client.post("/api/organiser/login", json={"password": ORGANISER_TEST_PASSWORD})
    assert login.status_code == 200
    assert "HttpOnly" in login.headers["set-cookie"]
    assert client.get("/api/organiser/event-day").status_code == 200
    for path in ("/api/admin/session", "/api/admin/registrations"):
        assert client.get(path).status_code == 401
    for path in ("/api/admin/export", "/api/admin/cash-registrations", "/api/admin/registrations/delete"):
        assert client.post(path, json={}).status_code == 401
    token = client.cookies.get("event_organiser_local")
    client.cookies.set("event_admin_local", token)
    assert client.get("/api/admin/registrations").status_code == 401
    assert client.post("/api/organiser/logout", headers={"X-Organiser-CSRF": login.json()["csrf"]}).status_code == 204
    assert client.get("/api/organiser/event-day").status_code == 401


def test_organiser_throttle_does_not_lock_admin(admin_site):
    client, password, _ = admin_site
    for _ in range(5):
        assert client.post("/api/organiser/login", json={"password": "wrong"}).status_code == 401
    limited = client.post("/api/organiser/login", json={"password": ORGANISER_TEST_PASSWORD})
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "900"
    assert client.post("/api/admin/login", json={"password": password}).status_code == 200
    assert client.get("/api/admin/registrations").status_code == 200


def test_organiser_missing_configuration_fails_closed(admin_site):
    _, password, database = admin_site
    with patch.dict("os.environ", {"ORGANISER_PASSWORD_HASH": ""}):
        with TestClient(create_app(database), headers={"X-Demo-Request": "1", "Origin": "http://testserver"}) as client:
            assert client.post("/api/organiser/login", json={"password": password}).status_code == 503
            assert client.get("/api/organiser/event-day").status_code == 503
            assert client.post("/api/admin/login", json={"password": password}).status_code == 200
            assert client.get("/organiser").status_code == 200


@pytest.mark.parametrize("hosted", [False, True])
def test_organiser_setup_stores_only_hash_and_preserves_admin(tmp_path, capsys, hosted):
    configure = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "configure-admin.py"))["configure_organiser"]
    local = tmp_path / ".env"
    local.write_text("ADMIN_PASSWORD_HASH='existing-admin-fixture'\n", encoding="utf-8")
    environment = tmp_path / (".env.hosted-organiser" if hosted else ".env")
    original = local.read_text(encoding="utf-8")
    for values in (["short"], ["valid-fixture", "mismatched-fixture"]):
        answers = iter(values)
        with patch.dict(configure.__globals__, {"getpass": lambda _: next(answers)}), pytest.raises(SystemExit):
            configure(tmp_path, hosted=hosted)
        assert local.read_text(encoding="utf-8") == original
        assert not dotenv_values(environment).get("ORGANISER_PASSWORD_HASH")
    with patch.dict(configure.__globals__, {"getpass": lambda _: ORGANISER_TEST_PASSWORD}):
        configure(tmp_path, hosted=hosted)
        first_hash = dotenv_values(environment)["ORGANISER_PASSWORD_HASH"]
        assert PASSWORD_HASHER.verify(first_hash, ORGANISER_TEST_PASSWORD)
        with pytest.raises(SystemExit, match="--rotate"):
            configure(tmp_path, hosted=hosted)
        configure(tmp_path, hosted=hosted, rotate=True)
    assert dotenv_values(environment)["ORGANISER_PASSWORD_HASH"] != first_hash
    assert dotenv_values(local)["ADMIN_PASSWORD_HASH"] == "existing-admin-fixture"
    assert ORGANISER_TEST_PASSWORD not in environment.read_text(encoding="utf-8")
    assert ORGANISER_TEST_PASSWORD not in capsys.readouterr().out
    assert not list(tmp_path.glob("*credentials*"))
    if hosted:
        assert local.read_text(encoding="utf-8") == original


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


@pytest.mark.parametrize("order_id", [None, "order_failed_duplicate"])
def test_admin_delete_is_confirmed_authenticated_and_atomic(admin_site, order_id):
    client, password, database = admin_site
    identifier = str(uuid4())
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(insert(entries).values(id=identifier, owner_hash="delete-fixture", request_key=str(uuid4()), name="Unpaid duplicate", email="duplicate@example.com", phone="+919000090001", category="3k", shirt_size="36", amount_paise=25000, currency="INR", status="FAILED", order_id=order_id, created_at="2026-12-18T00:00:00+00:00"))
    payload = {"confirmation": "DELETE", "entries": [{"id": identifier, "source": "razorpay", "revision": 1, "status": "FAILED"}]}
    endpoint = "/api/admin/registrations/delete"
    assert client.post(endpoint, json=payload).status_code == 401
    session = client.post("/api/admin/login", json={"password": password}).json()
    assert client.post(endpoint, json=payload).status_code == 403
    client.headers["X-Admin-CSRF"] = session["csrf"]
    assert client.post(endpoint, json=payload, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post(endpoint, json={**payload, "confirmation": ""}).status_code == 422
    listed = client.get("/api/admin/registrations").json()["items"][0]
    assert listed["can_delete"] is True
    missing = {**payload["entries"][0], "id": str(uuid4())}
    assert client.post(endpoint, json={**payload, "entries": [*payload["entries"], missing]}).status_code == 409
    assert client.get("/api/admin/registrations").json()["total"] == 1
    response = client.post(endpoint, json=payload)
    assert response.status_code == 200
    assert response.json() == {"deleted": 1}
    assert client.get("/api/admin/registrations").json()["total"] == 0
    with engine.connect() as connection:
        assert connection.execute(select(entries).where(entries.c.id == identifier)).first() is None
        record = connection.execute(select(audit).where(audit.c.record_id == identifier)).mappings().one()
        assert record["action"] == "registration_deleted"
        assert "duplicate@example.com" not in record["fields"]
        assert json.loads(record["fields"])["order_id"] == order_id
    assert client.post(endpoint, json=payload).status_code == 409
    engine.dispose()


@pytest.mark.parametrize("protection", [
    "CONFIRMED", "PAID_CASH", "REFUNDED", "PARTIALLY_REFUNDED", "CREATING_ORDER", "UNKNOWN",
    "cash", "payment_id", "bib_number", "upgrade_cash_paise", "receipt_reference",
    "cash_batch_id", "number", "blank_number", "bib_history", "confirmation", "revision", "status",
])
def test_admin_delete_protects_history_and_stale_batches(admin_site, protection):
    client, password, database = admin_site
    session = client.post("/api/admin/login", json={"password": password}).json()
    client.headers["X-Admin-CSRF"] = session["csrf"]
    identifiers = [str(uuid4()), str(uuid4())]
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        for identifier in identifiers:
            connection.execute(insert(entries).values(id=identifier, owner_hash="delete-fixture", request_key=str(uuid4()), name="Unpaid duplicate", email="duplicate@example.com", phone="+919000090001", category="3k", shirt_size="36", amount_paise=25000, currency="INR", status="FAILED", created_at="2026-12-18T00:00:00+00:00"))
        if protection in {"number", "blank_number"}:
            connection.execute(insert(numbers).values(registration_id=identifiers[1], code="AK 260754" if protection == "number" else None))
        elif protection == "bib_history":
            connection.execute(insert(bibs).values(registration_id=identifiers[1]))
        elif protection == "confirmation":
            connection.execute(insert(jobs).values(registration_id=identifiers[1]))
        else:
            changes = {
                "cash": {"payment_method": "cash"}, "revision": {"revision": 2}, "status": {"status": "PENDING"},
                "payment_id": {"payment_id": "pay_protected"},
                "bib_number": {"bib_number": 1}, "upgrade_cash_paise": {"upgrade_cash_paise": 5000},
                "receipt_reference": {"receipt_reference": "receipt-protected"}, "cash_batch_id": {"cash_batch_id": "batch-protected"},
            }.get(protection, {"status": protection})
            connection.execute(update(entries).where(entries.c.id == identifiers[1]).values(**changes))
    payload = {"confirmation": "DELETE", "entries": [{"id": identifier, "source": "razorpay", "revision": 1, "status": "FAILED"} for identifier in identifiers]}
    current = next(row for row in client.get("/api/admin/registrations").json()["items"] if row["id"] == identifiers[1])
    if protection not in {"revision", "status"}:
        assert current["can_delete"] is False
        assert current["deletion_blocked_reason"]
        payload["entries"][1].update(source=current["source"], status=current["status"])
    assert client.post("/api/admin/registrations/delete", json=payload).status_code == 409
    with engine.connect() as connection:
        assert len(connection.execute(select(entries)).all()) == 2
        assert connection.execute(select(audit)).first() is None
        if protection in {"number", "blank_number"}:
            assert connection.execute(select(numbers)).first() is not None
    engine.dispose()


@pytest.mark.parametrize("outcome", ["pending", "failed", "cancelled", "success"])
def test_admin_delete_simulator_and_batch_validation(admin_site, outcome):
    client, password, database = admin_site
    client.get("/api/demo/config")
    saved = client.post("/api/demo/registrations", json={"name": "Simulator duplicate", "phone": "+919000090000", "category": "3k", "shirt_size": "28", "request_key": str(uuid4()), "demo_only": True}).json()
    if outcome != "pending":
        assert client.post(f"/api/demo/registrations/{saved['id']}/payment", json={"outcome": outcome}).status_code == 200
    session = client.post("/api/admin/login", json={"password": password}).json()
    client.headers["X-Admin-CSRF"] = session["csrf"]
    item = {"id": saved["id"], "source": "simulator", "revision": 0, "status": outcome.upper()}
    endpoint = "/api/admin/registrations/delete"
    for selection in ([], [item, item], [item] * 101):
        assert client.post(endpoint, json={"confirmation": "DELETE", "entries": selection}).status_code == 422
    response = client.post(endpoint, json={"confirmation": "DELETE", "entries": [item]})
    assert response.status_code == (409 if outcome == "success" else 200)
    assert client.get("/api/admin/registrations").json()["total"] == (1 if outcome == "success" else 0)
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        assert (connection.execute(select(demo_entries).where(demo_entries.c.id == saved["id"])).first() is not None) == (outcome == "success")
        assert (connection.execute(select(demo_payments).where(demo_payments.c.registration_id == saved["id"])).first() is not None) == (outcome == "success")
    engine.dispose()


@pytest.mark.parametrize("export_type", ["tshirts", "contacts"])
def test_paid_exports_are_private_paid_only_and_filtered(admin_site, export_type):
    client, password, database = admin_site
    endpoint = f"/api/admin/export?export_type={export_type}"
    assert client.post(endpoint).status_code == 401
    session = client.post("/api/admin/login", json={"password": password}).json()
    assert client.post(endpoint).status_code == 403
    client.headers["X-Admin-CSRF"] = session["csrf"]
    assert client.post(endpoint, headers={"Origin": "https://evil.example"}).status_code == 403
    payload = cash_payload(50)
    payload["participants"][0]["tshirt_name"] = '=HYPERLINK("https://example.com")'
    payload["participants"][1]["tshirt_name"] = "  \u0ba4\u0bae\u0bbf\u0bb4\u0bcd  Runner  "
    saved = client.post("/api/admin/cash-registrations", json=payload).json()["participants"]
    seed_registrations(client, database)
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        for index in (0, 1):
            connection.execute(update(entries).where(entries.c.id == saved[index]["id"]).values(name=payload["participants"][index]["tshirt_name"]))
        for index, (method, mode, status) in enumerate([
            ("razorpay", "live", "CONFIRMED"),
            ("razorpay", "test", "CONFIRMED"),
            ("razorpay", "live", "PENDING"),
            ("razorpay", "live", "FAILED"),
            ("razorpay", "live", "PARTIALLY_REFUNDED"),
            ("razorpay", "live", "REFUNDED"),
            ("cash", "test", "PENDING"),
        ], start=1):
            connection.execute(update(entries).where(entries.c.id == saved[index]["id"]).values(payment_method=method, payment_mode=mode, status=status))
        connection.execute(numbers.delete().where(numbers.c.registration_id == saved[8]["id"]))
    engine.dispose()
    exported = client.post(endpoint)
    assert exported.status_code == 200
    filename = "paid-contacts.xlsx" if export_type == "contacts" else "tshirt-printing.xlsx"
    assert f'filename="{filename}"' in exported.headers["content-disposition"]
    assert "no-store" in exported.headers["cache-control"]
    workbook = load_workbook(BytesIO(exported.content))
    assert workbook.sheetnames == ["Paid contacts" if export_type == "contacts" else "T-shirt printing"]
    sheet = workbook.active
    if export_type == "contacts":
        expected = [(participant["tshirt_name"] if index in (0, 1) else participant["name"], participant["phone"]) for index, participant in enumerate(payload["participants"]) if index in (0, 1) or index >= 8]
        header = ("Participant name", "Contact number")
        assert list(sheet.values) == [header, *sorted(expected)]
        assert all(cell.data_type == "s" for row in sheet.iter_rows(min_row=2) for cell in row)
        assert sheet.max_column == 2 and sheet.max_row == 45
        assert sheet.auto_filter.ref == "A1:B45"
    else:
        expected = [(payload["participants"][index]["tshirt_name"], "36", saved[index]["registration_number"]) for index in [0, 1, *range(9, 50)]]
        header = ("T-shirt printing name", "T-shirt size", "Registration number")
        assert list(sheet.values) == [header, *expected]
        assert sheet["A2"].data_type == "s"
        assert sheet.max_column == 3 and sheet.max_row == 44
        assert sheet.auto_filter.ref == "A1:C44"
    assert sheet.freeze_panes == "A2"
    workbook.close()
    filtered = load_workbook(BytesIO(client.post(endpoint + "&source=razorpay&category=7k&shirt_size=36").content))
    assert list(filtered.active.values)[1:] == [expected[1]]
    filtered.close()
    empty = load_workbook(BytesIO(client.post(endpoint + "&status=REFUNDED").content))
    assert list(empty.active.values) == [header]
    empty.close()
    assert client.post("/api/admin/export?export_type=unknown").status_code == 422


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


def cash_payload(count=1):
    return {"request_key": str(uuid4()), "group_name": "School batch", "receipt_reference": "CASH-" + str(uuid4()), "cash_received": True,
            "participants": [{"name": f"School Runner {index + 1}", "phone": "+919000090000", "category": "3k" if index % 2 == 0 else "7k", "shirt_size": "36", "area_name": "Kalpaganur", "post": "Kalpaganur", "taluk": "Attur", "district": "Salem", "pincode": "636109", **PARTICIPANT_RULES} for index in range(count)]}


def test_cash_batch_is_protected_atomic_and_idempotent(admin_site):
    client, password, database = admin_site
    payload = cash_payload(50)
    endpoint = "/api/admin/cash-registrations"
    assert client.post(endpoint, json=payload).status_code == 401
    session = client.post("/api/admin/login", json={"password": password}).json()
    assert client.post(endpoint, json=payload).status_code == 403
    client.headers["X-Admin-CSRF"] = session["csrf"]
    assert client.post(endpoint, json=payload, headers={"Origin": "https://evil.example"}).status_code == 403
    bad = cash_payload(50)
    bad["participants"][-1]["pincode"] = "123"
    assert client.post(endpoint, json=bad).status_code == 422
    assert client.get("/api/admin/registrations").json()["total"] == 0
    with patch("requests.sessions.Session.request", side_effect=AssertionError("Cash must not call the payment provider")):
        response = client.post(endpoint, json=payload)
    assert response.status_code == 201, response.text
    batch = response.json()
    assert batch["total_paise"] == 1375000
    assert [row["registration_number"] for row in batch["participants"]] == [f"AK 26{index:04d}" for index in range(1, 53) if index not in {9, 23}]
    assert client.post(endpoint, json=payload).json() == batch
    legacy = CashBatch.model_validate(payload).model_dump(mode="json")
    for participant in legacy["participants"]:
        participant.pop("is_differently_abled")
    legacy_digest = hashlib.sha256(json.dumps(legacy, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        assert connection.scalar(select(cash_batches.c.request_digest)) == legacy_digest
    engine.dispose()
    assert client.post(endpoint, json={**payload, "group_name": "Other school"}).status_code == 409
    assert client.post(endpoint, json={**payload, "request_key": str(uuid4())}).status_code == 409
    assert client.post(endpoint, json={**cash_payload(), "cash_received": False}).status_code == 422
    assert client.get("/api/admin/registrations?source=cash&status=PAID_CASH").json()["total"] == 50
    assert client.get("/api/admin/registrations", params={"query": "AK 260050"}).json()["total"] == 1
    exported = client.post("/api/admin/export?source=cash")
    workbook = load_workbook(BytesIO(exported.content))
    rows = list(workbook.active.values)
    assert len(rows) == 51
    assert "Registration number" in rows[0] and "Cash receipt reference" in rows[0]
    assert rows[1][rows[0].index("PIN code")] == "636109"
    assert rows[1][rows[0].index("T-shirt printing name")] == PARTICIPANT_RULES["tshirt_name"]
    assert rows[1][rows[0].index("Rules version")] == "2026-12-22-r3"
    workbook.close()


def test_differently_abled_cash_is_saved_counted_and_exported(admin_site):
    client, password, _ = admin_site
    client.headers["X-Admin-CSRF"] = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    payload = cash_payload(3)
    payload["participants"][0]["is_differently_abled"] = True
    payload["participants"][1]["is_differently_abled"] = False
    response = client.post("/api/admin/cash-registrations", json=payload)
    assert response.status_code == 201, response.text
    listing = client.get("/api/admin/registrations").json()
    assert listing["differently_abled_paid_count"] == 1
    by_name = {row["name"]: row for row in listing["items"]}
    assert by_name["School Runner 1"]["is_differently_abled"] is True
    assert by_name["School Runner 2"]["is_differently_abled"] is False
    assert by_name["School Runner 3"]["is_differently_abled"] is None
    assert client.get("/api/admin/registrations?differently_abled=yes").json()["total"] == 1
    assert client.get("/api/admin/registrations?differently_abled=not_selected").json()["total"] == 1
    assert client.get("/api/admin/registrations?differently_abled=not_recorded").json()["total"] == 1
    assert client.get("/api/admin/registrations?category=7k").json()["differently_abled_paid_count"] == 0
    workbook = load_workbook(BytesIO(client.post("/api/admin/export").content))
    rows = list(workbook.active.values)
    column = rows[0].index("Differently abled (self-declared)")
    assert {row[column] for row in rows[1:]} == {"Yes", "Not selected", "Not recorded"}
    workbook.close()
    identifier = response.json()["participants"][0]["id"]
    correction = {**payload["participants"][0], "name": "Corrected opt-in", "revision": 1}
    correction.pop("is_differently_abled")
    assert client.patch(f"/api/admin/registrations/{identifier}", json=correction).status_code == 200
    assert client.get("/api/admin/registrations").json()["differently_abled_paid_count"] == 1
    correction.update(revision=2, is_differently_abled=False)
    assert client.patch(f"/api/admin/registrations/{identifier}", json=correction).status_code == 200
    assert client.get("/api/admin/registrations").json()["differently_abled_paid_count"] == 0


def test_differently_abled_count_excludes_test_unpaid_and_refunded_entries(admin_site):
    client, password, database = admin_site
    client.headers["X-Admin-CSRF"] = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    payload = cash_payload(7)
    for participant in payload["participants"]:
        participant["is_differently_abled"] = True
    saved = client.post("/api/admin/cash-registrations", json=payload).json()["participants"]
    cases = [("live", "CONFIRMED"), ("test", "CONFIRMED"), ("live", "PENDING"), ("live", "FAILED"), ("live", "REFUNDED"), ("live", "PARTIALLY_REFUNDED")]
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        for participant, (mode, status) in zip(saved[1:], cases):
            connection.execute(update(entries).where(entries.c.id == participant["id"]).values(payment_method="razorpay", payment_mode=mode, status=status))
    engine.dispose()
    listing = client.get("/api/admin/registrations?page_size=1&page=2").json()
    assert len(listing["items"]) == 1 and listing["total"] == 7
    assert listing["differently_abled_paid_count"] == 2
    assert client.get("/api/admin/registrations?source=cash").json()["differently_abled_paid_count"] == 1
    assert client.get("/api/admin/registrations?source=razorpay").json()["differently_abled_paid_count"] == 1
    assert client.get("/api/admin/registrations?status=REFUNDED").json()["differently_abled_paid_count"] == 0


def test_admin_upgrades_paid_3k_with_separate_cash_top_up(admin_site):
    client, password, database = admin_site
    client.headers["X-Admin-CSRF"] = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    payload = cash_payload()
    saved = client.post("/api/admin/cash-registrations", json=payload).json()["participants"][0]
    changes = {**payload["participants"][0], "category": "7k", "revision": 1,
               "upgrade_cash_received": True, "upgrade_receipt_reference": "UPGRADE-001"}
    endpoint = f"/api/admin/registrations/{saved['id']}"
    response = client.patch(endpoint, json=changes)
    assert response.status_code == 200, response.text
    assert response.json()["revision"] == 2
    assert client.patch(endpoint, json=changes).status_code == 409
    row = client.get("/api/admin/registrations").json()["items"][0]
    assert row["category"] == "7k" and row["registration_number"] == saved["registration_number"]
    assert row["amount_paise"] == 25000 and row["upgrade_cash_paise"] == 5000
    assert row["total_paid_paise"] == 30000 and row["status"] == "PAID_CASH"
    assert row["upgrade_receipt_reference"] == "UPGRADE-001" and row["upgraded_at"]
    workbook = load_workbook(BytesIO(client.post("/api/admin/export?category=7k").content))
    exported = list(workbook.active.values)
    assert exported[1][exported[0].index("Amount (INR)")] == 250
    assert exported[1][exported[0].index("Upgrade cash (INR)")] == 50
    assert exported[1][exported[0].index("Total including upgrade (INR)")] == 300
    workbook.close()
    assert client.patch(endpoint, json={**changes, "category": "3k", "revision": 2}).status_code == 409
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        actions = connection.execute(select(audit).where(audit.c.record_id == saved["id"])).mappings().all()
        assert actions[-1]["action"] == "category_upgraded_cash"
    engine.dispose()


@pytest.mark.parametrize(("method", "mode", "status"), [
    ("cash", "test", "PENDING"), ("razorpay", "live", "PENDING"),
    ("razorpay", "live", "FAILED"), ("razorpay", "live", "REFUNDED"),
    ("razorpay", "live", "PARTIALLY_REFUNDED"), ("razorpay", "test", "CONFIRMED"),
])
def test_admin_upgrade_rejects_unpaid_refunded_and_test_entries(admin_site, method, mode, status):
    client, password, database = admin_site
    client.headers["X-Admin-CSRF"] = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    payload = cash_payload()
    saved = client.post("/api/admin/cash-registrations", json=payload).json()["participants"][0]
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(update(entries).where(entries.c.id == saved["id"]).values(payment_method=method, payment_mode=mode, status=status))
    engine.dispose()
    changes = {**payload["participants"][0], "email": "runner@example.com", "category": "7k", "revision": 1,
               "upgrade_cash_received": True, "upgrade_receipt_reference": "UPGRADE-REJECT"}
    assert client.patch(f"/api/admin/registrations/{saved['id']}", json=changes).status_code == 409
    row = client.get("/api/admin/registrations").json()["items"][0]
    assert row["category"] == "3k" and row["upgrade_cash_paise"] == 0 and row["revision"] == 1


def test_admin_upgrade_requires_cash_age_and_unique_receipt(admin_site):
    client, password, _ = admin_site
    client.headers["X-Admin-CSRF"] = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    payload = cash_payload()
    saved = client.post("/api/admin/cash-registrations", json=payload).json()["participants"][0]
    endpoint = f"/api/admin/registrations/{saved['id']}"
    changes = {**payload["participants"][0], "category": "7k", "revision": 1,
               "upgrade_cash_received": True, "upgrade_receipt_reference": "UPGRADE-UNIQUE"}
    assert client.patch(endpoint, json={**changes, "upgrade_cash_received": False}).status_code == 409
    assert client.patch(endpoint, json={**changes, "upgrade_receipt_reference": "  "}).status_code == 409
    assert client.patch(endpoint, json={**changes, "upgrade_cash_received": "true"}).status_code == 422
    assert client.patch(endpoint, json={**changes, "upgrade_cash_paise": 1}).status_code == 422
    assert client.patch(endpoint, json={**changes, "amount_paise": 30000}).status_code == 422
    assert client.patch(endpoint, json={**changes, "date_of_birth": "2011-12-28", "guardian_consent": True}).status_code == 422
    changes.update(date_of_birth="2011-12-27", guardian_consent=True)
    assert client.patch(endpoint, json=changes).status_code == 200
    other_payload = cash_payload()
    other = client.post("/api/admin/cash-registrations", json=other_payload).json()["participants"][0]
    assert client.patch(f"/api/admin/registrations/{other['id']}", json=changes).status_code == 409
    correction = {**changes, "revision": 2, "name": "Corrected upgraded runner"}
    correction.pop("upgrade_cash_received")
    correction.pop("upgrade_receipt_reference")
    assert client.patch(endpoint, json=correction).status_code == 200
    row = client.get("/api/admin/registrations?query=Corrected").json()["items"][0]
    assert row["upgrade_cash_paise"] == 5000 and row["upgrade_receipt_reference"] == "UPGRADE-UNIQUE"


def test_admin_concurrent_upgrade_records_cash_once(admin_site):
    from concurrent.futures import ThreadPoolExecutor

    client, password, _ = admin_site
    client.headers["X-Admin-CSRF"] = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    payload = cash_payload()
    saved = client.post("/api/admin/cash-registrations", json=payload).json()["participants"][0]
    changes = {**payload["participants"][0], "category": "7k", "revision": 1,
               "upgrade_cash_received": True, "upgrade_receipt_reference": "UPGRADE-CONCURRENT"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.patch(f"/api/admin/registrations/{saved['id']}", json=changes), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    row = client.get("/api/admin/registrations").json()["items"][0]
    assert row["total_paid_paise"] == 30000 and row["revision"] == 2
    assert row["registration_number"] == saved["registration_number"]


def test_admin_edits_preserve_numbers_and_payments(admin_site):
    client, password, database = admin_site
    session = client.post("/api/admin/login", json={"password": password}).json()
    client.headers["X-Admin-CSRF"] = session["csrf"]
    payload = cash_payload()
    saved = client.post("/api/admin/cash-registrations", json=payload).json()["participants"][0]
    accepted_at = client.get("/api/admin/registrations").json()["items"][0]["policy_accepted_at"]
    endpoint = f"/api/admin/registrations/{saved['id']}"
    changes = {**payload["participants"][0], "name": "Corrected Runner", "revision": 1}
    assert client.patch(endpoint, json=changes, headers={"X-Admin-CSRF": "wrong"}).status_code == 403
    assert client.patch(endpoint, json={**changes, "status": "CONFIRMED"}).status_code == 422
    assert client.patch(endpoint, json={**changes, "category": "7k"}).status_code == 409
    assert client.patch(endpoint, json=changes).json()["revision"] == 2
    assert client.patch(endpoint, json=changes).status_code == 409
    row = client.get("/api/admin/registrations").json()["items"][0]
    assert row["name"] == changes["name"] and row["registration_number"] == "AK 260001"
    assert row["race_day_age"] == 26 and row["competitive_prize_eligible"] is False
    assert row["status"] == "PAID_CASH" and row["amount_paise"] == 25000 and row["order_id"] is None
    assert row["policy_accepted_at"] == accepted_at
    assert row["is_differently_abled"] is None
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        actions = connection.execute(select(audit)).mappings().all()
        assert [action["action"] for action in actions] == ["cash_batch_created", "participant_updated"]
        assert actions[1]["fields"] == '["name"]'
    engine.dispose()


def test_cash_rules_are_required_and_printing_name_export_is_literal(admin_site):
    client, password, _ = admin_site
    client.headers["X-Admin-CSRF"] = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    payload = cash_payload()
    for field in ("rules_acknowledged", "no_refund_acknowledged", "instagram_confirmed", "whatsapp_confirmed"):
        invalid = {**payload, "participants": [{**payload["participants"][0], field: False}]}
        assert client.post("/api/admin/cash-registrations", json=invalid).status_code == 422
    invalid = {**payload, "participants": [{**payload["participants"][0], "category": "7k", "date_of_birth": "2011-12-28", "guardian_consent": True}]}
    assert client.post("/api/admin/cash-registrations", json=invalid).status_code == 422
    payload["participants"][0]["tshirt_name"] = '=HYPERLINK("https://example.com")'
    assert client.post("/api/admin/cash-registrations", json=payload).status_code == 201
    exported = client.post("/api/admin/export?source=cash")
    workbook = load_workbook(BytesIO(exported.content))
    rows = list(workbook.active.rows)
    heading = [cell.value for cell in rows[0]]
    printing_name = rows[1][heading.index("T-shirt printing name")]
    assert printing_name.data_type == "s" and printing_name.value == payload["participants"][0]["tshirt_name"]
    workbook.close()


def test_cash_concurrent_batches_and_restart_keep_numbers(admin_site):
    from concurrent.futures import ThreadPoolExecutor
    client, password, database = admin_site
    session = client.post("/api/admin/login", json={"password": password}).json()
    client.headers["X-Admin-CSRF"] = session["csrf"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda payload: client.post("/api/admin/cash-registrations", json=payload), [cash_payload(), cash_payload()]))
    assert all(response.status_code == 201 for response in responses)
    assert {response.json()["participants"][0]["registration_number"] for response in responses} == {"AK 260001", "AK 260002"}
    with TestClient(create_app(database), headers={"X-Demo-Request": "1", "Origin": "http://testserver"}) as restarted:
        token = restarted.post("/api/admin/login", json={"password": password}).json()["csrf"]
        response = restarted.post("/api/admin/cash-registrations", json=cash_payload(), headers={"X-Admin-CSRF": token})
        assert response.json()["participants"][0]["registration_number"] == "AK 260003"


def test_cash_csv_preview_is_validated_and_does_not_save(admin_site):
    client, password, _ = admin_site
    assert client.get("/api/admin/cash-template.csv").status_code == 401
    session = client.post("/api/admin/login", json={"password": password}).json()
    header = client.get("/api/admin/cash-template.csv").text
    body = header + '"Runner, School",,9000090000,3k,28,Kalpaganur,Kalpaganur,Attur,Salem,636109,  Print Name  ,2000-01-01,boys,true,true,true,true,false\r\n'
    assert client.post("/api/admin/cash-preview", content=body).status_code == 403
    client.headers["X-Admin-CSRF"] = session["csrf"]
    response = client.post("/api/admin/cash-preview", content=body)
    assert response.status_code == 200
    assert response.json()["participants"][0]["name"] == "Runner, School"
    assert response.json()["participants"][0]["phone"] == "+919000090000"
    assert response.json()["participants"][0]["tshirt_name"] == "  Print Name  "
    assert response.json()["total_paise"] == 25000
    assert response.json()["participants"][0]["is_differently_abled"] is None
    for value, expected in (("true", True), ("false", False), ("", None)):
        declared = client.post("/api/admin/cash-preview", content=body.rstrip("\r\n") + f",{value}\r\n")
        assert declared.status_code == 200
        assert declared.json()["participants"][0]["is_differently_abled"] is expected
    assert client.post("/api/admin/cash-preview", content=body.rstrip("\r\n") + ",yes\r\n").status_code == 422
    legacy = client.post("/api/admin/cash-preview", content=body.replace(",is_differently_abled", ""))
    assert legacy.status_code == 200
    assert legacy.json()["participants"][0]["is_differently_abled"] is None
    assert client.get("/api/admin/registrations").json()["total"] == 0
    assert client.post("/api/admin/cash-preview", content=body.replace("636109", "123")).status_code == 422
    assert client.post("/api/admin/cash-preview", content=header + "Incomplete Runner\r\n").status_code == 422
    assert client.post("/api/admin/cash-preview", content=body.replace(",true,", ",false,", 1)).status_code == 422
    assert client.post("/api/admin/cash-preview", content="name,name\nA,B").status_code == 422
    assert client.post("/api/admin/cash-preview", content=header).status_code == 422
    assert client.post("/api/admin/cash-preview", content=b"x" * 262145).status_code == 413


def test_legacy_records_gain_address_and_stable_numbers(admin_site):
    client, password, database = admin_site
    seed_registrations(client, database)
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        identifier = connection.scalar(select(entries.c.id))
        connection.execute(insert(numbers).values(registration_id=identifier))
        connection.exec_driver_sql("DROP INDEX participant_number_code_unique")
        connection.exec_driver_sql("DROP INDEX participant_number_normalized_unique")
        connection.exec_driver_sql("ALTER TABLE participant_numbers DROP COLUMN code")
        connection.exec_driver_sql("ALTER TABLE test_registrations DROP COLUMN is_differently_abled")
        for field in ("upgrade_cash_paise", "upgrade_receipt_reference", "upgraded_at"):
            connection.exec_driver_sql(f"ALTER TABLE test_registrations DROP COLUMN {field}")
        for field in ("area_name", "post", "taluk", "district", "pincode", "payment_method", "group_name", "receipt_reference", "cash_batch_id", "revision", "tshirt_name", "date_of_birth", "prize_division", "policy_version", "policy_accepted_at", "rules_acknowledged", "no_refund_acknowledged", "instagram_confirmed", "whatsapp_confirmed", "guardian_consent"):
            connection.exec_driver_sql(f"ALTER TABLE test_registrations DROP COLUMN {field}")
    engine.dispose()
    for _ in range(2):
        with TestClient(create_app(database), headers={"X-Demo-Request": "1", "Origin": "http://testserver"}) as restarted:
            restarted.headers["X-Admin-CSRF"] = restarted.post("/api/admin/login", json={"password": password}).json()["csrf"]
            row = restarted.get("/api/admin/registrations?source=razorpay").json()["items"][0]
            assert row["id"] == identifier and row["registration_number"] == "AK260001"
            assert row["area_name"] == row["pincode"] == ""
            assert row["is_differently_abled"] is None
            assert row["upgrade_cash_paise"] == 0 and row["upgrade_receipt_reference"] == row["upgraded_at"] == ""
            assert row["tshirt_name"] == row["policy_version"] == row["policy_accepted_at"] == ""
            assert row["rules_acknowledged"] is False and row["instagram_confirmed"] is False
            assert row["status"] == "PARTIALLY_REFUNDED" and row["amount_paise"] == 30000
            new_number = restarted.post("/api/admin/cash-registrations", json=cash_payload()).json()["participants"][0]["registration_number"]
            assert new_number == f"AK 26{_ + 2:04d}"


def test_number_allocation_skips_legacy_collisions_and_database_rejects_duplicates(admin_site):
    from sqlalchemy.exc import IntegrityError
    from demo.database import serialize_writes
    from demo.razorpay_payments import allocate_number

    client, password, database = admin_site
    client.headers["X-Admin-CSRF"] = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    payload = cash_payload()
    payload["participants"][0]["registration_number"] = "AK 260001"
    assert client.post("/api/admin/cash-registrations", json=payload).status_code == 422
    engine = create_engine(f"sqlite:///{database}")
    identifier = str(uuid4())
    with engine.begin() as connection:
        serialize_writes(connection)
        connection.execute(insert(numbers).values(registration_id=str(uuid4()), code="AK260002"))
        assert allocate_number(connection, identifier) == "AK 260001"
        assert allocate_number(connection, identifier) == "AK 260001"
        assert allocate_number(connection, str(uuid4())) == "AK 260003"
    for duplicate in ("AK 260001", "AK260001"):
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(insert(numbers).values(registration_id=str(uuid4()), code=duplicate))
    engine.dispose()


@pytest.mark.parametrize("reserved", [9, 23, 139])
def test_number_allocation_skips_reserved_numbers(admin_site, reserved):
    from demo.database import serialize_writes
    from demo.razorpay_payments import allocate_number

    _, _, database = admin_site
    engine = create_engine(f"sqlite:///{database}")
    identifier = str(uuid4())
    with engine.begin() as connection:
        serialize_writes(connection)
        connection.execute(insert(numbers), [
            {"id": number, "registration_id": str(uuid4()), "code": f"AK 26{number:04d}"}
            for number in range(1, reserved) if number not in {9, 23, 139}
        ])
        expected = f"AK 26{reserved + 1:04d}"
        assert allocate_number(connection, identifier) == expected
        assert allocate_number(connection, identifier) == expected
        assert connection.scalar(select(numbers.c.id).where(numbers.c.code.in_([f"AK 26{reserved:04d}", f"AK26{reserved:04d}"]))) is None
        assert allocate_number(connection, str(uuid4())) == f"AK 26{reserved + 2:04d}"
    engine.dispose()


@pytest.mark.parametrize("code", ["AK260009", "AK 260009", None])
def test_reserved_numbers_do_not_renumber_existing_entries(admin_site, code):
    from demo.razorpay_payments import allocate_number

    _, _, database = admin_site
    engine = create_engine(f"sqlite:///{database}")
    identifier = str(uuid4())
    with engine.begin() as connection:
        connection.execute(insert(numbers).values(id=9, registration_id=identifier, code=code))
        assert allocate_number(connection, identifier) == (code or "AK260009")
    engine.dispose()


def test_3k_prizes_are_strictly_under_15(admin_site):
    client, password, _ = admin_site
    client.headers["X-Admin-CSRF"] = client.post("/api/admin/login", json={"password": password}).json()["csrf"]
    for birthday, eligible in (("2011-12-28", True), ("2011-12-27", False), ("1950-01-01", False)):
        payload = cash_payload()
        payload["participants"][0].update(date_of_birth=birthday, guardian_consent=True)
        response = client.post("/api/admin/cash-registrations", json=payload)
        assert response.status_code == 201
        number = response.json()["participants"][0]["registration_number"]
        row = client.get(f"/api/admin/registrations?query={number}").json()["items"][0]
        assert row["competitive_prize_eligible"] is eligible