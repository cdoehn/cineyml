"""Feste Bildreihenfolge und Filter ausschließlich aus validierten Einstellungen."""

from ..finishing import language_entries
from ..project.data import ProjectError


def corrections(values):
    ops = []
    if not values:
        return ops
    profile = values.get("profile", "bt709")
    if profile != "bt709":
        ops.append(f"colorspace=iall={profile}:all=bt709:format=yuv444p")
    if "exposure" in values:
        ops.append(f"exposure=exposure={values['exposure']}")
    if "temperature" in values:
        ops.append(f"colortemperature=temperature={values['temperature']}")
    if "contrast" in values or "saturation" in values:
        ops.append(
            f"eq=contrast={values.get('contrast', 1)}:saturation={values.get('saturation', 1)}"
        )
    return ops


def pair(graph, signal, name):
    graph.filters.add("split")
    a, b = f"[{name}a]", f"[{name}b]"
    graph.graph.append(signal + "split=2" + a + b)
    return a, b


def grade(graph, signal, look, key):
    ops = corrections(look)
    if ops:
        signal = graph.chain(signal, [*ops, "format=yuv444p"], "grade" + key)
    if look and "cube" in look and look["intensity"] > 0:
        file = graph.resource(look["cube"], "cube")
        a, b = pair(graph, signal, "orig" + key)
        mapped = graph.chain(b, [f"lut3d=file={file}", "format=yuv444p"], "lut" + key)
        return graph.chain(
            mapped + a, [f"blend=all_mode=normal:all_opacity={look['intensity']}"], "graded" + key
        )
    return signal


def draw(graph, signal, caption, key):
    a = caption["first"]
    b = caption["stop"]
    if not caption["font"]:
        raise ProjectError("Set font to a project font to burn in subtitles.")
    font = graph.resource(caption["font"], "ttf")
    text = graph.resource(caption["text"].encode(), "txt")
    y = f"h-(h+text_h)*(n-{a})/{b - a}" if caption["roll"] else caption["y"]
    alpha = "1"
    if caption["fade_in"]:
        alpha += f"*clip((n-{a})/{caption['fade_in']},0,1)"
    if caption["fade_out"]:
        alpha += f"*clip(({b}-n)/{caption['fade_out']},0,1)"
    operation = f"drawtext=fontfile={font}:textfile={text}:expansion=none:fontsize={caption['size']}:fontcolor=0x{caption['color']}:x='{caption['x']}':y='{y}':alpha='{alpha}':enable='between(n,{a},{b - 1})'"
    return graph.chain(signal, [operation], key)


def finish(graph, signal):
    style = graph.cut.finish
    from .effects import picture

    signal = grade(graph, signal, style.look, "film")
    signal = picture(graph, signal, style.global_effects, "film")
    if style.grain:
        strength, seed = style.grain
        signal = graph.chain(signal, [f"noise=alls={strength}:all_seed={seed}:allf=t+u"], "grain")
    for idx, caption in enumerate(style.titles):
        signal = draw(graph, signal, caption, f"title{idx}")
    if graph.language is not None:
        for idx, caption in enumerate(language_entries(graph.cut, graph.language)):
            signal = draw(graph, signal, caption, f"sub{idx}")
    if style.output != "bt709":
        signal = graph.chain(
            signal, [f"colorspace=iall=bt709:all={style.output}:format=yuv444p"], "converted"
        )
    return signal
