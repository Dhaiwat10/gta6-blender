"""Little Heron Key - master scene assembler.

    "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup \
        --python "<ROOT>/scripts/assemble.py" -- [--time day|golden|dusk] [--norender] [--skip veg,props,...]

Builds scene/keys_scene.blend from an empty file: appends every asset library (skipping missing
files/collections loudly), places structures as real objects (tint-safe), scatters vegetation as
instances (GN point scatter), sets cameras and the time preset (asm_time.set_time), audits, saves.
Tunables: scripts/asm_config.py. Helpers: asm_lib (append/instance/dedupe), asm_dress (structures,
props, boats, utilities, cameras), asm_scatter (vegetation), asm_audit (audit + stats).
Without --norender it also renders CAM_A_Aerial and CAM_Map at --time (CPU unless KEYS_GPU=1).
"""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402  (waits for a machine-wide Blender slot)

import bpy  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def _arg(name, default):
    if name in ARGS:
        i = ARGS.index(name)
        return ARGS[i + 1] if i + 1 < len(ARGS) else default
    return default


TIME = _arg("--time", "day")
NORENDER = "--norender" in ARGS
SKIP = set(_arg("--skip", "").split(",")) - {""}
OUT = common.SCENE_DIR / "keys_scene.blend"
TOP = ["WORLD_Terrain", "WORLD_Water", "WORLD_Highway", "WORLD_Viaduct", "WORLD_Dock", "WORLD_Shop",
       "WORLD_Houses", "PROPS_Hub", "PROPS_Vehicles", "PROPS_Beach", "VEG_Palms", "VEG_Mangrove", "VEG_Scatter",
       "VEG_Houses", "VEG_Viaduct", "VEG_Islets", "VEG_Carpet", "MARINE", "UTIL", "CAMERAS", "SKY"]


def main():
    t0 = time.time()
    common.reset_scene()
    import asm_config as C
    import asm_lib as L
    import asm_dress as D
    import asm_scatter as S
    import asm_audit as A
    import asm_time as T
    for name in TOP:
        L.top_collection(name)
    tick = [time.time()]

    def step(msg):
        L.log("-- %s (%.0f s, total %.0f s)" % (msg, time.time() - tick[0], time.time() - t0))
        tick[0] = time.time()

    D.world_shells(); step("world shells")
    placed = D.structures(); step("structures")
    if "marine" not in SKIP:
        D.boats(); D.channel_markers(); step("boats + markers")
    if "props" not in SKIP:
        D.hub_props(); step("hub props")
    pole_xy = D.utilities() if "util" not in SKIP else []
    if "util" not in SKIP:
        D.street_lights()
    step("utilities")
    pb = D.PalmBucket(L.top_collection("VEG_Palms"))
    palms = D.hub_palms(pb)
    palms += D.houses_dressing(placed, pb.add)
    palms += S.far_key_beach_palms(None, pb.add)
    step("palms")
    D.viaduct_veg()
    if "veg" not in SKIP:
        VS = L.top_collection("VEG_Scatter")
        S.mangrove_fringes(L.top_collection("VEG_Mangrove")); step("mangroves")
        S.far_islets(L.top_collection("VEG_Islets"))
        S.dune(VS, C.DUNE, "South", 13)
        S.dune(VS, C.FAR_DUNE, "FarKey", 14)
        S.shells_and_rocks(L.top_collection("PROPS_Beach"))
        S.road_grass(VS)
        S.toe_shrubs(VS, pole_xy)
        carpet = S.carpet(L.top_collection("VEG_Carpet"), pb.add)     # phase-2 land cover (skips if absent)
        if carpet:
            palms += carpet[2]                                   # palms rising out of the inland groves
        sh = carpet is None          # with the carpet: only the tufts / sea oats layer (recipe: ~50 per 1000 m2)
        S.inland(VS, [(-470.0, -60.0, -62.0, 95.0), (-60.0, 32.0, -40.0, 30.0)], "Home", 17, shrubs=sh,
                 tuft_keep=1.0 if sh else 0.45)
        S.inland(VS, [(346.0, 800.0, -60.0, 85.0)], "FarKey", 18, shrubs=sh, tuft_keep=1.0 if sh else 0.45)
        S.hub_ground(VS)
    npalms = pb.emit()
    L.log("palms: %d" % npalms)
    if "veg" not in SKIP:
        S.palm_litter(VS, palms)
        step("scatter")
    D.cameras()
    if "veg" not in SKIP:
        S.cam_details(L.top_collection("PROPS_Beach"))
    D._include_all_layers()
    # material / image dedupe
    lib_names = set()
    try:
        with bpy.data.libraries.load(str(common.LIB_MATERIALS), link=False) as (src, _dst):
            lib_names = set(src.materials)
        common._drop_empty_library(common.LIB_MATERIALS)
    except Exception as e:
        L.log("could not read lib names:", e)
    ds = L.dedupe(lib_names)
    L.log("dedupe: %s" % ds)
    L.halve_images(C.HALVE_IMAGES_OF)
    step("dedupe")
    T.set_time(TIME)
    step("set_time")
    rep = A.audit()
    st = A.stats()
    st["build_seconds"] = round(time.time() - t0)
    A.write_json(str(common.REPORTS / "assembly_audit.json"), rep, st)
    L.log("MISSING summary: %s" % (L.MISSING or "none"))
    bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y = C.RENDER["res"]
    common.save_blend(OUT)
    step("saved")
    if not NORENDER:
        import render_shot
        render_shot.render_cams(["CAM_A_Aerial", "CAM_Map"], TIME, C.RENDER["res"], 64, common.RENDERS / "test")
    L.log("ASSEMBLE_OK in %.0f s" % (time.time() - t0))


try:
    main()
    sys.stdout.flush()
    os._exit(0)
except Exception:
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
