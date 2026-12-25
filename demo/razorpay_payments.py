from datetime import date, datetime, timezone
from hashlib import sha256
import json
import logging
import os
from typing import Annotated, Literal
import unicodedata
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator
import razorpay
from sqlalchemy import Boolean, Column, Index, Integer, LargeBinary, MetaData, String, Table, UniqueConstraint, func, insert, select, update

from demo.confirmations import confirmation_pdf, confirmation_email, send_email, tshirt_printing_notice
from demo.database import serialize_writes

payment_metadata = MetaData()
POLICY_VERSION = "2026-12-22-r3"
RESERVED_REGISTRATION_NUMBERS = frozenset({9, 23, 139})
ACKNOWLEDGEMENTS = ("rules_acknowledged", "no_refund_acknowledged", "instagram_confirmed", "whatsapp_confirmed", "guardian_consent")
numbers = Table("participant_numbers", payment_metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("registration_id", String, unique=True, nullable=False),
    Column("code", String),
    sqlite_autoincrement=True,
)
number_code_index = Index("participant_number_code_unique", numbers.c.code, unique=True)


def allocate_number(connection, identifier, *, legacy=False):
    existing = connection.execute(select(numbers).where(numbers.c.registration_id == identifier)).mappings().first()
    if existing:
        code = existing["code"] or f"AK26{existing['id']:04d}"
        if not existing["code"]:
            connection.execute(update(numbers).where(numbers.c.id == existing["id"]).values(code=code))
        return code
    issued_codes = {
        (row.code or f"AK26{row.id:04d}").replace(" ", "")
        for row in connection.execute(select(numbers.c.id, numbers.c.code))
    }
    number = 1
    while number in RESERVED_REGISTRATION_NUMBERS or f"AK26{number:04d}" in issued_codes:
        number += 1
    code = f"AK26{number:04d}" if legacy else f"AK 26{number:04d}"
    connection.execute(insert(numbers).values(registration_id=identifier, code=code))
    return code


entries = Table(
    "test_registrations", payment_metadata,
    Column("id", String, primary_key=True), Column("owner_hash", String, nullable=False),
    Column("request_key", String, nullable=False), Column("name", String, nullable=False),
    Column("email", String, nullable=False), Column("category", String, nullable=False),
    Column("phone", String, nullable=False, server_default=""),
    Column("tshirt_name", String, nullable=False, server_default=""),
    Column("date_of_birth", String, nullable=False, server_default=""),
    Column("is_differently_abled", Boolean, nullable=True),
    Column("upgrade_cash_paise", Integer, nullable=False, server_default="0"),
    Column("upgrade_receipt_reference", String, nullable=False, server_default=""),
    Column("upgraded_at", String, nullable=False, server_default=""),
    Column("prize_division", String, nullable=False, server_default=""),
    Column("policy_version", String, nullable=False, server_default=""),
    Column("policy_accepted_at", String, nullable=False, server_default=""),
    *(Column(field, Boolean, nullable=False, server_default="false") for field in ACKNOWLEDGEMENTS),
    Column("area_name", String, nullable=False, server_default=""),
    Column("post", String, nullable=False, server_default=""),
    Column("taluk", String, nullable=False, server_default=""),
    Column("district", String, nullable=False, server_default=""),
    Column("pincode", String, nullable=False, server_default=""),
    Column("shirt_size", String, nullable=False), Column("amount_paise", Integer, nullable=False),
    Column("currency", String, nullable=False), Column("order_id", String, unique=True),
    Column("payment_id", String, unique=True), Column("status", String, nullable=False),
    Column("bib_number", Integer, unique=True), Column("created_at", String, nullable=False),
    Column("payment_method", String, nullable=False, server_default="razorpay"),
    Column("payment_mode", String, nullable=False, server_default="test"),
    Column("group_name", String, nullable=False, server_default=""),
    Column("receipt_reference", String, nullable=False, server_default=""),
    Column("cash_batch_id", String, nullable=True),
    Column("revision", Integer, nullable=False, server_default="1"),
    UniqueConstraint("owner_hash", "request_key"),
)
bibs = Table("test_bib_sequence", payment_metadata, Column("id", Integer, primary_key=True, autoincrement=True), Column("registration_id", String, unique=True, nullable=False))
events = Table("razorpay_events", payment_metadata, Column("id", String, primary_key=True), Column("body_hash", String, nullable=False), Column("event_type", String, nullable=False), Column("outcome", String, nullable=False), Column("payment_mode", String, nullable=False, server_default="test"))
refunds = Table("test_refunds", payment_metadata, Column("id", String, primary_key=True), Column("payment_id", String, nullable=False), Column("amount", Integer, nullable=False), Column("payment_mode", String, nullable=False, server_default="test"))
jobs = Table("confirmation_jobs", payment_metadata, Column("registration_id", String, primary_key=True), Column("pdf", LargeBinary), Column("email_html", String), Column("email_state", String, nullable=False, default="pending"))
logger = logging.getLogger("event.payments")


class ParticipantDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=120)
    tshirt_name: Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=120)]
    date_of_birth: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    is_differently_abled: bool | None = Field(default=None, strict=True)
    prize_division: Literal["boys", "girls"]
    rules_acknowledged: bool = Field(strict=True)
    no_refund_acknowledged: bool = Field(strict=True)
    instagram_confirmed: bool = Field(strict=True)
    whatsapp_confirmed: bool = Field(strict=True)
    guardian_consent: bool = Field(default=False, strict=True)
    email: EmailStr
    phone: str = Field(pattern=r"^\+91[6-9][0-9]{9}$")
    area_name: str = Field(min_length=2, max_length=120)
    post: str = Field(min_length=2, max_length=120)
    taluk: str = Field(min_length=2, max_length=120)
    district: str = Field(min_length=2, max_length=120)
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")
    category: str
    shirt_size: str

    @field_validator("tshirt_name")
    @classmethod
    def printable_name(cls, value):
        if not value.strip() or any(unicodedata.category(character).startswith("C") for character in value):
            raise ValueError("Enter a non-empty, single-line T-shirt printing name without control characters.")
        return value

    @field_validator("date_of_birth")
    @classmethod
    def valid_birth_date(cls, value):
        date.fromisoformat(value)
        return value

    @field_validator("rules_acknowledged", "no_refund_acknowledged", "instagram_confirmed", "whatsapp_confirmed")
    @classmethod
    def acknowledgement_required(cls, value):
        if value is not True:
            raise ValueError("Participant acknowledgement is required.")
        return value


def race_day_age(date_of_birth, config):
    birthday = date.fromisoformat(date_of_birth)
    event_date = date.fromisoformat(config["event"]["date"])
    return event_date.year - birthday.year - ((event_date.month, event_date.day) < (birthday.month, birthday.day))


def validate_eligibility(participant, config):
    category = next((item for item in config["categories"] if item["id"] == participant.category), None)
    if category is None:
        raise HTTPException(422, "Choose a valid event category.")
    age = race_day_age(participant.date_of_birth, config)
    minimum = category["min_age"]
    if isinstance(minimum, int) and age < minimum:
        raise HTTPException(422, f"{category['label']} requires age {minimum}+ on event day.")
    if age < 0:
        raise HTTPException(422, "Check the participant's date of birth.")
    if age < 18 and not participant.guardian_consent:
        raise HTTPException(422, "A parent or guardian must consent for participants under 18.")


class Registration(ParticipantDetails):
    request_key: UUID
    test_only: bool = Field(strict=True)


class PhoneSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    phone: str = Field(pattern=r"^(?:\+91)?[6-9][0-9]{9}$", max_length=13)


def registration_availability(config):
    registration = config["registration"]
    windows = [{"opens_at": None, "closes_at": registration["closes_at"]}]
    if registration.get("reopening"):
        windows.append(registration["reopening"])
    now = datetime.now(timezone.utc)
    for window in windows:
        opens_at = window["opens_at"]
        closes_at = window["closes_at"]
        opening = datetime.fromisoformat(opens_at) if opens_at else None
        deadline = datetime.fromisoformat(closes_at)
        if deadline.tzinfo is None or (opening is not None and opening.tzinfo is None):
            raise ValueError("Registration window must include a timezone.")
        if opening is not None and opening >= deadline:
            raise ValueError("Registration opening must precede its deadline.")
        if now < deadline:
            is_open = opening is None or now >= opening
            return {"registration_open": is_open, "registration_scheduled": not is_open, "opens_at": opens_at, "closes_at": closes_at,
                    "next_transition_at": closes_at if is_open else opens_at, "server_now": now.isoformat()}
    return {"registration_open": False, "registration_scheduled": False, "opens_at": opens_at, "closes_at": closes_at,
            "next_transition_at": None, "server_now": now.isoformat()}


def install_payments(application, engine, config, origin, owner_hash, limiter):
    key_id = os.getenv("RAZORPAY_KEY_ID", "")
    key_secret = os.getenv("RAZORPAY_KEY_SECRET", "")
    webhook_secret = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
    payment_mode = os.getenv("RAZORPAY_MODE", "test")
    configured = bool(payment_mode in {"test", "live"} and key_id.startswith(f"rzp_{payment_mode}_") and key_secret and webhook_secret)
    enabled = configured and (payment_mode == "test" or os.getenv("RAZORPAY_LIVE_ENABLED", "false") == "true")
    client = razorpay.Client(auth=(key_id, key_secret)) if configured else None
    application.state.payment_mode = payment_mode
    amounts = {category["id"]: category["fee_inr"] * 100 for category in config["categories"]}
    if any(not isinstance(amount, int) or not 100 <= amount <= 1000000 for amount in amounts.values()):
        raise ValueError("Category fees must be between INR 1 and INR 10,000.")

    def public(entry):
        with engine.connect() as connection:
            number = connection.scalar(select(numbers.c.code).where(numbers.c.registration_id == entry["id"]))
        test_only = entry["payment_mode"] != "live"
        return {"id": entry["id"], "name": entry["name"], "category": entry["category"].upper(), "status": entry["status"], "test_only": test_only,
            "tshirt_printing_notice": tshirt_printing_notice(config, entry),
                "registration_number": number,
            "bib": (f"TEST-{entry['bib_number']:06d}" if test_only else number) if entry["bib_number"] else None,
                "amount_paise": entry["amount_paise"], "currency": entry["currency"],
                "upgrade_cash_paise": entry["upgrade_cash_paise"], "total_paid_paise": entry["amount_paise"] + entry["upgrade_cash_paise"]}

    def owned(connection, identifier, request):
        entry = connection.execute(select(entries).where(entries.c.id == str(identifier), entries.c.owner_hash == owner_hash(request))).mappings().first()
        if not entry:
            raise HTTPException(404, "Registration not found.")
        return dict(entry)

    def fulfil(identifier):
        try:
            with engine.begin() as connection:
                serialize_writes(connection)
                entry = connection.execute(select(entries).where(entries.c.id == identifier)).mappings().first()
                job = connection.execute(select(jobs).where(jobs.c.registration_id == identifier)).mappings().first()
                if not entry or entry["status"] != "CONFIRMED" or not job:
                    return
                entry = dict(entry)
                needs_pdf = job["pdf"] is None
            if needs_pdf:
                pdf = confirmation_pdf(config, {**entry, **public(entry)}, origin)
                html = confirmation_email(config, {**entry, **public(entry)}, origin)
                with engine.begin() as connection:
                    saved = connection.execute(update(jobs).where(jobs.c.registration_id == identifier, jobs.c.pdf.is_(None), jobs.c.registration_id.in_(select(entries.c.id).where(entries.c.id == identifier, entries.c.revision == entry["revision"], entries.c.status == "CONFIRMED"))).values(pdf=pdf, email_html=html)).rowcount
                    if not saved:
                        return
            with engine.begin() as connection:
                claimed = connection.execute(update(jobs).where(jobs.c.registration_id == identifier, jobs.c.email_state == "pending").values(email_state="sending")).rowcount
                job = connection.execute(select(jobs).where(jobs.c.registration_id == identifier)).mappings().one()
            if claimed:
                state = send_email(config, entry["email"], job["email_html"], job["pdf"], test_only=entry["payment_mode"] != "live")
                with engine.begin() as connection:
                    connection.execute(update(jobs).where(jobs.c.registration_id == identifier).values(email_state=state))
        except Exception:
            logger.error("confirmation outcome=failed")

    @application.get("/api/payments/config")
    def payment_config():
        return {"enabled": enabled, "test_only": payment_mode != "live", "mode": payment_mode, "amount_paise": amounts["3k"], "amounts_paise": amounts, "currency": "INR", **registration_availability(config)}

    @application.post("/api/registrations/search")
    @limiter.shared_limit("30/minute", scope="public-phone-search")
    def search_registrations(payload: PhoneSearch, request: Request):
        phone = payload.phone if payload.phone.startswith("+91") else f"+91{payload.phone}"
        with engine.connect() as connection:
            rows = connection.execute(select(entries.c.name, entries.c.tshirt_name, entries.c.phone, numbers.c.code.label("registration_number")).outerjoin(
                numbers, numbers.c.registration_id == entries.c.id,
            ).where(
                entries.c.phone == phone,
                entries.c.status.in_(["CONFIRMED", "PAID_CASH"]),
                (entries.c.payment_mode == payment_mode) | (entries.c.payment_method == "cash"),
            ).order_by(entries.c.created_at, entries.c.id)).mappings().all()
        return {"items": [dict(row) for row in rows]}

    @application.post("/api/registrations", status_code=201)
    @limiter.shared_limit("60/minute", scope="demo-writes")
    def register(payload: Registration, request: Request):
        validate_submission(payload)
        amount = amounts[payload.category]
        owner = owner_hash(request)
        with engine.begin() as connection:
            serialize_writes(connection)
            require_registration_open()
            entry = connection.execute(select(entries).where(entries.c.owner_hash == owner, entries.c.request_key == str(payload.request_key))).mappings().first()
            if entry:
                if entry["payment_mode"] != payment_mode:
                    raise HTTPException(409, "This request belongs to a different payment mode. Start a new registration.")
                if any(entry[field] != value for field, value in payload.model_dump(mode="json", exclude={"request_key", "test_only"}, exclude_unset=True).items()):
                    raise HTTPException(409, {"code": "registration_details_changed", "message": "Request key already used with different details.", "registration_id": entry["id"]})
                if not entry["order_id"]:
                    raise HTTPException(409, "Order creation needs reconciliation. Do not retry payment; contact the organiser.")
            else:
                identifier = str(uuid4())
                now = datetime.now(timezone.utc).isoformat()
                details = payload.model_dump(mode="json", exclude={"request_key", "test_only"}, exclude_unset=True)
                connection.execute(insert(entries).values(**details, id=identifier, owner_hash=owner, request_key=str(payload.request_key), payment_mode=payment_mode, amount_paise=amount, currency="INR", status="CREATING_ORDER", created_at=now, policy_version=POLICY_VERSION, policy_accepted_at=now))
                entry = connection.execute(select(entries).where(entries.c.id == identifier)).mappings().one()
            entry = dict(entry)
        if not entry["order_id"]:
            try:
                order = client.order.create({"amount": amount, "currency": "INR", "receipt": entry["id"], "partial_payment": False}, timeout=10)
                if order.get("amount") != amount or order.get("currency") != "INR" or not str(order.get("id", "")).startswith("order_"):
                    raise ValueError("Unexpected order response")
                with engine.begin() as connection:
                    connection.execute(update(entries).where(entries.c.id == entry["id"]).values(order_id=order["id"], status="PENDING"))
                entry.update(order_id=order["id"], status="PENDING")
            except Exception:
                logger.error("order outcome=reconciliation_required")
                raise HTTPException(502, "Order creation could not be confirmed. Contact the organiser before retrying.") from None
        return checkout_response(entry)

    def require_registration_open():
        if not registration_availability(config)["registration_open"]:
            raise HTTPException(403, {"code": "registration_closed", "message": "Registration is closed. Please contact the organisers directly.", "contacts": config["contacts"]})

    def validate_submission(payload):
        require_registration_open()
        if not enabled:
            raise HTTPException(503, "Razorpay test checkout is not configured." if payment_mode == "test" else "Online registration is currently unavailable.")
        if payload.test_only != (payment_mode == "test") or payload.category not in config["routes"] or payload.shirt_size not in config["registration"]["tshirt_sizes"]:
            raise HTTPException(422, "Check the payment mode, category, size and consent.")
        validate_eligibility(payload, config)

    @application.patch("/api/registrations/{identifier}")
    @limiter.shared_limit("60/minute", scope="demo-writes")
    def correct_registration(identifier: UUID, payload: Registration, request: Request):
        validate_submission(payload)
        details = payload.model_dump(mode="json", exclude={"request_key", "test_only"}, exclude_unset=True)
        with engine.begin() as connection:
            serialize_writes(connection)
            require_registration_open()
            entry = owned(connection, identifier, request)
            if entry["payment_mode"] != payment_mode or entry["request_key"] != str(payload.request_key):
                raise HTTPException(409, "This request does not match the existing registration.")
            if not entry["order_id"]:
                raise HTTPException(409, "Order creation needs reconciliation. Do not retry payment; contact the organiser.")
            if any(entry[field] != value for field, value in details.items()):
                if entry["status"] not in {"PENDING", "FAILED"} or entry["payment_id"] or entry["bib_number"]:
                    raise HTTPException(409, "This registration already has a payment. Refresh its status and contact the organiser to correct details. Do not pay again.")
                if entry["category"] != payload.category or entry["amount_paise"] != amounts[payload.category]:
                    raise HTTPException(409, "An existing payment order cannot change category or fee. Contact the organiser before starting another registration.")
                changes = {**details, "policy_version": POLICY_VERSION, "policy_accepted_at": datetime.now(timezone.utc).isoformat()}
                connection.execute(update(entries).where(entries.c.id == entry["id"]).values(**changes))
                entry.update(changes)
        return checkout_response(entry)

    def checkout_response(entry):
        return {**public(entry), "checkout": {"key": key_id, "order_id": entry["order_id"], "amount": entry["amount_paise"], "currency": entry["currency"], "name": config["organiser"]["name_en"], "description": f"{config['event']['name_en']} - {entry['category'].upper()}", "image": origin + config["organiser"]["logo"], "prefill": {"name": entry["name"], "email": entry["email"], "contact": entry["phone"]}}}

    @application.get("/api/registrations/{identifier}")
    def registration_status(identifier: UUID, request: Request, background: BackgroundTasks):
        with engine.connect() as connection:
            entry = owned(connection, identifier, request)
            job = connection.execute(select(jobs).where(jobs.c.registration_id == str(identifier))).mappings().first()
        if entry["status"] == "CONFIRMED":
            background.add_task(fulfil, str(identifier))
        return {**public(entry), "pdf_ready": bool(job and job["pdf"]), "email_status": job["email_state"] if job else "pending"}

    @application.get("/api/registrations/{identifier}/bib.pdf")
    def download_bib(identifier: UUID, request: Request):
        with engine.connect() as connection:
            entry = owned(connection, identifier, request)
            if entry["status"] != "CONFIRMED":
                raise HTTPException(409, "Bib unavailable until confirmed; refunded bibs are invalid.")
            pdf = connection.scalar(select(jobs.c.pdf).where(jobs.c.registration_id == str(identifier)))
        if not pdf:
            raise HTTPException(409, "PDF is being prepared. Refresh registration status.")
        return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{public(entry)["bib"]}.pdf"'})

    @application.post("/api/webhooks/razorpay")
    async def webhook(request: Request, background: BackgroundTasks):
        if not configured:
            raise HTTPException(503, "Payment webhook is not configured.")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 262144:
                raise HTTPException(413, "Webhook too large.")
        try:
            client.utility.verify_webhook_signature(bytes(raw).decode("utf-8"), request.headers.get("x-razorpay-signature", ""), webhook_secret)
        except Exception:
            logger.warning("webhook outcome=invalid_signature")
            raise HTTPException(400, "Invalid webhook signature.") from None
        event_id = request.headers.get("x-razorpay-event-id", "")
        if not event_id or len(event_id) > 128:
            raise HTTPException(400, "Missing or invalid event ID.")
        try:
            body = json.loads(raw)
            event_type = body["event"]
            payload = body["payload"]
            payment = payload.get("payment", {}).get("entity", {})
            refund = payload.get("refund", {}).get("entity", {})
            if not isinstance(event_type, str) or not isinstance(payment, dict) or not isinstance(refund, dict):
                raise ValueError()
        except (ValueError, KeyError, TypeError, AttributeError):
            raise HTTPException(400, "Invalid webhook payload.") from None
        digest = sha256(raw).hexdigest()
        job_id = None
        with engine.begin() as connection:
            serialize_writes(connection)
            previous = connection.execute(select(events).where(events.c.id == event_id)).mappings().first()
            if previous:
                if previous["body_hash"] != digest or previous["payment_mode"] != payment_mode:
                    raise HTTPException(409, "Event ID collision.")
                logger.info("webhook outcome=duplicate")
                return {"status": "duplicate"}
            outcome = "ignored"
            if event_type in {"payment.captured", "payment.failed", "order.paid"}:
                order_id = payment.get("order_id")
                entry = connection.execute(select(entries).where(entries.c.order_id == order_id)).mappings().first() if isinstance(order_id, str) and order_id.startswith("order_") else None
                if entry and entry["payment_mode"] == payment_mode and payment.get("amount") == entry["amount_paise"] and payment.get("currency") == entry["currency"] and str(payment.get("id", "")).startswith("pay_"):
                    identifier = entry["id"]
                    if event_type == "payment.failed" and entry["status"] in {"PENDING", "FAILED"}:
                        connection.execute(update(entries).where(entries.c.id == identifier).values(status="FAILED"))
                        outcome = "failed"
                    elif event_type in {"payment.captured", "order.paid"} and payment.get("status") == "captured" and (not entry["payment_id"] or entry["payment_id"] == payment["id"]):
                        number = entry["bib_number"]
                        if number is None:
                            number = connection.execute(insert(bibs).values(registration_id=identifier)).inserted_primary_key[0]
                        refunded = connection.scalar(select(func.coalesce(func.sum(refunds.c.amount), 0)).where(refunds.c.payment_id == payment["id"], refunds.c.payment_mode == payment_mode))
                        state = "REFUNDED" if refunded >= entry["amount_paise"] else "PARTIALLY_REFUNDED" if refunded else "CONFIRMED"
                        connection.execute(update(entries).where(entries.c.id == identifier).values(status=state, payment_id=payment["id"], bib_number=number))
                        if state == "CONFIRMED":
                            allocate_number(connection, identifier)
                            if not connection.scalar(select(jobs.c.registration_id).where(jobs.c.registration_id == identifier)):
                                connection.execute(insert(jobs).values(registration_id=identifier, email_state="pending"))
                            job_id = identifier
                        outcome = state.lower()
                else:
                    outcome = "unmatched_order_or_amount"
            elif event_type == "refund.processed":
                if not (str(refund.get("id", "")).startswith("rfnd_") and str(refund.get("payment_id", "")).startswith("pay_") and isinstance(refund.get("amount"), int) and refund["amount"] > 0 and refund.get("status") == "processed"):
                    raise HTTPException(400, "Invalid refund event.")
                if not connection.scalar(select(refunds.c.id).where(refunds.c.id == refund["id"])):
                    connection.execute(insert(refunds).values(id=refund["id"], payment_id=refund["payment_id"], amount=refund["amount"], payment_mode=payment_mode))
                entry = connection.execute(select(entries).where(entries.c.payment_id == refund["payment_id"])).mappings().first()
                if entry and entry["payment_mode"] == payment_mode:
                    refunded = connection.scalar(select(func.sum(refunds.c.amount)).where(refunds.c.payment_id == refund["payment_id"], refunds.c.payment_mode == payment_mode))
                    state = "REFUNDED" if refunded >= entry["amount_paise"] else "PARTIALLY_REFUNDED"
                    connection.execute(update(entries).where(entries.c.id == entry["id"]).values(status=state))
                    outcome = state.lower()
                else:
                    outcome = "refund_saved_before_capture"
            connection.execute(insert(events).values(id=event_id, body_hash=digest, payment_mode=payment_mode, event_type=event_type[:80] if event_type in {"payment.captured", "payment.failed", "order.paid", "refund.processed"} else "unsupported", outcome=outcome))
        if job_id:
            background.add_task(fulfil, job_id)
        safe_type = event_type if event_type in {"payment.captured", "payment.failed", "order.paid", "refund.processed"} else "unsupported"
        logger.info("webhook type=%s outcome=%s", safe_type, outcome)
        return {"status": "processed", "outcome": outcome}