"""Generate filter graphs solely from validated numeric parameters and fixed operations."""

import math

from .grading import pair


def value(curve, expr):
    if not isinstance(curve, dict):
        return str(curve)
    points = curve["points"]
    result = str(points[-1][1])
    for (a, v), (b, w) in reversed(list(zip(points, points[1:]))):
        term = (
            str(v)
            if curve["interpolation"] == "hold"
            else f"{v}+({w}-{v})*max(0,({expr})-{a})/({b}-{a})"
        )
        result = f"if(lt(({expr}),{b}),{term},{result})"
    return result


def transform(graph, signal, fx, key):
    kind = fx["type"]

    def op(*args):
        return graph.chain(signal, list(args), key)

    if kind == "gaussian_blur":
        return op(f"gblur=sigma={fx['sigma_px']}:sigmaV={fx['vertical_px']}:steps=3")
    if kind == "denoise":
        return op(
            "hqdn3d=" + ":".join(str(fx[k]) for k in ("spatial", "spatial", "temporal", "temporal"))
        )
    if kind == "deband":
        return op(
            f"deband=1thr={fx['threshold']}:2thr={fx['threshold']}:3thr={fx['threshold']}:range={int(fx['radius_px'])}"
        )
    if kind == "sharpen":
        d = 2 * int(fx["radius_px"]) + 1
        if not fx["threshold"]:
            return op(f"unsharp={d}:{d}:{fx['strength']}")
        a, b = pair(graph, signal, key + "edges")
        sharp = graph.chain(b, [f"unsharp={d}:{d}:{fx['strength']}"], key + "sharp")
        return graph.chain(
            a + sharp, [f"blend=all_expr='if(gte(abs(A-B),{255 * fx['threshold']}),B,A)'"], key
        )
    if kind == "grain":
        return op(f"noise=alls={int(fx['strength'])}:all_seed={int(fx['seed'])}:allf=t+u")
    if kind == "lut":
        return op("lut3d=file=" + graph.resource(fx["cube"], "cube"))
    if kind == "curves":
        return op(
            "curves="
            + ":".join(
                k + "='" + " ".join(f"{x}/{y}" for x, y in fx[k]) + "'"
                for k in ("master", "red", "green", "blue")
                if k in fx
            )
        )
    if kind == "color_balance":
        return op(
            "colorbalance="
            + ":".join(f"{k[0]}{k.split('_')[1][0]}={v}" for k, v in fx.items() if "_" in k)
        )
    if kind == "selective_color":
        # Chroma angle in BT.709, measured from the red primary. Keep neutral pixels unchanged.
        raw, copy = pair(graph, signal, key + "select")
        sample, change = pair(graph, copy, key + "select2")
        angle = math.radians(fx["center"]) + math.atan2(-0.1146, 0.5)
        edge = math.cos(math.radians(fx["width"] * 0.5))
        coverage = f"255*gt(hypot(cb(X,Y)-128,cr(X,Y)-128),4)*gte(cos(atan2(cb(X,Y)-128,cr(X,Y)-128)-({angle})),{edge})"
        matte = graph.chain(
            sample,
            ["geq=" + ":".join(f"{c}='{coverage}'" for c in ("lum", "cb", "cr"))],
            key + "matte",
        )
        processed = graph.chain(
            change,
            [f"hue=h={fx['hue']}:s={1 + fx['saturation']}:b={fx['lightness'] * 10}"],
            key + "adjust",
        )
        return graph.chain(raw + processed + matte, ["maskedmerge"], key)
    if kind == "grade":
        eq = f"clip(((val/maxval-{fx['black']})/{fx['white'] - fx['black']}+{fx['lift']}-{fx['pivot']})*{fx['contrast']}+{fx['pivot']},0,1)"
        equation = f"maxval*pow({eq},{1 / fx['gamma']})*{fx['gain'] * 2 ** fx['exposure']}"
        ops = ["format=gbrp16le", "lutrgb=" + ":".join(f"{k}='{equation}'" for k in "rgb")]
        if fx["temperature"] != 6500:
            ops.append(f"colortemperature=temperature={fx['temperature']}")
        if fx["tint"]:
            ops.append(f"colorbalance=gm={fx['tint']}")
        if fx["vibrance"]:
            ops.append(f"vibrance=intensity={fx['vibrance']}")
        if fx["hue"] or fx["saturation"] != 1:
            ops.append(f"hue=h={fx['hue']}:s={fx['saturation']}")
        return op(*ops)
    if kind == "vignette":
        return op(
            f"vignette=angle={min(1.55, fx['strength'] * 0.55 / fx['radius'])}:x0=w*{fx['x']}:y0=h*{fx['y']}"
        )
    if kind == "bloom":
        base, light = pair(graph, signal, key + "glow")
        knee = max(1, fx["soft_knee"] * 255)
        thr = fx["threshold"] * 255
        glow = graph.chain(
            light,
            [
                "format=yuv444p",
                f"lutyuv=y='val*clip((val-{thr}+{knee / 2})/{knee},0,1)':u=128:v=128",
                f"gblur=sigma={fx['radius_px']}:steps=3",
            ],
            key + "light",
        )
        return graph.chain(base + glow, ["blend=c0_mode=screen:c1_opacity=1:c2_opacity=1"], key)
    raise ValueError(kind)


def source_frame(fps, offset, tempo):
    """Translate a zero-based output frame back through each retimed source interval."""
    if not tempo:
        return f"N-1+{float(offset * fps)}"
    expr = None
    for segment in reversed(tempo):
        part = (
            f"{float(segment.start * fps)}+(N-1-{float(segment.first * fps)})*{float(segment.rate)}"
        )
        expr = part if expr is None else f"if(lt(N-1,{float(segment.stop * fps)}),{part},{expr})"
    return expr


def picture(graph, signal, stack, key, start=0, offset=0, tempo=()):
    for i, fx in enumerate(stack):
        if not fx["enabled"] or fx.get("mix") == 0:
            continue
        label = f"fx{key}_{i}"
        signal = graph.chain(signal, ["format=yuv444p"], label + "in")
        original, work = pair(graph, signal, label + "split")
        amount = fx.get("mix", 1)
        if "mask" in fx:
            original, raw = pair(graph, original, label + "raw")
            m = fx["mask"]
            ops = []
            if "path" in m:
                src = f"[{graph.input(m['path'])}:v:0]"
                ops += [
                    "setpts=PTS-STARTPTS",
                    f"scale={graph.width}:{graph.height}",
                    "alphaextract" if m.get("channel") == "alpha" else "format=gray",
                    f"fps={graph.cut.fps}",
                    f"tpad=stop_mode=clone:stop={graph.cut.frames}",
                ]
            else:
                x, y = m.get("x", 0), m.get("y", 0)
                w, h = m.get("width", graph.width), m.get("height", graph.height)
                test = f"between(X,{x},{x + w - 1})*between(Y,{y},{y + h - 1})"
                if m["shape"] == "ellipse":
                    test = f"lte(pow((X-{x + w / 2})/{w / 2},2)+pow((Y-{y + h / 2})/{h / 2},2),1)"
                src = ""
                ops += [
                    f"color=c=black:s={graph.width}x{graph.height}:r={graph.cut.fps}",
                    "format=gray",
                    f"trim=end_frame={graph.cut.frames}",
                    f"geq=lum='255*{test}'",
                ]
            if m.get("invert"):
                ops.append("negate")
            if m.get("feather_px"):
                ops.append(f"gblur=sigma={m['feather_px']}")
            ops.extend(
                [
                    f"lut=y='val*{m.get('opacity', 1)}'",
                    # Mask weights require 0..255. A TV-range conversion leaks at both endpoints.
                    "scale=in_range=full:out_range=full",
                    "format=yuv444p",
                    # Preserve the video range on the merge without rescaling mask samples.
                    "setparams=range=limited",
                    "geq=lum='lum(X,Y)':cb='lum(X,Y)':cr='lum(X,Y)'",
                ]
            )
            matte = graph.chain(src, ops, label + "matte")
        processed = transform(graph, work, fx, label + "processed")
        processed = graph.chain(processed, ["format=yuv444p"], label + "format")
        if "mask" in fx:
            processed = graph.chain(raw + processed + matte, ["maskedmerge"], label + "masked")
        expr = "N-1"
        if isinstance(amount, dict):
            if amount["timebase"] == "film":
                expr += f"+{start}"
            elif amount["timebase"] == "source":
                expr = source_frame(graph.cut.fps, offset, tempo)
        blend = value(amount, expr)
        signal = graph.chain(
            original + processed, [f"blend=all_expr='A+(B-A)*({blend})':shortest=1"], label
        )
    return signal


def sound(mixer, signal, fx):
    kind = fx["type"]
    mix = fx.get("mix", 1)
    if mix != 1:
        original, signal = mixer.split(signal, 2)
    if kind == "convolution":
        i = mixer.graph.input(fx["path"])
        ir = mixer.op(
            f"[{i}:a:0]",
            f"aresample={mixer.cut.audio_fps}",
            "aformat=sample_fmts=fltp:channel_layouts=stereo",
            f"adelay={fx['pre_delay_ms']}:all=1",
        )
        signal = mixer.op(signal + ir, "afir=dry=1:wet=1:irnorm=-1:minp=64")
    elif kind == "limiter":
        rate = mixer.cut.audio_fps
        signal = mixer.op(
            signal,
            f"aresample={rate * 4}",
            f"alimiter=limit={math.pow(10, fx['ceiling_dbtp'] / 20)}:attack={fx['lookahead_ms']}:release={fx['release_ms']}:level=false:latency=true",
            f"aresample={rate}",
        )
    elif kind == "gain":
        signal = mixer.op(signal, f"volume={fx['gain_db']}dB:precision=double")
    elif kind == "stereo_width":
        signal = mixer.op(signal, f"extrastereo=m={fx['width']}:c=0")
    elif kind in ("gate", "expander"):
        signal = mixer.op(
            signal,
            f"agate=threshold={fx['threshold']}:ratio={fx['ratio']}:attack={fx['attack_ms']}:release={fx['release_ms']}",
        )
    elif kind in ("highpass", "lowpass"):
        signal = mixer.op(signal, f"{kind}=f={fx['hz']}")
    elif kind in ("highshelf", "lowshelf"):
        signal = mixer.op(signal, f"{kind}=f={fx['hz']}:g={fx['gain_db']}")
    else:
        from .mixer import effect

        signal = mixer.op(signal, "aformat=sample_fmts=dblp", effect(fx))
    signal = mixer.pad(signal)
    if mix != 1:
        return wet(mixer, original, signal, mix)
    return signal


def wet(mixer, original, signal, mix):
    amount = value(mix, f"t*{float(mixer.cut.fps)}")

    def channel(src, gain):
        return mixer.op(src, f"aeval=exprs='val(0)*({gain})|val(1)*({gain})':c=stereo")

    return mixer.combine([channel(original, f"1-({amount})"), channel(signal, amount)])
