"""Exercise the actual GUI executable without browsing, uploading or using personal data."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave


def test(folder):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # Exercise a standalone copy, never the developer's live data folder.
        isolated = root / "Studio"
        isolated.mkdir()
        exe = isolated / "Audiobook Studio.exe"
        shutil.copy2(folder / exe.name, exe)
        shutil.copytree(folder / "_internal", isolated / "_internal")
        (root / "capture.py").write_text(
            "import sys, pathlib; pathlib.Path('url.txt').write_text(sys.argv[1])")
        browser = Path(sys.base_prefix) / "pythonw.exe"
        env = dict(os.environ, LOCALAPPDATA=tmp, USERPROFILE=tmp, APPDATA=tmp,
                   BROWSER=f'"{browser}" capture.py %s', PATH=os.environ["SystemRoot"] + r"\System32")
        env.pop("GEMINI_API_KEY", None)
        proc = subprocess.Popen([exe], cwd=root, env=env)
        try:
            for _ in range(200):
                if (root / "url.txt").exists():
                    break
                assert proc.poll() is None, "Studio exited during startup"
                time.sleep(.1)
            url = (root / "url.txt").read_text()
            html = urllib.request.urlopen(url, timeout=5).read().decode()
            assert "Thumbnail editor" in html and "/* STYLES */" not in html
            token = re.search(r"'X-Studio':'(\w+)'", html)[1]

            def post(path, **data):
                req = urllib.request.Request(url+path, json.dumps(data).encode(), {"X-Studio": token})
                return json.load(urllib.request.urlopen(req, timeout=20))

            assert not post("projects")["items"] and not post("history")
            assert not post("media", folder="final")["items"]
            books = Path(post("media", folder="books")["path"])
            sample = books / "Sample book"
            sample.mkdir()
            (sample / "01.mp3").write_bytes(b"sample")
            (sample / "02.mp3").write_bytes(b"sample")
            book, = post("media", folder="books")["items"]
            assert book["name"] == sample.name and book["count"] == 2 and book["size"] == 12
            assert not post("gemini/settings")["saved"]
            clip, = post("inputs")
            extra = books.parent / "input" / "Second background.MP4"
            shutil.copyfile(clip, extra)
            assert post("state", backgrounds=True)["backgrounds"] == [str(extra), clip]
            assert post("inputs") == [str(extra), clip]
            audio = root / "Test audio.wav"
            with wave.open(str(audio), "wb") as file:
                file.setparams((1, 2, 16000, 0, "NONE", ""))
                file.writeframes(bytes(16000 * 2 * 62))
            files = [str(audio)]
            assert post("duration", files=files)["seconds"] == 62
            assert post("export-settings") == {"resolution": "720", "profile": "balanced"}
            post("run", mode="create", files=files, background=clip,
                 title="Package test", minutes=1, upload=False, resolution="480", profile="compact")
            assert post("export-settings") == {"resolution": "480", "profile": "compact"}
            for _ in range(600):
                state = post("state")
                if not state["busy"]:
                    break
                time.sleep(.2)
            print(state, flush=True)
            assert state["status"] == "Complete"
            assert not (root / "AudiobookStudio").exists()
            videos = sorted((isolated / "Data/workspace/final").rglob("*.mp4"))
            assert [v.stem for v in videos] == ["Package test - Part 1", "Package test - Part 2"]
            assert len(post("history")) == 2
            exports = post("media", folder="final")["items"]
            assert sorted(item["name"] for item in exports) == [v.name for v in videos]
            for video in videos:
                info = subprocess.check_output([folder / "_internal/bin/ffprobe.exe", "-v", "error",
                    "-show_entries", "stream=codec_name,height,r_frame_rate:format=duration", "-of", "json", video])
                probe = json.loads(info)
                assert {s["codec_name"] for s in probe["streams"]} == {"aac", "h264"}
                stream = next(s for s in probe["streams"] if s["codec_name"] == "h264")
                assert stream["height"] == 480 and stream["r_frame_rate"] == "15/1"
                assert 0 < float(probe["format"]["duration"]) <= 60
        finally:
            if proc.poll() is None:
                subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                                f"(Get-Process -Id {proc.pid}).CloseMainWindow()"], timeout=8)
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            assert proc.returncode == 0, proc.returncode


if __name__ == "__main__":
    test(Path(sys.argv[1]).resolve())
