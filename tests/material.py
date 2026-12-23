"""Lokale Testquellen mit überprüfbarem Bild und Ton."""

import re
import subprocess

from project_support import FilmCase

MANIFEST = "assets/manifest.yml"


class MaterialCase(FilmCase):
    def setUp(self):
        super().setUp()
        self.put(
            MANIFEST,
            {
                "assets": [
                    {
                        "id": name,
                        "kind": kind,
                        "description": f"Beschreibung {name}",
                        "candidates": [],
                    }
                    for name, kind in (
                        ("ort", "image"),
                        ("blick", "image"),
                        ("zug", "video"),
                        ("mara", "speech"),
                        ("gong", "sound"),
                        ("musik", "music"),
                    )
                ]
            },
        )
        self.put(
            "screenplay.yml",
            {
                "screenplay": {},
                "characters": [],
                "scenes": [{"id": "bahnhof", "title": "Der letzte Zug"}],
            },
        )

    def scene(self, source, **extra):
        self.put(
            "timeline.yml", {"timeline": [dict(id="shot", scene="bahnhof", source=source, **extra)]}
        )

    def material(self, name, source):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        args = ["-frames:v", "1"] if source.startswith("color") else []
        subprocess.run(
            ["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", source, *args, path],
            timeout=20,
            check=True,
        )
        return path

    def picture(self, name="Bild mit Leerzeichen.png", color="red"):
        return self.material(name, f"color=c={color}:size=80x48:duration=1")

    def audio(self, name="aufnahme.wav", frequency=440):
        return self.material(name, f"sine=frequency={frequency}:sample_rate=48000:duration=0.25")

    def register(self, name, path):
        output = self.cli("--project", self.root, "asset", "import", name, path, cwd=self.base)
        candidate = re.search(r"cand-[0-9a-f]{32}", output)
        self.assertIsNotNone(candidate, output)
        return candidate.group()

    def asset(self, name):
        return next(a for a in self.get(MANIFEST)["assets"] if a["id"] == name)

    def choose(self, name, identifier):
        self.cli("asset", "select", name, identifier)

    def approve(self, name, identifier):
        self.choose(name, identifier)
        self.cli("asset", "approve", name)
