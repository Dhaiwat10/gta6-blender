"""Grading worker for film_cut.py (Blender, headless). Not meant to be run by hand.

    Blender -b --factory-startup --python scripts/film_cut_grade.py -- <job.json>

job.json = {"groups": [{"shot", "time", "exposure", "overrides", "width", "height", "blur",
            "format", "frames": [[frame, exr, out_png], ...]}, ...]}

Per group (= one shot, fixed look): builds the film compositor ONCE with film.build_film (the same
code path as film_post.py and the final stills), then per frame swaps the EXR on the Source node,
re-seeds the grain from the film frame number (film.set_grain_seed) and renders the compositor to
an 8-bit file (tmp name, renamed when complete). Optional post motion blur (Vector Blur node,
shutter 0.5) from the Vector + Depth passes, before the film. Prints one JSON line per frame.

Group with "plain": true (build-up film stages 1-7): no film look, only AgX + the time's look at the shot
exposure + exposure_trim; frames may carry a 4th entry, a backdrop grey (scene-linear) composited behind
a premultiplied RGBA stage EXR (see plain_group).
"""
import json
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402  (first: machine-wide Blender slot; each worker takes its own)
import bpy  # noqa: E402

import film  # noqa: E402

ARGV = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
BLUR_SHUTTER = 0.5
BLUR_SAMPLES = 32


def setup_scene(width, height, fmt):
    common.reset_scene()
    scene = bpy.context.scene
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = width, height, 100
    for prop, val in (("compositor_device", "CPU"), ("compositor_precision", "FULL"),
                      ("compositor_denoise_device", "CPU")):
        film._set_enum(r, prop, val)
    r.use_compositing = True
    r.use_sequencer = False
    r.use_stamp = False
    ims = r.image_settings
    ims.media_type = "IMAGE"
    if fmt == "jpg":
        ims.file_format = "JPEG"
        ims.color_mode = "RGB"
        ims.quality = 95
    else:
        ims.file_format = "PNG"
        ims.color_mode = "RGB"
        ims.color_depth = "8"
        ims.compression = 15
    film._set_enum(scene.display_settings, "display_device", "sRGB")
    scene.view_settings.gamma = 1.0
    cd = bpy.data.cameras.new("FC_Cam")             # compositor-only render still wants a camera
    cam = bpy.data.objects.new("FC_Cam", cd)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.cycles.samples = 1
    return scene


def add_vector_blur(nt):
    """Source.Combined -> Vector Blur (Speed=Vector, Depth=Depth) -> Film.Image. False if passes missing."""
    src = nt.nodes["Source"]
    grp = nt.nodes["Film"]
    vec = src.outputs.get("Vector")
    dep = src.outputs.get("Depth")
    comb = film.find_output(src, "combined")
    if vec is None or dep is None or not vec.enabled or not dep.enabled or comb is None:
        return False
    vb = nt.nodes.new("CompositorNodeVecBlur")
    vb.name = vb.label = "PostMotionBlur"
    vb.location = (-300, 200)
    nt.links.new(comb, vb.inputs["Image"])
    nt.links.new(vec, vb.inputs["Speed"])
    nt.links.new(dep, vb.inputs["Depth"])
    vb.inputs["Shutter"].default_value = BLUR_SHUTTER
    vb.inputs["Samples"].default_value = BLUR_SAMPLES
    nt.links.new(vb.outputs[0], grp.inputs["Image"])
    return True


def plain_group(g):
    """Build-up stages 1-7: no film look, only the view transform (AgX + the time's look) at the shot
    exposure + the look's exposure trim. Source = Combined of a main EXR or the single image of a
    reduced stage EXR. frames: [[frame, exr, out(, backdrop)], ...] (frame unused: nothing random here);
    backdrop: scene-linear grey added behind a premultiplied RGBA stage EXR (rgb + bg * (1 - alpha))."""
    frames = g["frames"]
    scene = setup_scene(g["width"], g["height"], g["format"])
    L = dict(film.LOOKS[g["time"]])
    L.update(g.get("overrides") or {})
    nt = film._scene_tree(scene, "CMP_Plain")
    src = film.source_node(nt, scene, frames[0][1])
    out = nt.nodes.new("NodeGroupOutput")
    # backdrop (reduced stage EXRs are premultiplied RGBA, alpha = geometry coverage): rgb + bg * (1 - alpha),
    # bg = the frame's 4th entry (scene-linear grey, scene units), else none
    b = film._B(nt)
    one_minus = b.math("SUBTRACT", 1.0, 0.0, label="bd_inv_alpha")
    bg_amt = b.math("MULTIPLY", one_minus, 0.0, label="bd_level")
    bg_rgb = b.vmath("SCALE", (1.0, 1.0, 1.0), scale=bg_amt)
    add = nt.nodes.new("ShaderNodeVectorMath")
    add.operation = "ADD"
    nt.links.new(bg_rgb, add.inputs[1])

    def relink(bg=None):
        for sock in (out.inputs[0], add.inputs[0], one_minus.node.inputs[1]):
            for l in list(sock.links):
                nt.links.remove(l)
        s = film.find_output(src, "combined") or next(o for o in src.outputs if o.enabled)
        a = src.outputs.get("Alpha")
        if bg is not None and a is not None and a.enabled:
            nt.links.new(s, add.inputs[0])
            nt.links.new(a, one_minus.node.inputs[1])
            bg_amt.node.inputs[1].default_value = float(bg)
            nt.links.new(add.outputs[0], out.inputs[0])
        else:
            nt.links.new(s, out.inputs[0])

    relink(frames[0][3] if len(frames[0]) > 3 else None)
    film.set_look(scene, L["agx_look"])
    scene.view_settings.exposure = float(g["exposure"]) + float(L.get("exposure_trim", 0.0))
    print(json.dumps(dict(event="group", shot=g["shot"], mode="plain", exposure=scene.view_settings.exposure,
                          frames=len(frames), look=scene.view_settings.look)), flush=True)
    for i, fr in enumerate(frames):
        frame, exr, outp = fr[:3]
        t0 = time.time()
        try:
            if i:
                src.image.filepath = exr
                src.image.reload()
                relink(fr[3] if len(fr) > 3 else None)
            root, ext = os.path.splitext(outp)
            tmp = os.path.join(os.path.dirname(outp), ".tmp_" + os.path.basename(root) + ext)
            scene.render.filepath = tmp
            bpy.ops.render.render(write_still=True)
            if not os.path.exists(tmp):
                raise RuntimeError("compositor wrote nothing")
            os.replace(tmp, outp)
            print(json.dumps(dict(event="frame", shot=g["shot"], frame=frame, out=os.path.basename(outp),
                                  seconds=round(time.time() - t0, 3))), flush=True)
        except Exception as e:
            print(json.dumps(dict(event="error", shot=g["shot"], frame=frame, error=repr(e))), flush=True)
            traceback.print_exc()


def grade_group(g):
    if g.get("plain"):
        return plain_group(g)
    frames = g["frames"]
    scene = setup_scene(g["width"], g["height"], g["format"])
    nt = film.build_film(scene, g["time"], source=frames[0][1], overrides=g["overrides"] or None,
                         exposure=g["exposure"])
    blurred = add_vector_blur(nt) if g["blur"] else False
    src = nt.nodes["Source"]
    print(json.dumps(dict(event="group", shot=g["shot"], time=g["time"], exposure=g["exposure"],
                          overrides=g["overrides"], blur=blurred, frames=len(frames),
                          look=scene.view_settings.look)), flush=True)
    for i, (frame, exr, out) in enumerate(frames):
        t0 = time.time()
        try:
            if i:
                src.image.filepath = exr
                src.image.reload()
            film.set_grain_seed(frame)
            root, ext = os.path.splitext(out)
            tmp = os.path.join(os.path.dirname(out), ".tmp_" + os.path.basename(root) + ext)
            scene.render.filepath = tmp
            bpy.ops.render.render(write_still=True)
            if not os.path.exists(tmp):
                raise RuntimeError("compositor wrote nothing")
            os.replace(tmp, out)
            print(json.dumps(dict(event="frame", shot=g["shot"], frame=frame, out=os.path.basename(out),
                                  seconds=round(time.time() - t0, 3))), flush=True)
        except Exception as e:
            print(json.dumps(dict(event="error", shot=g["shot"], frame=frame, error=repr(e))), flush=True)
            traceback.print_exc()


def main():
    job = json.load(open(ARGV[0]))
    t0 = time.time()
    n = 0
    for g in job["groups"]:
        grade_group(g)
        n += len(g["frames"])
    print(json.dumps(dict(event="done", frames=n, seconds=round(time.time() - t0, 2))), flush=True)


try:
    main()
    sys.stdout.flush()
    os._exit(0)
except Exception:
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
