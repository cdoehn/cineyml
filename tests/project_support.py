"""Kurzlebige Filmprojekte ohne credentials, Netzwerk oder eingecheckte Medien."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from cineyml.project.create import create
from cineyml.project.data import load_yaml, write_yaml


class FilmCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = create(str(self.base / "Mein Film"), portable=False)

    def cli(self, *args, cwd=None, success=True, env=None):
        result = subprocess.run(
            ["cineyml", *args],
            cwd=cwd or self.root,
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )
        self.assertNotIn("Traceback", result.stderr)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("Error", result.stderr)
        return result.stdout if success else result.stderr

    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        return subprocess.check_output(["git", *args], cwd=self.root, env=env, text=True)

    def put(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        write_yaml(path, value)

    def get(self, name="cineyml.yml"):
        return load_yaml(self.root / name, name).value

    def video(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:size=64x64:rate=25:duration=1",
                "-c:v",
                "libx264",
                "-f",
                "mp4",
                path,
            ],
            timeout=20,
            check=True,
        )
        return path
