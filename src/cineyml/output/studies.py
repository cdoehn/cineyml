"""Private, printable study panels. Decode only the requested image or rectangle."""

import os
from html import escape
from tempfile import NamedTemporaryFile

from ..project.data import Field, ProjectError
from ..project.paths import resolve
from ..storage.objects import cached
from .concept import extract

STYLE = """<style>.study{break-before:page;padding:1rem;margin:auto;max-width:85rem}
.panels{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,18rem),1fr));gap:1em}
.study figure{margin:0;overflow:auto;max-height:85vh}.study summary{cursor:pointer}
.study img{display:block;width:100%;height:auto;max-height:none;object-fit:contain}
.study label{cursor:zoom-in}.study input:checked+img{min-width:1350px;cursor:zoom-out}
.mobile .panels{display:block}.study figcaption{font-size:1rem;padding:.4em}
@media print{.study details,.study input{display:none}.study figure{max-height:none;break-inside:avoid}
.study .panels{display:grid;grid-template-columns:1fr 1fr}.study input:checked+img{min-width:0}}</style>"""


def render(project, sheet, *, preview=None):
    title = " · ".join(
        str(x)
        for x in [
            sheet["entry"],
            sheet["id"],
            sheet["focus"],
            sheet.get("side"),
            sheet.get("state"),
        ]
        if x
    )

    def grid(row):
        html = '<div class="panels">'
        for key, v in row["views"].items():
            src = v["source"] or {}
            image = "<p>Missing view</p>"
            if src.get("media"):
                if (
                    v.get("composite")
                    and not v.get("rect")
                    and len(row["views"]) == 1
                    and row.get("requires_crop")
                ):
                    raise ProjectError("Add a panel rect to isolate this composite view.")
                if preview:
                    html += preview(
                        src["media"],
                        rect=v.get("rect"),
                        study=True,
                        label=key + " · " + src["media"],
                    )
                    continue
                try:
                    b64 = extract(cached(project, src["media"]), rect=v.get("rect"), study=True)
                    image = f'<label><input type="checkbox" aria-label="Zoom {escape(key)}"><img alt="{escape(key)}" src="data:image/jpeg;base64,{b64}"></label>'
                except OSError, ProjectError:
                    image = "<p>Image unavailable</p>"
            label = " · ".join(
                escape(s) for s in [key, v.get("side"), v.get("facing"), src.get("media")] if s
            )
            html += f"<figure>{image}<figcaption>{label}</figcaption></figure>"
        return html + "</div>"

    rev = sheet.get("revision")
    status = ("Draft" if sheet.get("draft") else "Approved") if rev else "Awaiting approval"
    html = f'<section class="study"><h3>{escape(title)}</h3><p>{status} · {rev or "–"}</p>' + grid(
        sheet
    )
    for k, item in reversed(list(sheet.get("history", {}).items())):
        if k != rev:
            label = "Selected draft" if k == sheet["selected"] else "Earlier revision"
            html += f"<details><summary>{label} · {k}</summary>{grid(item)}</details>"
    if sheet.get("asset_draft"):
        html += (
            "<details><summary>Selected asset draft</summary>"
            + grid(sheet["asset_draft"])
            + "</details>"
        )
    return html + "</section>"


def save(project, name, html):
    target = resolve(project.root, Field(name, "HTML output"))
    if (
        target != project.root / name
        or not target.is_relative_to(project.output)
        or target.suffix.lower() != ".html"
        or os.path.lexists(target)
    ):
        raise ProjectError("Choose a new .html file inside the output folder without links.")
    target.parent.mkdir(parents=True, exist_ok=True)
    project.check_git()
    with NamedTemporaryFile(dir=target.parent) as tmp:
        tmp.write(html.encode())
        tmp.flush()
        os.link(tmp.name, target)
    return name


def export(project, sheet, args):
    html = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Character study</title>'
        + STYLE
    )
    html += (
        f'<body class="{args.layout}" style="font:1rem system-ui">'
        + render(project, sheet)
        + "</body></html>"
    )
    default = project.output / ("study-" + sheet["id"] + "-" + args.layout + ".html")
    return save(project, args.output or str(default.relative_to(project.root)), html)
