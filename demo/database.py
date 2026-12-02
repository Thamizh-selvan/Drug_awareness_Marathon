import os
from pathlib import Path

from sqlalchemy import String, case, cast, create_engine, func, literal, text
from sqlalchemy.engine import URL, make_url

ROOT = Path(__file__).resolve().parents[1]


def database_engine(database_path=None, database_url=None):
    configured = database_url or (os.getenv("DATABASE_URL", "") if database_path is None else "")
    if configured:
        try:
            url = make_url(configured)
            if url.drivername in {"postgres", "postgresql"}:
                url = url.set(drivername="postgresql+psycopg")
            if url.drivername != "postgresql+psycopg":
                raise ValueError()
        except Exception:
            raise ValueError("DATABASE_URL must be a PostgreSQL connection URL.") from None
        return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 10}, hide_parameters=True)
    return create_engine(URL.create("sqlite", database=str(database_path or ROOT / "demo.sqlite3")), connect_args={"check_same_thread": False, "timeout": 10})


def serialize_writes(connection):
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    else:
        connection.execute(text("SELECT pg_advisory_xact_lock(260001)"))


def padded_number(column, width):
    value = cast(column, String)
    padded = literal("0" * width) + value
    return case((func.length(value) < width, func.substr(padded, func.length(padded) - width + 1, width)), else_=value)