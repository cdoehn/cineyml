"""Side-by-side visual checks from source pixels and the local FFmpeg composition."""

from base64 import b64encode
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from ..project.data import ProjectError
from ..variants import preset
from .concept import extract
from .ffmpeg import Graph
from .studies import save as publish
from .window import select


def still(p, cut, n):
    render = p.manifest.value["render"]
    graph = Graph(cut, render, select(cut, render, interval=(f"{n}f", f"{n + 1}f")))
    graph.portable = p.portable
    graph.compose()
    graph.graph.append("[audio]anullsink")
    with TemporaryDirectory() as tmp:
        target = Path(tmp) / "frame.png"
        graph.run_graph(
            Path(tmp), ["-map", "[video]", "-frames:v", "1", "-threads", "2", str(target)]
        )
        if not target.is_file():
            raise ProjectError("No composed frame at this position.")
        return b64encode(target.read_bytes()).decode()


def box(coords):
    return '<i style="left:%.6f%%;top:%.6f%%;width:%.6f%%;height:%.6f%%"></i>' % tuple(
        100 * n for n in coords
    )


def original(item, frame, fps):
    t = item.start + frame / fps
    src = item.clip.picture
    time = item.source_time(t)
    if src.kind == "image":
        time = 0
    elif item.clip.original and src.media.duration:
        time = min(time, max(0, src.media.duration - 1 / src.media.properties.get("fps", 24)))
    return extract(src.path, start=time)


def save(pairs, args):
    html = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Framing</title>
<style>body{background:#121722;color:#dfede8;font:1rem system-ui;max-width:90rem;margin:auto;padding:2vw}section{display:flex;gap:2vw;align-items:center}figure{position:relative;margin:0}img{display:block;width:100%;height:auto}i{position:absolute;box-sizing:border-box;border:2px solid #45ffd4} @media(max-width:640px){section{display:grid}}</style><h1>Source window and composite</h1>"""
    for p, cut, item, row in pairs:
        src = original(item, row["frame"], cut.fps)
        rendered = still(p, cut, item.first_frame + row["frame"])
        margins = preset(p).get("safe_area", {})
        x, y = margins.get("left", 0), margins.get("top", 0)
        guide = (
            box([x, y, 1 - x - margins.get("right", 0), 1 - y - margins.get("bottom", 0)])
            if args.guides
            else ""
        )
        html += f'<h2>{escape(p.variant)} · {escape(item.clip.shot.id)} · {row["frame"]}</h2><section><figure><img alt="Full source" src="data:image/jpeg;base64,{src}">{box(row["crop"])}</figure><figure><img alt="Composite" src="data:image/png;base64,{rendered}">{guide}</figure></section>'
    path = args.output or str(p.output.relative_to(p.root) / f"compare-{p.cut_id}.html")
    return publish(p, path, html + "</html>")
