"""Local video log. Completion belongs to a recording, independent of its export title."""
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from studio_paths import ROOT

DB = ROOT / "history.sqlite3"


def source(data):
    if data.get("book"):
        return data["book"]["identifier"]
    return "local:" + json.dumps([os.path.normcase(p) for p in data["files"]])


def query(sql, args=()):
    with closing(sqlite3.connect(DB)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY, job TEXT, source TEXT, title TEXT, original TEXT,
            path TEXT, state TEXT, youtube TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP)""")
        return [dict(row) for row in db.execute(sql, args)]


def export_settings(resolution=None, profile=None):
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS export_settings (slot INTEGER PRIMARY KEY, resolution TEXT, profile TEXT)")
        if resolution is not None:
            db.execute("INSERT OR REPLACE INTO export_settings VALUES(1,?,?)", (resolution, profile))
        row = db.execute("SELECT resolution,profile FROM export_settings WHERE slot=1").fetchone()
        return dict(zip(("resolution", "profile"), row or ("720", "balanced")))


def record(data, job, path="", state="Partial", youtube="", title=None):
    book = data.get("book") or {}
    original = " · ".join(str(book[k]) for k in ("title", "creator") if book.get(k))
    rows = query("""INSERT INTO videos(job,source,title,original,path,state,youtube)
             VALUES(?,?,?,?,?,?,?) RETURNING id""",
          (job, source(data), title or data["title"], original, str(path), state, youtube))
    return rows[0]["id"]


def complete(job):
    query("UPDATE videos SET state='Created' WHERE job=? AND state='Partial'", (job,))


def done():
    return [r["source"] for r in query(
        """SELECT source FROM videos WHERE id IN (
             SELECT COALESCE(MAX(CASE WHEN state!='Created' THEN id END), MAX(id)) FROM videos
             WHERE state IN ('Created','Marked done','Downloaded','Marked undone')
             GROUP BY source
           ) AND state != 'Marked undone'""")]


def duplicate(data):
    # A download alone is not a previous video export.
    if source(data) not in done():
        return False
    rows = query("""SELECT state FROM videos WHERE source=?
                    AND state IN ('Created','Marked done','Marked undone')
                    ORDER BY id DESC LIMIT 1""", (source(data),))
    return bool(rows and rows[0]["state"] != "Marked undone")


def entries():
    return query("SELECT * FROM videos ORDER BY id DESC")


def uploaded_path(row_id):
    rows = query("SELECT path,created FROM videos WHERE id=? AND youtube!='' AND state LIKE 'Uploaded%' AND state NOT LIKE '%Local copy removed'", (row_id,))
    if not rows:
        raise ValueError("No confirmed upload for this file.")
    path = Path(rows[0]["path"])
    if not path.is_file() or path.is_symlink() or path.suffix.lower() not in {".mp4",".mov",".mkv",".avi",".webm"}:
        raise ValueError("Local video unavailable.")
    from datetime import datetime, timezone
    uploaded = datetime.fromisoformat(rows[0]["created"]).replace(tzinfo=timezone.utc)
    if path.stat().st_mtime >= uploaded.timestamp()+1:
        raise ValueError("The file changed after upload.")
    return path


def recycle(row_id):
    from send2trash import send2trash
    path = uploaded_path(row_id)
    send2trash(str(path.absolute()))
    query("UPDATE videos SET state=state || ' · Local copy removed' WHERE path=? AND youtube!='' AND state NOT LIKE '%Local copy removed'", (str(path),))


def undo(key):
    query("""INSERT INTO videos(job,source,title,original,path,state,youtube)
             SELECT '',source,title,original,'','Marked undone','' FROM videos
             WHERE source=? ORDER BY id DESC LIMIT 1""", (key,))
