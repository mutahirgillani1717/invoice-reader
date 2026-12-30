"""All settings in one place. Values come from the computer's environment or the .env file."""
import os
from pathlib import Path

HERE = Path(__file__).parent
DATA = Path(os.environ.get("DATA_DIR", HERE))      # where invoices, files and logs are kept
FILES, INBOX, BACKUPS = DATA / "files", DATA / "inbox", DATA / "backups"
for folder in (FILES, INBOX, BACKUPS):
    folder.mkdir(parents=True, exist_ok=True)


def setting(name, default=""):
    if os.environ.get(name):
        return os.environ[name]
    env = HERE / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith(name + "="):
                return line.split("=", 1)[1].strip() or default
    return default
