"""Sends each approved invoice to another system (n8n, Zapier, your accounts software)."""
import hashlib
import hmac
import json
import threading
import time

import requests

import db
from config import setting


def send(record):
    url = setting("WEBHOOK_URL")
    if not url:
        return
    body = json.dumps({"id": record["id"], "approved_by": record.get("approved_by"), **record["data"]}).encode()
    headers = {"Content-Type": "application/json"}
    secret = setting("WEBHOOK_SECRET")
    if secret:   # lets the receiver check the message really came from this app
        headers["X-Signature"] = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    def work():
        problem = ""
        for attempt in range(3):
            try:
                requests.post(url, data=body, headers=headers, timeout=20).raise_for_status()
                return db.log_action("system", record["id"], "webhook sent")
            except Exception as error:
                problem = type(error).__name__
                time.sleep(5 * (attempt + 1))
        db.log_action("system", record["id"], "webhook failed", problem)

    threading.Thread(target=work, daemon=True).start()
