"""Little Heron Key - "construction" animation for the build-up film (session only, never saved).

At film frame f0 only the terrain and the flat water exist; by f1 every piece of geometry has grown
out of the ground, group by group and far-to-near, and from f1 on the scene is exactly the normal
scene again (all transforms, visibility, modifier stacks and mesh data restored).

    import film_assemble
    film_shots.setup_shot(scene, "S01")                 # first (it calls scene.frame_set)
    info = film_assemble.install(scene, "S01", f0, f1, seed=0)
    scene.frame_set(n); bpy.ops.render.render(...)      # any order, one frame at a time

    film_assemble.uninstall(scene)                      # back to the untouched scene, handler removed
    film_assemble.timeline("S01", f0, f1)               # [{group, label, first, last, ...}] (pure Python)
    film_assemble.self_check(scene, "S01", f0, f1)      # verifies f0 / f1 / f1+5 (no rendering)

Call install() again after every bpy.ops.wm.open_mainfile (render_film reopens the scene per shot and
every 48 frames): the frame handler is NOT persistent, it is dropped with the old file on purpose.
The windows come from scripts/film_buildup_plan.py (schedule()[i]['f0'], ['f1']).

How it works
- State is a pure function of the integer film frame F = floor(frame + subframe + 0.5), clamped to
  [f0, f1], evaluated in a frame_change_pre handler. Within one frame (Cycles motion-blur sub-frames
  f-0.25 .. f+0.25) F does not change, so nothing is written and the popping items do not smear; the
  camera keeps its own motion blur. Object motion blur settings are left untouched.
- Every item gets a start frame t0 (seeded, deterministic). u = (F - t0) / D:
    u <= 0  hidden (hide_render), 0 < u < 1 growing, u >= 1 exactly the original.
  grow  (D = 4; vegetation D = 7): scale about the item's base, Z 0 -> 1.08 -> 1.0 (fast ease-out
        rise, small settle). X/Y 0.6 -> 1.0 only for compact items (horizontal size <= SMALL_XY);
        anything larger (merged multi-part meshes such as all dock piles) grows in height only, so
        no part ever moves horizontally. The base is max(bottom, water line z = 0): things standing
        in water grow from the water surface, not from the hidden seabed. Instances / placed
        hierarchies scale about their placement origin; meshes modelled at the world origin about
        their own bounding-box bottom centre.
  cut   (long flat items of the highway / viaduct / utility lines: asphalt, guardrails, decks, wires;
        D = 4..8 by length): never scaled. A session-only geometry-nodes modifier at the END of the
        item's stack deletes every point beyond a plane moving along the item's long axis, from the
        end farthest from the camera toward the camera ("FILM_ASM_Cut.<item>", one tiny tree per item).
        It exists only while that item is being revealed.
  Start frames are whole frames; ordering rules on top of far-to-near: nothing starts before what
  carries it is complete (bridge/dock phases per footprint, road parts on the bridge after the deck,
  pile caps after the piles, gutters/downspouts/fascia after the walls they hang on, wires after
  all their poles).
  Only delta_scale / delta_location are animated (multiplying the original scale, never writing
  location / rotation / scale), so the original per-instance scale and tilt survive exactly.
- Geometry-nodes scatter (all palms, mangroves, grass, dunes, carpet, beach dressing: one point mesh
  per source, instanced by the assembler's GN_Inst_* tree) is revealed per point by a session-only
  geometry-nodes modifier inserted in front of 'Scatter' plus a per-point float attribute
  'film_asm_t0' on the point mesh: points with F <= t0 are deleted, growing points get their sx/sy/sz
  multiplied (same curve as above, about the placement point). The modifier and the attribute exist
  only while that object is growing; outside that the object is byte-for-byte the original.
- Order and timing: timeline() splits [f0, f1] into the nine groups of GROUPS (overlapping by OVERLAP,
  WEIGHTS scaled per shot by how much of each group the camera really sees during construction, from
  the precomputed PRESENCE table; a group with nothing in view gets no time). Inside a group the items
  in view start far-to-near from the camera position at the middle of the construction window (plus
  structural phases: piers before spans before decks, piles before framing before planks, buildings
  bottom-up part by part, grass before shrubs before hammock trees), with a little seeded jitter.
  Items outside the camera's view during f0..f1 (frustum test, margin FRUSTUM_MARGIN) simply pop at
  their group's start: they are complete before they could come into view later in the shot.

CLI:
    python3 scripts/film_assemble.py --timeline S01 [F0 F1]     timeline JSON (default window from the plan)
    blender -b --factory-startup --python scripts/film_assemble.py -- --check S01,S05,S10 [--seed 0]
    blender -b --factory-startup --python scripts/film_assemble.py -- --presence      (refresh PRESENCE)
    blender -b --factory-startup --python scripts/film_assemble.py -- --groups        (group mapping table)
"""
import json
import math
import os
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------- groups and timing (pure Python)
GROUPS = [  # key, label (for the on-screen caption)
    ("roads", "Roads and highway"),
    ("bridge", "Bridge and viaduct"),
    ("docks", "Pier, docks and seawalls"),
    ("buildings", "Buildings"),
    ("large_props", "Boats, vehicles, poles, lights, signs"),
    ("small_props", "Props and dressing"),
    ("low_veg", "Grass, shrubs and hammock"),
    ("mangroves", "Mangroves"),
    ("palms", "Palms"),
]
GROUP_KEYS = [g[0] for g in GROUPS]
WEIGHTS = dict(roads=0.09, bridge=0.12, docks=0.11, buildings=0.20, large_props=0.10, small_props=0.09,
               low_veg=0.13, mangroves=0.10, palms=0.10)
OVERLAP = 0.45          # each group's start window runs 45 % into the next group's slot
GROW_D = 4.0            # frames for one item to grow
TERRAIN_D = 6           # frames for the land to rise from flat (f0 .. f0 + 6)
TERRAIN_H0 = 0.04       # terrain height scale at f0 (about z = 0; land just above, seabed just below the water)
LEAD = 5                # first group starts at f0 + LEAD (terrain at ~93 % height, smoothstep)
TERRAIN_TOP = "WORLD_Terrain"
ROLL_D = (4.0, 6.0)     # cut-reveal duration range (by length, whole frames)
GROW_D_VEG = 7.0        # frames for vegetation (and big / near scatter plants) to grow
SMALL_XY = 3.0          # items wider than this (m, world) grow in height only (X/Y fixed at 1)
CUT_TOPS = ("WORLD_Highway", "WORLD_Viaduct", "UTIL")   # only these long items are revealed by a cut
HANGERS = ("Gutter", "Downspout", "Fascia")             # building parts that hang on walls
D_ATTR = "film_asm_d"   # per-point grow duration of the scatter reveal
CUT_NAME = "FILM_ASM_Cut"
JITTER = 0.035          # +- fraction of the group window
SIG_FULL = 0.02         # unoccluded screen area (fraction of the frame) that earns a group its full weight
SIG_MIN = 0.3           # smallest weight factor of a group that is visible at all
FRUSTUM_MARGIN = 0.12   # fraction of the half frame added around the view for the "seen" test
T0_ATTR = "film_asm_t0"
MOD_NAME = "FILM_ASM_Reveal"
TREE_NAME = "FILM_ASM_Reveal2"

# {shot: {group: [items in view during f0..f1, unoccluded screen area]}} from `--presence` (presence())
# on scene/keys_scene.blend with the film_buildup_plan windows (2026-12-02). Only used to weight the
# group windows (deterministic, pure Python); a shot or group missing here gets its default weight.
PRESENCE = {
    'S01': {"roads": [8, 0.0], "bridge": [92, 0.0525], "docks": [127, 0.1924], "buildings": [66, 0.1374], "large_props": [120, 0.9253], "small_props": [759, 0.1422], "low_veg": [8222, 0.3956], "mangroves": [27, 0.7752], "palms": [59, 0.557]},
    'S02': {"roads": [7, 0.0], "bridge": [84, 0.4333], "docks": [0, 0.0], "buildings": [33, 0.0], "large_props": [50, 1.7659], "small_props": [302, 0.1708], "low_veg": [23980, 0.0032], "mangroves": [4078, 0.0101], "palms": [44, 0.0037]},
    'S03': {"roads": [8, 0.3765], "bridge": [108, 0.0113], "docks": [111, 0.0], "buildings": [240, 0.0909], "large_props": [153, 0.7475], "small_props": [934, 0.0017], "low_veg": [39943, 26.2505], "mangroves": [802, 0.1749], "palms": [90, 0.9002]},
    'S04': {"roads": [8, 0.0], "bridge": [91, 0.3154], "docks": [0, 0.0], "buildings": [33, 0.0], "large_props": [51, 0.5203], "small_props": [392, 1.0684], "low_veg": [24071, 0.7174], "mangroves": [3067, 0.0], "palms": [48, 1.0371]},
    'S05': {"roads": [8, 0.579], "bridge": [108, 0.188], "docks": [127, 0.1098], "buildings": [159, 0.0985], "large_props": [161, 1.7762], "small_props": [938, 0.0555], "low_veg": [32893, 0.4245], "mangroves": [1326, 1.6945], "palms": [79, 0.1291]},
    'S06': {"roads": [7, 0.0], "bridge": [0, 0.0], "docks": [18, 1.9166], "buildings": [0, 0.0], "large_props": [23, 0.6986], "small_props": [40, 0.6177], "low_veg": [14938, 0.0], "mangroves": [635, 2.2612], "palms": [29, 0.0]},
    'S07': {"roads": [2, 0.0], "bridge": [0, 0.0], "docks": [0, 0.0], "buildings": [79, 0.3623], "large_props": [21, 1.784], "small_props": [52, 0.0302], "low_veg": [14441, 1.9057], "mangroves": [779, 0.6077], "palms": [30, 0.3895]},
    'S08': {"roads": [8, 0.25], "bridge": [108, 0.1351], "docks": [127, 1.1301], "buildings": [99, 0.2729], "large_props": [135, 1.601], "small_props": [766, 0.3046], "low_veg": [27999, 0.0526], "mangroves": [746, 1.0598], "palms": [71, 0.4052]},
    'S09': {"roads": [8, 0.0], "bridge": [43, 0.0101], "docks": [47, 1.9225], "buildings": [55, 0.8677], "large_props": [80, 0.6272], "small_props": [364, 0.6808], "low_veg": [4184, 0.2108], "mangroves": [0, 0.0], "palms": [23, 0.9252]},
    'S10': {"roads": [7, 0.0625], "bridge": [0, 0.0], "docks": [39, 2.5181], "buildings": [135, 1.887], "large_props": [82, 1.4514], "small_props": [455, 1.247], "low_veg": [7794, 0.4865], "mangroves": [96, 0.2838], "palms": [32, 1.4598]},
    'S11': {"roads": [7, 0.4831], "bridge": [13, 0.2202], "docks": [127, 1.4539], "buildings": [207, 0.1765], "large_props": [123, 0.8672], "small_props": [630, 0.419], "low_veg": [25389, 1.0137], "mangroves": [612, 0.7607], "palms": [59, 0.5609]},
}


def _weights(shot_name, presence=None):
    """Group weights for one shot: default WEIGHTS scaled by how much of the group the camera actually
    sees during construction (PRESENCE significance, see presence()): factor sqrt(sig / SIG_FULL)
    clamped to [SIG_MIN, 1]; nothing visible -> 0 (the group gets no time, its items pop)."""
    pres = (presence if presence is not None else PRESENCE).get(shot_name)
    w = {}
    for k in GROUP_KEYS:
        if pres is None or k not in pres:
            w[k] = WEIGHTS[k]
            continue
        n, sig = pres[k]
        if n <= 0 or sig <= 0.0:
            w[k] = 0.0
        else:
            w[k] = WEIGHTS[k] * min(1.0, max(SIG_MIN, math.sqrt(sig / SIG_FULL)))
    if sum(w.values()) <= 0:
        w = dict(WEIGHTS)
    return w


def timeline(shot_name, f0, f1, presence=None):
    """Frame window of every group for one shot (pure Python, deterministic).
    Returns a list in build order of dicts: group, label, start, start_end (float start-frame window of
    the group's items), first (first frame on which something of the group is growing), last (frame by
    which the whole group is in place), weight. Groups with no time have first > last (nothing to show).
    The first entry is the land rising from flat (group 'terrain', f0 + 1 .. f0 + TERRAIN_D)."""
    f0, f1 = int(f0), int(f1)
    w = _weights(shot_name, presence)
    tot = sum(w.values())
    wn = {k: w[k] / tot for k in GROUP_KEYS}
    g0 = f0 + LEAD                                          # groups wait for the land to rise
    span = max(1.0, (f1 - g0) - GROW_D)                     # start frames live in [f0 + LEAD, f1 - D]
    last_key = [k for k in GROUP_KEYS if wn[k] > 0][-1]
    kk = 1.0 / (1.0 + wn[last_key] * OVERLAP)
    out = [dict(group="terrain", label="Land", start=float(f0), start_end=float(f0),
                first=f0 + 1, last=f0 + TERRAIN_D, weight=0.0)]
    cum = 0.0
    for k, label in GROUPS:
        s = g0 + span * kk * cum
        e = min(f1 - GROW_D, s + span * kk * wn[k] * (1.0 + OVERLAP)) if wn[k] > 0 else s
        cum += wn[k]
        out.append(dict(group=k, label=label, start=round(s, 3), start_end=round(e, 3),
                        first=int(math.floor(s)) + 1 if wn[k] > 0 else int(math.floor(s)) + 1,
                        last=int(math.ceil(e + GROW_D)) if wn[k] > 0 else int(math.floor(s)),
                        weight=round(wn[k], 4)))
    return out


def plan_windows():
    """{shot: (f0, f1)} from scripts/film_buildup_plan.py (pure Python)."""
    sys.path.insert(0, SCRIPTS)
    import film_buildup_plan as P
    return {s["name"]: (s["f0"], s["f1"]) for s in P.schedule()}


def _smooth(t):
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return t * t * (3.0 - 2.0 * t)


def grow_curve(u, xy0=0.6):
    """(xy, z) scale factors at progress u in (0, 1): z 0 -> 1.08 (u 0.62, ease-out, so the first
    visible frame is never a flat disc) -> 1.0, xy xy0 -> 1.0 (smoothstep over u 0..0.85)."""
    a = 0.0 if u < 0.0 else (1.0 if u > 0.62 else u / 0.62)
    z = 1.08 * (1.0 - (1.0 - a) ** 2) - 0.08 * _smooth((u - 0.62) / 0.38)
    xy = xy0 + (1.0 - xy0) * _smooth(u / 0.85)
    return xy, z


def roll_curve(u):
    u = 0.0 if u < 0.0 else (1.0 if u > 1.0 else u)
    return 1.0 - (1.0 - u) ** 2.2


# ---------------------------------------------------------------------------- classification (names from the assembler)
ALWAYS = ("WORLD_Terrain", "WORLD_Water", "CAMERAS", "SKY", "SRC_Library")   # never touched
BUILDING_SMALL = ("Buoy", "Bucket", "Festoon", "Bench", "Rockers", "Chair", "LifeRing", "Chalk", "CarvedFish",
                  "Pots", "Plants", "Nets_", "Hose", "Propane", "Kayak", "CrabTraps", "TrapBallast", "_Can_",
                  "Laundry", "WashLine", "Sawhorses", "Dish", "Lumber", "Drum", "OldOutboard", "Stool", "Bottle",
                  "Lantern", "RopeLight", "Decor", "Cooler_Light", "Shower", "Shed_A_Cooler", "StiltHouse_A_Cooler",
                  "StiltHouse_B_Cooler", "StiltHouse_C_Cooler", "Cottage_A_Cooler", "Fans", "FanBlades",
                  "CeilingFan", "Interior_Rods", "Merch")
BUILDING_LARGE = ("Neon", "RoofSign", "WallLetters", "Gooseneck", "IceFreezer", "LiveBait", "Sign_", "LotLamp",
                  "LotGoose", "Tank", "_AC", "Meter", "Disconnect", "Copper")
BUILDING_DECAL = ("Streak", "Rust", "Dirt", "Peel", "Stain", "Letters", "Text", "Cracks", "Weep")
DOCK_LARGE = ("Dock_FuelPump", "Dock_Sign_", "Dock_FishStation")
DOCK_STRUCT = ("Seawall_", "Riprap", "Dock_Deck", "Dock_Steps", "Dock_Pile", "Dock_Framing", "Dock_Hardware",
               "Dock_Ladder")
VIADUCT_LARGE = ("Viaduct_Lamp", "Viaduct_SignArch", "Viaduct_Barricade")
VIADUCT_SMALL = ("Viaduct_Bench", "Viaduct_FishTable", "Viaduct_Barrel", "Viaduct_RodHolders")
HUB_LARGE = ("AST_BoatTrailer", "AST_ParkingLight", "AST_StreetLight", "AST_Prop_CarCovered", "AST_KayakRack")
UTIL_SMALL = ("AST_Delineator",)
SCATTER_DRESSING = ("Wrack", "Driftwood", "Frond", "Coconut", "Shell", "Rock", "Conch")
LOWVEG_PHASE = (("HammockTree", 2), ("Scrub", 1), ("Shrub", 1), ("SeaGrape", 1), ("Buttonwood", 1),
                ("Bougainvillea", 1))
BRIDGE_PHASE = ((("Pier", "Abutment", "Riprap", "Fender", "Rubble", "Stump"), 0),
                (("Girder", "Bearings", "Span", "Beams", "Stair"), 1),
                (("Deck", "Kerb", "Expansion", "Scuppers"), 2))
DOCK_PHASE = ((("Dock_Piles", "Seawall_Panels", "Riprap.", "Seawall_FenderPiles"), 0),
              (("Dock_PileCaps", "Dock_PileWhipping", "Dock_Framing", "Seawall_Cap", "Seawall_Ladder",
                "Dock_Ladder", "Dock_Steps"), 1),
              (("Dock_Deck",), 2))


def _has(name, keys):
    return any(k in name for k in keys)


def _phase(name, table, default):
    for keys, ph in table:
        if any(k in name for k in keys):
            return ph
    return default


def classify_part(name):
    """Group of one building part (child mesh of a placed shop / house / shed / cottage / tiki)."""
    if _has(name, BUILDING_SMALL):
        return "small_props"
    if _has(name, BUILDING_LARGE) and not _has(name, ("Streak",)):
        return "large_props"
    return "buildings"


# ---------------------------------------------------------------------------- bpy side
_S = None          # installed state (module global, one shot at a time)


def _top_collection_of(ob, tops):
    for c in ob.users_collection:
        if c.name in tops:
            return tops[c.name]
    return None


def _collect_tops(scene):
    """{collection name: top-level collection name} for every collection under the scene."""
    tops = {}

    def walk(c, top):
        tops[c.name] = top
        for k in c.children:
            walk(k, top)
    for c in scene.collection.children:
        walk(c, c.name)
    return tops


def _descendants(ob):
    out = [ob]
    for ch in ob.children:
        out += _descendants(ch)
    return out


def _render_collections(view_layer):
    """Objects in collections that are rendered (not excluded, collection not hide_render)."""
    obs = set()

    def walk(lc):
        if lc.exclude or lc.collection.hide_render:
            return
        for o in lc.collection.objects:
            obs.add(o.name)
        for k in lc.children:
            walk(k)
    walk(view_layer.layer_collection)
    return obs


GEOM_TYPES = {"MESH", "CURVE", "CURVES", "POINTCLOUD", "VOLUME", "FONT", "SURFACE", "META", "GREASEPENCIL"}


def _is_gn_scatter(ob):
    if ob.type != "MESH":
        return False
    for m in ob.modifiers:
        if m.type == "NODES" and m.node_group is not None and m.node_group.name.startswith("GN_Inst_"):
            return True
    return False


def _gn_source(ob):
    for m in ob.modifiers:
        if m.type == "NODES" and m.node_group is not None and m.node_group.name.startswith("GN_Inst_"):
            return m.node_group.name[len("GN_Inst_"):]
    return ""


def _coll_corners(coll, cache):
    """8 * n local corners (relative to the collection instance offset) of a collection's geometry."""
    from mathutils import Vector
    if coll.name in cache:
        return cache[coll.name]
    pts = []
    off = Vector(coll.instance_offset)
    for o in coll.all_objects:
        if o.type in GEOM_TYPES:
            for c in o.bound_box:
                pts.append(o.matrix_world @ Vector(c) - off)
        elif o.type == "EMPTY" and o.instance_type == "COLLECTION" and o.instance_collection:
            for p in _coll_corners(o.instance_collection, cache):
                pts.append(o.matrix_world @ p - off)
    cache[coll.name] = pts
    return pts


def _world_corners(objs, cache):
    from mathutils import Vector
    pts = []
    for o in objs:
        if o.type in GEOM_TYPES:
            pts += [o.matrix_world @ Vector(c) for c in o.bound_box]
        elif o.type == "EMPTY" and o.instance_type == "COLLECTION" and o.instance_collection:
            pts += [o.matrix_world @ p for p in _coll_corners(o.instance_collection, cache)]
    return pts


def scan(scene):
    """Classify the scene into items. Returns (items, gn, unclassified):
    items: object items dict(group, phase, objs, root, mode, name, bkey, ...); gn: GN scatter objects
    dict(ob, group, phase list per point ...). Pure inspection, changes nothing."""
    import numpy as np
    from mathutils import Vector
    tops = _collect_tops(scene)
    cache = {}
    items, gn, uncl = [], [], []
    seen = set()
    for ob in scene.objects:
        if ob.name in seen:
            continue
        top = _top_collection_of(ob, tops)
        if top is None or top in ALWAYS or ob.type in ("LIGHT", "CAMERA"):
            continue
        if ob.parent is not None:
            continue                          # handled through its root
        name = ob.name
        # ---------------- GN scatter
        if _is_gn_scatter(ob):
            src = _gn_source(ob)
            if top == "VEG_Palms":
                g, ph = "palms", 0
            elif top in ("VEG_Mangrove", "VEG_Islets"):
                g, ph = "mangroves", 0
            elif top == "PROPS_Beach" or _has(src, SCATTER_DRESSING):
                g, ph = "small_props", 0
            elif top in ("VEG_Scatter", "VEG_Carpet", "VEG_Houses", "VEG_Viaduct"):
                g, ph = "low_veg", _phase(src, [((k,), p) for k, p in LOWVEG_PHASE], 0)
            else:
                g, ph = "small_props", 0
                uncl.append(name)
            gn.append(dict(ob=ob, name=name, group=g, phase=ph, src=src))
            seen.add(name)
            continue
        desc = [o for o in _descendants(ob)]
        for o in desc:
            seen.add(o.name)
        # ---------------- placed hierarchies with per-part building
        building = None
        if ob.type == "EMPTY" and ob.children and (top in ("WORLD_Shop", "WORLD_Houses") or name == "PLC_TikiHut"):
            building = name
        if building:
            for o in desc:
                if o.type not in GEOM_TYPES:
                    continue
                g = classify_part(o.name)
                items.append(dict(group=g, phase=0, objs=[o], root=o, mode="grow", name=o.name, bkey=building,
                                  pivot="bbox", decal=_has(o.name, BUILDING_DECAL), top=top))
            continue
        hide_objs = [o for o in desc if o.type not in ("LIGHT", "CAMERA")]
        if not any(o.type in GEOM_TYPES or (o.type == "EMPTY" and o.instance_collection) for o in hide_objs):
            continue                          # marker empties etc.: nothing renders
        inst = ob.instance_collection.name if (ob.type == "EMPTY" and ob.instance_type == "COLLECTION"
                                               and ob.instance_collection) else ""
        g, ph, pivot, mode = None, 0, "origin", "grow"
        if top == "WORLD_Highway":
            pivot, mode = "bbox", "auto"
            if name.startswith("Road_") and name != "Road_Deck_Surface":
                g, ph = "roads", (0 if name.startswith("Road_Asphalt") else 1)
            else:
                g, ph = "bridge", _phase(name, BRIDGE_PHASE, 3)
        elif top == "WORLD_Viaduct":
            pivot, mode = "bbox", "auto"
            if _has(name, VIADUCT_LARGE):
                g = "large_props"
            elif _has(name, VIADUCT_SMALL):
                g = "small_props"
            else:
                g, ph = "bridge", _phase(name, BRIDGE_PHASE, 3)
        elif top == "WORLD_Dock":
            pivot, mode = "bbox", "auto"
            if _has(name, DOCK_LARGE):
                g = "large_props"
            elif _has(name, DOCK_STRUCT):
                g, ph = "docks", _phase(name, DOCK_PHASE, 3)
            else:
                g = "small_props"
        elif top in ("MARINE", "PROPS_Vehicles"):
            g = "small_props" if "MooringBall" in name else "large_props"
        elif top == "UTIL":
            if ob.type == "CURVE":
                g, ph, pivot, mode = "large_props", 1, "bbox", "auto"     # wires roll out after the poles
            elif _has(inst, UTIL_SMALL):
                g = "small_props"
            else:
                g = "large_props"
        elif top == "PROPS_Hub":
            g = "large_props" if _has(inst, HUB_LARGE) else "small_props"
        elif top == "PROPS_Beach":
            g = "small_props"
        elif top in ("VEG_Houses", "VEG_Viaduct"):
            g, ph = "low_veg", _phase(inst, [((k,), p) for k, p in LOWVEG_PHASE], 0)
        elif top == "VEG_Islets":
            g = "mangroves"
        elif top == "VEG_Palms":
            g = "palms"
        if g is None:
            g = "small_props"
            uncl.append(name)
        if mode == "auto" and top not in CUT_TOPS:
            mode = "grow"                     # docks etc.: merged multi-part meshes never cut / roll
        items.append(dict(group=g, phase=ph, objs=hide_objs, root=ob, mode=mode, name=name, bkey=None,
                          pivot=pivot, decal=False, top=top, wire=(top == "UTIL" and ob.type == "CURVE")))
    # geometry: world corners per item
    for it in items:
        pts = _world_corners([o for o in it["objs"] if o.type in GEOM_TYPES or o.type == "EMPTY"], cache)
        if not pts:
            pts = [it["root"].matrix_world.translation.copy()]
        P = np.array([tuple(p) for p in pts])
        it["bmin"], it["bmax"] = P.min(0), P.max(0)
        it["center"] = (it["bmin"] + it["bmax"]) / 2.0
        it["radius"] = float(np.linalg.norm(it["bmax"] - it["bmin"]) / 2.0)
    for G in gn:
        ob = G["ob"]
        me = ob.data
        n = len(me.vertices)
        co = np.zeros(n * 3, dtype=np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(n, 3).astype(np.float64)
        M = np.array(ob.matrix_world)
        P = co @ M[:3, :3].T + M[:3, 3]
        def attr(nm, default=1.0):
            a = me.attributes.get(nm)
            if a is None:
                return np.full(n, default)
            v = np.zeros(n, dtype=np.float32)
            a.data.foreach_get("value", v)
            return v.astype(np.float64)
        s = attr("sc") * np.maximum(np.maximum(attr("sx"), attr("sy")), attr("sz"))
        mod = next(m for m in ob.modifiers if m.type == "NODES" and m.node_group
                   and m.node_group.name.startswith("GN_Inst_"))
        coll = None
        for nd in mod.node_group.nodes:
            if nd.type == "COLLECTION_INFO":
                coll = nd.inputs["Collection"].default_value
        r = 1.0
        if coll is not None:
            cp = _coll_corners(coll, cache)
            if cp:
                r = max(Vector(p).length for p in cp)
        G["P"] = P
        G["radius"] = s * r
        G["n"] = n
    return items, gn, uncl


# ---------------------------------------------------------------------------- cameras and visibility
def _cameras(shot_name, f_lo=None, f_hi=None, step=2):
    """[(pos, rotation 3x3 camera->world)] for the shot's frames f_lo..f_hi (default: the whole shot),
    every `step` frames, plus the camera position at the middle of that range and the lens."""
    import numpy as np
    import film_shots as F
    s = F.BY_NAME[shot_name]
    lo = s["first"] if f_lo is None else max(s["first"], int(f_lo))
    hi = s["last"] if f_hi is None else min(s["last"], int(f_hi))
    fr = [r for r in F.camera_frames(s) if lo <= r[0] <= hi]
    cams = []
    for i, (f, p, a) in enumerate(fr):
        if i % step and i != len(fr) - 1:
            continue
        q = (a - p).to_track_quat("-Z", "Y")
        cams.append((np.array(tuple(p)), np.array(q.to_matrix())))
    mid = fr[len(fr) // 2][1]
    return cams, np.array(tuple(mid)), float(s["lens"])


def _visible(P, R, cams, lens, sensor=36.0, aspect=16.0 / 9.0, margin=FRUSTUM_MARGIN):
    """bool[N]: point P (N,3) with radius R (N,) is inside any camera's view (with margin)."""
    import numpy as np
    hx = 0.5 * sensor / lens * (1.0 + margin)
    hy = 0.5 * sensor / lens / aspect * (1.0 + margin)
    kx, ky = math.sqrt(1 + hx * hx), math.sqrt(1 + hy * hy)
    vis = np.zeros(len(P), dtype=bool)
    for c, M in cams:
        d = (P - c) @ M                       # camera space (x right, y up, -z forward)
        depth = -d[:, 2]
        ok = (depth > 0.05 - R) & (np.abs(d[:, 0]) <= hx * depth + R * kx) & (np.abs(d[:, 1]) <= hy * depth + R * ky)
        vis |= ok
    return vis


DEBUG_CONTRIB = []


def presence(scene, shot_name, f0, f1, scanned=None, max_gn_samples=60):
    """Per group [visible, significance] for the construction window f0..f1 of one shot.
    visible: items in the frustum (GN points one by one). significance: the screen area (fraction of the
    frame, from the camera at mid-window, capped at 0.25 per item) of the visible items, each weighted by
    the fraction of its sample points (mesh vertices, or bbox points for instances) that are not hidden
    behind other geometry (ray-cast from the camera at mid-window). GN groups are sampled and scaled
    up. Offline only (--presence): it ray-casts the full scene."""
    import bpy
    import numpy as np
    from mathutils import Vector
    items, gn, _u = scanned or scan(scene)
    cams, _mid, lens = _cameras(shot_name, f0, f1)
    occ_cams = [cams[len(cams) // 2]]
    cm, Mm = cams[len(cams) // 2]
    hx = 0.5 * 36.0 / lens
    hy = hx * 9.0 / 16.0
    dg = bpy.context.evaluated_depsgraph_get()
    rng = np.random.default_rng(7)

    def seen_frac(points, tol):
        if not len(points):
            return 0.0
        n = 0
        for p in points:
            for c, _M in occ_cams:
                d = Vector(tuple(p)) - Vector(tuple(c))
                L = d.length
                if L < 1e-3:
                    n += 1
                    break
                hit, loc, _n, _i, _o, _m = scene.ray_cast(dg, Vector(tuple(c)), d / L, distance=L + 1.0)
                if not hit or (Vector(loc) - Vector(tuple(c))).length >= L - tol:
                    n += 1
                    break
        return n / float(len(points))

    def area_box(lo, hi):
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        d = (corners - cm) @ Mm
        dep = -d[:, 2]
        if (dep <= 0.1).all():
            return 0.0
        dep = np.maximum(dep, 0.1)
        x = np.clip(d[:, 0] / dep / hx, -1, 1)
        y = np.clip(d[:, 1] / dep / hy, -1, 1)
        return min(0.25, (x.max() - x.min()) * (y.max() - y.min()) / 4.0)

    out = {k: [0, 0.0] for k in GROUP_KEYS}
    if items:
        C = np.array([it["center"] for it in items])
        R = np.array([it["radius"] for it in items])
        v = _visible(C, R, cams, lens)
        for it, ok in zip(items, v):
            if not ok:
                continue
            out[it["group"]][0] += 1
            a = area_box(it["bmin"], it["bmax"])
            if a <= 1e-6:
                continue
            ob = it["root"]
            pts = []
            if ob.type == "MESH" and len(ob.data.vertices):
                me = ob.data
                n = len(me.vertices)
                k = rng.choice(n, min(n, 4), replace=False)
                co = np.zeros(n * 3, dtype=np.float32)
                me.vertices.foreach_get("co", co)
                co = co.reshape(n, 3)[k].astype(np.float64)
                M = np.array(ob.matrix_world)
                pts = co @ M[:3, :3].T + M[:3, 3]
                tol = 0.25
            else:
                lo, hi = it["bmin"], it["bmax"]
                c = it["center"]
                pts = [c, np.array([c[0], c[1], lo[2] + 0.75 * (hi[2] - lo[2])])]
                tol = 0.4 * float(np.min(hi - lo)) + 0.2
            c = a * seen_frac(pts, tol)
            out[it["group"]][1] += c
            DEBUG_CONTRIB.append((round(c, 4), it["group"], it["name"]))
    for G in gn:
        v = _visible(G["P"], G["radius"], cams, lens)
        idx = np.nonzero(v)[0]
        out[G["group"]][0] += int(len(idx))
        if len(idx) == 0:
            continue
        smp = rng.choice(idx, min(len(idx), max_gn_samples), replace=False)
        acc = 0.0
        for k in smp:
            r = float(G["radius"][k])
            d = float(np.linalg.norm(G["P"][k] - cm))
            a = min(0.25, 0.5 * (r / max(d, 0.1) / hx) * (r / max(d, 0.1) / hy))
            p = G["P"][k] + np.array([0.0, 0.0, 0.4 * r])
            c = a * seen_frac([p], 0.5 * r)
            acc += c
            DEBUG_CONTRIB.append((round(c * len(idx) / float(len(smp)), 4), G["group"], "%s[%d]" % (G["name"], k)))
        out[G["group"]][1] += acc * len(idx) / float(len(smp))
    return {k: [v[0], round(v[1], 4)] for k, v in out.items()}


# ---------------------------------------------------------------------------- the reveal node tree
def _reveal_tree():
    import bpy
    nt = bpy.data.node_groups.get(TREE_NAME)
    if nt is not None:
        return nt
    nt = bpy.data.node_groups.new(TREE_NAME, "GeometryNodeTree")
    nt.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    nt.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = nt.nodes, nt.links
    gi = N.new("NodeGroupInput")
    go = N.new("NodeGroupOutput")
    fr = N.new("ShaderNodeValue")             # the film frame, written by apply_frame (one value for all users)
    fr.name = fr.label = "FILM_frame"
    fr.outputs[0].default_value = 0.0
    t0 = N.new("GeometryNodeInputNamedAttribute")
    t0.data_type = "FLOAT"
    t0.inputs["Name"].default_value = T0_ATTR

    def math_(op, a, b):
        n = N.new("ShaderNodeMath")
        n.operation = op
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = float(v)
            else:
                L.new(v, n.inputs[i])
        return n.outputs[0]

    def mrange(x, a0, a1, b0, b1):
        n = N.new("ShaderNodeMapRange")
        n.data_type = "FLOAT"
        n.interpolation_type = "SMOOTHSTEP"
        n.clamp = True
        L.new(x, n.inputs[0])
        for i, v in zip((1, 2, 3, 4), (a0, a1, b0, b1)):
            n.inputs[i].default_value = v
        return n.outputs[0]

    dur = N.new("GeometryNodeInputNamedAttribute")
    dur.data_type = "FLOAT"
    dur.inputs["Name"].default_value = D_ATTR
    d = math_("SUBTRACT", fr.outputs[0], t0.outputs["Attribute"])
    u = math_("DIVIDE", d, math_("MAXIMUM", dur.outputs["Attribute"], 1.0))
    cmp = N.new("FunctionNodeCompare")
    cmp.data_type = "FLOAT"
    cmp.operation = "LESS_EQUAL"
    L.new(d, cmp.inputs[0])
    cmp.inputs[1].default_value = 0.0
    dele = N.new("GeometryNodeDeleteGeometry")
    dele.domain = "POINT"
    L.new(gi.outputs["Geometry"], dele.inputs["Geometry"])
    L.new(cmp.outputs[0], dele.inputs["Selection"])
    # z = 1.08 * (1 - (1 - a)^2), a = clamp(u / 0.62), minus 0.08 * smoothstep(0.62 .. 1): as grow_curve()
    aa = math_("MINIMUM", math_("MAXIMUM", math_("DIVIDE", u, 0.62), 0.0), 1.0)
    om = math_("SUBTRACT", 1.0, aa)
    ez = math_("MULTIPLY", math_("SUBTRACT", 1.0, math_("MULTIPLY", om, om)), 1.08)
    gz = math_("SUBTRACT", ez, mrange(u, 0.62, 1.0, 0.0, 0.08))
    gxy = mrange(u, 0.0, 0.85, 0.3, 1.0)
    geo = dele.outputs["Geometry"]
    for axis, fac in (("sx", gxy), ("sy", gxy), ("sz", gz)):
        na = N.new("GeometryNodeInputNamedAttribute")
        na.data_type = "FLOAT"
        na.inputs["Name"].default_value = axis
        st = N.new("GeometryNodeStoreNamedAttribute")
        st.data_type = "FLOAT"
        st.domain = "POINT"
        st.inputs["Name"].default_value = axis
        L.new(geo, st.inputs["Geometry"])
        L.new(math_("MULTIPLY", na.outputs["Attribute"], fac), st.inputs["Value"])
        geo = st.outputs["Geometry"]
    L.new(geo, go.inputs["Geometry"])
    return nt


# ---------------------------------------------------------------------------- install / apply / uninstall
def _cut_tree(name, axis, sgn):
    """Per-item reveal tree: delete every point with sgn * P[axis] > FILM_cut (object space)."""
    import bpy
    nt = bpy.data.node_groups.new("%s.%s" % (CUT_NAME, name), "GeometryNodeTree")
    nt.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    nt.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = nt.nodes, nt.links
    gi = N.new("NodeGroupInput")
    go = N.new("NodeGroupOutput")
    val = N.new("ShaderNodeValue")
    val.name = val.label = "FILM_cut"
    val.outputs[0].default_value = -1e9
    pos = N.new("GeometryNodeInputPosition")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(pos.outputs[0], sep.inputs[0])
    mul = N.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    L.new(sep.outputs[axis], mul.inputs[0])
    mul.inputs[1].default_value = float(sgn)
    cmp = N.new("FunctionNodeCompare")
    cmp.data_type = "FLOAT"
    cmp.operation = "GREATER_THAN"
    L.new(mul.outputs[0], cmp.inputs[0])
    L.new(val.outputs[0], cmp.inputs[1])
    dele = N.new("GeometryNodeDeleteGeometry")
    dele.domain = "POINT"
    L.new(gi.outputs["Geometry"], dele.inputs["Geometry"])
    L.new(cmp.outputs[0], dele.inputs["Selection"])
    L.new(dele.outputs["Geometry"], go.inputs["Geometry"])
    return nt


def _axis_info(ob, cam_mid, mode, pivot_kind, bmin, bmax, group):
    """Local up axis, pivot (local), X/Y start factor, duration and cut data for one object item."""
    import numpy as np
    from mathutils import Vector
    Mw = ob.matrix_world
    R3 = np.array(Mw.to_3x3())
    cols = [R3[:, i] for i in range(3)]
    up = int(np.argmax([abs(c[2]) / max(1e-9, np.linalg.norm(c)) for c in cols]))
    up_sign = 1.0 if cols[up][2] >= 0 else -1.0
    if ob.type in GEOM_TYPES and pivot_kind == "bbox":
        bb = np.array([tuple(c) for c in ob.bound_box])
        lo, hi = bb.min(0), bb.max(0)
    else:
        lo = hi = np.zeros(3)
    ctr = (lo + hi) / 2.0
    wlen = [np.linalg.norm(cols[i]) * (hi[i] - lo[i]) for i in range(3)]
    D = GROW_D_VEG if group in ("low_veg", "mangroves", "palms") else GROW_D
    if mode == "auto" and ob.type in GEOM_TYPES:
        horiz = [i for i in range(3) if i != up]
        a = max(horiz, key=lambda i: wlen[i])
        b = [i for i in horiz if i != a][0]
        L, W, H = wlen[a], wlen[b], wlen[up]
        if L >= 3.0 and H <= 0.12 * L and L >= 2.0 * max(W, 1e-6):
            D = float(round(min(ROLL_D[1], max(ROLL_D[0], 4.0 + L / 200.0))))
            w0 = np.array(Mw @ Vector(np.where(np.arange(3) == a, lo, ctr)))
            w1 = np.array(Mw @ Vector(np.where(np.arange(3) == a, hi, ctr)))
            far_lo = np.linalg.norm(w0 - cam_mid) >= np.linalg.norm(w1 - cam_mid)
            e_far, e_near = (lo[a], hi[a]) if far_lo else (hi[a], lo[a])
            sgn = 1.0 if far_lo else -1.0
            return dict(mode="cut", up=up, axis=a, sgn=sgn, e_far=float(e_far), e_near=float(e_near),
                        pivot=np.zeros(3), xy0=1.0, D=D)
    piv = ctr.copy()
    if pivot_kind == "bbox" and ob.type in GEOM_TYPES:
        piv[up] = lo[up] if up_sign > 0 else hi[up]
    else:
        piv = np.zeros(3)
    # things standing in water grow from the water line (z = 0), not from the seabed
    wz = float((Mw @ Vector(piv)).z)
    k = float(np.array(Mw)[2, up])
    if wz < -1e-3 and float(bmax[2]) > 0.05 and abs(k) > 1e-9:
        piv[up] += (0.0 - wz) / k
    hsize = max(float(bmax[0] - bmin[0]), float(bmax[1] - bmin[1]))
    xy0 = 0.6 if hsize <= SMALL_XY else 1.0
    return dict(mode="grow", up=up, pivot=piv, xy0=xy0, D=D)


def _order_fracs(keys_phase, keys_dist, rng):
    """Order fraction (0..1) per visible item: phases in turn (overlapping), far-to-near inside."""
    import numpy as np
    n = len(keys_dist)
    if n == 0:
        return np.zeros(0)
    ph = np.asarray(keys_phase)
    uniq = sorted(set(ph.tolist()))
    remap = {p: i for i, p in enumerate(uniq)}
    phi = np.array([remap[p] for p in ph.tolist()], dtype=np.float64)
    nph = len(uniq)
    frac = np.zeros(n)
    spread = 1.6
    for p in range(nph):
        idx = np.nonzero(phi == p)[0]
        order = idx[np.argsort(-np.asarray(keys_dist)[idx], kind="stable")]   # far first
        m = len(order)
        r = np.arange(m) / max(1, m - 1) if m > 1 else np.zeros(1)
        frac[order] = (p + r * spread) / (nph - 1 + spread) if nph > 1 else r
    frac = frac + rng.uniform(-JITTER, JITTER, n)
    return np.clip(frac, 0.0, 1.0)


def _xy_overlap(a, b, m):
    return (a["bmin"][0] - m <= b["bmax"][0] and b["bmin"][0] - m <= a["bmax"][0] and
            a["bmin"][1] - m <= b["bmax"][1] and b["bmin"][1] - m <= a["bmax"][1])


def _dependencies(items, f0, f1):
    """Push start frames so that nothing starts before what carries it is complete:
    - roads / bridge / docks: an item of a later structural phase waits for every earlier-phase item
      of its group whose footprint it overlaps (piers -> girders -> deck; piles -> caps -> planks);
    - road parts other than the asphalt (guardrails, markers) wait for the highway bridge deck under them;
    - wires wait for every utility pole under their span, festoon strings for their posts;
    - gutters / downspouts / fascia wait for every part of their building that reaches below their top.
    Then clamp to f1 - D. Returns the list of rules a clamp had to break (normally empty)."""
    deps = []
    by_group = {}
    for it in items:
        by_group.setdefault(it["group"], []).append(it)
    for g in ("roads", "bridge", "docks"):
        L = by_group.get(g, [])
        for b in L:
            sup = [a for a in L if a is not b and a["phase"] < b["phase"] and _xy_overlap(a, b, 0.3)]
            if sup:
                deps.append((b, sup))
    deck = [a for a in by_group.get("bridge", []) if a.get("top") == "WORLD_Highway" and a["phase"] == 2]
    for b in by_group.get("roads", []):
        if not b["name"].startswith("Road_Asphalt"):
            sup = [a for a in deck if _xy_overlap(a, b, 0.3)]
            if sup:
                deps.append((b, sup))
    poles = [a for a in by_group.get("large_props", []) if a.get("top") == "UTIL" and not a.get("wire")]
    for b in by_group.get("large_props", []):
        if b.get("wire"):
            sup = [a for a in poles if _xy_overlap(a, b, 1.0)]
            if sup:
                deps.append((b, sup))
    fposts = [a for a in items if "Festoon_Posts" in a["name"]]      # festoon strings after their posts
    for b in items:
        if "Festoon" in b["name"] and "Festoon_Posts" not in b["name"]:
            sup = [a for a in fposts if _xy_overlap(a, b, 1.0)]
            if sup:
                deps.append((b, sup))
    parts = {}
    for it in by_group.get("buildings", []):
        if it["bkey"]:
            parts.setdefault(it["bkey"], []).append(it)
    for k, L in parts.items():
        for b in L:
            if _has(b["name"], HANGERS):
                sup = [a for a in L if a is not b and not a["decal"] and not _has(a["name"], HANGERS)
                       and a["bmin"][2] < b["bmax"][2] - 0.05]
                if sup:
                    deps.append((b, sup))
    for _ in range(8):                    # chains are short (deck -> caps -> piles, rails -> deck -> piers)
        moved = False
        for b, sup in deps:
            t = max(a["t0"] + a["D"] for a in sup)
            if t > b["t0"]:
                b["t0"] = t
                moved = True
        if not moved:
            break
    viol = []
    for it in items:
        it["t0"] = min(it["t0"], float(f1) - it["D"])
    for b, sup in deps:
        if math.floor(b["t0"]) < max(math.floor(a["t0"]) + a["D"] for a in sup) - 1e-6:
            viol.append(b["name"])
    return viol


def install(scene, shot_name, f0, f1, seed=0):
    """Animate the construction of shot `shot_name` between film frames f0 and f1 (session only).
    Returns a summary dict (group windows and counts)."""
    import time
    import bpy
    import numpy as np
    global _S
    t_start = time.time()
    uninstall(scene)
    f0, f1 = int(f0), int(f1)
    sys.path.insert(0, SCRIPTS)
    items, gn, uncl = scan(scene)
    cams, cam_mid, lens = _cameras(shot_name, f0, f1)
    aspect = scene.render.resolution_x / float(max(1, scene.render.resolution_y))
    tl = {w["group"]: w for w in timeline(shot_name, f0, f1) if w["group"] != "terrain"}
    rng = np.random.default_rng(1000003 * (int(seed) + 1) + sum(ord(c) * (i + 1) for i, c in enumerate(shot_name)))
    # visibility
    if items:
        Cc = np.array([it["center"] for it in items])
        Rr = np.array([it["radius"] for it in items])
        vis_items = _visible(Cc, Rr, cams, lens, aspect=aspect)
    else:
        vis_items = np.zeros(0, dtype=bool)
    for it, v in zip(items, vis_items):
        it["visible"] = bool(v)
        it["dist"] = float(np.linalg.norm(it["center"] - cam_mid))
    for G in gn:
        G["vis"] = _visible(G["P"], G["radius"], cams, lens, aspect=aspect)
        G["dist"] = np.linalg.norm(G["P"] - cam_mid, axis=1)
    # buildings: far-to-near rank per building, bottom-up rank per part
    bdist = {}
    for it in items:
        if it["bkey"] and it["group"] == "buildings":
            bdist.setdefault(it["bkey"], []).append(it["dist"])
    counts = {k: dict(items=0, visible=0, points=0, visible_points=0) for k in GROUP_KEYS}
    for g in GROUP_KEYS:
        w = tl[g]
        s, e = w["start"], w["start_end"]
        its = [it for it in items if it["group"] == g]
        gns = [G for G in gn if G["group"] == g]
        counts[g]["items"] = len(its)
        counts[g]["points"] = int(sum(G["n"] for G in gns))
        # unified list of visible units: ('i', item) or ('g', G, index array)
        ph, dk, refs = [], [], []
        for it in its:
            if it["visible"]:
                if g == "buildings" and it["bkey"]:
                    z = 0.7 * it["bmin"][2] + 0.3 * it["bmax"][2] + (1.5 if it["decal"] else 0.0)
                    if _has(it["name"], HANGERS):
                        z = it["bmax"][2] + 0.5          # ranked with what they hang on (see _dependencies)
                    ph.append(0)
                    dk.append(0.0)
                    refs.append(("b", it, z))
                else:
                    ph.append(it["phase"])
                    dk.append(it["dist"])
                    refs.append(("i", it))
            else:
                it["t0"] = max(float(f0 + LEAD - GROW_D + 1), s - GROW_D)
        for G in gns:
            G["t0"] = np.full(G["n"], max(float(f0 + LEAD - GROW_D + 1), s - GROW_D))
            idx = np.nonzero(G["vis"])[0]
            ph += [G["phase"]] * len(idx)
            dk += G["dist"][idx].tolist()
            refs.append(("g", G, idx))
        counts[g]["visible"] = sum(1 for r in refs if r[0] in ("i", "b"))
        counts[g]["visible_points"] = int(sum(len(r[2]) for r in refs if r[0] == "g"))
        if g == "buildings":
            # far building first; inside a building bottom-up
            fr_obj = []
            bks = sorted(bdist, key=lambda k: -float(np.mean(bdist[k])))
            vis_b = [k for k in bks if any(r[0] == "b" and r[1]["bkey"] == k for r in refs)]
            brank = {k: (i / max(1, len(vis_b) - 1) if len(vis_b) > 1 else 0.0) for i, k in enumerate(vis_b)}
            for k in vis_b:
                parts = [r for r in refs if r[0] == "b" and r[1]["bkey"] == k]
                zs = np.array([r[2] for r in parts])
                order = np.argsort(zs, kind="stable")
                m = len(parts)
                zr = np.zeros(m)
                zr[order] = np.arange(m) / max(1, m - 1) if m > 1 else 0.0
                bw = 0.3 if len(vis_b) > 1 else 0.0
                for r, z in zip(parts, zr):
                    f = bw * brank[k] + (1.0 - bw) * z + rng.uniform(-JITTER, JITTER)
                    r[1]["t0"] = s + (e - s) * float(np.clip(f, 0.0, 1.0))
            others = [r for r in refs if r[0] == "i"]
            if others:
                fr = _order_fracs([r[1]["phase"] for r in others], [r[1]["dist"] for r in others], rng)
                for r, f in zip(others, fr):
                    r[1]["t0"] = s + (e - s) * float(f)
        else:
            fr = _order_fracs(ph, dk, rng)
            k = 0
            for r in refs:
                if r[0] == "i":
                    r[1]["t0"] = s + (e - s) * float(fr[k])
                    k += 1
                elif r[0] == "g":
                    m = len(r[2])
                    r[1]["t0"][r[2]] = s + (e - s) * fr[k:k + m]
                    k += m
    # per-item transform data, ordering rules, whole-frame start frames
    axs = [_axis_info(it["root"], cam_mid, it["mode"], it["pivot"], it["bmin"], it["bmax"], it["group"])
           for it in items]
    for it, ax in zip(items, axs):
        it["D"] = ax["D"]
        it["t0"] = max(float(f0), min(float(it["t0"]), float(f1) - ax["D"]))
    viol = _dependencies(items, f0, f1)
    obj_items = []
    for it, ax in zip(items, axs):
        hide0 = [bool(o.hide_render) for o in it["objs"]]
        d = dict(name=it["name"], group=it["group"], root=it["root"], objs=it["objs"], hide0=hide0,
                 t0=float(math.floor(it["t0"])), D=ax["D"], mode=ax["mode"], up=ax["up"], pivot=ax["pivot"],
                 xy0=ax["xy0"], Mb3=np.array(it["root"].matrix_basis.to_3x3()),
                 dloc0=tuple(it["root"].delta_location), dscale0=tuple(it["root"].delta_scale),
                 visible=it["visible"], state=None)
        if ax["mode"] == "cut":
            d.update(axis=ax["axis"], sgn=ax["sgn"], e_far=ax["e_far"], e_near=ax["e_near"],
                     cut_tree=_cut_tree(it["name"], ax["axis"], ax["sgn"]))
        obj_items.append(d)
    # the land: every geometry object of WORLD_Terrain scales in height about z = 0 (sea level)
    from mathutils import Vector
    terrain = []
    tc = bpy.data.collections.get(TERRAIN_TOP)
    if tc is not None:
        for ob in tc.all_objects:
            if ob.type not in GEOM_TYPES:
                continue
            R3 = np.array(ob.matrix_world.to_3x3())
            up = int(np.argmax([abs(R3[2, i]) / max(1e-9, np.linalg.norm(R3[:, i])) for i in range(3)]))
            o = ob.matrix_world.translation
            piv = np.array(ob.matrix_world.inverted() @ Vector((o.x, o.y, 0.0)))
            terrain.append(dict(name=ob.name, root=ob, objs=[], hide0=[], up=up, pivot=piv,
                                Mb3=np.array(ob.matrix_basis.to_3x3()), dloc0=tuple(ob.delta_location),
                                dscale0=tuple(ob.delta_scale), state=None))
    tree = _reveal_tree()
    gn_items = []
    for G in gn:
        ob = G["ob"]
        if G["group"] in ("palms", "mangroves"):
            dur = np.full(G["n"], GROW_D_VEG)
        elif G["group"] == "low_veg":       # big or near plants grow slower
            big = (G["radius"] >= 1.5) | (G["radius"] / np.maximum(G["dist"], 1.0) >= 0.03)
            dur = np.where(big, GROW_D_VEG, GROW_D)
        else:
            dur = np.full(G["n"], GROW_D)
        t0 = np.floor(np.maximum(float(f0), np.minimum(G["t0"], float(f1) - dur)))
        t0 = t0.astype(np.float32)
        dur = dur.astype(np.float32)
        gn_items.append(dict(name=G["name"], group=G["group"], ob=ob, t0=t0, dur=dur, hide0=bool(ob.hide_render),
                             tmin=float(t0.min()) if len(t0) else 1e9,
                             tmax=float((t0 + dur).max()) if len(t0) else -1e9,
                             state=None, n=G["n"], nvis=int(G["vis"].sum())))
    _S = dict(scene=scene.name, shot=shot_name, f0=f0, f1=f1, seed=seed, items=obj_items, gn=gn_items,
              terrain=terrain,
              tree=tree, frame_socket=tree.nodes["FILM_frame"].outputs[0], last=None, timeline=timeline(shot_name, f0, f1), counts=counts,
              unclassified=uncl, apply_s=[], order_violations=viol)
    if _handler not in bpy.app.handlers.frame_change_pre:
        bpy.app.handlers.frame_change_pre.append(_handler)
    apply_frame(scene, scene.frame_current + scene.frame_subframe)
    return dict(shot=shot_name, f0=f0, f1=f1, seed=seed, setup_s=round(time.time() - t_start, 2),
                timeline=[(w["group"], w["first"], w["last"]) for w in _S["timeline"]],
                counts=counts, object_items=len(obj_items), gn_objects=len(gn_items),
                cut_items=[d["name"] for d in obj_items if d["mode"] == "cut"], order_violations=viol,
                gn_points=int(sum(g["n"] for g in gn_items)), unclassified=uncl)


def _set_hidden(it, hidden):
    for o, h0 in zip(it["objs"], it["hide0"]):
        v = True if hidden else h0
        if o.hide_render != v:
            o.hide_render = v


def _set_scale(it, fac):
    """fac: (fx, fy, fz) in the root's local axes, about the item's pivot (multiplies delta_scale)."""
    import numpy as np
    ob = it["root"]
    f = np.asarray(fac, dtype=np.float64)
    ds0 = np.asarray(it["dscale0"])
    dl0 = np.asarray(it["dloc0"])
    # basis' = basis @ T(p) S T(-p): scale *= f, loc += Mb3 @ ((1 - f) * p)
    dl = dl0 + it["Mb3"] @ ((1.0 - f) * it["pivot"])
    ob.delta_scale = tuple(ds0 * f)
    ob.delta_location = tuple(dl)


def _cut_attach(it):
    ob = it["root"]
    mod = ob.modifiers.get(CUT_NAME)
    if mod is None:
        mod = ob.modifiers.new(CUT_NAME, "NODES")     # appended: the end of the stack
        mod.node_group = it["cut_tree"]
    return mod


def _cut_detach(it):
    ob = it["root"]
    mod = ob.modifiers.get(CUT_NAME)
    if mod is not None:
        ob.modifiers.remove(mod)


def _restore_obj(it):
    ob = it["root"]
    if it.get("cut_tree") is not None:
        _cut_detach(it)
    if tuple(ob.delta_scale) != it["dscale0"]:
        ob.delta_scale = it["dscale0"]
    if tuple(ob.delta_location) != it["dloc0"]:
        ob.delta_location = it["dloc0"]
    _set_hidden(it, False)


def _gn_attach(g):
    import numpy as np
    ob = g["ob"]
    me = ob.data
    a = me.attributes.get(T0_ATTR)
    if a is None:
        a = me.attributes.new(T0_ATTR, "FLOAT", "POINT")
        a.data.foreach_set("value", np.ascontiguousarray(g["t0"], dtype=np.float32))
    b = me.attributes.get(D_ATTR)
    if b is None:
        b = me.attributes.new(D_ATTR, "FLOAT", "POINT")
        b.data.foreach_set("value", np.ascontiguousarray(g["dur"], dtype=np.float32))
    mod = ob.modifiers.get(MOD_NAME)
    if mod is None:
        mod = ob.modifiers.new(MOD_NAME, "NODES")
        mod.node_group = _S["tree"]
        ob.modifiers.move(len(ob.modifiers) - 1, 0)
    return mod


def _gn_detach(g):
    ob = g["ob"]
    mod = ob.modifiers.get(MOD_NAME)
    if mod is not None:
        ob.modifiers.remove(mod)
    for nm in (T0_ATTR, D_ATTR):
        a = ob.data.attributes.get(nm)
        if a is not None:
            ob.data.attributes.remove(a)


def apply_frame(scene, frame):
    """Set the scene to its construction state at (possibly fractional) frame `frame`. Writes only
    what differs from the state applied last. Returns the number of changed items."""
    import time
    if _S is None:
        return 0
    t = time.perf_counter()
    F = int(math.floor(frame + 0.5))
    F = min(max(F, _S["f0"]), _S["f1"])
    if F == _S["last"]:
        return 0
    changed = 0
    u = (F - _S["f0"]) / float(TERRAIN_D)
    st = ("o",) if u >= 1.0 else ("t", round(u, 6))
    for it in _S["terrain"]:
        if st == it["state"]:
            continue
        changed += 1
        if st[0] == "o":
            _restore_obj(it)
        else:
            fac = [1.0, 1.0, 1.0]
            fac[it["up"]] = TERRAIN_H0 + (1.0 - TERRAIN_H0) * _smooth(st[1])
            _set_scale(it, fac)
        it["state"] = st
    for it in _S["items"]:
        u = (F - it["t0"]) / it["D"]
        if u <= 0.0:
            st = ("h",)
        elif u >= 1.0:
            st = ("o",)
        else:
            st = ("g", round(u, 6))
        if st == it["state"]:
            continue
        changed += 1
        if st[0] == "o":
            _restore_obj(it)
        else:
            if st[0] == "h":
                _set_hidden(it, True)
                if it["mode"] == "cut":
                    _cut_detach(it)
                if tuple(it["root"].delta_scale) != it["dscale0"] or tuple(it["root"].delta_location) != it["dloc0"]:
                    it["root"].delta_scale = it["dscale0"]
                    it["root"].delta_location = it["dloc0"]
            elif it["mode"] == "cut":           # never scaled: a plane moving from the far end
                _cut_attach(it)
                x = it["e_far"] + (it["e_near"] - it["e_far"]) * roll_curve(st[1])
                v = it["cut_tree"].nodes["FILM_cut"].outputs[0]
                c = float(it["sgn"] * x)
                if v.default_value != c:
                    v.default_value = c
                _set_hidden(it, False)
            else:
                xy, z = grow_curve(st[1], it["xy0"])
                fac = [max(1e-4, xy)] * 3
                fac[it["up"]] = max(1e-4, z)
                _set_scale(it, fac)
                _set_hidden(it, False)
        it["state"] = st
    for g in _S["gn"]:
        if F <= g["tmin"]:
            st = ("h",)
        elif F >= g["tmax"]:
            st = ("o",)
        else:
            st = ("g", F)
        if st == g["state"]:
            continue
        changed += 1
        ob = g["ob"]
        if st[0] == "o":
            _gn_detach(g)
            if ob.hide_render != g["hide0"]:
                ob.hide_render = g["hide0"]
        elif st[0] == "h":
            _gn_detach(g)
            if not ob.hide_render:
                ob.hide_render = True
        else:
            _gn_attach(g)
            if _S["frame_socket"].default_value != float(F):
                _S["frame_socket"].default_value = float(F)
            if ob.hide_render != g["hide0"]:
                ob.hide_render = g["hide0"]
        g["state"] = st
    _S["last"] = F
    _S["apply_s"].append(time.perf_counter() - t)
    return changed


def _handler(scene, depsgraph=None):
    if _S is None or scene.name != _S["scene"]:
        return
    apply_frame(scene, scene.frame_current + scene.frame_subframe)


def uninstall(scene=None):
    """Restore the untouched scene and remove the handler (safe to call any time)."""
    import bpy
    global _S
    while _handler in bpy.app.handlers.frame_change_pre:
        bpy.app.handlers.frame_change_pre.remove(_handler)
    if _S is None:
        return
    try:
        for it in _S["items"] + _S["terrain"]:
            _restore_obj(it)
        for g in _S["gn"]:
            _gn_detach(g)
            if g["ob"].hide_render != g["hide0"]:
                g["ob"].hide_render = g["hide0"]
    except ReferenceError:
        pass                                   # the file was reloaded: nothing of ours is left
    tree = bpy.data.node_groups.get(TREE_NAME)
    if tree is not None and tree.users == 0:
        bpy.data.node_groups.remove(tree)
    for nt in [t for t in bpy.data.node_groups if t.name.startswith(CUT_NAME + ".")]:
        if nt.users == 0:
            bpy.data.node_groups.remove(nt)
    _S = None


def state():
    return _S


# ---------------------------------------------------------------------------- self-check
def _snapshot(scene):
    import numpy as np
    dg = __import__("bpy").context.evaluated_depsgraph_get()
    snap = {}
    for ob in scene.objects:
        mods = tuple((m.name, m.type, m.show_render, m.show_viewport) for m in ob.modifiers)
        attrs = tuple(sorted(a.name for a in ob.data.attributes)) if ob.type == "MESH" else ()
        snap[ob.name] = (np.array(ob.matrix_world), ob.hide_render, tuple(ob.delta_scale),
                         tuple(ob.delta_location), mods, attrs)
    return snap


def _compare(a, b):
    import numpy as np
    dmax, bad = 0.0, []
    for k, va in a.items():
        vb = b.get(k)
        if vb is None:
            bad.append((k, "missing"))
            continue
        d = float(np.abs(va[0] - vb[0]).max())
        dmax = max(dmax, d)
        if d > 0.0:
            bad.append((k, "matrix %.3g" % d))
        for i, what in ((1, "hide_render"), (2, "delta_scale"), (3, "delta_location"), (4, "modifiers"),
                        (5, "attributes")):
            if va[i] != vb[i]:
                bad.append((k, what))
    return dmax, bad


def _render_visible_geometry(scene):
    """Names of objects that would put geometry into a render now (collections, hide_render, GN state)."""
    import bpy
    vl = bpy.context.view_layer
    inc = _render_collections(vl)
    out = []
    for ob in scene.objects:
        if ob.name not in inc or ob.hide_render:
            continue
        if ob.type in GEOM_TYPES or (ob.type == "EMPTY" and ob.instance_type == "COLLECTION" and ob.instance_collection):
            out.append(ob.name)
    return out


def self_check(scene, shot_name, f0, f1, seed=0, verbose=True):
    """Baseline (untouched) at f1 and f1+5, install, then: f0 shows only terrain / water / sky (+ cameras,
    lights); f1 and f1+5 equal the baseline exactly (world matrices, hide_render, deltas, modifier
    stacks, mesh attributes); also after visiting frames in a scrambled order. Uninstalls at the end."""
    import time
    import bpy
    uninstall(scene)
    tops = _collect_tops(scene)
    base = {}
    for f in (f1, f1 + 5):
        scene.frame_set(f)
        base[f] = _snapshot(scene)
    info = install(scene, shot_name, f0, f1, seed)
    res = dict(shot=shot_name, f0=f0, f1=f1, install=info)
    # f0: only terrain / water / sky geometry
    scene.frame_set(f0)
    allowed_tops = {"WORLD_Terrain", "WORLD_Water", "SKY", "CAMERAS"}
    vis = _render_visible_geometry(scene)
    extra = [n for n in vis if tops.get(next((c.name for c in bpy.data.objects[n].users_collection), ""), "")
             not in allowed_tops]
    res["f0_visible"] = vis if len(vis) < 12 else vis[:12]
    res["f0_extra"] = extra[:20]
    res["f0_ok"] = not extra
    # f1, f1+5 straight after f0, then a scrambled visit
    out = {}
    for f in (f1, f1 + 5):
        scene.frame_set(f)
        out[f] = _compare(base[f], _snapshot(scene))
    mid = (f0 + f1) // 2
    for f in (mid, f0 + 3, f1 - 1, f0 - 2, mid + 4, f1 + 5):
        scene.frame_set(f)
    out["scrambled_f1+5"] = _compare(base[f1 + 5], _snapshot(scene))
    scene.frame_set(mid)
    scene.frame_set(f1)
    out["scrambled_f1"] = _compare(base[f1], _snapshot(scene))
    res["compare"] = {str(k): dict(max_matrix_diff=v[0], mismatches=len(v[1]), first=v[1][:6]) for k, v in out.items()}
    res["exact_ok"] = all(v[0] == 0.0 and not v[1] for v in out.values())
    # timing: state evaluation per frame (apply only) and frame_set (apply + depsgraph)
    ta, tf = [], []
    for f in list(range(f0, f1 + 1)) + list(range(f1, f0 - 1, -3)):
        t = time.perf_counter()
        scene.frame_set(f)
        tf.append(time.perf_counter() - t)
    ta = list(_S["apply_s"])
    res["timing"] = dict(apply_ms_mean=round(1000 * sum(ta) / max(1, len(ta)), 2),
                         apply_ms_max=round(1000 * max(ta or [0]), 2),
                         frame_set_ms_mean=round(1000 * sum(tf) / len(tf), 1),
                         frame_set_ms_max=round(1000 * max(tf), 1))
    uninstall(scene)
    scene.frame_set(f1)
    d_un = _compare(base[f1], _snapshot(scene))
    res["after_uninstall"] = dict(max_matrix_diff=d_un[0], mismatches=len(d_un[1]))
    if verbose:
        print("[film_assemble] SELF-CHECK", json.dumps(res, default=str), flush=True)
    return res


def group_table(scene):
    """Group mapping: {group: {count, examples}} for the report."""
    items, gn, uncl = scan(scene)
    tab = {k: dict(object_items=0, gn_objects=0, gn_points=0, examples=[]) for k in GROUP_KEYS}
    for it in items:
        t = tab[it["group"]]
        t["object_items"] += 1
        if len(t["examples"]) < 8:
            t["examples"].append(it["name"])
    for G in gn:
        t = tab[G["group"]]
        t["gn_objects"] += 1
        t["gn_points"] += G["n"]
    return tab, uncl


# ---------------------------------------------------------------------------- CLI
def _cli_pure(argv):
    if "--timeline" in argv:
        i = argv.index("--timeline")
        shot = argv[i + 1]
        if len(argv) > i + 3 and argv[i + 2].lstrip("-").isdigit():
            f0, f1 = int(argv[i + 2]), int(argv[i + 3])
        else:
            f0, f1 = plan_windows()[shot]
        print(json.dumps(dict(shot=shot, f0=f0, f1=f1, groups=timeline(shot, f0, f1)), indent=1))
        return 0
    print(__doc__)
    return 0


def _cli_blender(argv):
    import bpy
    sys.path.insert(0, SCRIPTS)
    import common
    bpy.ops.wm.open_mainfile(filepath=str(common.SCENE_DIR / "keys_scene.blend"), load_ui=False)
    common._no_backups()
    scene = bpy.context.scene
    import film_shots as F
    win = plan_windows()
    seed = int(argv[argv.index("--seed") + 1]) if "--seed" in argv else 0
    if "--groups" in argv:
        tab, uncl = group_table(scene)
        print("[film_assemble] GROUPS", json.dumps(dict(groups=tab, unclassified=uncl)), flush=True)
    if "--presence" in argv:
        sc = scan(scene)
        pres = {}
        for s in F.SHOTS:
            a, b = win[s["name"]]
            pres[s["name"]] = presence(scene, s["name"], a, b, sc)
            print("[film_assemble] presence %s %s" % (s["name"], json.dumps(pres[s["name"]])), flush=True)
            if "--debug" in argv:
                top = sorted(DEBUG_CONTRIB, reverse=True)[:12]
                print("[film_assemble] top contributors %s %s" % (s["name"], top), flush=True)
            del DEBUG_CONTRIB[:]
        print("[film_assemble] PRESENCE", json.dumps(pres), flush=True)
    if "--check" in argv:
        shots = argv[argv.index("--check") + 1].split(",")
        results = []
        for sh in shots:
            F.setup_shot(scene, sh)
            f0, f1 = win[sh]
            results.append(self_check(scene, sh, f0, f1, seed))
        print("[film_assemble] CHECK SUMMARY", json.dumps([dict(shot=r["shot"], f0_ok=r["f0_ok"], exact_ok=r["exact_ok"],
                                                                timing=r["timing"]) for r in results]), flush=True)
    return 0


if __name__ == "__main__":
    try:
        import bpy  # noqa: F401
        _in_blender = True
    except ImportError:
        _in_blender = False
    if _in_blender:
        args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
        try:
            rc = _cli_blender(args)
        except Exception:
            import traceback
            traceback.print_exc()
            rc = 1
        sys.stdout.flush()
        os._exit(rc)
    sys.exit(_cli_pure(sys.argv[1:]))
