import argparse
import csv
from getpass import getpass
import json
import os
from pathlib import Path
from secrets import token_urlsafe
import subprocess

from argon2 import PasswordHasher
from dotenv import dotenv_values, set_key


def configure_organiser(root, *, hosted=False, rotate=False):
    environment = root / (".env.hosted-organiser" if hosted else ".env")
    if dotenv_values(environment).get("ORGANISER_PASSWORD_HASH") and not rotate:
        raise SystemExit("Organiser access already exists. Use --rotate to replace it intentionally.")
    password = getpass("New organiser passphrase (8-256 characters): ")
    if not 8 <= len(password.strip()) <= 256 or len(password) > 256:
        raise SystemExit("Use a passphrase between 8 and 256 characters.")
    if getpass("Confirm organiser passphrase: ") != password:
        raise SystemExit("Passphrases did not match. Nothing changed.")
    environment.touch(mode=0o600, exist_ok=True)
    set_key(environment, "ORGANISER_PASSWORD_HASH", PasswordHasher().hash(password))
    if os.name == "nt":
        identity = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, check=True)
        identifier = next(csv.reader(identity.stdout.splitlines()))[1]
        subprocess.run(["icacls", str(environment), "/inheritance:r", "/grant:r", f"*{identifier}:(F)"], capture_output=True, check=True)
    else:
        environment.chmod(0o600)
    print(f"Only the organiser password hash was stored in {environment.name}. No plaintext password was saved.")
    print("Admin credentials are unchanged.")
    print("Import this hash-only file privately into Render and deploy." if hosted else "Restart the local server to apply organiser access.")


def main():
    parser = argparse.ArgumentParser(description="Generate a private administrator password and configure its Argon2id hash.")
    parser.add_argument("--rotate", action="store_true", help="Explicitly replace an existing administrator password.")
    parser.add_argument("--hosted", action="store_true", help="Create a separate private Render import file and hosted administrator password.")
    parser.add_argument("--organiser", action="store_true", help="Privately choose a separate organiser passphrase; never change admin credentials.")
    arguments = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if arguments.organiser:
        configure_organiser(root, hosted=arguments.hosted, rotate=arguments.rotate)
        return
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