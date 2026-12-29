"""Portable studies use only artificial colour plates and generated bars."""

import os
import subprocess
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

import test_portable as helper
from test_portable import read, save


class Studies(unittest.TestCase):
    setUp = helper.Portable.setUp
    cli = helper.Portable.cli
    data = helper.Portable.data
    video = helper.Portable.video

    def setup_studies(self):
        self.video()
        for name, color in [("plate", "red"), ("hand", "blue")]:
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=" + color + ":s=256x128",
                    "-frames:v",
                    "1",
                    "../" + name + ".png",
                ],
                check=True,
            )
            self.cli(f"media import ../{name}.png --id {name}")
        doc = read("cineyml.yml")
        doc["files"].update(bible="bible.yml", generation="generation.yml")
        save("cineyml.yml", doc)
        profile = dict(
            facing="left",
            rect=[0.25, 0, 0.25, 1],
            references=[dict(kind="frame", media="take", frame=8)],
        )
        face = dict(id="face", focus="face", media="plate", views=dict(right_profile=profile))
        body = dict(id="body", media="plate", props=[dict(entry="bag", side="left")])
        hand = dict(
            id="detail",
            focus="hand",
            side="right",
            panels=["palm", "back"],
            views=dict(palm=dict(media="hand"), back=dict(media="plate")),
        )
        save(
            "bible.yml",
            dict(
                entries=[
                    dict(
                        id="traveller",
                        kind="character",
                        description="Performer",
                        character_sheets=[body, face, hand],
                        states=dict(wet=dict(character_sheets=[dict(id="body", media="hand")])),
                    ),
                    dict(id="bag", kind="prop", description="Bag"),
                ]
            ),
        )
        save(
            "generation.yml",
            dict(
                prompts=[
                    dict(
                        id="test",
                        type="image",
                        text="Profile",
                        references=[
                            dict(
                                kind="bible", entry="traveller", sheet="face", view="right_profile"
                            )
                        ],
                    )
                ]
            ),
        )
        row = read("timeline.yml")
        row["timeline"][0]["states"] = dict(traveller="wet")
        save("timeline.yml", row)

    def test_revision_state_and_pinned_profile(self):
        self.setup_studies()
        self.cli("validate --full")
        self.assertEqual(
            self.data("subject show traveller --shot view --sheet body")["state"], "wet"
        )
        face = self.data("subject show traveller --shot view --sheet face --view right_profile")
        self.assertIsNone(face["state"])
        self.assertEqual(face["views"]["right_profile"]["references"][0]["source_frame"], 8)
        self.assertEqual(len(self.data("edit get shot view")["character_sheets"]), 3)
        self.assertTrue(self.data("sheet check traveller detail")["check"]["complete"])
        self.assertEqual(self.data("sheet check traveller detail")["check"]["scale"], "unknown")
        refs = self.data("edit get prompt test --resolve-references")["resolved_references"]
        self.assertEqual([r["media"] for r in refs], ["plate"])
        self.assertEqual(refs[0]["rect"], [0.25, 0, 0.25, 1])
        cmd = "sheet set traveller face --view right_profile --file -"
        self.cli(cmd + " --dry-run", stdin="media: hand")
        self.cli(cmd, stdin="media: hand")
        diff = self.data("sheet compare traveller face")
        self.assertEqual((diff["approved"], diff["selected"]), (1, 2))
        self.cli("sheet approve traveller face")
        self.assertEqual(self.data("sheet show traveller face --revision 1")["revision"], 1)
        self.assertEqual(self.data("sheet show traveller detail")["approved"], 1)
        self.cli("sheet select traveller face --revision 1")
        self.assertEqual(self.data("sheet show traveller face --draft")["revision"], 1)
        self.assertEqual(self.data("sheet show traveller face")["revision"], 2)
        self.cli(cmd, stdin="rect: [0.8,0,1,1]", fail=True)
        self.cli(
            "sheet set traveller arm --file -",
            stdin="focus: forearm\npanels: [inner,outer]\nviews: {inner: {media: hand}}",
        )
        self.assertEqual(self.data("sheet show traveller arm --draft")["missing"], ["outer"])
        self.cli("sheet approve traveller arm", fail=True)
        self.cli("render --animatic --dry-run")
        self.cli("sheet show traveller detail --view left", fail=True)

    def test_private_sheet_and_package(self):
        self.setup_studies()
        for layout in ("desktop", "mobile"):
            out = self.data(f"sheet export traveller detail --view palm --layout {layout}")[
                "output"
            ]
            html = Path(out).read_text()
            self.assertIn("data:image/jpeg", html)
            self.assertNotIn("back · plate", html)
            self.assertNotIn("video/mp4", html)
            self.cli("concept export --html --layout " + layout)
        panels = ("front", "right_profile", "back", "left_profile")
        for i, k in enumerate(panels):
            self.cli(f"media import ../hand.png --id profile{i}")
            self.cli(f"sheet set traveller face --view {k} --file -", stdin=f"media: profile{i}")
        self.cli("sheet approve traveller face")
        before = self.data("sheet list traveller")
        self.cli("package create ../studies.zip")
        with patch.dict(
            os.environ, HOME=str(self.base / "other"), XDG_CONFIG_HOME=str(self.base / "fresh")
        ):
            Path.home().mkdir()
            self.cli("server setup second")
            self.cli("package import ../studies.zip --to ../restored")
            with chdir("../restored"):
                self.assertEqual(self.data("sheet list traveller"), before)
                self.cli("validate --full")
                for name in ("face", "body", "detail"):
                    self.cli("sheet export traveller " + name)
                self.assertEqual(
                    self.data("sheet show traveller face --view left_profile")["source"]["media"],
                    "profile3",
                )

    def test_isolated_composite_and_landmarks(self):
        self.setup_studies()
        self.cli("sheet export traveller body --view back", fail=True)
        old = read("generation.yml")
        row = read("generation.yml")
        row["prompts"][0]["references"][0].update(sheet="body", view="back")
        save("generation.yml", row)
        self.assertIn("rect", self.cli("edit get prompt test --resolve-references", fail=True))
        save("generation.yml", old)
        for i, k in enumerate(("front", "right_profile", "back", "left_profile")):
            self.cli(
                f"sheet set traveller body --view {k} --file -",
                stdin=f"rect: [{i / 4}, 0, 0.25, 1]\nlandmarks: {{head: 0.1, sole: 0.9}}",
            )
        self.cli("sheet approve traveller body")
        report = self.data("sheet check traveller body --four")
        self.assertEqual(report["check"]["scale"], "consistent")
        self.assertEqual(report["props"][0]["side"], "left")
        f = self.data("sheet export traveller body --view back")["output"]
        self.assertEqual(Path(f).read_text().count("data:image/jpeg"), 1)
        self.cli(
            "sheet set traveller body --view back --file -",
            stdin="media: hand\nlandmarks: {head: 0.3, sole: 0.8}",
        )
        self.cli("sheet check traveller body --draft --tolerance 0.1", fail=True)
        self.assertTrue(self.data("sheet check traveller body")["check"]["complete"])
