"""Compile validated rectangular windows before any camera or plane transforms."""


def curve(keys, axis, high):
    def value(p):
        return p["box"][axis] + high * p["box"][axis + 2]

    def segment(lo, hi):
        if hi - lo > 1:
            mid = (hi + lo) // 2
            return f"if(lt(on,{keys[mid]['frame'] + 1}),{segment(lo, mid)},{segment(mid, hi)})"
        a, b = keys[lo], keys[hi]
        if value(a) == value(b):
            return str(value(a))
        if b["easing"] == "hold":
            return f"if(lt(on,{b['frame'] + 1}),{value(a)},{value(b)})"
        frac = f"clip((on-{a['frame'] + 1})/{b['frame'] - a['frame']},0,1)"
        if b["easing"] == "ease_in_out":
            frac = f"({frac}*{frac}*(3-2*{frac}))"
        return f"({value(a)}+({value(b) - value(a)})*{frac})"

    return segment(0, len(keys) - 1)


def filters(data, w, h):
    if data["fit"] == "contain":
        return [
            f"scale={w}:{h}:force_original_aspect_ratio=decrease:reset_sar=1",
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x{data['background']}",
            "setsar=1",
        ]
    keys = data["keys"]
    ops = []
    if len(keys) > 1 or keys[0]["box"] != [0, 0, 1, 1]:
        opts = ["sense=source", "eval=frame", "interpolation=cubic"]
        for n in range(4):
            for axis, side in enumerate("WH"):
                expr = curve(keys, axis, (n >> axis) & 1)
                opts.append(f"{'xy'[axis]}{n}='{side}*({expr})'")
        ops.append("perspective=" + ":".join(opts))
    return ops + [f"scale={w}:{h}", "setsar=1"]
