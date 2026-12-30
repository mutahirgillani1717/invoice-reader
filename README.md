# Invoice Reader
Reads invoices and receipts (PDF or photo), checks them, lets a team review and approve,
and exports to Excel or CSV.

## Run (Windows)
`setup.bat` once, then `start.bat`. Open http://127.0.0.1:8002 and create the admin account.

## Features
- Logins with three roles: admin, reviewer, viewer
- Activity history: who uploaded, changed, approved or exported
- Approved invoices are locked; approving with warnings needs a written reason
- Repeat uploads and duplicate invoice numbers are caught
- Highlights values that are not visible in the document
- Remembers the category you approved for each vendor
- Inbox folder, search, date filter, pages, spend charts
- Optional webhook on approval (`WEBHOOK_URL`, signed with `WEBHOOK_SECRET`)
- Daily database backup (7 kept), log file, `/health` check

## Files
| File | Job |
|---|---|
| app.py | Web addresses, upload, waiting line |
| auth.py | Passwords, sessions, roles |
| reader.py | Text from PDF or photo |
| extract.py | Fields from text (AI + rules) |
| checks.py | Warnings and doubtful values |
| db.py | Database, history, backups |
| export.py | Excel and CSV |
| webhook.py | Sends approved invoices onward |
| config.py | Settings |
| tests/ | Automatic checks: `.venv\Scripts\python.exe -m pytest -q` |

## Docker
`docker compose up --build`

## Before real company use
- Test on 50 or more real invoices and measure how many fields are wrong.
- It listens only on this computer. To share it on a network, add HTTPS, set
  `ALLOWED_HOSTS` and `HTTPS_ONLY=1`, and get a security review.
- Backups cover the database only. Also copy the `files` folder somewhere safe.
- Gemini's free tier may use your data for training. Do not use it for client invoices.
- SQLite suits a small team. A large company would need a server database.
