import argparse
import csv
import json
import os
from pathlib import Path
from secrets import token_urlsafe
import subprocess

from argon2 import PasswordHasher
from dotenv import dotenv_values, set_key


def main():
    parser = argparse.ArgumentParser(description="Generate a private administrator password and configure its Argon2id hash.")
    parser.add_argument("--rotate", action="store_true", help="Explicitly replace an existing administrator password.")
    parser.add_argument("--hosted", action="store_true", help="Create a separate private Render import file and hosted administrator password.")
    arguments = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    environment = root / (".env.hosted-admin" if arguments.hosted else ".env")
    credentials = root / (".env.hosted-admin-credentials.json" if arguments.hosted else ".env.admin-credentials.json")
    settings = dotenv_values(environment)
    if not arguments.rotate and (settings.get("ADMIN_PASSWORD_HASH") or credentials.exists()):
        raise SystemExit("Admin credentials already exist. Use --rotate only when intentionally resetting access.")
    password = token_urlsafe(32)
    password_hash = PasswordHasher().hash(password)
    temporary = root / (".env.admin-" + token_urlsafe(12) + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        if os.name == "nt":
            identity = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, check=True)
            identifier = next(csv.reader(identity.stdout.splitlines()))[1]
            subprocess.run(["icacls", str(temporary), "/inheritance:r", "/grant:r", f"*{identifier}:(F)"], capture_output=True, check=True)
        json.dump({"password": password}, output)
    set_key(environment, "ADMIN_PASSWORD_HASH", password_hash)
    if arguments.hosted:
        if os.name == "nt":
            subprocess.run(["icacls", str(environment), "/inheritance:r", "/grant:r", f"*{identifier}:(F)"], capture_output=True, check=True)
        else:
            environment.chmod(0o600)
    temporary.replace(credentials)
    print(f"Administrator password generated. Open {credentials.name} privately; do not share its contents.")
    print(f"Only the Argon2id hash was added to {environment.name}.")
    if arguments.hosted:
        print("Import this hash-only environment file privately into Render, then deploy. Local credentials are unchanged.")
    else:
        print("Restart the server to apply it and invalidate old sessions.")


if __name__ == "__main__":
    main()