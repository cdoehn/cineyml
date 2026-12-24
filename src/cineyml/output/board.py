"""Gemeinsame Storyboard-Daten und eigenständige, skriptfreie HTML-Lesefassung."""

import base64
from dataclasses import asdict
from html import escape

from ..direction import DETAILS, NOTES, STYLES
from ..project.data import ProjectError
from .destination import destination
from .ffmpeg import _command

LABELS = {
    "open": "Picture pending",
    "approved": "approved",
    "preview": "Animatic draft",
    "direct": "Project file",
}
SOUND = {
    "open": "Audio pending",
    "preview": "Temporary audio",
    "approved": "Approved audio",
    "direct": "Project audio",
}


def rows(clips, shot=None):
    result = []
    for i, c in enumerate(clips):
        if shot is not None and shot != c.shot.id:
            continue

        def neighbour(index):
            if index < 0 or index >= len(clips):
                return None
            other = clips[index]
            return {
                "id": other.shot.id,
                "states": {k: v["state"] for k, v in other.direction.states.items()},
            }

        result.append(
            {
                "scene": c.shot.scene,
                "id": c.shot.id,
                "description": c.description,
                "duration": float(c.duration) if c.duration is not None else None,
                "asset": c.picture.asset,
                "candidate": c.picture.candidate,
                "status": c.picture.status,
                "sounds": [
                    {
                        "group": s.group,
                        "asset": s.source.asset,
                        "kind": s.source.kind,
                        "candidate": s.source.candidate,
                        "status": s.source.status,
                    }
                    for s in c.sounds
                ],
                **asdict(c.direction),
                "previous": neighbour(i - 1),
                "next": neighbour(i + 1),
            }
        )
    if shot is not None and not result:
        raise ProjectError(f"Unknown shot “{shot}”.")
    return result


def length(row):
    return f"{row['duration']:g} s" if row["duration"] is not None else "Duration pending"


def caption(row):
    asset = f" · Asset {row['asset']}" if row["asset"] else ""
    variant = f" · {row['candidate']}" if row["candidate"] else ""
    return f"{row['description']}{asset} · {LABELS[row['status']]}{variant}"


def _references(item):
    return "".join(
        f" · {ref.get('asset') or ref.get('media')} ({ref['kind']}, {ref.get('candidate') or ref.get('purpose', '')})"
        for ref in item["references"]
    )


def details(row):
    for ref in row.get("resolved_references", []):
        target = ref.get("media", "")
        if "entry" in ref:
            state = ref.get("selected_state", "")
            target = " · ".join(
                filter(
                    None,
                    [
                        ref["entry_kind"],
                        ref["entry"],
                        state,
                        ref["entry_description"],
                        ref.get("state_description"),
                        target,
                    ],
                )
            )
        yield f"{ref['owner_level']} {ref.get('owner_id') or ''} · {ref['kind']} · {target} · {ref.get('purpose') or ref.get('group_purpose') or ''}"
    for line in row["dialogue"]:
        label = "Dialogue" if line["assigned"] else "Scene dialogue"
        acting = f" ({line['direction']})" if "direction" in line else ""
        yield f"{label} · {line['speaker']}{acting} · “{line['text']}”"
    for key, text in row["notes"].items():
        yield f"{NOTES[key]} · {text}"
    for key, state in row["states"].items():
        notes = "".join(f" · {label} {state[k]}" for k, label in DETAILS.items() if k in state)
        yield f"{key} · {state['state']}{notes}{_references(state)}"
    for key, style in row["styles"].items():
        yield f"{STYLES[key]} · {style['description']}{_references(style)}"
    for key, label in (("previous", "Before"), ("next", "After")):
        other = row[key]
        if other and (row["states"] or other["states"]):
            sequence = (
                ", ".join(f"{k} = {v}" for k, v in other["states"].items()) or "no state specified"
            )
            yield f"{label} · {other['id']} · {sequence}"
    for sound in row["sounds"]:
        yield " · ".join(filter(None, [SOUND[sound["status"]], sound["asset"], sound["candidate"]]))


def _thumbnail(clip):
    # Wie beim Film ausschließlich den bereits geprüften lokalen Deskriptor übergeben.
    with clip.picture.path.open("rb", buffering=0) as source:
        fd = source.fileno()
        filters = []
        if "frame_map" in clip.shot.source.value:
            filters.append(f"trim=start_frame={clip.shot.source.value['frame_map'][0]}")
        elif clip.picture.kind == "video":
            filters.extend(["setpts=PTS-STARTPTS", f"trim=start={float(clip.source_start):.9f}"])
        filters.append("scale=640:400:force_original_aspect_ratio=decrease:reset_sar=1")
        image = _command(
            [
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
                "-map",
                "0:v:0",
                "-vf",
                ",".join(filters),
                "-frames:v",
                "1",
                "-c:v",
                "mjpeg",
                "-q:v",
                "3",
                "-f",
                "image2pipe",
                "pipe:1",
            ],
            fds=(fd,),
            timeout=60,
        )
    if not image.startswith(b"\xff\xd8"):
        raise ProjectError(f"No thumbnail for “{clip.shot.id}”.")
    return base64.b64encode(image).decode("ascii")


HEAD = """<head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}body{max-width:76rem;margin:auto;padding:3vw;background:#101922;color:#ebf1f5;font:1rem/1.5 system-ui;overflow-wrap:anywhere}
header{margin:2rem 0}small,b{color:#ffd17a;letter-spacing:.08em}h1,h2,p{margin:.4em 0}
article{border-top:1px solid #546471;display:grid;grid-template-columns: minmax(0, 5fr) minmax(0, 6fr);gap:2rem;padding:1.6rem 0;break-inside:avoid}
figure{margin:0}img,strong{display:block;width:100%;aspect-ratio:16/9;object-fit:contain;background:#080e13}
strong{display:grid;place-items:center;color:#ffcb86;border:2px dashed #997256}figcaption{font-size:.875rem;margin-top:.7rem}
article{scroll-margin:1rem}article:target{border-top-color:#ffd17a}
nav{display:flex;flex-wrap:wrap;gap:.45rem;margin-block:1rem}
nav a{display:flex;align-items:center;min-height:44px;max-width:100%;padding:.4rem .8rem;
color:#d8edef;background:#1f3746;text-decoration:none;border-radius:6px}
nav a:hover,nav a:focus-visible{color:#101922;background:#ffd17a}
header nav{max-height:34vh;overflow:auto}
html[data-layout=desktop] header nav{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,13rem),1fr))}
html[data-layout=mobile] body{max-width:40rem;padding:1rem}
html[data-layout=mobile] article{display:block}
html[data-layout=mobile] header nav{display:grid;grid-template-columns:minmax(0,1fr)}
@media(max-width:740px){article{display:block}}
@media print{body{color:black;background:white;font-size:10pt}small,b,strong{color:#643c0d}nav{display:none}}
</style>"""


def navigation(index, total):
    links = []
    if index > 1:
        links.append(f'<a href="#shot-{index - 1}">← Previous</a>')
    links.append('<a href="#top">Index</a>')
    if index < total:
        links.append(f'<a href="#shot-{index + 1}">Next →</a>')
    return f'<nav aria-label="Navigate from shot {index}">{"".join(links)}</nav>'


def write_board(project, clips, data, layout="auto"):
    project.check_git()
    title = escape(project.manifest.value["project"]["title"])
    by_id = {c.shot.id: c for c in clips}
    report = {"order": [row["id"] for row in data], "layout": layout}
    with destination(project, kind="storyboard", report=report, board_layout=layout) as (
        temporary,
        target,
    ):
        with temporary.open("w", encoding="utf-8") as file:
            file.write(
                f'<!doctype html>\n<html lang="en" data-layout="{layout}">'
                + HEAD
                + f'<title>Storyboard · {title}</title></head><body id="top"><header><small>CINEYML / STORYBOARD</small><h1>{title}</h1>'
            )
            if data:
                file.write('<nav aria-label="Shot index">')
                for i, row in enumerate(data, 1):
                    file.write(f'<a href="#shot-{i}">{i:02} · {escape(row["id"])}</a>')
                file.write("</nav>")
            file.write("</header>")
            if not data:
                file.write("<p>The timeline is empty.</p>")
            for i, row in enumerate(data, 1):
                clip = by_id[row["id"]]
                file.write(f'<article id="shot-{i}"><figure>')
                if clip.picture.path:
                    file.write(
                        f'<img alt="{escape(row["description"])}" src="data:image/jpeg;base64,{_thumbnail(clip)}">'
                    )
                else:
                    file.write("<strong>Picture pending</strong>")
                file.write(
                    f"<figcaption>{escape(caption(row))}</figcaption></figure><div><b>{i:02} / {escape(row['scene'])} · {length(row)}</b><h2>{escape(row['id'])} · {escape(row['title'])}</h2>"
                )
                for line in details(row):
                    file.write(f"<p>{escape(line)}</p>")
                file.write(navigation(i, len(data)))
                file.write("</div></article>\n")
            file.write("</body></html>\n")
    return target
