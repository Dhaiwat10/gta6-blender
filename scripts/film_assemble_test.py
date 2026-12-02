"""Test driver for scripts/film_assemble.py: clay preview renders of the construction (never saves).

    blender -b --factory-startup --python scripts/film_assemble_test.py -- --shot S01 \
        [--f0 1 --f1 43] [--frames auto|A,B,C] [--out renders/film/review/assemble_test] \
        [--res 640x360] [--samples 16] [--seed 0] [--no-blur] [--norender] [--probe]

--frames auto: f0, f0+2, f0+4, f0+6, six frames over the rest of the window, f1+2 (default). Default window: film_buildup_plan.
Clay look for preview only: a view-layer material override (grey diffuse; water below z=0.03 a cooler
grey), a neutral grey sky, one test sun, all scene lights and the haze volume hidden. Motion blur stays
as film_shots.setup_shot sets it (on, shutter 0.5), persistent data on. render_device.configure() last.
--probe: no render; checks the GN reveal (evaluated instance counts) and sub-frame stability.
Writes <out>/<shot>_<frame>.png and <out>/<shot>_times.json (state and render seconds per frame).
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

import bpy  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def arg(name, default=None):
    if name in ARGS:
        i = ARGS.index(name)
        if i + 1 < len(ARGS) and not ARGS[i + 1].startswith("--"):
            return ARGS[i + 1]
        return True
    return default


def clay(scene):
    mat = bpy.data.materials.new("TEST_Clay")
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    bsdf = next(n for n in N if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = 0.9
    geo = N.new("ShaderNodeNewGeometry")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(geo.outputs["Position"], sep.inputs[0])
    mr = N.new("ShaderNodeMapRange")
    mr.inputs[1].default_value = 0.0
    mr.inputs[2].default_value = 0.06
    L.new(sep.outputs["Z"], mr.inputs[0])
    mix = N.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["A"].default_value = (0.20, 0.26, 0.32, 1.0)     # water: cool grey
    mix.inputs["B"].default_value = (0.62, 0.60, 0.57, 1.0)     # land / objects: warm clay
    L.new(mr.outputs[0], mix.inputs["Factor"])
    L.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bpy.context.view_layer.material_override = mat
    w = bpy.data.worlds.new("TEST_ClayWorld")
    bg = next((n for n in w.node_tree.nodes if n.type == "BACKGROUND"), None)
    if bg is None:
        bg = w.node_tree.nodes.new("ShaderNodeBackground")
        out = next(n for n in w.node_tree.nodes if n.type == "OUTPUT_WORLD")
        w.node_tree.links.new(bg.outputs[0], out.inputs[0])
    bg.inputs["Color"].default_value = (0.75, 0.78, 0.82, 1.0)
    bg.inputs["Strength"].default_value = 0.45
    scene.world = w
    for ob in scene.objects:
        if ob.type == "LIGHT" or ob.name == "Haze_Volume":
            ob.hide_render = True
    sd = bpy.data.lights.new("TEST_Sun", "SUN")
    sd.energy = 4.0
    sd.angle = 0.2
    so = bpy.data.objects.new("TEST_Sun", sd)
    so.rotation_euler = (0.95, 0.0, 2.3)
    scene.collection.objects.link(so)
    vs = scene.view_settings
    vs.exposure = 0.0
    try:
        vs.look = "None"
    except TypeError:
        pass
    scene.render.use_compositing = False


def probe(scene, A, f0, f1):
    """GN reveal: evaluated instance count of a few scatter objects across the window; sub-frames."""
    st = A.state()
    out = {}
    groups = {}
    for g in st["gn"]:
        groups.setdefault(g["group"], []).append(g)
    pick = []
    for k, gl in groups.items():
        gl = sorted(gl, key=lambda g: -g["nvis"])
        if gl:
            pick.append(gl[0])
    for f in range(f0, f1 + 1, 2):
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        cnt = {g["name"]: 0 for g in pick}
        names = set(cnt)
        for inst in dg.object_instances:
            if inst.is_instance and inst.parent and inst.parent.name in names:
                cnt[inst.parent.name] += 1
        out[f] = {k: (v, bpy.data.objects[k].hide_render) for k, v in cnt.items()}
    print("[assemble_test] GN instances per frame", json.dumps(out), flush=True)
    # sub-frames: frame f with the shutter at -0.25 / +0.25 must not change anything
    mid = (f0 + f1) // 2

    def snap():
        return [(tuple(it["root"].delta_scale), tuple(it["root"].delta_location),
                 tuple(o.hide_render for o in it["objs"])) for it in st["items"]] + \
               [(g["ob"].hide_render, g["ob"].modifiers.get(A.MOD_NAME) is not None) for g in st["gn"]] + \
               [st["frame_socket"].default_value]
    scene.frame_set(mid)
    ref = snap()
    same = []
    for (f, sub) in ((mid - 1, 0.75), (mid, 0.25), (mid - 1, 0.5), (mid, 0.49)):
        scene.frame_set(f, subframe=sub)
        same.append(snap() == ref)
    scene.frame_set(mid + 1)
    moved = snap() != ref
    print("[assemble_test] sub-frames within frame %d unchanged: %s; frame %d differs: %s"
          % (mid, same, mid + 1, moved), flush=True)


def main():
    import film_shots as F
    import film_assemble as A
    shot = arg("--shot", "S01")
    win = A.plan_windows()
    f0 = int(arg("--f0", win[shot][0]))
    f1 = int(arg("--f1", win[shot][1]))
    fr = arg("--frames", "auto")
    if fr == "auto":
        a = f0 + 6                         # land rise: f0, f0+2, f0+4, f0+6; then 6 frames over the build
        frames = sorted({f0, f0 + 2, f0 + 4, a} | {a + int(round(i * (f1 - a) / 6.0)) for i in range(1, 7)}) + [f1 + 2]
    else:
        frames = [int(v) for v in fr.split(",")]
    out = arg("--out", "renders/film/review/assemble_test")
    out = out if os.path.isabs(out) else str(common.ROOT / out)
    os.makedirs(out, exist_ok=True)
    res = tuple(int(v) for v in arg("--res", "640x360").split("x"))
    samples = int(arg("--samples", "16"))
    seed = int(arg("--seed", "0"))
    bpy.ops.wm.open_mainfile(filepath=str(common.SCENE_DIR / "keys_scene.blend"), load_ui=False)
    common._no_backups()
    scene = bpy.context.scene
    t = time.time()
    info = F.setup_shot(scene, shot, water=True, motion_blur=not arg("--no-blur", False))
    print("[assemble_test] setup_shot %.1f s" % (time.time() - t), json.dumps(info), flush=True)
    r = scene.render
    r.resolution_x, r.resolution_y = res
    r.resolution_percentage = 100
    info = A.install(scene, shot, f0, f1, seed=seed)
    print("[assemble_test] install", json.dumps(info), flush=True)
    if arg("--probe", False):
        probe(scene, A, f0, f1)
    if arg("--norender", False):
        return
    clay(scene)
    r.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.05
    scene.cycles.use_denoising = True
    r.use_persistent_data = True
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    import render_device
    print("[assemble_test] device", render_device.configure(scene), flush=True)
    times = []
    for f in frames:
        t = time.perf_counter()
        scene.frame_set(f)
        ts = time.perf_counter() - t
        r.filepath = os.path.join(out, "%s_%04d.png" % (shot, f))
        t = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        tr = time.perf_counter() - t
        times.append(dict(frame=f, state_s=round(ts, 4), render_s=round(tr, 2)))
        print("[assemble_test] frame %d state %.3f s render %.2f s" % (f, ts, tr), flush=True)
    json.dump(dict(shot=shot, f0=f0, f1=f1, res=res, samples=samples, times=times,
                   apply_ms=[round(1000 * x, 2) for x in A.state()["apply_s"]]),
              open(os.path.join(out, "%s_times.json" % shot), "w"), indent=1)
    print("[assemble_test] DONE", flush=True)


try:
    main()
    sys.stdout.flush()
    os._exit(0)
except Exception:
    import traceback
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
