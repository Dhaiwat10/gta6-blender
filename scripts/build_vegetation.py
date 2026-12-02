"""Little Heron Key - vegetation library (everything except palms).

Builds assets/vegetation.blend with one AST_<name> collection per plant (origin
at the centre of the base, z = 0 at ground / waterline), renders previews to
previews/vegetation_*.png.

Run (full):
  "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_vegetation.py"
Iterate on a part (no save):
  ... --python build_vegetation.py -- --only mangrove,islet --prev clump,above --nosave
Groups: mangrove islet shrub ground. Previews: lineup clump above islets shrubs grass litter golden.
"""
import math
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

import common  # noqa: E402
import veg_materials  # noqa: E402
import veg_mangrove as VM  # noqa: E402
import veg_shrubs as VS  # noqa: E402
import veg_ground as VG  # noqa: E402
import veg_land as VL  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def _arg(flag, default=None):
    if flag in ARGS:
        i = ARGS.index(flag)
        return ARGS[i + 1] if i + 1 < len(ARGS) and not ARGS[i + 1].startswith("--") else True
    return default


ONLY = set(str(_arg("--only", "mangrove,islet,shrub,ground,land")).split(","))
PREV = set(str(_arg("--prev", "lineup,clump,above,islets,shrubs,grass,litter,golden,land")).split(","))
NOSAVE = bool(_arg("--nosave", False))
SAMPLES = int(_arg("--samples", 64))
BLEND = common.ASSETS / "vegetation.blend"
STATS = {}
FAILED = []


# ---------------------------------------------------------------------------- registry
def registry(M):
    R = []
    if "mangrove" in ONLY:
        for name, cfg in VM.CLUMPS.items():
            R.append((name, lambda c, n=name, cfg=cfg: VM.build_clump(n, c, M, cfg)))
        R.append(("Mangrove_Seedling_A", lambda c: VM.build_seedling("Mangrove_Seedling_A", c, M, 61, 0.75)))
        R.append(("Mangrove_Seedling_B", lambda c: VM.build_seedling("Mangrove_Seedling_B", c, M, 62, 1.15)))
    if "islet" in ONLY:
        for name, cfg in VM.ISLETS.items():
            R.append((name, lambda c, n=name, cfg=cfg: VM.build_islet(n, c, M, cfg)))
    if "shrub" in ONLY:
        R += VS.registry(M)
    if "ground" in ONLY:
        R += VG.registry(M)
    if "land" in ONLY:
        R += VL.registry(M)
    return R


def build_all():
    M = veg_materials.make_all()
    for name, fn in registry(M):
        t = time.time()
        coll = common.new_collection("AST_" + name)
        try:
            obj, tris = fn(coll)
        except Exception:
            traceback.print_exc()
            print(f"[veg] FAILED {name}")
            FAILED.append(name)
            bpy.data.collections.remove(coll)
            continue
        for o in coll.all_objects:
            common.apply_scale(o)
        bb = np.vstack([np.array([o.matrix_world @ Vector(c) for c in o.bound_box]) for o in coll.all_objects])
        lo, hi = bb.min(0), bb.max(0)
        STATS[name] = dict(tris=tris, h=float(hi[2]), zmin=float(lo[2]), sx=float(hi[0] - lo[0]), sy=float(hi[1] - lo[1]))
        print(f"[veg] built {name:28s} tris {tris:7d}  h {hi[2]:5.2f}  zmin {lo[2]:5.2f}  "
              f"spread {hi[0]-lo[0]:5.2f} x {hi[1]-lo[1]:5.2f}  ({time.time()-t:.1f}s)")
    return M


# ---------------------------------------------------------------------------- preview helpers
def _exclude_assets(view_layer=None):
    vl = view_layer or bpy.context.view_layer
    for lc in vl.layer_collection.children:
        if lc.name.startswith("AST_"):
            lc.exclude = True


def layout(items):
    """items: list of (asset name, (x,y,z), rot_z_deg[, scale]). Places collection
    instances in PRV_Layout (cleared first)."""
    lay = common.new_collection("PRV_Layout")
    for o in list(lay.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for it in items:
        name, loc, rz = it[0], it[1], it[2]
        coll = bpy.data.collections.get("AST_" + name)
        if coll is None:
            continue
        e = bpy.data.objects.new("PRV_" + name, None)
        e.instance_type = "COLLECTION"
        e.instance_collection = coll
        e.location = loc
        e.rotation_euler = (0, 0, math.radians(rz))
        if len(it) > 3:
            e.scale = (it[3],) * 3
        lay.objects.link(e)


def _plane(name, size, z, mat, coll="PRV_Preview"):
    o = bpy.data.objects.get(name)
    if o is None:
        h = size / 2
        o = common.mesh_from_pydata(name, [(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [(0, 1, 2, 3)],
                                    common.new_collection(coll))
        o.data.materials.append(mat)
    o.location.z = z
    o.hide_render = False
    return o


def _hide(*names):
    for n in names:
        o = bpy.data.objects.get(n)
        if o:
            o.hide_render = True


def prv_materials():
    W = bpy.data.materials.get("M_PRV_Water") or bpy.data.materials.new("M_PRV_Water")
    b = next(n for n in W.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (0.42, 0.55, 0.56, 1)
    b.inputs["Roughness"].default_value = 0.04
    b.inputs["Transmission Weight"].default_value = 0.92
    b.inputs["IOR"].default_value = 1.33
    Mu = bpy.data.materials.get("M_PRV_Mud") or bpy.data.materials.new("M_PRV_Mud")
    b = next(n for n in Mu.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (0.09, 0.085, 0.065, 1)
    b.inputs["Roughness"].default_value = 0.9
    S = bpy.data.materials.get("M_PRV_Sand") or bpy.data.materials.new("M_PRV_Sand")
    b = next(n for n in S.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (0.58, 0.52, 0.41, 1)
    b.inputs["Roughness"].default_value = 0.92
    Wo = bpy.data.materials.get("M_PRV_WaterOpaque") or bpy.data.materials.new("M_PRV_WaterOpaque")
    b = next(n for n in Wo.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (0.03, 0.07, 0.08, 1)
    b.inputs["Roughness"].default_value = 0.08
    return W, Mu, S, Wo


def ref_post(loc=(0, 0, 0)):
    """1.8 m reference post with 0.3 m alternating bands."""
    coll = common.new_collection("PRV_Preview")
    o = bpy.data.objects.get("PRV_RefPost")
    if o is None:
        verts, faces, mats = [], [], []
        h = 0.04
        for k in range(6):
            z0, z1 = k * 0.3, (k + 1) * 0.3
            base = len(verts)
            verts += [(x, y, z) for z in (z0, z1) for y in (-h, h) for x in (-h, h)]
            f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
            faces += [tuple(base + i for i in q) for q in f]
            mats += [k % 2] * 6
        o = common.mesh_from_pydata("PRV_RefPost", verts, faces, coll)
        o.data.polygons.foreach_set("material_index", np.array(mats, np.int32))
        for nm, c in (("M_PRV_PostWhite", (0.7, 0.7, 0.7)), ("M_PRV_PostRed", (0.5, 0.04, 0.03))):
            m = bpy.data.materials.get(nm) or bpy.data.materials.new(nm)
            next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = (*c, 1)
            o.data.materials.append(m)
    o.location = loc
    o.hide_render = False
    return o


def render(tag, time_of_day, cam_loc, target, lens, ground="grey", post=None, res=(960, 540)):
    W, Mu, S, Wo = prv_materials()
    common.setup_preview(time_of_day, ground=(ground == "grey"))
    _hide("PRV_Water", "PRV_Mud", "PRV_Sand", "PRV_RefPost", "PRV_WaterFar")
    if ground == "water":
        _plane("PRV_Water", 400, 0.0, W)
        _plane("PRV_Mud", 400, -0.85, Mu)
    elif ground == "sea":
        _plane("PRV_WaterFar", 40000, 0.0, Wo)
    elif ground == "sand":
        _plane("PRV_Sand", 400, 0.0, S)
    if post is not None:
        ref_post(post)
    common.add_camera("CAM_PRV", cam_loc, target, lens)
    path = common.PREVIEWS / f"vegetation_{tag}.png"
    common.render_preview(path, res=res, samples=SAMPLES)


def previews():
    _exclude_assets()
    names = set(STATS)
    if "lineup" in PREV:
        items, post = [], None
        big = [n for n in ("Mangrove_A", "Mangrove_B", "Mangrove_C", "Mangrove_D") if n in names]
        x = -16.0
        for n in big:
            w = STATS[n]["sx"]
            x += w / 2
            items.append((n, (x, 9, 0), 0)); x += w / 2 + 0.5
        mid = [n for n in ("Mangrove_Seedling_A", "Mangrove_Seedling_B", "SeaGrape_A", "SeaGrape_B", "Buttonwood_A",
                           "Buttonwood_B", "Bougainvillea_A", "Shrub_Deck_A", "Shrub_Deck_B") if n in names]
        x = -13.0
        for n in mid:
            w = max(STATS[n]["sx"], 0.8)
            x += w / 2
            items.append((n, (x, 2.5, 0), 0)); x += w / 2 + 0.4
        small = [n for n in ("SeaOats_A", "SeaOats_B", "SeaOats_C", "GrassTuft_A", "GrassTuft_B", "GrassTuft_C",
                             "GrassTuft_D", "BeachVine_A", "Wrack_A", "Wrack_B", "Driftwood_A", "Driftwood_B",
                             "RockScatter_A", "RockScatter_B", "RockScatter_C") if n in names]
        x = -10.0
        for n in small:
            w = max(STATS[n]["sx"], 0.4)
            x += w / 2
            items.append((n, (x, -2.0, 0), 0)); x += w / 2 + 0.3
        layout(items)
        render("lineup", "day", (-1.0, -22.0, 5.0), (-1.0, 4.0, 2.0), 30, ground="grey", post=(-14.5, -1.0, 0))
    if "clump" in PREV and "Mangrove_A" in names:
        layout([("Mangrove_A", (0, 0, 0), 0), ("Mangrove_C", (7.5, 5.5, 0), 70), ("Mangrove_Seedling_A", (-2.8, -4.0, 0.0), 0),
                ("Mangrove_Seedling_B", (-3.6, -3.0, 0.0), 50)])
        render("clump_water", "day", (6.0, -10.3, 0.7), (0.3, 0.0, 2.3), 30, ground="water")   # water level, 12 m
        render("clump_roots", "day", (1.8, -4.6, 0.45), (0.0, 0.0, 0.6), 28, ground="water")
    if "above" in PREV and "Mangrove_A" in names:
        layout([("Mangrove_A", (0, 0, 0), 0)])
        render("clump_above", "day", (0.0, -21.2, 23.8), (0.0, 0.0, 2.6), 60, ground="water")   # 45 deg, 30 m
    if "leafclose" in PREV and "Mangrove_A" in names:
        layout([("Mangrove_A", (0, 0, 0), 0)])
        render("clump_leaves", "day", (1.5, -5.4, 2.6), (0.6, -3.0, 2.6), 50, ground="water")
    if "islets" in PREV and "MangroveIslet_Far_A" in names:
        layout([("MangroveIslet_Far_A", (-115, 40, 0), 0), ("MangroveIslet_Far_B", (-35, 0, 0), 0),
                ("MangroveIslet_Far_C", (75, 60, 0), 0)])
        render("islets_300m", "day", (0.0, -300.0, 46.0), (-10.0, 0.0, 2.0), 40, ground="sea")
        render("islets_150m", "day", (-40.0, -150.0, 45.0), (-40.0, 0.0, 3.0), 50, ground="sea")
    if "islets" in PREV and "MangroveIslet_Mid_A" in names:
        layout([("MangroveIslet_Mid_A", (-24, 8, 0), 0), ("MangroveIslet_Mid_B", (18, 0, 0), 0)])
        render("islets_mid_150m", "day", (0.0, -150.0, 45.0), (-2.0, 0.0, 3.0), 55, ground="sea")
    if "shrubs" in PREV:
        for n, tgt_h in (("SeaGrape_A", 1.3), ("Buttonwood_A", 1.1), ("Bougainvillea_A", 1.0), ("Shrub_Deck_A", 0.5)):
            if n not in names:
                continue
            layout([(n, (0, 0, 0), 0)] + ([("Shrub_Deck_B", (1.0, 0.6, 0), 0)] if n == "Shrub_Deck_A" else []))
            d = 3.0 if n != "Shrub_Deck_A" else 2.2
            render("shrub_" + n.lower(), "day", (d * 0.5, -d, tgt_h + 0.4), (0, 0, tgt_h), 35, ground="sand")
    if "grass" in PREV and "SeaOats_A" in names:
        layout([("SeaOats_A", (0, 0.6, 0), 0), ("SeaOats_B", (-1.1, 1.4, 0), 40), ("GrassTuft_A", (0.7, -0.5, 0), 0),
                ("GrassTuft_B", (-0.5, -0.6, 0), 0), ("GrassTuft_C", (0.0, -1.1, 0), 0), ("GrassTuft_D", (1.2, 0.3, 0), 0)])
        render("grass", "day", (0.6, -2.6, 0.9), (0.0, 0.2, 0.45), 32, ground="sand")
    if "litter" in PREV and "Wrack_A" in names:
        layout([("Wrack_A", (0, 0.4, 0), 10), ("Driftwood_A", (-0.4, -0.5, 0), -15), ("RockScatter_A", (1.2, -0.6, 0), 0),
                ("BeachVine_A", (-1.8, 1.6, 0), 0), ("Driftwood_B", (1.4, 1.2, 0), 60), ("RockScatter_B", (-1.4, -0.9, 0), 0)])
        render("litter", "day", (0.4, -2.6, 1.3), (0.0, 0.0, 0.0), 30, ground="sand")
    if ("land" in PREV or "patch" in PREV) and "HammockTree_A" in names:
        land_previews(names, lineup="land" in PREV)
    if "golden" in PREV and "Mangrove_A" in names:
        layout([("Mangrove_A", (0, 0, 0), 0), ("SeaOats_A", (6.5, -2.3, 0.0), 0), ("SeaOats_C", (7.4, -1.6, 0.0), 0),
                ("SeaOats_B", (5.9, -3.0, 0.0), 70)])
        render("golden_backlit", "golden", (11.0, -3.8, 0.75), (1.5, 0.0, 2.1), 28, ground="water")


LAND_LINEUP = ["HammockTree_A", "HammockTree_B", "HammockTree_C", "Scrub_A", "Scrub_B", "Scrub_C",
               "GroundCover_A", "GroundCover_B", "GroundCover_C", "GrassClump_A", "GrassClump_B"]
# test patch: (asset list, count, min spacing m, scale range)
PATCH = [
    (["HammockTree_A", "HammockTree_B", "HammockTree_C"], 26, 5.0, (0.85, 1.2)),
    (["Scrub_A", "Scrub_B", "Scrub_C"], 110, 1.9, (0.8, 1.3)),
    (["GroundCover_A", "GroundCover_B", "GroundCover_C"], 120, 2.2, (0.9, 1.5)),
    (["GrassClump_A", "GrassClump_B"], 300, 0.8, (0.8, 1.25)),
    (["GrassTuft_B", "GrassTuft_C", "SeaOats_A", "SeaOats_B"], 80, 0.7, (0.9, 1.2)),
]
PATCH_SIZE = 40.0


def scatter_patch(names, seed=909):
    rng = np.random.default_rng(seed)
    items = []
    h = PATCH_SIZE / 2
    for assets, count, spacing, (s0, s1) in PATCH:
        assets = [a for a in assets if a in names]
        if not assets:
            continue
        pts = []
        tries = 0
        while len(pts) < count and tries < count * 60:
            tries += 1
            q = rng.uniform(-h, h, 2)
            if all((q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 > spacing ** 2 for p in pts):
                pts.append(q)
        for q in pts:
            items.append((assets[rng.integers(len(assets))], (float(q[0]), float(q[1]), 0.0),
                          float(rng.uniform(0, 360)), float(rng.uniform(s0, s1))))
    return items


def land_previews(names, lineup=True):
    items = []
    for row, y in ((LAND_LINEUP[:6], 6.0), (LAND_LINEUP[6:], 0.0)):
        row = [n for n in row if n in names]
        tot = sum(max(STATS[n]["sx"], 1.0) for n in row) + 0.6 * (len(row) - 1)
        x = -tot / 2
        for n in row:
            w = max(STATS[n]["sx"], 1.0)
            x += w / 2
            items.append((n, (x, y, 0), 0)); x += w / 2 + 0.6
    if lineup:
        layout(items)
        render("land_lineup", "day", (0.0, -30.0, 7.0), (0.0, 3.0, 2.0), 30, ground="sand", post=(-12.0, -2.0, 0))
    items = scatter_patch(names)
    print(f"[veg] patch instances: {len(items)}")
    layout(items)
    render("land_patch_aerial", "day", (0.0, -38.0, 40.0), (0.0, 0.0, 0.0), 35, ground="sand")
    render("land_patch_eye", "day", (-4.0, -24.0, 1.7), (0.0, 0.0, 1.3), 30, ground="sand")


# ---------------------------------------------------------------------------- main
def report_totals():
    tot = sum(s["tris"] for s in STATS.values())
    for n, s in STATS.items():
        print(f"STAT {n:26s} tris {s['tris']:7d} h {s['h']:6.2f} zmin {s['zmin']:6.2f} spread {s['sx']:6.2f} x {s['sy']:6.2f}")
    print("TOTAL_TRIS", tot)


def cleanup_for_save():
    lay = bpy.data.collections.get("PRV_Layout")
    if lay:
        for o in list(lay.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.collections.remove(lay)
    for n in ("PRV_Water", "PRV_Mud", "PRV_Sand", "PRV_WaterFar", "PRV_RefPost"):
        o = bpy.data.objects.get(n)
        if o:
            bpy.data.objects.remove(o, do_unlink=True)
    for lc in bpy.context.view_layer.layer_collection.children:
        if lc.name.startswith("AST_"):
            lc.exclude = False
    bpy.ops.outliner.orphans_purge(do_recursive=True) if bpy.ops.outliner.orphans_purge.poll() else None


def main():
    t0 = time.time()
    common.reset_scene()
    build_all()
    print(f"[veg] build time {time.time()-t0:.1f}s")
    report_totals()
    if PREV and PREV != {"none"}:
        previews()
    if FAILED:
        print("[veg] FAILED assets:", FAILED)
    if not NOSAVE and not FAILED:
        cleanup_for_save()
        tmp = BLEND.with_name("vegetation.tmp.blend")
        common.save_blend(tmp)
        os.replace(tmp, BLEND)          # atomic: the assembler may be reading the old file
        print("[veg] renamed ->", BLEND)
    print(f"[veg] done in {time.time()-t0:.1f}s")


try:
    main()
except Exception:
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
