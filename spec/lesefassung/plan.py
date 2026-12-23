"""Offline-Lesefassung aus den geordneten Einträgen des CineYML-Plans."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
OUTPUT = 'CineYML-Implementierungsplan.html'


def load_plan():
    source, = (PROJECT / 'spec' / 'implementation-plans').glob('*.md')
    call = subprocess.run(['specroad', 'render', '--plan', source.stem, '--project', str(PROJECT),
                           '--output-format', 'json', '--format', 'json'], stdout=subprocess.PIPE)
    report = json.loads(call.stdout)
    if call.returncode or report['status'] != 'success':
        raise RuntimeError(report['diagnostics'])
    result = report['result']
    data, content = result['data'], result['rendered']
    if (sha256(content['utf8'].encode()).hexdigest() != content['sha256']
            or json.loads(content['utf8']) != data or data['plan_id'] != source.stem
            or source != PROJECT / data['source'] or sha256(source.read_bytes()).hexdigest() != data['source_sha256']):
        raise ValueError('Der Plan stimmt nicht mit seinem SpecRoad-Export überein.')
    return data


def bullet_list(points):
    return '<ul>' + ''.join('<li>' + escape(p) + '</li>' for p in points) + '</ul>'


def anchor(obj):
    return 'p-' + obj['display_id'].replace('.', '-')


def render(data, model, state, model_hash):
    plan, *entries = data['records']
    by_id = {e['id']: e for e in entries}
    versions = [by_id[k] for k in plan['children']]
    steps = [e for e in entries if not e['children']]
    if ([e['id'] for e in steps] != [k for version in versions for k in version['children']]
            or not all(v['entry_kind'] == 'stage' for v in versions)):
        raise ValueError('Die Lesefassung erwartet Versionen mit Arbeitsschritten.')
    labels = {a['display_id']: a for a in model.values() if 'display_id' in a}
    optional = sum(not e.get('required', True) for e in steps)
    done = sum(e['implemented'] and e.get('required', True) for e in steps)
    reqs = {b['requirement_id'] for e in steps for b in e['requirement_bindings']}
    cases = set()

    def step_link(entry):
        return f'<a href="#{anchor(entry)}" title="{escape(entry["title"])}">{escape(entry["display_id"])}</a>'

    def source_link(label):
        obj = labels[label]
        dest = label.lower().replace('.', '-')
        return f'<a href="CineYML.html#{dest}" title="{escape(obj["title"])}">{label}</a>'

    def trace(name, links):
        return f'<div class="trace"><span>{name}</span> {" ".join(links)}</div>' if links else ''

    def article(e):
        code = escape(e['display_id'])
        may = not e.get('required', True)
        status = 'Erledigt' if e['implemented'] else 'Offen'
        tag = 'Optional' if may else ('Abnahme' if e['work_kind'] == 'test' else 'Arbeitsschritt')
        modules = ' · '.join(e.get('expected_scope', {}).get('modules', []))
        deps = [step_link(by_id[d['entry_id']]) for d in e['prerequisites']]
        names = sorted(model[b['requirement_id']]['display_id'] for b in e['requirement_bindings'])
        req_links = [source_link(label) for label in names]
        notes = e.get('notes', [])
        tests = list(dict.fromkeys(re.findall(r'\bAK-\d+\b', ' '.join(notes))))
        cases.update(tests)
        other = [n for n in notes if not n.startswith('Prüffälle · ')]
        info = ''.join(f'<p class="note">{escape(n)}</p>' for n in other)
        titles = ' '.join(labels[k]['title'] for k in names + tests)
        return f"""<article class="entry {'may' if may else 'must'}" id="{anchor(e)}" data-terms="{escape(titles)}">
        <div class="entryline"><a href="#{anchor(e)}">{code}</a>
        <span class="force">{tag}</span><span class="status">{status}</span></div>
        <h3>{escape(e['title'])}</h3>{trace("Voraussetzungen", deps)}
        <p>{escape(e['description'].strip())}</p>
        <div class="checks"><strong>Prüfung</strong>{bullet_list(e['acceptance_criteria'])}</div>{info}
        <p class="modules">Vorgesehene Bereiche · <code>{escape(modules)}</code></p>
        {trace("Anforderungen", req_links)}
        {trace("Prüffälle", [source_link(label) for label in tests])}
        </article>"""

    chapters, nav = [], []
    for version in versions:
        number = escape(version['display_id'])
        title = escape(version['title'])
        work = [by_id[k] for k in version['children']]
        required = [e for e in work if e.get('required', True)]
        count = sum(e['implemented'] for e in required)
        nav.append(f'<a href="#{anchor(version)}"><span>{number}</span>{title}</a>')
        chapters.append(f"""<section id="{anchor(version)}"><div class="opening">
        <h2><span>{number}</span>{title}</h2><p>{escape(version['description'].strip())}</p>
        <p class="goal"><strong>Versionsziel</strong> {escape(' '.join(version['acceptance_criteria']))}</p>
        <p class="modules">{count} von {len(required)} regulären Schritten erledigt · {len(work)-len(required)} optional</p></div>
        {''.join(article(e) for e in work)}<a class="toplink" href="#anfang">Zur Übersicht ↑</a></section>""")
    first = versions[0]
    milestones = ''.join(f'<li>{step_link(by_id[i])} <span>{escape(n.removeprefix("Zwischenstand · "))}</span></li>'
                         for i in first['children'] for n in by_id[i].get('notes', []) if n.startswith('Zwischenstand · '))
    script = (HERE / 'plan.js').read_text(encoding='utf-8')
    sri = b64encode(sha256(script.encode()).digest()).decode()
    style = (HERE / 'stil.css').read_text(encoding='utf-8') + (HERE / 'plan.css').read_text(encoding='utf-8')
    return f"""<!doctype html>
<html lang="de-DE"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{sri}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="generator" content="SpecRoad {escape(data['tool_version'])} · CineYML">
<meta name="specroad-model-sha256" content="{model_hash}">
<title>{escape(plan['title'])} · {state}</title><style>{style}</style></head>
<body id="anfang"><a class="skip" href="#plan">Zum Plan</a>
<header><div class="bar"><a class="brand" href="#anfang">CineYML <span>Implementierungsplan</span></a>
<a class="spec" href="CineYML.html">Zur Spezifikation ↗</a></div></header>
<div class="layout"><aside><details id="menue" open>
<summary data-count="{len(versions)} Versionen">Inhalt</summary>
<nav aria-label="Produktversionen">{''.join(nav)}
<a class="statuslink" href="#stand"><span>↳</span>Planstand</a></nav></details></aside>
<main id="plan"><div class="intro">
<div class="eyebrow">CineYML · {first['display_id']} bis {versions[-1]['display_id']} <span class="badge">{state}</span></div>
<h1>Implementierungsplan</h1>
<p>{escape(plan['description'].strip())}</p>
<div class="totals"><span><b>{len(steps)}</b> Schritte</span><span><b>{optional}</b> davon optional</span>
<span><b>{len(reqs)}</b> Anforderungen</span><span><b>{len(cases)}</b> Prüffälle</span></div>
<div class="meter"><progress value="{done}" max="{len(steps)-optional}" aria-label="Fortschritt"></progress>
{done} von {len(steps)-optional} regulären Schritten erledigt</div></div>
<div id="weg"><h2>Zwischenstände für {escape(first['display_id'])}</h2>
<ol>{milestones}</ol>
<details class="example"><summary>Arbeitsweise und Abnahme</summary>
<div class="inside">{bullet_list(plan['notes'] + plan['acceptance_criteria'])}</div></details></div>
<div id="filter" hidden><label for="frage">Im Plan suchen</label>
<input type="search" id="frage" placeholder="Schritt, Thema, CY- oder AK-Kennung" autocomplete="off">
<output for="frage" aria-live="polite"></output><button type="button">Alle anzeigen</button></div>
{''.join(chapters)}
<footer id="stand"><h2>Planstand</h2>
<p>Der Fortschritt stammt aus dem SpecRoad-Projekt. Die Kennungen öffnen die zugehörigen Regeln und Prüffälle in der <a href="CineYML.html">Produktspezifikation</a>.</p>
<dl><dt>Quelle · SpecRoad {escape(data['tool_version'])}</dt><dd>{escape(data['source'])}</dd>
<dt>Plan · SHA-256</dt><dd>{data['source_sha256']}</dd><dt>Modell · SHA-256</dt><dd>{model_hash}</dd></dl>
<a class="toplink" href="#anfang">Zur Übersicht ↑</a></footer>
</main></div><script>{script}</script></body></html>
"""
