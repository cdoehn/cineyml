"""Lesbare Hilfe direkt aus dem vollständigen argparse-Befehlsbaum."""

import os
import re
from argparse import _SubParsersAction
from itertools import groupby
from textwrap import wrap

ARGS = {
    "AUDIO": "Media ID of a recording or a video with an audio stream.",
    "METHOD": "HTTP method from kling endpoints, GET or POST.",
    "ROUTE": "Exact path from kling endpoints. Retain the literal {id} if present.",
    "TOOL": "Official app command. Use who_am_i for live models and account for credits.",
    "VIDEO": "Video media ID. For motion this overrides the source of --shot.",
    "LEFT": "Media ID of the video or image ending the first shot.",
    "RIGHT": "Media ID of the video or image opening the next shot.",
    "LEVEL": "Choose film, act, sequence, scene, beat, shot, character, prompt, job, bible, encoding or mastering.",
    "ENTRY": "Stable ID, required except for film, encoding or mastering.",
    "DELIVERY": "Project-relative path to the delivery directory containing delivery.json.",
    "LANGUAGE": "Language code from finish.subtitles, such as en or de.",
    "DIRECTORY": "Project directory containing cineyml.yml.",
    "FILE": "A local source to import into your SSH media library.",
    "ASSET-ID": "Asset ID from the media manifest.",
    "CANDIDATE-ID": "ID of a candidate registered for this asset.",
    "CUT-ID": "Use main or a cut ID from cuts in cineyml.yml.",
    "CHARACTER-ID": "Character ID from screenplay.yml.",
    "SCENE-ID": "Scene ID from screenplay.yml.",
    "JOB-ID": "ID of a production job.",
    "PROMPT-ID": "ID of a prompt definition.",
    "RUN-ID": "ID of a saved production run.",
    "ALIAS": "Local alias of a Kling element.",
}
EXAMPLES = {
    "inspect homography": "--shot panel --frame 12 --json",
    "inspect sound": "cue --json",
    "inspect output": "--animatic --json",
    "inspect sync": "take cue --json",
    "kling endpoints": "--match 4.5 --json",
    "kling api": "GET /tasks --account studio --query task_ids=123 --dry-run --json",
    "kling app": "account --submit --json",
    "inspect motion": "take --region 300 120 160 90 --expect left --json",
    "inspect join": "opening closing --json",
    "edit get": "scene station --json",
    "edit set": "film --field synopsis --file - --dry-run --json",
    "deliver create": "cinema --fps 24 --subtitles en --subtitles de --bake",
    "deliver check": "output/delivery-cinema-example --json",
    "subtitles export": "en --cut main",
    "": "doctor --json",
    "asset import": "station-wide ../station.png",
    "asset show": "station-wide --json",
    "asset select": "station-wide cand-example",
    "asset approve": "station-wide",
    "audio analyze": "assets/media/speech",
    "audio export": "--cut main",
    "cut approve": "cinema",
    "cut status": "cinema --json",
    "element create": "mara --dry-run",
    "element delete": "mara --confirm studio:42 --dry-run",
    "element show": "mara",
    "generate": "job-station-gong --dry-run",
    "init": "my-film",
    "job show": "job-station-gong",
    "prompt show": "night",
    "render": "--animatic --scene station --passage 2 --scale 0.5",
    "run resume": "run-example",
    "run status": "run-example --json",
    "screenplay show": "scene-001",
    "screenplay character": "mara",
    "storyboard": "--html --layout mobile",
    "validate": "--full",
    "doctor": "--json",
}
NOTES = {
    "sheet": "Use media IDs from the project library. A draft stays separate from the approved sheet. A view is an anatomical view of the character. Review likeness manually.",
    "variant": "The cut owns timing and shared audio. A new source is selected for animatics. Use variant approve for the film. Changes accept --dry-run. Comparison HTML stays in the output directory.",
    "review": "Read full renders only. Supply --html or --frames-dir to extract images. Otherwise report the sample plan. Older receipts cannot verify an edit. A stale or inconsistent pair fails. JSON uses cineyml-review-1.",
    "cache": "Private FFprobe facts can be rebuilt. Use --dry-run before cleanup. Neither source media nor cached render sections are deleted.",
    "inspect homography": "Coordinates are normalized to the canvas. The matrix maps source to destination before screen overlays. Use a static corners or pose mapping, or animate one form using local keyframes. The project stays unchanged.",
    "edit get": "Use edit get shot ID --json to read motion, shake and homography. Use inspect homography --shot ID --frame N to evaluate the projected corners.",
    "edit set": "Omitted fields stay intact. Lists are replaced in full. Use null to remove a field. For perspective, pipe a YAML homography mapping with corners, pose or keyframes into edit set shot ID --file - --dry-run. Omit --dry-run to save.",
    "concept": "All working cuts and all screenplay scenes are included by default. Only still images and short, manually played audio excerpts are embedded. Use --cut to restrict the edit. Only current selections, used sources and explicit references carry previews and source notes. The private HTML includes prompts. Keep a project package for all alternatives.",
    "init": "Register at least one writable target first with server setup HOST. This creates a format 2.0 project with its own Git repository.",
    "server": "Set up passwordless OpenSSH and verify the host key first. Connection details stay in the private user configuration. Use localhost for a library on this machine.",
    "volume": "Use --mount for removable disks. The registered directory identity is checked before access. Allow room for staging and a reserve.",
    "media note": "Source positions belong to the original. Add a YAML mapping with text, optional scope (whole, picture, audio) and one of frame, frames, timestamp, timestamps or range. Frames start at zero. Times are seconds. Ranges exclude the end. Use references for purposeful links and origin: true for an attached generation record. JSON reads work offline. Changes update only the assets manifest.",
    "media origin": "Use --file with a YAML mapping of known fields such as prompt, negative_text, effective_text, provider, model, settings and ordered inputs with media IDs. Omit unknown values, secrets, URLs and paths. Alternatively recover the exact result with --run. Recorded history is protected. A draft prints editable JSON. No job is submitted.",
    "media": "Media IDs name immutable originals. Imports verify SHA-256. Export writes an independent copy. Use --dry-run before bulk transfers.",
    "package": "Source archives contain the project's private footage and documents in clear text. Keep them outside the project. Verify an archive before transferring it.",
    "migrate": "Back up the film first. Inspect --dry-run before --apply. Keep the private migration journal and the original files until recovery is complete.",
    "check": "Checks are optional. Choose --only ID, --checks SET or --all. Strict mode returns a failure for unsuccessful checks. Existing media are preserved.",
    "mastering": "Editing a profile does not approve a new cut. Measure loudness first. Dynamic processing requires an explicit audio mode.",
    "effects": "Effects run in list order. Use bypass to retain parameters and enable to restore the step. Preview edits with --dry-run.",
    "encoding": "MP4 uses H.264 and AAC. A video bitrate replaces CRF or vice versa. Select maxrate and bufsize together.",
    "inspect sync": "Coincidence is evaluated independently per brightness change. The same sound can match more than once. Use --delay-ms for the expected lag. The command never moves a clip.",
    "kling": "Use managed generate jobs for budgets, a local ledger and recovery. Direct submissions are separate. The app login and developer token use separate balances. No live requests without --submit.",
    "inspect": "Motion, edit and sound analysis use NumPy and video analysis uses OpenCV. Projection inspection and receipt verification need neither library. Unclear means insufficient evidence. No files are created.",
    "inspect output": "No optional libraries required. A missing file, wrong cut or digest mismatch fails the check. Keep both files together when copying to another project checkout. This does not establish that the current edit is up to date.",
    "edit": "Fields omitted from a patch stay intact. Lists are replaced in full. Use null to remove an optional field. Imports, selections and approvals are separate decisions.",
    "": "Use --help after any command or subcommand. Start with doctor, then run server setup HOST, init and validate. Project paths are relative to the film directory.",
    "deliver": "Freeze the cut with cut approve first. Delivery uses the approved originals. To check a delivery again, use the project-relative path printed by deliver create.",
    "subtitles": "Find language codes in finish.subtitles. Use render --subtitles to burn captions into the picture. A separate SRT file only needs the caption text and timing.",
    "audio": "Export uses the cut's mix, including levels and effects. Solo and mute apply only to monitoring with render --animatic.",
    "asset": "Selecting a candidate changes the film only after you approve it with asset approve.",
    "render": "By default, render the entire cut. Selections follow edit order and exclude the end boundary. Excerpts and previews get separate files in the output directory.",
    "cut": "The main cut uses files.timeline. An approval records the edit and media references as a text file under approvals/ that you can commit to Git.",
    "element": "Creation and deletion use the active account. Check the target and possible costs with --dry-run first.",
    "generate": "Each call without --dry-run starts a new run. After an interruption, check run status first.",
    "run": "Status and cost reports use local records. Resuming a run may order additional paid variants.",
    "storyboard": "Shots appear in edit order. The HTML file embeds thumbnails and opens offline.",
    "screenplay": "Story order can differ from edit order.",
}


def children(parser):
    return next((a.choices for a in parser._actions if isinstance(a, _SubParsersAction)), {})


def pages(parser):
    yield parser
    for sub in children(parser).values():
        yield from pages(sub)


# Die sechs Rollen entsprechen der Terminalhilfe von SpecRoad.
COLORS = {
    "heading": "1;38;2;255;204;136",
    "command": "1;38;2;244;183;206",
    "option": "1;38;2;195;203;255",
    "literal": "38;2;165;229;224",
    "rule": "38;2;168;132;155",
    "note": "38;2;208;177;194",
}
TOKEN = re.compile(r"(?<![\w-])(?:(?P<option>--[\w-]+|-h)|(?P<literal>cineyml))\b")


def _terminal(stream):
    try:
        if stream is None or not stream.isatty():
            return False, 76
    except AttributeError, OSError, ValueError:
        return False, 76
    try:
        columns = os.get_terminal_size(stream.fileno()).columns or 76
    except AttributeError, OSError, ValueError:
        columns = 76
    color = "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"
    return color, max(32, min(100, columns))


def page(parser, *, stream=None):
    """Erst Klartext umbrechen, dann die sichtbaren Teile einfärben."""
    color, width = _terminal(stream)
    lines = []

    def paint(role, text):
        return f"\033[{COLORS[role]}m{text}\033[0m" if color and text else text

    def syntax(text):
        return TOKEN.sub(lambda match: paint(match.lastgroup, match[0]), text) if color else text

    def paragraph(text, prefix="", continuation=""):
        for line in wrap(
            text,
            width - len(prefix),
            subsequent_indent=continuation,
            break_long_words=False,
            break_on_hyphens=False,
        ):
            lines.append(paint("rule", prefix) + syntax(line))

    def section(title):
        rule = "  " + "─" * min(42, width - len(title) - 2)
        lines.extend(["", paint("heading", title) + paint("rule", rule)])

    def entry(label, note, hint):
        head = syntax(label) if label.startswith("-") else paint("command", label)
        if len(label) + len(note) + 3 <= width:
            lines.append(head + paint("note", f" ({note})"))
        else:
            lines.append(head)
            lines.append(paint("note", f"  ({note})"))
        paragraph(hint, "  ")

    key = parser.prog.removeprefix("cineyml").strip()
    group = key.partition(" ")[0]
    lines.extend([paint("heading", "CineYML  /  Help"), paint("rule", "─" * width)])
    paragraph(parser.description)
    section("Usage")
    project = group not in ("doctor", "init", "")
    prefix = "cineyml [--project DIRECTORY] " if project else "cineyml "
    paragraph(prefix + " ".join(filter(None, (key, parser.syntax))), continuation="    ")

    subs = children(parser)
    if subs:
        section("Commands")
        letters = groupby(sorted(subs), lambda name: name[0].upper())
        for index, (letter, keys) in enumerate(letters):
            if index:
                lines.append("")
            lines.append(paint("heading", letter))
            names = list(keys)
            for i, name in enumerate(names):
                node = subs[name]
                last = i + 1 == len(names)
                lines.append(paint("rule", "└─ " if last else "├─ ") + paint("command", name))
                indent = "   " if last else "│  "
                paragraph(node.description, indent + "  ")
                branches = sorted(children(node).items())
                for j, (verb, sub) in enumerate(branches):
                    end = j + 1 == len(branches)
                    label = indent + ("└─ " if end else "├─ ")
                    lines.append(paint("rule", label) + paint("command", f"{name} {verb}"))
                    paragraph(sub.description, indent + ("     " if end else "│    "))
                    for subname, child in sorted(children(sub).items()):
                        lines.append("     " + paint("command", f"{name} {verb} {subname}"))
                        paragraph(child.description, "       ")

    positional = [
        a for a in parser._actions if not a.option_strings and not isinstance(a, _SubParsersAction)
    ]
    if positional:
        section("Arguments")
        for i, a in enumerate(positional):
            label = parser.syntax.split()[i].strip("[]")
            hint = a.help if a.help and a.help != "==SUPPRESS==" else ARGS[label]
            if key == "init":
                hint = "New or empty directory for the film project."
            if key == "audio analyze":
                hint = "Directory of WAV recordings, relative to the project root."
            entry(label, "required" if a.required else "optional", hint)
    section("Options")
    if project:
        entry(
            "--project DIRECTORY",
            "optional, before the command",
            "By default, search the current directory and its parents for a project.",
        )
    for a in parser._actions:
        if not a.option_strings:
            continue
        label = ", ".join(a.option_strings)
        if a.metavar:
            label += " " + (" ".join(a.metavar) if isinstance(a.metavar, tuple) else a.metavar)
        entry(label, "required" if a.required else "optional", a.help)
    section("Exit codes")
    for code, meaning in enumerate(
        ("Success", "Project, media or execution error", "Invalid command or arguments")
    ):
        first, *rest = wrap(meaning, width - 3)
        lines.append(paint("literal", f"{code}  ") + first)
        lines.extend("   " + line for line in rest)
    for prefix in (key, key.rpartition(" ")[0], group):
        if prefix in NOTES:
            section("Notes")
            paragraph(NOTES[prefix])
            break
    section("Examples")
    # Beispiele bleiben auch auf schmalen Terminals als eine Zeile kopierbar.
    if subs:
        lines.append(syntax(parser.prog + " " + sorted(subs)[0] + " --help"))
    if key in EXAMPLES or not subs:
        lines.append(syntax((parser.prog + " " + EXAMPLES.get(key, "--json")).strip()))
    return "\n".join(lines) + "\n"
