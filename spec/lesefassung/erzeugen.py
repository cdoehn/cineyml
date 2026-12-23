"""Verlinkte Lesefassungen von Spezifikation und Implementierungsplan erzeugen."""
from base64 import b64encode
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo
from hashlib import sha256
from html import escape, unescape
import json
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile

import plan

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
FORCES = {"must": "Muss", "must_not": "Darf nicht", "should": "Soll", "may": "Kann"}
STATES = {"draft": "Entwurf", "proposed": "In Prüfung", "approved": "Freigegeben", "retired": "Zurückgezogen"}


def read_model():
    files = sorted((PROJECT / "spec").glob("*/*.json"))
    rows = [json.loads(p.read_bytes()) for p in files]
    return {r["id"]: r for r in rows}


def render(document):
    command = ["specroad", "render", document["id"], "--project", str(PROJECT),
               "--output-format", "html", "--format", "json"]
    result = subprocess.run(command, stdout=subprocess.PIPE)
    report = json.loads(result.stdout)
    if result.returncode or report["status"] != "success":
        raise RuntimeError(report["diagnostics"])
    data = report["result"]["data"]
    page = report["result"]["rendered"]
    if (data["document_id"] != document["id"] or data["document_revision"] != document["revision"]
            or not data["document_structure_checked"] or sha256(page["utf8"].encode()).hexdigest() != page["sha256"]):
        raise ValueError("Dokument, Revision oder Prüfsumme des Exports stimmt nicht.")
    return data, page["utf8"]


def key(label):
    return label.lower().replace(".", "-")


def marker(record):
    name = "artifact-" + record["id"].encode().hex()
    return f'<span id="{name}" class="anchor"></span>'


def since(record):
    versions = [s[1:] for s in record["tags"] if re.fullmatch(r"v\d+\.\d+", s)]
    if len(versions) != 1:
        raise ValueError(f"Versionsangabe fehlt oder ist mehrdeutig bei {record['id']}.")
    return versions[0]


def scope_control(model):
    # Die Kurzbeschreibungen und Geltungsbereiche kommen aus dem SpecRoad-Dokument.
    block, = [r for r in model.values() if r.get("title") == "Produktversionen"]
    rows = re.findall(r"^- \*\*(\d+\.\d+) · (.+?)\*\* (.+)$", block["payload"]["markdown"], re.M)
    versions = [v for v, _, _ in rows]
    labels = [r for r in model.values() if r["artifact_type"] in ("requirement", "test")]
    prose_rows = [r for r in model.values() if r.get("block_kind") == "prose"]
    if (versions != sorted({since(r) for r in labels}, key=lambda v: tuple(map(int, v.split("."))))
            or any(since(r) not in versions for r in prose_rows)):
        raise ValueError("Versionsübersicht und Geltungsbereiche stimmen nicht überein.")
    options = "".join(
        f'<option value="{v}" data-info="{escape(desc)}">{v} · {escape(label)}</option>'
        for v, label, desc in rows
    )
    return f"""<div class="scope" id="umfang" hidden>
    <div><label for="version">Umfang bis einschließlich</label>
    <a href="#{block['id'].lower()}">Versionsübersicht</a></div>
    <select id="version" aria-controls="kapitelansicht">
    <option value="">Alle Versionen</option>{options}</select>
    <p id="versionsinfo" role="status" hidden></p>
    </div>"""


def article(record, links, labels):
    label = record["display_id"]
    version = since(record)
    req = record["artifact_type"] == "requirement"
    if req:
        kind = record["normative_force"]
        badge = FORCES[kind]
    elif record["test_type"] == "Abnahmeszenario":
        kind, badge = "acceptance", "Abnahmefall"
    else:
        kind, badge = "extra", "Ergänzung"
    title = escape(record["title"])
    text = escape(record["statement" if req else "oracle"])
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    references = " ".join(
        f'<a href="#{key(i)}" title="{escape(labels[i]["title"])}">{escape(i)}</a>'
        for i in sorted(links)
    )
    caption = ("Prüffall" if len(links) == 1 else "Prüffälle") if req else (
        "Anforderung" if len(links) == 1 else "Anforderungen")
    trace = f'<div class="trace"><span>{caption}</span> {references}</div>' if links else ""
    return f"""<article class="entry {kind}" data-since="{version}" id="{key(label)}" data-search="{escape(label)} · {title}">
    {marker(record)}
    <div class="entryline"><a href="#{key(label)}" class="key">{escape(label)}</a><span class="force">{badge}</span><span class="since">ab {version}</span></div>
    <h3>{title}</h3>
    <p>{text}</p>
    {trace}
    </article>"""


def prose(record, body):
    title = escape(record["title"])
    anchor = record["id"].lower()
    version = since(record)
    if "<pre>" in body:
        languages = dict.fromkeys(re.findall(r"```(\w+)", record["payload"]["markdown"]))
        language = " / ".join(name.upper() for name in languages) or "Text"
        expanded = " open" if title in ("Befehlsreferenz", "Kompatible Demo-Aufrufe") else ""
        size = " short" if body.count("\n") <= 33 else ""
        return f"""<details class="example{size}" data-since="{version}" data-search="{title}" id="{anchor}"{expanded}>
        <summary><span class="lang">{language}</span> {title}</summary>
        {marker(record)}<div class="inside">{body}</div></details>"""
    note = " note" if title in ("Begriffe und Verbindlichkeit", "Ausgeschlossene Funktionen",
                                "Zusätzliche Prüffälle aus den Anforderungen") else ""
    return f'<div class="prose{note}" data-since="{version}" id="{anchor}" data-search="{title}">{marker(record)}{body}</div>'


def compose(model, document, raw):
    # SpecRoad liefert die Gliederung, das formatierte Markdown und die ausgewerteten Tabellen.
    blocks = {bytes.fromhex(k).decode(): body.strip() for k, body in re.findall(
        r'<div [^>]+><a id="artifact-([0-9a-f]+)"></a>(.*?)</div>', raw, re.S)}
    tables = {bytes.fromhex(k).decode(): body for k, body in re.findall(
        r'<a id="artifact-([0-9a-f]+)"></a>\s*<table>(.*?)</table>', raw, re.S)}
    labels = {r["display_id"]: r for r in model.values() if r["artifact_type"] in ("requirement", "test")}
    trace = defaultdict(set)
    for label, item in labels.items():
        if not re.fullmatch(r"[a-zA-Z0-9.-]+", label):
            raise ValueError(f"Ungeeignete Sprungmarke {label}")
        for edge in item["relations"]:
            if edge["type"] == "verified_by":
                other = model[edge["target"]]["display_id"]
                trace[label].add(other)
                trace[other].add(label)

    def children(record):
        rows = (edge for edge in record["relations"] if edge["type"] == "contains")
        return [model[edge["target"]] for edge in sorted(rows, key=lambda edge: edge["position"])]

    emitted = []

    def block(record):
        if record["block_kind"] == "prose":
            return prose(record, blocks[record["id"]])
        entries = [marker(record)]
        for row in re.findall(r"<tbody>(.*?)</tbody>", tables[record["id"]], re.S):
            for item in re.findall(r"<tr>(.*?)</tr>", row, re.S):
                cells = [unescape(t) for t in re.findall(r"<span [^>]+>(.*?)</span>", item, re.S)]
                label, title, *_, release, body = cells
                obj = labels[label]
                if (obj["id"].encode().hex() not in item or obj["title"] != title
                        or release != "v" + since(obj)
                        or body != obj.get("statement", obj.get("oracle"))):
                    raise ValueError(f"Tabelleninhalt für {label} stimmt nicht mit dem Modell überein.")
                entries.append(article(obj, trace[label], labels))
                emitted.append(label)
        return "".join(entries)

    chapters, nav = [], []
    sections = children(document)
    for n, section in enumerate(sections, 1):
        title = escape(section["title"])
        anchor = f"kapitel-{n:02d}"
        nav.append(f'<a href="#{anchor}"><span>{n:02d}</span>{title}</a>')
        contents = [block(b) for b in children(section)]
        chapters.append(f"""<section id="{anchor}" aria-labelledby="titel-{n}">
        <div class="opening">{marker(section)}<h2 id="titel-{n}" data-search="{n:02d} · {title}"><span>{n:02d}</span>{title}</h2>
        {''.join(contents[:1])}</div>
        {''.join(contents[1:])}
        <a class="toplink" href="#anfang">Zur Übersicht ↑</a>
        </section>""")
    if set(emitted) != set(labels) or len(set(map(key, emitted))) != len(emitted):
        raise ValueError("Das Dokument muss jede Anforderung und jeden Prüffall genau einmal ausgeben.")

    groups = defaultdict(list)
    for label in emitted:
        record = labels[label]
        group = "Anforderungen" if record["artifact_type"] == "requirement" else (
            "Abnahmefälle" if record["test_type"] == "Abnahmeszenario" else "ergänzende Prüffälle")
        groups[group].append(label)
    stats = f'<a href="#kapitel-01">{len(sections)} Kapitel</a>' + "".join(
        f'<a href="#{key(items[0])}">{len(items)} {name}</a>' for name, items in groups.items())
    # Die Kurzlinks führen auch bei einer geänderten Kapitelreihenfolge zum passenden Thema.
    topics = [("Drehbuch", "CY-03.01"), ("Auftrag", "CY-04.04"), ("Kandidaten", "CY-08.02"),
              ("Auswahl", "CY-08.07"), ("Freigabe", "CY-08.08"), ("Film", "CY-10.04")]
    flow = "".join(f'<li><a href="#{key(label)}">{name}</a></li>' for name, label in topics if label in labels)
    return "".join(nav), "".join(chapters), stats, flow, len(sections)


def html(model, primary, data, raw):
    nav, chapters, stats, flow, count = compose(model, primary, raw)
    # Versionsangabe und Symbol stammen aus genau diesem SpecRoad-Export.
    generator = re.search(r"<p>tool_version: ([^<]+)</p>", raw)
    if not generator:
        raise ValueError("Im SpecRoad-Export fehlt die Programmversion.")
    tool = "SpecRoad " + escape(unescape(generator[1]))
    logo = re.search(r'<footer\b[^>]*><img src="(data:image/png;base64,[A-Za-z0-9+/=]+)"', raw)
    credit = f'<img src="{logo[1]}" alt="" width="22" height="22">' if logo else ""
    title = escape(primary["title"])
    name, _, category = title.partition(" – ")
    project, _, version = name.partition(" ")
    state = escape(STATES.get(primary["maturity"], primary["maturity"]))
    stamp = max(datetime.fromisoformat(r["updated_at"].replace("Z", "+00:00")) for r in model.values())
    date = stamp.astimezone(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y")
    style = (HERE / "stil.css").read_text(encoding="utf-8")
    scripts = (HERE / "suche.js").read_text(encoding="utf-8")
    sri = b64encode(sha256(scripts.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="de-DE">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; script-src 'sha256-{sri}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="generator" content="{tool} · HTML-Lesefassung">
<meta name="specroad-model-sha256" content="{data['model_root_sha256']}">
<title>{title} · {state}</title>
<style>{style}</style></head>
<body id="anfang">
<a class="skip" href="#kapitel-01">Zum Text</a>
<header><div class="bar">
<a class="brand" href="#anfang"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M3 9h18v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 9 2 5l17-4 1 4zM7 4l3 3m3-4 3 3M10 13l5 2-5 2z"/></svg>{project} <span>{version}</span></a>
<div class="tools" hidden><div class="search" role="search">
<label for="suche"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="10.6" cy="10.6" r="6.9"/><path d="m16 16 5 5"/></svg></label>
<input id="suche" type="search" placeholder="Spezifikation durchsuchen" aria-label="Spezifikation durchsuchen" autocomplete="off" aria-controls="treffer"><kbd>/</kbd>
<div id="treffer" hidden aria-label="Suchergebnisse"></div>
</div><button id="print" aria-label="Spezifikation drucken" title="Spezifikation drucken"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M6 8V3h12v5M6 17H3V8h18v9h-3M6 14h12v7H6zM17 11h1"/></svg></button></div>
</div></header>
<div class="layout"><aside>
<details id="menue" open>
<summary data-count="{count} Kapitel">Inhalt</summary>
<nav aria-label="Inhaltsverzeichnis">{nav}
<a class="statuslink" href="#stand"><span>↳</span>Dokumentstand</a></nav>
</details></aside>
<main>{marker(primary)}
<div class="intro">
<div class="eyebrow">{category} <span class="badge">{state}</span></div>
<h1>{project} <span>{version}</span></h1>
<p>{escape(primary['purpose'])}</p>
<div class="generator"><a href="{plan.OUTPUT}">Zum Implementierungsplan ↗</a></div>
<ol class="flow" aria-label="Produktionsablauf">{flow}</ol>
{scope_control(model)}
<div class="stats" aria-live="polite">{stats}</div>
</div>
<div id="kapitelansicht">{chapters}</div>
<footer id="stand">
<h2>Dokumentstand</h2>
<p>Für {project} ist allein das SpecRoad-Projekt maßgeblich. Änderungen an dieser HTML-Datei werden beim nächsten Export überschrieben.</p>
<dl><dt>Fachlicher Stand</dt><dd>{date} · {state}</dd>
<dt>SpecRoad-Dokument</dt><dd>{primary['id']} · Revision {primary['revision']}</dd>
<dt>Modell · SHA-256</dt><dd>{data['model_root_sha256']}</dd></dl>
<p class="generator">{credit}Lesefassung erzeugt mit {tool}</p>
<a class="toplink" href="#anfang">Zur Übersicht ↑</a></footer>
</main></div>
<script>{scripts}</script></body></html>
"""


def write_page(target, page):
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as out:
        out.write(page.encode("utf-8"))
    temporary = Path(out.name)
    temporary.chmod(0o644)
    temporary.replace(target)
    print(target)


def main():
    model = read_model()
    primary, = [r for r in model.values() if r.get("document_role") == "primary_specification"]
    roadmap = plan.load_plan()
    data, raw = render(primary)
    current = sha256((PROJECT / roadmap["source"]).read_bytes()).hexdigest()
    if current != roadmap["source_sha256"] or model != read_model():
        raise RuntimeError("Das Projekt wurde während des Exports geändert. Bitte erneut ausführen.")
    page = html(model, primary, data, raw)
    state = STATES[roadmap["records"][0]["maturity"]]
    schedule = plan.render(roadmap, model, state, data["model_root_sha256"])
    config = json.loads((PROJECT / "specroad.json").read_bytes())
    folder = PROJECT / config["generated_path"]
    write_page(folder / plan.OUTPUT, schedule)
    write_page(folder / "CineYML.html", page)


if __name__ == "__main__":
    main()
