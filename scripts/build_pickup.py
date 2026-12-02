"""Procedural late-70s/80s-style square-body pickup (original design, no brands) for the
bait-shop car park. Builds AST_Pickup (lights in LGT_Pickup) into assets/pickup.blend and
renders previews/pickup_*.png.

Run:
  "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_pickup.py"
Options after `--`:  views=front34,side,...   (subset of previews; 'none' skips rendering)
                     nosave                    (do not write the .blend)
                     samples=N

Truck space: +X front, +Y left (driver side), +Z up; origin = centre of the wheelbase on the
ground. Everything is parented to the Empty `Pickup_Root` (identity), so move/rotate the root.
Modules: pickup_geo (mesh helpers), pickup_mats, pickup_body, pickup_trim, pickup_chassis,
pickup_cargo.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common   # first: waits for a machine-wide Blender slot

import math
import time

import bpy
from mathutils import Vector

import pickup_geo as G

# --------------------------------------------------------------------------- parameters
SEED = 61
D = dict(
    SEED=SEED,
    # layout (metres)
    WB=3.35, XF=1.675, XR=-1.675,
    TYRE_R=0.394, TYRE_W=0.267, SQUASH=0.016, AXLE_Z=0.378,
    TRACK_HALF_F=0.835, TRACK_HALF_R=0.82, STEER_DEG=7.0,
    TYRE_SEG=120, TREAD_PITCHES=42, WHEEL_SEG=96, WHEEL_SLOTS=8,
    HALF_W=1.0,
    X_FRONT=2.40, X_BUMPER_F=2.53, X_BUMPER_R=-2.89,
    X_FENDER_R=1.128, X_CAB_FRONT=1.125, X_COWL_GAP=1.143, X_WS_BASE=1.052,
    X_CAB_BACK=-0.30, X_ROOF_F=0.565, X_ROOF_B=-0.245,
    X_BED_FRONT=-0.372, X_TAIL=-2.79,
    Z_HOOD_FRONT=1.165, HOOD_SLOPE=0.034, HOOD_CROWN=0.016,
    Z_BELT=1.27, Z_ROOF=1.80, ROOF_HALF_W=0.835, ROOF_CROWN=0.020,
    BED_Z0=0.56, BED_TOP=1.222, BED_IN=0.80, BED_FLOOR=0.80,
    ARCH_HB=0.47, ARCH_HT=0.385, ARCH_ZF=0.895, ARCH_ZR=0.905,
    # body side section: (z, offset from HALF_W); creases at 0.80 (moulding) and 1.065 (shoulder)
    SIDE=[(0.48, -0.045), (0.52, -0.022), (0.58, -0.006), (0.80, 0.0), (0.81, -0.003), (1.04, -0.001),
          (1.065, 0.0), (1.10, -0.014), (1.32, -0.024)],
    STAKE_X=[-0.47, -1.03, -2.33, -2.70],
    DENT=(-2.36, 0.86, 0.15, 0.10, 0.038),      # left rear quarter: x, z, rx, rz, depth
    CRACKED_TAIL=True,
    GRILLE_BARS=6,
    TAILGATE_TEXT="H E R O N",
    PLATE_TEXT="HRN 618",
    # colours (linear RGB)
    BODY_COLOR=(0.30, 0.55, 0.45),        # faded seafoam green
    ROOF_COLOR=(0.80, 0.79, 0.74),        # cream-white roof + side band
    BAND_COLOR=(0.80, 0.79, 0.74),
    BAND_Z=(0.80, 1.065),
    PRIMER_COLOR=(0.085, 0.085, 0.083),     # replacement right front fender
    WHEEL_COLOR=(0.78, 0.77, 0.72),       # white steel wagon wheels
    GRILLE_COLOR=(0.42, 0.43, 0.44),
    TOWHOOK_COLOR=(0.03, 0.03, 0.03),
    SEAT_COLOR=(0.34, 0.22, 0.12),
    DASH_COLOR=(0.05, 0.055, 0.06),
    TACKLE_COLOR=(0.10, 0.25, 0.12),
    ROD_COLOR=(0.03, 0.05, 0.08),
    COOLER_COLOR=(0.85, 0.85, 0.82),
    BUCKET_COLORS=((0.82, 0.82, 0.80), (0.85, 0.24, 0.035)),
    SPARE_Y=-0.35,
    WIPER_PIVOTS=[(0.52, 0.0), (-0.18, 0.0)],
    # lights
    HEADLIGHT_COLOR=(1.0, 0.78, 0.52), HEADLIGHT_LENS_STRENGTH=40.0, TAILLIGHT_LENS_STRENGTH=6.0,
    LOWBEAM_W=260.0, LOWBEAM_SPOT_DEG=58.0, LOWBEAM_BLEND=0.55, LOWBEAM_DOWN_DEG=2.5,
    TAIL_W=1.5, DOME_W=0.08,
)

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OPT = dict(a.split("=", 1) if "=" in a else (a, "1") for a in ARGS)
ALL_VIEWS = ["front34", "rear34", "side", "front_close", "bed_high", "dusk34"]
VIEWS = ALL_VIEWS if "views" not in OPT else ([] if OPT["views"] == "none" else OPT["views"].split(","))
SAMPLES = int(OPT.get("samples", 48))
BLEND = common.ASSETS / "pickup.blend"


def lights(coll_l, root):
    out = []

    def mk(name, kind, loc, direction, energy, color, **kw):
        ld = bpy.data.lights.new(name, kind)
        ld.energy = energy
        ld.color = color
        for k, v in kw.items():
            setattr(ld, k, v)
        ob = bpy.data.objects.new(name, ld)
        common.link_obj(ob, coll_l)
        ob.parent = root
        ob.location = loc
        ob.rotation_mode = "QUATERNION"
        ob.rotation_quaternion = Vector(direction).normalized().to_track_quat("-Z", "Y")
        out.append(ob)
        return ob

    dn = math.radians(D["LOWBEAM_DOWN_DEG"])
    for s, sfx in ((1, "L"), (-1, "R")):
        mk("Pickup_Lowbeam_" + sfx, "SPOT", (D["X_FRONT"] + 0.002, s * 0.6275, 1.036),
           (math.cos(dn), s * 0.03, -math.sin(dn)), D["LOWBEAM_W"], D["HEADLIGHT_COLOR"],
           spot_size=math.radians(D["LOWBEAM_SPOT_DEG"]), spot_blend=D["LOWBEAM_BLEND"], shadow_soft_size=0.05)
        mk("Pickup_Taillight_" + sfx, "AREA", (D["X_TAIL"] - 0.03, s * 0.903, 1.0), (-1, 0, 0),
           D["TAIL_W"], (1.0, 0.05, 0.03), shape="RECTANGLE", size=0.11, size_y=0.26)
    mk("Pickup_Dome", "AREA", (-0.04, 0.0, 1.775), (0, 0, -1), D["DOME_W"], (1.0, 0.78, 0.55),
       shape="RECTANGLE", size=0.12, size_y=0.06)
    return out


def set_lights_on(v, light_objs):
    for m in bpy.data.materials:
        if m.name.startswith("M_Emis_") and m.node_tree and "LIGHTS_ON" in m.node_tree.nodes:
            m.node_tree.nodes["LIGHTS_ON"].outputs[0].default_value = v
    for o in light_objs:
        o.hide_render = v < 0.5


def aim_sun(bearing):
    sun = bpy.data.objects.get("PRV_Sun")
    elev = common.PRESETS["day"]["elev"]
    d = common.sun_dir(bearing, elev)
    sun.rotation_mode = "QUATERNION"
    sun.rotation_quaternion = d.to_track_quat("Z", "Y")
    sun.location = d * 50.0
    sky = bpy.data.worlds["PRV_World"].node_tree.nodes.get("PRV_Sky")
    if sky:
        sky.sun_rotation = math.radians(bearing)


def gravel_ground():
    gm = bpy.data.materials.get("M_PRV_Ground")
    if gm is None:
        return
    b = next(n for n in gm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    nt = gm.node_tree
    if "PRV_GravelNoise" not in nt.nodes:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        nz = nt.nodes.new("ShaderNodeTexNoise"); nz.name = "PRV_GravelNoise"
        nz.inputs["Scale"].default_value = 40.0
        nz.inputs["Detail"].default_value = 6.0
        nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
        mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"
        ins = {s.identifier: s for s in mx.inputs}
        nt.links.new(nz.outputs["Fac"], ins["Factor_Float"])
        ins["A_Color"].default_value = (0.30, 0.28, 0.24, 1)
        ins["B_Color"].default_value = (0.52, 0.50, 0.45, 1)
        nt.links.new({s.identifier: s for s in mx.outputs}["Result_Color"], b.inputs["Base Color"])
        bm_ = nt.nodes.new("ShaderNodeBump")
        bm_.inputs["Strength"].default_value = 0.6
        nt.links.new(nz.outputs["Fac"], bm_.inputs["Height"])
        nt.links.new(bm_.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = 0.95


CAMS = {
    #  name: (loc, target, lens, sun bearing, preset)
    "front34": ((6.0, 3.9, 1.6), (0.25, 0.0, 0.85), 35, 60.0, "day"),
    "rear34": ((-6.3, -3.4, 1.6), (-0.35, 0.0, 0.85), 35, 240.0, "day"),
    "side": ((0.0, -15.0, 0.9), (0.0, 0.0, 0.9), 50, 200.0, "day"),
    "front_close": ((4.95, 1.55, 1.25), (2.35, 0.15, 0.85), 35, 75.0, "day"),
    "bed_high": ((-4.9, 2.4, 3.5), (-1.6, 0.0, 0.9), 35, 300.0, "day"),
    "dusk34": ((6.0, 3.9, 1.6), (0.25, 0.0, 0.85), 35, None, "dusk"),
}


def render_views(light_objs):
    times = {}
    for v in VIEWS:
        loc, tgt, lens, bearing, preset = CAMS[v]
        common.setup_preview(preset, ground=True)
        gravel_ground()
        if bearing is not None:
            aim_sun(bearing)
        cam = common.add_camera("CAM_Pickup_" + v, loc, tgt, lens)
        if v == "side":
            cam.data.type = "ORTHO"
            cam.data.ortho_scale = 6.4
        set_lights_on(1.0 if preset == "dusk" else 0.0, light_objs)
        times[v] = common.render_preview(common.PREVIEWS / ("pickup_%s.png" % v), samples=SAMPLES)
    set_lights_on(1.0, light_objs)
    return times


def main():
    t0 = time.time()
    common.reset_scene()
    ast = common.new_collection("AST_Pickup")
    lgt = common.new_collection("LGT_Pickup", ast)
    root = bpy.data.objects.new("Pickup_Root", None)
    root.empty_display_type = "ARROWS"
    root.empty_display_size = 1.0
    common.link_obj(root, ast)
    G.STATE["coll"], G.STATE["root"] = ast, root

    import pickup_mats, pickup_body, pickup_trim, pickup_chassis, pickup_cargo
    M = pickup_mats.build_all(D)
    pickup_body.build(D, M)
    print("[pickup] body done %.1fs" % (time.time() - t0), flush=True)
    pickup_trim.build(D, M)
    print("[pickup] trim done %.1fs" % (time.time() - t0), flush=True)
    pickup_chassis.build(D, M)
    print("[pickup] chassis done %.1fs" % (time.time() - t0), flush=True)
    pickup_cargo.build(D, M)
    print("[pickup] cargo done %.1fs" % (time.time() - t0), flush=True)
    light_objs = lights(lgt, root)

    # sanity: scale 1 everywhere, stats
    tris, objs = 0, 0
    per = []
    for o in ast.all_objects:
        assert tuple(o.scale) == (1.0, 1.0, 1.0), o.name
        if o.type == "MESH":
            n = G.tri_count(o)
            tris += n
            objs += 1
            per.append((n, o.name))
    per.sort(reverse=True)
    bpy.context.view_layer.update()
    mn = Vector((1e9, 1e9, 1e9)); mx = Vector((-1e9, -1e9, -1e9))
    for o in ast.all_objects:
        if o.type != "MESH" or o.name.startswith("Pickup_Bed_Rod") or o.name == "Pickup_Antenna":
            continue
        for c in o.bound_box:
            w = o.matrix_world @ Vector(c)
            mn = Vector(map(min, mn, w)); mx = Vector(map(max, mx, w))
    print("PICKUP_STATS objects=%d tris=%d" % (objs, tris))
    print("PICKUP_BBOX min=(%.3f, %.3f, %.3f) max=(%.3f, %.3f, %.3f)" % (*mn, *mx))
    print("PICKUP_TOP_TRIS", per[:12])
    print("PICKUP_LIGHTS", [o.name for o in light_objs])
    print("PICKUP_MATERIALS", sorted({s.material.name for o in ast.all_objects if o.type == "MESH"
                                      for s in o.material_slots if s.material}))

    times = render_views(light_objs) if VIEWS else {}
    print("PICKUP_RENDER_TIMES", {k: round(v, 1) for k, v in times.items()})
    if "nosave" not in OPT:
        common.save_blend(BLEND)
    print("PICKUP_OK %.1fs" % (time.time() - t0))


try:
    main()
except BaseException:
    import traceback
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
sys.stdout.flush()
