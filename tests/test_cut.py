"""AK-29, AK-30 und AK-54 bis zu den absoluten Bild- und Samplepositionen."""

from fractions import Fraction

from material import MaterialCase

from cineyml.cut import arrange
from cineyml.project.data import ProjectError
from cineyml.project.loader import open_project
from cineyml.sources import resolve_clips


def shot(name, duration, transition=None, **extra):
    row = dict(id=name, scene="bahnhof", source={"asset": "ort"}, duration=duration, **extra)
    if transition:
        row["transition"] = transition
    return row


def blend(duration):
    return {"type": "crossfade", "duration": duration}


class CutTests(MaterialCase):
    def edit(self, *shots):
        entries = []
        for row in shots:
            path = f"timeline/{row['id']}.yml"
            self.put(path, {"timeline": [row]})
            entries.append({"include": path})
        self.put("timeline.yml", {"timeline": entries})

    def cut(self):
        project = open_project(str(self.root))
        clips, notes, _ = resolve_clips(project, "validate")
        return arrange(project, clips, notes), notes

    def test_round_absolute_boundaries_and_trim_audio(self):
        self.edit(shot("a", 0.1), shot("b", 0.1))
        cut, _ = self.cut()
        first, second = cut.placements
        self.assertEqual(
            (first.first_frame, first.end_frame, second.first_frame, second.end_frame), (0, 3, 3, 5)
        )
        self.assertEqual(
            (first.end_sample, second.first_sample, second.end_sample), (4800, 4800, 9600)
        )
        self.assertEqual(second.shot_time(Fraction(3, 20)), Fraction(1, 20))
        self.edit(shot("a", 0.1))
        cut, _ = self.cut()
        self.assertEqual((cut.frames, cut.samples), (3, 5760))
        self.assertEqual(cut.placements[-1].end_sample, cut.samples)

    def test_float_is_not_rounded_to_a_tie_during_parsing(self):
        self.edit(shot("a", 0.1))
        path = self.root / "timeline/a.yml"
        path.write_text(
            path.read_text().replace("duration: 0.1", "duration: 0.09999999999999999999999")
        )
        self.assertEqual(self.cut()[0].frames, 2)

    def test_hard_cut_and_shared_overlap(self):
        self.edit(shot("a", 4), shot("b", 3))
        self.assertEqual(self.cut()[0].frames, 175)
        self.edit(shot("a", 4, blend(1), audio_transition=blend(1)), shot("b", 3))
        cut, notes = self.cut()
        self.assertEqual(notes, [])
        self.assertEqual((cut.duration, cut.frames, cut.samples), (6, 150, 288000))
        self.assertEqual(
            (cut.placements[1].first_frame, cut.placements[1].first_sample), (75, 144000)
        )
        self.assertEqual(cut.placements[1].source_time(Fraction(7, 2)), Fraction(1, 2))
        self.assertEqual(cut.placements[0].audio_transition.duration, 1)

    def test_neighbor_change_and_final_fade(self):
        a, b, c = shot("a", 4, blend(1)), shot("b", 3), shot("c", 0.5)
        self.edit(a, b, c)
        self.cut()
        self.edit(a, c, b)
        error = self.cli("validate", success=False)
        self.assertIn("timeline/a.yml", error)
        self.assertIn("timeline/c.yml", error)
        self.edit(b, a)
        cut, notes = self.cut()
        self.assertEqual(cut.duration, 7)
        self.assertIn("following shot", notes[0])
        self.assertIsNone(cut.placements[-1].transition)
        self.edit(
            shot("a", 4, {"type": "dip_to_white", "duration": 1}),
            shot("b", 3, {"type": "fade_to_black", "duration": 1}),
        )
        cut, notes = self.cut()
        self.assertEqual(cut.duration, 8)
        self.assertEqual(cut.placements[-1].transition.kind, "fade_to_black")

    def test_three_file_overlap_and_half_second_boundary(self):
        self.edit(shot("a", 4, blend(0.75)), shot("b", 1, blend(0.75)), shot("c", 4))
        error = self.cli("validate", success=False)
        self.assertIn("Three overlapping", error)
        for label in "abc":
            self.assertIn(f"timeline/{label}.yml", error)
        self.edit(shot("a", 4, blend(0.5)), shot("b", 1, blend(0.5)), shot("c", 4))
        self.assertEqual(self.cut()[0].duration, 8)

    def test_invalid_or_invisible_transition_and_short_shot(self):
        for a, b in [
            (shot("a", 0.01), shot("b", 1)),
            (shot("a", 4, blend(0.01)), shot("b", 3)),
            (shot("a", 1, blend(0)), shot("b", 1)),
            (shot("a", 1, {"type": "unbekannt"}), shot("b", 1)),
        ]:
            self.edit(a, b)
            with self.assertRaisesRegex(ProjectError, "timeline/a.yml"):
                self.cut()
