"""Store separate Windows-protected YouTube grants keyed by verified channel ID."""
import json
import sqlite3
import threading
from contextlib import closing, contextmanager

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

import projects
import upload
from windows_store import protected

SCOPES = upload.SCOPES + ["https://www.googleapis.com/auth/youtube.readonly"]
signing_in = threading.Lock()


@contextmanager
def database(project):
    with closing(sqlite3.connect(projects.channel_db(project))) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS channels (id TEXT PRIMARY KEY, name TEXT, token TEXT)")
        yield db


def listing(project):
    with database(project) as db:
        return [{"id": key, "name": name} for key, name in
                db.execute("SELECT id,name FROM channels ORDER BY name COLLATE NOCASE")]


def remove(project, key):
    with database(project) as db:
        db.execute("DELETE FROM channels WHERE id=?", (key,))


def identify(credentials):
    try:
        service = build("youtube", "v3", credentials=credentials)
        rows = service.channels().list(part="snippet", mine=True, maxResults=2).execute().get("items", [])
    except Exception:
        raise ValueError("Unable to verify this channel. Check YouTube Data API access and reconnect the account.") from None
    if len(rows) != 1:
        raise ValueError("Select a single YouTube channel during Google sign-in and try again.")
    row = rows[0]
    snippet = row["snippet"]
    return service, row["id"], snippet["title"] + " · " + (snippet.get("customUrl") or row["id"])


def connect(project):
    if not signing_in.acquire(False):
        raise ValueError("Finish the current Google sign-in first.")
    try:
        config = projects.config(project)
        try:
            flow = InstalledAppFlow.from_client_config(config, SCOPES)
            creds = flow.run_local_server(port=0, timeout_seconds=240, prompt="select_account consent",
                                          access_type="offline", authorization_prompt_message=None,
                                          success_message="Return to Audiobook Studio to check the connected channel.")
        except Exception:
            raise ValueError("Google sign-in was cancelled, timed out or failed. Try Add account again.") from None
        if not creds.refresh_token or not creds.has_scopes(SCOPES):
            raise ValueError("Reconnect and grant both channel and upload permissions.")
        _, key, name = identify(creds)
        token = protected(creds.to_json())
        with database(project) as db:
            db.execute("INSERT OR REPLACE INTO channels VALUES(?,?,?)", (key, name, token))
        return {"id": key, "name": name}
    finally:
        signing_in.release()


def verified_service(project, key):
    with database(project) as db:
        row = db.execute("SELECT token FROM channels WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("Choose a connected YouTube channel first.")
    try:
        creds = Credentials.from_authorized_user_info(json.loads(protected(row[0], True)), SCOPES)
        client = projects.config(project)["installed"]
        if creds.client_id != client["client_id"]:
            raise ValueError("This login belongs to another project.")
        if not creds.valid:
            creds.refresh(Request())
    except Exception:
        raise ValueError("This YouTube login needs to be renewed. Use Add account to reconnect it.") from None
    service, actual, name = identify(creds)
    if actual != key:
        raise ValueError("Channel mismatch. Upload stopped. Reconnect the selected channel.")
    token = protected(creds.to_json())
    with database(project) as db:
        if not db.execute("UPDATE channels SET name=?,token=? WHERE id=? AND token=?",
                          (name, token, key, row[0])).rowcount:
            raise ValueError("Channel connection changed. Select it again.")
    return service, name
