import base64
import hashlib
import json
import os
from collections import deque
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
from contextlib import ExitStack, contextmanager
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


@contextmanager
def downloading(book, report, root=BOOKS, on_complete=None):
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
            return completed == len(paths)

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
                return
            except (requests.RequestException, ValueError) as exc:
                if attempt == 2:
                    raise ValueError(f"Could not verify {name}. Retry the download.") from exc
                control.stopped.wait(2 ** attempt)

    with ExitStack() as stack, ThreadPoolExecutor(max_workers=4) as pool:
        def verified(pair):
            fetch(pair)
            if progress(finished=True) and on_complete:
                on_complete(folder)

        jobs = [pool.submit(verified, pair) for pair in zip(tracks, paths)]
        try:
            yield paths, jobs
            for future in jobs:
                future.result()
        finally:
            for future in jobs:
                future.cancel()


def download(book, report, root=BOOKS):
    with downloading(book, report, root) as (paths, _):
        return paths


def ff(*args):
    with control.process([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error",
                          "-y", *args], stderr=subprocess.PIPE) as proc:
        _, error = proc.communicate()
    if proc.returncode:
        raise RuntimeError(error.decode(errors="replace")[-650:])


_background_locks = [threading.Lock() for _ in range(32)]


def prepare_background(background, cache, report, resolution="720", profile="balanced"):
    key = (Path(background).resolve(), resolution, profile)
    with _background_locks[hash(key) % len(_background_locks)]:
        control.check()
        return _prepare_background(background, cache, report, resolution, profile)


def _prepare_background(background, cache, report, resolution, profile):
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


def audio_info(path):
    fields = "codec_name,profile,sample_rate,channels,bit_rate,duration,start_time"
    with control.process([FFPROBE, "-v", "error", "-select_streams", "a:0",
                          "-show_entries", "stream=" + fields, "-of", "json", path],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        output, _ = proc.communicate()
    if proc.returncode or not (streams := json.loads(output).get("streams")):
        raise ValueError(f"Cannot read audio from {Path(path).name}")
    return streams[0]


def copy_duration(path, info, profile, limit):
    # A single MP4-family AAC track has reliable timestamps and encoder delay.
    # Concatenating separate AAC tracks can introduce gaps at chapter joins.
    if Path(path).suffix.lower() not in {".mp4", ".m4a", ".m4b", ".mov"}:
        return None
    try:
        channels = int(info["channels"])
        duration = float(info["duration"])
        if (info["codec_name"] == "aac" and info["profile"] == "LC"
                and int(info["sample_rate"]) in (44100, 48000)
                and channels in (1, 2) and (profile != "still" or channels == 1)
                and abs(float(info["start_time"])) < .001 and 0 < duration <= limit
                and 0 < int(info["bit_rate"]) <= PROFILES[profile][channels + 1] * 1010):
            return duration
    except (KeyError, ValueError, TypeError):
        pass
    return None


def decoded_audio(files, channels, report, downloads=None):
    # Decode a bounded group of inputs together. Normalize each before joining so
    # chapter boundaries use actual samples, including MP3 encoder delay trimming.
    layout = "mono" if channels == 1 else "stereo"
    offset = 0
    while offset < len(files):
        end = min(offset+12, len(files))
        if downloads:
            downloads[offset].result()
            for index in range(offset+1, end):
                if not downloads[index].done():
                    end = index
                    break
                downloads[index].result()
        batch = files[offset:end]
        report(f"Reading chapters {offset+1}–{offset+len(batch)} of {len(files)}")
        offset = end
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


# FFmpeg's native AAC-LC encoder consumes 1024 samples per packet and has
# one packet of delay. Cut only at packet boundaries, with context on both sides.
AAC_FRAME = 1024
BLOCK_FRAMES = 5120
WORKERS = max(1, min(4, (os.cpu_count() or 2) // 2))


def encode_block(pcm, channels, bitrate, preroll, frames):
    with control.process([FFMPEG, "-nostdin", "-v", "error", "-f", "s16le",
                          "-ar", str(RATE), "-ac", str(channels), "-i", "pipe:0",
                          "-c:a", "aac", "-aac_coder", "fast", "-b:a", f"{bitrate}k",
                          "-f", "adts", "pipe:1"], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        encoded, errors = proc.communicate(pcm)
    if proc.returncode:
        raise RuntimeError(errors.decode(errors="replace")[-650:] or "Audio encoding failed.")
    # Preserve the first priming packet for the MP4 edit list. Later blocks
    # discard their own priming and warm-up packets to avoid gaps at joins.
    start = pos = 0
    skip = 1 + preroll if preroll else 0
    for i in range(1 + preroll + frames):
        if i == skip:
            start = pos
        if pos+7 > len(encoded) or encoded[pos] != 255 or encoded[pos+1] & 0xf6 != 0xf0:
            raise RuntimeError("Invalid AAC frame from FFmpeg.")
        length = ((encoded[pos+3] & 3) << 11) | (encoded[pos+4] << 3) | (encoded[pos+5] >> 5)
        if length < 7 or pos + length > len(encoded):
            raise RuntimeError("Incomplete AAC frame from FFmpeg.")
        pos += length
    return encoded[start:pos]


def encode_parts(files, audio, seconds, report, video, profile, channels, downloads=None):
    bitrate = PROFILES[profile][channels + 1]
    frame_bytes = AAC_FRAME * channels * 2
    block = BLOCK_FRAMES * frame_bytes
    context = 2 * frame_bytes
    limit = int(seconds * RATE) * channels * 2
    chunks = decoded_audio(files, channels, report, downloads)
    buffer = bytearray()
    eof = False
    def fill(size):
        nonlocal eof
        while len(buffer) < size and not eof:
            control.check()
            if video.done():
                video.result()
            chunk = next(chunks, None)
            if chunk is None:
                eof = True
            else:
                buffer.extend(chunk)

    try:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            fill(1)
            n = 0
            while buffer:
                n += 1
                report(f"Part {n} · {bitrate} kb/s AAC · up to {WORKERS} parallel encoders")
                count = 0
                before = b""
                pending = deque()
                with audio.open("wb") as out:
                    while count < limit and (buffer or not eof):
                        capacity = min(block, limit-count)
                        fill(min(capacity+context, limit-count))
                        size = min(capacity, len(buffer))
                        if not size:
                            break
                        if len(pending) >= WORKERS:
                            out.write(pending.popleft().result())
                        pcm = before + bytes(memoryview(buffer)[:min(size+context,limit-count)])
                        pending.append(pool.submit(encode_block, pcm, channels, bitrate,
                                                   len(before)//frame_bytes, math.ceil(size/frame_bytes)))
                        del pcm
                        before = bytes(buffer[max(0,size-context):size])
                        del buffer[:size]
                        count += size
                    while pending:
                        out.write(pending.popleft().result())
                fill(1)
                yield n, count / (RATE * channels * 2), bool(buffer)
    finally:
        chunks.close()


def audio_parts(files, audio, limit, report, video, profile, downloads):
    def inspect(index, jobs):
        if jobs:
            jobs[index].result()
        return audio_info(files[index])

    with ThreadPoolExecutor(max_workers=4) as pool:
        probes = [pool.submit(inspect, i, downloads) for i in range(len(files))]
        first = probes[0].result()
        if len(files) == 1:
            duration = copy_duration(files[0], first, profile, limit)
            if duration:
                report("Copying compatible AAC audio without re-encoding")
                yield 1, duration, False, files[0]
                return

        def layout():
            return 1 if profile == "still" or all(p.result()["channels"] == 1 for p in probes) else 2

        if downloads:
            # Begin immediately. Check the layout of later chapters before publishing
            # the first part so a mixed recording never loses stereo information.
            channels = 1 if profile == "still" or first["channels"] == 1 else 2
        else:
            channels = layout()
        while True:
            parts = encode_parts(files, audio, limit, report, video, profile, channels, downloads)
            try:
                for n, duration, more in parts:
                    if downloads:
                        for job in downloads:
                            job.result()
                        downloads = None
                        if channels != layout():
                            channels = 2
                            report("Mixed channel layouts · restarting audio in stereo")
                            break
                    yield n, duration, more, audio
                else:
                    return
            finally:
                parts.close()


def render(files, background, title, minutes, report, root=FINAL, on_part=None,
           resolution="720", profile="balanced", downloads=None):
    validate_export(resolution, profile)
    if not files:
        raise ValueError("Select an audio file.")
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
        audio = Path(tmp) / "audio.aac"
        parts = audio_parts(files, audio, minutes * 60 - PART_MARGIN, report, video, profile, downloads)
        try:
            for n, duration, has_more, track in parts:
                loop = video.result()
                report(f"Writing part {n} · {duration/60:.1f} minutes")
                # Explicit duration prevents stream-copy read-ahead from adding
                # silent frames past the end of each part.
                audio_input, filters = [], []
                if track == audio:
                    audio_input = ["-itsoffset", str(-AAC_FRAME / RATE), "-f", "aac"]
                    # ADTS carries whole frames. Trim the final packet's duration
                    # to the real sample count in the MP4 timeline.
                    samples = round(duration * RATE)
                    last = math.ceil(samples / AAC_FRAME)
                    tail = samples % AAC_FRAME or AAC_FRAME
                    filters = ["-bsf:a", "aac_adtstoasc,setts=duration="
                               f"'if(eq(N,{last}),DURATION*{tail}/{AAC_FRAME},DURATION)'"]
                ff("-stream_loop", "-1", "-i", loop, *audio_input, "-i", track,
                   "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
                   "-c", "copy", *filters, "-t", str(duration), stage)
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
