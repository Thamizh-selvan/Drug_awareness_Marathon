import argparse
import csv
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from secrets import token_urlsafe
import subprocess
import sys
import sqlite3
from uuid import uuid4

from dotenv import dotenv_values, set_key
from sqlalchemy.engine import URL
from sqlalchemy import Integer, func, insert, inspect, select, text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PROFILE = ROOT / ".env.postgres"
REPORT = ROOT / "artifacts" / "postgres-migration.json"


def connection_url():
    settings = dotenv_values(PROFILE)
    required = ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_PORT")
    if not all(settings.get(key) for key in required):
        raise ValueError("Local PostgreSQL configuration is incomplete. Run init first.")
    return URL.create("postgresql+psycopg", username=settings["POSTGRES_USER"], password=settings["POSTGRES_PASSWORD"], host="127.0.0.1", port=int(settings["POSTGRES_PORT"]), database=settings["POSTGRES_DB"])


def restrict_file(path):
    if os.name == "nt":
        identity = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, check=True)
        identifier = next(csv.reader(identity.stdout.splitlines()))[1]
        subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"*{identifier}:(F)"], capture_output=True, check=True)
    else:
        path.chmod(0o600)


def initialize(port):
    if PROFILE.exists():
        connection_url()
        print("Existing local PostgreSQL configuration preserved.")
        return
    descriptor = os.open(PROFILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    for key, value in {"POSTGRES_DB": "attur_run_for_hope", "POSTGRES_USER": "attur", "POSTGRES_PASSWORD": token_urlsafe(32), "POSTGRES_PORT": str(port)}.items():
        set_key(PROFILE, key, value)
    restrict_file(PROFILE)
    print("Local PostgreSQL configuration generated privately. Application storage has not changed.")


def application_tables():
    from demo.app import metadata
    from demo.admin import admin_metadata
    from demo.razorpay_payments import payment_metadata
    return [table for collection in (metadata, payment_metadata, admin_metadata) for table in collection.sorted_tables]


def rows_for(connection, table):
    rows = [dict(row) for row in connection.execute(select(table)).mappings()]
    return sorted(rows, key=lambda row: tuple(row[column.name] for column in table.primary_key.columns))


def verify_copy(source_path, target_url):
    from demo.database import database_engine
    source = database_engine(source_path)
    target = database_engine(database_url=target_url)
    counts = {}
    try:
        with source.connect() as original, target.connect() as copied:
            for table in application_tables():
                expected = rows_for(original, table)
                if expected != rows_for(copied, table):
                    raise ValueError(f"Data comparison failed for {table.name}; application configuration was not changed.")
                counts[table.name] = len(expected)
        return counts
    finally:
        source.dispose()
        target.dispose()


def copy_database(source_path, target_url, backup_directory):
    from demo.database import database_engine, serialize_writes
    if not source_path.is_file():
        raise ValueError("Source SQLite database was not found.")
    backup_directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    snapshot = backup_directory / f"sqlite-before-postgres-{stamp}-{uuid4().hex[:8]}.sqlite3"
    with closing(sqlite3.connect(source_path.resolve().as_uri() + "?mode=ro", uri=True)) as original, closing(sqlite3.connect(snapshot)) as backup:
        original.backup(backup)
    restrict_file(snapshot)
    source = database_engine(snapshot)
    target = database_engine(database_url=target_url)
    tables = application_tables()
    try:
        with source.connect() as original, target.begin() as copied:
            serialize_writes(copied)
            source_schema = inspect(original)
            for table in tables:
                if not source_schema.has_table(table.name) or not set(table.c.keys()).issubset({column["name"] for column in source_schema.get_columns(table.name)}):
                    raise ValueError("Start the latest app on SQLite once before migrating this older schema.")
                table.create(copied, checkfirst=True)
            if any(copied.scalar(select(func.count()).select_from(table)) for table in tables):
                raise ValueError("PostgreSQL is not empty. Refusing to overwrite existing data.")
            sequence_values = dict(original.exec_driver_sql("SELECT name, seq FROM sqlite_sequence").all()) if source_schema.has_table("sqlite_sequence") else {}
            for table in tables:
                rows = rows_for(original, table)
                for offset in range(0, len(rows), 200):
                    copied.execute(insert(table), rows[offset:offset + 200])
                if rows_for(copied, table) != rows:
                    raise ValueError(f"Copy verification failed for {table.name}; transaction rolled back.")
                for column in table.primary_key.columns:
                    if isinstance(column.type, Integer):
                        maximum = max([row[column.name] for row in rows] + [sequence_values.get(table.name, 0)])
                        copied.execute(text("SELECT setval(pg_get_serial_sequence(:table_name, :column_name), :value, :called)"), {"table_name": table.name, "column_name": column.name, "value": max(1, maximum), "called": maximum > 0})
        counts = verify_copy(snapshot, target_url)
        return {"snapshot": str(snapshot), "source": str(source_path.resolve()), "tables": counts}
    finally:
        source.dispose()
        target.dispose()


def activate():
    if not REPORT.is_file():
        raise ValueError("Run and verify the migration before switching the application.")
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    url = connection_url()
    verify_copy(Path(report["snapshot"]), url)
    verify_copy(Path(report["source"]), url)
    settings = dotenv_values(ROOT / ".env")
    rendered = url.render_as_string(hide_password=False)
    if settings.get("DATABASE_URL") and settings["DATABASE_URL"] != rendered:
        raise ValueError("A different DATABASE_URL is configured. Review it before changing storage.")
    set_key(ROOT / ".env", "DATABASE_URL", rendered)
    print("Application DATABASE_URL now points to local PostgreSQL. Restart the app. SQLite and its snapshot are preserved.")


def backup_postgres():
    url = connection_url()
    directory = ROOT / "artifacts" / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"postgres-{stamp}-{uuid4().hex[:8]}.dump"
    remote = f"/tmp/{filename}"
    local = directory / filename
    command = ["docker", "compose", "--env-file", str(PROFILE)]
    try:
        subprocess.run(command + ["exec", "-T", "postgres", "pg_dump", "--username", url.username, "--dbname", url.database, "--format=custom", "--file", remote], cwd=ROOT, capture_output=True, check=True)
        subprocess.run(command + ["exec", "-T", "postgres", "pg_restore", "--list", remote], cwd=ROOT, capture_output=True, check=True)
        subprocess.run(command + ["cp", f"postgres:{remote}", str(local)], cwd=ROOT, capture_output=True, check=True)
        restrict_file(local)
        print(f"PostgreSQL backup saved privately: {local}")
    finally:
        subprocess.run(command + ["exec", "-T", "postgres", "rm", "-f", remote], cwd=ROOT, capture_output=True, check=False)


def main():
    parser = argparse.ArgumentParser(description="Manage the project's local PostgreSQL database without displaying secrets.")
    parser.add_argument("action", choices=["init", "migrate", "verify", "activate", "backup"])
    parser.add_argument("--port", type=int, default=55432)
    parser.add_argument("--app-stopped", action="store_true", help="Confirm the local app is stopped before migrating or activating storage.")
    arguments = parser.parse_args()
    if not 1024 <= arguments.port <= 65535:
        raise SystemExit("Use a port between 1024 and 65535.")
    if arguments.action == "init":
        initialize(arguments.port)
    elif arguments.action == "backup":
        backup_postgres()
    elif arguments.action in {"migrate", "activate"} and not arguments.app_stopped:
        raise ValueError("Stop the local app first, then pass --app-stopped.")
    elif arguments.action == "migrate":
        report = copy_database(ROOT / "demo.sqlite3", connection_url(), ROOT / "artifacts" / "backups")
        REPORT.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps({"migration": "verified", "tables": report["tables"], "snapshot": report["snapshot"]}))
    elif arguments.action == "verify":
        report = json.loads(REPORT.read_text(encoding="utf-8"))
        counts = verify_copy(Path(report["snapshot"]), connection_url())
        print(json.dumps({"comparison": "exact match", "tables": counts}))
    else:
        activate()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("PostgreSQL setup could not complete. Check container health, source/schema readiness and whether the target already contains data. No credentials were displayed.", file=sys.stderr)
        raise SystemExit(1) from None