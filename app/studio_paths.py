import os
import sys
from pathlib import Path

RESOURCES = Path(__file__).resolve().parent
PACKAGED = getattr(sys, "frozen", False)
ROOT = (Path(os.environ["LOCALAPPDATA"]) / "AudiobookStudio" / "workspace"
        if PACKAGED else RESOURCES)


def tool(name):
    return str(RESOURCES / "bin" / (name + ".exe")) if PACKAGED else name
