"""Cross-process proof for alias reuse, invalidation and recovery."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cineyml.analysis_cache import Cache, measure, session, trim
from cineyml.media import probe
from cineyml.project.data import ProjectError

WORKER = """
import sys,json
from pathlib import Path
from cineyml.analysis_cache import Cache,session
from cineyml.media import probe
root=Path(sys.argv[1])
with session(Cache(root,sys.argv[2])) as cache:
    for i in range(258):
        file=root/str(i%46) if i<46 else root/('alias'+str(i%46))
        assert probe(file).properties["audio_fps"]==48000
    print(json.dumps(cache.report()))
"""


class Facts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        self.root.mkdir()
        self.enterContext(patch.dict(os.environ, {"CINEYML_SCRATCH": tmp.name}))
        for i in range(46):
            self.write(i, i)
            (self.root / ("alias" + str(i))).hardlink_to(self.root / str(i))

    def write(self, i, sample):
        with wave.open(str(self.root / str(i)), "wb") as w:
            w.setparams((1, 2, 48000, 0, "NONE", ""))
            w.writeframes(bytes([sample, 0]) * 1024)

    def test_benchmark(self):
        for name, mode, n in [
            ("cold", "auto", 46),
            ("warm", "auto", 0),
            ("title", "auto", 0),
            ("replace", "auto", 1),
            ("refresh", "refresh", 46),
            ("off", "off", 46),
        ]:
            if name == "title":
                (self.root / "title").write_text("new title")
            if name == "replace":
                target = self.root / "0"
                before = target.stat()
                self.write(0, 77)
                os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
            row = json.loads(
                subprocess.check_output([sys.executable, "-c", WORKER, str(self.root), mode])
            )
            counts = row["operations"]["metadata"]
            print(name, counts["launches"], row["elapsed_ms"], flush=True)
            self.assertEqual(
                (counts["requests"], counts["unique"], counts["memory_hits"], counts["launches"]),
                (258, 46, 212, n),
            )

    def test_workers_damage_separate_parameters_and_limits(self):
        target = self.root / "3"
        with session(Cache(self.root)) as cache, ThreadPoolExecutor(4) as pool:
            self.assertEqual(len(list(pool.map(probe, [target] * 12))), 12)
            self.assertEqual(cache.stats["metadata"]["launches"], 1)
            for s in ["a:0", "v:0", "v:0"]:
                with target.open("rb") as f:
                    measure(f, "range", [s, 0, 9], lambda: 1)
            self.assertEqual(cache.stats["range"]["launches"], 2)
            for file in cache.path.glob("*.json"):
                file.write_bytes(b"{")
            (cache.path / "unfinished").touch()
        with session(Cache(self.root)) as cache:
            self.assertEqual(probe(target).kind, "audio")
            self.assertEqual(cache.stats["metadata"]["invalid"], 1)
            self.assertEqual(trim(cache.path, 0, dry=True)["removed"], 3)
            self.assertEqual(trim(cache.path, 0)["removed"], 3)
            self.assertTrue((cache.path / "unfinished").exists())
            target.unlink()
            with self.assertRaises(ProjectError):
                probe(target)
        cache.path.chmod(0o500)
        try:
            with session(Cache(self.root)) as other:
                self.assertTrue(other.warnings)
                self.assertEqual(probe(self.root / "4").kind, "audio")
        finally:
            cache.path.chmod(0o700)

    def test_failure_refresh_and_tool_change(self):
        f = self.root / "0"
        with session(Cache(self.root)) as shared:
            with patch(
                "cineyml.analysis_cache.NamedTemporaryFile", side_effect=OSError("disk full")
            ):
                probe(f)
                probe(f)
            self.assertTrue(shared.warnings)
            self.assertEqual(shared.stats["metadata"]["launches"], 1)
        with session(Cache(self.root)):
            probe(f)
        with (
            session(Cache(self.root)) as shared,
            patch.object(shared, "build", return_value="tool B"),
        ):
            probe(f)
            self.assertEqual(shared.stats["metadata"]["launches"], 1)
        f.write_bytes(b"broken")
        with session(Cache(self.root)) as shared:
            for _ in range(2):
                with self.assertRaises(ProjectError):
                    probe(f)
            self.assertEqual(shared.stats["metadata"]["launches"], 2)
