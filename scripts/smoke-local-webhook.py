import argparse
import hashlib
import hmac
import json
from pathlib import Path
from uuid import UUID

from dotenv import dotenv_values
import requests


def main():
    parser = argparse.ArgumentParser(description="Verify a captured Razorpay TEST payment and replay its event locally.")
    parser.add_argument("registration", type=UUID)
    parser.add_argument("order")
    parser.add_argument("amount", type=int, choices=(25000, 30000))
    arguments = parser.parse_args()
    if not arguments.order.startswith("order_") or not arguments.order.removeprefix("order_").isalnum():
        raise ValueError("Invalid order ID.")
    settings = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    if not str(settings.get("RAZORPAY_KEY_ID", "")).startswith("rzp_test_"):
        raise ValueError("This smoke test requires TEST credentials.")
    authentication = (settings["RAZORPAY_KEY_ID"], settings["RAZORPAY_KEY_SECRET"])
    provider_url = "https://api.razorpay.com/v1/orders/" + arguments.order
    response = requests.get(provider_url, auth=authentication, timeout=15)
    response.raise_for_status()
    order = response.json()
    assert order["receipt"] == str(arguments.registration), "Order belongs to another registration."
    assert order["amount"] == arguments.amount and order["currency"] == "INR", "Order price mismatch."
    response = requests.get(provider_url + "/payments", auth=authentication, timeout=15)
    response.raise_for_status()
    captured = [payment for payment in response.json()["items"] if payment["status"] == "captured"]
    assert len(captured) == 1, "Expected one captured test payment."
    payment = captured[0]
    assert payment["order_id"] == arguments.order and payment["amount"] == arguments.amount and payment["currency"] == "INR", "Payment mismatch."
    raw = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": payment}}}).encode()
    signature = hmac.new(settings["RAZORPAY_WEBHOOK_SECRET"].encode(), raw, hashlib.sha256).hexdigest()
    headers = {"Content-Type": "application/json", "X-Razorpay-Signature": signature, "X-Razorpay-Event-Id": "evt_local_smoke_" + payment["id"]}
    webhook = "http://127.0.0.1:8787/api/webhooks/razorpay"
    rejected = requests.post(webhook, data=raw + b" ", headers=headers, timeout=20)
    assert rejected.status_code == 400, "Tampered webhook must be rejected."
    processed = requests.post(webhook, data=raw, headers=headers, timeout=20)
    processed.raise_for_status()
    assert processed.json().get("outcome") == "confirmed", "Local replay did not confirm payment."
    duplicate = requests.post(webhook, data=raw, headers=headers, timeout=20)
    duplicate.raise_for_status()
    assert duplicate.json()["status"] == "duplicate", "Duplicate event was not detected."
    print(json.dumps({"provider_status": payment["status"], "amount_paise": payment["amount"], "payment": payment["id"], "webhook_source": "local_signed_replay", "tampered_status": rejected.status_code, "duplicate": True}))


if __name__ == "__main__":
    main()