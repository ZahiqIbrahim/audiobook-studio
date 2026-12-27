"""Check the Git index, including files added with --force. Never print matched text."""
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SIGNATURES = {
    "Google credential": r"AIza[\w-]{30,}|GOCSPX-[\w-]{12,}|ya29\.[\w.-]{12,}|1//[\w-]{20,}|[\w-]{12,}\.apps\.googleusercontent\.com",
    "access key": r"gh[pousr]_[\w]{25,}|github_pat_[\w]{24,}|AKIA[A-Z0-9]{16}|sk-[\w-]{24,}",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "credential literal": r"""(?i)["']?(?:api_key|gemini_api_key|client_secret|refresh_token|access_token|password|authorization)["']?\s*[:=]\s*["'][^"'\r\n]{8,}["']""",
    "email address": r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
    "local path": r"(?i)[a-z]:[\\/]+(?:users|documents and settings)[\\/]|/[h]ome/[^/]+/",
    "embedded binary or token": r"[a-zA-Z0-9+/_=-]{100,}",
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def main():
    # Use the last committed list so a newly staged ignore change cannot silently
    # approve more files. The initial commit is reviewed against its staged list.
    ref = "HEAD" if subprocess.run(["git", "rev-parse", "--verify", "--quiet", "HEAD"],
                                   cwd=ROOT, stdout=subprocess.DEVNULL).returncode == 0 else ""
    rules = git("show", ref + ":.gitignore").decode().splitlines()
    allowed = {line[2:] for line in rules if line.startswith("!/") and not line.endswith("/")}
    failed = False
    entries = git("ls-files", "--stage", "-z").decode().split("\0")
    for entry in filter(None, entries):
        meta, path = entry.split("\t", 1)
        mode, oid, stage = meta.split()
        if path not in allowed or mode not in ("100644", "100755") or stage != "0":
            print("Unexpected file or mode in index. Review git status.")
            failed = True
            continue
        raw = git("cat-file", "blob", oid)
        if len(raw) > 512000 or b"\0" in raw:
            print(path, "unexpected binary or large file")
            failed = True
            continue
        for number, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
            for label, regex in SIGNATURES.items():
                if re.search(regex, line):
                    print(path, number, label)
                    failed = True
    if not failed:
        print("Checked staged source paths and credential patterns.")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
