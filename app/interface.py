import base64
import json
import os
import secrets
import subprocess
import sys
import threading
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import studio as s
import history
import gemini
import channels
import projects
import thumbnail_presets
import job_control as control

TOKEN = secrets.token_hex(24)
events = deque(maxlen=120)
lock = threading.Lock()
status = "Ready"
completion_version = 0
job_id = ""
snapshot = {}
job_guard = threading.Lock()
VIDEO = "*.mp4 *.mov *.mkv *.avi *.webm"
AUDIO = "*.mp3 *.wav *.m4a *.m4b *.flac *.ogg *.aac"


def pick(pattern):
    import tkinter as tk
    from tkinter import filedialog
    window = tk.Tk()
    window.withdraw()
    window.attributes("-topmost", True)
    paths = filedialog.askopenfilenames(parent=window, filetypes=[("Media", pattern)])
    print(json.dumps(sorted(paths, key=s.natural)))


def inputs():
    clips = [str(p) for p in (s.ROOT / "input").glob("*") if p.suffix.lower() in
             {".mp4", ".mov", ".mkv", ".avi", ".webm"}]
    default = s.RESOURCES / "Midnight.mp4"
    return clips or ([str(default)] if default.is_file() else [])


def worker(data):
    global status, completion_version
    report = events.append
    job = job_id
    try:
        title = data["title"].strip()
        paths = list(map(Path, data["files"]))
        thumbnail = base64.b64decode(data.get("thumbnail", ""), validate=True)
        if thumbnail and (len(thumbnail) > 2000000 or not thumbnail.startswith(b"\xff\xd8")):
            raise ValueError("Choose a smaller JPEG thumbnail.")
        if data.get("book"):
            control.check()
            report("Checking LibriVox chapter list…")
            paths = s.download(data["book"], report)
            control.check()
            history.record(data, job, paths[0].parent, "Downloaded", title=s.label(data["book"]["title"]))
            completion_version += 1
            report(f"Book saved in {paths[0].parent}")
        if not paths:
            raise ValueError("Select an audiobook or local files first.")
        if data["mode"] == "create":
            control.check()
            def saved(path):
                history.record(data, job, path)
                if thumbnail:
                    path.with_suffix(".jpg").write_bytes(thumbnail)
                    report(f"Thumbnail saved · {path.with_suffix('.jpg').name}")

            paths = s.render(paths, data["background"], title, int(data["minutes"]), report,
                             on_part=saved, resolution=data["resolution"], profile=data["profile"])
            history.complete(job)
            report(f"Exported {len(paths)} video part(s)")
            completion_version += 1
        if data["mode"] == "upload" or (data["mode"] == "create" and data["upload"]):
            import upload
            control.check()
            report("Connecting to YouTube…")
            service, destination = channels.verified_service(data["project"], data["channel"])
            report(f"Uploading to {destination}")
            tags = [t.strip() for t in data["tags"].split(",") if t.strip()]
            for i, path in enumerate(paths, 1):
                control.check()
                original = path.stat()
                suffix = f" · Part {i}" if len(paths) > 1 else ""
                name = title[:100-len(suffix)] + suffix
                result = upload.upload_video(service, str(path), name, data["description"],
                                             tags, data["privacy"], report)
                report("Uploaded https://youtu.be/" + result["id"])
                row_id = history.record(data, job, path, f"Uploaded · {destination}", result["id"], name)
                control.check()
                if thumbnail:
                    try:
                        upload.set_thumbnail(service, result["id"], thumbnail)
                        report("YouTube thumbnail applied")
                    except Exception as exc:
                        report(f"Video uploaded, but YouTube thumbnail failed · {exc}")
                        continue
                control.check()
                if data["mode"] == "create" and data.get("recycle"):
                    try:
                        current = path.stat()
                        if (current.st_ino, current.st_size, current.st_mtime_ns) != (original.st_ino, original.st_size, original.st_mtime_ns):
                            raise ValueError("The exported file changed.")
                        history.recycle(row_id)
                        report(f"Moved to Recycle Bin · {path.name}")
                    except Exception as exc:
                        report(f"Uploaded · Could not recycle {path.name} · {exc}")
        control.check()
        status = "Complete"
    except Exception as exc:
        if control.stopped.is_set():
            report("Cancelled · Completed files kept")
            status = "Cancelled"
        else:
            report(str(exc))
            status = "Failed"
    finally:
        with job_guard:
            lock.release()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, value, code=200):
        html = isinstance(value, str)
        body = (value if html else json.dumps(value)).encode()
        self.send_response(code)
        self.send_header("Content-Type", ("text/html" if html else "application/json") + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/" or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send_error(404)
        page = (s.RESOURCES / "studio.html").read_text("utf-8-sig")
        page = page.replace("/* STYLES */", (s.RESOURCES / "studio.css").read_text("utf-8-sig"))
        template = (s.RESOURCES / "thumbnail.js").read_text("utf-8-sig")
        self.respond(page.replace("__TOKEN__", TOKEN).replace("/* THUMBNAIL */", template))

    def do_POST(self):
        global status
        if self.headers.get("X-Studio") != TOKEN:
            return self.send_error(403)
        try:
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.respond(self.action(data))
        except Exception as exc:
            self.respond({"error": str(exc)}, 400)

    def action(self, data):
        global status, completion_version, job_id, snapshot
        if self.path == "/state":
            with job_guard:
                return dict(status=status, events=list(events), busy=lock.locked(), completion=completion_version,
                            job=job_id, cancelling=lock.locked() and control.stopped.is_set())
        if self.path == "/snapshot":
            return snapshot
        if self.path == "/cancel":
            with job_guard:
                if lock.locked() and data.get("job")==job_id:
                    control.cancel()
            return {}
        if self.path == "/inputs":
            return inputs()
        if self.path == "/export-settings":
            return history.export_settings()
        if self.path == "/thumbnail-style":
            return thumbnail_presets.library(data)
        if self.path == "/cover":
            return s.cover(data["identifier"])
        if self.path == "/duration":
            return dict(seconds=s.duration(data.get("identifier"), data.get("files", [])), margin=s.PART_MARGIN)
        if self.path == "/projects":
            return projects.listing()
        if self.path == "/projects/import":
            return projects.save(data["text"])
        if self.path == "/projects/select":
            return projects.select(data["project"])
        if self.path == "/channels":
            return channels.listing(data["project"])
        if self.path == "/channels/add":
            return channels.connect(data["project"])
        if self.path == "/channels/remove":
            channels.remove(data["project"], data["id"])
            return {}
        if self.path == "/gemini/settings":
            if "key" in data:
                gemini.save(data["key"])
            if data.get("remove"):
                gemini.KEY_FILE.unlink(missing_ok=True)
            return dict(configured=gemini.configured(), saved=gemini.KEY_FILE.exists())
        if self.path == "/gemini/generate":
            return gemini.generate(data["title"], data["author"])
        if self.path == "/history":
            return history.entries()
        if self.path == "/recycle":
            with job_guard:
                if lock.locked():
                    raise ValueError("Wait for the current job to finish.")
                history.recycle(int(data["id"]))
            return {}
        if self.path == "/done":
            return [key for key in history.done() if not key.startswith("local:")]
        if self.path == "/duplicate":
            if data["mode"] == "upload":
                uploaded = {os.path.normcase(r["path"]) for r in history.entries() if r["youtube"]}
                return any(os.path.normcase(p) in uploaded for p in data["files"])
            return history.duplicate(data)
        if self.path == "/mark":
            if history.source(data) not in history.done():
                history.record(data, secrets.token_hex(12), state="Marked done")
                completion_version += 1
            return {}
        if self.path == "/undo":
            history.undo(data["source"])
            completion_version += 1
            return {}
        if self.path == "/search":
            return s.search(data["q"], data["order"], int(data["page"]), int(data["size"]))
        if self.path == "/pick":
            pattern = AUDIO if data["kind"] == "audio" else VIDEO
            if hasattr(self.server, "choose_files"):
                return self.server.choose_files(pattern)
            return json.loads(subprocess.check_output([sys.executable, __file__, pattern]))
        if self.path == "/open":
            folder = s.FINAL if data["folder"] == "final" else s.BOOKS
            folder.mkdir(exist_ok=True)
            os.startfile(folder)
            return {}
        if self.path != "/run" or data["mode"] not in ("upload", "create", "download"):
            raise ValueError("Unknown command")
        if data["mode"] == "upload" or (data["mode"] == "create" and data.get("upload")):
            if data.get("channel") not in {c["id"] for c in channels.listing(data["project"])}:
                raise ValueError("Select a connected YouTube channel before uploading.")
        with job_guard:
            if lock.locked():
                raise ValueError("A job is already running.")
            if data["mode"] == "create":
                resolution = data.setdefault("resolution", "720")
                profile = data.setdefault("profile", "balanced")
                s.validate_export(resolution, profile)
                history.export_settings(resolution, profile)
            lock.acquire()
            control.stopped.clear()
            events.clear()
            job_id = secrets.token_hex(12)
            snapshot = data
            status = "Running"
            threading.Thread(target=worker, args=(data,)).start()
        return {}


if __name__ == "__main__":
    if len(sys.argv) > 1:
        pick(sys.argv[1])
    else:
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            print("Audiobook Studio", url, "\nKeep this window open while processing.")
            webbrowser.open(url)
            server.serve_forever()
