"""Regiekontext auflösen, ohne Schnitt, Prompts oder Freigaben zu verändern."""

from dataclasses import dataclass

from .assets import Catalog
from .project.data import Field
from .screenplay import Screenplay, scene_title
from .timeline import Shot

NOTES = {
    "shot_size": "Einstellungsgröße",
    "perspective": "Perspektive",
    "focal_length": "Brennweite",
    "light": "Licht",
    "camera": "Kamera",
    "acting": "Spiel",
}
DETAILS = {
    "description": "Beschreibung",
    "clothing": "Kleidung",
    "injuries": "Verletzungen",
    "props": "Requisiten",
    "voice": "Stimme",
}
STYLES = {"visual_style": "Bildstil", "sound_style": "Klangstil"}
KINDS = {"character", "location", "costume", "prop", "vehicle"}


@dataclass(frozen=True)
class Direction:
    title: str
    sequence: str | None
    notes: dict
    states: dict
    styles: dict
    dialogue: list


def _keys(field: Field):
    if not isinstance(field.value, dict):
        field.fail("Erwarte eine Zuordnung von IDs.")
    for key in field.value:
        Field(key, field.file, field.key).text()
        yield key


class Bible:
    def __init__(self, script: Screenplay, catalog: Catalog):
        self.catalog = catalog
        self.script = script
        self.entries = {}
        self.verified = {}
        self.scenes = {}
        project = catalog.project
        base = ({}, {}, {})
        if "bible" in project.manifest.value["files"]:
            doc = project.document(project.file("bible"))
            doc.fields(optional=("entries", "direction", "states", *STYLES))
            if "entries" in doc.value:
                for ref in doc["entries"].items():
                    entry = project.document(ref) if isinstance(ref.value, str) else ref
                    self._entry(entry)
            base = self._context(doc, base)
        for key, scene in script.scenes.items():
            self.scenes[key] = self._context(scene, base)

    def _references(self, row: Field, style=None):
        refs = []
        if "references" not in row.value:
            return refs
        for ref in row["references"].items():
            ref.fields(("asset", "kind"))
            name = ref["asset"].text()
            asset = self.catalog.assets.get(name)
            if not asset:
                ref["asset"].fail(f"Unbekanntes Referenz-Asset „{name}“.")
            kind = ref["kind"].text()
            if (
                kind != asset.value["kind"]
                or (style == "visual_style" and kind not in {"image", "video"})
                or (style == "sound_style" and kind not in {"speech", "sound", "music"})
            ):
                ref.fail(f"Medienart der Referenz „{name}“ passt nicht.")
            if "approval" not in asset.value:
                ref.fail(f"Referenz „{name}“ hat keine Freigabe.")
            if name not in self.verified:
                candidate = self.catalog.get_candidate(name, asset["approval"]["candidate"])
                candidate.verify()
                self.catalog.project.bind(candidate.path, candidate.record.value["sha256"])
                self.verified[name] = {
                    "asset": name,
                    "kind": kind,
                    "candidate": candidate.id,
                    "sha256": candidate.record.value["sha256"],
                }
            refs.append(self.verified[name])
        return refs

    def _entry(self, entry: Field):
        entry.fields(("id", "kind", "description"), ("character", "references", "states"))
        name = entry["id"].text()
        kind = entry["kind"].text()
        if kind not in KINDS:
            entry["kind"].fail("Unbekannte Art des Bibeleintrags.")
        if name in self.entries:
            entry["id"].fail(f"Doppelte Bibel-ID „{name}“.")
        info = {
            "kind": kind,
            "description": entry["description"].text(),
            "references": self._references(entry),
        }
        if "character" in entry.value:
            key = entry["character"].text()
            if kind != "character" or key not in self.script.characters:
                entry["character"].fail("Unpassende oder unbekannte Drehbuchfigur.")
            info["character"] = key
            if voice := self.script.characters[key].value.get("voice"):
                info["voice"] = voice
        states = {}
        if "states" in entry.value:
            for key in _keys(entry["states"]):
                state = entry["states"][key]
                state.fields(optional=(*DETAILS, "references"))
                details = {k: state[k].text() for k in DETAILS if k in state.value}
                references = self._references(state)
                if not details and not references:
                    state.fail("Ein Zustand braucht Angaben oder Referenzen.")
                states[key] = {
                    **info,
                    **details,
                    "state": key,
                    "references": info["references"] + references,
                }
        self.entries[name] = states

    def _context(self, row: Field, parent):
        notes, states, styles = map(dict, parent)
        for key in STYLES:
            if key in row.value:
                ref = row[key]
                style = self.catalog.project.document(ref) if isinstance(ref.value, str) else ref
                style.fields(("description",), ("references",))
                styles[key] = {
                    "description": style["description"].text(),
                    "references": self._references(style, key),
                }
        if "direction" in row.value:
            direction = row["direction"]
            direction.fields(optional=tuple(NOTES))
            for key in direction.value:
                notes[key] = direction[key].text()
        if "states" in row.value:
            for name in _keys(row["states"]):
                ref = row["states"][name]
                if name not in self.entries:
                    ref.fail(f"Unbekannte Bibel-ID „{name}“.")
                key = ref.text()
                if key not in self.entries[name]:
                    ref.fail(f"Unbekannter Zustand „{key}“ für „{name}“.")
                states[name] = self.entries[name][key]
        return notes, states, styles

    def for_shot(self, shot: Shot) -> Direction:
        scene = self.script.scene(shot.scene)
        notes, states, styles = self._context(shot.source, self.scenes[shot.scene])
        assigned = {s["dialogue"] for s in shot.source.value.get("sfx", []) if "dialogue" in s}
        lines = []
        for line in scene.value.get("content", []):
            if line["type"] != "dialogue":
                continue
            if assigned and line["id"] not in assigned:
                continue
            if not assigned and shot.beats and line.get("beat") and line["beat"] not in shot.beats:
                continue
            lines.append(
                {
                    **line,
                    "speaker": self.script.characters[line["character"]].value["name"],
                    "assigned": bool(assigned),
                }
            )
        return Direction(
            scene_title(scene), scene.value.get("sequence"), notes, states, styles, lines
        )
