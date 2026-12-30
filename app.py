"""Invoice Reader: the web server that connects all the parts.

Flow: upload -> reader.py (text) -> extract.py (fields) -> checks.py (warnings) -> db.py (save)
"""
import hashlib
import logging
import logging.handlers
import queue
import threading
import time
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

import auth
import checks
import db
import export
import extract
import reader
import webhook
from config import DATA, FILES, HERE, INBOX, setting

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                    handlers=[logging.StreamHandler(),
                              logging.handlers.RotatingFileHandler(DATA / "app.log", maxBytes=1_000_000,
                                                                   backupCount=3, encoding="utf-8")])
log = logging.getLogger("invoices")

TYPES = {".pdf": [b"%PDF"], ".png": [b"\x89PNG"], ".jpg": [b"\xff\xd8"], ".jpeg": [b"\xff\xd8"],
         ".webp": [b"RIFF"]}
MAX_BYTES = 15 * 1024 * 1024
PAGE = 25

app = FastAPI(title="Invoice Reader", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware,
                   allowed_hosts=setting("ALLOWED_HOSTS", "127.0.0.1,localhost,testserver").split(","))
todo = queue.Queue()
view = auth.allow(*auth.ROLES)
edit_rights = auth.allow("admin", "reviewer")
admin = auth.allow("admin")


@app.middleware("http")
async def safety(request: Request, call_next):
    # a change request must come from our own page, not from another website
    origin = request.headers.get("origin")
    if request.method != "GET" and origin and origin.split("//")[-1] != request.headers.get("host"):
        return Response("Blocked", 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Cache-Control"] = "no-store"
    return response


# ---------- reading files ----------
def looks_right(name, content):
    """The inside of the file must match its ending, not just the name."""
    signs = TYPES.get(Path(name).suffix.lower())
    return bool(signs and content and len(content) <= MAX_BYTES and any(content.startswith(s) for s in signs))


def add(name, content, user):
    """Saves a new file and puts it in the waiting line. Returns None if already uploaded."""
    fingerprint = hashlib.sha256(content).hexdigest()
    with db.LOCK:
        if any(r.get("sha") == fingerprint for r in db.everything()):
            return None
        invoice_id = uuid.uuid4().hex[:12]
        stored = invoice_id + Path(name).suffix.lower()
        (FILES / stored).write_bytes(content)
        db.save({"id": invoice_id, "created": time.time(), "name": Path(name).name[:150], "file": stored,
                 "sha": fingerprint, "status": "processing", "flags": [], "doubtful": [], "version": 1,
                 "data": extract.clean({}), "engine": "", "text": ""})
    db.log_action(user, invoice_id, "uploaded", Path(name).name)
    todo.put(invoice_id)
    return invoice_id


def others(invoice_id):
    return [r["data"] for r in db.everything() if r["id"] != invoice_id and r["status"] not in ("processing", "error")]


def remembered_category(vendor):
    """The category a person last approved for this vendor."""
    for r in db.everything():
        if r["status"] == "approved" and r["data"]["vendor"].lower() == vendor.lower():
            return r["data"]["category"]
    return None


def process(invoice_id):
    record = db.get(invoice_id)
    if not record or record["status"] != "processing":
        return
    try:
        text, method = reader.read(FILES / record["file"])
        if len(text.strip()) < 10:
            raise ValueError("No readable text found. Try a clearer photo.")
        data, engine = extract.extract(text)
        data["category"] = remembered_category(data["vendor"]) or data["category"]
        flags = checks.check(data, others(invoice_id), text)
        record.update(data=data, text=text, engine=f"{method} + {engine}", flags=flags,
                      doubtful=checks.unverified(data, text), status="review" if flags else "ready")
    except Exception as error:
        log.exception("Could not read %s", record["name"])
        record.update(status="error", flags=[str(error)[:200]])
    with db.LOCK:
        if db.get(invoice_id):          # it may have been deleted while we worked
            db.save(record)


def worker():
    while True:
        try:
            process(todo.get())
        except Exception:
            log.exception("Worker problem")


def watch_inbox():
    """Files dropped into the inbox folder are picked up automatically."""
    sizes, rejected = {}, INBOX / "rejected"
    while True:
        try:
            db.backup()
            for path in INBOX.iterdir():
                if not path.is_file():
                    continue
                size = path.stat().st_size
                if sizes.get(path) == size:       # finished copying
                    content = path.read_bytes() if size <= MAX_BYTES else b""
                    if looks_right(path.name, content):
                        add(path.name, content, "inbox")      # a repeat is simply removed
                        path.unlink()
                    else:
                        rejected.mkdir(exist_ok=True)
                        path.replace(rejected / path.name)
                        log.warning("Rejected file from inbox: %s", path.name)
                    sizes.pop(path)
                else:
                    sizes[path] = size
        except Exception:
            log.exception("Inbox problem")
        time.sleep(5)


# ---------- login and users ----------
class Login(BaseModel):
    name: str
    password: str


class NewUser(Login):
    role: str = "reviewer"


class Password(BaseModel):
    old: str
    new: str


def set_cookie(response, token):
    response.set_cookie("session", token, httponly=True, samesite="strict", max_age=auth.HOURS * 3600,
                        secure=setting("HTTPS_ONLY") == "1")


@app.get("/")
def home():
    return FileResponse(HERE / "index.html")


@app.get("/health")
def health():
    db.run("SELECT 1")
    return {"ok": True, "waiting": todo.qsize()}


@app.get("/api/me")
def me(request: Request):
    if not auth.has_users():
        return {"setup": True}
    return auth.current(request)


@app.post("/api/setup")
def setup(user: NewUser, response: Response):
    with db.LOCK:
        if auth.has_users():
            raise HTTPException(403, "Already set up")
        auth.create_user(user.name, user.password, "admin")
    set_cookie(response, auth.log_in(user.name, user.password))
    return {"ok": True}


@app.post("/api/login")
def login(user: Login, response: Response):
    set_cookie(response, auth.log_in(user.name, user.password))
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    db.run("DELETE FROM sessions WHERE token=?", (auth.digest(request.cookies.get("session", "")),))
    response.delete_cookie("session")
    return {"ok": True}


@app.post("/api/password")
def password(change: Password, response: Response, user=Depends(view)):
    if not auth.check_password(user["name"], change.old):
        raise HTTPException(400, "Old password is wrong")
    if len(change.new) < 8:
        raise HTTPException(400, "Password needs at least 8 characters")
    db.run("UPDATE users SET password=? WHERE name=?", (auth.scramble(change.new), user["name"]))
    db.run("DELETE FROM sessions WHERE name=?", (user["name"],))
    set_cookie(response, auth.log_in(user["name"], change.new))
    return {"ok": True}


@app.get("/api/users")
def users(user=Depends(admin)):
    return [{"name": n, "role": r} for n, r in db.run("SELECT name, role FROM users ORDER BY name")]


@app.post("/api/users")
def add_user(new: NewUser, user=Depends(admin)):
    auth.create_user(new.name, new.password, new.role)
    db.log_action(user["name"], "", "added user", f"{new.name} ({new.role})")
    return {"ok": True}


@app.delete("/api/users/{name}")
def remove_user(name: str, user=Depends(admin)):
    if name == user["name"]:
        raise HTTPException(400, "You cannot remove yourself")
    db.run("DELETE FROM users WHERE name=?", (name,))
    db.run("DELETE FROM sessions WHERE name=?", (name,))
    db.log_action(user["name"], "", "removed user", name)
    return {"ok": True}


# ---------- invoices ----------
def find(invoice_id):
    record = db.get(invoice_id)
    if not record:
        raise HTTPException(404, "Invoice not found")
    return record


def filtered(q="", status="", start="", end="", records=None):
    result = []
    for r in records if records is not None else db.everything():
        d = r["data"]
        words = f"{r['name']} {d['vendor']} {d['number']} {d['category']}".lower()
        if q.lower() not in words or status not in ("", r["status"]):
            continue
        if (start and d["date"] < start) or (end and (not d["date"] or d["date"] > end)):
            continue
        result.append(r)
    return result


@app.post("/api/upload")
async def upload(files: list[UploadFile] = File(...), user=Depends(edit_rights)):
    added, skipped = 0, []
    for f in files[:50]:
        content = await f.read(MAX_BYTES + 1)
        if not looks_right(f.filename, content):
            skipped.append(f"{f.filename} (wrong type or too big)")
        elif not add(f.filename, content, user["name"]):
            skipped.append(f"{f.filename} (already uploaded)")
        else:
            added += 1
    return {"added": added, "skipped": skipped}


@app.get("/api/invoices")
def invoices(q: str = "", status: str = "", start: str = "", end: str = "", page: int = 1, user=Depends(view)):
    found = filtered(q, status, start, end)
    page = max(page, 1)
    rows = [{k: v for k, v in r.items() if k not in ("text", "sha")} for r in found[(page - 1) * PAGE:page * PAGE]]
    return {"rows": rows, "total": len(found), "pages": max(1, -(-len(found) // PAGE))}


@app.get("/api/invoices/{invoice_id}")
def one(invoice_id: str, user=Depends(view)):
    return {**find(invoice_id), "history": db.history(invoice_id)}


class Edit(BaseModel):
    data: dict
    version: int
    approve: bool = False
    reason: str = ""


@app.put("/api/invoices/{invoice_id}")
def edit(invoice_id: str, change: Edit, user=Depends(edit_rights)):
    with db.LOCK:
        record = find(invoice_id)
        if record["status"] in ("processing", "approved"):
            raise HTTPException(409, "This invoice is locked (still reading, or already approved)")
        if record.get("version", 1) != change.version:
            raise HTTPException(409, "Someone else changed this invoice. Open it again.")
        old, new = record["data"], extract.clean(change.data)
        changed = "; ".join(f"{k}: {old.get(k)} -> {new[k]}" for k in new if k != "items" and old.get(k) != new[k])
        if old["items"] != new["items"]:
            changed = (changed + "; line items changed").strip("; ")
        flags = checks.check(new, others(invoice_id))
        record.update(data=new, flags=flags, version=record.get("version", 1) + 1,
                      doubtful=[k for k in record.get("doubtful", []) if old.get(k) == new[k]],
                      status="review" if flags else "ready")
        if change.approve:
            if flags and len(change.reason.strip()) < 5:
                raise HTTPException(400, "Fix the warnings, or give a reason for approving anyway")
            record.update(status="approved", approved_by=user["name"])
        db.save(record)
    if changed:
        db.log_action(user["name"], invoice_id, "edited", changed)
    if change.approve:
        db.log_action(user["name"], invoice_id, "approved", change.reason)
        webhook.send(record)
    return record


@app.post("/api/invoices/{invoice_id}/reopen")
def reopen(invoice_id: str, user=Depends(admin)):
    with db.LOCK:
        record = find(invoice_id)
        record.update(status="review", approved_by="", version=record.get("version", 1) + 1)
        db.save(record)
    db.log_action(user["name"], invoice_id, "reopened")
    return {"ok": True}


@app.post("/api/invoices/{invoice_id}/again")
def again(invoice_id: str, user=Depends(edit_rights)):
    with db.LOCK:
        record = find(invoice_id)
        if record["status"] in ("approved", "processing"):
            raise HTTPException(409, "This invoice is locked")
        record.update(status="processing", flags=[], version=record.get("version", 1) + 1)
        db.save(record)
    db.log_action(user["name"], invoice_id, "read again")
    todo.put(invoice_id)
    return {"ok": True}


@app.delete("/api/invoices/{invoice_id}")
def remove(invoice_id: str, user=Depends(admin)):
    record = find(invoice_id)
    db.delete(invoice_id)
    (FILES / record["file"]).unlink(missing_ok=True)
    db.log_action(user["name"], invoice_id, "deleted", f"{record['data']['vendor']} {record['data']['number']}")
    return {"ok": True}


@app.get("/file/{invoice_id}")
def original(invoice_id: str, user=Depends(view)):
    return FileResponse(FILES / find(invoice_id)["file"])


@app.get("/api/activity")
def activity(user=Depends(admin)):
    return db.history(limit=100)


@app.get("/api/stats")
def stats(user=Depends(view)):
    records = db.everything()
    done = [r for r in records if r["status"] in ("ready", "review", "approved") and r["data"]["total"] is not None]
    totals, vendors, months = {}, {}, {}
    for r in done:
        d = r["data"]
        currency = d["currency"] or "?"
        totals[currency] = totals.get(currency, 0) + d["total"]
        # never add different currencies together
        for group, key in ((vendors, d["vendor"] or "Unknown"), (months, d["date"][:7] or "No date")):
            bucket = group.setdefault(currency, {})
            bucket[key] = bucket.get(key, 0) + d["total"]
    return {"count": len(records), "review": sum(r["status"] == "review" for r in records),
            "approved": sum(r["status"] == "approved" for r in records),
            "totals": totals, "vendors": vendors, "months": months}


@app.get("/api/export.{kind}")
def download(kind: str, q: str = "", status: str = "", start: str = "", end: str = "", user=Depends(view)):
    if kind not in ("xlsx", "csv"):
        raise HTTPException(404)
    records = [r for r in filtered(q, status, start, end) if r["status"] not in ("processing", "error")]
    content = export.excel(records) if kind == "xlsx" else export.as_csv(records)
    db.log_action(user["name"], "", "exported", f"{len(records)} invoices as {kind}")
    return Response(content, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="invoices.{kind}"'})


for _r in db.everything():            # finish anything left over from last time
    if _r["status"] == "processing":
        todo.put(_r["id"])
threading.Thread(target=worker, daemon=True).start()
threading.Thread(target=watch_inbox, daemon=True).start()
