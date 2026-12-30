"""Logins. Passwords are never stored, only a one-way "fingerprint" (scrypt hash)."""
import hashlib
import hmac
import secrets
import time

from fastapi import HTTPException, Request

import db

ROLES = ("admin", "reviewer", "viewer")   # viewer: look only. reviewer: fix and approve. admin: all
HOURS = 12
failures = {}


def scramble(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1)
    return f"{salt}:{digest.hex()}"


def create_user(name, password, role):
    name = name.strip().lower()
    if not name or len(name) > 40 or role not in ROLES:
        raise HTTPException(400, "Enter a name and a valid role")
    if len(password) < 8:
        raise HTTPException(400, "Password needs at least 8 characters")
    if db.run("SELECT 1 FROM users WHERE name=?", (name,)):
        raise HTTPException(400, "That user already exists")
    db.run("INSERT INTO users VALUES (?,?,?)", (name, scramble(password), role))


def has_users():
    return bool(db.run("SELECT 1 FROM users LIMIT 1"))


def check_password(name, password):
    rows = db.run("SELECT password, role FROM users WHERE name=?", (name,))
    if not rows:
        return None
    stored, role = rows[0]
    return role if hmac.compare_digest(stored, scramble(password, stored.split(":")[0])) else None


def log_in(name, password):
    """Returns a session token. Five wrong tries lock that name for 5 minutes."""
    name = name.strip().lower()[:40]
    count, since = failures.get(name, (0, 0))
    if count >= 5 and time.time() - since < 300:
        raise HTTPException(429, "Too many wrong tries. Wait 5 minutes.")
    if not check_password(name, password):
        failures[name] = (count + 1 if time.time() - since < 300 else 1, time.time())
        raise HTTPException(401, "Wrong name or password")
    failures.pop(name, None)
    token = secrets.token_urlsafe(32)
    db.run("DELETE FROM sessions WHERE expires<?", (time.time(),))
    db.run("INSERT INTO sessions VALUES (?,?,?)", (digest(token), name, time.time() + HOURS * 3600))
    return token


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def current(request: Request):
    token = request.cookies.get("session", "")
    rows = db.run("SELECT u.name, u.role FROM sessions s JOIN users u ON u.name=s.name "
                  "WHERE s.token=? AND s.expires>?", (digest(token), time.time()))
    if not rows:
        raise HTTPException(401, "Please log in")
    return {"name": rows[0][0], "role": rows[0][1]}


def allow(*roles):
    """Used by a web address to say which roles may open it."""
    def inner(request: Request):
        user = current(request)
        if user["role"] not in roles:
            raise HTTPException(403, "Your role cannot do this")
        return user
    return inner
