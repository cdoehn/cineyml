"""One private offline reading copy of a film. Never embed a video or an attachment."""

import base64
import hashlib
import io
import os
import wave
from fractions import Fraction
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..assets import Catalog
from ..commands import emit, group, leaf
from ..cut import arrange
from ..generation.adapters import protected
from ..generation.references import expanded, links
from ..project.data import Field, ProjectError, sync_directory
from ..project.loader import open_project
from ..project.paths import resolve
from ..provenance import describe
from ..screenplay import read_screenplay, scene_title
from ..storage.objects import cached
from ..timecode import code, frames
from . import HTML_SUFFIXES
from .concept_scope import Scope
from .ffmpeg import _command

STYLE = """
*{box-sizing:border-box}html{scroll-padding-top:6rem}body{margin:0;color:#242531;background:#f6f3eb;
font:16px/1.58 system-ui,sans-serif;overflow-wrap:anywhere}main,header>div,nav>div,footer{max-width:1120px;
margin:auto;padding:0 4vw}header{background:#192d36;color:#fff;padding:56px 0 42px;border-top:6px solid #efae63}
h1,h2,h3,h4,summary,p,figure,dl{margin:0}h1,h2,h3{font-family:Georgia,serif;font-weight:400;line-height:1.13}
h1{font-size:clamp(2.6rem,7vw,5.6rem);margin:.23em 0}h2{font-size:2.4rem;margin:0 0 1rem}
h3{font-size:1.65rem;margin:.28rem 0 .6rem}p,dd{white-space:pre-line}p+p{margin-top:.7rem}
header p{max-width:68ch;font:1.3rem/1.5 Georgia,serif;color:#fce7d1}small,dt,nav a{font:600 .76rem/1.5 system-ui;
letter-spacing:.065em;text-transform:uppercase;color:#46605f}header small{color:#efbd81}
header .stats{margin-top:24px;color:#c5dad8;font-size:.95rem}nav{background:#fffdfa;position:sticky;top:0;
border-bottom:1px solid #c9c6bb;z-index:2}nav>div{display:flex;gap:1.7rem;overflow:auto;padding-block:16px}
nav a{white-space:nowrap;text-decoration:none}a,summary{color:#15625e;text-underline-offset:.2em}
a:hover,summary:hover{color:#923e1c}a:focus-visible,summary:focus-visible{outline:3px solid #c97b39}
section{margin:3rem 0}article{padding:clamp(15px,3vw,30px);margin:14px 0;background:#fffefa;
border:1px solid #ded9cb;border-radius:12px}article:target,figure:target{outline:3px solid #e8ab68}
article>div+div,article>p+div,article>p+dl,article>dl+div,details{margin-top:1rem}
dl{display:grid;grid-template-columns:minmax(85px,21%) minmax(0,1fr);gap:.6rem 1rem}dd{margin:0}
dl dl{display:block}dl dl dt:not(:first-child){margin-top:.35em}ul,ol{padding-left:1.3em;margin:.35rem 0}
li+li{margin-top:.36rem}summary{cursor:pointer;font-weight:600}details{border-top:1px solid #ded9cb;padding-top:.7rem}
details[open] summary{margin-bottom:1rem}blockquote{border-left:3px solid #d59a53;margin:1rem 0;
padding:.5rem 1rem;background:#fbf4e9}img,audio{display:block;max-width:100%;margin:auto}
img{border-radius:7px;max-height:430px}audio{width:100%}figcaption{color:#566;font-size:.84rem;margin-top:.4rem}
figure{margin:.8rem 0;min-width:0}figure a{display:block}article .grid,.grid{display:grid;
grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:1rem}
.grid article{margin:0}.grid .grid{display:block}.grid img{max-height:270px}
.links{display:flex;flex-wrap:wrap;gap:.45rem;margin-top:.55rem}
.links a{font-size:.87rem;background:#e8f0ed;padding:.28rem .65rem;border-radius:6px;text-decoration:none}
.beat{margin:.7rem 0;padding-left:.9rem;border-left:2px solid #d1dcd4}.empty{color:#85532d;font-style:italic}
hr{border:0;border-top:1px solid #ded9cb;margin:1.3rem 0}footer{margin:4rem auto 2rem}time{font-variant-numeric:tabular-nums}
#idea>.grid{margin-top:1rem}
.cover{display:grid;grid-template-columns:1.55fr 1fr;align-items:center;gap:2rem}
.cover img{width:100%;aspect-ratio:16/10;object-fit:cover;border:1px solid #ffffff32}
.scene-image{margin:12px 0;display:block;background:#182c34;border-radius:8px}
.scene-image img{max-height:270px;object-fit:contain}
main,.cover>div,.grid>*,dd{min-width:0}
@media screen and (min-width:1000px){
html[data-layout=desktop]{scroll-padding-top:2rem}
[data-layout=desktop] :is(header>div,footer,.reader){max-width:1360px}
[data-layout=desktop] .reader{display:grid;grid-template-columns:12rem minmax(0,1fr);
gap:3vw;padding-inline:4vw;margin:auto;align-items:start}
[data-layout=desktop] main{padding:0;width:100%}
[data-layout=desktop] nav{top:2rem;margin-top:3rem;border:1px solid #ded9cb;border-radius:12px;
max-height:calc(100vh - 4rem);overflow:auto}
[data-layout=desktop] nav>div{display:grid;gap:0;padding:10px}
[data-layout=desktop] nav a{padding:.8rem;border-radius:6px}
[data-layout=desktop] nav a:hover,[data-layout=desktop] nav a:focus-visible{background:#e8f0ed}}
@media print{body{background:white;color:black}nav,audio,footer{display:none}header{background:white;color:black}
header p,header small,header .stats{color:black}figure,h3,.beat{break-inside:avoid}a{color:inherit}}
"""

PHONE = """
html{scroll-padding-top:7rem}
main,header>div,nav>div,footer{max-width:40rem;padding-inline:clamp(14px,4vw,25px)}
.cover,dl{display:block}.cover img{max-height:250px;object-fit:contain;margin-top:1.2rem}
header{padding:26px 0}h1{font-size:clamp(2.2rem,8vw,3rem)}header p{font-size:1.12rem}
nav>div{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0;padding-block:3px}
nav a:first-child{display:none}
nav a,.links a,footer a{display:flex;align-items:center;justify-content:center;min-height:44px}
nav a{font-size:.72rem;white-space:normal;text-align:center;letter-spacing:.03em}
nav a:active,.links a:active{background:#e8f0ed}
section{margin:2rem 0}h2{font-size:2rem}h3{font-size:1.45rem}
article{padding:16px}article .grid,.grid{grid-template-columns:minmax(0,1fr)}
dt{margin-top:.6rem}summary{min-height:44px;padding-block:.6rem}details{padding-top:.2rem}
.links a{max-width:100%;font-size:.96rem}
@media(max-height:460px){nav{position:static}html{scroll-padding-top:1rem}}
"""


def register(commands):
    root = group(commands, "concept", "Read a film project as an offline, illustrated concept.")
    leaf(
        root,
        "export",
        "Create one private HTML file with scenes, stills, bible entries and optional audio excerpts. Existing files are protected.",
        "--html --layout mobile --audio-seconds 5 --json",
        execute,
        [],
        [
            ("--html", "Export a standalone HTML document. This is the default format."),
            (
                "--layout MODE",
                "Choose auto (default, responsive), desktop (side navigation on wide screens) "
                "or mobile (one column with touch controls at any width).",
                dict(choices=tuple(HTML_SUFFIXES), default="auto"),
            ),
            (
                "--cut ID",
                "Limit the edit and its media to one cut. Default all cuts. Story references remain shared.",
            ),
            (
                "--output FILE",
                "New HTML file in the output folder. Defaults by layout are concept.html, "
                "concept-desktop.html and concept-mobile.html.",
            ),
            (
                "--audio-seconds N",
                "Maximum seconds per snippet, from 1 to 10. Default 5.",
                dict(type=int),
            ),
            ("--no-audio", "Omit every sound excerpt and retain the written sound notes."),
            ("--dry-run", "List the scope without loading media or writing a file."),
        ],
    )


def text(value):
    return escape(protected(str(value)))


def anchor(*parts):
    return "i" + hashlib.sha256(repr(parts).encode()).hexdigest()[:20]


def link(label, *parts):
    return f'<a href="#{anchor(*parts)}">{text(label)}</a>'


def facts(row, omit=()):
    if isinstance(row, dict):
        body = "".join(
            f"<dt>{text(k).replace('_', ' ')}</dt><dd>{facts(v)}</dd>"
            for k, v in row.items()
            if k not in omit and v is not None
        )
        return f"<dl>{body}</dl>" if body else ""
    if isinstance(row, list):
        return "<ul>" + "".join("<li>" + facts(v) + "</li>" for v in row) + "</ul>" if row else ""
    return text(row)


def drawer(label, body):
    if not body:
        return ""
    return f"<details><summary>{text(label)}</summary>{body}</details>"


def panel(tag, title, body, *key):
    ident = f' id="{anchor(*key)}"' if key else ""
    return f"<article{ident}><small>{text(tag)}</small><h3>{text(title)}</h3>{body}</article>"


def section(key, title, body):
    return f'<section id="{key}"><h2>{text(title)}</h2>{body}</section>' if body else ""


def extract(path, *, seconds=0, frame=0, start=0, rect=None, study=False):
    """Only decode the selected stream through a previously resolved descriptor."""
    with path.open("rb", buffering=0) as source:
        fd = source.fileno()
        args = [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "fd",
            "-fd",
            str(fd),
            "-i",
            "fd:",
        ]
        if seconds:
            args += [
                "-map",
                "0:a:0",
                "-vn",
                "-ss",
                str(float(start)),
                "-t",
                str(seconds),
                "-ar",
                "24000",
                "-ac",
                "2",
                "-f",
                "s16le",
                "-",
            ]
        else:
            trim = (
                f"trim=start_frame={frame}"
                if frame
                else f"setpts=PTS-STARTPTS,trim=start={float(start):.9f}"
            )
            if rect:
                x, y, w, h = rect
                trim += f",crop=iw*{w}:ih*{h}:iw*{x}:ih*{y}:exact=1"
            args += [
                "-map",
                "0:v:0",
                "-an",
                "-vf",
                trim
                + f",scale=w='min(iw,{2048 if study else 880})':h='min(ih,{2048 if study else 560})':force_original_aspect_ratio=decrease:reset_sar=1",
                "-frames:v",
                "1",
                "-c:v",
                "mjpeg",
                "-q:v",
                "4",
                "-f",
                "image2pipe",
                "-",
            ]
        raw = _command(args, fds=(fd,), timeout=120)
    if not raw:
        raise ProjectError("Empty preview.")
    if seconds:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as stream:
            stream.setparams((2, 2, 24000, 0, "NONE", ""))
            stream.writeframes(raw[: seconds * 24000 * 4])
        raw = buf.getvalue()
    return base64.b64encode(raw).decode("ascii")


class Reader:
    def __init__(self, project, seconds, cuts, single):
        self.project = project
        self.catalog = Catalog(project)
        self.seconds = seconds
        self.scope = Scope(self.catalog, cuts, single=single)
        self.entries = self.scope.entries
        self.styles = []
        self.posters = {}
        self.missing = set()
        self.shots = {}
        self.scene_links = {}
        self.scene_stills = {}
        self.pictures = {}
        self.images = self.sounds = 0

    def preview(self, mid, *, frame=0, start=0, sound=False, label=None, rect=None, study=False):
        if not mid:
            return '<p class="empty">No source selected.</p>'
        if mid not in self.scope.roles:
            raise ProjectError("Preview outside the concept scope.")
        item = self.project.dictionary[mid]
        kind = item["kind"]
        sound = sound or kind == "audio"
        caption = text(label or mid)
        if sound and not self.seconds or kind == "file":
            return f"<p>{caption} · {text(kind)}</p>"
        key = (item["sha256"], sound, frame, start, tuple(rect or ()), study)
        if key in self.pictures:
            return f"<figure>{self.pictures[key]}<figcaption>{caption}</figcaption></figure>"
        if key in self.posters:
            return (
                '<div class="links">' + link(label or mid, "preview", self.posters[key]) + "</div>"
            )
        index = len(self.posters)
        self.posters[key] = index
        ident = f' id="{anchor("preview", index)}"'
        try:
            path = cached(self.project, mid)
            raw = extract(
                path,
                seconds=self.seconds if sound else 0,
                frame=frame,
                start=start,
                rect=rect,
                study=study,
            )
            if sound:
                self.sounds += 1
                tag = f'<audio controls preload="none" aria-label="{caption}" src="data:audio/wav;base64,{raw}"></audio>'
            else:
                self.images += 1
                # Reuse image data in the cover, scenes, edit and media cards without scripts.
                self.styles.append(f'img.p{index}{{content:url("data:image/jpeg;base64,{raw}")}}')
                tag = f'<img class="p{index}" alt="{caption}">'
                self.pictures[key] = tag
        except ProjectError, OSError:
            self.missing.add(mid)
            tag = '<span class="empty">Preview unavailable</span>'
        return f"<figure{ident}>{tag}<figcaption>{caption}</figcaption></figure>"

    def versions(self, asset):
        if (
            asset
            and sum(
                c["media"] in self.scope.roles
                for c in self.catalog.assets[asset].value["candidates"]
            )
            > 1
        ):
            return "<p><small>" + link("View versions", "asset", asset) + "</small></p>"
        return ""

    def refs(self, owner):
        if "references" not in owner.value:
            return ""
        cards = []
        for r in expanded(self.catalog, owner):
            title = r.get("purpose") or r.get("group_purpose") or r.get("media") or r.get("entry")
            target = ""
            if "entry" in r:
                name = r["entry"]
                state = r.get("selected_state")
                target = link(name + " · " + state if state else name, "entry", name)
                if state:
                    target += " " + text(r.get("state_description") or "")
            if "media" in r:
                frame = r.get("source_frame", r.get("frame", 0))
                label = f"{title} · frame {frame}" if r["kind"] == "frame" else title
                target += self.preview(r["media"], frame=frame, label=label, rect=r.get("rect"))
                target += self.versions(r.get("asset"))
            elif r.get("group_purpose"):
                target += " · " + text(r["group_purpose"])
            cards.append("<div>" + target + "</div>")
        return '<div class="grid">' + "".join(cards) + "</div>" if cards else ""

    def states(self, row):
        labels = []
        for name, value in row.get("states", {}).items():
            labels.append(link(f"{name} · {value}", "entry", name))
        return '<div class="links">' + "".join(labels) + "</div>" if labels else ""

    def cut(self, project, clips, notes):
        placements = {}
        if clips and all(c.duration is not None for c in clips):
            try:
                placements = {p.clip.shot.id: p for p in arrange(project, clips, notes).placements}
            except ProjectError:
                notes.append("Timing unavailable. Check the edit and finishing resources.")
        key = project.cut_id
        body = ""
        for index, c in enumerate(clips, 1):
            shot = c.shot
            row = shot.source.value
            place = placements.get(shot.id)
            stamp = code(place.first_frame, project.fps) if place else "Timing pending"
            duration = f"{float(c.duration):g} s" if c.duration is not None else "Open duration"
            self.scene_links.setdefault(shot.scene, []).append(
                link(f"{key} · {index:02} · {shot.id}", "shot", key, shot.id)
            )
            self.shots[key, shot.id] = shot.scene
            mid = c.picture.media_id
            pic = self.preview(
                mid, start=c.source_start, frame=row.get("frame_map", [0])[0], label=c.description
            )
            pic += self.versions(c.picture.asset)
            if mid and shot.scene not in self.scene_stills:
                image = self.pictures.get(
                    (
                        self.project.dictionary[mid]["sha256"],
                        False,
                        row.get("frame_map", [0])[0],
                        c.source_start,
                        (),
                        False,
                    )
                )
                if image:
                    self.scene_stills[shot.scene] = (
                        f'<a class="scene-image" href="#{anchor("shot", key, shot.id)}">{image}</a>'
                    )
            if mid and row.get("video_audio"):
                pic += self.preview(
                    mid, start=c.source_start, sound=True, label=f"{mid} · original sound"
                )
            sounds = "".join(
                self.preview(
                    t.source.media_id, label=f"{t.group} · {t.source.media_id or t.source.asset}"
                )
                for t in c.sounds
            )
            info = link(shot.scene, "scene", shot.scene) + " · " + text(c.picture.status)
            info += self.states(row)
            info += facts(
                row, ("source", "scene", "id", "description", "references", "states", "frame_map")
            )
            info += self.refs(shot.source)
            if "frame_map" in row:
                info += drawer("Source frames", text(row["frame_map"]))
            body += panel(
                f"{index:02} / {stamp} · {duration}",
                shot.id,
                '<div class="grid"><div>' + pic + sounds + "</div><div>" + info + "</div></div>",
                "shot",
                key,
                shot.id,
            )
        if not clips:
            body = '<p class="empty">No shots in this cut yet.</p>'
        if project.layout:
            body += drawer("Picture and sound tracks", facts(project.layout.value))
        if project.finish:
            body += drawer("Finishing and subtitles", facts(project.finish.value))
        if notes:
            body += drawer("Edit notes", facts(notes))
        return f"<h3>{text(key)} · {text(project.fps)} fps</h3>" + body

    def story(self, script):
        project = self.project
        doc = project.document(project.file("screenplay"))
        intro = facts(script.film.value, ("title", "logline", "references")) + self.refs(
            script.film
        )
        for group_name, label in (("acts", "Act"), ("sequences", "Sequence")):
            if group_name in doc.value:
                intro += '<div class="grid">'
                for row in doc[group_name].items():
                    name = row.value["id"]
                    info = facts(row.value, ("id", "title", "references")) + self.refs(row)
                    intro += panel(f"{label} · {name}", row.value["title"], info, group_name, name)
                intro += "</div>"
        index = ""
        scenes = ""
        for i, (name, scene) in enumerate(script.scenes.items(), 1):
            title = scene_title(scene)
            row = scene.value
            number = row.get("number", i)
            index += link(f"{number:02} · {title}", "scene", name)
            parts = [link(row[k], k + "s", row[k]) for k in ("act", "sequence") if k in row]
            content = " · ".join(parts) + self.states(row) + self.scene_stills.get(name, "")
            if "summary" in row:
                content += f"<p>{text(row['summary'])}</p>"
            for part in row.get("content", []):
                line = text(part["text"])
                if part["type"] == "dialogue":
                    person = script.characters[part["character"]].value["name"]
                    direction = " · " + text(part["direction"]) if "direction" in part else ""
                    content += (
                        f"<blockquote><b>{text(person)}</b>{direction}<p>{line}</p></blockquote>"
                    )
                else:
                    content += f"<p>{line}</p>"
            if "beats" in row:
                for beat in scene["beats"].items():
                    content += f'<div class="beat"><small>Beat · {text(beat.value["id"])}</small><p>{text(beat.value["summary"])}</p>{self.refs(beat)}</div>'
            content += self.refs(scene)
            content += facts(
                row,
                (
                    "id",
                    "title",
                    "number",
                    "summary",
                    "content",
                    "references",
                    "states",
                    "act",
                    "sequence",
                    "beats",
                    "heading",
                ),
            )
            if "title" in row and "heading" in row:
                content += facts({"heading": row["heading"]})
            content += (
                '<div class="links">' + "".join(self.scene_links.get(name, [])) + "</div>"
                if name in self.scene_links
                else '<p class="empty">No shot scheduled in this selection.</p>'
            )
            scenes += panel(f"Scene {number:02} · {name}", title, content, "scene", name)
        return intro, '<div class="links">' + index + "</div>" + scenes if scenes else ""

    def bible(self, script):
        body = ""
        for name, person in script.characters.items():
            body += panel(
                f"Character · {name}", person.value["name"], facts(person.value, ("name", "id"))
            )
        if "bible" in self.project.manifest.value["files"]:
            doc = self.project.document(self.project.file("bible"))
            body += facts(doc.value, ("entries", "states")) + self.states(doc.value)
        for name, entry in self.entries.items():
            row = entry.value
            from .studies import STYLE, render

            info = facts(
                row, ("id", "kind", "states", "references", "character_sheets")
            ) + self.refs(entry)
            for study in self.scope.studies[name]:
                info += STYLE + render(self.project, study, preview=self.preview)
            if "states" in row:
                info += '<div class="grid">'
                for key in row["states"]:
                    state = entry["states"][key]
                    info += (
                        '<div class="beat"><small>State</small><h4>'
                        + text(key)
                        + "</h4>"
                        + facts(state.value, ("references", "character_sheets"))
                        + self.refs(state)
                        + "</div>"
                    )
                info += "</div>"
            body += panel("Bible · " + row["kind"], name, info, "entry", name)
        return body

    def prompts(self):
        if "generation" not in self.project.manifest.value["files"]:
            return ""
        doc = self.project.document(self.project.file("generation"))
        body = ""
        if "prompts" in doc.value:
            for prompt in doc["prompts"].items():
                row = prompt.value
                info = facts(row, ("id", "type", "references", "subjects")) + self.refs(prompt)
                for subject in row.get("subjects", []):
                    label = subject["entry"] + (
                        " · " + subject["state"] if "state" in subject else ""
                    )
                    info += "<p>Subject · " + link(label, "entry", subject["entry"]) + "</p>"
                body += panel("Prompt · " + row["type"], row["id"], info)
        for job in doc.value.get("jobs", []):
            body += drawer(
                "Job · " + text(job.get("id", "")),
                facts(
                    {
                        k: v
                        for k, v in job.items()
                        if k in ("operation", "prompt", "target_asset", "inputs", "count")
                    }
                ),
            )
        return body

    def record_links(self, rows):
        lines = []
        for item in rows:
            mid = item["media"]
            label = link(mid, "media", mid) if mid in self.scope.roles else text(mid)
            purpose = item.get("purpose") or item.get("role")
            if purpose:
                label += " · " + text(purpose)
            if mid not in self.scope.roles:
                lines.append("<li>" + label + "</li>")
                continue
            source = self.project.dictionary[mid]
            frame = item.get("source_frame", item.get("frame"))
            if frame is None and "timecode" in item and source.get("frame_rate"):
                frame = frames(Field(item["timecode"], "Origin"), Fraction(source["frame_rate"]))
            rect = item.get("rect")
            if isinstance(rect, dict):
                rect = [rect[k] for k in ("x", "y", "width", "height")]
            if frame is not None or rect:
                label += self.preview(mid, frame=frame or 0, rect=rect, label=mid)
            label += facts(
                item,
                (
                    "media",
                    "role",
                    "purpose",
                    "source_index",
                    "availability",
                    "approved",
                    "source_frame",
                ),
            )
            lines.append("<li>" + label + "</li>")
        return "<ol>" + "".join(lines) + "</ol>" if lines else ""

    def annotations(self, mid):
        body = ""
        origin = self.scope.origins.get(mid)
        if origin:
            status = describe(origin, self.project.dictionary)
            label = (
                "Generation · " + origin["source"] + (" · incomplete" if status["partial"] else "")
            )
            body += drawer(
                label, facts(origin, ("inputs",)) + self.record_links(origin.get("inputs", []))
            )
        for note in self.scope.notes.get(mid, []):
            heading = " · ".join(
                [note["id"], note.get("scope", "whole"), note.get("status", "open")]
            )
            info = f"<p>{text(note['text'])}</p>"
            info += facts(note, ("id", "scope", "status", "text", "references"))
            info += self.record_links(links(self.catalog, Field(note, "Media note")))
            body += f'<div class="beat"><small>Source · {text(heading)}</small>{info}</div>'
        return body

    def library(self):
        assets = []
        for name, asset in self.catalog.assets.items():
            row = asset.value
            approved = row.get("approval", {}).get("candidate")
            selected = row.get("selection", {}).get("candidate")
            choices = []
            for item in row["candidates"]:
                mid = item["media"]
                if mid not in self.scope.roles:
                    continue
                cid = item["id"]
                label = (
                    "Approved"
                    if cid == approved
                    else "Selected draft"
                    if cid == selected
                    else "Referenced"
                )
                choices.append((cid != approved, link(f"{label} · {mid} · {cid}", "media", mid)))
            if choices:
                content = "<p>" + text(row["description"]) + "</p>"
                content += '<div class="links">' + "".join(v for _, v in sorted(choices)) + "</div>"
                assets.append(panel(row["kind"], name, content, "asset", name))
        sources = []
        for mid, roles in self.scope.roles.items():
            item = self.project.dictionary[mid]
            content = self.preview(mid)
            if item["kind"] == "file":
                content = f"<p>{text(item.get('name', mid))} · {text(item['mime_type'])} · {item['size_bytes']:,} bytes</p>"
            title = " · ".join([item["kind"], *sorted(roles)])
            sources.append(panel(title, mid, content + self.annotations(mid), "media", mid))
        return "".join(assets) + (
            '<div class="grid">' + "".join(sources) + "</div>" if sources else ""
        )

    def page(self, script, layout):
        project = self.project
        title = script.film.value.get("title", project.manifest.value["project"]["title"])
        logline = script.film.value.get("logline", "")
        edit = "".join(self.cut(*cut) for cut in self.scope.cuts)
        intro, scenes = self.story(script)
        groups = [
            ("idea", "Film", intro),
            ("scenes", "Scenes", scenes),
            ("cuts", "Edit", edit),
            ("bible", "Film bible", self.bible(script)),
            ("prompts", "Prompts", self.prompts()),
            ("library", "Media", self.library()),
        ]
        nav = "".join(f'<a href="#{key}">{label}</a>' for key, label, body in groups if body)
        content = "".join(section(*row) for row in groups)

        def count(n, word, plural=None):
            return f"{n} {word if n == 1 else plural or word + 's'}"

        stats = " · ".join(
            (
                count(len(script.scenes), "scene"),
                count(len(self.shots), "shot"),
                count(len(self.entries), "bible entry", "bible entries"),
                count(self.images, "still"),
                count(len(self.scope.roles), "source"),
                count(self.scope.note_count, "note"),
                count(self.sounds, "sound excerpt"),
            )
        )
        hero = next(iter(self.scene_stills.values()), "")
        header = ' class="cover"' if hero else ""
        screen = "screen" if layout == "mobile" else "screen and (max-width:760px)"
        return f"""<!doctype html>
<html lang="en" data-layout="{layout}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; media-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{text(title)} · Film concept</title><style>{STYLE}{"".join(self.styles)}</style>
<style media="{screen}">{PHONE}</style></head>
<body id="top"><header><div{header}><div><small>CineYML / Film concept</small><h1>{text(title)}</h1>
<p>{text(logline)}</p><div class="stats">{stats}</div></div>{hero}</div></header>
<div class="reader"><nav aria-label="Contents"><div><a href="#top">↑ Top</a>{nav}</div></nav>
<main>{content}</main></div><footer><small>Private reading copy · Source stills and excerpts</small> · <a href="#top">Back to top</a></footer></body></html>"""


def execute(args):
    project = open_project(args.project, args.cut)
    if not project.portable:
        raise ProjectError("Migrate the film to format 2.0 before exporting a concept.")
    if args.audio_seconds is not None and (args.no_audio or not 1 <= args.audio_seconds <= 10):
        raise ProjectError("Choose --no-audio or --audio-seconds from 1 to 10.")
    seconds = 0 if args.no_audio else args.audio_seconds or 5
    name = "concept" + HTML_SUFFIXES[args.layout]
    output = args.output or str((project.output / name).relative_to(project.root))
    target = resolve(project.root, Field(output, "Concept export"))
    if (
        target != project.root / output
        or target.suffix.lower() != ".html"
        or not target.is_relative_to(project.output)
        or target == project.output
        or ".." in Path(output).parts
    ):
        raise ProjectError("Use a new HTML filename inside the output folder without links.")
    if os.path.lexists(target):
        raise ProjectError("Concept already exists. Choose another --output file.")
    script = read_screenplay(project)
    cuts = [args.cut] if args.cut else ["main", *project.manifest.value.get("cuts", {})]
    reader = Reader(project, seconds, cuts, args.cut is not None)
    result = dict(
        target=output,
        layout=args.layout,
        scenes=len(script.scenes),
        media=len(reader.scope.roles),
        notes=reader.scope.note_count,
        cuts=cuts,
        entries=len(reader.entries),
        audio_seconds=seconds,
        dry_run=args.dry_run,
    )
    if not args.dry_run:
        html = reader.page(script, args.layout)
        target.parent.mkdir(parents=True, exist_ok=True)
        project.check_git()
        with NamedTemporaryFile(dir=target.parent) as tmp:
            tmp.write(html.encode("utf-8"))
            tmp.flush()
            os.fsync(tmp.fileno())
            if target != target.resolve() or os.path.lexists(target):
                raise ProjectError("Concept destination changed.")
            os.link(tmp.name, target)
            sync_directory(target.parent)
        result.update(
            shots=len(reader.shots),
            images=reader.images,
            snippets=reader.sounds,
            unavailable=sorted(reader.missing),
            size_bytes=target.stat().st_size,
        )
    return emit(args, result)
