from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import BytesIO
import os
from pathlib import Path
from secrets import token_hex, token_urlsafe
from unittest.mock import Mock, patch
from uuid import uuid4

from dotenv import dotenv_values
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest
import razorpay
from sqlalchemy import func, insert, select
from sqlalchemy.engine import URL
from sqlalchemy.schema import CreateSchema, DropSchema

from demo.admin import PASSWORD_HASHER, audit, event_day
from demo.app import create_app
from demo.database import database_engine, padded_number, serialize_writes
from demo.razorpay_payments import allocate_number, entries, numbers
from demo.test_admin import ORGANISER_TEST_PASSWORD, cash_payload
from demo.test_razorpay import deliver, payment_event, register

pytestmark = pytest.mark.skipif(os.getenv("RUN_POSTGRES_TESTS") != "1", reason="Opt-in local Docker PostgreSQL integration tests")


@pytest.fixture
def postgres_site():
    settings = dotenv_values(Path(__file__).resolve().parents[1] / ".env.postgres")
    url = URL.create("postgresql+psycopg", username=settings["POSTGRES_USER"], password=settings["POSTGRES_PASSWORD"], host="127.0.0.1", port=int(settings["POSTGRES_PORT"]), database=settings["POSTGRES_DB"])
    administrator = database_engine(database_url=url)
    schema = "test_" + uuid4().hex
    with administrator.begin() as connection:
        connection.execute(CreateSchema(schema))
    isolated = url.set(query={"options": f"-csearch_path={schema}"})
    engine = database_engine(database_url=isolated)
    password = token_urlsafe(32)
    secret = token_hex(32)
    key_id = "rzp_test_" + token_hex(8)
    gateway = Mock()
    gateway.utility = razorpay.Client(auth=(key_id, token_hex(32))).utility
    gateway.order.create.return_value = {"id": "order_" + token_hex(8), "amount": 25000, "currency": "INR"}
    try:
        with patch.dict("os.environ", {"ADMIN_PASSWORD_HASH": PASSWORD_HASHER.hash(password), "ORGANISER_PASSWORD_HASH": PASSWORD_HASHER.hash(ORGANISER_TEST_PASSWORD), "RENDER_EXTERNAL_HOSTNAME": "", "RAZORPAY_KEY_ID": key_id, "RAZORPAY_KEY_SECRET": token_hex(32), "RAZORPAY_WEBHOOK_SECRET": secret, "SMTP_HOST": "", "SMTP_FROM": ""}), patch("demo.razorpay_payments.razorpay.Client", return_value=gateway):
            with patch("demo.razorpay_payments.datetime", wraps=datetime) as clock, TestClient(create_app(database_url=isolated), headers={"X-Demo-Request": "1", "Origin": "http://testserver"}) as client:
                clock.now.return_value = datetime(2026, 12, 19, tzinfo=timezone.utc)
                session = client.post("/api/admin/login", json={"password": password})
                assert session.status_code == 200
                client.headers["X-Admin-CSRF"] = session.json()["csrf"]
                client.get("/api/demo/config")
                yield client, gateway, secret, engine
    finally:
        engine.dispose()
        with administrator.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        administrator.dispose()


def test_postgres_on_spot_cash_shares_numbers_under_concurrency(postgres_site):
    client, _, secret, engine = postgres_site
    initial = client.post("/api/admin/cash-registrations", json=cash_payload(8))
    assert initial.status_code == 201
    order, _ = register(client)
    payload = {"request_key": str(uuid4()), "name": "On Spot Runner", "tshirt_name": "On Spot", "category": "7k", "phone": "+919000090000", "cash_received": True}
    normal = cash_payload()
    normal["receipt_reference"] = "CONCURRENT-REGULAR-CASH"
    operations = [
        lambda: client.post("/api/admin/on-spot-registrations", json=payload),
        lambda: client.post("/api/admin/on-spot-registrations", json=payload),
        lambda: client.post("/api/admin/cash-registrations", json=normal),
        lambda: deliver(client, secret, payment_event(order), "evt_on_spot_concurrent"),
    ]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda operation: operation(), operations))
    assert [result.status_code for result in results] == [201, 201, 201, 200]
    assert results[0].json() == results[1].json()
    quick = results[0].json()
    online = client.get(f"/api/registrations/{order['id']}").json()
    assigned = {quick["registration_number"], results[2].json()["participants"][0]["registration_number"], online["registration_number"]}
    assert assigned == {"AK 260010", "AK 260011", "AK 260012"}
    with engine.connect() as connection:
        codes = connection.execute(select(numbers.c.code)).scalars().all()
        assert len(codes) == len(set(codes)) == 11
        assert "AK 260009" not in codes
        assert connection.scalar(select(func.count()).select_from(entries).where(entries.c.cash_batch_id == payload["request_key"])) == 1
        assert connection.scalar(select(func.count()).select_from(audit).where(audit.c.action == "on_spot_cash_created")) == 1
    assert client.post("/api/admin/on-spot-registrations", json=payload).json() == quick


def test_postgres_event_day_concurrent_saves_preserve_statuses(postgres_site):
    client, _, _, engine = postgres_site
    response = client.post("/api/admin/cash-registrations", json=cash_payload())
    assert response.status_code == 201
    identifier = response.json()["participants"][0]["id"]
    login = client.post("/api/organiser/login", json={"password": ORGANISER_TEST_PASSWORD})
    assert login.status_code == 200
    client.headers["X-Organiser-CSRF"] = login.json()["csrf"]
    initial = client.get("/api/organiser/event-day?number=0001").json()["items"][0]
    assert initial["revision"] == 0
    endpoint = f"/api/organiser/event-day/{identifier}"
    payload = {"revision": 0, "registration_revision": initial["registration_revision"], "tshirt_given": True, "goodies_given": False, "attended": False}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.patch(endpoint, json=payload), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    assert client.patch(endpoint, json={**payload, "revision": 1, "goodies_given": True}).status_code == 200
    result = client.get("/api/organiser/event-day?number=0001").json()
    assert result["totals"] == {"participants": 1, "tshirt_given": 1, "goodies_given": 1, "attended": 0}
    assert result["items"][0]["revision"] == 2
    assert result["items"][0]["attended_at"] is None
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(event_day)) == 1
        assert connection.scalar(select(func.count()).select_from(audit).where(audit.c.action == "event_day_updated")) == 2
        assert connection.scalar(select(entries.c.status).where(entries.c.id == identifier)) == "PAID_CASH"
        assert connection.scalar(select(numbers.c.code).where(numbers.c.registration_id == identifier)) == "AK 260001"


def test_postgres_cash_online_payment_and_export(postgres_site):
    client, gateway, secret, _ = postgres_site
    assert client.get("/api/health").json()["database"] == "postgresql"
    payload = cash_payload(50)
    payload["participants"][0]["is_differently_abled"] = True
    cash = client.post("/api/admin/cash-registrations", json=payload)
    assert cash.status_code == 201, cash.text
    assert cash.json()["participants"][0]["registration_number"] == "AK 260001"
    assert client.post("/api/admin/cash-registrations", json=payload).json() == cash.json()
    order, online_payload = register(client)
    assert order["registration_number"] is None
    corrected_online = {**online_payload, "phone": "+919000090001", "tshirt_name": "  Corrected Runner  ", "is_differently_abled": True}
    correction = client.patch(f"/api/registrations/{order['id']}", json=corrected_online)
    assert correction.status_code == 200
    assert correction.json()["registration_number"] == order["registration_number"]
    assert correction.json()["checkout"]["order_id"] == order["checkout"]["order_id"]
    assert client.post("/api/registrations", json=corrected_online).json()["id"] == order["id"]
    assert gateway.order.create.call_count == 1
    assert deliver(client, secret, payment_event(order), "evt_postgres").status_code == 200
    assert deliver(client, secret, payment_event(order), "evt_postgres").json()["status"] == "duplicate"
    confirmed = client.get(f"/api/registrations/{order['id']}").json()
    assert confirmed["status"] == "CONFIRMED" and confirmed["pdf_ready"]
    assert confirmed["registration_number"] == "AK 260053"
    assert client.get(f"/api/registrations/{order['id']}/bib.pdf").content.startswith(b"%PDF")
    listed = client.get("/api/admin/registrations", params={"query": "AK 260053"}).json()
    assert listed["total"] == 1 and listed["items"][0]["bib"] == "TEST-000001"
    assert listed["items"][0]["is_differently_abled"] is True
    assert listed["differently_abled_paid_count"] == 0
    assert client.get("/api/admin/registrations?page_size=1").json()["differently_abled_paid_count"] == 1
    corrected = {**payload["participants"][0], "name": "Corrected Postgres Runner", "revision": 1}
    identifier = cash.json()["participants"][0]["id"]
    assert client.patch(f"/api/admin/registrations/{identifier}", json=corrected).status_code == 200
    assert client.patch(f"/api/admin/registrations/{identifier}", json=corrected).status_code == 409
    upgraded = {**corrected, "category": "7k", "revision": 2, "upgrade_cash_received": True, "upgrade_receipt_reference": "PG-UPGRADE-001"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.patch(f"/api/admin/registrations/{identifier}", json=upgraded), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    row = client.get("/api/admin/registrations?query=AK%20260001").json()["items"][0]
    assert row["category"] == "7k" and row["amount_paise"] == 25000 and row["upgrade_cash_paise"] == 5000
    assert row["total_paid_paise"] == 30000 and row["registration_number"] == "AK 260001"
    exported = client.post("/api/admin/export")
    assert exported.status_code == 200
    workbook = load_workbook(BytesIO(exported.content))
    assert workbook.active.max_row == 52
    workbook.close()
    vendor = client.post("/api/admin/export?export_type=tshirts")
    assert vendor.status_code == 200
    workbook = load_workbook(BytesIO(vendor.content))
    assert workbook.active.max_column == 3 and workbook.active.max_row == 51
    assert list(workbook.active.values)[1] == (payload["participants"][0]["tshirt_name"], "36", "AK 260001")
    workbook.close()
    filtered = client.post("/api/admin/export?export_type=tshirts&category=7k&query=AK%20260001")
    workbook = load_workbook(BytesIO(filtered.content))
    assert workbook.active.max_row == 2
    assert workbook.active["C2"].value == "AK 260001"
    workbook.close()
    contacts = client.post("/api/admin/export?export_type=contacts")
    assert contacts.status_code == 200
    workbook = load_workbook(BytesIO(contacts.content))
    assert workbook.sheetnames == ["Paid contacts"]
    assert workbook.active.max_column == 2 and workbook.active.max_row == 51
    expected = sorted(("Corrected Postgres Runner" if index == 0 else participant["name"], participant["phone"]) for index, participant in enumerate(payload["participants"]))
    assert list(workbook.active.values) == [("Participant name", "Contact number"), *expected]
    workbook.close()
    filtered = client.post("/api/admin/export?export_type=contacts&category=7k&query=AK%20260001")
    workbook = load_workbook(BytesIO(filtered.content))
    assert list(workbook.active.values) == [("Participant name", "Contact number"), ("Corrected Postgres Runner", payload["participants"][0]["phone"])]
    workbook.close()
    assert client.post("/api/admin/logout").status_code == 204
    assert client.get("/api/admin/registrations").status_code == 401


def test_postgres_admin_delete_is_atomic_and_serialized(postgres_site):
    client, _, secret, engine = postgres_site
    identifier = str(uuid4())
    with engine.begin() as connection:
        connection.execute(insert(entries).values(id=identifier, owner_hash="delete-fixture", request_key=str(uuid4()), name="Unpaid duplicate", email="duplicate@example.com", phone="+919000090001", category="3k", shirt_size="36", amount_paise=25000, currency="INR", status="FAILED", order_id="order_deleted_duplicate", created_at="2026-12-18T00:00:00+00:00"))
    simulator = client.post("/api/demo/registrations", json={"name": "Simulator duplicate", "phone": "+919000090000", "category": "3k", "shirt_size": "28", "request_key": str(uuid4()), "demo_only": True}).json()
    assert client.post(f"/api/demo/registrations/{simulator['id']}/payment", json={"outcome": "failed"}).status_code == 200
    order, _ = register(client)
    assert deliver(client, secret, payment_event(order), "evt_delete_protected_payment").status_code == 200
    unpaid = {"id": identifier, "source": "razorpay", "revision": 1, "status": "FAILED"}
    ordered = {"id": order["id"], "source": "razorpay", "revision": 1, "status": "CONFIRMED"}
    endpoint = "/api/admin/registrations/delete"
    rejected = client.post(endpoint, json={"confirmation": "DELETE", "entries": [unpaid, ordered]})
    assert rejected.status_code == 409 and "cannot be deleted" in rejected.json()["detail"]
    with engine.connect() as connection:
        assert connection.execute(select(entries).where(entries.c.id == identifier)).first() is not None
        assert connection.execute(select(audit).where(audit.c.action == "registration_deleted")).first() is None
    payload = {"confirmation": "DELETE", "entries": [unpaid, {"id": simulator["id"], "source": "simulator", "revision": 0, "status": "FAILED"}]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post(endpoint, json=payload), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    with engine.connect() as connection:
        assert connection.execute(select(entries).where(entries.c.id == identifier)).first() is None
        assert connection.scalar(select(func.count()).select_from(audit).where(audit.c.action == "registration_deleted")) == 2
    assert client.get("/api/admin/registrations").json()["total"] == 1
    late_payment = payment_event(order)
    late_payment["payload"]["payment"]["entity"]["order_id"] = "order_deleted_duplicate"
    response = deliver(client, secret, late_payment, "evt_deleted_late_payment")
    assert response.status_code == 200
    assert response.json()["outcome"] == "unmatched_order_or_amount"
    assert deliver(client, secret, late_payment, "evt_deleted_late_payment").json()["status"] == "duplicate"
    assert client.get("/api/admin/registrations").json()["total"] == 1
    assert client.post(endpoint, json={"confirmation": "DELETE", "entries": [ordered]}).status_code == 409
    with engine.connect() as connection:
        assert connection.scalar(select(entries.c.status).where(entries.c.id == order["id"])) == "CONFIRMED"
        assert connection.scalar(select(numbers.c.id).where(numbers.c.registration_id == order["id"])) is not None


def test_postgres_optional_declaration_migration_preserves_old_records(postgres_site):
    client, _, _, engine = postgres_site
    saved = client.post("/api/admin/cash-registrations", json=cash_payload()).json()["participants"][0]
    with engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE test_registrations DROP COLUMN is_differently_abled")
        for field in ("upgrade_cash_paise", "upgrade_receipt_reference", "upgraded_at"):
            connection.exec_driver_sql(f"ALTER TABLE test_registrations DROP COLUMN {field}")
    for _ in range(2):
        with TestClient(create_app(database_url=engine.url)) as restarted:
            assert restarted.get("/api/health").status_code == 200
            with engine.connect() as connection:
                assert connection.scalar(select(entries.c.is_differently_abled).where(entries.c.id == saved["id"])) is None
                row = connection.execute(select(entries).where(entries.c.id == saved["id"])).mappings().one()
                assert row["upgrade_cash_paise"] == 0 and row["upgrade_receipt_reference"] == row["upgraded_at"] == ""
                assert connection.scalar(select(numbers.c.code).where(numbers.c.registration_id == saved["id"])) == saved["registration_number"]


def test_postgres_correction_and_capture_keep_one_registration(postgres_site):
    client, gateway, secret, engine = postgres_site
    order, payload = register(client)
    corrected = {**payload, "phone": "+919000090001"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        correction = pool.submit(client.patch, f"/api/registrations/{order['id']}", json=corrected)
        capture = pool.submit(deliver, client, secret, payment_event(order))
        assert capture.result().json()["outcome"] == "confirmed"
        response = correction.result()
    assert response.status_code in {200, 409}
    if response.status_code == 200:
        assert response.json()["checkout"]["order_id"] == order["checkout"]["order_id"]
    confirmed = client.get(f"/api/registrations/{order['id']}").json()
    assert confirmed["status"] == "CONFIRMED"
    assert order["registration_number"] is None
    assert confirmed["registration_number"] == "AK 260001"
    assert client.patch(f"/api/registrations/{order['id']}", json={**payload, "name": "After capture"}).status_code == 409
    assert gateway.order.create.call_count == 1
    with engine.connect() as connection:
        assert len(connection.execute(select(numbers)).all()) == 1


def test_postgres_concurrency_and_large_number_format(postgres_site):
    client, _, _, engine = postgres_site
    payload = cash_payload()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda value: client.post("/api/admin/cash-registrations", json=value), [payload, payload]))
    assert all(response.status_code == 201 for response in responses)
    assert responses[0].json() == responses[1].json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda value: client.post("/api/admin/cash-registrations", json=value), [cash_payload(), cash_payload()]))
    assert {response.json()["participants"][0]["registration_number"] for response in responses} == {"AK 260002", "AK 260003"}
    with engine.begin() as connection:
        connection.execute(insert(numbers).values(id=12345, registration_id=str(uuid4())))
        assert connection.scalar(select(padded_number(numbers.c.id, 4)).where(numbers.c.id == 12345)) == "12345"
    simulator = client.post("/api/demo/registrations", json={"name": "Postgres Demo", "phone": "+919000090000", "category": "3k", "shirt_size": "28", "request_key": str(uuid4()), "demo_only": True})
    assert simulator.status_code == 201
    identifier = simulator.json()["id"]
    assert client.post(f"/api/demo/registrations/{identifier}/payment", json={"outcome": "success"}).status_code == 200
    rows = client.get("/api/admin/registrations?source=simulator").json()["items"]
    assert rows[0]["bib"] == "DEMO-000001"
    assert client.delete("/api/demo/registrations").status_code == 204


def test_postgres_gap_recovery_survives_sequence_jumps_rollback_and_concurrency(postgres_site):
    _, _, _, engine = postgres_site
    original = [
        {"id": number, "registration_id": f"existing-{number}", "code": f"AK 26{number:04d}"}
        for number in range(1, 824) if number not in {9, 23, 139, 700}
    ] + [
        {"id": 824, "registration_id": "before-crash", "code": "AK 260824"},
        {"id": 856, "registration_id": "after-crash", "code": "AK 260856"},
        {"id": 1500, "registration_id": "legacy-code", "code": "AK260825"},
        {"id": 827, "registration_id": "legacy-blank", "code": None},
    ]
    with engine.begin() as connection:
        serialize_writes(connection)
        connection.execute(insert(numbers), original)
        connection.exec_driver_sql("SELECT setval(pg_get_serial_sequence('participant_numbers', 'id'), 2000, true)")
    with engine.connect() as connection:
        serialize_writes(connection)
        assert allocate_number(connection, "rolled-back") == "AK 260700"
        connection.rollback()

    def allocate(identifier):
        with engine.begin() as connection:
            serialize_writes(connection)
            code = allocate_number(connection, identifier)
            assert allocate_number(connection, identifier) == code
            return code

    with ThreadPoolExecutor(max_workers=4) as pool:
        codes = list(pool.map(allocate, [str(uuid4()) for _ in range(4)]))
    assert set(codes) == {"AK 260700", "AK 260826", "AK 260828", "AK 260829"}
    with engine.connect() as connection:
        assert list(connection.execute(select(numbers).where(numbers.c.id <= 2000).order_by(numbers.c.id)).mappings()) == sorted(original, key=lambda row: row["id"])
        assert len(connection.execute(select(numbers).where(numbers.c.id > 2000)).all()) == 4


@pytest.mark.parametrize("previous_number", [0, 8, 22, 138])
def test_postgres_admin_and_online_share_one_sequence_and_reject_duplicates(postgres_site, previous_number):
    from sqlalchemy.exc import IntegrityError

    client, _, secret, engine = postgres_site
    original = [
        {"id": number, "registration_id": str(uuid4()), "code": f"AK 26{number:04d}"}
        for number in range(1, previous_number + 1) if number not in {9, 23, 139}
    ]
    if previous_number:
        with engine.begin() as connection:
            connection.execute(insert(numbers), original)
            connection.exec_driver_sql("SELECT setval(pg_get_serial_sequence('participant_numbers', 'id'), %s, true)", (previous_number,))
    payload = cash_payload()
    order, online_payload = register(client)
    assert order["registration_number"] is None
    with ThreadPoolExecutor(max_workers=2) as pool:
        cash_future = pool.submit(client.post, "/api/admin/cash-registrations", json=payload)
        online_future = pool.submit(deliver, client, secret, payment_event(order))
        cash = cash_future.result()
        assert online_future.result().json()["outcome"] == "confirmed"
    assert cash.status_code == 201
    cash_number = cash.json()["participants"][0]["registration_number"]
    online_number = client.get(f"/api/registrations/{order['id']}").json()["registration_number"]
    first_number = previous_number + 2 if previous_number else 1
    assert {cash_number, online_number} == {f"AK 26{first_number:04d}", f"AK 26{first_number + 1:04d}"}
    assert client.post("/api/admin/cash-registrations", json=payload).json() == cash.json()
    assert client.post("/api/registrations", json=online_payload).json()["registration_number"] == online_number
    assert deliver(client, secret, payment_event(order)).json()["outcome"] == "confirmed"
    for duplicate in (cash_number, cash_number.replace(" ", "")):
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(insert(numbers).values(registration_id=str(uuid4()), code=duplicate))
    with engine.connect() as connection:
        assert len(connection.execute(select(numbers)).all()) == 2 + len(original)


def test_sqlite_copy_preserves_data_sequences_and_rejects_overwrite(postgres_site, tmp_path):
    import importlib.util
    from demo.razorpay_payments import entries, events, jobs
    _, _, _, engine = postgres_site
    specification = importlib.util.spec_from_file_location("local_postgres", Path(__file__).resolve().parents[1] / "scripts/local-postgres.py")
    setup = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(setup)
    source_path = tmp_path / "source.sqlite3"
    with TestClient(create_app(source_path)):
        pass
    source = database_engine(source_path)
    identifier = str(uuid4())
    with source.begin() as connection:
        connection.execute(insert(entries).values(id=identifier, owner_hash="private", request_key=str(uuid4()), name="Migration Fixture", email="runner@example.com", category="3k", shirt_size="28", amount_paise=25000, currency="INR", status="CONFIRMED", bib_number=1, created_at="2026-12-01T00:00:00Z"))
        connection.execute(insert(numbers).values(id=123, registration_id=identifier))
        connection.execute(insert(jobs).values(registration_id=identifier, pdf=b"%PDF-test\x00\xff", email_html="<p>Fixture</p>", email_state="disabled"))
        connection.execute(insert(events), [{"id": event_id, "body_hash": "fixture", "event_type": "payment.captured", "outcome": "confirmed"} for event_id in ("evt_a", "evt_Z", "evt-A", "evt_A")])
    source.dispose()
    schema = "migration_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    target_url = engine.url.set(query={"options": f"-csearch_path={schema}"})
    target = database_engine(database_url=target_url)
    try:
        report = setup.copy_database(source_path, target_url, tmp_path / "backups")
        assert Path(report["snapshot"]).is_file() and source_path.is_file()
        assert report["tables"]["test_registrations"] == 1
        assert setup.verify_copy(source_path, target_url) == report["tables"]
        with pytest.raises(ValueError, match="not empty"):
            setup.copy_database(source_path, target_url, tmp_path / "backups")
        with target.begin() as connection:
            assert connection.scalar(select(jobs.c.pdf)) == b"%PDF-test\x00\xff"
            assert connection.execute(insert(numbers).values(registration_id=str(uuid4()))).inserted_primary_key[0] == 124
    finally:
        target.dispose()
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))