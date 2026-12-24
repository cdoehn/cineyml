"""Normierte Clips in Ausgabepixeln bewegen, blenden und zusammenfügen."""

from ..cut import DIP, FADE, boundary


def _scalar(value):
    return f"{float(value):.14g}"


def _interpolate(keys, component):
    result = _scalar(getattr(keys[-1], component))
    for left, right in reversed(list(zip(keys, keys[1:]))):
        a, b = getattr(left, component), getattr(right, component)
        if a == b:
            line = _scalar(a)
            if result == line:
                continue
        else:
            line = f"({_scalar(a)}+({_scalar(b - a)})*max(0,t-{_scalar(left.time)})/{_scalar(right.time - left.time)})"
        result = f"if(lt(t,{_scalar(right.time)}),{line},{result})"
    return result


def _offset(camera, axis):
    anchor = _interpolate(camera.keys, f"anchor_{axis}")
    shift = _interpolate(camera.keys, axis)
    size = "W-w" if axis == "x" else "H-h"
    expr = f"({size})*({anchor})+({shift})"
    shake = camera.shake
    if shake and shake.strength:
        # Der Index hängt ausschließlich von der Shotzeit ab. Auch nach
        # einem Umschnitt ist kein Zustand früherer Frames erforderlich.
        tick = f"floor((t-{_scalar(shake.start)})*{_scalar(shake.fps)}+1e-8)"
        salt = 17 if axis == "x" else 71
        noise = f"sin(({tick}+{shake.seed % 2147483647})*{salt}.13249)*{_scalar(shake.strength)}"
        expr += f"+if(gte(t,{_scalar(shake.start)})*lt(t,{_scalar(shake.end)}),trunc({noise}),0)"
    return f"round({expr})"


def _card(graph, frames, color, label, *, alpha=False):
    fps = graph.cut.fps
    return graph.chain(
        "",
        [
            f"color=c={color}:s={graph.width}x{graph.height}:r={fps}",
            "format=yuva444p" if alpha else "format=yuv444p",
            f"trim=end_frame={frames}",
            f"settb=expr={1 / fps}",
            "setpts=N",
        ],
        label,
    )


def _effect(graph, item, i):
    if item.end_frame <= graph.window.first_frame or item.first_frame >= graph.window.end_frame:
        # Zeitraster und Zustand der nachgelagerten Körnung erhalten, ohne
        # nicht sichtbare Bildquellen, LUTs oder Masken erneut zu dekodieren.
        return _card(graph, item.end_frame - item.first_frame, "black", f"skip{i}")
    video = graph.picture(item, i)
    frames = item.end_frame - item.first_frame
    fps = graph.cut.fps
    if item.camera:
        camera = item.camera
        zoom = _interpolate(camera.keys, "zoom")
        x, y = _offset(camera, "x"), _offset(camera, "y")
        background = _card(
            graph,
            frames,
            "black@0" if item.projection else "black",
            f"bg{i}",
            alpha=bool(item.projection),
        )
        scaled = graph.chain(
            video,
            [
                f"scale=w='max(1,round(iw*({zoom})))':h='max(1,round(ih*({zoom})))':eval=frame",
                "setsar=1",
                "format=yuva444p",
            ],
            f"scaled{i}",
        )
        video = graph.chain(
            background + scaled,
            [
                f"overlay=x='{x}':y='{y}':eval=frame:format=yuv444:shortest=1",
                "format=yuva444p" if item.projection else "format=yuv444p",
            ],
            f"move{i}",
        )
    if item.projection:
        from .perspective import warp

        background = _card(graph, frames, "0x" + item.projection.fill, f"canvas{i}")
        plane = warp(graph, video, item.projection, 0, frames, f"plane{i}")
        video = graph.chain(
            background + plane, ["overlay=format=yuv444:shortest=1", "format=yuv444p"], f"pinned{i}"
        )
    from dataclasses import replace

    from .grading import grade

    for n, layer in enumerate(graph.cut.layout.video):
        start = max(layer.first, item.first_frame)
        stop = min(layer.stop, item.end_frame)
        if stop <= start:
            continue
        rel = (start - layer.first) / fps
        matte = layer.mask
        if matte:
            matte = (matte[0], matte[1] + rel, *matte[2:])
        local = replace(
            layer,
            first=start - item.first_frame,
            stop=stop - item.first_frame,
            offset=layer.offset + rel,
            plane_start=layer.plane_start - item.first_frame,
            mask=matte,
        )
        video = composite(graph, video, local, f"{i}_{n}")
    video = grade(
        graph, video, graph.cut.finish.sequences.get(item.clip.direction.sequence), f"seq{i}"
    )
    from .effects import picture

    video = picture(
        graph,
        video,
        graph.cut.finish.effects.get(item.clip.shot.id, []),
        f"shot{i}",
        item.first_frame,
        item.clip.source_start,
        item.clip.tempo,
    )
    effect = item.transition
    if effect and effect.kind in FADE:
        fade_in = "_from_" in effect.kind
        start = 0 if fade_in else boundary(item.end - effect.duration, fps) - item.first_frame
        length = (
            boundary(item.start + effect.duration, fps) - item.first_frame
            if fade_in
            else frames - start
        )
        color = effect.kind.split("_")[-1]
        video = graph.chain(
            video,
            [f"fade=t={'in' if fade_in else 'out'}:s={start}:n={length}:c={color}"],
            f"fade{i}",
        )
    return video


def composite(graph, under, layer, index):
    from .grading import corrections, pair

    fps = graph.cut.fps
    count = layer.stop - layer.first
    operations = ["setpts=PTS-STARTPTS"]
    if layer.source.kind == "video":
        operations.extend([f"trim=start={float(layer.offset):.9f}", "setpts=PTS-STARTPTS"])
    operations.extend(corrections(layer.correction))
    operations.extend(
        [
            f"scale={layer.width}:{layer.height}",
            "setsar=1",
            "format=rgba",
            f"colorchannelmixer=aa={layer.opacity}",
            f"fps=fps={fps}:eof_action=pass",
            f"tpad=stop_mode=clone:stop={count}",
            f"trim=end_frame={count}",
            f"settb=expr={1 / fps}",
            f"setpts=N+{layer.first}",
        ]
    )
    foreground = graph.chain(f"[{graph.input(layer.source.path)}:v:0]", operations, f"layer{index}")
    if layer.effects:
        from .effects import picture

        rgb, alpha = pair(graph, foreground, f"layfx{index}")
        alpha = graph.chain(alpha, ["alphaextract"], f"layfxalpha{index}")
        rgb = picture(graph, rgb, layer.effects, f"overlay{index}", layer.first, layer.offset)
        foreground = graph.chain(rgb + alpha, ["alphamerge"], f"laymerged{index}")
    if layer.mask:
        src, start, inv, softness = layer.mask
        rgb, alpha = pair(graph, foreground, f"hasAlpha{index}")
        alpha = graph.chain(alpha, ["alphaextract", "format=gray"], f"alpha{index}")
        maskops = ["setpts=PTS-STARTPTS"]
        if src.kind == "video":
            maskops.extend([f"trim=start={float(start):.9f}", "setpts=PTS-STARTPTS"])
        maskops.extend(
            [
                f"scale={layer.width}:{layer.height}",
                "format=gray",
                "setsar=1",
                f"fps=fps={fps}:eof_action=pass",
                f"tpad=stop_mode=clone:stop={count}",
                f"trim=end_frame={count}",
                f"settb=expr={1 / fps}",
                f"setpts=N+{layer.first}",
            ]
        )
        if inv:
            maskops.append("negate")
        if softness:
            maskops.append(f"gblur=sigma={softness}")
        matte = graph.chain(f"[{graph.input(src.path)}:v:0]", maskops, f"matte{index}")
        masked = graph.chain(alpha + matte, ["blend=all_mode=multiply"], f"masked{index}")
        foreground = graph.chain(rgb + masked, ["alphamerge"], f"merged{index}")
    if layer.homography and not layer.homography.neutral:
        from .perspective import warp

        foreground = warp(
            graph,
            foreground,
            layer.homography,
            layer.first - layer.plane_start,
            count,
            f"pinlayer{index}",
        )
    return graph.chain(
        under + foreground,
        [
            f"overlay=x={layer.x}:y={layer.y}:eof_action=pass:format=yuv444:enable='between(n,{layer.first},{layer.stop - 1})'",
            "format=yuv444p",
            f"settb=expr={1 / fps}",
            "setpts=N",
        ],
        f"composite{index}",
    )


def pictures(graph):
    fps = graph.cut.fps
    elements = graph.cut.placements
    result = _effect(graph, elements[0], 0)
    for i, item in enumerate(elements[1:], 1):
        previous = elements[i - 1]
        transition = previous.transition
        image = _effect(graph, item, i)
        if transition and transition.kind == "crossfade":
            length = previous.end_frame - item.first_frame
            operation = f"xfade=transition=fade:offset={float(item.first_frame / fps):.9f}:duration={float(length / fps):.9f}"
            sources = result + image
        else:
            card = ""
            if transition and transition.kind in DIP:
                count = item.first_frame - previous.end_frame
                if count:
                    card = _card(graph, count, transition.kind.split("_")[-1], f"dip{i}")
            operation = f"concat=n={3 if card else 2}:v=1:a=0"
            sources = result + card + image
        result = graph.chain(
            sources, [operation, f"settb=expr={1 / fps}", "setpts=N"], f"joined{i}"
        )
    # Erst nach Bewegung und Überblendung zuschneiden. Damit behalten beide
    # Seiten eines Schnitts ihre Phase und verwenden dasselbe Pixelraster.
    from .grading import finish

    result = finish(graph, result)
    window = graph.window
    operations = [f"trim=start_frame={window.first_frame}:end_frame={window.end_frame}", "setpts=N"]
    if (window.width, window.height) != (graph.width, graph.height):
        operations.extend([f"scale={window.width}:{window.height}", "setsar=1"])
    if getattr(graph, "portable", False):
        profile = graph.cut.finish.output
        operations.append(
            f"setparams=color_primaries={profile}:color_trc={profile}:colorspace={profile}:range=tv"
        )
    graph.chain(result, operations, "video")
