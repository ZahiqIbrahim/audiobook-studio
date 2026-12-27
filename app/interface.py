import base64
import filecmp
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import studio as s
import history
import gemini
import channels
import projects
import thumbnail_presets
import job_control as control
from studio_paths import DATA, PACKAGED

TOKEN = secrets.token_hex(24)
events = deque(maxlen=120)
lock = threading.Lock()
status = "Ready"
completion_version = 0
job_id = ""
snapshot = {}
job_guard = threading.Lock()
VIDEO = "*.mp4 *.mov *.mkv *.avi *.webm"
VIDEO_TYPES = {pattern[1:] for pattern in VIDEO.split()}
INPUT = DATA / "workspace" / "input"
AUDIO = "*.mp3 *.wav *.m4a *.m4b *.flac *.ogg *.aac"
warm_pool = ThreadPoolExecutor(max_workers=1)
warming = set()


def warm_background(key):
    path, resolution, profile = key
    try:
        if not lock.locked():
            s.prepare_background(path, s.ROOT / "normalized_cache", lambda _: None, resolution, profile)
    except (OSError, RuntimeError, ValueError, control.Cancelled):
        # Files may still be copying. The normal render retries and reports errors.
        pass
    finally:
        with job_guard:
            warming.discard(key)


def queue_backgrounds(data):
    resolution, profile = data["resolution"], data["profile"]
    s.validate_export(resolution, profile)
    available = set(inputs())
    with job_guard:
        if lock.locked():
            return {}
        for path in data["paths"]:
            key = (path, resolution, profile)
            if path in available and key not in warming:
                warming.add(key)
                warm_pool.submit(warm_background, key)
    return {}


def pick(pattern):
    import tkinter as tk
    from tkinter import filedialog
    window = tk.Tk()
    window.withdraw()
    window.attributes("-topmost", True)
    paths = filedialog.askopenfilenames(parent=window, filetypes=[("Media", pattern)])
    print(json.dumps(sorted(paths, key=s.natural)))


def inputs():
    folders = [INPUT] if PACKAGED else [INPUT, s.ROOT / "input"]
    clips = [p for folder in folders for p in folder.glob("*")
             if p.suffix.lower() in VIDEO_TYPES and p.is_file()]
    clips.sort(key=lambda p: s.natural(p.name))
    default = s.RESOURCES / "Midnight.mp4"
    if not PACKAGED and not default.is_file():
        default = s.RESOURCES / "build" / "Midnight.mp4"
    if default.is_file():
        clips.append(default)
    return list(map(str, clips))


def import_background(file):
    source = Path(file)
    if source.suffix.lower() not in VIDEO_TYPES or not source.is_file():
        raise ValueError("Choose an MP4, MOV, MKV, AVI or WebM video.")
    if str(source) in inputs():
        return str(source)
    INPUT.mkdir(parents=True, exist_ok=True)
    target = INPUT / source.name
    index = 1
    while target.exists():
        if target.is_file() and filecmp.cmp(source, target, shallow=False):
            return str(target)
        index += 1
        target = INPUT / f"{source.stem} ({index}){source.suffix}"
    # Publish only complete copies. Windows rename refuses to overwrite a concurrent import.
    with tempfile.TemporaryDirectory(dir=INPUT) as tmp:
        stage = Path(tmp) / "copy"
        shutil.copyfile(source, stage)
        stage.rename(target)
    return str(target)


def saved_media(data, listing=False):
    folder = data.get("folder")
    if folder not in ("books", "final"):
        raise ValueError("Unknown media folder.")
    root = s.BOOKS if folder == "books" else s.FINAL
    root.mkdir(parents=True, exist_ok=True)
    action = data.get("action", "open")
    if not listing and action == "open":
        os.startfile(root)
        return {}

    # Match against actual Studio files. Never pass a path from the browser to Windows.
    items = []
    suffix = ".mp3" if folder == "books" else ".mp4"
    def media(directory):
        for path in directory.iterdir():
            if directory.name.startswith("tmp") and path.name == "part.mp4":
                continue  # FFmpeg's temporary output is not ready for playback.
            if path.suffix.lower() == suffix and not path.is_symlink() and path.is_file():
                yield path

    def add(path, count, size, modified):
        items.append(dict(id=str(path.relative_to(root)), name=path.name,
                          count=count, size=size, modified=modified))

    for directory in [root, *root.iterdir()]:
        if directory.is_symlink() or directory.is_junction() or not directory.is_dir():
            continue
        if directory != root and directory.name == "normalized_cache":
            continue
        try:
            files = [(p, p.stat()) for p in media(directory)]
        except FileNotFoundError:
            continue
        if folder == "books" and directory != root and files:
            add(directory, len(files), sum(st.st_size for _, st in files),
                max(st.st_mtime for _, st in files))
        else:
            for path, stat in files:
                add(path, 1, stat.st_size, stat.st_mtime)
    if listing:
        return dict(path=str(root), items=sorted(items, key=lambda item: -item["modified"]))
    item = next((row for row in items if row["id"] == data.get("id")), None)
    if not item:
        raise ValueError("This item is no longer available. Refresh the list.")
    path = root / item["id"]
    if action == "play" and folder == "final":
        os.startfile(path)
    elif action == "show":
        if path.is_dir():
            os.startfile(path)
        else:
            subprocess.Popen([str(Path(os.environ["SystemRoot"]) / "explorer.exe"), "/select,", str(path)])
    else:
        raise ValueError("Unknown file action.")
    return {}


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
        def downloaded(folder):
            global completion_version
            control.check()
            history.record(data, job, folder, "Downloaded", title=s.label(data["book"]["title"]))
            completion_version += 1
            report(f"Book saved in {folder}")

        def saved(path):
            history.record(data, job, path)
            if thumbnail:
                path.with_suffix(".jpg").write_bytes(thumbnail)
                report(f"Thumbnail saved · {path.with_suffix('.jpg').name}")

        with ExitStack() as stack:
            downloads = None
            if data.get("book"):
                report("Checking LibriVox chapter list…")
                paths, downloads = stack.enter_context(s.downloading(data["book"], report, on_complete=downloaded))
            if not paths:
                raise ValueError("Select an audiobook or local files first.")
            if data["mode"] == "create":
                control.check()
                paths = s.render(paths, data["background"], title, int(data["minutes"]), report,
                                 on_part=saved, resolution=data["resolution"], profile=data["profile"],
                                 downloads=downloads)
        if data["mode"] == "create":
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
            control.stopped.clear()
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
            backgrounds = inputs() if data.get("backgrounds") else None
            with job_guard:
                return dict(status=status, events=list(events), busy=lock.locked(), completion=completion_version, backgrounds=backgrounds,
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
        if self.path == "/prepare":
            return queue_backgrounds(data)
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
                paths = self.server.choose_files(pattern)
            else:
                paths = json.loads(subprocess.check_output([sys.executable, __file__, pattern]))
            if data["kind"] == "background":
                return [import_background(path) for path in paths]
            return paths
        if self.path in ("/media", "/open"):
            return saved_media(data, listing=self.path == "/media")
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
