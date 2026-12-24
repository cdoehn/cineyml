"""Lokale Sichtung mit zwei Testmotiven und Gong aus Kapitel 1 vorbereiten."""

import argparse
import json
import re
import subprocess
from pathlib import Path

from ruamel.yaml import YAML

EXAMPLE = "SR-BLOCK-18XRAMKZM3DGZFC83EXS6WYPBZ.json"


def station():
    """Eine Bahnsteigkante mit Oberlicht, Pfeilern und beleuchteten Fenstern."""
    shapes = [
        "color=c=0x142c42:s=960x540",
        "drawbox=x=0:y=308:w=960:h=232:c=0x314759:t=fill",
        "drawbox=x=0:y=88:w=960:h=16:c=0x081422:t=fill",
        "drawbox=x=0:y=410:w=960:h=8:c=0xecc47d:t=fill",
    ]
    for x in range(40, 960, 126):
        shapes.extend(
            [
                f"drawbox=x={x}:y=164:w=90:h=115:c=0x527989:t=fill",
                f"drawbox=x={x + 6}:y=170:w=78:h=101:c=0x28465b:t=fill",
                f"drawbox=x={x - 28}:y=104:w=11:h=205:c=0x081422:t=fill",
                f"drawbox=x={x + 13}:y=110:w=64:h=6:c=0xffdb94:t=fill",
            ]
        )
    return ",".join(shapes)


def portrait():
    """Eine stilisierte Silhouette mit Schal vor dem Fenster."""
    return (
        "color=c=0x81a8b2:s=960x540,"
        "drawbox=x=124:y=0:w=22:h=540:c=0x1e3a51:t=fill,"
        "drawbox=x=714:y=0:w=32:h=540:c=0x1e3a51:t=fill,"
        "format=gbrp,geq="
        "r='if(lt(hypot(X-476,Y-209),122)+lt(hypot(X-470,Y-617),265),17,r(X,Y))':"
        "g='if(lt(hypot(X-476,Y-209),122)+lt(hypot(X-470,Y-617),265),34,g(X,Y))':"
        "b='if(lt(hypot(X-476,Y-209),122)+lt(hypot(X-470,Y-617),265),51,b(X,Y))',"
        "format=yuv444p,drawbox=x=332:y=312:w=277:h=52:c=0xda623f:t=fill,"
        "drawbox=x=368:y=354:w=58:h=173:c=0xc45032:t=fill"
    )


def generate(source, path, *, audio=False):
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-n",
            "-f",
            "lavfi",
            "-i",
            source,
            *([] if audio else ["-frames:v", "1"]),
            path,
        ],
        check=True,
    )


def build(root):
    base = Path(__file__).resolve().parents[1]
    chapter = json.loads((base / "spec/spec/content-blocks" / EXAMPLE).read_bytes())
    documents = re.findall(r"```yaml\n(.*?)```", chapter["payload"]["markdown"], re.S)
    screenplay, assets, timeline = documents
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = False
    yaml.sort_base_mapping_type_on_output = False
    edit = yaml.load(timeline)
    for entry in edit["timeline"]:
        entry.pop("preview_candidate")
    # Keep the original chapter-one project available as a migration fixture.
    from cineyml.project.create import create

    create(str(root), portable=False)
    (root / "screenplay.yml").write_text(screenplay, encoding="utf-8")
    (root / "assets/manifest.yml").write_text(assets, encoding="utf-8")
    cut = root / "timeline.yml"
    yaml.dump(edit, cut)
    generate(
        "sine=frequency=660:sample_rate=48000:duration=1.5,afade=t=out:st=0.02:d=1.48",
        root / "assets/media/sounds/gong.wav",
        audio=True,
    )
    subprocess.run(["cineyml", "storyboard"], cwd=root, check=True)
    for shot, image in zip(edit["timeline"], [station(), portrait()], strict=True):
        name = shot["source"]["asset"]
        path = Path(f"assets/media/images/{name}.png")
        generate(image, root / path)
        subprocess.run(["cineyml", "asset", "import", name, path], cwd=root, check=True)
        data = subprocess.check_output(["cineyml", "asset", "show", name, "--json"], cwd=root)
        (candidate,) = json.loads(data)["assets"][0]["candidates"]
        shot["preview_candidate"] = candidate["id"]
    yaml.dump(edit, cut)
    subprocess.run(["cineyml", "validate", "--full"], cwd=root, check=True)
    print("Sichtung im Filmordner mit cineyml render --animatic starten.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Neuer oder leerer Filmordner")
    build(parser.parse_args().directory)
