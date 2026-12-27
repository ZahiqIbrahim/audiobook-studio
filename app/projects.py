"""Local OAuth client profiles. Only profile names and opaque IDs go to the page."""
import hashlib
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from windows_store import protected

ROOT = Path(os.environ["LOCALAPPDATA"]) / "AudiobookStudio"


def validate(text):
    try:
        if len(text) > 32768:
            raise ValueError
        data = json.loads(text)["installed"]
        if not re.fullmatch(r"[a-z0-9-]{3,63}", data["project_id"]):
            raise ValueError
        if not re.fullmatch(r"[a-zA-Z0-9_-]+\.apps\.googleusercontent\.com", data["client_id"]):
            raise ValueError
        if not isinstance(data["client_secret"], str) or not data["client_secret"].strip():
            raise ValueError
        if data["auth_uri"] not in ("https://accounts.google.com/o/oauth2/auth",
                                    "https://accounts.google.com/o/oauth2/v2/auth"):
            raise ValueError
        if data["token_uri"] != "https://oauth2.googleapis.com/token":
            raise ValueError
        return {"installed": {k: data[k] for k in
                              ("project_id", "client_id", "client_secret", "auth_uri", "token_uri")}}
    except (KeyError, TypeError, ValueError, RecursionError):
        raise ValueError("Choose the Desktop app OAuth client JSON downloaded from Google Cloud.") from None


def database():
    ROOT.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(ROOT / "projects.sqlite3")
    db.execute("CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, name TEXT, config TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS selection (slot INTEGER PRIMARY KEY, id TEXT)")
    return db


def listing():
    with closing(database()) as db:
        rows = db.execute("SELECT id,name FROM projects ORDER BY name").fetchall()
        selected = db.execute("SELECT id FROM selection WHERE slot=1").fetchone()
    items = [{"id": key, "name": name} for key, name in rows]
    active = selected[0] if selected and any(key == selected[0] for key, _ in rows) else ""
    return {"items": items, "active": active or (rows[0][0] if rows else "")}


def select(key):
    if not any(item["id"] == key for item in listing()["items"]):
        raise ValueError("Select a saved Google project.")
    with closing(database()) as db, db:
        db.execute("INSERT OR REPLACE INTO selection VALUES(1,?)", (key,))
    return listing()


def save(text):
    config = validate(text)
    data = config["installed"]
    key = hashlib.sha256(data["client_id"].encode()).hexdigest()
    name = data["project_id"]
    encrypted = protected(json.dumps(config))
    with closing(database()) as db, db:
        db.execute("INSERT OR REPLACE INTO projects VALUES(?,?,?)", (key, name, encrypted))
        db.execute("INSERT OR REPLACE INTO selection VALUES(1,?)", (key,))
    return listing()


def config(key):
    with closing(database()) as db:
        row = db.execute("SELECT config FROM projects WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("Import a Google project first.")
    return validate(protected(row[0], True))


def channel_db(key):
    if not any(item["id"] == key for item in listing()["items"]):
        raise ValueError("Select a saved Google project.")
    return ROOT / f"channels-{key}.sqlite3"
