"""Local thumbnail designs. Fetch only the selected template's image data."""
import json
import sqlite3
from contextlib import closing

import projects


def library(data):
    root = projects.ROOT
    root.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "thumbnail-presets.sqlite3")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS designs (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, key TEXT UNIQUE, payload TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS selection (slot INTEGER PRIMARY KEY, active TEXT)")
        row = db.execute("SELECT active FROM selection WHERE slot=1").fetchone()
        active = row[0] if row else "Classic"
        if not row:
            legacy = root / "thumbnail-style.json"
            if legacy.exists():
                payload = legacy.read_text("utf-8-sig")
                if json.loads(payload).get("layout"):
                    active = str(db.execute("INSERT INTO designs(name,key,payload) VALUES(?,?,?)",
                                            ("My design", "my design", payload)).lastrowid)
        if "design" in data:
            name = data["name"].strip()
            if not name or len(name) > 60:
                raise ValueError("Enter a template name of up to 60 characters.")
            payload = json.dumps(data["design"])
            if len(payload) > 4500000:
                raise ValueError("Design too large. Try a smaller background image.")
            existing = db.execute("SELECT id FROM designs WHERE key=?", (name.casefold(),)).fetchone()
            if existing:
                if str(existing[0]) != data.get("replace"):
                    raise ValueError("That name is in use. Choose a different name.")
                db.execute("UPDATE designs SET name=?,payload=? WHERE id=?", (name, payload, existing[0]))
                active = str(existing[0])
            else:
                active = str(db.execute("INSERT INTO designs(name,key,payload) VALUES(?,?,?)",
                                        (name, name.casefold(), payload)).lastrowid)
        elif "delete" in data:
            db.execute("DELETE FROM designs WHERE id=?", (data["delete"],))
            if active == data["delete"]:
                active = "Classic"
        elif "select" in data:
            active = data["select"]
        saved = None
        if active not in ("Classic", "Press", "Vinyl", "Cinema"):
            row = db.execute("SELECT payload FROM designs WHERE id=?", (active,)).fetchone()
            if not row:
                raise ValueError("Template unavailable. Refresh the page.")
            if "design" not in data:
                saved = json.loads(row[0])
        db.execute("INSERT OR REPLACE INTO selection VALUES(1,?)", (active,))
        items = [{"id": str(i), "name": name} for i, name in db.execute("SELECT id,name FROM designs ORDER BY key")]
        return dict(active=active, items=items, design=saved)
