"""Abnahmen für 1.0-01 im installierten Paket, außerhalb des Quellbaums."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from importlib.metadata import metadata, version
from pathlib import Path
from unittest.mock import patch

from cineyml.runtime import probe


class InstalledCLI(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.executable = shutil.which("cineyml")
        self.assertIsNotNone(
            self.executable, "Installiere zuerst das Paket mit python -m pip install ."
        )

    def cli(self, *args, path=None):
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        if path is not None:
            env["PATH"] = str(path)
        return subprocess.run(
            [self.executable, *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
            cwd=self.folder,
            env=env,
        )

    def test_package_and_console_version_agree(self):
        self.assertEqual(
            set(metadata("cineyml")["Requires-Python"].split(",")), {">=3.14", "<3.15"}
        )
        result = self.cli("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), f"cineyml {version('cineyml')}")

    def test_help_in_empty_folder_needs_no_tools_or_project(self):
        for args in (["--help"], ["-h"], ["doctor", "--help"], ["doctor", "-h"]):
            with self.subTest(args=args):
                result = self.cli(*args, path=self.folder)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Usage", result.stdout)
                self.assertIn("Options", result.stdout)
                self.assertIn("doctor", result.stdout)
                self.assertIn("--json" if args[0] == "doctor" else "--version", result.stdout)
                self.assertNotIn("usage:", result.stdout)
                self.assertEqual(result.stderr, "")
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_invalid_arguments_are_not_echoed(self):
        for args in (
            [],
            ["gibtsnicht"],
            ["--token=privat"],
            ["doctor", "privat"],
            ["doctor", "--js"],
        ):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("Error", result.stderr)
                self.assertIn("--help", result.stderr)
                self.assertNotIn("privat", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    @patch.dict(os.environ, {"LANGUAGE": "de", "LC_ALL": "de_DE.UTF-8"})
    def test_missing_tools_are_reported_separately(self):
        result = self.cli("doctor", path=self.folder)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.count("not found in PATH"), 2)
        result = self.cli("doctor", "--json", path=self.folder)
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual(report["ffmpeg"], {"status": "missing", "version": None})
        self.assertEqual(report["ffprobe"], report["ffmpeg"])

    def test_invalid_tool_does_not_hide_healthy_tool_or_leak_output(self):
        for name, response in (
            ("ffmpeg", "vertraulich"),
            ("ffprobe", "ffprobe version 8.0.1"),
        ):
            program = self.folder / name
            program.write_text(f'#!/bin/sh\n[ "$1" = "-version" ] || exit 7\necho "{response}"\n')
            program.chmod(0o700)
        result = self.cli("doctor", "--json", path=self.folder)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("vertraulich", result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["ffmpeg"]["status"], "failed")
        self.assertEqual(report["ffprobe"], {"status": "ok", "version": "8.0.1"})

    def test_ubuntu_media_tools(self):
        result = self.cli("doctor")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for tool in ("Python", "ffmpeg", "ffprobe"):
            self.assertIn(tool, result.stdout)
        result = self.cli("doctor", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["ok"])
        self.assertEqual(report["python"], sys.version.split()[0])
        for tool in ("ffmpeg", "ffprobe"):
            self.assertEqual(report[tool]["status"], "ok")
            self.assertTrue(report[tool]["version"])
        self.assertEqual(list(self.folder.iterdir()), [])


class ProbeFailures(unittest.TestCase):
    @patch("cineyml.runtime.shutil.which", return_value="/usr/bin/ffmpeg")
    def test_unavailable_version(self, which):
        for error, status in (
            (PermissionError(), "failed"),
            (subprocess.TimeoutExpired("ffmpeg", 5), "timeout"),
        ):
            with (
                self.subTest(status=status),
                patch("cineyml.runtime.subprocess.run", side_effect=error),
            ):
                self.assertEqual(probe("ffmpeg").status, status)

    def test_failed_process_with_plausible_output(self):
        failure = subprocess.CompletedProcess("ffmpeg", 1, stdout=b"ffmpeg version 8.0.1\n")
        with (
            patch("cineyml.runtime.shutil.which", return_value="/usr/bin/ffmpeg"),
            patch("cineyml.runtime.subprocess.run", return_value=failure),
        ):
            self.assertEqual(probe("ffmpeg").status, "failed")
