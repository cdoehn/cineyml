"""AK-01 und AK-33 im Projektformat überprüfen."""

import re

from material import MaterialCase


class AnalysisTests(MaterialCase):
    def test_measure_wav_without_altering_project_or_sources(self):
        folder = self.root / "assets/media/sounds"
        wav = self.material(
            folder / "Erster Ton.wav", "sine=frequency=1000:duration=2:sample_rate=48000"
        )
        self.material(folder / "Zweiter.WAV", "sine=frequency=880:duration=1:sample_rate=44100")
        self.picture(folder / "bild.png")
        originals = {
            p: p.read_bytes()
            for p in (wav, self.root / "cineyml.yml", self.root / "assets/manifest.yml")
        }
        args = ("audio", "analyze", "assets/media/sounds")
        local = self.cli(*args)
        self.assertEqual(self.cli("--project", self.root, *args, cwd=self.base), local)
        first, second = local.splitlines()
        self.assertIn("Erster Ton.wav · 2.000000 s", first)
        self.assertIn("Zweiter.WAV · 1.000000 s", second)
        loudness, peak = re.findall(r"(-?\d+\.\d+) (?:LUFS|dBFS)", first)
        self.assertAlmostEqual(float(loudness), -21.1, delta=0.3)
        self.assertAlmostEqual(float(peak), -18.1, delta=0.2)
        for file, data in originals.items():
            self.assertEqual(file.read_bytes(), data)
        self.assertIn("LUFS", self.cli("audio", "analyze", "--help", cwd=self.base))

    def test_missing_corrupt_empty_and_escaping(self):
        for name in ("fehlt", "output", "../aufnahme", str(self.root)):
            self.cli("audio", "analyze", name, success=False)
        path = self.root / "output/test.wav"
        path.write_text("unlesbar")
        self.assertIn("test.wav", self.cli("audio", "analyze", "output", success=False))
        path.unlink()
        external = self.audio("extern.wav")
        path.symlink_to(external)
        self.assertIn("unzulässig", self.cli("audio", "analyze", "output", success=False))
        self.assertTrue(external.exists())

    def test_project_required_and_invalid_direct_sound_stops_both_modes(self):
        self.cli("render", cwd=self.base, success=False)
        self.cli("audio", "analyze", "assets", cwd=self.base, success=False)
        self.scene({"asset": "ort"}, sfx=[{"file": "assets/media/sounds/nicht-da.wav"}])
        for strict in (False, True):
            doc = self.get()
            doc["render"]["strict"] = strict
            self.put("cineyml.yml", doc)
            for args in (["validate"], ["render"], ["render", "--animatic"]):
                self.assertIn("nicht-da.wav", self.cli(*args, success=False))
            self.assertFalse(any((self.root / "output").iterdir()))
