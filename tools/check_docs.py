"""Prüft die eingecheckten Lesefassungen gegen 'specroad project inspect --format json'."""

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "spec"
PAGES = ("CineYML.html", "CineYML-Implementierungsplan.html")


class Page(HTMLParser):
    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.ids = set()
        self.links = []
        self.models = []
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if anchor := values.get("id"):
            if anchor in self.ids:
                raise ValueError(f"Doppelte ID in {self.path.name} – {anchor}")
            self.ids.add(anchor)
        if tag == "meta" and values.get("name") == "specroad-model-sha256":
            self.models.append(values["content"])
        if tag == "a" and "href" in values:
            self.links.append(values["href"])


def check_pages(model: str, pages: dict[str, Page]) -> None:
    for name, page in pages.items():
        if page.models != [model]:
            raise ValueError(
                f"{name} gehört zu einem anderen SpecRoad-Stand. Erzeuge beide HTML neu."
            )
        targets = set()
        for link in page.links:
            url = urlsplit(link)
            if url.scheme or url.netloc:
                continue
            target = unquote(url.path) or name
            targets.add(target)
            if target not in pages or (
                url.fragment and unquote(url.fragment) not in pages[target].ids
            ):
                raise ValueError(f"Defekter Verweis in {name} – {link}")
        if set(PAGES) - {name} - targets:
            raise ValueError(f"Verweis auf die zweite Lesefassung fehlt in {name}")
        print(f"{name} – {len(page.links)} Links, Modell {model}")


def check_reference(pages: dict[str, Page]) -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    commands = set()
    for path in (SPEC / "spec" / "content-blocks").glob("*.json"):
        block = json.loads(path.read_bytes())
        if block["title"] in ("Befehlsreferenz", "Generierungsbefehle ab 1.1"):
            for line in block["payload"]["markdown"].splitlines():
                if line.startswith("cineyml ") and not line.startswith("cineyml --project "):
                    commands.add(line)
    if not commands:
        raise ValueError("Keine Befehlsvorlagen in SpecRoad gefunden.")
    missing = sorted(command for command in commands if command not in readme)
    if missing:
        raise ValueError(f"Aufrufe fehlen in README.md – {missing}")
    for link in re.findall(r"\]\((spec/generated/[^)]+)\)", readme):
        path, _, anchor = link.partition("#")
        page = pages.get(Path(path).name)
        if not page or not (ROOT / path).is_file() or (anchor and anchor not in page.ids):
            raise ValueError(f"Defekter Verweis in README.md – {link}")


if __name__ == "__main__":
    report = json.load(sys.stdin)
    if report["status"] != "success":
        raise SystemExit("Das SpecRoad-Projekt konnte nicht gelesen werden.")
    pages = {name: Page(SPEC / "generated" / name) for name in PAGES}
    check_pages(report["project"]["model_root_sha256"], pages)
    check_reference(pages)
