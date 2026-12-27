"""Build with 64-bit Python in a dedicated virtual environment."""
from importlib import metadata
from pathlib import Path
import math
import random
import shutil
import subprocess
import sys
import zipfile

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
APP = HERE.parent
BUILD = APP / "build"
RELEASE = APP.parent / "release"
NAME = "Audiobook Studio"
DIST = RELEASE / NAME
FF = Path(shutil.which("ffmpeg.exe") or "").resolve()


def assets():
    icon = Image.new("RGBA", (256, 256))
    pen = ImageDraw.Draw(icon)
    pen.rounded_rectangle((0, 0, 255, 255), radius=52, fill="#152239")
    pen.line([(34, 68), (34, 186), (128, 214), (222, 186), (222, 68)], "#fff4dc", 14)
    for x, y in enumerate([98, 66, 38, 66, 98]):
        left = 64 + x * 28
        pen.rounded_rectangle((left, y, left + 15, 172 - abs(2-x)*10), 7, "#ffce77")
    icon.save(BUILD / "studio.ico")

    sky = Image.linear_gradient("L").resize((1280, 720))
    scene = Image.new("RGB", sky.size, "#0a122d")
    scene.paste("#995e7a", (0, 0, *sky.size), sky)
    pen = ImageDraw.Draw(scene)
    rng = random.Random(92)
    for _ in range(420):
        x, y = rng.randrange(1280), rng.randrange(465)
        pen.ellipse((x, y, x+1, y+1), fill="#dac4b6")
    pen.ellipse((809, 165, 991, 347), fill="#ffdfae")
    for i, color in enumerate(["#624562", "#443858", "#282746", "#131c34", "#0b1226"]):
        ridge = [(x, 410+i*63+65*math.sin(x/170+i*2)+20*math.sin(x/51+i)+rng.uniform(-4,4))
                 for x in range(1281)]
        pen.polygon([(0,720), *ridge, (1280,720)], color)
    scene.save(BUILD / "sky.png")
    subprocess.run([FF, "-loglevel", "error", "-y", "-loop", "1", "-i", BUILD / "sky.png",
                    "-t", "8", "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    BUILD / "Midnight.mp4"], check=True)


def freeze():
    if (DIST / "Data").exists():
        raise RuntimeError("Data found in the build output. Move it outside the release folder before rebuilding.")
    assets()
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--onedir",
           "--noupx", "--name", NAME, "--icon", BUILD / "studio.ico",
           "--distpath", RELEASE, "--workpath", BUILD / "work", "--specpath", BUILD,
           "--collect-data", "googleapiclient", "--exclude-module", "PIL"]
    for path in [APP / "studio.html", APP / "studio.css", APP / "thumbnail.js",
                 BUILD / "studio.ico", BUILD / "Midnight.mp4"]:
        cmd.extend(["--add-data", f"{path};."])
    subprocess.run([*cmd, APP / "desktop.py"], check=True, cwd=APP)
    tools = DIST / "_internal" / "bin"
    tools.mkdir(exist_ok=True)
    notices = DIST / "Licenses"
    notices.mkdir(exist_ok=True)
    for name in ("ffmpeg.exe", "ffprobe.exe"):
        shutil.copy2(FF.with_name(name), tools)
    for name in ("LICENSE", "README.txt"):
        shutil.copy2(FF.parent.parent / name, notices / ("FFmpeg-" + name + (".txt" if name=="LICENSE" else "")))
    shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", notices / "Python.txt")
    for dist in metadata.distributions():
        if dist.name.lower() in {"pip", "pillow", "pefile", "altgraph", "pyinstaller-hooks-contrib"}:
            continue
        for file in dist.files or ():
            if ".dist-info" in str(file) and file.name.lower().startswith(("license", "copying", "notice")):
                shutil.copyfile(file.locate(), notices / f"{dist.name}-{file.name}")
    shutil.copy2(HERE / "Readme.txt", DIST)


def package():
    if (DIST / "Data").exists():
        raise RuntimeError("Refusing to package user data.")
    files = sorted(p for p in DIST.rglob("*") if p.is_file())
    assert (DIST / "Audiobook Studio.exe") in files
    for p in files:
        if p.suffix.lower() in {".sqlite3", ".db", ".key", ".mp3", ".env"} or p.name.lower().startswith(
                ("client_secret", "token.json")):
            raise ValueError(f"Unexpected private file: {p}")
    with zipfile.ZipFile(RELEASE / "AudiobookStudio-Windows-x64.zip", "w",
                         zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        for path in files:
            archive.write(path, path.relative_to(RELEASE))
    compiler = shutil.which("ISCC.exe") or BUILD / "inno" / "ISCC.exe"
    subprocess.run([compiler, "/Qp", HERE / "setup.iss"], check=True)


if __name__ == "__main__":
    BUILD.mkdir(exist_ok=True)
    if "--package-only" not in sys.argv:
        freeze()
    if "--freeze-only" not in sys.argv:
        package()
