import base64
import hashlib
import math
from functools import lru_cache
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import requests
import job_control as control
import threading
from contextlib import ExitStack
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from studio_paths import ROOT, RESOURCES, tool

FFMPEG = tool("ffmpeg")
FFPROBE = tool("ffprobe")
BOOKS = ROOT / "books"
FINAL = ROOT / "final"
BASE = "https://archive.org"
RATE = 44100
PART_MARGIN = 1
RESOLUTIONS = {"480": 854, "720": 1280, "1080": 1920, "2160": 3840}
# Frames per second, H.264 quality factor, mono/stereo AAC rates in kb/s.
PROFILES = {
    "high": (30, 19, 128, 160),
    "balanced": (30, 23, 96, 128),
    "compact": (15, 30, 64, 96),
    "still": (1, 22, 48, 48),
}


def validate_export(resolution, profile):
    if resolution not in RESOLUTIONS or profile not in PROFILES:
        raise ValueError("Choose a supported resolution and quality.")


def session():
    client = requests.Session()
    client.mount("https://", HTTPAdapter(max_retries=Retry(
        total=3, backoff_factor=.5, status_forcelist=[429, 500, 502, 503, 504])))
    return client


def natural(value):
    return [int(p) if p.isdigit() else p.casefold() for p in re.split(r"(\d+)", str(value))]


def safe(value):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip()[:72].rstrip(". ")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name):
        name = "_" + name
    return name or "Audiobook"


def label(value):
    return ", ".join(map(str, value)) if isinstance(value, list) else str(value or "")


def search(keyword, order="popular", page=1, size=10):
    if page < 1 or size not in (10, 25, 50):
        raise ValueError("Invalid page or page size.")
    sort = {"popular": "downloads desc", "newest": "publicdate desc"}[order]
    query = "collection:librivoxaudio AND mediatype:audio"
    for word in re.findall(r"\w+", keyword):
        query += f' AND (title:"{word}" OR creator:"{word}")'
    with session() as client:
        response = client.get(BASE + "/advancedsearch.php", params={
            "q": query, "fl[]": ["identifier", "title", "creator", "downloads", "publicdate"],
            "sort[]": [sort, "identifier asc"], "rows": size, "page": page, "output": "json"
        }, timeout=25)
        response.raise_for_status()
        result = response.json()["response"]
        return {"books": result["docs"], "total": result["numFound"], "start": result["start"]}


def chapters(files):
    choices = {}
    for item in files:
        name = item["name"]
        if not name.lower().endswith(".mp3") or item.get("private"):
            continue
        key = item.get("original") or name
        if key not in choices or item.get("source") == "original":
            choices[key] = item
    tracks = list(choices.values())
    if not tracks:
        raise ValueError("This edition has no accessible MP3s. Choose another edition.")
    numbered = all(re.match(r"\d+", str(x.get("track", ""))) for x in tracks)
    return sorted(tracks, key=lambda x: (
        int(re.match(r"\d+", str(x["track"]))[0]) if numbered else 0, natural(x["name"])))


@lru_cache(maxsize=12)
def archive_files(identifier):
    if not re.fullmatch(r"[\w.-]+", identifier) or identifier in (".", ".."):
        raise ValueError("Invalid recording.")
    res = requests.get(f"{BASE}/metadata/{identifier}", timeout=(8, 15))
    res.raise_for_status()
    data = res.json()
    if "librivoxaudio" not in data["metadata"]["collection"]:
        raise ValueError("This item is outside the LibriVox collection.")
    return data["files"]


# Cover and runtime requests start together when a recording is selected.
_metadata_locks = [threading.Lock() for _ in range(32)]


def recording_files(identifier):
    with _metadata_locks[hash(identifier) % len(_metadata_locks)]:
        return archive_files(identifier)


def seconds(value):
    total = 0
    for field in str(value).split(":"):
        total = total * 60 + float(field)
    if not math.isfinite(total) or total <= 0:
        raise ValueError("Missing duration")
    return total


def local_duration(path):
    source = Path(path)
    if not source.is_file():
        raise ValueError("Missing audio file")
    result = subprocess.check_output([
        FFPROBE, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", str(source.resolve())
    ], stderr=subprocess.DEVNULL, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return seconds(result.decode().strip())


def duration(identifier, files):
    if identifier:
        tracks = chapters(recording_files(identifier))
        return math.fsum(seconds(track.get("length")) for track in tracks)
    with ThreadPoolExecutor(max_workers=4) as pool:
        return math.fsum(pool.map(local_duration, files))


@lru_cache(maxsize=6)
def cover(identifier):
    if not re.fullmatch(r"[\w.-]+", identifier) or identifier in (".", ".."):
        raise ValueError("Invalid recording.")
    with requests.Session() as client:
        urls = []
        try:
            images = [f for f in recording_files(identifier) if f.get("source") == "original"
                      and f["name"].lower().endswith((".jpg", ".jpeg", ".png"))
                      and "thumb" not in f["name"].lower() and "spectrogram" not in f["name"].lower()
                      and int(f.get("size") or 0) <= 8000000]
            if images:
                best = max(images, key=lambda f: ("cover" in f["name"].lower(), int(f.get("size") or 0)))
                urls.append(f"{BASE}/download/{identifier}/{quote(best['name'])}")
        except (requests.RequestException, ValueError, KeyError):
            pass
        urls.append(f"{BASE}/services/img/{identifier}")
        for url in urls:
            try:
                with client.get(url, timeout=10, stream=True) as res:
                    res.raise_for_status()
                    image = res.raw.read(8000001, decode_content=True)
                    if len(image) <= 8000000 and image.startswith((b"\xff\xd8", b"\x89PNG")):
                        mime = "jpeg" if image[0] == 255 else "png"
                        return {"image": f"data:image/{mime};base64," + base64.b64encode(image).decode()}
            except (requests.RequestException, OSError):
                continue
    raise ValueError("No cover available. Choose a cover image.")


def download(book, report, root=BOOKS):
    identifier = book["identifier"]
    if not re.fullmatch(r"[\w.-]+", identifier) or identifier in (".", ".."):
        raise ValueError("Invalid Archive identifier")
    control.check()
    tracks = chapters(recording_files(identifier))
    folder = root / (safe(label(book["title"])) + " - " + safe(identifier)[:38])
    folder.mkdir(parents=True, exist_ok=True)
    paths = [folder / f"{i:04} - {safe(Path(track['name']).stem)[:48]}.mp3"
             for i, track in enumerate(tracks, 1)]
    local = threading.local()
    started = time.monotonic()
    guard = threading.Lock()
    transferred = completed = 0
    last = started

    def progress(amount=0, finished=False):
        nonlocal transferred, last, completed
        with guard:
            transferred += amount
            completed += int(finished)
            now = time.monotonic()
            if now-last >= 2 or completed == len(paths):
                last = now
                speed = transferred / max(.01, now-started) / 1048576
                report(f"Chapters {completed}/{len(paths)} · {speed:.1f} MiB/s")

    def fetch(pair):
        control.check()
        track, path = pair
        name = track["name"]
        size = int(track.get("size") or 0)
        checksum = track.get("md5")

        def valid(file):
            if not file.is_file() or not file.stat().st_size or (size and file.stat().st_size != size):
                return False
            if checksum:
                with file.open("rb") as stream:
                    return hashlib.file_digest(stream, "md5").hexdigest() == checksum
            return bool(size)

        if valid(path):
            report(f"Already saved · {path.name}")
            progress(finished=True)
            return
        if not hasattr(local, "client"):
            with guard:
                local.client = stack.enter_context(requests.Session())
        temp = path.with_suffix(".part")
        url = f"{BASE}/download/{identifier}/{quote(name)}"
        report(f"Downloading · {name}")
        for attempt in range(3):
            control.check()
            offset = temp.stat().st_size if temp.exists() and checksum else 0
            if size and offset >= size:
                offset = 0
            headers = {"Range": f"bytes={offset}-"} if offset else {}
            try:
                with local.client.get(url, headers=headers, stream=True, timeout=(8, 15)) as res:
                    res.raise_for_status()
                    append = offset and res.status_code == 206
                    if append and not res.headers.get("Content-Range","").startswith(f"bytes {offset}-"):
                        raise ValueError("Unexpected chapter range")
                    with temp.open("ab" if append else "wb") as out:
                        for block in res.iter_content(256 * 1024):
                            control.check()
                            out.write(block)
                            progress(len(block))
                control.check()
                if not valid(temp):
                    raise ValueError("Incomplete chapter")
                temp.replace(path)
                progress(finished=True)
                return
            except (requests.RequestException, ValueError) as exc:
                if attempt == 2:
                    raise ValueError(f"Could not verify {name}. Retry the download.") from exc
                control.stopped.wait(2 ** attempt)

    with ExitStack() as stack, ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(fetch, pair) for pair in zip(tracks, paths)]
        try:
            for future in jobs:
                future.result()
        finally:
            for future in jobs:
                future.cancel()
    return paths


def ff(*args):
    with control.process([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error",
                          "-y", *args], stderr=subprocess.PIPE) as proc:
        _, error = proc.communicate()
    if proc.returncode:
        raise RuntimeError(error.decode(errors="replace")[-650:])


def prepare_background(background, cache, report, resolution="720", profile="balanced"):
    validate_export(resolution, profile)
    width = RESOLUTIONS[resolution]
    fps, quality, _, _ = PROFILES[profile]
    source = Path(background).resolve(strict=True)
    stat = source.stat()
    identity = f"v3:{resolution}:{profile}:{source}:{stat.st_size}:{stat.st_mtime_ns}"
    digest = hashlib.sha256(identity.encode()).hexdigest()[:24]
    cache.mkdir(parents=True, exist_ok=True)
    scale = (f"scale={width}:{resolution}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
             f"pad={width}:{resolution}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p")
    if profile == "still":
        target = cache / f"{digest}-still.mp4"
        if target.is_file() and target.stat().st_size:
            report("Reusing cached still frame")
            return target
        # Encode one long, sparse loop so a detailed keyframe is written only once per two minutes.
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            image = Path(tmp) / "first.png"
            stage = Path(tmp) / "loop.mp4"
            report(f"Freezing the first frame at {resolution}p")
            ff("-abort_on", "empty_output", "-i", source, "-map", "0:v:0", "-vf", scale,
               "-frames:v", "1", "-update", "1", image)
            ff("-loop", "1", "-framerate", "1", "-i", image, "-t", "120", "-c:v", "libx264",
               "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", str(quality),
               "-bf", "0", "-g", "120", stage)
            stage.replace(target)
        return target
    peak = {"480": 2500, "720": 5000, "1080": 9000, "2160": 32000}[resolution]
    peak = int(peak * {"high": 1.5, "balanced": 1, "compact": .2}[profile])
    modes = [
        ("NVENC", ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr",
                   "-cq", str(quality), "-b:v", "0"]),
        ("CPU", ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(quality)]),
    ]
    for mode, _ in modes:
        target = cache / f"{digest}-{mode}.mp4"
        if target.is_file() and target.stat().st_size:
            report(f"Reusing cached {mode} background · no video encoding needed")
            return target
    filters = f"fps={fps},{scale}"
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        stage = Path(tmp) / "loop.mp4"
        for mode, options in modes:
            report(f"Preparing {resolution}p background · {mode}")
            try:
                ff("-abort_on", "empty_output", "-i", source, "-map", "0:v:0", "-an",
                   "-vf", filters, *options, "-maxrate", f"{peak}k", "-bufsize", f"{peak*2}k",
                   "-g", str(fps*8), "-bf", "0", stage)
            except RuntimeError as exc:
                if mode == "CPU":
                    raise
                report(f"NVIDIA encoding failed · retrying on CPU · {exc}")
                continue
            target = cache / f"{digest}-{mode}.mp4"
            stage.replace(target)
            report(f"Background encoded · {mode}")
            return target


def is_mono(path):
    if not shutil.which(FFPROBE):
        return False
    with control.process([FFPROBE, "-v", "error", "-select_streams", "a:0",
                            "-show_entries", "stream=channels", "-of", "csv=p=0", path],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE) as probe:
        output, _ = probe.communicate()
    return probe.returncode == 0 and output.strip() == b"1"


def decoded_audio(files, channels, report):
    # Decode a bounded group of inputs together. Normalize each before joining so
    # chapter boundaries use actual samples, including MP3 encoder delay trimming.
    layout = "mono" if channels == 1 else "stereo"
    for offset in range(0, len(files), 12):
        batch = files[offset:offset+12]
        report(f"Reading chapters {offset+1}–{offset+len(batch)} of {len(files)}")
        inputs = []
        filters = []
        for i, source in enumerate(batch):
            inputs.extend(["-i", source])
            filters.append(f"[{i}:a:0]aresample={RATE},aformat=sample_fmts=s16:channel_layouts={layout},"
                           f"asetpts=N/SR/TB[a{i}]")
        filters.append("".join(f"[a{i}]" for i in range(len(batch))) +
                       f"concat=n={len(batch)}:v=0:a=1[out]")
        with tempfile.TemporaryFile() as errors, control.process([
            FFMPEG, "-nostdin", "-v", "error", "-xerror", *inputs,
            "-filter_complex", ";".join(filters), "-map", "[out]", "-f", "s16le", "-"
        ], stdout=subprocess.PIPE, stderr=errors) as proc:
            try:
                while chunk := proc.stdout.read(262144):
                    yield chunk
                if proc.wait():
                    errors.seek(0)
                    raise RuntimeError(errors.read().decode(errors="replace")[-650:])
            finally:
                if proc.poll() is None:
                    proc.kill()


def encode_parts(files, audio, seconds, report, video, profile="balanced"):
    # Stream decoded samples into the encoder. Split before AAC encoding so an
    # arbitrarily long chapter can span parts without seeking or dropping samples.
    # Avoid encoding two identical channels for mono narration.
    channels = 1
    if profile != "still":
        with ThreadPoolExecutor(max_workers=4) as pool:
            channels = 1 if all(pool.map(is_mono, dict.fromkeys(files))) else 2
    bitrate = PROFILES[profile][channels + 1]
    bytes_per_second = RATE * channels * 2
    limit = int(seconds * bytes_per_second)
    chunks = decoded_audio(files, channels, report)
    try:
        chunk = next(chunks, b"")
        n = 0
        while chunk:
            n += 1
            report(f"Creating part {n} · {bitrate} kb/s {'mono' if channels == 1 else 'stereo'} audio")
            count = 0
            with tempfile.TemporaryFile() as errors, control.process([
                FFMPEG, "-nostdin", "-v", "error", "-y",
                "-f", "s16le", "-ar", str(RATE), "-ac", str(channels), "-i", "pipe:0",
                "-c:a", "aac", "-aac_coder", "fast", "-b:a", f"{bitrate}k", audio
            ], stdin=subprocess.PIPE, stderr=errors) as proc:
                try:
                    while chunk and count < limit:
                        if video.done():
                            video.result()
                        size = min(limit-count, len(chunk))
                        proc.stdin.write(chunk[:size])
                        count += size
                        chunk = chunk[size:]
                        if not chunk and count < limit:
                            chunk = next(chunks, b"")
                    proc.stdin.close()
                    if proc.wait():
                        raise BrokenPipeError()
                except BrokenPipeError:
                    errors.seek(0)
                    raise RuntimeError(errors.read().decode(errors="replace")[-650:] or "Audio encoding failed.") from None
                finally:
                    if proc.poll() is None:
                        proc.kill()
            if not chunk:
                chunk = next(chunks, b"")
            yield n, count / bytes_per_second, bool(chunk)
    finally:
        chunks.close()


def render(files, background, title, minutes, report, root=FINAL, on_part=None,
           resolution="720", profile="balanced"):
    validate_export(resolution, profile)
    if not 1 <= minutes <= 660 or not title.strip():
        raise ValueError("Enter a title and a limit between 1 and 660 minutes (11 hours).")
    if not shutil.which(FFMPEG):
        raise ValueError("Install FFmpeg and add it to PATH.")
    started = time.perf_counter()
    root.mkdir(parents=True, exist_ok=True)
    output = []
    cache = ROOT / "normalized_cache" if root == FINAL else root / "normalized_cache"
    with tempfile.TemporaryDirectory(dir=root) as tmp, ThreadPoolExecutor(max_workers=1) as pool:
        report(f"{resolution}p · {profile.capitalize()} · {PROFILES[profile][0]} fps")
        video = pool.submit(prepare_background, background, cache, report, resolution, profile)
        stage = Path(tmp) / "part.mp4"
        audio = Path(tmp) / "audio.m4a"
        parts = encode_parts(files, audio, minutes * 60 - PART_MARGIN, report, video, profile)
        try:
            for n, duration, has_more in parts:
                loop = video.result()
                report(f"Writing part {n} · {duration/60:.1f} minutes")
                # Explicit duration prevents stream-copy read-ahead from adding
                # silent frames past the end of each part.
                ff("-stream_loop", "-1", "-i", loop, "-i", audio,
                   "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-t", str(duration), stage)
                if not output:
                    dest = Path(tempfile.mkdtemp(prefix=safe(title) + " - ", dir=root))
                suffix = f" - Part {n}" if n > 1 or has_more else ""
                target = dest / f"{safe(title)}{suffix}.mp4"
                control.check()
                stage.replace(target)
                output.append(target)
                if on_part:
                    on_part(target)
                report(f"Saved {target} · {target.stat().st_size / 1_000_000:,.2f} MB")
        finally:
            parts.close()
    if not output:
        raise ValueError("No audio decoded.")
    report(f"Created {len(output)} video(s) in {time.perf_counter()-started:.1f} seconds")
    return output
