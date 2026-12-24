"""Projektwahl, Pfadgrenzen, Metadaten und atomare Schreibvorgänge."""

import os
import shutil
import subprocess
from unittest.mock import patch

from project_support import FilmCase

from cineyml.project.data import ProjectError, load_yaml, write_yaml
from cineyml.project.loader import open_project


class ProjectTests(FilmCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=str(self.base / "private")))
        self.put_config()

    def put_config(self):
        folder = self.base / "private/cineyml"
        folder.mkdir(parents=True)
        write_yaml(
            folder / "config.yml",
            {
                "media_servers": {
                    "studio": {
                        "host": "studio",
                        "volumes": {"home": {"id": "fixture", "root": "/library"}},
                    }
                }
            },
        )

    def test_create_in_existing_empty_working_directory(self):
        target = self.base / "Noch ein Film"
        target.mkdir()
        inode = target.stat().st_ino
        self.cli("init", ".", cwd=target)
        self.assertEqual(target.stat().st_ino, inode)
        self.assertIn("empty", self.cli("validate", cwd=target))
        self.assertEqual(open_project(str(target)).manifest["project"]["title"].text(), target.name)
        self.assertTrue((target / ".git").is_dir())
        self.assertEqual(subprocess.check_output(["git", "ls-files"], cwd=target), b"")
        self.assertEqual(subprocess.check_output(["git", "rev-list", "--all"], cwd=target), b"")

    def test_manifest_values_and_independent_identity(self):
        self.cli("init", "neu", cwd=self.base)
        project = open_project(str(self.base / "neu"))
        data = self.get()
        self.assertEqual(data["cineyml_version"], "1.1")
        self.assertEqual(data["project"]["title"], "Mein Film")
        self.assertNotEqual(project.manifest.value["project"]["id"], data["project"]["id"])
        self.assertEqual(
            data["render"],
            dict(
                output="output/film.mp4",
                width=1920,
                height=1080,
                fps=25,
                audio_fps=48000,
                strict=False,
            ),
        )
        self.assertEqual(self.get("screenplay.yml"), dict(screenplay={}, characters=[], scenes=[]))
        self.assertEqual(self.get("timeline.yml"), {"timeline": []})
        self.assertEqual(self.get("assets/manifest.yml"), {"assets": []})
        self.assertEqual(project.preview.name, "film.animatic.mp4")
        self.assertTrue(project.media.is_dir())
        self.assertTrue(project.output.is_dir())
        data["project"]["title"] = "Neuer Titel"
        self.put("cineyml.yml", data)
        self.assertIn("Neuer Titel", self.cli("validate"))
        self.assertEqual(data["project"]["id"], self.get()["project"]["id"])

    def test_never_overwrite_an_occupied_target(self):
        before = (self.root / "cineyml.yml").read_bytes()
        self.cli("init", self.root, success=False)
        self.assertEqual((self.root / "cineyml.yml").read_bytes(), before)
        other = self.base / "fremd"
        other.mkdir()
        (other / "inhalt").write_text("Original")
        self.cli("init", other, success=False)
        self.assertEqual([p.name for p in other.iterdir()], ["inhalt"])
        self.assertEqual((other / "inhalt").read_text(), "Original")

    def test_missing_git_leaves_no_target(self):
        executable = shutil.which("cineyml")
        result = subprocess.run(
            [executable, "init", "film"],
            cwd=self.base,
            capture_output=True,
            env={**os.environ, "PATH": str(self.base)},
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Git", result.stderr)
        self.assertFalse((self.base / "film").exists())

    def test_search_and_explicit_choice(self):
        nested = self.root / "assets/media/images"
        expected = self.cli("validate", cwd=nested)
        self.assertEqual(self.cli("--project", self.root, "validate", cwd=self.base), expected)
        self.assertEqual(self.cli("validate", self.root.name, cwd=self.base), expected)
        self.cli("validate", nested, success=False)
        self.cli("validate", cwd=self.base, success=False)
        for args in (
            ("--project", ".", "validate", "."),
            ("--project", ".", "--project", ".", "validate"),
            ("--project", ".", "init", "x"),
            ("validate", "--project", "."),
        ):
            with self.subTest(args=args):
                self.cli(*args, success=False)

    def test_missing_probe_leaves_no_target(self):
        (self.base / "git").symlink_to(shutil.which("git"))
        executable = shutil.which("cineyml")
        result = subprocess.run(
            [executable, "init", "film"],
            cwd=self.base,
            capture_output=True,
            env={**os.environ, "PATH": str(self.base)},
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"ffprobe", result.stderr)
        self.assertFalse((self.base / "film").exists())

    def test_internal_symlink_and_real_escape(self):
        path = self.root / "screenplay.yml"
        path.rename(self.root / "story.yml")
        path.symlink_to("story.yml")
        self.cli("validate")
        external = self.base / "privat"
        external.write_text("Dieses Dokument darf niemand öffnen.")
        path.unlink()
        path.symlink_to(external)
        error = self.cli("validate", success=False)
        self.assertIn("files.screenplay", error)
        self.assertIn("screenplay.yml", error)
        self.assertNotIn("Dieses Dokument", error)
        self.assertEqual(external.read_text(), "Dieses Dokument darf niemand öffnen.")

    def test_declared_paths_and_symlinked_output_cannot_escape(self):
        original = self.get()
        for value in (
            "../film-alt/bild.png",
            str(self.root / "timeline.yml"),
            "../nicht-da/teil.yml",
        ):
            with self.subTest(value=value):
                data = self.get()
                data["files"]["timeline"] = value
                self.put("cineyml.yml", data)
                error = self.cli("validate", success=False)
                for label in ("cineyml.yml", "files.timeline", value):
                    self.assertIn(label, error)
        self.put("cineyml.yml", original)
        (self.root / "output").rmdir()
        other = self.base / "ausserhalb"
        (self.root / "output").symlink_to(other, target_is_directory=True)
        for extra in ([], ["--full"]):
            error = self.cli("validate", *extra, success=False)
            self.assertIn("storage.output_dir", error)
        self.assertFalse(other.exists())

    def test_reject_unsafe_preview_destination(self):
        relative = self.root / "output"
        (relative / "film.animatic.mp4").symlink_to(self.base / "fremd")
        self.assertIn("preview", self.cli("validate", success=False))
        self.assertFalse((self.base / "fremd").exists())

    def test_invalid_manifest_types(self):
        for key, value in (
            ("fps", 0),
            ("fps", -1),
            ("strict", "false"),
            ("width", True),
            ("height", 1.5),
            ("audio_fps", None),
            ("output", "film.mp4"),
            ("output", "output/test.mkv"),
            ("output", "."),
            ("output", ""),
            ("unknown", True),
        ):
            with self.subTest(key=key, value=value):
                doc = self.get()
                doc["render"][key] = value
                self.put("cineyml.yml", doc)
                with self.assertRaisesRegex(ProjectError, key):
                    open_project(str(self.root))
                if key == "unknown":
                    doc["render"].pop(key)
                else:
                    doc["render"][key] = {
                        "fps": 25,
                        "width": 1920,
                        "strict": False,
                        "height": 1080,
                        "audio_fps": 48000,
                        "output": "output/film.mp4",
                    }[key]
                self.put("cineyml.yml", doc)

    def test_data_only_and_one_utf8_document(self):
        path = self.root / "timeline.yml"
        marker = self.base / "marker"
        for content in (
            "timeline: []\ntimeline: []",
            "null: true",
            "a: .inf",
            "a: .nan",
            "timeline: []\n---\ntimeline: []",
            "%YAML 1.1\n---\nvalue: off",
            "x: &x [*x]",
            f"!!python/object/apply:os.system ['touch {marker}']",
            "x: !!binary dGVzdA==",
        ):
            with self.subTest(content=content):
                path.write_text(content)
                with self.assertRaisesRegex(ProjectError, "timeline.yml"):
                    load_yaml(path, path.name)
                self.assertFalse(marker.exists())
        path.write_text("timeline: []\ntimeline: []")
        self.assertIn("Duplicate key", self.cli("validate", success=False))
        path.write_bytes(bytes([255]))
        self.assertIn("UTF-8", self.cli("validate", success=False))
        path.write_text("title: On\nstrict: false")
        self.assertEqual(load_yaml(path, path.name).value, {"title": "On", "strict": False})
        path.write_text("title: &name Gleis\nsynopsis: *name")
        self.assertEqual(load_yaml(path, path.name).value["synopsis"], "Gleis")

    def test_atomic_save_preserves_previous_document_on_error(self):
        path = self.root / "assets/manifest.yml"
        original = path.read_bytes()
        with patch("cineyml.project.data.os.replace", side_effect=OSError("Abbruch")):
            with self.assertRaises(OSError):
                write_yaml(path, {"assets": [{"id": "neu"}]})
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(list(path.parent.glob("*.tmp")))
