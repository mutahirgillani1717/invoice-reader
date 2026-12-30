"""Saving and loading: invoices, users, logins and the activity history (SQLite)."""
import json
import sqlite3
import threading
import time

from config import DATA

PATH = DATA / "invoices.db"
LOCK = threading.RLock()      # one writer at a time


def run(sql, args=()):
    with LOCK:
        con = sqlite3.connect(PATH, timeout=30)
        try:
            with con:
                return con.execute(sql, args).fetchall()
        finally:
            con.close()


for table in (
    "invoices (id TEXT PRIMARY KEY, created REAL, record TEXT)",
    "users (name TEXT PRIMARY KEY, password TEXT, role TEXT)",
    "sessions (token TEXT PRIMARY KEY, name TEXT, expires REAL)",
    "audit (at REAL, user TEXT, invoice TEXT, action TEXT, detail TEXT)",
):
    run("CREATE TABLE IF NOT EXISTS " + table)


def save(record):
    run("INSERT OR REPLACE INTO invoices VALUES (?,?,?)",
        (record["id"], record["created"], json.dumps(record, ensure_ascii=False)))


def get(invoice_id):
    rows = run("SELECT record FROM invoices WHERE id=?", (invoice_id,))
    return json.loads(rows[0][0]) if rows else None


def everything():
    return [json.loads(r[0]) for r in run("SELECT record FROM invoices ORDER BY created DESC")]


def delete(invoice_id):
    run("DELETE FROM invoices WHERE id=?", (invoice_id,))


def log_action(user, invoice, action, detail=""):
    run("INSERT INTO audit VALUES (?,?,?,?,?)", (time.time(), user, invoice, action, detail[:500]))


def history(invoice=None, limit=200):
    sql = "SELECT at, user, invoice, action, detail FROM audit"
    args = ()
    if invoice:
        sql, args = sql + " WHERE invoice=?", (invoice,)
    rows = run(sql + " ORDER BY at DESC LIMIT ?", args + (limit,))
    return [dict(zip(("at", "user", "invoice", "action", "detail"), r)) for r in rows]


def backup():
    """One safe copy of the database per day. Keeps the last 7."""
    from config import BACKUPS
    target = BACKUPS / f"invoices-{time.strftime('%Y-%m-%d')}.db"
    if not target.exists():
        with LOCK:
            source, copy = sqlite3.connect(PATH), sqlite3.connect(target)
            source.backup(copy)
            copy.close()
            source.close()
    for old in sorted(BACKUPS.glob("invoices-*.db"))[:-7]:
        old.unlink()
