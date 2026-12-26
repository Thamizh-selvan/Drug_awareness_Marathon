from contextlib import asynccontextmanager
from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import re
from secrets import token_urlsafe
from typing import Literal
from uuid import UUID, uuid4

import yaml
from fastapi import FastAPI, HTTPException, Request, Response
from dotenv import load_dotenv
from demo.razorpay_payments import ACKNOWLEDGEMENTS, install_payments, payment_metadata, registration_availability
from demo.admin import admin_metadata, install_admin, seed_postal_states
from demo.database import database_engine, serialize_writes
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from fastapi.responses import HTMLResponse
from backend.app.config.models import EventConfig
from pydantic import BaseModel, ConfigDict, Field
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import Column, ForeignKey, Integer, MetaData, String, Table, UniqueConstraint
from sqlalchemy import delete, func, insert, inspect, select, update
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parents[1]
COOKIE = "track_demo_session"
metadata = MetaData()
registrations = Table(
    "demo_registrations", metadata,
    Column("id", String, primary_key=True),
    Column("owner_hash", String, nullable=False),
    Column("request_key", String, nullable=False),
    Column("name", String, nullable=False),
    Column("phone", String, nullable=False, server_default=""),
    Column("category", String, nullable=False),
    Column("category_label", String, nullable=False),
    Column("shirt_size", String, nullable=False),
    Column("created_at", String, nullable=False),
    UniqueConstraint("owner_hash", "request_key"),
)
payments = Table(
    "demo_payments", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("registration_id", ForeignKey("demo_registrations.id"), unique=True, nullable=False),
    Column("amount_paise", Integer, nullable=False),
    Column("currency", String, nullable=False),
    Column("status", String, nullable=False),
    Column("updated_at", String, nullable=False),
)


class DemoRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=120)
    category: str = Field(min_length=1, max_length=30)
    shirt_size: str
    phone: str = Field(pattern=r"^\+91[6-9][0-9]{9}$")
    request_key: UUID
    demo_only: Literal[True]


class DemoPayment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["success", "failed", "cancelled"]


def create_app(database_path: Path | None = None, *, database_url: str | None = None) -> FastAPI:
    load_dotenv(ROOT / ".env", override=False)
    render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip().lower()
    if render_host and not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.onrender\.com", render_host):
        raise ValueError("RENDER_EXTERNAL_HOSTNAME must be the assigned onrender.com hostname.")
    public_origin = f"https://{render_host}" if render_host else None
    engine = database_engine(database_path, database_url)
    with (ROOT / "backend/app/config/event.yaml").open(encoding="utf-8") as config_file:
        settings = EventConfig.model_validate(yaml.safe_load(config_file))
    settings.check_assets(ROOT / "frontend/public")
    config = settings.model_dump(mode="json")
    templates = Environment(loader=FileSystemLoader(ROOT / "docs"), autoescape=select_autoescape(["html"]))
    categories = {category["id"]: category for category in config["categories"]}

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        with engine.begin() as connection:
            if engine.dialect.name == "sqlite":
                connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        with engine.begin() as connection:
            serialize_writes(connection)
            metadata.create_all(connection)
            payment_metadata.create_all(connection)
            admin_metadata.create_all(connection)
            seed_postal_states(connection)
            for table_name in ("demo_registrations", "test_registrations"):
                if "phone" not in {column["name"] for column in inspect(connection).get_columns(table_name)}:
                    connection.exec_driver_sql(f"ALTER TABLE {table_name} ADD COLUMN phone VARCHAR NOT NULL DEFAULT ''")
            existing_columns = {column["name"] for column in inspect(connection).get_columns("test_registrations")}
            if "is_differently_abled" not in existing_columns:
                connection.exec_driver_sql("ALTER TABLE test_registrations ADD COLUMN is_differently_abled BOOLEAN")
            for column_name in ("area_name", "post", "taluk", "district", "pincode", "group_name", "receipt_reference", "tshirt_name", "date_of_birth", "prize_division", "policy_version", "policy_accepted_at"):
                if column_name not in existing_columns:
                    connection.exec_driver_sql(f"ALTER TABLE test_registrations ADD COLUMN {column_name} VARCHAR NOT NULL DEFAULT ''")
            for column_name in ACKNOWLEDGEMENTS:
                if column_name not in existing_columns:
                    connection.exec_driver_sql(f"ALTER TABLE test_registrations ADD COLUMN {column_name} BOOLEAN NOT NULL DEFAULT FALSE")
            for column_name, definition in (("payment_method", "VARCHAR NOT NULL DEFAULT 'razorpay'"), ("cash_batch_id", "VARCHAR"), ("revision", "INTEGER NOT NULL DEFAULT 1"), ("upgrade_cash_paise", "INTEGER NOT NULL DEFAULT 0"), ("upgrade_receipt_reference", "VARCHAR NOT NULL DEFAULT ''"), ("upgraded_at", "VARCHAR NOT NULL DEFAULT ''")):
                if column_name not in existing_columns:
                    connection.exec_driver_sql(f"ALTER TABLE test_registrations ADD COLUMN {column_name} {definition}")
            for table_name in ("test_registrations", "razorpay_events", "test_refunds"):
                if "payment_mode" not in {column["name"] for column in inspect(connection).get_columns(table_name)}:
                    connection.exec_driver_sql(f"ALTER TABLE {table_name} ADD COLUMN payment_mode VARCHAR NOT NULL DEFAULT 'test'")
            from demo.razorpay_payments import allocate_number, entries, numbers
            if "code" not in {column["name"] for column in inspect(connection).get_columns("participant_numbers")}:
                connection.exec_driver_sql("ALTER TABLE participant_numbers ADD COLUMN code VARCHAR")
            for existing in connection.execute(select(numbers).where(numbers.c.code.is_(None))).mappings().all():
                connection.execute(update(numbers).where(numbers.c.id == existing["id"]).values(code=f"AK26{existing['id']:04d}"))
            connection.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS participant_number_code_unique ON participant_numbers (code)")
            connection.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS participant_number_normalized_unique ON participant_numbers (replace(code, ' ', ''))")
            previous = connection.execute(select(entries.c.id).outerjoin(numbers, numbers.c.registration_id == entries.c.id).where(numbers.c.id.is_(None), entries.c.status.in_(["CONFIRMED", "PAID_CASH"])).order_by(entries.c.created_at, entries.c.id)).scalars().all()
            for identifier in previous:
                allocate_number(connection, identifier, legacy=True)
        yield
        engine.dispose()

    application = FastAPI(title="Demo checkout", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    limiter = Limiter(key_func=lambda: "shared-demo", enabled=bool(public_origin), storage_uri="memory://")
    application.state.limiter = limiter
    application.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver", *([render_host] if render_host else [])])

    @application.middleware("http")
    async def demo_request_checks(request: Request, call_next):
        response = None
        if request.method not in {"GET", "HEAD"} and request.url.path != "/api/webhooks/razorpay":
            origin = request.headers.get("origin")
            expected_origin = public_origin or str(request.base_url).rstrip("/")
            if (origin is not None or public_origin) and origin != expected_origin:
                response = JSONResponse({"detail": "Same-origin demo requests only."}, status_code=403)
            elif request.headers.get("x-demo-request") != "1":
                response = JSONResponse({"detail": "Missing demo request header."}, status_code=403)
        if response is None and application.state.payment_mode == "live" and request.url.path.startswith("/api/demo/") and request.method not in {"GET", "HEAD"}:
            response = JSONResponse({"detail": "The simulator is disabled in live mode."}, status_code=404)
        if response is None:
            response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path in {"/admin", "/organiser"} or request.url.path.startswith(("/api/admin/", "/api/organiser/")):
            response.headers["Cache-Control"] = "no-store, private"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
            response.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
            if public_origin:
                response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    def owner_hash(request: Request) -> str:
        token = request.cookies.get(COOKIE)
        if not token or len(token) > 100:
            raise HTTPException(401, "Open the demo page to begin a session.")
        return sha256(token.encode()).hexdigest()

    def order_query():
        return select(
            registrations.c.id, registrations.c.name, registrations.c.phone, registrations.c.category,
            registrations.c.category_label, registrations.c.shirt_size, registrations.c.created_at,
            payments.c.id.label("payment_number"), payments.c.amount_paise, payments.c.currency,
            payments.c.status,
        ).join(payments, payments.c.registration_id == registrations.c.id)

    def public_order(row) -> dict:
        result = dict(row)
        result["demo_only"] = True
        result["bib"] = f"DEMO-{result.pop('payment_number'):06d}" if result["status"] == "success" else None
        result.pop("payment_number", None)
        return result

    @application.get("/api/event")
    def get_event():
        return settings.public()

    @application.get("/api/demo/config")
    def get_demo_config(request: Request, response: Response):
        if not request.cookies.get(COOKIE):
            response.set_cookie(COOKIE, token_urlsafe(32), httponly=True, secure=bool(public_origin), samesite="strict", max_age=86400)
        return {"demo_only": True, "ephemeral_storage": bool(public_origin) and engine.dialect.name == "sqlite", **config["demo"], "amounts_paise": {category: details["fee_inr"] * 100 for category, details in categories.items()}}

    @application.get("/api/health")
    def health():
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
        return {"status": "ok", "mode": "live" if application.state.payment_mode == "live" else "demo", "database": engine.dialect.name}

    @application.get("/api/demo/registrations")
    def my_registrations(request: Request):
        owner = owner_hash(request)
        with engine.connect() as connection:
            rows = connection.execute(order_query().where(registrations.c.owner_hash == owner)
                                      .order_by(registrations.c.created_at.desc()).limit(10)).mappings()
            return [public_order(row) for row in rows]

    @application.post("/api/demo/registrations", status_code=201)
    @limiter.shared_limit("60/minute", scope="demo-writes")
    def create_registration(payload: DemoRegistration, request: Request):
        owner = owner_hash(request)
        if payload.category not in categories or payload.shirt_size not in config["registration"]["tshirt_sizes"]:
            raise HTTPException(422, "Choose an available category and shirt size.")
        with engine.begin() as connection:
            serialize_writes(connection)
            previous = connection.execute(order_query().where(
                registrations.c.owner_hash == owner,
                registrations.c.request_key == str(payload.request_key),
            )).mappings().first()
            if previous:
                if any(previous[key] != getattr(payload, key) for key in ("name", "phone", "category", "shirt_size")):
                    raise HTTPException(409, "This demo request was already saved with different details.")
                return public_order(previous)
            identifier = str(uuid4())
            now = datetime.now(timezone.utc).isoformat()
            connection.execute(insert(registrations).values(
                id=identifier, owner_hash=owner, request_key=str(payload.request_key), name=payload.name, phone=payload.phone,
                category=payload.category, category_label=categories[payload.category]["label"],
                shirt_size=payload.shirt_size, created_at=now,
            ))
            connection.execute(insert(payments).values(
                registration_id=identifier, amount_paise=categories[payload.category]["fee_inr"] * 100,
                currency=config["demo"]["currency"], status="pending", updated_at=now,
            ))
            return public_order(connection.execute(order_query().where(registrations.c.id == identifier)).mappings().one())

    @application.post("/api/demo/registrations/{identifier}/payment")
    @limiter.shared_limit("60/minute", scope="demo-writes")
    def simulate_payment(identifier: UUID, payload: DemoPayment, request: Request):
        owner = owner_hash(request)
        with engine.begin() as connection:
            serialize_writes(connection)
            query = order_query().where(registrations.c.id == str(identifier), registrations.c.owner_hash == owner)
            current = connection.execute(query).mappings().first()
            if not current:
                raise HTTPException(404, "Demo registration not found.")
            if current["status"] not in {"pending", payload.outcome}:
                raise HTTPException(409, "This simulation has already finished. Start a new demo to try another outcome.")
            connection.execute(update(payments).where(payments.c.registration_id == str(identifier)).values(
                status=payload.outcome, updated_at=datetime.now(timezone.utc).isoformat(),
            ))
            return public_order(connection.execute(query).mappings().one())

    @application.delete("/api/demo/registrations", status_code=204)
    @limiter.shared_limit("60/minute", scope="demo-writes")
    def clear_my_demo(request: Request):
        owner = owner_hash(request)
        with engine.begin() as connection:
            serialize_writes(connection)
            owned_ids = select(registrations.c.id).where(registrations.c.owner_hash == owner)
            connection.execute(delete(payments).where(payments.c.registration_id.in_(owned_ids)))
            connection.execute(delete(registrations).where(registrations.c.owner_hash == owner))
        return Response(status_code=204)

    @application.get("/", response_class=HTMLResponse)
    @application.get("/wireframe.html", response_class=HTMLResponse)
    @application.get("/about", response_class=HTMLResponse)
    @application.get("/contact", response_class=HTMLResponse)
    @application.get("/terms", response_class=HTMLResponse)
    @application.get("/privacy", response_class=HTMLResponse)
    @application.get("/refund", response_class=HTMLResponse)
    @application.get("/pricing", response_class=HTMLResponse)
    @application.get("/volunteer", response_class=HTMLResponse)
    def index(request: Request):
        event = config["event"]
        organiser = config["organiser"]
        origin = public_origin or str(request.base_url).rstrip("/")
        page = request.url.path.strip("/") or "home"
        if page == "wireframe.html":
            page = "home"
        headings = {"home": event["name_en"], "about": "About the association", "contact": "Contact", "terms": "Terms", "privacy": "Privacy", "refund": "Cancellation and refund", "pricing": "Pricing"}
        copy = {
            "name": event["name_en"], "nameTamil": event["name_ta"], "tagline": event["tagline_en"],
            "taglineTamil": event["tagline_ta"], "edition": event["edition"],
            "date": datetime.fromisoformat(event["date"]).strftime("%A, %d %B %Y"),
            "venue": event["venue"], "instagram": organiser["instagram_label"],
            "prize": f"INR {event['total_prize_inr']:,}",
            "categories": [{"id": category["id"], "label": category["label"], "distance": str(category["distance_km"]), "unit": "KM"} for category in config["categories"]],
        }
        structured = {
            "@context": "https://schema.org", "@type": "SportsEvent", "name": event["name_en"],
            "startDate": event["starts_at"], "url": origin + "/", "image": origin + "/brand/og-image.png",
            "location": {"@type": "Place", "name": event["venue"]},
            "organizer": {"@type": "SportsOrganization", "name": organiser["name_en"], "logo": origin + organiser["logo"], "sameAs": [organiser["instagram_url"]]},
            "description": "; ".join(f"{category.upper()}: {route['distance_m'] / 1000:.1f} km loop" for category, route in config["routes"].items()),
        }
        headings["volunteer"] = "Volunteer course information"
        return templates.get_template("wireframe.html").render(
            data=settings.public(), event=event, organiser=organiser, contacts=config["contacts"],
            copy=copy, page=page, heading=headings[page], origin=origin, structured=structured,
            start_time_label=datetime.strptime(event["start_time"], "%H:%M").strftime("%I:%M %p").lstrip("0"),
            live_payments=application.state.payment_mode == "live",
            registration_state=registration_availability(config),
        )

    @application.get("/routes/{filename}")
    def route_file(filename: str):
        if filename not in {"3k.gpx", "3k.geojson", "7k.gpx", "7k.geojson"}:
            raise HTTPException(404, "Route file not found.")
        path = ROOT / "frontend/public/routes" / filename
        if not path.is_file():
            raise HTTPException(404, "Route file not available.")
        media_type = "application/gpx+xml" if path.suffix == ".gpx" else "application/geo+json"
        return FileResponse(path, media_type=media_type, filename=filename)

    application.mount("/brand", StaticFiles(directory=ROOT / "frontend/public/brand"), name="brand")
    application.mount("/medal", StaticFiles(directory=ROOT / "frontend/public/medal"), name="medal")

    @application.get("/manifest.webmanifest")
    def manifest():
        return FileResponse(ROOT / "frontend/public/manifest.webmanifest", media_type="application/manifest+json")

    install_payments(application, engine, config, public_origin or "http://127.0.0.1:8787", owner_hash, limiter)
    install_admin(application, engine, config, public_origin, registrations, payments)

    class PublicAssets(StaticFiles):
        async def get_response(self, path, scope):
            if Path(path).suffix.lower() not in {".js", ".css", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".woff", ".woff2", ".ttf"}:
                raise HTTPException(404, "Not found.")
            return await super().get_response(path, scope)

    application.mount("/", PublicAssets(directory=ROOT / "docs"), name="public-assets")
    return application


app = create_app()