from hashlib import sha256
from io import BytesIO, StringIO
import csv
import hmac
import json
import logging
import os
from pathlib import Path
from secrets import token_urlsafe
from threading import BoundedSemaphore
import time
from typing import Annotated, Literal
from datetime import datetime, timezone
from uuid import UUID, uuid4

from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, ValidationError, field_validator
from sqlalchemy import Column, Float, Integer, MetaData, String, Table, case, delete, func, insert, literal, or_, select, union_all, update

from demo.razorpay_payments import ACKNOWLEDGEMENTS, POLICY_VERSION, ParticipantDetails, allocate_number, bibs, entries, jobs, numbers, race_day_age, refunds, validate_eligibility
from demo.database import padded_number, serialize_writes
from demo.confirmations import tshirt_printing_notice

admin_metadata = MetaData()
postal_states = Table("admin_postal_states", admin_metadata,
    Column("pincode", String, primary_key=True), Column("state", String, nullable=False))


def seed_postal_states(connection):
    if connection.execute(select(postal_states.c.pincode).limit(1)).first():
        return
    path = Path(__file__).resolve().parents[1] / "backend/app/config/india-postal-states.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    connection.execute(insert(postal_states), [{"pincode": pin, "state": state} for pin, state in data["pincodes"].items()])


sessions = Table(
    "admin_sessions", admin_metadata,
    Column("token_hash", String, primary_key=True),
    Column("csrf", String, nullable=False),
    Column("credential", String, nullable=False),
    Column("created_at", Float, nullable=False),
    Column("last_seen", Float, nullable=False),
)
attempts = Table(
    "admin_login_attempts", admin_metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("client_hash", String, nullable=False),
    Column("created_at", Float, nullable=False, index=True),
)
organiser_sessions = sessions.to_metadata(admin_metadata, name="organiser_sessions")
organiser_attempts = attempts.to_metadata(admin_metadata, name="organiser_login_attempts")
PASSWORD_HASHER = PasswordHasher()
cash_batches = Table("cash_batches", admin_metadata,
    Column("id", String, primary_key=True), Column("request_digest", String, nullable=False),
    Column("receipt_reference", String, unique=True, nullable=False),
    Column("total_paise", Integer, nullable=False), Column("created_at", String, nullable=False))
audit = Table("admin_registration_audit", admin_metadata,
    Column("id", Integer, primary_key=True, autoincrement=True), Column("action", String, nullable=False),
    Column("record_id", String, nullable=False), Column("credential", String, nullable=False),
    Column("fields", String, nullable=False), Column("created_at", String, nullable=False))
event_day = Table("admin_event_day", admin_metadata,
    Column("registration_id", String, primary_key=True),
    Column("tshirt_given_at", String), Column("goodies_given_at", String), Column("attended_at", String),
    Column("revision", Integer, nullable=False))


class EventDayUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0, strict=True)
    registration_revision: int = Field(ge=1, strict=True)
    tshirt_given: bool = Field(strict=True)
    goodies_given: bool = Field(strict=True)
    attended: bool = Field(strict=True)


class CashParticipant(ParticipantDetails):
    email: EmailStr | None = None


class CashBatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_key: UUID
    group_name: str = Field(min_length=2, max_length=120)
    receipt_reference: str = Field(min_length=2, max_length=120)
    cash_received: Literal[True]
    participants: list[CashParticipant] = Field(min_length=1, max_length=100)


class OnSpotCashRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_key: UUID
    name: str = Field(min_length=2, max_length=120)
    tshirt_name: Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=120)]
    category: Literal["3k", "7k"]
    phone: str = Field(pattern=r"^\+91[6-9][0-9]{9}$")
    cash_received: bool = Field(strict=True)

    @field_validator("tshirt_name")
    @classmethod
    def printable_name(cls, value):
        return ParticipantDetails.printable_name(value)


class ParticipantEdit(CashParticipant):
    revision: int = Field(ge=1)
    upgrade_cash_received: bool = Field(default=False, strict=True)
    upgrade_receipt_reference: str = Field(default="", max_length=120)


class RegistrationDeletion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    source: Literal["razorpay", "cash", "simulator"]
    revision: int = Field(ge=0, strict=True)
    status: str = Field(min_length=1, max_length=32)


class RegistrationDeletionBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: Literal["DELETE"]
    entries: list[RegistrationDeletion] = Field(min_length=1, max_length=100)


IDLE_SECONDS = 15 * 60
SESSION_SECONDS = 8 * 60 * 60
LOGIN_WINDOW = 15 * 60
logger = logging.getLogger("event.admin")


def valid_password_hash(value):
    try:
        parameters = extract_parameters(value)
        return parameters.type == Type.ID and 65536 <= parameters.memory_cost <= 131072 and 3 <= parameters.time_cost <= 6 and 1 <= parameters.parallelism <= 4 and parameters.hash_len >= 32 and parameters.salt_len >= 16
    except (InvalidHashError, ValueError, TypeError):
        return False


def install_access(application, engine, public_origin, *, scope, password_setting, session_table, attempt_table):
    password_hash = os.getenv(password_setting, "")
    enabled = valid_password_hash(password_hash)
    credential = sha256(password_hash.encode()).hexdigest()
    cookie = f"__Host-event_{scope}" if public_origin else f"event_{scope}_local"
    label = "Administrator" if scope == "admin" else "Organiser"
    access_label = "Admin" if scope == "admin" else "Organiser"
    verification_slot = BoundedSemaphore(1)

    def origin_check(request):
        expected = public_origin or str(request.base_url).rstrip("/")
        if request.headers.get("origin") != expected or request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, f"Same-origin {scope} requests only.")

    def authenticated(request):
        if not enabled:
            raise HTTPException(503, f"{access_label} access is not configured.")
        token = request.cookies.get(cookie, "")
        if len(token) != 43:
            raise HTTPException(401, f"{label} sign-in required.")
        digest = sha256(token.encode()).hexdigest()
        now = time.time()
        with engine.begin() as connection:
            session = connection.execute(select(session_table).where(session_table.c.token_hash == digest)).mappings().first()
            if not session or session["credential"] != credential or now - session["last_seen"] >= IDLE_SECONDS or now - session["created_at"] >= SESSION_SECONDS:
                connection.execute(delete(session_table).where(session_table.c.token_hash == digest))
                session = None
            else:
                connection.execute(update(session_table).where(session_table.c.token_hash == digest).values(last_seen=now))
        if session is None:
            raise HTTPException(401, f"{label} sign-in required.")
        return dict(session)

    def csrf_check(request, session):
        origin_check(request)
        if not hmac.compare_digest(request.headers.get(f"x-{scope}-csrf", "").encode(), session["csrf"].encode()):
            raise HTTPException(403, f"Invalid {scope} request token.")

    @application.post(f"/api/{scope}/login")
    async def login(request: Request, response: Response):
        if not enabled:
            raise HTTPException(503, f"{access_label} access is not configured.")
        origin_check(request)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(400, "Invalid sign-in request.")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 4096:
                raise HTTPException(413, "Sign-in request too large.")
        try:
            body = json.loads(raw)
            password = body.get("password")
            if not isinstance(password, str) or not 1 <= len(password) <= 256:
                raise ValueError()
        except (ValueError, AttributeError, UnicodeError, RecursionError):
            raise HTTPException(400, "Invalid sign-in request.") from None
        now = time.time()
        client_hash = sha256((request.client.host if request.client else "unknown").encode()).hexdigest()
        with engine.begin() as connection:
            serialize_writes(connection)
            connection.execute(delete(attempt_table).where(attempt_table.c.created_at <= now - LOGIN_WINDOW))
            local_count = connection.scalar(select(func.count()).select_from(attempt_table).where(attempt_table.c.client_hash == client_hash))
            total_count = connection.scalar(select(func.count()).select_from(attempt_table))
            if local_count >= 5 or total_count >= 20:
                raise HTTPException(429, "Too many sign-in attempts. Try again later.", headers={"Retry-After": str(LOGIN_WINDOW)})
            connection.execute(insert(attempt_table).values(client_hash=client_hash, created_at=now))
        if not verification_slot.acquire(blocking=False):
            raise HTTPException(429, "Sign-in busy. Try again shortly.", headers={"Retry-After": "2"})
        try:
            from starlette.concurrency import run_in_threadpool
            try:
                await run_in_threadpool(PASSWORD_HASHER.verify, password_hash, password)
            except (VerificationError, UnicodeError):
                raise HTTPException(401, f"Invalid {label.lower()} credentials.") from None
        finally:
            verification_slot.release()
        token = token_urlsafe(32)
        csrf = token_urlsafe(32)
        with engine.begin() as connection:
            connection.execute(delete(session_table).where((session_table.c.last_seen <= now - IDLE_SECONDS) | (session_table.c.created_at <= now - SESSION_SECONDS) | (session_table.c.credential != credential)))
            connection.execute(delete(session_table).where(session_table.c.token_hash == sha256(request.cookies.get(cookie, "").encode()).hexdigest()))
            connection.execute(insert(session_table).values(token_hash=sha256(token.encode()).hexdigest(), csrf=csrf, credential=credential, created_at=now, last_seen=now))
        response.set_cookie(cookie, token, max_age=SESSION_SECONDS, httponly=True, secure=bool(public_origin), samesite="strict", path="/")
        logger.info("%s action=login_success", scope)
        return {"csrf": csrf, "idle_seconds": IDLE_SECONDS}

    @application.get(f"/api/{scope}/session")
    def session_status(request: Request):
        session = authenticated(request)
        return {"csrf": session["csrf"], "idle_seconds": IDLE_SECONDS}

    @application.post(f"/api/{scope}/logout", status_code=204)
    def logout(request: Request):
        session = authenticated(request)
        csrf_check(request, session)
        with engine.begin() as connection:
            connection.execute(delete(session_table).where(session_table.c.token_hash == session["token_hash"]))
        response = Response(status_code=204)
        response.delete_cookie(cookie, httponly=True, secure=bool(public_origin), samesite="strict", path="/")
        logger.info("%s action=logout", scope)
        return response

    def require_access(request: Request):
        return authenticated(request)

    return require_access, csrf_check


def install_admin(application, engine, config, public_origin, demo_entries, demo_payments):
    require_admin, csrf_check = install_access(application, engine, public_origin, scope="admin", password_setting="ADMIN_PASSWORD_HASH", session_table=sessions, attempt_table=attempts)
    require_organiser, organiser_csrf = install_access(application, engine, public_origin, scope="organiser", password_setting="ORGANISER_PASSWORD_HASH", session_table=organiser_sessions, attempt_table=organiser_attempts)
    categories = {category["id"]: category["fee_inr"] * 100 for category in config["categories"]}

    def validate_participant(participant):
        if participant.category not in categories or participant.shirt_size not in config["registration"]["tshirt_sizes"]:
            raise HTTPException(422, "Choose a valid category and T-shirt size.")
        validate_eligibility(participant, config)

    csv_fields = ["name", "email", "phone", "category", "shirt_size", "area_name", "post", "taluk", "district", "pincode", "tshirt_name", "date_of_birth", "prize_division", *ACKNOWLEDGEMENTS, "is_differently_abled"]

    @application.get("/api/admin/cash-template.csv")
    def cash_template(session=Depends(require_admin)):
        return Response(",".join(csv_fields) + "\r\n", media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="cash-participants-template.csv"'})

    @application.post("/api/admin/cash-preview")
    async def preview_cash(request: Request, session=Depends(require_admin)):
        csrf_check(request, session)
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 262144:
                raise HTTPException(413, "CSV must be smaller than 256 KB.")
        try:
            reader = csv.DictReader(StringIO(raw.decode("utf-8-sig")), strict=True)
            if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)) or set(reader.fieldnames) not in (set(csv_fields), set(csv_fields) - {"is_differently_abled"}):
                raise HTTPException(422, "CSV headings must match the cash participant template.")
            participants = []
            for row_number, row in enumerate(reader, start=2):
                if len(participants) >= 100:
                    raise HTTPException(422, "A batch can contain at most 100 players.")
                row["email"] = row.get("email") or None
                phone = (row.get("phone") or "").strip()
                row["phone"] = "+91" + phone if len(phone) == 10 and phone.isascii() and phone.isdigit() else phone
                try:
                    for field in ACKNOWLEDGEMENTS:
                        confirmation = (row.get(field) or "").strip().lower()
                        if confirmation not in {"true", "false"}:
                            raise ValueError()
                        row[field] = confirmation == "true"
                    declaration = (row.get("is_differently_abled") or "").strip().lower()
                    if declaration not in {"", "true", "false"}:
                        raise ValueError()
                    row["is_differently_abled"] = {"": None, "true": True, "false": False}[declaration]
                    participant = CashParticipant.model_validate(row)
                    validate_participant(participant)
                except (ValidationError, HTTPException, ValueError) as error:
                    detail = error.detail if isinstance(error, HTTPException) else "Check required fields, printing name, birth date, division, email, WhatsApp, size, PIN code and confirmations."
                    raise HTTPException(422, f"Invalid participant on CSV row {row_number}. {detail}") from None
                participants.append(participant.model_dump(mode="json"))
        except (UnicodeError, csv.Error):
            raise HTTPException(422, "Upload a valid UTF-8 CSV file.") from None
        if not participants:
            raise HTTPException(422, "The CSV contains no players.")
        return {"participants": participants, "total_paise": sum(categories[participant["category"]] for participant in participants)}

    @application.post("/api/admin/cash-registrations", status_code=201)
    def register_cash(payload: CashBatch, request: Request, session=Depends(require_admin)):
        csrf_check(request, session)
        for participant in payload.participants:
            validate_participant(participant)
        canonical = payload.model_dump_json(exclude={"participants": {index: {"is_differently_abled"} for index, participant in enumerate(payload.participants) if participant.is_differently_abled is None}})
        digest = sha256(canonical.encode()).hexdigest()
        batch_id = str(payload.request_key)
        now = datetime.now(timezone.utc).isoformat()
        fingerprints = [participant.model_dump_json(exclude={"is_differently_abled"} if participant.is_differently_abled is None else set()) for participant in payload.participants]
        if len(set(fingerprints)) != len(fingerprints):
            raise HTTPException(422, "The batch contains identical participant rows.")
        with engine.begin() as connection:
            serialize_writes(connection)
            previous = connection.execute(select(cash_batches).where(cash_batches.c.id == batch_id)).mappings().first()
            if previous and previous["request_digest"] != digest:
                raise HTTPException(409, "This batch request was already used with different details.")
            if not previous:
                if connection.scalar(select(cash_batches.c.id).where(cash_batches.c.receipt_reference == payload.receipt_reference)):
                    raise HTTPException(409, "This cash receipt has already been recorded.")
                total = sum(categories[participant.category] for participant in payload.participants)
                connection.execute(insert(cash_batches).values(id=batch_id, request_digest=digest, receipt_reference=payload.receipt_reference, total_paise=total, created_at=now))
                for participant in payload.participants:
                    identifier = str(uuid4())
                    details = participant.model_dump(mode="json")
                    details["email"] = details["email"] or ""
                    connection.execute(insert(entries).values(**details, id=identifier, owner_hash="admin-cash", request_key=str(uuid4()), amount_paise=categories[participant.category], currency="INR", status="PAID_CASH", payment_method="cash", group_name=payload.group_name, receipt_reference=payload.receipt_reference, cash_batch_id=batch_id, created_at=now, policy_version=POLICY_VERSION, policy_accepted_at=now))
                    allocate_number(connection, identifier)
                connection.execute(insert(audit).values(action="cash_batch_created", record_id=batch_id, credential=session["credential"], fields="[]", created_at=now))
            else:
                total = previous["total_paise"]
            saved = connection.execute(select(entries.c.id, entries.c.name, numbers.c.code.label("number")).join(numbers, numbers.c.registration_id == entries.c.id).where(entries.c.cash_batch_id == batch_id).order_by(numbers.c.id)).mappings().all()
        return {"batch_id": batch_id, "total_paise": total, "status": "PAID_CASH", "participants": [{"id": row["id"], "name": row["name"], "registration_number": row["number"]} for row in saved]}

    @application.post("/api/admin/on-spot-registrations", status_code=201)
    def register_on_spot(payload: OnSpotCashRegistration, request: Request, session=Depends(require_admin)):
        csrf_check(request, session)
        if not payload.cash_received:
            raise HTTPException(422, "Confirm that cash was received in full.")
        if payload.category not in categories:
            raise HTTPException(422, "Choose a valid event category.")
        digest = sha256(("on-spot:" + payload.model_dump_json()).encode()).hexdigest()
        batch_id = str(payload.request_key)
        now = datetime.now(timezone.utc).isoformat()
        with engine.begin() as connection:
            serialize_writes(connection)
            previous = connection.execute(select(cash_batches).where(cash_batches.c.id == batch_id)).mappings().first()
            if previous and previous["request_digest"] != digest:
                raise HTTPException(409, "This request was already used with different details. Retry the original entry.")
            if not previous:
                total = categories[payload.category]
                receipt = f"ONSPOT-{batch_id}"
                connection.execute(insert(cash_batches).values(id=batch_id, request_digest=digest, receipt_reference=receipt, total_paise=total, created_at=now))
                identifier = str(uuid4())
                connection.execute(insert(entries).values(
                    **payload.model_dump(mode="json", exclude={"request_key", "cash_received"}),
                    id=identifier, owner_hash="admin-cash", request_key=batch_id, email="", shirt_size="",
                    amount_paise=total, currency="INR", status="PAID_CASH", payment_method="cash",
                    group_name="On-the-spot registration", receipt_reference=receipt, cash_batch_id=batch_id, created_at=now,
                    **{field: False for field in ACKNOWLEDGEMENTS},
                ))
                allocate_number(connection, identifier)
                connection.execute(insert(audit).values(action="on_spot_cash_created", record_id=identifier, credential=session["credential"], fields="[]", created_at=now))
            else:
                total = previous["total_paise"]
            saved = connection.execute(select(entries.c.id, entries.c.name, numbers.c.code.label("number")).join(numbers, numbers.c.registration_id == entries.c.id).where(entries.c.cash_batch_id == batch_id)).mappings().one()
        return {"total_paise": total, "status": "PAID_CASH", "id": saved["id"], "name": saved["name"], "registration_number": saved["number"]}

    @application.patch("/api/admin/registrations/{identifier}")
    def edit_participant(identifier: UUID, payload: ParticipantEdit, request: Request, session=Depends(require_admin)):
        csrf_check(request, session)
        validate_participant(payload)
        with engine.begin() as connection:
            serialize_writes(connection)
            current = connection.execute(select(entries).where(entries.c.id == str(identifier))).mappings().first()
            if not current:
                raise HTTPException(404, "Participant not found.")
            if current["revision"] != payload.revision:
                raise HTTPException(409, "This participant was changed. Refresh before editing again.")
            details = payload.model_dump(mode="json", exclude={"revision", "upgrade_cash_received", "upgrade_receipt_reference"}, exclude_unset=True)
            upgrading = payload.category != current["category"]
            if upgrading:
                paid = (current["payment_method"] == "cash" and current["status"] == "PAID_CASH") or (current["payment_method"] == "razorpay" and current["payment_mode"] == "live" and current["status"] == "CONFIRMED")
                if current["category"] != "3k" or payload.category != "7k" or not paid or current["upgrade_cash_paise"]:
                    raise HTTPException(409, "Only paid 3K entries can be upgraded to 7K. Test, unpaid and refunded entries cannot be upgraded.")
                difference = categories["7k"] - current["amount_paise"]
                if difference <= 0 or not payload.upgrade_cash_received or len(payload.upgrade_receipt_reference) < 2:
                    raise HTTPException(409, "Confirm the full upgrade fee difference was received in cash and provide its receipt reference.")
                if connection.scalar(select(entries.c.id).where(entries.c.upgrade_receipt_reference == payload.upgrade_receipt_reference)):
                    raise HTTPException(409, "This upgrade cash receipt has already been recorded.")
                if not connection.scalar(select(numbers.c.code).where(numbers.c.registration_id == str(identifier))):
                    raise HTTPException(409, "The paid entry needs its issued registration number before upgrading.")
                details.update(upgrade_cash_paise=difference, upgrade_receipt_reference=payload.upgrade_receipt_reference, upgraded_at=datetime.now(timezone.utc).isoformat())
            elif payload.upgrade_cash_received or payload.upgrade_receipt_reference:
                raise HTTPException(409, "Upgrade cash can only be recorded with a 3K to 7K category change.")
            if current["payment_method"] != "cash" and not payload.email:
                raise HTTPException(422, "Online registrations require an email address.")
            if "email" in details:
                details["email"] = details["email"] or ""
            changed = [field for field, value in details.items() if current[field] != value]
            if current["policy_version"] != POLICY_VERSION or any(field in changed for field in ACKNOWLEDGEMENTS):
                details.update(policy_version=POLICY_VERSION, policy_accepted_at=datetime.now(timezone.utc).isoformat())
                changed.extend(["policy_version", "policy_accepted_at"])
            if changed:
                connection.execute(update(entries).where(entries.c.id == str(identifier)).values(**details, revision=current["revision"] + 1))
                connection.execute(update(jobs).where(jobs.c.registration_id == str(identifier)).values(pdf=None, email_html=None))
                connection.execute(insert(audit).values(action="category_upgraded_cash" if upgrading else "participant_updated", record_id=str(identifier), credential=session["credential"], fields=json.dumps(changed), created_at=datetime.now(timezone.utc).isoformat()))
        return {"id": str(identifier), "revision": current["revision"] + bool(changed)}

    event_records = select(
        entries.c.id, entries.c.name, entries.c.tshirt_name, entries.c.phone,
        entries.c.category, entries.c.shirt_size, entries.c.revision.label("registration_revision"),
        numbers.c.code.label("registration_number"),
        event_day.c.tshirt_given_at, event_day.c.goodies_given_at, event_day.c.attended_at,
        func.coalesce(event_day.c.revision, 0).label("revision"),
    ).join(numbers, numbers.c.registration_id == entries.c.id).outerjoin(
        event_day, event_day.c.registration_id == entries.c.id,
    ).where(
        numbers.c.code.is_not(None), numbers.c.code != "",
        or_((entries.c.payment_method == "cash") & (entries.c.status == "PAID_CASH"),
            (entries.c.payment_method == "razorpay") & (entries.c.payment_mode == "live") & (entries.c.status == "CONFIRMED")),
    ).subquery()

    def event_participant(row):
        return {**row, **{field: bool(row[f"{field}_at"]) for field in ("tshirt_given", "goodies_given", "attended")}}

    @application.get("/api/organiser/event-day")
    def event_day_lookup(
        number: str | None = Query(None, pattern=r"^[0-9]{4}$"),
        phone: str | None = Query(None, pattern=r"^(?:\+91)?[6-9][0-9]{9}$"),
        category: Literal["all", "3k", "7k"] = "all",
        tshirt: Literal["all", "given", "pending"] = "all",
        goodies: Literal["all", "given", "pending"] = "all",
        attendance: Literal["all", "present", "pending"] = "all",
        page: int = Query(1, ge=1, le=10000), page_size: int = Query(25, ge=1, le=100),
        session=Depends(require_organiser),
    ):
        statement = select(event_records)
        if category != "all":
            statement = statement.where(event_records.c.category == category)
        category_records = statement.subquery()
        with engine.connect() as connection:
            totals = connection.execute(select(
                func.count().label("participants"),
                *(func.count(category_records.c[f"{field}_at"]).label(field) for field in ("tshirt_given", "goodies_given", "attended")),
            ).select_from(category_records)).mappings().one()
            for field, value in (("tshirt_given", tshirt), ("goodies_given", goodies), ("attended", attendance)):
                if value != "all":
                    column = event_records.c[f"{field}_at"]
                    statement = statement.where(column.is_(None) if value == "pending" else column.is_not(None))
            if number is not None:
                statement = statement.where(func.replace(event_records.c.registration_number, " ", "") == f"AK26{number}")
            if phone is not None:
                mobile = phone[-10:]
                statement = statement.where(event_records.c.phone.in_([mobile, f"+91{mobile}"]))
            total = connection.scalar(select(func.count()).select_from(statement.subquery()))
            rows = connection.execute(statement.order_by(event_records.c.registration_number, event_records.c.id).offset((page - 1) * page_size).limit(page_size)).mappings().all()
        pending = {field: totals["participants"] - totals[field] for field in ("tshirt_given", "goodies_given", "attended")}
        return {"items": [event_participant(row) for row in rows], "totals": dict(totals), "pending": pending, "total": total, "page": page, "page_size": page_size}

    @application.patch("/api/organiser/event-day/{identifier}")
    def update_event_day(identifier: UUID, payload: EventDayUpdate, request: Request, session=Depends(require_organiser)):
        organiser_csrf(request, session)
        with engine.begin() as connection:
            serialize_writes(connection)
            current = connection.execute(select(event_records).where(event_records.c.id == str(identifier))).mappings().first()
            if not current:
                raise HTTPException(404, "Confirmed participant with an issued number not found.")
            if current["revision"] != payload.revision or current["registration_revision"] != payload.registration_revision:
                raise HTTPException(409, "This participant changed. Search again before saving.")
            now = datetime.now(timezone.utc).isoformat()
            changes = {}
            for field in ("tshirt_given", "goodies_given", "attended"):
                column = f"{field}_at"
                if bool(current[column]) != getattr(payload, field):
                    changes[column] = now if getattr(payload, field) else None
            if changes:
                values = {**changes, "revision": current["revision"] + 1}
                if current["revision"]:
                    connection.execute(update(event_day).where(event_day.c.registration_id == str(identifier)).values(**values))
                else:
                    connection.execute(insert(event_day).values(registration_id=str(identifier), **values))
                connection.execute(insert(audit).values(
                    action="event_day_updated", record_id=str(identifier), credential=session["credential"],
                    fields=json.dumps({field: {"before": current[field], "after": value} for field, value in changes.items()}), created_at=now,
                ))
            saved = connection.execute(select(event_records).where(event_records.c.id == str(identifier))).mappings().one()
        return event_participant(saved)

    refund_totals = select(refunds.c.payment_id, refunds.c.payment_mode, func.sum(refunds.c.amount).label("refunded_paise")).group_by(refunds.c.payment_id, refunds.c.payment_mode).subquery()
    combined = union_all(
        select(
            entries.c.id, entries.c.payment_method.label("source"), entries.c.name, entries.c.email, entries.c.phone,
            entries.c.payment_mode,
            entries.c.category, entries.c.shirt_size, entries.c.amount_paise, entries.c.currency, entries.c.status,
            case((entries.c.bib_number.is_not(None) & (entries.c.payment_mode == "live"), select(numbers.c.code).where(numbers.c.registration_id == entries.c.id).scalar_subquery()), (entries.c.bib_number.is_not(None), literal("TEST-") + padded_number(entries.c.bib_number, 6)), else_=None).label("bib"),
            entries.c.created_at, entries.c.order_id, entries.c.payment_id,
            func.coalesce(refund_totals.c.refunded_paise, 0).label("refunded_paise"),
            case((entries.c.payment_method == "cash", "not_applicable"), else_=func.coalesce(jobs.c.email_state, "pending")).label("email_status"),
            jobs.c.pdf.is_not(None).label("pdf_ready"),
            entries.c.area_name, entries.c.post, entries.c.taluk, entries.c.district, entries.c.pincode,
            entries.c.group_name, entries.c.receipt_reference, entries.c.cash_batch_id, entries.c.revision,
            entries.c.tshirt_name, entries.c.date_of_birth, entries.c.prize_division, entries.c.policy_version, entries.c.policy_accepted_at,
            entries.c.is_differently_abled,
            entries.c.upgrade_cash_paise, entries.c.upgrade_receipt_reference, entries.c.upgraded_at,
            *(entries.c[field] for field in ACKNOWLEDGEMENTS),
        ).outerjoin(jobs, jobs.c.registration_id == entries.c.id).outerjoin(refund_totals, (refund_totals.c.payment_id == entries.c.payment_id) & (refund_totals.c.payment_mode == entries.c.payment_mode)),
        select(
            demo_entries.c.id, literal("simulator").label("source"), demo_entries.c.name, literal("").label("email"), demo_entries.c.phone,
            literal("simulator").label("payment_mode"),
            demo_entries.c.category, demo_entries.c.shirt_size, demo_payments.c.amount_paise, demo_payments.c.currency, func.upper(demo_payments.c.status).label("status"),
            case((demo_payments.c.status == "success", literal("DEMO-") + padded_number(demo_payments.c.id, 6)), else_=None).label("bib"),
            demo_entries.c.created_at, literal(None).label("order_id"), literal(None).label("payment_id"),
            literal(0).label("refunded_paise"), literal("not_applicable").label("email_status"), literal(False).label("pdf_ready"),
            literal("").label("area_name"), literal("").label("post"), literal("").label("taluk"), literal("").label("district"), literal("").label("pincode"),
            literal("").label("group_name"), literal("").label("receipt_reference"), literal(None).label("cash_batch_id"), literal(0).label("revision"),
            *(literal("").label(field) for field in ("tshirt_name", "date_of_birth", "prize_division", "policy_version", "policy_accepted_at")),
            literal(None, type_=entries.c.is_differently_abled.type).label("is_differently_abled"),
            literal(0).label("upgrade_cash_paise"), literal("").label("upgrade_receipt_reference"), literal("").label("upgraded_at"),
            *(literal(False).label(field) for field in ACKNOWLEDGEMENTS),
        ).join(demo_payments, demo_payments.c.registration_id == demo_entries.c.id),
    ).subquery()
    records = select(
        combined, numbers.c.code.label("registration_number"),
        postal_states.c.state.label("state"),
        numbers.c.id.is_not(None).label("has_issued_number"),
        select(bibs.c.id).where(bibs.c.registration_id == combined.c.id).exists().label("has_bib_history"),
        select(jobs.c.registration_id).where(jobs.c.registration_id == combined.c.id).exists().label("has_confirmation"),
    ).outerjoin(numbers, numbers.c.registration_id == combined.c.id).outerjoin(postal_states, postal_states.c.pincode == combined.c.pincode).subquery()

    def deletion_blocked_reason(row):
        if row["source"] == "cash" or row["status"] not in {"PENDING", "FAILED", "CANCELLED"}:
            return "Paid, refunded or processing registrations cannot be deleted."
        if row["has_issued_number"] or row["has_bib_history"] or row["bib"]:
            return "An issued registration number or BIB protects this entry."
        if row["payment_id"] or row["refunded_paise"] or row["upgrade_cash_paise"] or row["receipt_reference"] or row["cash_batch_id"] or row["has_confirmation"]:
            return "Payment or confirmation history protects this entry."
        return ""

    @application.post("/api/admin/registrations/delete")
    def delete_registrations(payload: RegistrationDeletionBatch, request: Request, session=Depends(require_admin)):
        csrf_check(request, session)
        identifiers = {(entry.source, str(entry.id)) for entry in payload.entries}
        if len(identifiers) != len(payload.entries):
            raise HTTPException(422, "Select each registration only once.")
        with engine.begin() as connection:
            serialize_writes(connection)
            selected = []
            for entry in payload.entries:
                current = connection.execute(select(records).where(records.c.id == str(entry.id), records.c.source == entry.source)).mappings().first()
                if not current or current["revision"] != entry.revision or current["status"] != entry.status:
                    raise HTTPException(409, "A selected registration changed or no longer exists. Nothing was deleted. Refresh and select again.")
                reason = deletion_blocked_reason(current)
                if reason:
                    raise HTTPException(409, f"Nothing was deleted. {reason}")
                selected.append(current)
            now = datetime.now(timezone.utc).isoformat()
            for current in selected:
                if current["source"] == "simulator":
                    connection.execute(delete(demo_payments).where(demo_payments.c.registration_id == current["id"]))
                    connection.execute(delete(demo_entries).where(demo_entries.c.id == current["id"]))
                else:
                    connection.execute(delete(entries).where(entries.c.id == current["id"]))
                connection.execute(insert(audit).values(
                    action="registration_deleted", record_id=current["id"], credential=session["credential"],
                    fields=json.dumps({field: current[field] for field in ("source", "status", "revision", "payment_mode", "order_id")}), created_at=now,
                ))
        return {"deleted": len(selected)}

    def filtered_records(
        query: str = Query("", max_length=120),
        source: Literal["all", "razorpay", "cash", "simulator"] = "all",
        category: Literal["all", "3k", "7k"] = "all",
        status: Literal["all", "PAID_CASH", "CREATING_ORDER", "PENDING", "CONFIRMED", "FAILED", "REFUNDED", "PARTIALLY_REFUNDED", "SUCCESS", "CANCELLED"] = "all",
        shirt_size: str = Query("", max_length=8),
        differently_abled: Literal["all", "yes", "not_selected", "not_recorded"] = "all",
        district: str = Query("", max_length=120),
        state: str = Query("", max_length=120),
    ):
        statement = select(records)
        if source != "all":
            statement = statement.where(records.c.source == source)
        if category != "all":
            statement = statement.where(records.c.category == category)
        if status != "all":
            statement = statement.where(records.c.status == status)
        if shirt_size:
            statement = statement.where(records.c.shirt_size == shirt_size)
        if differently_abled != "all":
            statement = statement.where(records.c.is_differently_abled.is_({"yes": True, "not_selected": False, "not_recorded": None}[differently_abled]))
        for field, value in (("district", district), ("state", state)):
            if value:
                key = func.lower(func.trim(func.coalesce(records.c[field], "")))
                statement = statement.where(key == ("" if value == "__unknown__" else value.strip().lower()))
        if query.strip():
            statement = statement.where(or_(*(records.c[field].contains(query.strip(), autoescape=True) for field in ("id", "name", "tshirt_name", "email", "phone", "order_id", "payment_id", "bib", "registration_number", "group_name", "receipt_reference", "area_name", "post", "taluk", "district", "pincode"))))
        return statement

    def award_details(row):
        reason = deletion_blocked_reason(row)
        result = {**row, "race_day_age": None, "competitive_prize_eligible": None, "total_paid_paise": row["amount_paise"] + row["upgrade_cash_paise"], "can_delete": not reason, "deletion_blocked_reason": reason}
        result["tshirt_printing_notice"] = tshirt_printing_notice(config, row)
        if row["date_of_birth"]:
            age = race_day_age(row["date_of_birth"], config)
            category = next(item for item in config["categories"] if item["id"] == row["category"])
            result.update(race_day_age=age, competitive_prize_eligible=category["min_age"] <= age < category.get("prize_max_age_exclusive", float("inf")))
        return result

    def location_counts(connection, statement, field):
        matching = statement.subquery()
        label = func.trim(func.coalesce(matching.c[field], ""))
        key = func.lower(label)
        groups = connection.execute(select(key.label("value"), func.min(label).label("label"), func.count().label("count")).group_by(key).order_by(func.count().desc(), key)).mappings().all()
        return [{"value": row["value"] or "__unknown__", "label": row["label"] or "Unknown", "count": row["count"]} for row in groups]

    @application.get("/api/admin/registrations")
    def registrations_list(request: Request, session=Depends(require_admin), statement=Depends(filtered_records), page: int = Query(1, ge=1, le=10000), page_size: int = Query(25, ge=1, le=100)):
        with engine.connect() as connection:
            total = connection.scalar(select(func.count()).select_from(statement.subquery()))
            matching = statement.subquery()
            opted_in_paid = connection.scalar(select(func.count()).select_from(matching).where(
                matching.c.is_differently_abled.is_(True),
                or_((matching.c.source == "cash") & (matching.c.status == "PAID_CASH"),
                    (matching.c.source == "razorpay") & (matching.c.payment_mode == "live") & (matching.c.status == "CONFIRMED")),
            ))
            rows = connection.execute(statement.order_by(records.c.created_at.desc(), records.c.id, records.c.source).offset((page - 1) * page_size).limit(page_size)).mappings().all()
            locations = {f"{field}s": location_counts(connection, statement, field) for field in ("district", "state")}
            location_options = {f"{field}s": location_counts(connection, select(records), field) for field in ("district", "state")}
        return {"items": [award_details(row) for row in rows], "total": total, "page": page, "page_size": page_size, "differently_abled_paid_count": opted_in_paid, "locations": locations, "location_options": location_options}

    @application.post("/api/admin/export")
    def excel_export(request: Request, session=Depends(require_admin), statement=Depends(filtered_records), export_type: Literal["registrations", "tshirts", "contacts"] = "registrations"):
        csrf_check(request, session)
        vendor = export_type == "tshirts"
        contacts = export_type == "contacts"
        if vendor or contacts:
            statement = statement.where(
                or_((records.c.source == "cash") & (records.c.status == "PAID_CASH"),
                    (records.c.source == "razorpay") & (records.c.payment_mode == "live") & (records.c.status == "CONFIRMED")),
            )
        if vendor:
            statement = statement.where(
                records.c.registration_number.is_not(None), records.c.registration_number != "",
            ).with_only_columns(records.c.tshirt_name, records.c.shirt_size, records.c.registration_number).order_by(records.c.registration_number, records.c.id)
        elif contacts:
            statement = statement.with_only_columns(records.c.name, records.c.phone).order_by(records.c.name, records.c.id, records.c.source)
        else:
            statement = statement.order_by(records.c.created_at.desc(), records.c.id, records.c.source)
        with engine.connect() as connection:
            rows = connection.execute(statement.limit(10001)).mappings().all()
        if len(rows) > 10000:
            raise HTTPException(413, "Too many registrations. Narrow the filters before exporting.")
        columns = [("name", "Participant name"), ("phone", "Contact number")] if contacts else [("tshirt_name", "T-shirt printing name"), ("shirt_size", "T-shirt size"), ("registration_number", "Registration number")] if vendor else [
            ("id", "Registration ID"), ("source", "Source"), ("name", "Runner name"),
            ("email", "Email"), ("phone", "WhatsApp number"), ("category", "Category"), ("shirt_size", "T-shirt size"),
            ("amount_paise", "Amount (INR)"), ("currency", "Currency"), ("status", "Payment status"),
            ("bib", "Bib"), ("created_at", "Registered at (UTC)"), ("order_id", "Razorpay order"),
            ("payment_id", "Razorpay payment"), ("refunded_paise", "Refunded (INR)"),
            ("email_status", "Confirmation email"), ("pdf_ready", "PDF generated"),
            ("registration_number", "Registration number"), ("area_name", "Area name"), ("post", "Post"),
            ("taluk", "Taluk"), ("district", "District"), ("state", "State / UT (PIN reference)"), ("pincode", "PIN code"),
            ("group_name", "School / group"), ("receipt_reference", "Cash receipt reference"),
            ("tshirt_name", "T-shirt printing name"), ("date_of_birth", "Date of birth"), ("prize_division", "Prize division"),
            ("race_day_age", "Age on race day"), ("competitive_prize_eligible", "Competitive prize age eligibility"),
            ("is_differently_abled", "Differently abled (self-declared)"),
            ("policy_version", "Rules version"), ("policy_accepted_at", "Acknowledged at (UTC)"),
            ("rules_acknowledged", "Rules acknowledged"), ("no_refund_acknowledged", "No refund policy acknowledged"),
            ("instagram_confirmed", "Instagram follow self-confirmed"), ("whatsapp_confirmed", "Active WhatsApp self-confirmed"), ("guardian_consent", "Guardian consent"),
            ("upgrade_cash_paise", "Upgrade cash (INR)"), ("total_paid_paise", "Total including upgrade (INR)"),
            ("upgrade_receipt_reference", "Upgrade cash receipt"), ("upgraded_at", "Upgraded at (UTC)"),
        ]
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("Paid contacts" if contacts else "T-shirt printing" if vendor else "Registrations")
        sheet.freeze_panes = "A2"
        if vendor:
            for column, width in (("A", 40), ("B", 16), ("C", 24)):
                sheet.column_dimensions[column].width = width
        elif contacts:
            for column, width in (("A", 40), ("B", 24)):
                sheet.column_dimensions[column].width = width
        heading = []
        for _, label in columns:
            cell = WriteOnlyCell(sheet, value=label)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="133C33")
            heading.append(cell)
        sheet.append(heading)
        for row in rows:
            if not (vendor or contacts):
                row = award_details(row)
            cells = []
            for key, _ in columns:
                value = row[key]
                if key in {"amount_paise", "refunded_paise", "upgrade_cash_paise", "total_paid_paise"}:
                    cell = WriteOnlyCell(sheet, value=value / 100)
                    cell.number_format = "#,##0.00"
                elif key == "pdf_ready":
                    cell = WriteOnlyCell(sheet, value=bool(value))
                elif key == "is_differently_abled":
                    cell = WriteOnlyCell(sheet, value="Yes" if value is True else "Not selected" if value is False else "Not recorded")
                else:
                    cell = WriteOnlyCell(sheet, value=ILLEGAL_CHARACTERS_RE.sub("", str(value if value is not None else "")))
                    cell.data_type = "s"
                cells.append(cell)
            sheet.append(cells)
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(rows) + 1}"
        buffer = BytesIO()
        workbook.save(buffer)
        logger.info("admin action=export kind=%s rows=%d", export_type, len(rows))
        filename = "paid-contacts.xlsx" if contacts else "tshirt-printing.xlsx" if vendor else "registrations.xlsx"
        return Response(buffer.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    templates = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=select_autoescape(["html"]))

    @application.get("/admin", response_class=HTMLResponse)
    def admin_page():
        return templates.get_template("admin.html").render(event=config["event"], organiser=config["organiser"], sizes=config["registration"]["tshirt_sizes"], categories=config["categories"], policy_version=POLICY_VERSION)

    @application.get("/organiser", response_class=HTMLResponse)
    def organiser_page():
        return templates.get_template("organiser.html").render(event=config["event"], organiser=config["organiser"])