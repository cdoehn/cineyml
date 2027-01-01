"""Portable projects, tested with local temporary libraries and no network."""

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest
from contextlib import chdir, redirect_stderr, redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from cineyml.cli import main
from cineyml.project.create import create
from cineyml.project.data import load_yaml, write_yaml
from cineyml.storage.connection import Registry


def read(name):
    return load_yaml(Path(name), name).value


def save(name, value):
    write_yaml(Path(name), value)


def streams(path):
    return subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            path,
            "-map",
            "0",
            "-c:a",
            "pcm_s24le",
            "-f",
            "streamhash",
            "-hash",
            "sha256",
            "-",
        ]
    )


class Portable(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(chdir(self.base))
        self.enterContext(
            patch.dict(
                os.environ,
                dict(
                    PATH=str(self.base) + ":" + os.environ["PATH"],
                    HOME=str(self.base),
                    XDG_CONFIG_HOME=str(self.base / "private"),
                ),
            )
        )
        # Execute the actual helper in a separate process, in a disposable HOME.
        stub = self.base / "ssh"
        stub.write_text(f"""#!{sys.executable}
import os,shlex,sys
argv=shlex.split(sys.argv[-1])
assert '-oBatchMode=yes' in sys.argv and '-oStrictHostKeyChecking=yes' in sys.argv
assert argv[:3]==['python3','-I','-c']
os.execv(sys.executable,[sys.executable,*argv[1:]])
""")
        stub.chmod(0o700)
        self.cli("server setup studio")
        self.cli("init film")
        self.enterContext(chdir(self.base / "film"))
        doc = read("cineyml.yml")
        doc["render"].update(width=192, height=128, fps=24)
        save("cineyml.yml", doc)
        save(
            "screenplay.yml",
            dict(
                screenplay={},
                characters=[],
                acts=[dict(id="a", title="Act")],
                sequences=[dict(id="q", act="a", title="Sequence")],
                scenes=[
                    dict(id="s", sequence="q", title="Scene", beats=[dict(id="b", summary="Beat")])
                ],
            ),
        )
        Path("../notes.txt").write_text("Continuity")
        self.store = self.base / ".local/share/cineyml/media"

    def cli(self, cmd, *, stdin="", fail=False):
        stdout, stderr = StringIO(), StringIO()
        with (
            redirect_stdout(stdout),
            redirect_stderr(stderr),
            patch("sys.stdin", TextIOWrapper(BytesIO(stdin.encode()))),
        ):
            code = main(shlex.split(cmd))
        self.assertEqual(bool(code), fail, (cmd, stderr.getvalue(), stdout.getvalue()[:300]))
        return stderr.getvalue() if fail else stdout.getvalue()

    def data(self, cmd, **kwargs):
        return json.loads(self.cli(cmd + " --json", **kwargs))

    def video(self, candidates=False):
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=192x128:r=24:d=1",
                "-c:v",
                "libx264",
                "../moving.mp4",
            ],
            check=True,
        )
        if candidates:
            save(
                "assets/manifest.yml",
                dict(
                    media={},
                    assets=[dict(id="shot", kind="video", description="Test", candidates=[])],
                ),
            )
            for mid in ("take", "spare"):
                result = self.data("media import ../moving.mp4 --asset shot --id " + mid)
            self.cli("asset select shot " + result["candidate"])
            self.cli("asset approve shot")
            source = dict(asset="shot")
        else:
            self.cli("media import ../moving.mp4 --id take")
            source = dict(media="take")
        save(
            "timeline.yml", dict(timeline=[dict(id="view", scene="s", beats=["b"], source=source)])
        )

    def test_projected_candidate_edit_freeze_and_archive(self):
        self.video(True)
        edit = "edit set shot view --file -"
        query = "inspect homography --shot view --frame 12"
        original = Path("timeline.yml").read_bytes()
        settings = {
            "homography": {
                "keyframes": [
                    {"time": 0, "pose": {}},
                    {"time": {"frame": 24}, "pose": {"yaw": 32, "scale": 0.8}},
                ]
            }
        }
        proposed = self.data(edit + " --dry-run", stdin=json.dumps(settings))
        self.assertEqual(proposed["entry"]["homography"], settings["homography"])
        self.assertEqual(original, Path("timeline.yml").read_bytes())
        self.cli(edit, stdin="homography: {pose: {yaw: 90}}", fail=True)
        self.assertEqual(original, Path("timeline.yml").read_bytes())
        self.data(edit, stdin=json.dumps(settings))
        self.assertEqual(
            self.data("edit get shot view")["entry"]["homography"], settings["homography"]
        )
        measured = self.data(query + " --all-frames")
        self.assertEqual(measured["checked_frames"], 24)
        self.assertEqual(measured["time_seconds"], 0.5)
        for option in ("--shot missing", "--shot view --frame -1", "--shot view --frame 24"):
            error = self.cli("inspect homography " + option + " --json", fail=True)
            self.assertIn("error", json.loads(error))
        self.cli("cut approve main")
        first = self.data("render --approved main")
        previous = streams(Path(first["target"]))
        self.data(edit, stdin="homography: {pose: {x: 0.25}}")
        current = self.data(query)["matrix"]
        self.assertNotEqual(current, measured["matrix"])
        self.assertEqual(measured["matrix"], self.data(query + " --approved main")["matrix"])
        self.assertNotEqual(previous, streams(Path(self.data("render")["target"])))
        self.cli("package create ../planes.zip")
        self.cli("package import ../planes.zip --to ../restored")
        with chdir("../restored"):
            self.assertEqual(current, self.data(query)["matrix"])
            self.assertEqual(measured["matrix"], self.data(query + " --approved main")["matrix"])
            self.assertEqual(previous, streams(Path(self.data("render --approved main")["target"])))

    def test_identity_failover_and_export(self):
        self.cli("server setup studio")
        self.cli(f"volume add studio spare {self.base}/spare")
        registry = Registry()
        registry.servers["studio"]["volumes"]["home"]["reserve_bytes"] = 10**18
        registry.save()
        for name in ("notes", "other"):
            report = self.data(f"media import ../notes.txt --id {name}")
            self.assertEqual(report["volume"], "studio/spare")
        digest = hashlib.sha256(b"Continuity").hexdigest()
        self.assertEqual(list(self.store.rglob(digest)), [])
        self.assertEqual(len(list((self.base / "spare").rglob(digest))), 1)
        self.assertEqual(self.data("media find --sha256 " + digest)["ids"], ["notes", "other"])
        self.assertNotIn(str(self.base), Path("assets/manifest.yml").read_text())
        self.cli("media export notes --to ../out --dry-run")
        self.assertFalse(Path("../out").exists())
        self.cli("media export notes --to ../out")
        self.assertEqual(Path("../out/notes.txt").read_bytes(), b"Continuity")
        self.cli("media export notes --to ../out", fail=True)
        Path("../link").symlink_to(self.base / "out")
        self.cli("media export other --to ../link", fail=True)
        Path("../notes.txt").write_text("Other")
        self.cli("media import ../notes.txt --id notes", fail=True)
        self.cli("server detach studio", fail=True)
        marker = self.store / ".cineyml-volume"
        marker.write_text("00000000-0000-0000-0000-000000000000")
        self.cli("volume doctor studio/home", fail=True)
        self.cli(
            f"volume add studio bad {self.base}/missing/dir --mount {self.base}/missing", fail=True
        )
        self.assertFalse((self.base / "missing").exists())

    def test_archive_roundtrip_all_cuts_and_rejected_inputs(self):
        self.video(True)
        self.cli("media import ../notes.txt --id report")
        doc = read("cineyml.yml")
        doc["cuts"] = {"other": {"timeline": "other.yml", "output": "output/other.mp4"}}
        save("cineyml.yml", doc)
        save(
            "other.yml",
            dict(
                timeline=[
                    dict(
                        id="x",
                        scene="s",
                        beats=["b"],
                        source=dict(asset="shot"),
                        references=[dict(kind="file", media="report")],
                    )
                ]
            ),
        )
        Path("README.md").write_text("Directions")
        Path(".env").write_text("private")
        self.cli("cut approve main")
        first = self.data("deliver create main")
        original = streams(Path(first["directory"]) / "master.mkv")
        self.cli("package create ../film.zip --dry-run")
        self.assertFalse(Path("../film.zip").exists())
        self.cli("package create ../film.zip")
        self.cli("package create ../film.zip", fail=True)
        inv = self.data("package inspect ../film.zip --verify")
        self.assertEqual(len([s for s in inv["files"] if s.startswith("objects/")]), 2)
        self.assertEqual(set(inv["variants"]), {"cut/main", "cut/other", "approval/main"})
        self.assertEqual(set(inv["variants"]["cut/main"]), {"take", "spare", "report"})
        self.assertIn("project/README.md", inv["files"])
        self.assertFalse(
            any("output/" in k or ".cineyml" in k or ".env" in k for k in inv["files"])
        )
        with ZipFile("../film.zip") as src, ZipFile("../bad.zip", "w") as out:
            for name in src.namelist():
                data = src.read(name)
                out.writestr(name, b"X" + data[1:] if name.startswith("objects/") else data)
        self.cli("package import ../bad.zip --to ../broken", fail=True)
        self.assertFalse(Path("../broken").exists())
        with ZipFile("../bad.zip", "a") as out:
            out.writestr("project/../bad", "bad")
        self.cli("package inspect ../bad.zip", fail=True)
        self.cli("package import ../film.zip --to .", fail=True)
        shutil.rmtree(self.store)
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.base / "fresh")):
            self.cli("server setup other")
            self.cli("package import ../film.zip --to ../copy")
            with chdir("../copy"):
                shutil.rmtree(".cineyml/cache")
                self.cli("validate --full")
                self.cli("validate --full --cut other")
                self.assertEqual(
                    read("assets/manifest.yml")["media"],
                    read("../film/assets/manifest.yml")["media"],
                )
                again = self.data("deliver create main")
                self.assertEqual(streams(Path(again["directory"]) / "master.mkv"), original)
                self.assertTrue(
                    self.data("deliver check " + again["directory"] + " --only file.integrity")[
                        "checks"
                    ][0]["status"]
                    == "passed"
                )

    def test_legacy_and_outputs(self):
        self.video()
        with chdir(create(str(self.base / "legacy"), portable=False)):
            shutil.copyfile("../film/screenplay.yml", "screenplay.yml")
            shutil.copyfile("../moving.mp4", "assets/media/take.mp4")
            Path("output/historic.mp4").write_bytes(b"old delivery")
            save(
                "timeline.yml",
                dict(
                    timeline=[
                        dict(id="view", scene="s", beats=["b"], source="assets/media/take.mp4")
                    ]
                ),
            )
            self.cli("cut approve main")
            original = Path("approvals/main.json").read_bytes()
            self.cli("migrate --dry-run")
            self.assertEqual(read("cineyml.yml")["cineyml_version"], "1.1")
            self.cli("migrate --apply --server missing", fail=True)
            self.cli("migrate --rollback")
            self.cli("migrate --apply --server studio")
            self.cli("migrate --resume")
            self.cli("validate --full")
            self.cli("render --approved main --preview --scale 0.1")
            inv = self.data("package create ../old.zip")
            self.assertEqual(len([s for s in inv["files"] if s.startswith("objects/")]), 1)
            self.cli("migrate --rollback")
            self.assertEqual(Path("approvals/main.json").read_bytes(), original)

    def test_story_and_bible(self):
        self.video()
        self.cli("media import ../notes.txt --id notes")
        doc = read("cineyml.yml")
        doc["files"].update(bible="bible.yml", generation="generation.yml")
        save("cineyml.yml", doc)
        frame = dict(kind="frame", media="take", frame=0)
        note = dict(kind="file", media="notes")
        video = dict(kind="video", media="take")
        timed = dict(kind="frame", media="take", timecode="00:00:00:03")
        save("bible.yml", dict(entries=["ship.yml"]))
        save(
            "ship.yml",
            dict(
                id="ship",
                kind="vehicle",
                description="Craft",
                references=[video, note, frame],
                states=dict(
                    flying=dict(description="In flight", references=[timed, frame, video]),
                    resting=dict(references=[note]),
                ),
            ),
        )
        prompts = [
            dict(
                id=name,
                type="video",
                text="A craft",
                references=[dict(kind="bible", entry="ship", **state), note],
            )
            for name, state in (
                ("air", dict(state="flying")),
                ("rest", dict(state="resting")),
                ("entry", {}),
            )
        ]
        save("generation.yml", dict(prompts=prompts))
        self.cli("validate --full")
        for name, n in (("air", 7), ("rest", 5), ("entry", 4)):
            refs = self.data(f"edit get prompt {name} --resolve-references")["resolved_references"]
            self.assertEqual(len(refs), n)
            self.assertEqual(refs[2]["source_frame"], 0)
            if name == "air":
                self.assertEqual(refs[3]["source_frame"], 3)
        for level in ("film", "act a", "sequence q", "scene s", "beat b --scene s", "shot view"):
            self.cli(f"edit set {level} --file -", stdin=json.dumps(dict(references=[frame, note])))
            self.assertEqual(
                len(self.data(f"edit get {level} --resolve-references")["resolved_references"]), 2
            )
        refs = self.data("edit get shot view --include-ancestors")["resolved_references"]
        self.assertEqual(
            [r["owner_level"] for r in refs[::2]],
            ["film", "act", "sequence", "scene", "beat", "shot"],
        )
        old = Path("ship.yml").read_bytes()
        self.cli(
            "edit set bible ship --file -",
            stdin="{references: [{kind: image, media: notes}]}",
            fail=True,
        )
        self.assertEqual(Path("ship.yml").read_bytes(), old)
        self.cli("edit set bible ship --file -", stdin="{references: []}")
        self.assertEqual(
            len(self.data("edit get prompt air --resolve-references")["resolved_references"]), 4
        )

    def test_profile_preview_and_checks(self):
        self.video()
        self.cli(
            "encoding set quick --file -",
            stdin="{video: {crf: 31, preset: ultrafast}, audio: {bitrate: 80k}, scale: 0.5}",
        )
        self.cli("encoding default preview quick")
        self.assertEqual(self.data("encoding describe quick")["crf"], 31)
        before = Path("cineyml.yml").read_bytes()
        self.cli("encoding set quick --file -", stdin="{video: {preset: invalid}}", fail=True)
        self.assertEqual(before, Path("cineyml.yml").read_bytes())
        with (
            patch("cineyml.output.quality._read", side_effect=AssertionError),
            patch("cineyml.output.ffmpeg.Graph.verify", side_effect=AssertionError),
        ):
            data = self.data("render --preview --video-bitrate 1M --maxrate 2M --bufsize 4M")
            self.assertEqual(data["encoding"]["video_bitrate"], 1000000)
            self.assertNotIn("crf", data["encoding"])
            self.assertEqual(data["window"]["width"], 96)
            self.assertFalse(data["checks"])
        self.assertFalse(Path("output/film.mp4").exists())
        self.cli("render --crf 18 --video-bitrate 1M", fail=True)
        self.cli("render --maxrate 2M", fail=True)
        self.cli("render --preview --profile missing", fail=True)
        self.assertEqual(
            self.data("render --preview --dry-run --only video.dimensions")["checks"][0]["status"],
            "pending",
        )
        self.cli(
            "edit set mastering --file -",
            stdin="{validation: {on_render: sound, sets: {sound: [audio.true_peak]}, strict: true}}",
        )
        self.assertEqual(self.data("render --checks none")["checks"], [])
        self.assertIn("Output preserved", self.cli("render --strict", fail=True))
        self.assertTrue(Path("output/film.mp4").is_file())
        self.assertEqual(self.data("render --advisory")["checks"][0]["status"], "unavailable")
        cmd = "check run --file output/film.mp4 --only video.frame_count"
        for flag, cache in (("", False), ("", True), (" --refresh", False)):
            row = self.data(cmd + flag)["checks"][0]
            self.assertEqual(row["value"], 24)
            self.assertIs(row["cached"], cache)
        tags = self.data("check run --only video.color_tags --only video.dimensions --strict")
        self.assertEqual(tags["checks"][1]["value"], [192, 128])
        self.assertEqual(len(tags["checks"]), 2)

    def test_effects_edit_preview_and_frozen_master(self):
        self.video()
        params = "{type: bloom, threshold: 0.65, mix: {points: [{frame: 0, value: 0}, {frame: 4, value: 1}, {frame: 7, value: 0}]}, mask: {shape: ellipse, invert: true, feather_px: 4}}"
        self.cli("effects set lights --shot view --file -", stdin=params)
        self.cli(
            "effects set blur --shot view --file -", stdin="{type: gaussian_blur, sigma_px: 2}"
        )
        self.cli("effects duplicate blur --as alt --shot view")
        self.cli("effects move alt --before lights --shot view")
        self.cli("effects bypass alt --shot view")
        result = self.data("effects list --shot view --resolved")
        self.assertFalse(result[0]["enabled"])
        self.assertEqual(result[1]["mix"]["points"][1], [4, 1.0])
        self.cli("effects remove alt --shot view")
        old = Path("timeline.yml").read_bytes()
        self.cli("effects set blur --shot view --file -", stdin="{sigma_px: -2}", fail=True)
        self.assertEqual(old, Path("timeline.yml").read_bytes())
        self.cli("effects set low --master-bus --file -", stdin="{type: highpass, hz: 60}")
        self.cli(
            "effects set peaks --master-bus --file -", stdin="{type: limiter, ceiling_dbtp: -2}"
        )
        self.cli(
            "mastering profile set cinema --file -",
            stdin="{video: {codec: ffv1, bit_depth: 10}, audio: {mode: gain_only, target_lufs: -18}}",
        )
        self.cli(
            "edit set mastering --file -",
            stdin="{recipes: {compare: {action: compare, shot: view, bypass_effect: lights}}}",
        )
        preview = self.data("mastering run compare")
        self.assertEqual(len(set(x["target"] for x in preview["previews"])), 2)
        self.assertNotEqual(*[streams(x["target"]) for x in preview["previews"]])
        self.cli("cut approve main")
        self.cli("effects remove lights --shot view")
        first = self.data(
            "deliver create main --profile cinema --only audio.pcm_match --only video.pixel_format --strict"
        )
        self.assertEqual(first["report"]["normalization"]["status"], "silence_or_too_short")
        self.assertEqual(first["report"]["checks"][1]["value"]["bit_depth"], 10)
        self.assertTrue((Path(first["directory"]) / "mixes/premaster.wav").exists())
        self.cli("deliver check " + first["directory"])

    def test_kling_collection_is_read_only_and_resumable(self):
        from cineyml.generation import transport

        self.video()
        self.cli("media source add account --via app")
        cmd = "media import --from-source account --task 123 --all-results"
        urls = [f"https://storage.klingai.com/{i}?signed=private" for i in range(3)]
        data = Path("../moving.mp4").read_bytes()
        attempts = []

        def transfer(url, *, dest):
            attempts.append(url)
            if len(attempts) == 1:
                raise transport.TransportError("denied")
            if len(attempts) == 3:
                dest.write(data[:12])
                raise transport.TransportError("transfer")
            dest.write(data)

        with (
            patch(
                "cineyml.storage.provider._tasks", return_value={"123": ("completed", urls)}
            ) as tasks,
            patch.object(transport, "download", side_effect=transfer),
        ):
            self.cli(cmd + " --dry-run")
            tasks.assert_not_called()
            self.cli(cmd + " --submit", fail=True)
            self.assertEqual(len(read("assets/manifest.yml")["media"]), 2)
            result = self.cli("media source sync account --missing --submit")
            self.assertNotIn("signed", result)
            self.assertEqual(len(read("assets/manifest.yml")["media"]), 4)
            self.assertEqual(len(attempts), 5)
            self.cli("media source sync account --missing --submit")
            self.assertEqual(len(attempts), 5)
            self.cli("media import --from-source account --task 123 --result 1 --submit")
            self.assertEqual(len(read("assets/manifest.yml")["media"]), 4)
        self.assertNotIn("private", Path("assets/manifest.yml").read_text())
        self.cli("media verify --all")

    def test_stream_kling_without_local_original_and_handle_fallback(self):
        from cineyml.generation import transport
        from cineyml.storage import streaming

        self.video(candidates=True)
        self.cli("media source add account --via app")
        raw = Path("../moving.mp4").read_bytes()
        cmd = "media import --from-source account --task 1 --result 1 --asset shot --submit"
        metadata = Path("assets/manifest.yml")
        initial = read(metadata)["assets"][0]
        body = raw

        def transfer(url, *, dest):
            self.assertEqual(url, "private-url")
            for offset in range(0, len(body), 317):
                dest.write(body[offset : offset + 317])

        with (
            patch(
                "cineyml.storage.provider._tasks",
                return_value={"1": ("completed", ["private-url"])},
            ),
            patch.object(transport, "download", side_effect=transfer),
        ):
            with patch("cineyml.storage.provider.TemporaryDirectory", side_effect=AssertionError):
                self.cli(cmd)
                self.cli(cmd)
                after = metadata.read_bytes()
                asset = read(metadata)["assets"][0]
                self.assertEqual(len(asset["candidates"]), len(initial["candidates"]) + 1)
                self.assertEqual(asset["approval"], initial["approval"])
                self.assertNotIn(b"private-url", after)
                body = raw + b"x"
                self.assertIn("identity changed", self.cli(cmd, fail=True))
                self.assertEqual(metadata.read_bytes(), after)
                self.assertFalse(list(self.store.rglob(".part-*")))
            # A server with only the Python helper keeps the verified scratch-file path.
            original = streaming.call

            def python_only(*args, **kwargs):
                return dict(original(*args, **kwargs), stream_probe=False)

            body = raw
            with patch.object(streaming, "call", side_effect=python_only):
                self.cli(cmd)
            self.assertEqual(metadata.read_bytes(), after)
            self.cli("media verify --all")

    def test_replica_recovery_and_transfer_faults(self):
        from cineyml.project.data import ProjectError
        from cineyml.storage import connection

        self.video()
        original = Path("assets/manifest.yml").read_bytes()
        self.cli(f"volume add studio spare {self.base}/spare")
        self.cli("media replicate --cut main --to studio/spare")
        self.cli("volume scan studio/spare --apply")
        self.assertEqual(Path("assets/manifest.yml").read_bytes(), original)
        sha = read("assets/manifest.yml")["media"]["take"]["sha256"]
        first = next(self.store.rglob(sha))
        first.write_bytes(b"broken")
        self.cli("media collect --scene s")
        self.cli("media export take --to ../out")
        self.assertEqual(Path("../out/take.mp4").read_bytes(), Path("../moving.mp4").read_bytes())
        real = connection.call

        def call(server, volume, action, **kw):
            if action == "put" and volume.get("home"):
                raise ProjectError("Quota exceeded.")
            return real(server, volume, action, **kw)

        with patch.object(connection, "call", side_effect=call):
            self.cli("media import ../notes.txt --id notes --only-volume studio/home", fail=True)
            self.assertEqual(Path("assets/manifest.yml").read_bytes(), original)
            self.assertEqual(
                self.data("media import ../notes.txt --id notes")["volume"], "studio/spare"
            )

        def lost(server, volume, action, **kw):
            answer = real(server, volume, action, **kw)
            if action == "put":
                raise ProjectError("Lost acknowledgment.")
            return answer

        with patch.object(connection, "call", side_effect=lost):
            self.cli("media import ../notes.txt --id retry", fail=True)
            self.assertNotIn("retry", read("assets/manifest.yml")["media"])
        self.cli("media import ../notes.txt --id retry")
        self.assertEqual(len(list(self.store.rglob(hashlib.sha256(b"Continuity").hexdigest()))), 1)

    def test_offline_preview_plan_and_selectors(self):
        self.video()
        with (
            patch("cineyml.storage.objects.call", side_effect=AssertionError),
            patch("cineyml.storage.connection.call", side_effect=AssertionError),
        ):
            self.cli(
                "edit set shot view --file - --dry-run",
                stdin="{references: [{kind: frame, media: take, frame: 24}]}",
                fail=True,
            )
            self.cli(
                "edit set shot view --file -",
                stdin="{references: [{kind: frame, media: take, frame: 23}]}",
            )
            self.cli("render --preview --dry-run")
            self.cli("package create ../archive.zip --dry-run")
            self.cli("media collect --scene s --dry-run")
        self.assertFalse(Path("../archive.zip").exists())
        self.assertEqual(
            self.data("storyboard --shot view")["shots"][0]["resolved_references"][0][
                "source_frame"
            ],
            23,
        )

    def test_media_exports_and_six_second_master(self):
        import wave

        from material import MaterialCase

        self.material = MaterialCase.material.__get__(self)
        picture = MaterialCase.picture(self, "still.png", "white")
        Path("../typed").write_bytes(b"%PDF-1.6\nref")
        Path("../unknown").write_bytes(b"arbitrary")
        with wave.open("../probe.wav", "wb") as file:
            file.setparams((2, 2, 48000, 0, "NONE", ""))
            file.writeframes(bytes(48000 * 4) + b"\x00\x40\x00\x20" + bytes(4 * 239999))
        for path, mid, ext in (
            (picture, "bright", "png"),
            (Path("../probe.wav"), "impulse", "wav"),
            (Path("../typed"), "brief", "pdf"),
            (Path("../unknown"), "doc", "bin"),
        ):
            self.cli(f"media import {path} --id {mid}")
            self.cli(f"media export {mid} --to ../out")
            self.assertEqual((self.base / "out" / f"{mid}.{ext}").read_bytes(), path.read_bytes())
        save(
            "timeline.yml",
            dict(
                timeline=[
                    dict(
                        id="view",
                        scene="s",
                        beats=["b"],
                        source=dict(media="bright"),
                        duration=6,
                        effects=[
                            dict(id="edge", type="vignette", strength=0.65),
                            dict(
                                id="light",
                                type="bloom",
                                threshold=0.6,
                                mix=dict(
                                    points=[
                                        dict(frame=47, value=0),
                                        dict(frame=50, value=0.7),
                                        dict(frame=57, value=0),
                                    ]
                                ),
                            ),
                        ],
                    )
                ],
                tracks=dict(
                    audio=[
                        dict(
                            id="event",
                            group="effects",
                            clips=[dict(media="impulse", at=0, duration=6)],
                        )
                    ],
                    master=dict(effects=[dict(id="level", type="gain", gain_db=-6)]),
                ),
            ),
        )
        self.cli("cut approve main")
        result = self.data(
            "deliver create main --only video.frame_count --only audio.sample_count --only audio.pcm_match --strict"
        )
        self.assertEqual([r["value"] for r in result["report"]["checks"]], [144, 288000, True])
        folder = Path(result["directory"])

        command = f"check run --delivery {folder}"
        rows = self.data(
            command
            + " --range 0.5 1.5 --only video.frame_count --only audio.sample_count --only file.integrity"
        )["checks"]
        self.assertEqual([r["value"] for r in rows], [24, 48000, None])
        self.assertTrue(all(r["partial"] and not r["cached"] for r in rows))
        self.assertEqual(rows[2]["status"], "not_applicable")
        for kind in ("--track event", "--group effects"):
            result = self.data(command + f" {kind} --scene s --only audio.sample_count --strict")
            self.assertEqual(result["checks"][0]["value"], 288000)
        for bad in (
            "--range 3 2",
            "--scene missing",
            "--track ../mix",
            "--track event --group effects",
            "--scene s --range 1 2",
            "--scene s --passage 2",
        ):
            self.cli(command + " " + bad + " --only audio.balance", fail=True)
        self.cli(
            "edit set mastering --file -",
            stdin="{recipes: {second: {action: check, range: [0.5, 1.5], track: event, only: [audio.sample_count]}}}",
        )
        result = self.data(f"mastering run second --delivery {folder}")
        self.assertEqual(result["checks"][0]["value"], 48000)

        def level(name):
            with wave.open(str(folder / "mixes" / name)) as out:
                self.assertEqual(out.getnframes(), 288000)
                out.setpos(47999)
                data = out.readframes(3)
                self.assertEqual(data[:6] + data[12:], bytes(12))
                return int.from_bytes(data[6:9], "little")

        self.assertAlmostEqual(level("mix.wav") / level("premaster.wav"), 10 ** (-6 / 20), places=4)
        frames = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                folder / "master.mkv",
                "-an",
                "-pix_fmt",
                "gray",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        step = 192 * 128
        self.assertEqual(max(range(144), key=lambda i: sum(frames[i * step : (i + 1) * step])), 50)

    def test_preview_size_and_section_reuse(self):
        from material import MaterialCase

        self.material = MaterialCase.material.__get__(self)
        MaterialCase.picture(self, "still.png")
        self.cli("media import ../still.png --id still")
        doc = read("cineyml.yml")
        doc["render"].update(width=1440, height=1440)
        save("cineyml.yml", doc)
        save(
            "timeline.yml",
            dict(
                timeline=[
                    dict(id="view", scene="s", beats=["b"], source=dict(media="still"), duration=6)
                ]
            ),
        )
        cmd = "render --preview --range 1 6 --scale 0.25 --only video.dimensions --only video.frame_count --strict"
        data = self.data(cmd)
        self.assertEqual(data["frames"], 120)
        self.assertEqual(data["samples"], 240000)
        self.assertEqual(data["checks"][0]["value"], [360, 360])
        self.assertEqual(self.data("render --preview --scene s --dry-run")["window"]["width"], 720)
        cmd = "render --preview --scale 0.25 --range 0 0.5 --cache --chunk-frames 6"
        a = self.data(cmd + " --video-bitrate 3M")
        b = self.data(cmd + " --video-bitrate 3000k --preset veryfast --verify-cache")
        self.assertEqual(a["encoding"]["video_bitrate"], b["encoding"]["video_bitrate"])
        self.assertNotEqual(a["target"], b["target"])
        self.assertTrue(all(r["reused"] for r in b["sections"]))

    def test_bad_archive_members_never_make_a_project(self):
        import stat
        import warnings
        from zipfile import ZipInfo

        self.video()
        self.cli("package create ../clean.zip")
        for fault in ("duplicate", "missing", "symlink", "parent", "absolute", "extra", "case"):
            with (
                self.subTest(fault=fault),
                ZipFile("../clean.zip") as original,
                ZipFile("../corrupt.zip", "w") as archive,
            ):
                for key in original.namelist():
                    if fault == "missing" and key.startswith("objects/"):
                        continue
                    archive.writestr(key, original.read(key))
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    if fault == "symlink":
                        info = ZipInfo("project/link")
                        info.external_attr = (stat.S_IFLNK | 0o777) << 16
                        archive.writestr(info, "../../x")
                    elif fault != "missing":
                        key = dict(
                            extra="project/extra",
                            case="PROJECT/cineyml.yml",
                            duplicate="project/cineyml.yml",
                            absolute="/bad",
                            parent="project/../lost",
                        )[fault]
                        archive.writestr(key, "x")
            self.cli("package import ../corrupt.zip --to ../dest", fail=True)
            self.assertFalse(Path("../dest").exists())
        from cineyml.project.data import ProjectError

        with patch.object(Registry, "send", side_effect=ProjectError("Interrupted.")):
            self.cli("package import ../clean.zip --to ../dest", fail=True)
        self.assertFalse(Path("../dest").exists())

    def test_migration_resume_old_cut_and_new_take(self):
        self.video()
        from cineyml.project.data import ProjectError

        with chdir(create(str(self.base / "changed"), portable=False)):
            original_path = Path("assets/media/original.mp4")
            shutil.copyfile("../moving.mp4", original_path)
            shutil.copyfile("../film/screenplay.yml", "screenplay.yml")
            doc = read("cineyml.yml")
            doc["cuts"] = {"alt": {"timeline": "alt.yml", "output": "output/alt.mp4"}}
            save("cineyml.yml", doc)
            a = dict(timeline=[dict(id="view", scene="s", beats=["b"], source=str(original_path))])
            save("timeline.yml", a)
            save("alt.yml", a)
            self.cli("cut approve main")
            original = Path("approvals/main.json").read_bytes()
            new = Path("assets/media/new-take.mp4")
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    original_path,
                    "-vf",
                    "hflip",
                    "-c:v",
                    "libx264",
                    new,
                ],
                check=True,
            )
            a["timeline"][0]["source"] = str(new)
            save("timeline.yml", a)
            with patch.object(Registry, "send", side_effect=ProjectError("Interrupted.")):
                self.cli("migrate --apply", fail=True)
            self.assertEqual(original, Path("approvals/main.json").read_bytes())
            self.cli("migrate --resume")
            self.assertEqual(len(read("assets/manifest.yml")["media"]), 2)
            self.cli("validate --cut alt --full")
            self.cli("render --approved main --preview --scale 0.1")
            self.cli("migrate --rollback")
            self.assertEqual(original, Path("approvals/main.json").read_bytes())
            self.assertEqual(read("timeline.yml"), a)

    def test_approval_and_normalization_conflict(self):
        from cineyml.cut import arrange
        from cineyml.mastering import normalize
        from cineyml.project.data import ProjectError
        from cineyml.project.loader import open_project
        from cineyml.sources import resolve_clips

        self.video()
        p = open_project(None)
        clips, notes, _ = resolve_clips(p, "film")
        cut = arrange(p, clips, notes)

        def run(mode, **extra):
            with patch(
                "cineyml.output.quality.measure",
                return_value=dict(true_peak=-1, integrated_loudness=-21),
            ):
                return normalize(
                    p, cut, dict(mode=mode, target_lufs=-18, max_true_peak_dbtp=-1.5, **extra)
                )

        self.assertRaises(ProjectError, run, "gain_only")
        self.assertEqual(run("gain_only", on_conflict="limit_gain")["gain_db"], -0.5)
        self.assertEqual(run("dynamic")["gain_db"], 3)
        self.assertEqual(cut.layout.master["effects"][-1]["type"], "limiter")

    def test_concurrent_objects_and_unavailable_targets(self):
        from concurrent.futures import ThreadPoolExecutor

        from cineyml.storage.objects import describe

        reg = Registry()
        path = Path("../notes.txt")
        rec = describe(path)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: reg.send(path, rec), range(2)))
        self.assertEqual(outcomes, ["studio/home", "studio/home"])
        self.assertEqual(len(list(self.store.rglob(rec["sha256"]))), 1)
        self.assertFalse(list(self.store.rglob(".part-*")))
        reg.servers["studio"]["volumes"]["home"]["reserve_bytes"] = 10**18
        reg.save()
        old = Path("assets/manifest.yml").read_bytes()
        path.write_text("changed")
        self.cli("media import ../notes.txt --id missing", fail=True)
        self.assertEqual(Path("assets/manifest.yml").read_bytes(), old)

    def test_same_object_separate_ids_and_targeted_measurement(self):
        self.video(candidates=True)
        self.cli("media import ../moving.mp4 --id direct")
        doc = read("timeline.yml")
        doc["timeline"].append(dict(id="direct", scene="s", source=dict(media="direct")))
        save("timeline.yml", doc)
        self.cli("cut approve main")
        result = self.data("render --approved main --preview --video-bitrate 3M")
        self.assertEqual(result["size_bytes"], Path(result["target"]).stat().st_size)
        self.assertEqual(result["estimated_payload_bytes"], (3000000 + 96000) // 4)
        report = json.loads(next(Path("output").glob("*.render-*.json")).read_text())
        self.assertEqual([x["picture"]["path"] for x in report["shots"]], ["spare", "direct"])
        self.assertEqual(len(set(report["media"].values())), 1)
        doc["timeline"][0]["source"] = dict(media="missing")
        save("timeline.yml", doc)
        self.assertEqual(
            self.data("check run --shot direct --only video.dimensions")["checks"][0]["value"],
            [192, 128],
        )
        doc["timeline"][0]["source"] = dict(media="take")
        save("timeline.yml", doc)
        self.assertIn("Registered candidate", self.cli("validate", fail=True))

    def test_invalid_recipes_and_timebase(self):
        self.video()
        original = Path("cineyml.yml").read_bytes()
        for value in [
            "{recipes: {bad: [x]}}",
            "{recipes: {bad: {action: compare}}}",
            "{recipes: {bad: {action: check, checks: missing}}}",
            "{validation: {on_render: [x]}}",
            "{presets: {bad: 3}}",
            "{presets: {a: {preset: b}, b: {preset: a}}}",
        ]:
            self.cli("edit set mastering --file -", stdin=value, fail=True)
            self.assertEqual(original, Path("cineyml.yml").read_bytes())
        doc = read("timeline.yml")
        doc["timeline"][0].update(speed=[dict(until=0.5, rate=2), dict(until=1, rate=1)])
        save("timeline.yml", doc)
        self.cli(
            "effects set fade --shot view --file -",
            stdin="{type: gaussian_blur, mix: {timebase: source, points: [{frame: 0, value: 0}, {frame: 12, value: 1}]}}",
        )
        result = self.data("render --only video.frame_count --strict")
        self.assertEqual(result["frames"], 18)

    def test_all_includes_approval_and_export_needs_no_cache(self):
        self.video()
        self.cli("media import ../notes.txt --id old")
        self.cli("cut approve main")
        catalog = read("assets/manifest.yml")
        old = catalog["media"].pop("old")
        save("assets/manifest.yml", catalog)
        self.assertEqual(
            self.data("media verify --all --dry-run")["ids"], ["approval/main/old", "take"]
        )
        self.assertEqual(
            self.data("media verify --all")["results"]["approval/main/old"], ["studio/home"]
        )
        self.assertEqual(self.data("media collect --cut main --dry-run")["ids"], ["take"])
        Path("../notes.txt").write_text("Current note")
        self.cli("media import ../notes.txt --id old")
        self.cli("media export old --to ../other")
        self.assertEqual(Path("../other/old.txt").read_text(), "Current note")
        self.assertFalse(list(Path(".cineyml/cache").glob("*.txt")))
        next(self.store.rglob(old["sha256"])).unlink()
        self.assertIn("approval/main/old", self.cli("media verify --all", fail=True))

    def test_all_story_levels_and_entry_kinds(self):
        import wave

        from material import MaterialCase

        self.video()
        self.material = MaterialCase.material.__get__(self)
        MaterialCase.picture(self, "sky.png")
        with wave.open("../quiet.wav", "wb") as stream:
            stream.setparams((1, 2, 48000, 0, "NONE", ""))
            stream.writeframes(bytes(48000))
        for filename, mid in (("sky.png", "sky"), ("quiet.wav", "quiet"), ("notes.txt", "notes")):
            self.cli(f"media import ../{filename} --id {mid}")
        links = [
            dict(kind="image", media="sky", purpose="Sky"),
            dict(kind="video", media="take"),
            dict(kind="frame", media="take", frame=12),
            dict(kind="audio", media="quiet"),
            dict(kind="file", media="notes"),
            dict(kind="image", media="sky", purpose="Reflection"),
        ]
        for level in ("film", "act a", "sequence q", "scene s", "beat b --scene s", "shot view"):
            self.cli(f"edit set {level} --file -", stdin=json.dumps(dict(references=links)))
            result = self.data(f"edit get {level} --resolve-references")["resolved_references"]
            self.assertEqual([r["media"] for r in result], [r["media"] for r in links])
            self.assertEqual(result[2]["source_frame"], 12)
            self.assertEqual(result[-1]["purpose"], "Reflection")
        for kind, name in (
            ("prop", "helmet"),
            ("location", "cave"),
            ("vehicle", "craft"),
            ("character", "pilot"),
            ("costume", "suit"),
        ):
            value = dict(
                kind=kind,
                description=name,
                states={"dark": dict(description="In shadow", references=links[:1])},
            )
            self.cli(f"edit set bible {name} --file -", stdin=json.dumps(value))
        self.cli("edit set scene s --file -", stdin="{states: {cave: dark, pilot: dark}}")
        self.cli(
            "edit set shot view --file -", stdin="{states: {helmet: dark, suit: dark, craft: dark}}"
        )
        self.cli("validate --full")
        self.cli("edit set shot view --file -", stdin="{states: {helmet: missing}}", fail=True)
        self.assertEqual(
            len(self.data("edit get shot view --include-ancestors")["resolved_references"]), 36
        )

    def test_story_bible_entries_with_and_without_media(self):
        self.video()
        for kind, name in (
            ("prop", "helmet"),
            ("location", "cave"),
            ("vehicle", "craft"),
            ("character", "pilot"),
            ("costume", "suit"),
        ):
            value = dict(
                kind=kind, description=name, states={"dark": dict(description="In shadow")}
            )
            if name == "cave":
                value["states"]["dark"]["references"] = [dict(kind="frame", media="take", frame=6)]
                value["states"]["lit"] = dict(description="Lights on")
            self.cli(f"edit set bible {name} --file -", stdin=json.dumps(value))
        items = [
            dict(kind="bible", entry=name, state="dark", purpose="Continuity")
            for name in ("helmet", "cave", "craft", "pilot", "suit")
        ]
        items.append(dict(kind="bible", entry="cave"))
        for level in ("film", "act a", "sequence q", "scene s", "beat b --scene s", "shot view"):
            self.cli(f"edit set {level} --file -", stdin=json.dumps(dict(references=items)))
            result = self.data(f"edit get {level} --resolve-references")["resolved_references"]
            self.assertEqual(
                [r["entry_kind"] for r in result],
                ["prop", "location", "vehicle", "character", "costume", "location"],
            )
            self.assertEqual(result[0]["state_description"], "In shadow")
            self.assertEqual(result[1]["source_frame"], 6)
            self.assertNotIn("selected_state", result[-1])
        self.assertEqual(self.data("media collect --cut main --dry-run")["ids"], ["take"])
        board = self.data("storyboard")["shots"][0]
        self.assertEqual(len(board["resolved_references"]), 36)
        self.assertFalse(board["states"])
        self.cli("storyboard --html")
        self.cli("validate --full")
        self.cli(
            "edit set shot view --file -",
            stdin="{references: [{kind: bible, entry: helmet, state: missing}]}",
            fail=True,
        )
        self.cli(
            "edit set film --file -",
            stdin="{references: [{kind: bible, entry: missing}]}",
            fail=True,
        )

    def test_storyboard_layouts_and_receipts(self):
        import re

        self.video()
        doc = read("cineyml.yml")
        doc["cuts"] = {"alt": {"timeline": "alt.yml", "output": "output/alternate.mp4"}}
        save("cineyml.yml", doc)
        assets = read("assets/manifest.yml")
        assets["assets"].append(dict(id="gap", kind="image", description="Sketch", candidates=[]))
        save("assets/manifest.yml", assets)
        shots = read("timeline.yml")["timeline"]
        shots.append(dict(id="draft", scene="s", source=dict(asset="gap"), duration=1))
        save("timeline.yml", dict(timeline=shots))
        save("alt.yml", dict(timeline=list(reversed(shots))))
        self.assertIn("--html", self.cli("storyboard --layout desktop", fail=True))
        self.assertIn("--html", self.cli("storyboard --json --layout auto", fail=True))
        with self.assertRaises(SystemExit) as invalid:
            self.cli("storyboard --html --layout other")
        self.assertEqual(invalid.exception.code, 2)
        self.assertFalse(list(Path("output").glob("*.html")))
        paths = {}
        for layout in ("auto", "mobile", "desktop"):
            option = "" if layout == "auto" else " --layout " + layout
            suffix = "" if layout == "auto" else "-" + layout
            self.cli("storyboard --html" + option)
            path = Path("output/film.storyboard" + suffix + ".html")
            paths[layout] = path
            page = path.read_text()
            self.assertIn(f'data-layout="{layout}"', page)
            self.assertIn("Picture pending", page)
            self.assertNotIn("<script", page)
            self.assertNotIn("<video", page)
            self.assertIn('href="#shot-2">Next', page)
            self.assertIn('href="#shot-1">← Previous', page)
            self.assertLess(page.index("01 · view"), page.index("02 · draft"))
            self.assertEqual(page.count("data:image/jpeg;base64,"), 1)
            body = page.split("<body", 1)[1]
            if layout == "auto":
                baseline = body
            self.assertEqual(body, baseline)
            self.assertTrue(
                set(re.findall('href="#([^"]+)"', page)) <= set(re.findall(' id="([^"]+)"', page))
            )
            receipt = json.loads(path.with_name(f".{path.name}.cineyml.json").read_bytes())
            self.assertEqual(receipt["target"], path.as_posix())
            self.assertEqual(receipt["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.cli("storyboard --cut alt --shot view --html --layout desktop")
        excerpt = Path("output/alternate.storyboard-desktop.html").read_text()
        self.assertIn("01 · view", excerpt)
        self.assertNotIn("Picture pending</strong>", excerpt)
        self.assertNotIn('href="#shot-2"', excerpt)
        paths["desktop"].write_text("Private edits")
        self.cli("storyboard --html --layout desktop", fail=True)
        self.cli("storyboard --html --layout mobile --shot draft")
        self.assertEqual(paths["desktop"].read_text(), "Private edits")
        self.assertNotIn("data:image/jpeg;base64,", paths["mobile"].read_text())
        self.assertIn("data:image/jpeg;base64,", paths["auto"].read_text())

    def test_concept_is_offline_bounded_and_includes_unscheduled_scenes(self):
        import base64
        import io
        import re
        import wave

        from material import MaterialCase

        self.video(candidates=True)
        self.material = MaterialCase.material.__get__(self)
        MaterialCase.picture(self, "sky.png")
        self.cli("media import ../sky.png --id sky")
        self.cli("media import ../notes.txt --id appendix")
        for mid, seconds in (("long", 4), ("short", 0.25)):
            with wave.open("../" + mid + ".wav", "wb") as stream:
                stream.setparams((1, 2, 48000, 0, "NONE", ""))
                stream.writeframes(bytes(int(96000 * seconds)))
            self.cli(f"media import ../{mid}.wav --id {mid}")
        doc = read("cineyml.yml")
        doc["cuts"] = {"alt": {"timeline": "alt.yml", "output": "output/alternate.mp4"}}
        save("cineyml.yml", doc)
        save("alt.yml", dict(timeline=[]))
        script = read("screenplay.yml")
        script["characters"] = [dict(id="pilot", name="Aster")]
        script["screenplay"] = {
            "title": "Test <script>x()</script>",
            "logline": "First contact",
            "references": [dict(kind="audio", media=mid) for mid in ("long", "short")]
            + [dict(kind="file", media="appendix"), dict(kind="video", media="take")],
        }
        script["scenes"][0].update(
            content=[dict(type="dialogue", character="pilot", id="greeting", text="Who is there?")]
        )
        script["scenes"].append(dict(id="p", title="Not yet filmed", summary="A second sun"))
        save("screenplay.yml", script)
        self.cli(
            "edit set bible helmet --file -",
            stdin="{kind: prop, description: Brass helmet, states: {open: {description: Visor raised}}}",
        )
        self.cli(
            "edit set bible cave --file -",
            stdin="{kind: location, description: Dark cave, references: [{kind: image, media: sky}, {kind: frame, asset: shot, frame: 2}]}",
        )
        self.cli(
            "edit set scene p --file -",
            stdin="{references: [{kind: bible, entry: helmet, state: open}, {kind: frame, media: spare, frame: 3}]}",
        )
        self.cli(
            "edit set prompt view --file -",
            stdin="{type: image, text: Amber sky, references: [{kind: bible, entry: cave}]}",
        )
        old = Path("assets/manifest.yml").read_bytes()
        with patch("cineyml.storage.objects.call", side_effect=AssertionError):
            dry = self.data("concept export --html --dry-run")
            self.assertEqual((dry["layout"], dry["target"]), ("auto", "output/concept.html"))
            self.assertFalse(Path(dry["target"]).exists())
            for mode in ("auto", "desktop", "mobile"):
                plan = self.data(f"concept export --html --layout {mode} --dry-run")
                self.assertEqual(plan["layout"], mode)
                self.assertFalse(Path(plan["target"]).exists())
            with self.assertRaises(SystemExit) as invalid:
                self.cli("concept export --layout invalid --output output/invalid.html")
            self.assertEqual(invalid.exception.code, 2)
            self.assertFalse(Path("output/invalid.html").exists())
        result = self.data("concept export --html --audio-seconds 1")
        self.assertEqual(result["layout"], "auto")
        self.assertEqual(result["scenes"], 2)
        self.assertEqual(result["cuts"], ["main", "alt"])
        self.assertEqual(result["unavailable"], [])
        page = Path(result["target"]).read_text()
        for t in (
            "Not yet filmed",
            "A second sun",
            "Amber sky",
            "Visor raised",
            "Brass helmet",
            "Aster",
            "Who is there?",
            "frame 3",
            "&lt;script&gt;",
            "Referenced · take",
        ):
            self.assertIn(t, page)
        self.assertGreaterEqual(page.count(">View versions</a>"), 2)
        self.assertNotIn("Other versions", page)
        for bad in [
            "<video",
            "data:video",
            "<script",
            "autoplay",
            'src="http',
            "Continuity",
            str(self.base),
        ]:
            self.assertNotIn(bad, page)
        ids = re.findall(' id="([^"]+)"', page)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(set(re.findall('href="#([^"]+)"', page)) <= set(ids))
        imgs = re.findall('data:image/jpeg;base64,([^" ]+)', page)
        self.assertGreaterEqual(len(imgs), 4)
        for img in imgs:
            self.assertTrue(base64.b64decode(img).startswith(b"\xff\xd8"))
        times = []
        for clip in re.findall('data:audio/wav;base64,([^" ]+)', page):
            with wave.open(io.BytesIO(base64.b64decode(clip))) as data:
                times.append(data.getnframes() / data.getframerate())
        self.assertEqual(sorted(times), [0.25, 1])
        self.assertIn('data-layout="auto"', page)
        for mode in ("desktop", "mobile"):
            cmd = f"concept export --layout {mode} --html --audio-seconds 1"
            export = self.data(cmd)
            target = Path(f"output/concept-{mode}.html")
            self.assertEqual(export["layout"], mode)
            self.assertEqual(export["target"], str(target))
            content = target.read_text()
            self.assertIn(f'data-layout="{mode}"', content)
            screen = "screen" if mode == "mobile" else "screen and (max-width:760px)"
            self.assertIn(f'<style media="{screen}">', content)
            self.assertEqual(content.split("<body", 1)[1], page.split("<body", 1)[1])
            self.cli(cmd, fail=True)
            self.assertEqual(target.read_text(), content)
        self.cli("concept export --html", fail=True)
        self.assertEqual(Path(result["target"]).read_text(), page)
        for flags in (
            "--output ../export.html",
            "--output assets/other.html",
            "--audio-seconds 11",
            "--output output/x.mp4",
            "--no-audio --audio-seconds 1",
        ):
            self.cli(f"concept export {flags}", fail=True)
        shutil.rmtree(self.store)
        shutil.rmtree(".cineyml/cache")
        result = self.data(
            "concept export --cut main --layout mobile --no-audio --output output/silent.html"
        )
        self.assertEqual((result["layout"], result["target"]), ("mobile", "output/silent.html"))
        self.assertTrue(result["unavailable"])
        self.assertEqual(result["cuts"], ["main"])
        self.assertNotIn("data:audio", Path(result["target"]).read_text())
        self.assertEqual(old, Path("assets/manifest.yml").read_bytes())

    def test_scratch_can_hold_resolved_objects_outside_git(self):
        self.video()
        scratch = self.base / "disk"
        scratch.mkdir()
        with patch.dict(os.environ, CINEYML_SCRATCH=str(Path.cwd())):
            self.cli("media collect --all", fail=True)
        with patch.dict(os.environ, CINEYML_SCRATCH=str(scratch)):
            self.cli("media collect --all")
            copy = next(scratch.glob("cineyml-media-*/*.mp4"))
            self.assertEqual(copy.read_bytes(), Path("../moving.mp4").read_bytes())
            self.assertEqual(list(Path(".cineyml/cache").iterdir()), [])
            self.cli("validate --full")
            self.cli("cut approve main")
            self.cli("render --approved main --preview --cache")
            self.cli("package create ../alternate.zip")
            self.cli("package import ../alternate.zip --to ../restored")
            with chdir("../restored"):
                self.cli("validate --full")
            for path in [Path("approvals/main.json"), *Path("output").glob("*.render-*.json")]:
                self.assertNotIn(str(scratch), path.read_text())
            copy.unlink()
            copy.symlink_to(self.base / "moving.mp4")
            self.cli("media collect --all", fail=True)

    def subject_fixture(self):
        self.video()
        doc = read("assets/manifest.yml")
        doc["assets"] = [
            dict(id=key, kind=kind, description=key, candidates=[])
            for key, kind in [("front", "image"), ("side", "image"), ("out", "video")]
        ]
        save("assets/manifest.yml", doc)
        for key, color in (("front", "orange"), ("side", "red")):
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color={color}:s=480x320",
                    "-frames:v",
                    "1",
                    f"../{key}.png",
                ],
                check=True,
            )
            result = self.data(f"media import ../{key}.png --asset {key} --id {key}-view")
            self.cli(f"asset select {key} " + result["candidate"])
            self.cli(f"asset approve {key}")
        self.cli(
            "edit set bible ship --file -",
            stdin="""kind: vehicle
description: Craft
references: [{kind: image, asset: front}, {kind: image, asset: side}, {kind: video, media: take}]
states:
  flying: {description: Wings spread}
  resting: {description: Inside}""",
        )
        self.cli(
            "edit set prompt move --file -",
            stdin="{type: video, text: Take off, subjects: [{entry: ship, state: flying}]}",
        )
        return json.dumps({"model": "kling-video-v4_0", "prompt": {"$prompt": "move"}})

    def test_subject_identity_and_history(self):
        self.subject_fixture()
        for kind in ("prop", "costume", "location", "creature", "character", "effect"):
            self.cli(
                f"edit set bible {kind} --file -", stdin=f"{{kind: {kind}, description: Example}}"
            )
        self.assertEqual(len(self.data("subject list")), 7)
        first = self.data("subject show ship --state flying")
        self.assertEqual(first["description"], "Craft Wings spread")
        self.assertEqual(len(first["references"]), 3)
        for subjects in (
            "[{entry: ship, state: gone}]",
            "[{entry: missing}]",
            "[{entry: ship, id: 1}]",
            "[{entry: ship}, {entry: ship}]",
        ):
            self.cli("edit set prompt move --file -", stdin=f"subjects: {subjects}", fail=True)
        self.cli(
            "edit set prompt bad --file -",
            stdin="{type: music, text: Test, subjects: [{entry: ship}]}",
            fail=True,
        )
        sync = "subject sync ship --state flying --name Kite"
        status = "subject status --prompt move"
        bind = "subject bind ship --state flying --external-id ext-42"
        with patch(
            "cineyml.generation.kling_cli._app",
            return_value={"body": {"elementId": "ext-42", "name": "Kite", "type": "image"}},
        ) as app:
            self.assertEqual(self.data(sync)["creations"], 1)
            self.cli(bind)
            self.assertEqual(self.data(status)[0]["status"], "missing")
            app.assert_not_called()
            self.assertEqual(self.data(sync + " --submit")["creations"], 1)
            self.assertEqual(app.call_args.args[0][0], "element_create")
            self.assertIn("--secondary", app.call_args.args[0])
            self.assertEqual(self.data("subject sync --prompt move --submit")["creations"], 0)
            self.assertEqual(app.call_args.args[0], ["element_get", "--quiet", "ext-42"])
            self.assertEqual(self.data(status)[0]["binding"]["external_name"], "Kite")
            self.assertEqual(self.data(status + " --account alt")[0]["status"], "missing")
            self.assertEqual(self.data(status + " --via api")[0]["status"], "missing")
            self.assertEqual(
                self.data("subject status ship --state resting")[0]["status"], "missing"
            )
            self.cli(bind + " --account alt --submit")
            self.assertEqual(self.data(status + " --account alt")[0]["versions"], 1)
            self.cli("edit set bible ship --file -", stdin="{description: Changed}")
            self.assertEqual(self.data(status)[0]["status"], "changed")
            self.cli(bind + " --submit", fail=True)
            app.return_value = {"body": {"elementId": "ext-43", "name": "Kite", "type": "image"}}
            self.cli(sync + " --submit")
            self.assertEqual(len(self.data(status + " --history")[0]["history"]), 2)
            self.cli("edit set bible ship --file -", stdin="{description: Craft}")
            self.assertEqual(self.data(status)[0]["binding"]["external_id"], "ext-42")
            self.cli(
                "edit set bible ship --file -", stdin="{references: [{kind: image, asset: side}]}"
            )
            self.assertEqual(self.data(status)[0]["status"], "changed")
            app.reset_mock()
            self.cli("validate")
            self.cli("package create ../film.zip")
            with ZipFile("../film.zip") as archive:
                self.assertFalse(any(b"ext-42" in archive.read(n) for n in archive.namelist()))
            self.cli("package import ../film.zip --to ../restored")
            with (
                chdir("../restored"),
                patch.dict(os.environ, XDG_CONFIG_HOME=str(self.base / "other-user")),
            ):
                self.assertEqual(self.data(status)[0]["status"], "missing")
            app.assert_not_called()

    def test_subject_app_slots_and_failure(self):
        from cineyml.project.data import ProjectError

        data = self.subject_fixture()
        cmd = "kling app omni_ref_video --data -"
        sync = "subject sync --prompt move --submit"
        with patch("cineyml.generation.kling_cli._app") as app:
            plan = self.data(cmd, stdin=data)["subject_plan"]
            self.assertEqual((plan["images"], plan["elements"]), (2, 0))
            self.cli(cmd + " --max-references 1", stdin=data, fail=True)
            self.cli(cmd + " --subject-mode elements", stdin=data, fail=True)
            self.assertEqual(
                self.data(cmd + " --subject-mode text", stdin=data)["subject_plan"]["total"], 0
            )
            self.cli("kling element show ext-42")
            app.assert_not_called()
            app.side_effect = ProjectError("No confirmation")
            self.cli(sync, fail=True)
            self.cli(sync, fail=True)
            self.assertEqual(app.call_count, 1)
            app.side_effect = None
            app.return_value = {"body": {"elementId": "ext-42", "name": "Kite", "type": "image"}}
            self.cli("kling element list --submit")
            self.cli("kling element show ext-42 --submit")
            self.cli("subject bind ship --state flying --external-id ext-42 --submit")
            app.reset_mock()
            plan = self.data(cmd + " --max-references 1", stdin=data)["subject_plan"]
            self.assertEqual(
                (plan["images"], plan["elements"], plan["saved_image_slots"]), (0, 1, 2)
            )
            self.cli(
                cmd + " --max-elements 0 --subject-mode elements --submit", stdin=data, fail=True
            )
            self.assertEqual(
                self.data(cmd + " --max-elements 0", stdin=data)["subject_plan"]["images"], 2
            )
            manual = json.dumps(
                dict(
                    model="kling-video-v4_0",
                    prompt="<<<1>>> flies",
                    elements=[dict(id="1", bindName="Ship", type="image")],
                )
            )
            self.assertEqual(self.data(cmd, stdin=manual)["subject_plan"]["elements"], 1)
            self.cli(cmd + " --max-elements 0 --submit", stdin=manual, fail=True)
            self.assertEqual(
                self.data(cmd + " --subject-mode images", stdin=data)["subject_plan"]["images"], 2
            )
            app.assert_not_called()
            self.cli(cmd + " --subject-mode elements --submit", stdin=data)
            sent = app.call_args.args[0]
            self.assertEqual(
                json.loads(sent[sent.index("--elements") + 1]),
                [dict(id="ext-42", bindName="Kite", type="image")],
            )
            self.assertIn("<<<ext-42>>>", sent[sent.index("--prompt") + 1])
            self.assertNotIn("--image", sent)
            app.return_value = {
                "body": {"elementId": "ext-42", "name": "Someone else", "type": "image"}
            }
            self.cli(cmd + " --submit", stdin=data, fail=True)
            self.assertEqual(app.call_args.args[0][0], "element_get")
            self.cli(
                "kling app element_create --data - --submit",
                stdin=json.dumps(
                    dict(
                        name="Kite",
                        description="Airship",
                        tag="Items",
                        cover="front",
                        secondary=["side"],
                    )
                ),
            )
            self.assertIn("--cover", app.call_args.args[0])
            for op, raw in (
                ("update", '{"id":"ext-42","name":"New"}'),
                ("delete", '{"id":"ext-42"}'),
            ):
                mutation = f"kling app element_{op} --data - --submit"
                self.cli(mutation, stdin=raw, fail=True)
                self.cli(mutation + " --confirm default:ext-42", stdin=raw)
                self.assertEqual(app.call_args.args[0][:3], ["element_" + op, "--quiet", "ext-42"])

    def test_subject_developer_job(self):
        from cineyml.generation.kling_subjects import for_submission
        from cineyml.generation.model import Production
        from cineyml.project.loader import open_project

        self.subject_fixture()
        prod = read("generation.yml")
        prod["profiles"] = {
            "default": {
                "routes": {
                    "video.generate": {
                        "adapter": "kling",
                        "account": "default",
                        "model": "kling-3.0-omni",
                    }
                }
            }
        }
        prod["jobs"] = [
            dict(
                id="create",
                operation="video.generate",
                prompt="move",
                candidate_count=1,
                target_asset="out",
            )
        ]
        save("generation.yml", prod)
        sync = "subject sync ship --state flying --via api --submit"
        with (
            patch.dict(os.environ, CINEYML_KLING_DEFAULT_TOKEN="example"),
            patch("cineyml.generation.transport.api") as api,
        ):
            project = open_project(None)
            before = Production(project).request("create", ready=True)
            self.assertEqual(before["subject_plan"]["images"], 2)
            api.return_value = (
                b'{"code":0,"data":{"task_id":"taskA","task_status":"submitted"}}',
                {},
            )
            self.assertEqual(self.data(sync)["subjects"][0]["binding"]["status"], "pending")
            payload = api.call_args.args[3]
            self.assertEqual(payload["tag_list"], [{"tag_id": "o_104"}])
            self.assertIn("frontal_image", payload["element_image_list"])
            result = dict(
                task_id="taskA",
                task_status="succeed",
                task_result=dict(elements=[dict(status="succeed", element_id=74321)]),
            )
            api.return_value = (json.dumps(dict(code=0, data=result)).encode(), {})
            self.assertEqual(self.data(sync)["subjects"][0]["binding"]["external_id"], "74321")
            self.assertTrue(api.call_args.args[2].endswith("/taskA"))
            self.assertEqual(self.data("subject status --prompt move")[0]["status"], "missing")
            request = Production(project).request("create", ready=True)
            self.assertEqual(request["subject_plan"]["elements"], 1)
            self.assertNotIn("74321", json.dumps(request))
            self.assertEqual(
                for_submission(project, request)["elements"], [{"element_id": "74321"}]
            )
            self.assertIn("<<<element_1>>>", request["prompt_snapshot"]["text"])
            from cineyml.generation.engine import Engine
            from cineyml.generation.ledger import Ledger

            item = dict(id="job-X", status="submitted")
            api.side_effect = [
                (json.dumps(dict(code=0, data=data)).encode(), {}) for data in (item, [item])
            ]
            run = Engine(project).generate("create")
            self.assertEqual(run["status"], "submitted")
            self.assertNotIn("74321", json.dumps(Ledger(project).load(run["id"])))
            api.side_effect = None
            self.assertIn("/tasks?task_ids=" + item["id"], api.call_args.args[2])
            contents = api.call_args_list[-2].args[3]["contents"]
            self.assertEqual(contents[-1], dict(id="element_1", type="element", element_id="74321"))
            self.assertEqual(len(contents), 2)
            result["task_result"]["elements"][0]["element_name"] = "Craft"
            api.return_value = (json.dumps(dict(code=0, data=[result])).encode(), {})
            self.cli("subject bind ship --via api --external-id 74321 --page 2 --submit")
            self.assertIn("pageNum=2", api.call_args.args[2])
            item = dict(id="job-B", status="submitted")
            api.side_effect = [
                (json.dumps(dict(code=0, data=data)).encode(), {}) for data in (item, [item])
            ]
            prod["jobs"][0]["subject_mode"] = "images"
            save("generation.yml", prod)
            run = Engine(open_project(None)).generate("create")
            self.assertEqual(run["status"], "submitted")
            api.side_effect = None
            self.assertIn("/tasks?task_ids=" + item["id"], api.call_args.args[2])
            contents = api.call_args_list[-2].args[3]["contents"]
            self.assertEqual(
                [x["type"] for x in contents], ["prompt", "refer_image", "refer_image"]
            )

    def test_subject_categories_limits_and_private_registry(self):
        from cineyml.project.loader import open_project
        from cineyml.subjects import Bindings, Scope

        data = self.subject_fixture()
        with patch("cineyml.generation.kling_cli.shutil.which", return_value=None):
            self.cli("subject sync ship --state resting --submit", fail=True)
        self.assertEqual(self.data("subject sync ship --state resting")["creations"], 1)
        for kind in ("prop", "character", "location"):
            self.cli(
                f"edit set bible {kind} --file -",
                stdin=json.dumps(
                    dict(
                        kind=kind,
                        description="Test",
                        references=[dict(kind="image", asset=k) for k in ("front", "side")],
                    )
                ),
            )
        expect = {"prop": "Items", "location": "Scenes", "character": "Characters", "ship": "Items"}
        with patch("cineyml.generation.kling_cli._app") as app:
            scope = Scope("kling", "app", "default")
            registry = Bindings(open_project(None), scope)
            with registry.locked():
                self.cli("subject sync ship --submit", fail=True)
            prod = read("generation.yml")
            save("generation.yml", dict(**prod, budget={"EUR": 0}))
            self.cli("subject sync ship --submit", fail=True)
            save("generation.yml", prod)
            self.cli("subject sync ship --via api --video take --submit", fail=True)
            self.cli("subject sync ship --video missing", fail=True)
            self.cli("subject sync ship --image front-view --image front-view", fail=True)
            self.cli(
                "subject sync ship --image front-view --image side-view --video take", fail=True
            )
            order = self.data("subject sync ship --image side-view --image front-view")
            self.assertEqual(order["subjects"][0]["sources"], ["side-view", "front-view"])
            self.cli("subject sync ship --account '../../other'", fail=True)
            self.cli("subject sync --prompt move --name Changed", fail=True)
            self.cli(
                "kling app element_create --data - --submit",
                stdin='{"cover":"front","secondary":["side"],"video":"out","tag":"Items","name":"X","description":"Y"}',
                fail=True,
            )
            self.cli(
                "kling app text_to_video --data - --subject-mode elements --submit",
                stdin=data,
                fail=True,
            )
            app.assert_not_called()
            for key, tag in expect.items():
                app.return_value = {
                    "body": {"elementId": "ext-" + key, "name": key, "type": "image"}
                }
                self.cli(f"subject sync {key} --submit")
                cmd = app.call_args.args[0]
                self.assertEqual(cmd[cmd.index("--tag") + 1], tag)
            self.assertEqual(registry.path.stat().st_mode & 0o777, 0o600)
            app.return_value = {"body": {"elementId": "ext-video", "name": "Air", "type": "video"}}
            self.cli("subject sync ship --state flying --video take --name Air --submit")
            cmd = app.call_args.args[0]
            self.assertIn("--video", cmd)
            self.assertNotIn("--cover", cmd)
            self.cli(
                "edit set prompt move --file -",
                stdin=json.dumps(dict(subjects=[dict(entry=k) for k in expect])),
            )
            report = self.data("kling app omni_ref_video --data -", stdin=data)["subject_plan"]
            self.assertEqual(report["elements"], 4)
            self.assertEqual(report["images"], 0)
            self.assertEqual(report["saved_image_slots"], 2)
            self.cli("kling app omni_ref_video --max-elements 3 --data -", stdin=data, fail=True)
            report = self.data("concept export --html --no-audio")
            concept = Path(report["target"]).read_text()
            self.assertNotIn("ext-ship", concept)
            self.assertIn("Subject", concept)
            registry.path.chmod(0o644)
            self.cli("subject status", fail=True)
            registry.path.chmod(0o600)
            save(registry.path, dict(project=registry.project_id, records=[{}]))
            self.cli("subject status", fail=True)

    def test_mask_preserves_the_full_weight_range(self):
        from types import SimpleNamespace

        from cineyml.effects import GRADE
        from cineyml.output.effects import picture
        from cineyml.output.ffmpeg import Graph

        def patch_row(effect=None):
            graph = Graph(SimpleNamespace(frames=2, fps=24), dict(width=128, height=64), None)
            sig = graph.chain("[0:v]", ["format=yuv444p"], "start")
            sig = picture(graph, sig, [dict(enabled=True, **effect)] if effect else [], "example")
            raw = subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=gray:s=128x64:r=24:d=0.1",
                    "-filter_complex_threads",
                    "1",
                    "-filter_complex",
                    ";".join(graph.graph),
                    "-map",
                    sig,
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "yuv444p",
                    "-f",
                    "rawvideo",
                    "-",
                ]
            )
            return raw[32 * 128 : 33 * 128]

        gray = patch_row()
        grade = dict(type="grade", **{k: v[0] for k, v in GRADE.items()})
        black = dict(grade, gain=0)
        dark = patch_row(black)
        self.assertGreater(gray[0] - dark[0], 95)
        self.assertEqual(patch_row(grade), gray)
        mask = dict(shape="rectangle", width=64, height=64, x=0, y=0)
        self.assertEqual(patch_row(dict(black, mask=mask)), dark[:64] + gray[64:])
        self.assertEqual(
            patch_row(dict(black, mask=dict(mask, invert=True))), gray[:64] + dark[64:]
        )
        self.assertEqual(patch_row(dict(black, mask=dict(mask, opacity=0))), gray)
        soft = patch_row(dict(black, mask=dict(mask, feather_px=4)))
        self.assertTrue(dark[0] < soft[61] < soft[64] < soft[66] < gray[0])

    def template_job(self, tool="povray", model=False):
        self.video()
        doc = read("cineyml.yml")
        doc["render"].update(width=192, height=128, fps=24)
        doc["files"]["generation"] = "generation.yml"
        save("cineyml.yml", doc)
        assets = read("assets/manifest.yml")
        assets["assets"] = [
            dict(id=k, kind=k, description="Output", candidates=[]) for k in ("video", "image")
        ]
        save("assets/manifest.yml", assets)
        spec = dict(renderer=tool, controls={"Power": {"min": 0, "max": 1}, "Bias": {"default": 2}})
        if tool == "povray":
            Path("ball.inc").write_text(
                "sphere { 0, 0.6 pigment { color rgb Power } finish { ambient 0 emission 1 } }"
            )
            Path("world.pov").write_text("""#version 3.7;
global_settings { assumed_gamma 1.0 }
camera { orthographic location <0,0,-4> look_at 0 right 2*x up 2*y }
#include "ball.inc"
""")
            spec.update(file="world.pov", includes={"ball.inc": "ball.inc"})
        else:
            Path("world.py").write_text("""def configure(scene,ctx):
    import os
    from pathlib import Path
    assert "CINEYML_KLING_DEFAULT_TOKEN" not in os.environ
    assert not Path("/input/cineyml.yml").exists()
    assert scene["Power"]==ctx["values"]["Power"] and scene.frame_current==ctx["frame"]+1
    assert ctx["take"]==1 and scene["Bias"]==2
    assert Path("/input/texture.txt").read_text()=="Continuity"
    scene.render.engine="CYCLES"
    scene.cycles.samples=1
    scene.cycles.use_denoising=False
    for ob in scene.objects:
        if ob.type!="CAMERA":
            ob.hide_render=True
    v=scene["Power"]
    scene.world.use_nodes=True
    scene.world.node_tree.nodes.get("Background").inputs[0].default_value=(v,v,v,1)
""")
            self.cli("media import ../notes.txt --id texture")
            spec.update(file="world.py", resources={"texture.txt": "texture"})
            if model:
                from cineyml.generation.local import runtime, sandbox

                blank = self.base / "empty"
                output = self.base / "fixture"
                blank.mkdir()
                output.mkdir()
                subprocess.run(
                    [
                        *sandbox(runtime("blender"), blank, output),
                        "--background",
                        "--factory-startup",
                        "--disable-autoexec",
                        "--python-exit-code",
                        "17",
                        "--python-expr",
                        "import bpy; bpy.ops.wm.save_as_mainfile(filepath='/output/world.blend')",
                    ],
                    capture_output=True,
                    check=True,
                )
                self.cli("media import ../fixture/world.blend --id model")
                spec["model"] = "model"
        route = dict(adapter="local", programs=dict(world=spec))
        params = {"Power": dict(keyframes=[dict(frame=0, value=0), dict(frame=5, value=1)])}
        jobs = []
        for kind in ["video", "image"]:
            req = dict(width=80, height=80)
            content = dict(program="world")
            if kind == "image":
                content["frame"] = 5
            else:
                req["duration_seconds"] = 0.25
            jobs.append(
                dict(
                    id=kind,
                    operation=kind + ".render",
                    target_asset=kind,
                    content=content,
                    parameters=json.loads(json.dumps(params)),
                    requirements=req,
                    candidate_count=1,
                )
            )
        save(
            "generation.yml",
            dict(
                profiles={
                    "default": dict(
                        routes={
                            "image.render": route,
                            "video.render": json.loads(json.dumps(route)),
                        }
                    )
                },
                jobs=jobs,
            ),
        )

    def test_keyframe_controls_and_edits(self):
        self.template_job()
        values = self.data("job parameters video --frame 2")["values"]
        self.assertAlmostEqual(values["Power"], 0.4, places=13)
        self.assertEqual(values["Bias"], 2)
        controls = dict(
            interpolation="linear",
            keyframes=[dict(frame=0, value=0), dict(timecode="00:00:01:00", value=1)],
        )
        cmd = "edit set job video --file -"

        def write(curve, **kw):
            return self.cli(cmd, stdin=json.dumps(dict(parameters=dict(Power=curve))), **kw)

        old = Path("generation.yml").read_bytes()
        self.cli(cmd + " --dry-run", stdin="{parameters: {Power: 1}}")
        for value in (
            True,
            "1",
            2,
            {"points": []},
            dict(keyframes=[dict(time=0.5, value=0), dict(frame=12, value=1)]),
            dict(keyframes=[dict(frame=0, time=0, value=0)]),
            dict(controls, interpolation="code"),
        ):
            write(value, fail=True)
        for settings in ("{script: 1}", "{Bad-Name: 0}", "{take: 1}", "{}"):
            self.cli(cmd, stdin="parameters: " + settings, fail=True)
        self.assertEqual(Path("generation.yml").read_bytes(), old)
        self.cli("job parameters video --frame 0 --time 2", fail=True)
        self.cli("job parameters video --time -2", fail=True)
        self.cli("job parameters video --timecode 00:00:00:24", fail=True)
        with patch("cineyml.generation.local.invoke", side_effect=AssertionError):
            for mode, expected in [("linear", 0.25), ("hold", 0), ("smooth", 0.15625)]:
                write(dict(controls, interpolation=mode))
                for option in ("--frame 6", "--time 0.25", "--timecode 00:00:00:06"):
                    self.assertEqual(
                        self.data("job parameters video " + option)["values"]["Power"], expected
                    )
                self.assertEqual(self.data("job parameters video --time 2")["values"]["Power"], 1)
            write(0.35)
            self.assertEqual(self.data("job parameters video")["values"]["Power"], 0.35)
            self.cli("validate")
            with patch("cineyml.generation.local.shutil.which", return_value=None):
                self.cli("generate image", fail=True)
            self.assertFalse(Path("generation-runs").exists())
            self.cli("package create ../source.zip")
            with ZipFile("../source.zip") as archive:
                self.assertIn("project/world.pov", archive.namelist())
                self.assertIn("project/ball.inc", archive.namelist())
            self.cli("package import ../source.zip --to ../copy")
            self.assertEqual(Path("../copy/world.pov").read_bytes(), Path("world.pov").read_bytes())
            prod = read("generation.yml")
            program = prod["profiles"]["default"]["routes"]["image.render"]["programs"]["world"]
            for name in ("../notes.txt", "missing.pov", "ball.inc"):
                program["file"] = name
                save("generation.yml", prod)
                self.cli("validate", fail=True)

    def test_real_renderers_and_archive(self):
        from cineyml.assets import Catalog
        from cineyml.project.loader import open_project

        for tool in ("povray", "blender"):
            if not shutil.which(tool):
                if os.environ.get("CINEYML_REQUIRE_RENDERERS"):
                    self.fail(f"Missing renderer {tool}.")
                self.skipTest("Install Blender and POV-Ray for this integration test.")
        for tool in ("povray", "blender"):
            self.cli("init ../" + tool)
            with self.subTest(tool=tool), chdir("../" + tool):
                shutil.copyfile("../film/screenplay.yml", "screenplay.yml")
                self.template_job(tool, True)
                Path("../moving.mp4").unlink()
                with patch("cineyml.generation.local.invoke", side_effect=AssertionError):
                    self.cli("validate --full")
                    preview = self.data("generate video --dry-run")
                    self.assertEqual(preview["picture"]["frames"], 6)
                    self.assertTrue(preview["budget"]["local"])
                    if tool == "blender":
                        self.cli("package create ../render.zip")
                        self.cli("package import ../render.zip --to ../restored")
                        self.assertEqual(
                            Path("../restored/world.py").read_bytes(), Path("world.py").read_bytes()
                        )
                with chdir("../restored" if tool == "blender" else "."):
                    for kind in ["image", "video"]:
                        result = self.data("generate " + kind)["run"]
                        self.assertEqual(result["status"], "completed")
                        self.assertTrue(result["orders"][0]["renderer_version"])
                        catalog = Catalog(open_project(None))
                        self.assertNotIn("approval", catalog.assets[kind].value)
                        candidate = catalog.candidates[result["candidates"][0]]
                        media = candidate.verify()
                        self.assertEqual(media.kind, kind)
                        self.assertEqual(media.properties["width"], 80)
                        samples = subprocess.check_output(
                            [
                                "ffmpeg",
                                "-v",
                                "error",
                                "-i",
                                candidate.path,
                                "-pix_fmt",
                                "gray",
                                "-f",
                                "rawvideo",
                                "-",
                            ]
                        )
                        self.assertEqual(len(samples), 6400 * (1 if kind == "image" else 6))
                        centers = samples[40 * 80 + 40 :: 6400]
                        self.assertGreater(centers[-1], 100)
                        if kind == "video":
                            self.assertLess(centers[0], 10)
                            self.assertTrue(centers[0] < centers[2] < centers[5])
                            self.assertEqual(media.frame_rate, 24)
                    self.cli(
                        "asset select image " + catalog.assets["image"].value["candidates"][0]["id"]
                    )
                    self.cli("asset approve image")
                    saved = Path("assets/manifest.yml").read_bytes()
                    source = Path("world.pov" if tool == "povray" else "world.py")
                    source.write_text(
                        '#error "test"' if tool == "povray" else 'raise RuntimeError("test")'
                    )
                    self.cli("generate image", fail=True)
                    self.assertEqual(saved, Path("assets/manifest.yml").read_bytes())

    def test_external_program_boundaries(self):
        import time

        from cineyml.generation.local import collect
        from cineyml.project.data import ProjectError
        from cineyml.project.loader import open_project

        self.template_job()
        path = Path("outside")
        path.symlink_to("../notes.txt")
        folder = Path("output/unsafe")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "f000000000.png").symlink_to(self.base / "notes.txt")
        with self.assertRaises(ProjectError):
            collect(
                folder, dict(first=0, frames=1, width=80, height=80), False, time.monotonic() + 1
            )
        prod = read("generation.yml")
        spec = prod["profiles"]["default"]["routes"]["video.render"]["programs"]["world"]
        spec["resources"] = {"../input.txt": "take"}
        save("generation.yml", prod)
        self.cli("validate", fail=True)
        spec.pop("resources")
        spec["file"] = "alias.pov"
        Path("alias.pov").symlink_to("world.pov")
        save("generation.yml", prod)
        self.cli("validate", fail=True)
        Path("alias.pov").unlink()
        path.unlink()
        Path("private.blend").write_bytes(b"BLENDER-v500")
        subprocess.run(["git", "add", "-f", "private.blend"], check=True)
        with self.assertRaises(ProjectError):
            open_project(None).check_git()
