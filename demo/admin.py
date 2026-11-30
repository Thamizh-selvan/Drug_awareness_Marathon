from hashlib import sha256
from io import BytesIO
import hmac
import json
import logging
import os
from pathlib import Path
from secrets import token_urlsafe
from threading import BoundedSemaphore
import time
from typing import Literal

from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from sqlalchemy import Column, Float, Integer, MetaData, String, Table, case, delete, func, insert, literal, or_, select, union_all, update

from demo.razorpay_payments import entries, jobs, refunds

admin_metadata = MetaData()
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
PASSWORD_HASHER = PasswordHasher()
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


def install_admin(application, engine, config, public_origin, demo_entries, demo_payments):
    password_hash = os.getenv("ADMIN_PASSWORD_HASH", "")
    enabled = valid_password_hash(password_hash)
    credential = sha256(password_hash.encode()).hexdigest()
    cookie = "__Host-event_admin" if public_origin else "event_admin_local"
    verification_slot = BoundedSemaphore(1)

    def origin_check(request):
        expected = public_origin or str(request.base_url).rstrip("/")
        if request.headers.get("origin") != expected or request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "Same-origin admin requests only.")

    def authenticated(request):
        if not enabled:
            raise HTTPException(503, "Admin access is not configured.")
        token = request.cookies.get(cookie, "")
        if len(token) != 43:
            raise HTTPException(401, "Administrator sign-in required.")
        digest = sha256(token.encode()).hexdigest()
        now = time.time()
        with engine.begin() as connection:
            session = connection.execute(select(sessions).where(sessions.c.token_hash == digest)).mappings().first()
            if not session or session["credential"] != credential or now - session["last_seen"] >= IDLE_SECONDS or now - session["created_at"] >= SESSION_SECONDS:
                connection.execute(delete(sessions).where(sessions.c.token_hash == digest))
                session = None
            else:
                connection.execute(update(sessions).where(sessions.c.token_hash == digest).values(last_seen=now))
        if session is None:
            raise HTTPException(401, "Administrator sign-in required.")
        return dict(session)

    def csrf_check(request, session):
        origin_check(request)
        if not hmac.compare_digest(request.headers.get("x-admin-csrf", "").encode(), session["csrf"].encode()):
            raise HTTPException(403, "Invalid admin request token.")

    @application.post("/api/admin/login")
    async def login(request: Request, response: Response):
        if not enabled:
            raise HTTPException(503, "Admin access is not configured.")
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
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            connection.execute(delete(attempts).where(attempts.c.created_at <= now - LOGIN_WINDOW))
            local_count = connection.scalar(select(func.count()).select_from(attempts).where(attempts.c.client_hash == client_hash))
            total_count = connection.scalar(select(func.count()).select_from(attempts))
            if local_count >= 5 or total_count >= 20:
                raise HTTPException(429, "Too many sign-in attempts. Try again later.", headers={"Retry-After": str(LOGIN_WINDOW)})
            connection.execute(insert(attempts).values(client_hash=client_hash, created_at=now))
        if not verification_slot.acquire(blocking=False):
            raise HTTPException(429, "Sign-in busy. Try again shortly.", headers={"Retry-After": "2"})
        try:
            from starlette.concurrency import run_in_threadpool
            try:
                await run_in_threadpool(PASSWORD_HASHER.verify, password_hash, password)
            except (VerificationError, UnicodeError):
                raise HTTPException(401, "Invalid administrator credentials.") from None
        finally:
            verification_slot.release()
        token = token_urlsafe(32)
        csrf = token_urlsafe(32)
        with engine.begin() as connection:
            connection.execute(delete(sessions).where((sessions.c.last_seen <= now - IDLE_SECONDS) | (sessions.c.created_at <= now - SESSION_SECONDS) | (sessions.c.credential != credential)))
            connection.execute(delete(sessions).where(sessions.c.token_hash == sha256(request.cookies.get(cookie, "").encode()).hexdigest()))
            connection.execute(insert(sessions).values(token_hash=sha256(token.encode()).hexdigest(), csrf=csrf, credential=credential, created_at=now, last_seen=now))
        response.set_cookie(cookie, token, max_age=SESSION_SECONDS, httponly=True, secure=bool(public_origin), samesite="strict", path="/")
        logger.info("admin action=login_success")
        return {"csrf": csrf, "idle_seconds": IDLE_SECONDS}

    @application.get("/api/admin/session")
    def session_status(request: Request):
        session = authenticated(request)
        return {"csrf": session["csrf"], "idle_seconds": IDLE_SECONDS}

    @application.post("/api/admin/logout", status_code=204)
    def logout(request: Request):
        session = authenticated(request)
        csrf_check(request, session)
        with engine.begin() as connection:
            connection.execute(delete(sessions).where(sessions.c.token_hash == session["token_hash"]))
        response = Response(status_code=204)
        response.delete_cookie(cookie, httponly=True, secure=bool(public_origin), samesite="strict", path="/")
        logger.info("admin action=logout")
        return response

    def require_admin(request: Request):
        return authenticated(request)

    refund_totals = select(refunds.c.payment_id, func.sum(refunds.c.amount).label("refunded_paise")).group_by(refunds.c.payment_id).subquery()
    records = union_all(
        select(
            entries.c.id, literal("razorpay").label("source"), entries.c.name, entries.c.email, entries.c.phone,
            entries.c.category, entries.c.shirt_size, entries.c.amount_paise, entries.c.currency, entries.c.status,
            case((entries.c.bib_number.is_not(None), literal("TEST-") + func.printf("%06d", entries.c.bib_number)), else_=None).label("bib"),
            entries.c.created_at, entries.c.order_id, entries.c.payment_id,
            func.coalesce(refund_totals.c.refunded_paise, 0).label("refunded_paise"),
            func.coalesce(jobs.c.email_state, "pending").label("email_status"),
            jobs.c.pdf.is_not(None).label("pdf_ready"),
        ).outerjoin(jobs, jobs.c.registration_id == entries.c.id).outerjoin(refund_totals, refund_totals.c.payment_id == entries.c.payment_id),
        select(
            demo_entries.c.id, literal("simulator").label("source"), demo_entries.c.name, literal("").label("email"), demo_entries.c.phone,
            demo_entries.c.category, demo_entries.c.shirt_size, demo_payments.c.amount_paise, demo_payments.c.currency, func.upper(demo_payments.c.status).label("status"),
            case((demo_payments.c.status == "success", literal("DEMO-") + func.printf("%06d", demo_payments.c.id)), else_=None).label("bib"),
            demo_entries.c.created_at, literal(None).label("order_id"), literal(None).label("payment_id"),
            literal(0).label("refunded_paise"), literal("not_applicable").label("email_status"), literal(False).label("pdf_ready"),
        ).join(demo_payments, demo_payments.c.registration_id == demo_entries.c.id),
    ).subquery()

    def filtered_records(
        query: str = Query("", max_length=120),
        source: Literal["all", "razorpay", "simulator"] = "all",
        category: Literal["all", "3k", "7k"] = "all",
        status: Literal["all", "CREATING_ORDER", "PENDING", "CONFIRMED", "FAILED", "REFUNDED", "PARTIALLY_REFUNDED", "SUCCESS", "CANCELLED"] = "all",
        shirt_size: str = Query("", max_length=8),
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
        if query.strip():
            statement = statement.where(or_(*(records.c[field].contains(query.strip(), autoescape=True) for field in ("id", "name", "email", "phone", "order_id", "payment_id", "bib"))))
        return statement

    @application.get("/api/admin/registrations")
    def registrations_list(request: Request, session=Depends(require_admin), statement=Depends(filtered_records), page: int = Query(1, ge=1, le=10000), page_size: int = Query(25, ge=1, le=100)):
        with engine.connect() as connection:
            total = connection.scalar(select(func.count()).select_from(statement.subquery()))
            rows = connection.execute(statement.order_by(records.c.created_at.desc(), records.c.id, records.c.source).offset((page - 1) * page_size).limit(page_size)).mappings().all()
        return {"items": [dict(row) for row in rows], "total": total, "page": page, "page_size": page_size}

    @application.post("/api/admin/export")
    def excel_export(request: Request, session=Depends(require_admin), statement=Depends(filtered_records)):
        csrf_check(request, session)
        with engine.connect() as connection:
            rows = connection.execute(statement.order_by(records.c.created_at.desc(), records.c.id, records.c.source).limit(10001)).mappings().all()
        if len(rows) > 10000:
            raise HTTPException(413, "Too many registrations. Narrow the filters before exporting.")
        columns = [
            ("id", "Registration ID"), ("source", "Source (test data)"), ("name", "Runner name"),
            ("email", "Email"), ("phone", "Phone"), ("category", "Category"), ("shirt_size", "T-shirt size"),
            ("amount_paise", "Amount (INR)"), ("currency", "Currency"), ("status", "Payment status"),
            ("bib", "Bib"), ("created_at", "Registered at (UTC)"), ("order_id", "Razorpay order"),
            ("payment_id", "Razorpay payment"), ("refunded_paise", "Refunded (INR)"),
            ("email_status", "Confirmation email"), ("pdf_ready", "PDF generated"),
        ]
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("Registrations")
        sheet.freeze_panes = "A2"
        heading = []
        for _, label in columns:
            cell = WriteOnlyCell(sheet, value=label)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="133C33")
            heading.append(cell)
        sheet.append(heading)
        for row in rows:
            cells = []
            for key, _ in columns:
                value = row[key]
                if key in {"amount_paise", "refunded_paise"}:
                    cell = WriteOnlyCell(sheet, value=value / 100)
                    cell.number_format = "#,##0.00"
                elif key == "pdf_ready":
                    cell = WriteOnlyCell(sheet, value=bool(value))
                else:
                    cell = WriteOnlyCell(sheet, value=ILLEGAL_CHARACTERS_RE.sub("", str(value if value is not None else "")))
                    cell.data_type = "s"
                cells.append(cell)
            sheet.append(cells)
        sheet.auto_filter.ref = f"A1:Q{len(rows) + 1}"
        buffer = BytesIO()
        workbook.save(buffer)
        logger.info("admin action=export rows=%d", len(rows))
        return Response(buffer.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="registrations.xlsx"'})

    templates = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=select_autoescape(["html"]))

    @application.get("/admin", response_class=HTMLResponse)
    def admin_page():
        return templates.get_template("admin.html").render(event=config["event"], organiser=config["organiser"], sizes=config["registration"]["tshirt_sizes"])