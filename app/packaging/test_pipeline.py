"""Offline regression tests for parallel audio, download overlap and cache reuse."""
from pathlib import Path
from unittest.mock import patch
import hashlib
import subprocess
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import studio as s


class PipelineTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.addCleanup(s.control.stopped.clear)
        self.root = Path(work.name)
        self.bg = self.root / "video.mp4"
        s.ff("-f", "lavfi", "-i", "color=blue:s=320x180:d=2", self.bg)
        self.log = []

    def render(self, files, **options):
        return s.render(files, self.bg, "Example", 1, self.log.append, self.root, **options)

    def test_copy_and_profile(self):
        audio = self.root / "speech.m4a"
        s.ff("-f", "lavfi", "-i", "sine=duration=7", "-b:a", "80k", audio)
        def packets(file):
            return subprocess.check_output([s.FFMPEG, "-v", "error", "-i", file,
                                            "-map", "0:a", "-c:a", "copy", "-f", "adts", "-"])
        output, = self.render([audio])
        self.assertEqual(packets(audio), packets(output))
        self.assertIsNone(s.copy_duration(audio, s.audio_info(audio), "still", 59))
        self.assertIsNone(s.copy_duration(audio, s.audio_info(audio), "balanced", 5))

    def test_parts_and_cache(self):
        audio = self.root / "speech.wav"
        s.ff("-f", "lavfi", "-i", "sine=duration=62.125", audio)
        s.prepare_background(self.bg, self.root / "normalized_cache", self.log.append)
        with patch.object(s, "BLOCK_FRAMES", 512):
            first, second = self.render([audio])
        self.assertTrue(any("Reusing cached" in line for line in self.log))
        for file, expected in [(first, 59), (second, 3.125)]:
            self.assertAlmostEqual(float(s.audio_info(file)["duration"]), expected, places=3)
            self.assertLessEqual(s.local_duration(file), 60)

    def test_verified_chapters_overlap(self):
        audio = self.root / "sample.mp3"
        s.ff("-f", "lavfi", "-i", "sine=duration=6", audio)
        payload = audio.read_bytes()
        tracks = [dict(name=f"{i}.mp3", size=len(payload), md5=hashlib.md5(payload).hexdigest())
                  for i in (1, 2)]
        encoding = threading.Event()
        real_encode = s.encode_block
        def encode(*args):
            encoding.set()
            return real_encode(*args)

        class Response:
            def __init__(self, url):
                self.url = url
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def raise_for_status(self):
                pass
            def iter_content(self, size):
                if self.url.endswith("2.mp3") and not encoding.wait(10):
                    raise AssertionError("No audio processing before the last download")
                yield payload

        saved = []
        with (patch.object(s, "recording_files", return_value=tracks),
              patch.object(s.requests.Session, "get", side_effect=lambda url, **kw: Response(url)),
              patch.object(s, "encode_block", encode), patch.object(s, "BLOCK_FRAMES", 128),
              s.downloading(dict(identifier="test", title="Book"), self.log.append, self.root,
                           on_complete=saved.append) as (files, jobs)):
            output, = self.render(files, downloads=jobs)
        self.assertEqual(saved, [files[0].parent])
        self.assertAlmostEqual(float(s.audio_info(output)["duration"]), 12, places=3)

    def test_cancel(self):
        audio = self.root / "speech.wav"
        s.ff("-f", "lavfi", "-i", "sine=duration=5", audio)
        def stop(*args):
            s.control.cancel()
            s.control.check()
        with patch.object(s, "encode_block", stop), self.assertRaises(s.control.Cancelled):
            self.render([audio])
        self.assertFalse(list(self.root.glob("Example*")))
        self.assertFalse(s.control._children)


if __name__ == "__main__":
    unittest.main()
