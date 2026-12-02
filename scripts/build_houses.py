"""Little Heron Key - houses of the key (background / middle-distance buildings).

Builds five fully procedural buildings, each its own collection with origin at the centre of
its footprint at ground level (z = 0), long axis X, front +Y, lights in a child LGT_ collection:
  AST_StiltHouse_A  conch-pink, hip roof over a wrap-around porch, round concrete piles
  AST_StiltHouse_B  key-lime yellow, broken-pitch gable, CBS columns, storage room, roof tank
  AST_StiltHouse_C  sky-blue conch style, steep gable + deep porch, skiff on trailer below
  AST_Cottage_A     1950s CBS stucco cottage, low hip roof, carport
  AST_Shed_A        rusty corrugated boat shed / workshop with lean-to
All buildings sit at the world origin in assets/houses.blend (one root Empty "<name>_Root"
per building parents its objects) - instance or append the AST_ collection and move it.

Run:
  "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_houses.py"
Options after `--`:  --only A,B,C,Cottage,Shed   --views lineup,a34,aerial,far,dusk|none   --nosave
"""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402  (blocks until a Blender slot is free)

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def _arg(name, default):
    if name in ARGS:
        i = ARGS.index(name)
        return ARGS[i + 1] if i + 1 < len(ARGS) else default
    return default


ONLY = _arg("--only", "A,B,C,Cottage,Shed").split(",")
VIEWS = _arg("--views", "lineup,a34,aerial,far,dusk").split(",")
SAVE = "--nosave" not in ARGS

# ----------------------------------------------------------------------------- parameters
LINEUP_ORDER = ["Cottage", "A", "B", "C", "Shed"]
LINEUP_GAP = 2.5          # m between bounding boxes in the line-up preview
LINEUP_DIST = 25.0        # camera distance to the house fronts
REF_POST_H = 1.8
BUDGET = {"A": 90000, "B": 90000, "C": 90000, "Cottage": 50000, "Shed": 25000}
A34 = {"A": (-58.0, 15.0), "B": (40.0, 15.0), "C": (-35.0, 15.0),   # bearing from front axis, distance
       "Cottage": (35.0, 13.0), "Shed": (-35.0, 11.0)}


def bbox(coll):
    mn = np.array([1e9, 1e9, 1e9])
    mx = -mn
    for ob in coll.all_objects:
        if ob.type != "MESH" or len(ob.data.vertices) == 0:
            continue
        co = np.empty(len(ob.data.vertices) * 3)
        ob.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        mn = np.minimum(mn, co.min(0))
        mx = np.maximum(mx, co.max(0))
    return mn, mx


def build_all():
    import houses_defs as D
    import houses_lib as HL
    makers = {"A": D.house_A, "B": D.house_B, "C": D.house_C, "Cottage": D.cottage, "Shed": D.shed}
    out = {}
    for key in LINEUP_ORDER:
        if key not in ONLY:
            continue
        t0 = time.time()
        B, info = makers[key]()
        coll = B.finish()
        tris = HL.tri_count(coll)
        mn, mx = bbox(coll)
        fp = B.footprint
        info.update(name=coll.name, coll=coll, root=B.root, tris=tris, bb_min=mn, bb_max=mx,
                    footprint=(fp[2] - fp[0], fp[3] - fp[1]), objects=len(B.objects), lights=len(B.lights))
        out[key] = info
        flag = "OK" if tris <= BUDGET[key] else "OVER BUDGET"
        print("[houses] %-18s tris %6d (budget %d %s)  bbox %s .. %s  objs %d  lights %d  %.1fs" % (
            coll.name, tris, BUDGET[key], flag, np.round(mn, 2), np.round(mx, 2), len(B.objects),
            len(B.lights), time.time() - t0), flush=True)
    return out


def ref_post(loc):
    coll = bpy.data.collections.get(common.PREVIEW_COLLECTION) or common.new_collection(common.PREVIEW_COLLECTION)
    import math
    n = 12
    r = 0.06
    v = [(r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n), z) for z in (0, REF_POST_H) for k in range(n)]
    f = [(k, (k + 1) % n, n + (k + 1) % n, n + k) for k in range(n)] + [tuple(range(n))[::-1], tuple(range(n, 2 * n))]
    ob = common.mesh_from_pydata("PRV_RefPost_1m8", v, f, coll)
    m = bpy.data.materials.new("M_PRV_RefPost")
    b = next(nd for nd in m.node_tree.nodes if nd.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (0.8, 0.25, 0.05, 1)
    ob.data.materials.append(m)
    ob.location = loc
    return ob


def show_only(info, keys):
    for k, i in info.items():
        i["coll"].hide_render = k not in keys


def previews(info):
    P = common.PREVIEWS
    # ---------------- per-house three-quarter views (house alone at the origin)
    if "a34" in VIEWS:
        common.setup_preview("day")
        for key, (bear, dist) in A34.items():
            if key not in info:
                continue
            show_only(info, [key])
            for i in info.values():
                i["root"].location = (0, 0, 0)
            import math
            b = math.radians(bear)
            cam = (dist * math.sin(b), dist * math.cos(b), 1.6)
            common.add_camera("CAM_Houses_34", cam, (0, 0, min(3.6, 0.45 * info[key]["bb_max"][2])), lens=24)
            common.render_preview(P / ("houses_%s_34.png" % key.lower()), samples=48)
    # ---------------- line-up
    keys = [k for k in LINEUP_ORDER if k in info][::-1]   # camera looks toward -Y: +X is screen-left
    show_only(info, keys)
    cur = 0.0
    xs = {}
    for k in keys:
        mn, mx = info[k]["bb_min"], info[k]["bb_max"]
        xs[k] = cur - mn[0]
        cur = xs[k] + mx[0] + LINEUP_GAP
    total = cur - LINEUP_GAP
    for k in keys:
        info[k]["root"].location = (xs[k] - total / 2, 0, 0)
    front = max(info[k]["bb_max"][1] for k in keys if k != "A") if len(keys) > 1 else 5.0
    post_x = (xs.get("A", 0) + xs.get("B", 0)) / 2 - total / 2 if "A" in xs and "B" in xs else 0.0
    ref_post((post_x, front + 4.0, 0))
    lineup_cam = ((0, front + LINEUP_DIST, 3.2), (0, 0, 3.4), 15)
    if "lineup" in VIEWS:
        common.setup_preview("day")
        common.add_camera("CAM_Houses_Lineup", *lineup_cam[:2], lens=lineup_cam[2])
        common.render_preview(P / "houses_lineup.png", res=(960, 420), samples=48)
    if "aerial" in VIEWS:
        common.setup_preview("day")
        common.add_camera("CAM_Houses_Aerial", (-22, 52, 46), (0, 0, 1.5), lens=28)
        common.render_preview(P / "houses_aerial.png", samples=48)
    if "far" in VIEWS:
        common.setup_preview("day")
        common.add_camera("CAM_Houses_120m", (28, 117, 2.4), (0, 0, 3.5), lens=70)
        common.render_preview(P / "houses_120m.png", samples=48)
    if "dusk" in VIEWS:
        common.setup_preview("dusk")
        common.add_camera("CAM_Houses_Lineup", *lineup_cam[:2], lens=lineup_cam[2])
        common.render_preview(P / "houses_dusk.png", res=(960, 420), samples=64)
    # restore: everything at the origin and visible
    for i in info.values():
        i["root"].location = (0, 0, 0)
        i["coll"].hide_render = False
    post = bpy.data.objects.get("PRV_RefPost_1m8")
    if post:
        post.hide_render = True


def main():
    t0 = time.time()
    common.reset_scene()
    info = build_all()
    if "none" not in VIEWS:
        previews(info)
    if SAVE:
        common.save_blend(common.ASSETS / "houses.blend")
    print("[houses] SUMMARY")
    for k, i in info.items():
        print("[houses]   %-18s footprint %.1f x %.1f m  floor %.2f  eave %.2f  ridge %.2f  height %.2f  tris %d" % (
            i["name"], i["footprint"][0], i["footprint"][1], i["zf"], i["eave"], i["ridge"], i["bb_max"][2], i["tris"]))
    print("[houses] total tris %d, done in %.1fs" % (sum(i["tris"] for i in info.values()), time.time() - t0))


try:
    main()
except Exception:
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
