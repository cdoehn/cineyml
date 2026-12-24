"""Entry point executed only by Blender in the temporary render sandbox."""


def main():
    import json
    import runpy
    import sys
    from pathlib import Path

    import bpy

    sys.path.insert(0, "/input")
    script = Path("/input/scene.py")
    configure = runpy.run_path(str(script))["configure"] if script.exists() else None
    scene = bpy.context.scene
    with Path("/input/params.jsonl").open() as stream:
        for line in stream:
            ctx = json.loads(line)
            render = scene.render
            render.fps = max(1, round(ctx["fps"]))
            render.fps_base = render.fps / ctx["fps"]
            for key, number in ctx["values"].items():
                scene[key] = number
            scene.frame_set(ctx["frame"] + 1)
            if configure is not None:
                configure(scene, ctx)
            render.resolution_x = ctx["width"]
            render.resolution_y = ctx["height"]
            render.resolution_percentage = 100
            render.use_border = False
            render.image_settings.file_format = "PNG"
            render.image_settings.color_mode = "RGBA"
            render.image_settings.color_depth = "8"
            render.filepath = f"/output/f{ctx['frame']:09d}.png"
            if render.engine == "CYCLES":
                scene.cycles.device = "CPU"
            if "FINISHED" not in bpy.ops.render.render(write_still=True):
                raise RuntimeError("Blender did not finish.")


if __name__ == "__main__":
    main()
