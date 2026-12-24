"""Drehbuch in Erzählreihenfolge mit lokalen Figuren- und Beat-Zuordnungen."""

from dataclasses import dataclass

from .project.data import Field, ProjectError
from .project.loader import Project


def _identified(parent: Field, name: str, required=(), optional=()) -> dict[str, Field]:
    result = {}
    if name not in parent.value:
        return result
    for item in parent[name].items():
        item.fields(("id", *required), optional)
        key = item["id"].text()
        if key in result:
            item["id"].fail(f"Duplicate ID “{key}”.")
        result[key] = item
    return result


def _texts(item: Field, *names: str):
    for name in names:
        if name in item.value:
            item[name].text()


def _reference(item: Field, key: str, valid, description: str):
    if key in item.value and item[key].text() not in valid:
        item[key].fail(f"{description} “{item[key].value}” is unknown.")


@dataclass
class Screenplay:
    film: Field
    characters: dict[str, Field]
    scenes: dict[str, Field]
    beats: dict[str, set[str]]
    dialogues: dict[str, Field]

    def scene(self, name: str) -> Field:
        if name not in self.scenes:
            raise ProjectError(f"Unknown scene “{name}”.")
        return self.scenes[name]


def read_screenplay(project: Project) -> Screenplay:
    doc = project.document(project.file("screenplay"))
    doc.fields(("screenplay", "characters", "scenes"), ("acts", "sequences"))
    film = doc["screenplay"]
    film.fields(optional=("title", "logline", "synopsis", "treatment", "tone", "references"))
    _texts(film, *(k for k in film.value if k != "references"))
    acts = _identified(doc, "acts", ("title",), ("summary", "references"))
    seqs = _identified(doc, "sequences", ("title",), ("act", "summary", "references"))
    for entry in [*acts.values(), *seqs.values()]:
        _texts(entry, "title", "summary")
        _reference(entry, "act", acts, "Act")
    characters = _identified(
        doc,
        "characters",
        ("name",),
        ("description", "age", "age_range", "visual_traits", "role", "voice", "notes"),
    )
    for character in characters.values():
        _texts(character, "name", "description", "age_range", "role", "voice", "notes")
        if "age" in character.value:
            age = character["age"]
            if not (type(age.value) is int and age.value >= 0):
                age.text()
        if "visual_traits" in character.value:
            traits = character["visual_traits"]
            if isinstance(traits.value, list):
                for entry in traits.items():
                    entry.text()
            else:
                traits.text()

    scenes = _identified(
        doc,
        "scenes",
        optional=(
            "title",
            "references",
            "heading",
            "number",
            "act",
            "sequence",
            "direction",
            "states",
            "visual_style",
            "sound_style",
            "summary",
            "beats",
            "content",
            "notes",
        ),
    )
    numbers = set()
    beats = {}
    all_beats = set()
    dialogues = {}
    numbered = any("number" in s.value for s in scenes.values())
    for name, scene in scenes.items():
        row = scene.value
        if not ("title" in row or "heading" in row):
            scene.fail("The scene needs title or heading.")
        _texts(scene, "title", "summary", "notes")
        if "heading" in row:
            head = scene["heading"]
            if isinstance(head.value, str):
                head.text()
            else:
                head.fields(optional=("interior_exterior", "location", "time"))
                if not head.value:
                    head.fail("Heading is empty.")
                _texts(head, *head.value)
        if numbered:
            if "number" not in row:
                scene.fail("Every numbered scene must have a number.")
            number = scene["number"].positive(integer=True)
            if number in numbers:
                scene["number"].fail("Duplicate scene number.")
            numbers.add(number)
        if "act" in row and "sequence" in row:
            scene.fail("Reference either an act or a sequence.")
        _reference(scene, "act", acts, "Act")
        _reference(scene, "sequence", seqs, "Sequence")
        units = _identified(scene, "beats", ("summary",), ("references",))
        for beat, unit in units.items():
            unit["summary"].text()
            if beat in all_beats:
                unit["id"].fail(f"Duplicate beat ID “{beat}”.")
            all_beats.add(beat)
        beats[name] = set(units)
        for part in scene["content"].items() if "content" in row else []:
            part.fields(("type", "text"), ("id", "character", "direction", "beat"))
            part["text"].text()
            _reference(part, "beat", units, "Beat in this scene")
            kind = part["type"].text()
            if kind == "action":
                part.fields(("type", "text"), ("beat",))
            elif kind == "dialogue":
                part.fields(("type", "text", "id", "character"), ("direction", "beat"))
                _reference(part, "character", characters, "Character")
                _texts(part, "direction")
                key = part["id"].text()
                if key in dialogues:
                    part["id"].fail(f"Duplicate dialogue ID “{key}”.")
                dialogues[key] = part
            else:
                part["type"].fail("Expected action or dialogue.")
    if numbered:
        scenes = dict(sorted(scenes.items(), key=lambda pair: pair[1].value["number"]))
    return Screenplay(film, characters, scenes, beats, dialogues)


def scene_title(scene: Field) -> str:
    row = scene.value
    if "title" in row:
        return row["title"]
    heading = row["heading"]
    if isinstance(heading, str):
        return heading
    return " · ".join(heading[k] for k in ("interior_exterior", "location", "time") if k in heading)


def describe_scene(script: Screenplay, name: str) -> str:
    scene = script.scene(name)
    row = scene.value
    lines = [f"{name} · {scene_title(scene)}"]
    if "summary" in row:
        lines.append(row["summary"])
    for part in row.get("content", []):
        if part["type"] == "action":
            lines.append(part["text"])
        else:
            person = script.characters[part["character"]].value["name"]
            direction = f" ({part['direction']})" if "direction" in part else ""
            lines.append(f"{person}{direction} · {part['text']}")
    return "\n".join(lines)


def describe_character(script: Screenplay, name: str) -> str:
    if name not in script.characters:
        raise ProjectError(f"Unknown character “{name}”.")
    person = script.characters[name].value
    lines = [f"{name} · {person['name']}"]
    labels = {
        "description": "Description",
        "age": "Age",
        "age_range": "Age range",
        "visual_traits": "Appearance",
        "role": "Role",
        "voice": "Voice",
        "notes": "Notes",
    }
    for key, label in labels.items():
        if key in person:
            value = person[key]
            if isinstance(value, list):
                value = ", ".join(value)
            lines.append(f"{label} · {value}")
    return "\n".join(lines)
