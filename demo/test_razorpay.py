import hashlib
import hmac
import json
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_hex
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pypdfium2
import pytest
import razorpay
from sqlalchemy import create_engine, func, insert, select

from demo.app import create_app
from demo.database import serialize_writes
from demo.razorpay_payments import allocate_number, bibs, entries, jobs, numbers

ADDRESS = {"area_name": "Kalpaganur", "post": "Kalpaganur", "taluk": "Attur", "district": "Salem", "pincode": "636109"}
PARTICIPANT_RULES = {"tshirt_name": "  Runner  Name  ", "date_of_birth": "2000-01-01", "prize_division": "girls", "rules_acknowledged": True, "no_refund_acknowledged": True, "instagram_confirmed": True, "whatsapp_confirmed": True, "guardian_consent": False}


def test_registration_number_gap_recovery_preserves_issued_codes(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'number-recovery.sqlite3'}")
    numbers.create(engine)
    with engine.begin() as connection:
        connection.execute(insert(numbers), [
            {"id": number, "registration_id": f"existing-{number}", "code": f"AK 26{number:04d}"}
            for number in range(1, 824) if number not in {9, 23, 139, 700}
        ] + [
            {"id": 824, "registration_id": "before-crash", "code": "AK 260824"},
            {"id": 856, "registration_id": "after-crash", "code": "AK 260856"},
            {"id": 1500, "registration_id": "legacy-code", "code": "AK260825"},
            {"id": 827, "registration_id": "legacy-blank", "code": None},
        ])
    with engine.connect() as connection:
        serialize_writes(connection)
        assert allocate_number(connection, "rolled-back") == "AK 260700"
        connection.rollback()
    with engine.begin() as connection:
        serialize_writes(connection)
        assert allocate_number(connection, "new-paid") == "AK 260700"
        assert allocate_number(connection, "new-paid") == "AK 260700"
        assert allocate_number(connection, "next-paid") == "AK 260826"
        assert allocate_number(connection, "third-paid") == "AK 260828"
        assert allocate_number(connection, "after-crash") == "AK 260856"
        assert allocate_number(connection, "legacy-code") == "AK260825"
        assert connection.scalar(select(numbers.c.code).where(numbers.c.registration_id == "before-crash")) == "AK 260824"
        assert connection.scalar(select(numbers.c.code).where(numbers.c.registration_id == "legacy-blank")) is None
        assert connection.scalar(select(numbers.c.id).where(numbers.c.registration_id == "new-paid")) > 1500
        expected = [f"AK 26{number:04d}" for number in range(829, 859) if number != 856]
        assert [allocate_number(connection, str(uuid4())) for _ in expected] == expected
    engine.dispose()


def test_participant_rules_preserve_printing_name_and_require_acknowledgements():
    from pydantic import ValidationError
    from demo.admin import CashParticipant
    from demo.razorpay_payments import ParticipantDetails, validate_eligibility
    from fastapi import HTTPException

    payload = {"name": "Runner", "email": "runner@example.com", "phone": "+919000090000", **ADDRESS, **PARTICIPANT_RULES, "category": "3k", "shirt_size": "36"}
    assert ParticipantDetails(**payload).tshirt_name == "  Runner  Name  "
    assert CashParticipant(**payload).tshirt_name == "  Runner  Name  "
    assert ParticipantDetails(**payload).is_differently_abled is None
    for value in (True, False, None):
        assert ParticipantDetails(**{**payload, "is_differently_abled": value}).is_differently_abled is value
    for value in ("true", "false", 1, 0):
        with pytest.raises(ValidationError):
            ParticipantDetails(**{**payload, "is_differently_abled": value})
    assert ParticipantDetails(**{**payload, "tshirt_name": "தமிழ்"}).tshirt_name == "தமிழ்"
    for field in ("rules_acknowledged", "no_refund_acknowledged", "instagram_confirmed", "whatsapp_confirmed"):
        for value in (False, "true", 1, None):
            with pytest.raises(ValidationError):
                ParticipantDetails(**{**payload, field: value})
    for value in ("   ", "Name\nOther", "Name\x00", "x" * 121):
        with pytest.raises(ValidationError):
            ParticipantDetails(**{**payload, "tshirt_name": value})
    with pytest.raises(ValidationError):
        ParticipantDetails(**{**payload, "date_of_birth": "2010-02-30"})
    config = {"event": {"date": "2026-12-27"}, "categories": [{"id": "3k", "label": "3K", "min_age": 0}, {"id": "7k", "label": "7K", "min_age": 15}]}
    for birthday in ("2020-12-27", "2011-12-27", "1950-01-01"):
        validate_eligibility(ParticipantDetails(**{**payload, "date_of_birth": birthday, "guardian_consent": True}), config)
    for category, boundary in (("7k", "2011-12-27"),):
        eligible = {**payload, "category": category, "date_of_birth": boundary, "guardian_consent": True}
        validate_eligibility(ParticipantDetails(**eligible), config)
        with pytest.raises(HTTPException):
            validate_eligibility(ParticipantDetails(**{**eligible, "date_of_birth": boundary[:-2] + "28"}), config)
        with pytest.raises(HTTPException):
            validate_eligibility(ParticipantDetails(**{**eligible, "guardian_consent": False}), config)


@pytest.fixture
def payment_site(tmp_path, request):
    mode = getattr(request, "param", "test")
    secret = token_hex(32)
    key_secret = token_hex(32)
    key_id = f"rzp_{mode}_" + token_hex(8)
    gateway = Mock()
    gateway.utility = razorpay.Client(auth=(key_id, key_secret)).utility
    gateway.order.create.return_value = {"id": "order_" + token_hex(8), "amount": 25000, "currency": "INR"}
    database = tmp_path / "payments.sqlite3"
    with patch.dict("os.environ", {"RAZORPAY_MODE": mode, "RAZORPAY_LIVE_ENABLED": "true", "RAZORPAY_KEY_ID": key_id, "RAZORPAY_KEY_SECRET": key_secret, "RAZORPAY_WEBHOOK_SECRET": secret, "RAZORPAY_TEST_AMOUNT_PAISE": "25000", "SMTP_HOST": "", "SMTP_FROM": ""}), patch("demo.razorpay_payments.razorpay.Client", return_value=gateway):
        app = create_app(database)
        with patch("demo.razorpay_payments.datetime", wraps=datetime) as clock, TestClient(app, headers={"X-Demo-Request": "1"}) as client:
            clock.now.return_value = datetime(2026, 12, 19, tzinfo=timezone.utc)
            client.get("/api/demo/config")
            yield client, gateway, secret, key_secret, database


def register(client, **details):
    payload = {"name": "Demo Test Runner", "email": "runner@example.com", "phone": "+919000090000", **ADDRESS, **PARTICIPANT_RULES, "category": "3k", "shirt_size": "36", "request_key": str(uuid4()), "test_only": True}
    payload.update(details)
    payload["test_only"] = client.get("/api/payments/config").json()["test_only"]
    response = client.post("/api/registrations", json=payload)
    assert response.status_code == 201, response.text
    return response.json(), payload


@pytest.mark.parametrize("payment_site", ["live"], indirect=True)
def test_public_phone_search_exact_matching_and_minimal_results(payment_site):
    client, gateway, _, _, database = payment_site
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        for index, (status, mode, method, phone) in enumerate([
            ("CONFIRMED", "live", "razorpay", "+919000090000"),
            ("PAID_CASH", "test", "cash", "+919000090000"),
            ("PENDING", "live", "razorpay", "+919000090000"),
            ("FAILED", "live", "razorpay", "+919000090000"),
            ("REFUNDED", "live", "razorpay", "+919000090000"),
            ("CONFIRMED", "test", "razorpay", "+919000090000"),
            ("CONFIRMED", "live", "razorpay", "+919000090001"),
            ("CONFIRMED", "live", "razorpay", "+919000090000"),
        ]):
            identifier = str(uuid4())
            connection.execute(insert(entries).values(
                id=identifier, owner_hash="other-session", request_key=str(uuid4()),
                name=f"Runner {index}", tshirt_name=f"  Print {index}  ", phone=phone,
                email="private@example.com", category="3k", shirt_size="36", amount_paise=25000,
                currency="INR", status=status, payment_mode=mode, payment_method=method,
                created_at=f"2026-12-19T00:00:0{index}",
            ))
            if index != 7:
                connection.execute(insert(numbers).values(registration_id=identifier, code=f"AK26081{index}" if index == 1 else f"AK 26081{index}"))
    client.cookies.clear()
    with patch("demo.razorpay_payments.datetime", wraps=datetime) as clock:
        clock.now.return_value = datetime(2026, 12, 22, tzinfo=timezone.utc)
        for phone in ("9000090000", "+919000090000"):
            response = client.post("/api/registrations/search", json={"phone": phone})
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
            assert response.json() == {"items": [
                {"name": f"Runner {index}", "tshirt_name": f"  Print {index}  ", "phone": "+919000090000", "registration_number": code}
                for index, code in [(0, "AK 260810"), (1, "AK260811"), (7, None)]
            ]}
    assert client.post("/api/registrations/search", json={"phone": "9000099999"}).json() == {"items": []}
    for phone in ("AK260813", "260813", "90000", "Runner", "%", "1234567890", "919000090000", 9000090000):
        assert client.post("/api/registrations/search", json={"phone": phone}).status_code == 422
    assert client.post("/api/registrations/search", json={"phone": "9000090000", "name": "Runner"}).status_code == 422
    assert client.post("/api/registrations/search", json={"phone": "9000090000"}, headers={"Origin": "https://other.example"}).status_code == 403
    assert client.post("/api/registrations/search", json={"phone": "9000090000"}, headers={"X-Demo-Request": "0"}).status_code == 403
    assert client.get("/api/registrations/search?phone=9000090000").status_code != 200
    assert gateway.order.create.call_count == 0
    engine.dispose()


def test_public_phone_search_rate_limit(payment_site):
    client, _, _, _, _ = payment_site
    client.app.state.limiter.enabled = True
    for _ in range(30):
        assert client.post("/api/registrations/search", json={"phone": "9000099999"}).status_code == 200
    response = client.post("/api/registrations/search", json={"phone": "9000099999"})
    assert response.status_code == 429
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/api/payments/config").status_code == 200


def payment_event(order, kind="payment.captured", amount=25000):
    return {"event": kind, "payload": {"payment": {"entity": {"id": "pay_test_fixture", "order_id": order["checkout"]["order_id"], "amount": amount, "currency": "INR", "status": "failed" if kind == "payment.failed" else "captured"}}}}


def deliver(client, secret, event, identifier=None):
    raw = json.dumps(event, ensure_ascii=False, indent=2).encode()
    signature = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post("/api/webhooks/razorpay", content=raw, headers={"X-Razorpay-Event-Id": identifier or "evt_" + token_hex(8), "X-Razorpay-Signature": signature, "Content-Type": "application/json"})


@pytest.mark.parametrize("payment_site", ["live"], indirect=True)
def test_registration_cutoff_preserves_existing_payment_confirmation(payment_site):
    client, gateway, secret, _, database = payment_site
    with patch("demo.razorpay_payments.datetime", wraps=datetime) as clock:
        clock.now.return_value = datetime(2026, 12, 21, 13, 51, 59, tzinfo=timezone.utc)
        assert client.get("/api/payments/config").json()["registration_open"] is True
        order, payload = register(client)
        clock.now.return_value = datetime(2026, 12, 21, 13, 52, tzinfo=timezone.utc)
        settings = client.get("/api/payments/config").json()
        assert settings["registration_open"] is False
        assert settings["opens_at"] == "2026-12-23T13:00:00+05:30"
        assert settings["closes_at"] == "2026-12-23T19:00:00+05:30"
        closed_page = client.get("/")
        assert closed_page.status_code == 200
        assert 'id="test-registration" data-registration-open hidden' in closed_page.text
        assert 'id="registration-closed" data-registration-closed  role="status"' in closed_page.text
        for method, path, submitted in [
            (client.post, "/api/registrations", {**payload, "request_key": str(uuid4())}),
            (client.post, "/api/registrations", payload),
            (client.patch, f"/api/registrations/{order['id']}", payload),
        ]:
            response = method(path, json=submitted)
            assert response.status_code == 403
            assert response.json()["detail"]["code"] == "registration_closed"
            assert len(response.json()["detail"]["contacts"]) == 3
        assert gateway.order.create.call_count == 1
        assert deliver(client, secret, payment_event(order)).status_code == 200
        assert client.get(f"/api/registrations/{order['id']}").json()["status"] == "CONFIRMED"
        assert client.get(f"/api/registrations/{order['id']}/bib.pdf").status_code == 200
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(entries)) == 1
    engine.dispose()


@pytest.mark.parametrize("payment_site", ["live"], indirect=True)
@pytest.mark.parametrize("hour,minute,second,is_open", [
    (7, 29, 59, False), (7, 30, 0, True), (13, 29, 59, True), (13, 30, 0, False),
])
def test_registration_reopening_boundaries(payment_site, hour, minute, second, is_open):
    client, gateway, _, _, _ = payment_site
    with patch("demo.razorpay_payments.datetime", wraps=datetime) as clock:
        clock.now.return_value = datetime(2026, 12, 23, hour, minute, second, tzinfo=timezone.utc)
        settings = client.get("/api/payments/config").json()
        assert settings["registration_open"] is is_open
        assert settings["opens_at"] == "2026-12-23T13:00:00+05:30"
        assert settings["closes_at"] == "2026-12-23T19:00:00+05:30"
        if is_open:
            register(client)
        else:
            payload = {"name": "Runner", "email": "runner@example.com", "phone": "+919000090000", **ADDRESS, **PARTICIPANT_RULES, "category": "3k", "shirt_size": "36", "request_key": str(uuid4()), "test_only": False}
            assert client.post("/api/registrations", json=payload).status_code == 403
        assert gateway.order.create.call_count == int(is_open)


@pytest.mark.parametrize("payment_site", ["live"], indirect=True)
def test_reopened_registration_printing_notice_in_success_pdf_and_email(payment_site):
    client, _, secret, _, database = payment_site
    with patch("demo.razorpay_payments.datetime", wraps=datetime) as clock:
        clock.now.return_value = datetime(2026, 12, 23, 7, 30, tzinfo=timezone.utc)
        order, _ = register(client)
        assert "without personalised name printing" in order["tshirt_printing_notice"]
        clock.now.return_value = datetime(2026, 12, 24, tzinfo=timezone.utc)
        assert deliver(client, secret, payment_event(order)).status_code == 200
        confirmed = client.get(f"/api/registrations/{order['id']}").json()
        assert confirmed["tshirt_printing_notice"] == order["tshirt_printing_notice"]
        pdf = pypdfium2.PdfDocument(client.get(f"/api/registrations/{order['id']}/bib.pdf").content)
        text = " ".join(pdf[0].get_textpage().get_text_range().split())
        assert "without personalised name printing" in text
        assert "Thank you for your understanding." in text
        pdf.close()
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        assert order["tshirt_printing_notice"] in connection.scalar(select(jobs.c.email_html).where(jobs.c.registration_id == order["id"]))
    engine.dispose()


@pytest.mark.parametrize("payment_site", ["live"], indirect=True)
def test_live_registration_requires_capture_and_preserves_numbers(payment_site):
    client, gateway, secret, _, _ = payment_site
    assert client.post('/api/demo/registrations', json={}).status_code == 404
    assert client.get('/api/demo/config').status_code == 200
    assert client.get("/api/payments/config").json()["test_only"] is False
    order, payload = register(client)
    assert order["tshirt_printing_notice"] is None
    assert order["test_only"] is False and order["bib"] is None
    assert order["registration_number"] is None
    assert client.post("/api/registrations", json={**payload, "test_only": True}).status_code == 422
    assert client.post("/api/registrations", json={**payload, "test_only": "false"}).status_code == 422
    assert client.post("/api/registrations", json=payload).json()["id"] == order["id"]
    assert gateway.order.create.call_count == 1
    assert client.post("/api/webhooks/razorpay", json=payment_event(order)).status_code == 400
    deliver(client, secret, payment_event(order, amount=1))
    assert client.get(f"/api/registrations/{order['id']}").json()["status"] == "PENDING"
    captured = payment_event(order)
    assert deliver(client, secret, captured, "evt_live_capture").json()["outcome"] == "confirmed"
    assert deliver(client, secret, captured, "evt_live_capture").json()["status"] == "duplicate"
    status = client.get(f"/api/registrations/{order['id']}").json()
    assert status["test_only"] is False and status["bib"] == "AK 260001" and status["pdf_ready"]
    document = pypdfium2.PdfDocument(client.get(f"/api/registrations/{order['id']}/bib.pdf").content)
    pdf_page = document[0]
    text_page = pdf_page.get_textpage()
    text = text_page.get_text_range()
    text_page.close()
    pdf_page.close()
    document.close()
    assert "REGISTRATION CONFIRMED" in text and "TEST" not in text


@pytest.mark.parametrize("payment_site", ["test", "live"], indirect=True)
def test_differently_abled_online_response_is_private_and_preserved_on_legacy_corrections(payment_site):
    client, gateway, _, _, database = payment_site
    order, payload = register(client, is_differently_abled=True)
    assert "is_differently_abled" not in json.dumps(order)
    assert "is_differently_abled" not in json.dumps(gateway.order.create.call_args.args[0])
    payload.pop("is_differently_abled")
    assert client.post("/api/registrations", json=payload).json()["id"] == order["id"]
    engine = create_engine(f"sqlite:///{database}")
    for response, include_field in ((True, False), (False, True), (None, True)):
        corrected = {**payload, "name": "Corrected online runner"}
        if include_field:
            corrected["is_differently_abled"] = response
        result = client.patch(f"/api/registrations/{order['id']}", json=corrected)
        assert result.status_code == 200
        assert result.json()["checkout"]["order_id"] == order["checkout"]["order_id"]
        with engine.connect() as connection:
            assert connection.scalar(select(entries.c.is_differently_abled).where(entries.c.id == order["id"])) is response
    assert gateway.order.create.call_count == 1
    assert "is_differently_abled" not in client.get(f"/api/registrations/{order['id']}").text
    engine.dispose()


@pytest.mark.parametrize("payment_site", ["live"], indirect=True)
def test_live_events_do_not_confirm_historical_tests(payment_site):
    client, _, secret, _, database = payment_site
    order, payload = register(client)
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(entries.update().where(entries.c.id == order["id"]).values(payment_mode="test"))
    engine.dispose()
    assert client.post("/api/registrations", json=payload).status_code == 409
    assert deliver(client, secret, payment_event(order)).json()["outcome"] == "unmatched_order_or_amount"
    status = client.get(f"/api/registrations/{order['id']}").json()
    assert status["status"] == "PENDING" and status["test_only"] is True and status["bib"] is None


@pytest.mark.parametrize("payment_site", ["live"], indirect=True)
def test_live_pause_blocks_new_orders_but_accepts_webhooks(payment_site):
    client, _, secret, _, database = payment_site
    order, payload = register(client)
    with patch.dict("os.environ", {"RAZORPAY_LIVE_ENABLED": "false"}):
        with TestClient(create_app(database), headers={"X-Demo-Request": "1"}) as paused:
            assert paused.get("/api/payments/config").json()["enabled"] is False
            assert paused.post("/api/registrations", json=payload).status_code == 503
            assert paused.patch(f"/api/registrations/{order['id']}", json=payload).status_code == 503
            assert deliver(paused, secret, payment_event(order)).json()["outcome"] == "confirmed"
    assert client.get(f"/api/registrations/{order['id']}").json()["bib"] == "AK 260001"


@pytest.mark.parametrize(("mode", "key_mode", "live_enabled", "expected"), [("test", "live", "true", False), ("live", "test", "true", False), ("live", "live", "false", False), ("live", "live", "true", True), ("disabled", "live", "true", False)])
def test_payment_mode_fails_closed(tmp_path, mode, key_mode, live_enabled, expected):
    with patch.dict("os.environ", {"RAZORPAY_MODE": mode, "RAZORPAY_LIVE_ENABLED": live_enabled, "RAZORPAY_KEY_ID": f"rzp_{key_mode}_fixture", "RAZORPAY_KEY_SECRET": token_hex(32), "RAZORPAY_WEBHOOK_SECRET": token_hex(32)}), patch("demo.razorpay_payments.razorpay.Client") as gateway:
        with TestClient(create_app(tmp_path / "mode.sqlite3")) as client:
            assert client.get("/api/payments/config").json()["enabled"] is expected
        gateway.return_value.order.create.assert_not_called()


def test_orders_are_server_owned_and_idempotent(payment_site):
    client, gateway, _, key_secret, _ = payment_site
    order, payload = register(client)
    again = client.post("/api/registrations", json=payload)
    assert again.json()["id"] == order["id"]
    assert again.json()["registration_number"] is order["registration_number"] is None
    assert gateway.order.create.call_count == 1
    assert gateway.order.create.call_args.args[0]["amount"] == 25000
    assert client.post("/api/registrations", json={**payload, "name": "Other Runner"}).status_code == 409
    assert client.post("/api/registrations", json={**payload, "phone": "+919000090001"}).status_code == 409
    assert order["checkout"]["prefill"]["contact"] == payload["phone"]
    assert client.post("/api/registrations", json={**payload, "amount_paise": 1}).status_code == 422
    assert client.post("/api/registrations", json={**payload, "test_only": False}).status_code == 422
    assert key_secret not in json.dumps(order)
    assert "rzp_test_" not in client.get("/api/event").text
    assert "rzp_test_" not in client.get("/api/payments/config").text
    assert client.get("/.env").status_code == 404


@pytest.mark.parametrize("payment_site", ["test", "live"], indirect=True)
@pytest.mark.parametrize("failed_attempt", [False, True])
def test_pending_details_can_be_corrected_without_a_new_order(payment_site, failed_attempt):
    client, gateway, secret, _, database = payment_site
    order, payload = register(client)
    if failed_attempt:
        assert deliver(client, secret, payment_event(order, "payment.failed")).json()["outcome"] == "failed"
    corrected = {**payload, "phone": "+919000090001", "email": "corrected@example.com", "tshirt_name": "  Corrected Name  ", "area_name": "Corrected area"}
    conflict = client.post("/api/registrations", json=corrected)
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "registration_details_changed"
    assert conflict.json()["detail"]["registration_id"] == order["id"]
    assert client.patch(f"/api/registrations/{order['id']}", json={**corrected, "pincode": "012345"}).status_code == 422
    assert client.patch(f"/api/registrations/{order['id']}", json={**corrected, "test_only": not corrected["test_only"]}).status_code == 422
    assert client.patch(f"/api/registrations/{order['id']}", json=corrected, headers={"Origin": "https://untrusted.example"}).status_code == 403
    response = client.patch(f"/api/registrations/{order['id']}", json=corrected)
    assert response.status_code == 200, response.text
    assert response.json()["id"] == order["id"]
    assert response.json()["registration_number"] == order["registration_number"]
    assert response.json()["checkout"]["order_id"] == order["checkout"]["order_id"]
    assert response.json()["checkout"]["prefill"]["contact"] == corrected["phone"]
    assert client.post("/api/registrations", json=corrected).json()["id"] == order["id"]
    assert gateway.order.create.call_count == 1
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        stored = connection.execute(select(entries).where(entries.c.id == order["id"])).mappings().one()
        assert stored["tshirt_name"] == "  Corrected Name  "
        assert stored["area_name"] == corrected["area_name"]
    engine.dispose()
    assert client.patch(f"/api/registrations/{order['id']}", json={**corrected, "category": "7k"}).status_code == 409
    assert client.patch(f"/api/registrations/{order['id']}", json={**corrected, "request_key": str(uuid4())}).status_code == 409
    assert deliver(client, secret, payment_event(order)).json()["outcome"] == "confirmed"
    assert client.patch(f"/api/registrations/{order['id']}", json={**corrected, "name": "Changed after payment"}).status_code == 409
    assert gateway.order.create.call_count == 1
    client.cookies.clear()
    client.get("/api/demo/config")
    assert client.patch(f"/api/registrations/{order['id']}", json=corrected).status_code == 404


@pytest.mark.parametrize(("state", "missing_order", "payment_id"), [
    ("PENDING", True, None), ("CREATING_ORDER", False, None),
    ("CONFIRMED", False, None), ("REFUNDED", False, None),
    ("PARTIALLY_REFUNDED", False, None), ("PENDING", False, "pay_late_fixture"),
])
def test_correction_rejects_unsafe_payment_states(payment_site, state, missing_order, payment_id):
    client, gateway, _, _, database = payment_site
    order, payload = register(client)
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(entries.update().where(entries.c.id == order["id"]).values(status=state, payment_id=payment_id, order_id=None if missing_order else order["checkout"]["order_id"]))
    response = client.patch(f"/api/registrations/{order['id']}", json={**payload, "name": "Unsafe correction"})
    assert response.status_code == 409
    with engine.connect() as connection:
        assert connection.scalar(select(entries.c.name).where(entries.c.id == order["id"])) == payload["name"]
        assert connection.scalar(select(func.count()).select_from(entries)) == 1
    engine.dispose()
    assert gateway.order.create.call_count == 1


def test_address_is_required_stored_and_bound_to_request(payment_site):
    client, gateway, _, _, database = payment_site
    order, payload = register(client)
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        stored = connection.execute(select(entries).where(entries.c.id == order["id"])).mappings().one()
        assert {field: stored[field] for field in ADDRESS} == ADDRESS
        assert {field: stored[field] for field in PARTICIPANT_RULES} == PARTICIPANT_RULES
        assert stored["policy_version"] == "2026-12-22-r3" and stored["policy_accepted_at"]
    engine.dispose()
    for field in ADDRESS:
        missing = {key: value for key, value in payload.items() if key != field}
        assert client.post("/api/registrations", json=missing).status_code == 422
        changed = "600001" if field == "pincode" else "Different place"
        assert client.post("/api/registrations", json={**payload, field: changed}).status_code == 409
    for invalid in ("", "012345", "63610", "6361099", "636 109", "abcdef"):
        assert client.post("/api/registrations", json={**payload, "pincode": invalid}).status_code == 422
    assert client.post("/api/registrations", json={**payload, "area_name": "   "}).status_code == 422
    assert gateway.order.create.call_count == 1
    assert "area_name" not in order
    assert "date_of_birth" not in order
    assert client.post("/api/registrations", json={**payload, "tshirt_name": payload["tshirt_name"].strip()}).status_code == 409
    for field in ("rules_acknowledged", "no_refund_acknowledged", "instagram_confirmed", "whatsapp_confirmed"):
        assert client.post("/api/registrations", json={**payload, field: False}).status_code == 422
    assert client.post("/api/registrations", json={**payload, "category": "7k", "date_of_birth": "2011-12-28", "guardian_consent": True}).status_code == 422


@pytest.mark.parametrize("payment_site", ["test", "live"], indirect=True)
def test_registration_numbers_are_assigned_only_after_capture(payment_site):
    from demo.razorpay_payments import numbers

    client, gateway, secret, _, database = payment_site
    first, _ = register(client)
    gateway.order.create.return_value["id"] = "order_" + token_hex(8)
    second, _ = register(client)
    assert first["registration_number"] is None
    assert second["registration_number"] is None
    assert first["status"] == second["status"] == "PENDING"
    assert first["bib"] is None
    assert deliver(client, secret, payment_event(first, "payment.failed")).json()["outcome"] == "failed"
    with TestClient(create_app(database)):
        pass
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(numbers)) == 0
    captured = payment_event(second)
    assert deliver(client, secret, captured, "evt_second_captured").json()["outcome"] == "confirmed"
    assert deliver(client, secret, captured, "evt_second_captured").json()["status"] == "duplicate"
    assert deliver(client, secret, captured).json()["outcome"] == "confirmed"
    assert client.get(f"/api/registrations/{second['id']}").json()["registration_number"] == "AK 260001"
    first_capture = payment_event(first)
    first_capture["payload"]["payment"]["entity"]["id"] = "pay_first_fixture"
    assert deliver(client, secret, first_capture).json()["outcome"] == "confirmed"
    assert client.get(f"/api/registrations/{first['id']}").json()["registration_number"] == "AK 260002"
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(numbers)) == 2
    engine.dispose()


@pytest.mark.parametrize(("code", "state"), [
    ("AK260005", "PENDING"), ("AK 260005", "FAILED"), ("AK 260009", "PENDING"),
    ("AK 260005", "CONFIRMED"), ("AK 260005", "REFUNDED"),
])
def test_existing_numbers_survive_restart_and_payment(payment_site, code, state):
    from demo.razorpay_payments import numbers

    client, gateway, secret, _, database = payment_site
    order, payload = register(client)
    old_number = int(code[-4:])
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(numbers.insert().values(id=old_number, registration_id=order["id"], code=code))
        connection.execute(entries.update().where(entries.c.id == order["id"]).values(status=state))
    with TestClient(create_app(database)):
        pass
    assert client.post("/api/registrations", json=payload).json()["registration_number"] == code
    if state in {"PENDING", "FAILED"}:
        assert deliver(client, secret, payment_event(order)).json()["outcome"] == "confirmed"
    assert client.get(f"/api/registrations/{order['id']}").json()["registration_number"] == code
    gateway.order.create.return_value["id"] = "order_" + token_hex(8)
    new_order, _ = register(client)
    assert new_order["registration_number"] is None
    capture = payment_event(new_order)
    capture["payload"]["payment"]["entity"]["id"] = "pay_new_fixture"
    assert deliver(client, secret, capture).json()["outcome"] == "confirmed"
    assert client.get(f"/api/registrations/{new_order['id']}").json()["registration_number"] == "AK 260001"
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(numbers)) == 2
    engine.dispose()


def test_online_registration_has_no_thousand_entry_limit(payment_site):
    client, gateway, _, _, database = payment_site
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(entries.insert(), [{"id": str(uuid4()), "owner_hash": "capacity-fixture", "request_key": str(uuid4()), "name": "Capacity Runner", "email": "runner@example.com", "phone": "+919000090000", "category": "3k", "shirt_size": "36", "amount_paise": 25000, "currency": "INR", "status": "PENDING", "created_at": "2026-12-01"} for _ in range(1000)])
    engine.dispose()
    order, _ = register(client)
    assert order["status"] == "PENDING" and gateway.order.create.call_count == 1


def test_raw_signature_and_amount_are_required(payment_site):
    client, _, secret, _, _ = payment_site
    order, _ = register(client)
    event = payment_event(order)
    assert client.post("/api/webhooks/razorpay", json=event).status_code == 400
    raw = json.dumps(event).encode()
    signature = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    assert client.post("/api/webhooks/razorpay", content=raw + b" ", headers={"X-Razorpay-Signature": signature, "X-Razorpay-Event-Id": "evt_changed"}).status_code == 400
    assert deliver(client, secret, payment_event(order, amount=1)).status_code == 200
    assert client.get(f"/api/registrations/{order['id']}").json()["status"] == "PENDING"
    assert client.get(f"/api/registrations/{order['id']}/bib.pdf").status_code == 409


def test_category_prices_are_server_owned(payment_site):
    client, gateway, secret, _, _ = payment_site
    gateway.order.create.return_value["amount"] = 30000
    payload = {"name": "Price Test Runner", "email": "runner@example.com", "phone": "+919000090000", **ADDRESS, **PARTICIPANT_RULES, "category": "7k", "shirt_size": "50", "request_key": str(uuid4()), "test_only": True}
    config = client.get("/api/payments/config").json()
    assert config["amounts_paise"] == {"3k": 25000, "7k": 30000}
    assert client.post("/api/registrations", json={**payload, "amount_paise": 25000}).status_code == 422
    response = client.post("/api/registrations", json=payload)
    assert response.status_code == 201
    order = response.json()
    assert order["checkout"]["amount"] == order["amount_paise"] == 30000
    assert gateway.order.create.call_args.args[0]["amount"] == 30000
    deliver(client, secret, payment_event(order, amount=25000))
    assert client.get(f"/api/registrations/{order['id']}").json()["status"] == "PENDING"
    deliver(client, secret, payment_event(order, amount=30000))
    assert client.get(f"/api/registrations/{order['id']}").json()["status"] == "CONFIRMED"


def test_capture_duplicate_paid_event_and_pdf(payment_site, caplog):
    client, _, secret, _, database = payment_site
    order, _ = register(client)
    event = payment_event(order)
    del client.headers['X-Demo-Request']
    assert deliver(client, secret, event, "evt_capture").status_code == 200
    assert deliver(client, secret, event, "evt_capture").json()["status"] == "duplicate"
    assert deliver(client, secret, payment_event(order, "order.paid")).status_code == 200
    status = client.get(f"/api/registrations/{order['id']}").json()
    assert status["status"] == "CONFIRMED"
    assert status["bib"].startswith("TEST-")
    assert status["email_status"] == "disabled"
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(bibs)) == 1
    engine.dispose()
    response = client.get(f"/api/registrations/{order['id']}/bib.pdf")
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")
    output = Path("artifacts/v2")
    output.mkdir(parents=True, exist_ok=True)
    (output / "confirmed-test-bib.pdf").write_bytes(response.content)
    with pypdfium2.PdfDocument(response.content) as pdf:
        page = pdf[0]
        text = page.get_textpage().get_text_range()
        assert "CONFIRMED - TEST PAYMENT" in text
        assert "Registration number: AK 260001" in text
        assert "3K: 3.4 km loop" in text
        assert "Annamalai" in text
        assert "T-shirt: 36" in text
        for width in (390, 1440):
            directory = output / str(width)
            directory.mkdir(exist_ok=True)
            page.render(scale=width / page.get_width()).to_pil().save(directory / "confirmed-test-bib.png")
    assert "runner@example.com" not in caplog.text
    assert "Demo Test Runner" not in caplog.text


def test_failed_retry_and_late_failure_do_not_downgrade_capture(payment_site):
    client, _, secret, _, _ = payment_site
    order, _ = register(client)
    deliver(client, secret, payment_event(order, "payment.failed"))
    assert client.get(f"/api/registrations/{order['id']}").json()["status"] == "FAILED"
    deliver(client, secret, payment_event(order))
    deliver(client, secret, payment_event(order, "payment.failed"))
    assert client.get(f"/api/registrations/{order['id']}").json()["status"] == "CONFIRMED"


def test_refund_before_capture_and_duplicate_refund(payment_site):
    client, _, secret, _, database = payment_site
    order, _ = register(client)
    event = {"event": "refund.processed", "payload": {"refund": {"entity": {"id": "rfnd_fixture", "payment_id": "pay_test_fixture", "amount": 25000, "status": "processed"}}}}
    assert deliver(client, secret, event).status_code == 200
    assert deliver(client, secret, event).status_code == 200
    deliver(client, secret, payment_event(order))
    assert client.get(f"/api/registrations/{order['id']}").json()["status"] == "REFUNDED"
    with TestClient(create_app(database)):
        pass
    assert client.get(f"/api/registrations/{order['id']}").json()["registration_number"] is None
    assert client.get(f"/api/registrations/{order['id']}/bib.pdf").status_code == 409


def test_private_status_pdf_and_missing_configuration(payment_site, tmp_path):
    client, _, secret, _, _ = payment_site
    order, _ = register(client)
    deliver(client, secret, payment_event(order))
    client.cookies.clear()
    client.get("/api/demo/config")
    assert client.get(f"/api/registrations/{order['id']}").status_code == 404
    assert client.get(f"/api/registrations/{order['id']}/bib.pdf").status_code == 404
    with patch.dict("os.environ", {"RAZORPAY_KEY_ID": "", "RAZORPAY_KEY_SECRET": "", "RAZORPAY_WEBHOOK_SECRET": ""}):
        with TestClient(create_app(tmp_path / "disabled.sqlite3")) as disabled:
            assert disabled.get("/api/payments/config").json()["enabled"] is False
            assert disabled.post("/api/webhooks/razorpay", content=b"{}").status_code == 503


def test_partial_refunds_do_not_double_count(payment_site):
    client, _, secret, _, _ = payment_site
    order, _ = register(client)
    deliver(client, secret, payment_event(order))
    event = {"event": "refund.processed", "payload": {"refund": {"entity": {"id": "rfnd_partial", "payment_id": "pay_test_fixture", "amount": 12500, "status": "processed"}}}}
    deliver(client, secret, event)
    deliver(client, secret, event)
    assert client.get(f"/api/registrations/{order['id']}").json()["status"] == "PARTIALLY_REFUNDED"
    event["payload"]["refund"]["entity"]["id"] = "rfnd_remainder"
    deliver(client, secret, event)
    assert client.get(f"/api/registrations/{order['id']}").json()["status"] == "REFUNDED"
    assert client.get(f"/api/registrations/{order['id']}").json()["registration_number"] == "AK 260001"


def test_missing_order_cannot_confirm_unfinished_order(payment_site):
    client, gateway, secret, _, database = payment_site
    gateway.order.create.side_effect = TimeoutError()
    payload = {"name": "Demo Runner", "email": "runner@example.com", "phone": "+919000090000", **ADDRESS, **PARTICIPANT_RULES, "category": "3k", "shirt_size": "28", "request_key": str(uuid4()), "test_only": True}
    assert client.post("/api/registrations", json=payload).status_code == 502
    event = {"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_without_order", "order_id": None, "amount": 25000, "currency": "INR", "status": "captured"}}}}
    assert deliver(client, secret, event).json()["outcome"] == "unmatched_order_or_amount"
    with TestClient(create_app(database)):
        pass
    from demo.razorpay_payments import numbers
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(numbers)) == 0
    engine.dispose()


def test_phone_and_numeric_shirt_validation(payment_site):
    client, gateway, _, _, database = payment_site
    order, payload = register(client)
    for invalid in ({"phone": "123"}, {"phone": "+915000000000"}, {"phone": "+919000090000x"}, {"shirt_size": "M"}, {"shirt_size": "26"}, {"shirt_size": "52"}, {"shirt_size": "29"}):
        assert client.post("/api/registrations", json={**payload, **invalid, "request_key": str(uuid4())}).status_code == 422
    assert client.post("/api/registrations", json={key: value for key, value in payload.items() if key != "phone"}).status_code == 422
    for size in range(28, 51, 2):
        gateway.order.create.return_value = {"id": "order_" + token_hex(8), "amount": 25000, "currency": "INR"}
        assert client.post("/api/registrations", json={**payload, "shirt_size": str(size), "request_key": str(uuid4())}).status_code == 201
    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        assert connection.scalar(select(entries.c.phone).where(entries.c.id == order["id"])) == payload["phone"]
    engine.dispose()


@pytest.mark.parametrize("payment_site", ["live"], indirect=True)
@pytest.mark.parametrize("upgrade_during_pdf", [False, True])
def test_admin_cash_upgrade_preserves_online_payment_and_regenerates_bib(payment_site, upgrade_during_pdf):
    from demo.admin import PASSWORD_HASHER
    from demo.confirmations import confirmation_pdf
    from demo.razorpay_payments import jobs

    client, gateway, secret, _, database = payment_site
    order, payload = register(client)
    password = token_hex(24)
    with patch.dict("os.environ", {"ADMIN_PASSWORD_HASH": PASSWORD_HASHER.hash(password), "RENDER_EXTERNAL_HOSTNAME": ""}):
        with TestClient(create_app(database), headers={"X-Demo-Request": "1", "Origin": "http://testserver"}) as administrator:
            endpoint = f"/api/admin/registrations/{order['id']}"
            changes = {key: value for key, value in payload.items() if key not in {"request_key", "test_only"}}
            changes.update(category="7k", revision=1, upgrade_cash_received=True, upgrade_receipt_reference="ONLINE-UPGRADE-001")
            assert administrator.patch(endpoint, json=changes).status_code == 401
            administrator.headers["X-Admin-CSRF"] = administrator.post("/api/admin/login", json={"password": password}).json()["csrf"]
            assert administrator.patch(endpoint, json=changes).status_code == 409
            assert deliver(client, secret, payment_event(order)).json()["outcome"] == "confirmed"
            before = client.get(f"/api/registrations/{order['id']}").json()
            assert administrator.patch(endpoint, json=changes, headers={"X-Admin-CSRF": "wrong"}).status_code == 403
            engine = create_engine(f"sqlite:///{database}")
            if upgrade_during_pdf:
                def upgrade_while_rendering(config, entry, origin):
                    assert entry["category"].lower() == "3k"
                    rendered = confirmation_pdf(config, entry, origin)
                    assert administrator.patch(endpoint, json=changes).status_code == 200
                    return rendered
                with engine.begin() as connection:
                    connection.execute(jobs.update().where(jobs.c.registration_id == order["id"]).values(pdf=None))
                with patch("demo.razorpay_payments.confirmation_pdf", side_effect=upgrade_while_rendering):
                    assert client.get(f"/api/registrations/{order['id']}").json()["pdf_ready"] is False
            else:
                assert administrator.patch(endpoint, json=changes).status_code == 200
            with engine.connect() as connection:
                assert connection.scalar(select(jobs.c.pdf).where(jobs.c.registration_id == order["id"])) is None
            status = client.get(f"/api/registrations/{order['id']}").json()
            assert status["category"] == "7K" and status["bib"] == before["bib"]
            assert status["amount_paise"] == 25000 and status["upgrade_cash_paise"] == 5000 and status["total_paid_paise"] == 30000
            assert status["pdf_ready"] is False
            assert client.get(f"/api/registrations/{order['id']}").json()["pdf_ready"] is True
            document = pypdfium2.PdfDocument(client.get(f"/api/registrations/{order['id']}/bib.pdf").content)
            pdf_page = document[0]
            text_page = pdf_page.get_textpage()
            text = text_page.get_text_range()
            text_page.close()
            pdf_page.close()
            document.close()
            assert "7K:" in text and "300.00" in text and "cash upgrade: INR 50.00" in text
            assert deliver(client, secret, payment_event(order), "evt_after_cash_upgrade").json()["outcome"] == "confirmed"
            with engine.connect() as connection:
                stored = connection.execute(select(entries).where(entries.c.id == order["id"])).mappings().one()
                assert stored["amount_paise"] == 25000 and stored["category"] == "7k" and stored["upgrade_cash_paise"] == 5000
                assert stored["order_id"] == order["checkout"]["order_id"] and stored["payment_id"] == "pay_test_fixture"
                html = connection.scalar(select(jobs.c.email_html).where(jobs.c.registration_id == order["id"]))
                assert "300.00" in html and "Cash received for 3K to 7K upgrade: INR 50.00" in html
            engine.dispose()
            assert gateway.order.create.call_count == 1
            refund = {"event": "refund.processed", "payload": {"refund": {"entity": {"id": "rfnd_upgrade_fixture", "payment_id": "pay_test_fixture", "amount": 25000, "status": "processed"}}}}
            assert deliver(client, secret, refund).status_code == 200
            refunded = client.get(f"/api/registrations/{order['id']}").json()
            assert refunded["status"] == "REFUNDED" and refunded["upgrade_cash_paise"] == 5000
            assert client.get(f"/api/registrations/{order['id']}/bib.pdf").status_code == 409