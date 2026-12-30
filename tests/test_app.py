"""Automatic checks. Run with:  .venv\\Scripts\\python.exe -m pytest -q
They use a temporary folder and no AI, so your real data is never touched."""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp()
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

import app as server
import checks
import extract

extract.by_ai = lambda text: ({}, "Rules only")
server.webhook.send = lambda record: None
SAMPLES = ROOT / "samples"


@pytest.fixture(scope="module")
def admin():
    client = TestClient(server.app)
    assert client.get("/api/me").json() == {"setup": True}
    assert client.post("/api/setup", json={"name": "boss", "password": "test-pass-123"}).status_code == 200
    return client


def upload(client, name, content=None):
    return client.post("/api/upload", files=[("files", (name, content or (SAMPLES / name).read_bytes()))]).json()


def wait(client):
    for _ in range(100):
        rows = client.get("/api/invoices").json()["rows"]
        if rows and all(r["status"] != "processing" for r in rows):
            return {r["name"]: r for r in rows}
        time.sleep(0.3)
    raise AssertionError("still processing")


def test_money_and_dates():
    assert extract.money("Rs. 12,500.00") == 12500
    assert extract.date("3rd November 2026") == "2026-11-03"
    assert extract.date("03/11/2026") == "2026-11-03"


def test_login_is_required():
    client = TestClient(server.app)
    assert client.get("/api/invoices").status_code == 401
    assert client.get("/api/export.xlsx").status_code == 401


def test_reading_and_checks(admin):
    assert upload(admin, "sample-1.pdf")["added"] == 1
    assert upload(admin, "sample-3-wrong-total.pdf")["added"] == 1
    rows = wait(admin)
    good, bad = rows["sample-1.pdf"], rows["sample-3-wrong-total.pdf"]
    assert good["status"] == "ready" and good["data"]["total"] == 19942
    assert bad["status"] == "review" and "total" in bad["flags"][0].lower()


def test_bad_files_and_repeats(admin):
    assert upload(admin, "fake.pdf", b"not really a pdf")["added"] == 0
    assert "already" in upload(admin, "sample-1.pdf")["skipped"][0]


def test_approval_rules(admin):
    rows = wait(admin)
    bad = rows["sample-3-wrong-total.pdf"]
    url = f"/api/invoices/{bad['id']}"
    body = {"data": bad["data"], "version": bad["version"], "approve": True}
    assert admin.put(url, json=body).status_code == 400                       # needs a reason
    assert admin.put(url, json={**body, "reason": "Agreed with vendor"}).status_code == 200
    assert admin.put(url, json=body).status_code == 409                       # now locked
    assert any(h["action"] == "approved" for h in admin.get(url).json()["history"])
    assert admin.post(url + "/reopen").status_code == 200


def test_roles(admin):
    admin.post("/api/users", json={"name": "guest", "password": "look-only-123", "role": "viewer"})
    guest = TestClient(server.app)
    guest.post("/api/login", json={"name": "guest", "password": "look-only-123"})
    assert guest.get("/api/invoices").status_code == 200
    assert upload_status(guest) == 403
    assert guest.get("/api/users").status_code == 403


def upload_status(client):
    return client.post("/api/upload", files=[("files", ("a.pdf", b"%PDF"))]).status_code


def test_safety(admin):
    assert admin.post("/api/logout", headers={"origin": "http://evil.example"}).status_code == 403
    assert admin.get("/", headers={"host": "evil.example"}).status_code == 400
    for _ in range(5):
        TestClient(server.app).post("/api/login", json={"name": "guest", "password": "wrong"})
    assert TestClient(server.app).post("/api/login", json={"name": "guest", "password": "x"}).status_code == 429
    assert checks.unverified({**extract.clean({}), "total": 5.0}, "Total 9") == ["total"]


def test_exports(admin):
    assert admin.get("/api/export.xlsx").content[:2] == b"PK"
    assert b"Vendor" in admin.get("/api/export.csv").content
