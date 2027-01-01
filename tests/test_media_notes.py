"""AK-98 to AK-102. No external servers, paid requests or production media."""

import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import test_portable as fixtures
from test_portable import read, save
from test_production import Double

from cineyml.generation.adapters import Reply, Result
from cineyml.generation.engine import Engine
from cineyml.project.loader import open_project

MANIFEST = "assets/manifest.yml"


class MediaNotes(unittest.TestCase):
    setUp = fixtures.Portable.setUp
    cli = fixtures.Portable.cli
    data = fixtures.Portable.data
    video = fixtures.Portable.video

    def test_positions_offline_edits_and_archive(self):
        self.video(True)
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                "../moving.mp4",
                "-f",
                "lavfi",
                "-i",
                "sine=duration=1",
                "-c:v",
                "copy",
                "../sound.mp4",
            ],
            check=True,
        )
        self.cli("media import ../sound.mp4 --id sound")
        self.cli("media import ../notes.txt --id doc")
        before = Path(MANIFEST).read_bytes()
        cmd = "media note add sound click --file -"
        data = dict(
            scope="audio",
            timestamps=[0.09125, 0.301],
            text="Two clicks",
            category="sound",
            priority="high",
            tags=["fix"],
            references=[dict(kind="frame", media="take", frame=8, purpose="Timing")],
        )
        with patch("cineyml.storage.objects.call", side_effect=AssertionError):
            self.data(cmd + " --dry-run", stdin=json.dumps(data))
            self.assertEqual(Path(MANIFEST).read_bytes(), before)
            self.data(cmd, stdin=json.dumps(data))
            self.data("media note add sound whole --file -", stdin="text: Excellent")
            self.data(
                "media note add sound track --file -", stdin="text: Nice timing\nscope: audio"
            )
            self.data(
                "media note add sound move --file -",
                stdin="text: Works\nscope: picture\nframes: [1, 23]",
            )
            self.data("media note add doc scan --file -", stdin="text: Read carefully")
            self.data(
                "media note add take other --file -",
                stdin="text: Alternate\nrange: {unit: frames, start: 5, end: 24}",
            )
            self.assertEqual(len(self.data("media note list --media sound --frame 1")["notes"]), 3)
            self.assertEqual(self.data("media note list --media take --frame 4")["notes"], [])
            result = self.data(
                "media note search --media sound --scope audio --text CLICK --tag fix --priority high --category sound --status open --time 0.09125"
            )
            self.assertEqual([n["id"] for n in result["notes"]], ["click"])
            self.assertEqual(self.data("media note backlinks take"), result)
            self.assertEqual(self.data("media note backlinks spare")["notes"], [])
            self.data("media note resolve sound click")
            self.assertEqual(self.data("media note show sound click")["note"]["status"], "resolved")
            self.data("media note reopen sound click")
            self.data(
                "media note update sound move --file -", stdin="range: {start: 0.1, end: 0.3}"
            )
            self.assertEqual(self.data("media note list --scope picture --time 0.3")["notes"], [])
            self.data("media note remove doc scan")
            self.assertEqual(self.data("media note list --media doc")["notes"], [])
        new = read(MANIFEST)
        self.assertEqual(new["assets"], read_original(before)["assets"])
        self.assertEqual(new["media"], read_original(before)["media"])
        self.cli(
            "media origin attach sound --file -",
            stdin="prompt: Test\ninputs: [{media: take, frame: 3}]",
        )
        self.cli("media note update sound click --file -", stdin="origin: true")
        save(
            "timeline.yml",
            dict(
                timeline=[
                    dict(
                        id="view",
                        scene="s",
                        occurrence=k,
                        source=dict(media="sound"),
                        start={"frame": 3},
                        end={"frame": 9},
                    )
                    for k in ("one", "two")
                ]
            ),
        )
        self.cli("package create ../all.zip")
        self.cli("package inspect ../all.zip --verify")
        self.cli("package import ../all.zip --to ../restored")
        self.assertEqual(read(MANIFEST), read("../restored/" + MANIFEST))
        self.assertEqual(
            self.data("media note show sound click")["note"]["timestamps"], data["timestamps"]
        )

    def test_negative_and_manual(self):
        self.video()
        self.cli("media import ../notes.txt --id doc")
        self.assertIn(
            "orphan",
            self.cli("media note add absent orphan --file -", stdin="text: Mark", fail=True),
        )
        cmd = "media note add take tag --file -"
        initial = Path(MANIFEST).read_bytes()
        for bad in [
            "scope: audio",
            "frame: -1",
            "frame: 24",
            "frame: true",
            "timestamp: 1",
            "range: {start: 0.1, end: 0.1}",
            "frames: []",
            "timestamps: [0.1, 2]",
            "frame: 5\nframes: [4]",
            "references: [{kind: image, media: bad}]",
            "references: [{kind: frame, media: take, frame: 90}]",
            "origin: true",
        ]:
            with self.subTest(bad=bad):
                self.assertIn("tag", self.cli(cmd, stdin="text: Nope\n" + bad, fail=True))
        self.cli("media note add doc tag --file -", stdin="text: Wrong\nframe: 1", fail=True)
        attach = "media origin attach take --file -"
        for bad in [
            "prompt: Bearer abc",
            "settings: {api_key: avoid}",
            "prompt: /tmp/file",
            "prompt: https://example.invalid/signed?token=abc",
            "source: recorded",
            "inputs: [{media: doc, sha256: forged}]",
            "inputs: [{media: take, rect: [0.5, 0, 0.9, 1]}]",
            "inputs: [{media: doc, rect: [0, 0, 1, 1]}]",
        ]:
            self.cli(attach, stdin=bad, fail=True)
        self.assertEqual(Path(MANIFEST).read_bytes(), initial)
        origin = dict(
            prompt="Take one",
            inputs=[dict(media="doc", role="brief"), dict(media="missing", role="past")],
        )
        self.data(attach, stdin=json.dumps(origin))
        self.cli(attach, stdin="prompt: Other", fail=True)
        report = self.data("media origin show take")
        self.assertTrue(report["partial"])
        self.assertEqual(report["missing_media"], ["missing"])
        self.assertEqual(self.data("media origin results doc")["results"], ["take"])
        self.assertEqual(
            self.data("media origin inputs take")["inputs"][0]["sha256"],
            read(MANIFEST)["media"]["doc"]["sha256"],
        )
        self.assertEqual(self.data("media origin draft take")["prompt"], "Take one")
        self.data(cmd, stdin="text: Good")
        self.cli(cmd, stdin="text: Duplicate", fail=True)

    def test_recorded_inputs_do_not_follow_future_edits(self):
        self.video()
        subprocess.run(
            ["ffmpeg", "-v", "error", "-i", "../moving.mp4", "-frames:v", "1", "../sky.png"],
            check=True,
        )
        doc = read(MANIFEST)
        doc["assets"] = [
            dict(id=k, kind="image", description="Test", candidates=[]) for k in ("sky", "output")
        ]
        save(MANIFEST, doc)
        for mid in ("first", "next"):
            cid = self.data(f"media import ../sky.png --asset sky --id {mid}")["candidate"]
            if mid == "first":
                self.cli("asset select sky " + cid)
                self.cli("asset approve sky")
        settings = read("cineyml.yml")
        settings["files"]["generation"] = "generation.yml"
        save("cineyml.yml", settings)
        route = dict(
            adapter="kling",
            account="studio",
            model="fake",
            pricing={"currency": "EUR", "maximum": 3},
        )
        job = dict(
            id="new",
            operation="image.generate",
            target_asset="output",
            candidate_count=2,
            prompt="p",
            inputs=[dict(role="reference_image", asset="sky")],
        )
        config = dict(
            prompts=[
                dict(
                    id="p",
                    text="Cloud",
                    negative_text="Rain",
                    type="image",
                    references=[dict(kind="video", media="take")],
                )
            ],
            profiles={"default": {"routes": {"image.generate": route}}},
            jobs=[job],
        )
        save("generation.yml", config)
        adapter = Double()
        adapter.queue.append(
            Reply(
                "completed",
                "task",
                [Result(k, Path("../sky.png").read_bytes()) for k in ("A", "B")],
            )
        )
        run = Engine(open_project(None), {"kling": adapter}).generate("new")
        self.assertEqual(run["status"], "completed", run)
        config["prompts"][0]["text"] = "Changed"
        save("generation.yml", config)
        self.cli("asset select sky " + cid)
        self.cli("asset approve sky")
        with patch("cineyml.storage.objects.call", side_effect=AssertionError):
            for i, mid in enumerate(run["candidates"]):
                record = self.data("media origin show " + mid)["record"]
                self.assertEqual(record["source"], "recorded")
                self.assertEqual(record["result_index"], i)
                self.assertEqual(run["results"][i]["result_index"], i)
                self.assertEqual(record["prompt"], "Cloud")
                self.assertEqual(record["effective_text"], "Cloud\nAvoid: Rain")
                self.assertEqual([v["media"] for v in record["inputs"]], ["first"])
                self.cli(
                    f"media origin attach {mid} --file - --replace",
                    stdin="prompt: wrong",
                    fail=True,
                )
            self.assertEqual(self.data("media origin results first")["results"], run["candidates"])
            doc = read(MANIFEST)
            original = doc["media_origins"].pop(mid)
            save(MANIFEST, doc)
            recover = f"media origin attach {mid} --run {run['id']}"
            self.cli(recover.replace(mid, "next"), fail=True)
            self.cli(recover + " --file -", fail=True)
            self.assertEqual(self.data(recover + " --dry-run")["record"], original)
            self.assertNotIn(mid, read(MANIFEST)["media_origins"])
            self.assertEqual(self.data(recover)["record"], original)
        self.assertEqual(len(adapter.submissions), 1)

    def test_limit_before_fetch_aliases_cycles_and_multiple_cuts(self):
        from cineyml.storage.objects import cached

        self.video(True)
        doc = read(MANIFEST)
        asset = doc["assets"][0]
        asset["selection"]["candidate"] = asset["candidates"][0]["id"]
        approved = asset["candidates"][1]
        for name in ("pinned", "outside", "other"):
            doc["media"][name] = dict(doc["media"]["take"], name=name)
        asset["candidates"].append(dict(approved, id="pinned-candidate", media="pinned"))
        doc["media_notes"] = {
            name: [dict(id="quality", text="Unique-" + name)] for name in doc["media"]
        }
        doc["media_notes"]["take"][0]["references"] = [
            dict(kind="video", media="outside", purpose="Look here <x>"),
            dict(kind="video", media="spare", purpose="Alternate"),
        ]
        doc["media_notes"]["outside"][0]["references"] = [dict(kind="video", media="take")]
        save(MANIFEST, doc)
        script = read("screenplay.yml")
        script["screenplay"]["references"] = [
            dict(kind="frame", asset="shot", candidate="pinned-candidate", frame=k) for k in (3, 4)
        ]
        save("screenplay.yml", script)
        manifest = read("cineyml.yml")
        manifest["cuts"] = {"alt": {"timeline": "alt.yml", "output": "output/alternate.mp4"}}
        save("cineyml.yml", manifest)
        save("alt.yml", dict(timeline=[dict(id="v", scene="s", source=dict(media="other"))]))
        cmd = "concept export --cut main --no-audio"
        initial = self.data(cmd)
        self.assertEqual((initial["media"], initial["notes"], initial["images"]), (3, 3, 3))
        for i in range(100):
            mid = f"unused-{i}"
            digest = f"{i:064x}"
            doc["media"][mid] = dict(doc["media"]["take"], name=mid, sha256=digest)
            doc["media_notes"][mid] = [dict(id="bad", text="leaked-" + mid)]
            asset["candidates"].append(dict(approved, id=mid, media=mid, sha256=digest))
        save(MANIFEST, doc)
        with patch("cineyml.output.concept.cached", wraps=cached) as accessed:
            plan = self.data(cmd + " --output output/short.html --dry-run")
            self.assertEqual(plan["notes"], 3)
            accessed.assert_not_called()
            result = self.data(cmd + " --output output/short.html")
            self.assertLessEqual(
                {c.args[1] for c in accessed.call_args_list}, {"take", "spare", "pinned"}
            )
        page = Path(result["target"]).read_bytes()
        self.assertEqual(Path(initial["target"]).read_bytes(), page)
        for word in (
            "Unique-pinned",
            "Unique-take",
            "Unique-spare",
            "Look here &lt;x&gt;",
            "Selected draft",
            "Approved",
        ):
            self.assertIn(word.encode(), page)
        for word in ("Unique-outside", "Unique-other", "unused-", "leaked-"):
            self.assertNotIn(word.encode(), page)
        self.assertEqual(page.count(b"data:image/jpeg;base64,"), 3)
        self.assertEqual(self.data("concept export --layout mobile")["notes"], 4)

    def test_frozen_profile_and_source_frames(self):
        import test_studies

        test_studies.Studies.setup_studies(self)
        self.cli("media import ../hand.png --id abandoned")
        for mid in ("abandoned", "hand"):
            self.cli(
                "sheet set traveller face --view right_profile --file -", stdin="media: " + mid
            )
            self.cli("sheet approve traveller face")
        self.cli("media note add abandoned check --file -", stdin="text: Unused history")
        self.cli(
            "media origin attach take --file -",
            stdin=json.dumps(
                dict(
                    provider="external",
                    model="studio",
                    prompt="Profile",
                    negative_text="Haze",
                    inputs=[
                        dict(
                            media="plate",
                            sheet="face",
                            revision=1,
                            view="right_profile",
                            rect=[0.25, 0, 0.25, 1],
                            role="reference_image",
                        ),
                        dict(media="take", frame=2, role="source_frame"),
                        dict(media="take", timecode="00:00:00:03", role="last_frame"),
                    ],
                )
            ),
        )
        inputs = self.data("media origin inputs take")["inputs"]
        self.assertEqual(inputs[0]["revision"], 1)
        self.assertEqual(inputs[0]["sha256"], read(MANIFEST)["media"]["plate"]["sha256"])
        self.assertEqual(inputs[1]["frame"], 2)
        self.assertEqual(self.data("sheet show traveller face")["approved"], 3)
        first = self.data("concept export --layout desktop")
        self.assertNotIn("Unused history", Path(first["target"]).read_text())
        self.cli("sheet select traveller face --revision 2")
        self.assertEqual(inputs, self.data("media origin inputs take")["inputs"])
        second = self.data("concept export --layout mobile")
        self.assertIn("Unused history", Path(second["target"]).read_text())
        self.assertEqual(second["media"], first["media"] + 1)

    def test_only_direct_generation_inputs(self):
        self.video()
        doc = read(MANIFEST)
        for name in ("first", "nested", "ignored"):
            doc["media"][name] = dict(doc["media"]["take"], name=name)
        doc["media_notes"] = {mid: [dict(id="mark", text="Source-" + mid)] for mid in doc["media"]}
        save(MANIFEST, doc)
        for name, other in (("take", "first"), ("first", "nested")):
            self.data(
                f"media origin attach {name} --file -",
                stdin=json.dumps(
                    dict(
                        prompt="Prompt <demo> " + name,
                        inputs=[dict(media=other, role="first_frame", frame=7)],
                    )
                ),
            )
        for layout in ("auto", "mobile", "desktop"):
            result = self.data("concept export --layout " + layout)
            page = Path(result["target"]).read_text()
            self.assertEqual((result["media"], result["notes"]), (2, 2))
            self.assertIn("Prompt &lt;demo&gt; take", page)
            self.assertIn("Source-first", page)
            self.assertNotIn("Source-nested", page)
            self.assertNotIn("Source-ignored", page)


def read_original(data):
    from cineyml.project.data import load_yaml

    return load_yaml(None, "before", text=data.decode()).value
