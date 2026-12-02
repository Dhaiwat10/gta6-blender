"""Heron's Bait & Tackle (hero bait shop) + its roadside pole sign.

Output: assets/shop.blend with
  AST_Shop          (lights in child LGT_Shop)          origin = footprint centre at ground, front (+Y) = water/porch side
  AST_ShopRoadSign  (lights in child LGT_ShopRoadSign)  origin = pole base
Previews: previews/shop_*.png, previews/shop_roadsign_*.png

Run:  "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_shop.py"
      add  -- --fast   to render only the front three-quarter + dusk porch (iteration)
      add  -- --views shop_porch,shop_dusk_front,shop_roadsign   to render a chosen subset
      add  -- --norender  to skip all previews
Modules: shop_lib.py (helpers), shop_body.py (shell), shop_props.py (props/signs/neon/lights), shop_roadsign.py.
"""
import os
import random
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402

import common  # noqa: E402
import shop_lib as L  # noqa: E402
import shop_body as SB  # noqa: E402
import shop_props as SP  # noqa: E402
import shop_roadsign as RSM  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

# ============================================================================ parameters
SEED = 61
HW, HD = 7.0, 4.5                 # half footprint (14 x 9 m)
FLOOR_Z = 0.5                     # floor top above ground (world 1.6 on ground 1.1)
WALL_TOP = 3.6                    # top plate / eave line (3.1 m above the floor)
PITCH = 0.5                       # 6:12 main gable, ridge along X
OVERHANG = 0.6                    # back eave + gable overhang
FRONT_OVERHANG = 0.3              # front main eave (laps over the porch roof)
PORCH_DEPTH, DECK_DEPTH = 3.5, 3.5
PORCH_TOP_AT_WALL = 3.45          # porch shed roof sheet height at the wall
PORCH_PITCH = 0.12                # ~1.5:12
PORCH_OH = 0.3
POST = 0.14
POST_X = (-6.93, -4.2, -1.4, 1.4, 4.2, 6.93)
DECK_OPENING_X, DECK_OPENING_W = 5.0, 2.4   # rail opening lined up with the dock at world x = -30
DOCK_Z = 0.1                      # dock deck (world 1.2) in asset space
DOCK_JOIN_Y = 12.0                # bulkhead line y = 56 world
WEST_STEPS = (8.6, 10.6)          # y-range of the steps off the west end of the open deck
EAST_STEPS = (5.4, 7.0)           # y-range of the steps off the east end of the porch
# siding locked to the library texture (weathered_plank_siding: 0.12 m boards; library triplanar offset (0.37,0.53,0.29) tiles)
LAP = 0.12
SIDING_Z0 = 0.4166                # board bottoms at z = 0.0566 + k*0.12 (texture offset 0.29 tiles included)
SKIRT = (0.26, 0.44)
SKIRT_T = 0.026
T_BOT, T_TOP = 0.022, 0.007
# deck boards locked to wood_planks_grey seams (0.14 m pitch at x/y = k*0.14)
BOARD_PITCH, BOARD_GAP = 0.14, 0.008
DECK_SEAM_Y = 0.049              # Wood_Dock (planks along X) seams at y = 0.049 + k*0.14
PORCH_SEAM_X = 0.021             # Wood_Dock_Y (planks along Y) seams at x = 0.021 + k*0.14
REPLACED_P, BLEACHED_P = 0.06, 0.12
# corrugated sheets: corrugation along Y, phase-locked to corrugated_iron (15 waves per 1.12 m tile)
CORR_LAMBDA = 1.12 / 15
CORR_PHASE = 6.0935
CORR_SIGN = 1
CORR_AMP = 0.005
SHEET_COVER = 0.76
RUST_SHEETS_BACK = (6,)
RUST_SHEETS_FRONT = ()
PORCH_PATCH = (-3.3, 0.95)        # x, width of the rusty patch sheet on the porch roof
ROOF_STREAK_P = 0.13
RIDGE_SAG = 0.065
TANK_POS = (8.05, -2.9)
WEATHER_WALLS = ("back", "west")
PEEL_WEATHER, PEEL_OTHER = 14, 3
# colours (linear, via obj.color on tintable library materials)
SIDING_COLOR = (0.33, 0.68, 0.62)
SIDING_FADED = (0.46, 0.74, 0.69)
SIDING_REPAINT = (0.28, 0.64, 0.60)
TRIM_COLOR = (0.84, 0.83, 0.78)
SASH_COLOR = (0.80, 0.80, 0.75)
SHUTTER_COLOR = (0.90, 0.47, 0.42)
SCREENDOOR_COLOR = (0.82, 0.82, 0.77)
INNER_DOOR_COLOR = (0.72, 0.30, 0.24)
INTERIOR_WALL_COLOR = (0.50, 0.36, 0.22)
INTERIOR_CEIL_COLOR = (0.70, 0.64, 0.50)
CEILING_COLOR = (0.55, 0.78, 0.80)        # haint-blue porch ceiling
LATTICE_COLOR = (0.74, 0.73, 0.69)
RAIL_COLOR = (0.80, 0.79, 0.74)
BENCH_COLOR = (0.10, 0.27, 0.22)
ROCKER_COLOR = (0.84, 0.84, 0.79)
FISH_COLOR = (0.42, 0.58, 0.64)
SIGN_BOARD_COLOR = (0.86, 0.82, 0.69)
SIGN_FRAME_COLOR = (0.06, 0.13, 0.26)
SIGN_RED = (0.60, 0.07, 0.05)
SIGN_NAVY = (0.06, 0.13, 0.27)
SIGN_SHADOW = (0.08, 0.14, 0.24)
GOOSENECK_COLOR = (0.08, 0.22, 0.15)
BACK_LETTER_COLOR = (0.88, 0.87, 0.82)
BACK_SHADOW_COLOR = (0.55, 0.09, 0.06)
BACK_LETTERS_U, BACK_LETTERS_V, BACK_LETTERS_W, BACK_LETTERS_H = -3.45, 1.45, 5.0, 1.35
# lot-side (back wall, u = +x) practicals
LOT_ICE_U = (4.74, 6.02)          # second ice chest under the back window
LOT_DOOR_LAMP = (4.45, 2.12)      # caged jelly-jar beside the service door (u, v of the wall box)
LOT_GOOSE_V = 3.1                 # gooseneck flange height over the ice chest
LOT_NEON = (0.86, 2.4)            # DOCK neon centre, between the meter and the AC
LOT_LIGHT = (1.0, 0.70, 0.42)
LOT_GLOBE_STRENGTH = 0.15
LOT_DOOR_W = 1.4
LOT_GOOSE_W = 6.0
LOT_NEON_W = 0.5
# roof-line sign
SIGN_Y, SIGN_Z0, SIGN_W, SIGN_H = 5.15, 3.55, 8.4, 1.45
GOOSE_U = (-2.9, 0.0, 2.9)
# practical lights (emission strengths are multiplied by each material's LIGHTS_ON value)
NEON_R = 0.006                    # 12 mm tubes
NEON_STRENGTH = 4.0
NEON_GAIN = {"Red": 1.0, "Blue": 1.6, "Green": 0.7, "Amber": 0.9, "RSPink": 1.0}
NEON_RED = (1.0, 0.07, 0.03)
NEON_BLUE = (0.10, 0.28, 1.0)
NEON_GREEN = (0.12, 1.0, 0.22)
NEON_AMBER = (1.0, 0.42, 0.04)
NEON_SPILL_W = 0.8
FESTOON_COLOR = (1.0, 0.62, 0.30)
FESTOON_STRENGTH = 2.0
FESTOON_FILL_W = 0.4
PORCH_LIGHT = (1.0, 0.72, 0.45)
PORCH_FIX_STRENGTH = 0.15
PORCH_FIX_W = 1.6
PORCH_FIX_X = (-4.0, 0.0, 3.6)
INTERIOR_LIGHT = (1.0, 0.80, 0.58)
INTERIOR_STRENGTH = 2.0
INTERIOR_W = 6.0
COOLER_LIGHT = (0.85, 0.92, 1.0)
COOLER_STRENGTH = 1.5
COOLER_W = 1.5
GOOSE_LIGHT = (1.0, 0.75, 0.48)
GOOSE_BULB_STRENGTH = 5.0
GOOSE_W = 3.0
RS = dict(POLE_R=0.11, POLE_COLOR=(0.55, 0.12, 0.08), CABINET_COLOR=(0.05, 0.09, 0.16), CAB_W=2.6, CAB_H=1.5, CAB_D=0.34,
          CAB_Z0=4.45, ARROW_Z=3.75, BOARD_Z0=2.35, FACE_LIGHT=(1.0, 0.94, 0.82), FACE_STRENGTH=0.9,
          RED=(0.85, 0.06, 0.04), NAVY=(0.06, 0.14, 0.42), TEAL=(0.10, 0.75, 0.68), NEON=(1.0, 0.18, 0.45),
          ARROW_COLOR=(0.95, 0.72, 0.10), BULB_LIGHT=(1.0, 0.70, 0.38), BULB_STRENGTH=2.5, FACE_SPILL_W=2.0, ARROW_SPILL_W=0.6)

C = SimpleNamespace(**{k: v for k, v in dict(globals()).items() if k.isupper() and not k.startswith("_")})


# ============================================================================ build

def tri_count(coll):
    n = 0
    for o in coll.all_objects:
        if o.type == "MESH":
            n += sum(len(p.vertices) - 2 for p in o.data.polygons)
    return n


def build():
    t0 = time.time()
    common.reset_scene()
    rng = random.Random(SEED)
    L.reset_parts()
    ast = common.new_collection("AST_Shop")
    lgt = common.new_collection("LGT_Shop", ast)
    M = SB.materials(C)
    print("[shop] library materials:", common.LIB_MATERIALS.exists(),
          "placeholders:", sorted(m.name for m in bpy.data.materials if m.get("placeholder")))
    walls = SB.build_walls(C, M, rng)
    SB.build_main_roof(C, M, rng)
    SB.build_porch(C, M, rng)
    SB.build_floors(C, M, rng)
    SB.build_back_stoop(C, M, rng)
    SB.build_interior(C, M, rng)
    SP.build_neons(C, M, rng, walls, lgt)
    SP.build_lights(C, M, rng, lgt)
    SP.build_roof_sign(C, M, rng, lgt)
    SP.build_buoys(C, M, rng, walls, ast)
    SP.build_front_props(C, M, rng, walls, ast)
    SP.build_back_props(C, M, rng, walls, ast)
    SP.build_side_props(C, M, rng, walls, ast)
    SP.build_lot_lights(C, M, random.Random(SEED + 7), walls, lgt)
    SP.build_weathering(C, M, rng, walls)
    L.finalize({"main": ast})
    shop_tris = tri_count(ast)

    rs = common.new_collection("AST_ShopRoadSign")
    rsl = common.new_collection("LGT_ShopRoadSign", rs)
    RSM.build_roadsign(C, M, rng, rsl)
    L.finalize({"main": rs})
    rs_tris = tri_count(rs)
    for o in list(ast.all_objects) + list(rs.all_objects):
        if o.type == "MESH":
            if max(abs(s - 1.0) for s in o.scale) > 1e-4:
                raise AssertionError("scaled object %s %s" % (o.name, tuple(o.scale)))
            o.scale = (1.0, 1.0, 1.0)
    print("[shop] build %.1fs  objects shop=%d sign=%d  TRIS shop=%d roadsign=%d  lights shop=%d sign=%d" % (
        time.time() - t0, len(ast.all_objects), len(rs.all_objects), shop_tris, rs_tris, len(lgt.objects), len(rsl.objects)))
    return ast, rs, shop_tris, rs_tris


def show(coll, on):
    lc = bpy.context.view_layer.layer_collection.children.get(coll.name)
    if lc is not None:
        lc.exclude = not on


def previews(ast, rs):
    P = common.PREVIEWS
    fast = "--fast" in ARGS
    shots_day = [
        ("shop_front34", (7.6, 16.6, 1.8), (-0.6, 4.0, 2.4), 28),
        ("shop_front_elev", (0.0, 25.0, 2.3), (0.0, 4.5, 2.5), 35),
        ("shop_porch", (-2.75, 8.6, 2.1), (-3.5, 4.5, 1.85), 24),
        ("shop_back34", (-11.0, -15.5, 1.75), (0.0, -3.0, 2.0), 28),
        ("shop_aerial", (17.0, 22.0, 15.0), (0.0, 2.0, 2.0), 30),
    ]
    shots_dusk = [
        ("shop_dusk_front", (7.6, 16.6, 1.8), (-0.6, 4.0, 2.4), 28),
        ("shop_dusk_porch", (-2.75, 8.6, 2.1), (-3.5, 4.5, 1.85), 24),
        ("shop_dusk_lot", (9.0, -15.0, 1.7), (1.8, -4.5, 1.9), 28),
    ]
    views = None
    if "--views" in ARGS:
        views = set(ARGS[ARGS.index("--views") + 1].split(","))
    elif fast:
        views = {"shop_front34", "shop_dusk_porch"}
    if views is not None:
        shots_day = [s for s in shots_day if s[0] in views]
        shots_dusk = [s for s in shots_dusk if s[0] in views]
        fast = "shop_roadsign" not in views
    show(rs, False)
    show(ast, True)
    if shots_day:
        common.setup_preview("day", ground=True)
    for (name, loc, tgt, lens) in shots_day:
        common.add_camera("CAM_ShopPreview", loc, tgt, lens)
        common.render_preview(P / (name + ".png"), samples=48)
    if shots_dusk:
        common.setup_preview("dusk", ground=True)
    for (name, loc, tgt, lens) in shots_dusk:
        common.add_camera("CAM_ShopPreview", loc, tgt, lens)
        common.render_preview(P / (name + ".png"), samples=64)
    if not fast:
        show(ast, False)
        show(rs, True)
        common.setup_preview("day", ground=True)
        common.add_camera("CAM_ShopPreview", (5.5, 8.5, 1.7), (0.0, 0.0, 3.7), 35)
        common.render_preview(P / "shop_roadsign_day.png", samples=48)
        common.setup_preview("dusk", ground=True)
        common.render_preview(P / "shop_roadsign_dusk.png", samples=64)
    show(ast, True)
    show(rs, True)
    common.setup_preview("day", ground=True)


def main():
    ast, rs, st, rt = build()
    if "--norender" not in ARGS:
        previews(ast, rs)
    # keep the road sign (which shares the origin) out of the saved view layer; append still brings it in
    cam = bpy.data.objects.get("CAM_ShopPreview")
    if cam:
        bpy.data.objects.remove(cam)
    lc = bpy.context.view_layer.layer_collection.children.get("AST_ShopRoadSign")
    if lc:
        lc.exclude = True
    # atomic write: the scene assembler may be loading shop.blend at any moment
    final = common.ASSETS / "shop.blend"
    tmp = common.ASSETS / "shop_tmp_write.blend"
    common.save_blend(tmp)
    for leftover in (str(tmp) + "1", str(final) + "1"):
        if os.path.exists(leftover):
            os.remove(leftover)
    os.replace(str(tmp), str(final))
    print("[shop] renamed", tmp.name, "->", final.name)
    print("SHOP_OK tris shop=%d roadsign=%d" % (st, rt))


try:
    main()
except BaseException:
    import traceback
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
