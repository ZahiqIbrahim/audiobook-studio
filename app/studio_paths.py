import sys
from pathlib import Path

RESOURCES = Path(__file__).resolve().parent
PACKAGED = getattr(sys, "frozen", False)
HOME = Path(sys.executable).resolve().parent if PACKAGED else RESOURCES.parent
# Development builds are replaceable. Keep user files outside release/ on rebuild.
if PACKAGED and HOME.parent.name == "release" and (HOME.parent.parent / "app" / "studio_paths.py").is_file():
    HOME = HOME.parent.parent
DATA = HOME / "Data"
ROOT = DATA / "workspace" if PACKAGED else RESOURCES


def tool(name):
    return str(RESOURCES / "bin" / (name + ".exe")) if PACKAGED else name
