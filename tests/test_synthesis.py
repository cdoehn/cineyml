"""AK-26. Reale WAV-Dateien aus der isolierten CLI und Gegenproben."""

import json
import os
import shutil
from pathlib import Path
from unittest.mock import patch

from material import MaterialCase
from test_audio import magnitude, waveform
from test_render import streams

from cineyml.generation.engine import Engine
from cineyml.project.data import ProjectError
from cineyml.project.loader import open_project

ORCHESTRA = """<CsoundSynthesizer>
<CsOptions>
</CsOptions>
<CsInstruments>
sr = 48000
ksmps = 32
nchnls = 1
0dbfs = 1
instr 1
{instrument}
endin
</CsInstruments>
<CsScore>
i 1 0 $duration_seconds
</CsScore>
</CsoundSynthesizer>
"""

TONE = "aSignal oscili 0.1, $frequency_hz\nout aSignal"


class SynthTests(MaterialCase):
    def setUp(self):
        super().setUp()
        settings = self.get()
        settings["files"].update(generation="generation.yml", runs_dir="generation-runs")
        settings["render"].update(width=128, height=72)
        self.put("cineyml.yml", settings)
        self.program = self.root / "gong.csd"
        self.program.write_text(ORCHESTRA.format(instrument=TONE))
        self.job = dict(
            id="gong",
            target_asset="gong",
            operation="sound.synthesize",
            candidate_count=1,
            content={"program": "gong"},
            parameters={"frequency_hz": 440},
            requirements={"duration_seconds": 0.25},
        )
        self.route = dict(adapter="csound", programs={"gong": "gong.csd"}, output_format="wav")
        self.save()

    def save(self):
        self.put(
            "generation.yml",
            {
                "jobs": [self.job],
                "profiles": {"default": {"routes": {"sound.synthesize": self.route}}},
            },
        )

    def test_validation_does_not_execute(self):
        with (
            patch("cineyml.generation.csound._synthesize", side_effect=AssertionError),
            patch("cineyml.generation.csound._runtime"),
        ):
            preview = Engine(open_project(str(self.root))).preview("gong")
        self.assertEqual(preview["program"]["path"], "gong.csd")
        self.assertFalse((self.root / "generation-runs").exists())
        self.route["programs"]["gong"] = "../outside.csd"
        self.save()
        self.assertIn("project directory", self.cli("validate", success=False))

    def test_missing_isolation_is_fatal(self):
        engine = Engine(open_project(str(self.root)))
        with patch(
            "cineyml.generation.csound._runtime",
            side_effect=ProjectError("Zugriffsbeschränkung fehlt"),
        ):
            with self.assertRaisesRegex(ProjectError, "Zugriffsbeschränkung"):
                engine.generate("gong")
        self.assertEqual(self.asset("gong")["candidates"], [])

    def installed(self):
        if not (
            shutil.which("csound")
            and (Path(shutil.which("csound")).resolve().parent / "libcsound64.so.7.0").is_file()
        ):
            if os.environ.get("CINEYML_REQUIRE_CSOUND"):
                self.fail("Csound-7-Paket fehlt.")
            self.skipTest("Csound-7-Paket optional")

    def generate(self):
        result = json.loads(self.cli("generate", "gong", "--json"))["run"]
        self.assertEqual(result["status"], "completed")
        self.assertNotIn("prompt_snapshot", result)
        self.assertTrue(result["csound_version"].startswith("7."))
        return result

    def test_two_gongs_music_and_offline_cut(self):
        self.installed()
        self.cli("validate")
        preview = json.loads(self.cli("generate", "gong", "--dry-run", "--json"))
        self.assertTrue(preview["budget"]["local"])
        first = self.generate()
        cid = first["candidates"][0]
        self.approve("gong", cid)
        self.job["parameters"]["frequency_hz"] = 220
        self.save()
        second = self.generate()
        self.assertNotEqual(first["results"][0]["sha256"], second["results"][0]["sha256"])
        self.assertEqual(self.asset("gong")["approval"]["candidate"], cid)
        self.job["target_asset"] = "musik"
        self.job["parameters"] = {"tempo_bpm": 88}
        self.program.write_text(
            ORCHESTRA.format(instrument="a1 oscili 0.2, $tempo_bpm * 4\nout a1")
        )
        self.save()
        music = self.generate()
        self.assertEqual(music["kind"], "music")
        self.assertEqual(len(self.asset("musik")["candidates"]), 1)
        self.assertEqual(json.loads(self.cli("run", "status", first["id"], "--json"))["run"], first)
        self.git("add", ".")
        tracked = self.git("ls-files")
        self.assertIn("gong.csd", tracked)
        self.assertIn(first["id"] + ".yml", tracked)
        self.assertNotIn(".wav", tracked)
        self.scene({"asset": "ort"}, duration=1, sfx=[{"asset": "gong"}])
        env = os.environ.copy()
        tools = self.base / "schnitt"
        tools.mkdir()
        for name in ("cineyml", "ffmpeg", "ffprobe", "git"):
            (tools / name).symlink_to(shutil.which(name))
        env["PATH"] = str(tools)
        self.cli("render", env=env)
        film = self.root / "output/film.mp4"
        self.assertEqual(streams(film)[0]["nb_read_frames"], "25")
        self.assertGreater(magnitude(waveform(film), 0.05, 440), 0.03)
        self.approve("gong", second["candidates"][0])
        self.cli("render", env=env)
        self.assertGreater(magnitude(waveform(film), 0.05, 220), 0.03)

    def test_source_audio_and_forbidden_runtime_path(self):
        self.installed()
        self.job["inputs"] = [dict(asset="musik", role="source_audio")]
        self.save()
        self.assertIn("requires approval", self.cli("validate", success=False))
        cid = self.register("musik", self.audio())
        self.approve("musik", cid)
        self.program.write_text(ORCHESTRA.format(instrument='a1 diskin2 "sample_1", 1\nout a1'))
        result = self.generate()
        self.assertEqual(result["resolved_inputs"][0]["candidate"], cid)
        self.assertEqual(
            result["resolved_inputs"][0]["sha256"], self.asset("musik")["candidates"][0]["sha256"]
        )
        self.program.write_text(
            ORCHESTRA.format(
                instrument='Sbad strcat "/tmp/", "fremd.wav"\niCheck filevalid Sbad\n' + TONE
            )
        )
        self.cli("generate", "gong", success=False)
        self.assertEqual(len(self.asset("gong")["candidates"]), 1)

    def test_control_curve_uses_job_time(self):
        self.installed()
        # The second instrument instance starts after the ramp. No sound is needed for this test.
        text = (
            ORCHESTRA.format(
                instrument="""kPower CineYML_Power
kBias CineYML_Bias
kTick timek
printks "CY-CONTROL %.0f %.9f %.2f\\n", 0.01, kTick, kPower, kBias
aZero init 0
out aZero"""
            )
            .replace("instr 1", '#include "cineyml.inc"\ninstr 1')
            .replace("i 1 0 $duration_seconds", "i 1 0 0.125\ni 1 0.125 0.125")
        )
        self.program.write_text(text)
        self.job["parameters"] = dict(
            Power=dict(keyframes=[dict(frame=0, value=0), dict(time=0.1, value=1)])
        )
        self.route["programs"]["gong"] = dict(
            file="gong.csd", controls=dict(Power=dict(min=0, max=1), Bias=dict(default=2))
        )
        self.save()
        values = json.loads(self.cli("job", "parameters", "gong", "--time", "0.05", "--json"))
        self.assertEqual(values["values"], dict(Power=0.5, Bias=2))
        import re
        import subprocess

        checked = []
        original = subprocess.run

        def observe(cmd, *args, **kwargs):
            result = original(cmd, *args, **kwargs)
            if cmd[0] == "/usr/bin/bwrap":
                checked.extend(re.findall(rb"CY-CONTROL (\d+) ([0-9.]+) ([0-9.]+)", result.stderr))
            return result

        with patch("subprocess.run", observe):
            run = Engine(open_project(str(self.root))).generate("gong")
        self.assertEqual(run["status"], "completed", run.get("error"))
        self.assertGreater(len(checked), 18)
        for tick, power, bias in checked:
            self.assertAlmostEqual(float(power), min(1, (int(tick) - 1) / 150), places=6)
            self.assertEqual(float(bias), 2)
        self.assertGreater(int(checked[-1][0]), 300)
        self.assertEqual(run["orders"][0]["parameters"]["Power"]["points"], [[0.0, 0], [0.1, 1]])
        self.program.write_text(text.replace('#include "cineyml.inc"', ""))
        self.assertIn("cineyml.inc", self.cli("validate", success=False))
