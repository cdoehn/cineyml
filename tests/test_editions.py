"""AK-39 und AK-40 prüfen Fassungen anhand dekodierter Signale und Bildgrenzen."""

import json

from material import MANIFEST, MaterialCase
from test_audio import magnitude, waveform
from test_render import streams


class Editions(MaterialCase):
    def setUp(self):
        super().setUp()
        cfg = self.get()
        cfg["render"].update(width=128, height=72)
        cfg["cuts"] = {
            k: dict(timeline=f"cuts/{k}.yml", output=f"output/{k}.mp4") for k in ("kino", "trailer")
        }
        self.put("cineyml.yml", cfg)
        self.use = {
            "use": "timeline/nah.yml",
            "occurrence": "nochmal",
            "start": "00:00:02:00",
            "end": "00:00:04:00",
        }
        self.first = {**self.use, "occurrence": "erst", "start": {"frame": 0}, "end": {"frame": 25}}
        self.put(
            "timeline/nah.yml",
            {
                "timeline": [
                    dict(
                        id="nah",
                        scene="bahnhof",
                        source="assets/media/videos/zug.mp4",
                        sfx=[dict(asset="gong")],
                    )
                ]
            },
        )
        self.material(self.root / "assets/media/videos/zug.mp4", "testsrc2=s=128x72:r=25:d=4")
        self.put("cuts/kino.yml", {"timeline": [self.use]})
        self.save([self.first, self.use])

    def save(self, items):
        entry = dict(id="marker", frame=4, author="Regie", text="Gong", status="offen")
        self.put(
            "cuts/trailer.yml",
            {
                "timeline": items,
                "review": {
                    "scenes": {"bahnhof": "approved"},
                    "comments": [
                        entry,
                        dict(entry, id="motiv", occurrence="nochmal", end_frame="00:00:00:06"),
                    ],
                },
            },
        )

    def report(self):
        return json.loads(self.cli("cut", "status", "trailer", "--json"))

    def test_positions_and_moved_comments(self):
        self.assertEqual(len(json.loads(self.cli("cut", "list", "--json"))["cuts"]), 3)
        info = self.report()
        self.assertEqual(info["shots"][1]["source_first_frame"], 50)
        self.assertEqual(info["shots"][1]["first_frame"], 25)
        self.assertEqual(info["frames"], 75)
        self.assertEqual(info["scenes"]["bahnhof"], "approved")
        self.assertEqual(info["shots"][0]["pending"], ["gong"])
        self.assertEqual(info["shots"][0]["status"], "open")
        self.assertEqual([x["first_frame"] for x in info["comments"]], [4, 29])
        self.save([self.use, self.first])
        self.assertEqual([x["first_frame"] for x in self.report()["comments"]], [4, 4])
        self.save([self.first])
        self.assertFalse(self.report()["comments"][1]["resolved"])
        self.assertIn("unresolved", self.cli("cut", "status", "trailer"))
        self.cli("cut", "approve", "trailer", success=False)
        self.cli("render", "--cut", "trailer", "--range", "0f", "00:00:00:12")
        self.assertEqual(
            streams(self.root / "output/trailer.section.mp4")[0]["nb_read_frames"], "12"
        )
        (self.root / "assets/media/videos/zug.mp4").unlink()
        self.assertEqual(self.report()["shots"][0]["missing"], ["assets/media/videos/zug.mp4"])

    def test_missing_ambiguous_or_invalid_references(self):
        no_id = dict(self.first)
        del no_id["occurrence"]
        for pair in [
            [no_id, self.use],
            [self.first, self.first],
            [dict(self.use, end="00:00:04:25")],
            [dict(self.use, duration=1)],
            [dict(self.use, start={"frame": -1})],
            [dict(self.use, start={"frame": 1, "extra": 2})],
        ]:
            self.save(pair)
            self.cli("validate", "--cut", "trailer", success=False)
        self.cli("cut", "approve", "../x", success=False)
        self.cli("render", "--approved", "kino", success=False)

    def test_approval_is_replayable_with_foreign_active_project_state(self):
        original = self.register("gong", self.audio())
        self.approve("gong", original)
        self.cli("validate", "--cut", "kino", "--full")
        self.cli("render", "--cut", "kino")
        movie = self.root / "output/kino.mp4"
        expected = movie.read_bytes()
        self.assertEqual(streams(movie)[0]["nb_read_frames"], "50")
        self.cli("cut", "approve", "kino")
        self.cli("cut", "approve", "kino", success=False)
        frozen = self.root / "approvals/kino.json"
        record = json.loads(frozen.read_bytes())
        self.assertEqual(record["render"]["shots"][0]["sounds"][0]["candidate"], original)
        self.assertIn("timeline/nah.yml", record["documents"])
        old = self.root / self.asset("gong")["candidates"][0]["path"]
        self.approve("gong", self.register("gong", self.audio("neu.wav", 880)))
        self.save([self.first])
        self.cli("render", "--cut", "trailer")
        self.assertIn("cut trailer", self.cli("inspect", "output", "--cut", "trailer"))
        self.assertGreater(magnitude(waveform(self.root / "output/trailer.mp4"), 0.04, 880), 0.08)
        cfg = self.get()
        cfg["render"].update(width=64, height=36, fps=50)
        self.put("cineyml.yml", cfg)
        for file in ("cuts/kino.yml", "timeline/nah.yml", MANIFEST):
            (self.root / file).unlink()
        self.cli("render", "--approved", "kino")
        proof = json.loads(self.cli("inspect", "output", "--approved", "kino", "--json"))
        self.assertEqual(proof["approval"], record["digest"])
        replay = self.root / "output/kino.approved.mp4"
        self.assertEqual(replay.read_bytes(), expected)
        self.assertGreater(magnitude(waveform(replay), 0.04, 440), 0.08)
        self.assertEqual(movie.read_bytes(), expected)
        for file in (old, self.root / "assets/media/videos/zug.mp4", frozen):
            content = file.read_bytes()
            file.write_bytes(content + b"x")
            self.cli("render", "--approved", "kino", success=False)
            self.assertEqual(replay.read_bytes(), expected)
            file.write_bytes(content)
        self.assertIn("approvals/", self.git("status", "--short"))
