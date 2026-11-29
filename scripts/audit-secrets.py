from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    "razorpay_key_id": re.compile(rb"rzp_(?:live|test)_[A-Za-z0-9]{8,}"),
    "github_token": re.compile(rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    "private_key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "assigned_secret": re.compile(rb"(?:RAZORPAY_KEY_SECRET|RAZORPAY_WEBHOOK_SECRET|SMTP_PASSWORD)\s*[:=]\s*[\"']([A-Za-z0-9_+/=-]{12,})[\"']"),
}
findings = []


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def inspect(label, content):
    if b"\x00" in content[:8192]:
        return
    for number, line in enumerate(content.splitlines(), 1):
        for rule, pattern in PATTERNS.items():
            if pattern.search(line):
                findings.append(f"{label}:{number}: {rule} [REDACTED]")


paths = set(git("ls-files", "-c", "-o", "--exclude-standard", "-z").split(b"\x00")) - {b""}
for name in paths:
    path = ROOT / name.decode("utf-8")
    if path.is_file():
        inspect(str(path.relative_to(ROOT)), path.read_bytes())
revisions = git("rev-list", "--all").decode().splitlines()
for revision in revisions:
    for name in git("ls-tree", "-r", "--name-only", "-z", revision).split(b"\x00"):
        if name:
            filename = name.decode("utf-8")
            inspect(f"{revision[:8]}:{filename}", git("show", f"{revision}:{filename}"))
for finding in findings:
    print(finding)
print(f"Scanned {len(paths)} current files and {len(revisions)} revisions: {len(findings)} credential-pattern findings. Ignored local secrets were not read.")
raise SystemExit(bool(findings))