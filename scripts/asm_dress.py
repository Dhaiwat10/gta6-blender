"""Structures, hub dressing, palms, houses, boats, utilities, signs, markers, cameras."""
import math

import bpy
import numpy as np
from mathutils import Vector

import asm_config as C
import asm_lib as L
import common

TAU = 2.0 * math.pi


def _rotxy(dx, dy, rot_deg):
    a = math.radians(rot_deg)
    return dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)


def ground_z(x, y):
    return float(L.H(x, y))


# --------------------------------------------------------------------------- world shells
def world_shells():
    T = L.top_collection("WORLD_Terrain")
    W = L.top_collection("WORLD_Water")
    for key, cn, parent in (("terrain", "AST_Terrain", T), ("terrain", "AST_Water", W),
                            ("highway", "AST_Highway", L.top_collection("WORLD_Highway")),
                            ("viaduct", "AST_Viaduct", L.top_collection("WORLD_Viaduct")),
                            ("dock", "AST_Dock", L.top_collection("WORLD_Dock"))):
        c = L._append_raw(key, cn)
        if c is None:
            continue
        L.link_child(parent, c)
        L.log("appended %s (%d objects)" % (cn, len(c.all_objects)))
    # LGT_ children that come excluded / hidden: make sure they are in the view layer
    _include_all_layers()


def _include_all_layers():
    def walk(lc):
        for ch in lc.children:
            if ch.name == "SRC_Library":
                ch.exclude = True
                continue
            if ch.exclude:
                ch.exclude = False
            walk(ch)
    walk(bpy.context.view_layer.layer_collection)


# --------------------------------------------------------------------------- shop / tiki / pickup / houses
def prune_islands_above(ob, zmin):
    """Delete connected mesh islands whose lowest vertex is above zmin (object space)."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    seen = set()
    kill = []
    for v in bm.verts:
        if v in seen:
            continue
        stack, isl = [v], []
        seen.add(v)
        while stack:
            a = stack.pop()
            isl.append(a)
            for e in a.link_edges:
                b = e.other_vert(a)
                if b not in seen:
                    seen.add(b)
                    stack.append(b)
        if min(q.co.z for q in isl) > zmin:
            kill.append(isl)
    for isl in kill:
        bmesh.ops.delete(bm, geom=isl, context="VERTS")
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    return len(kill)


def structures():
    S = L.top_collection("WORLD_Shop")
    out = {}
    c, r = L.place_real("shop", "AST_Shop", S, C.SHOP["loc"], C.SHOP["rot"])
    if c:
        for name, zcut in C.SHOP_PRUNE_ISLANDS_ABOVE.items():
            ob = bpy.data.objects.get(name)
            if ob is not None:
                n = prune_islands_above(ob, zcut)
                L.log("WORKAROUND %s: removed %d floating mesh islands above local z %.2f" % (name, n, zcut))
        L.add_footprint("shop", c, 0.3)
        out["shop"] = (c, r)
    x, y = C.ROADSIGN["loc"]
    c, r = L.place_real("shop", "AST_ShopRoadSign", L.top_collection("UTIL"), (x, y, ground_z(x, y) - 0.05),
                        C.ROADSIGN["rot"], cat="sign", ground=True)
    D = L.top_collection("WORLD_Dock")
    c, r = L.place_real("dock", "AST_TikiHut", D, C.TIKI["loc"], C.TIKI["rot"])
    if c:
        L.add_footprint("tiki", c, 0.2)
    # pickup
    P = L.top_collection("PROPS_Vehicles")
    x, y = C.PICKUP["loc"]
    c, r = L.place_real("pickup", "AST_Pickup", P, (x, y, ground_z(x, y)), C.PICKUP["rot"], cat="vehicle", ground=True)
    if c:
        L.add_footprint("pickup", c, 0.2)
    # houses
    Hc = L.top_collection("WORLD_Houses")
    for cn, (hx, hy, rot) in C.HOUSES.items():
        z = ground_z(hx, hy)
        c, r = L.place_real("houses", cn, Hc, (hx, hy, z), rot, cat="house", ground=True)
        if c:
            fp = L.add_footprint(cn, c, 0.4)
            out[cn] = (c, r)
            if C.HOUSE_DRY_PILES:
                nd = dry_land_materials(c)
                if nd:
                    L.log("house %s: %d slots moved to dry-land material copies (no waterline band)" % (cn, nd))
            L.log("house %s at (%.1f, %.1f, %.2f) footprint %s" % (cn, hx, hy, z, tuple(round(v, 1) for v in fp)))
            if cn == "AST_Cottage_A":
                cottage_lights(c, Hc)
    return out


def cottage_lights(c, parent):
    """Far-key cottage: warm point lights behind the lit room cards + at the porch bulbs (dusk read from CAM_A)."""
    cfg = C.COTTAGE_LIGHTS
    bpy.context.view_layer.update()
    lg = bpy.data.collections.new("LGT_Cottage_Extra")
    parent.children.link(lg)
    n = 0
    for ob in c.all_objects:
        if ob.type != "MESH":
            continue
        room = "Room_Lit" in ob.name
        if not (room or ob.name.endswith("_Bulbs")):
            continue
        bb = [ob.matrix_world @ Vector(b) for b in ob.bound_box]
        ctr = sum(bb, Vector()) / 8.0
        ld = bpy.data.lights.new("Cottage_Extra_%d" % n, "POINT")
        ld.energy = cfg["room_energy"] if room else cfg["porch_energy"]
        ld["e0"] = ld.energy
        ld.color = cfg["color"]
        ld.shadow_soft_size = 0.3
        lo = bpy.data.objects.new("LGT_Cottage_Extra_%d" % n, ld)
        lo.location = ctr + (Vector((0, 0, -0.3)) if not room else Vector())
        lg.objects.link(lo)
        n += 1
    L.log("cottage extra lights: %d" % n)


def dry_land_materials(coll, water_z=-20.0):
    """Objects of a house on dry land: swap materials that contain the library NG_Waterline group for a
    copy '<mat>_DryLand' whose band sits far below the ground."""
    n = 0
    for ob in coll.all_objects:
        for slot in getattr(ob, "material_slots", []):
            m = slot.material
            if m is None or m.node_tree is None or m.name.endswith("_DryLand"):
                continue
            nodes = [nd for nd in m.node_tree.nodes if nd.type == "GROUP" and nd.node_tree
                     and nd.node_tree.name.startswith("NG_Waterline")]
            if not nodes:
                continue
            dm = bpy.data.materials.get(m.name + "_DryLand")
            if dm is None:
                dm = m.copy()
                dm.name = m.name + "_DryLand"
                for nd in dm.node_tree.nodes:
                    if nd.type == "GROUP" and nd.node_tree and nd.node_tree.name.startswith("NG_Waterline"):
                        nd.inputs["Water Z"].default_value = water_z
            if ob.data is not None and getattr(ob.data, "users", 1) > 1:
                slot.link = "OBJECT"
            slot.material = dm
            n += 1
    return n


def houses_dressing(placed, palm_add):
    """palms / bougainvillea / shrubs around each house; returns palm list for litter."""
    rs = L.rng(31)
    V = L.top_collection("VEG_Houses")
    palms = []
    for cn, items in C.HOUSE_PALMS.items():
        if cn not in placed:
            continue
        hx, hy, rot = C.HOUSES[cn]
        for (pc, dx, dy, prot, sc) in items:
            ox, oy = _rotxy(dx, dy, rot)
            x, y = hx + ox, hy + oy
            palm_add("palms:" + pc, x, y, ground_z(x, y), math.radians(prot), sc)
            palms.append(("palms:" + pc, x, y))
        fp = L.FOOTPRINTS.get(cn)
        if not fp or cn == "AST_Shed_A":
            continue
        x0, x1, y0, y1 = fp
        # bougainvillea against the side walls, sea grape / buttonwood at the corners
        for (x, y) in ((x0 - 0.6, (y0 + y1) / 2 + rs.uniform(-2, 2)), (x1 + 0.6, (y0 + y1) / 2 + rs.uniform(-2, 2))):
            L.inst("veg:AST_Bougainvillea_A", (x, y, ground_z(x, y) - 0.03), rs.uniform(0, 360), rs.uniform(0.9, 1.15), V,
                   cat="veg")
        for (x, y) in ((x0 - 2.5, y0 - 2.0), (x1 + 2.0, y1 + 2.5), (x1 + 3.0, y0 - 1.5)):
            spec = ["veg:AST_SeaGrape_A", "veg:AST_SeaGrape_B", "veg:AST_Buttonwood_A"][rs.integers(0, 3)]
            L.inst(spec, (x, y, ground_z(x, y) - 0.03), rs.uniform(0, 360), rs.uniform(0.85, 1.2), V, cat="veg")
    return palms


# --------------------------------------------------------------------------- palms
class PalmBucket:
    def __init__(self, coll):
        self.coll = coll
        self.d = {}

    def add(self, spec, x, y, z, rz, sc):
        self.d.setdefault(spec, []).append((x, y, z, rz, sc))

    def emit(self):
        n = 0
        for spec, rows in self.d.items():
            a = np.array(rows)
            L.gn_scatter("VEG_Palms_" + spec.split(":")[1].replace("AST_", ""), spec, a[:, :3], a[:, 3], a[:, 4],
                         self.coll, cat="palm")
            n += len(a)
        return n


def hub_palms(pb):
    palms = []
    for (pc, x, y, rot, sc) in C.PALMS:
        z = ground_z(x, y)
        if pc == "AST_Palm_Coco_E" and z < 0.35:
            L.log("WARNING leaning palm ground z %.2f (near the waterline)" % z)
        pb.add("palms:" + pc, x, y, z - 0.03, math.radians(rot), sc)
        palms.append(("palms:" + pc, x, y))
    return palms


# --------------------------------------------------------------------------- props
def hub_props():
    P = L.top_collection("PROPS_Hub")
    n = 0
    for (spec, x, y, rot, opt) in C.HUB_PROPS:
        key = spec.split(":")[0]
        if spec.endswith("AST_IceMachine"):
            free = _free_spot_by_shop(x, y, 0.80, 0.44)
            if free is None:
                L.log("ice machine dropped: the shop's own back-wall ICE chest / lamps occupy the spot")
                continue
            if free != x:
                L.log("ice machine moved %.1f m along the back wall (shop's new ICE chest)" % (free - x))
            x = free
        if "z" in opt:
            z = opt["z"]
            ground = False
        else:
            z = ground_z(x, y) + opt.get("dz", 0.0)
            ground = "dz" not in opt
        if key == "marine":
            # tinted marine set: real objects
            c, r = L.place_real("marine", spec.split(":")[1], P, (x, y, z), rot, cat="prop", ground=ground)
            ok = c is not None
        else:
            ok = L.inst(spec, (x, y, z), rot, 1.0, P, cat="prop", ground=ground) is not None
        n += ok
    # rope fence runs, bollards, parking stops
    for (x, y, rot) in C.FENCE_RUNS:
        L.inst("roadside:AST_Fence_Rope", (x, y, ground_z(x, y) - 0.02), rot, 1.0, P, cat="prop")
    rs = L.rng(41)
    b = C.BOLLARDS["lot_west"]
    for y in np.arange(b["y0"], b["y1"], b["step"]):
        x = b["x"]
        L.inst("roadside:AST_Bollard_Timber_" + "ABC"[rs.integers(0, 3)], (x, y, ground_z(x, y) - 0.05),
               rs.uniform(0, 360), 1.0, P, cat="prop")
    b = C.BOLLARDS["seawall_east"]
    for x in np.arange(b["x0"], b["x1"], b["step"]):
        y = b["y"]
        L.inst("roadside:AST_Bollard_Timber_" + "ABC"[rs.integers(0, 3)], (x, y, ground_z(x, y) - 0.05),
               rs.uniform(0, 360), 1.0, P, cat="prop")
    ps = C.PARKING_STOPS
    for x in np.arange(ps["x0"], ps["x1"] + 0.1, ps["step"]):
        y = ps["y"] + rs.uniform(-0.08, 0.08)
        L.inst("roadside:AST_ParkingStop", (x, y, ground_z(x, y) - 0.01), rs.uniform(-3, 3), 1.0, P, cat="prop")
    L.log("hub props: %d listed items placed" % n)


def _free_spot_by_shop(x, y, hx, hy, offsets=(0.0, 2.2, -2.2, 3.4, -3.4)):
    """x of the first footprint (half extents hx, hy) near (x, y) that no shop mesh intrudes (below 2.2 m)."""
    shop = bpy.data.collections.get("AST_Shop")
    if shop is None:
        return x
    bpy.context.view_layer.update()
    boxes = []
    g = ground_z(x, y)
    for ob in shop.all_objects:
        if ob.type != "MESH":
            continue
        mn, mx = L.world_bbox([ob])
        if mn[2] > g + 2.2 or (mx[0] - mn[0]) > 6.0 or (mx[1] - mn[1]) > 6.0:   # skip walls / big parts
            continue
        boxes.append((mn, mx, ob.name))
    for off in offsets:
        cx = x + off
        hit = [b[2] for b in boxes if b[0][0] < cx + hx and b[1][0] > cx - hx and b[0][1] < y + hy and b[1][1] > y - hy]
        if not hit:
            return cx
        L.log("ice machine spot x=%.1f blocked by %s" % (cx, hit[:4]))
    return None


# --------------------------------------------------------------------------- boats
def _shore_y(x, y_land, y_water):
    ys = np.linspace(y_land, y_water, 400)
    z = L.H(np.full_like(ys, x), ys)
    wet = np.nonzero(z < 0.0)[0]
    return float(ys[wet[0]]) if len(wet) else None


def boats():
    M = L.top_collection("MARINE")
    placed = {}
    for (cn, x, y, z, rot, pitch) in C.BOATS:
        if cn == "AST_Dinghy":
            x = C.DINGHY_X
            ys = _shore_y(x, 50.0, 80.0)
            if ys is None:
                continue
            y = ys - 0.6
            z = max(0.0, ground_z(x, y)) - 0.05
        c, r = L.place_real("marine", cn, M, (x, y, z), rot, pitch, cat="boat", ground=False,
                            flags=("water",) if cn != "AST_Dinghy" else ())
        if c:
            placed[cn] = (c, r)
    # trailer skiff (linked copy)
    if C.SKIFF_TRAILER_DUP and "AST_Skiff" in placed:
        tr = next((t for t in C.HUB_PROPS if t[0].endswith("AST_BoatTrailer")), None)
        if tr:
            _, tx, ty, trot, _ = tr
            ox, oy = _rotxy(-1.0, 0.0, trot)
            x, y = tx + ox, ty + oy
            L.dup_real(*placed["AST_Skiff"], M, "Trailer", (x, y, ground_z(tx, ty) + 0.73 + 0.19), trot, 0.0,
                       cat="boat", flags=("trailer",))
        mx, my, mrot = C.MOORED_SKIFF
        L.dup_real(*placed["AST_Skiff"], M, "Moored", (mx, my, 0.0), mrot, 0.0, cat="boat", flags=("water",))
        L.place_real("marine", "AST_MooringBall", M, (mx + 3.6 * math.cos(math.radians(mrot)),
                                                      my + 3.6 * math.sin(math.radians(mrot)), 0.0), 0.0, cat="boat",
                     flags=("water",))
    # centre-console under way in the channel: linked copy, own canvas tint + boot stripe, bow trimmed up
    u = C.CC_UNDERWAY
    if "AST_CenterConsole" in placed:
        nc, nr = L.dup_real(*placed["AST_CenterConsole"], M, "Underway", (u["x"], u["y"], u["dz"]), u["rot"],
                            u["pitch"], cat="boat", flags=("water",))
        stripe = None
        for ob in nc.all_objects:
            if ob.type != "MESH":
                continue
            if "Canvas" in ob.name:
                ob.color = (*u["canvas"], 1.0)
            for slot in ob.material_slots:
                if slot.material and slot.material.name.startswith("M_Marine_Boot_Stripe"):
                    if stripe is None:
                        stripe = slot.material.copy()
                        stripe.name = "M_Marine_Boot_Stripe_Underway"
                        _set_base_color(stripe, u["boot_stripe"])
                    slot.link = "OBJECT"
                    slot.material = stripe
        L.log("centre-console under way at (%.1f, %.1f), heading %.0f deg, trim %.1f deg" % (u["x"], u["y"], u["rot"], u["pitch"]))
    # kayaks: two on the rack, one on the beach for CAM_F
    rack = next((t for t in C.HUB_PROPS if t[0].endswith("AST_KayakRack")), None)
    kx, ky, krot, kp = C.KAYAK_BEACH
    kc, kr = L.place_real("marine", "AST_Kayak", M, (kx, ky, ground_z(kx, ky) + 0.06), krot, kp,
                          cat="boat", ground=False)
    if kc and rack:
        _, rx, ry, rrot, _ = rack
        g = ground_z(rx, ry)
        L.dup_real(kc, kr, M, "Rack1", (rx, ry, g + 0.66), rrot - 90.0 + 90.0, 0.0, cat="boat")
        L.dup_real(kc, kr, M, "Rack2", (rx, ry, g + 1.16), rrot - 90.0 + 92.0, 0.0, cat="boat")
    if kc:
        k = C.KAYAK_LANDING
        ys = _shore_y(k["x"], -25.0, -95.0)
        if ys is not None:
            y = ys + k["inland"]
            L.dup_real(kc, kr, M, "Landing", (k["x"], y, ground_z(k["x"], y) + 0.06), k["rot"], k["pitch"], cat="boat")
            L.log("kayak on the house landing at (%.1f, %.1f)" % (k["x"], y))
    return placed


def _set_base_color(mat, rgb):
    nt = mat.node_tree
    done = False
    for nd in nt.nodes:
        if nd.type == "RGB" and nd.outputs[0].is_linked:
            nd.outputs[0].default_value = (*rgb, 1.0)
            done = True
    if not done:
        for nd in nt.nodes:
            if nd.type == "BSDF_PRINCIPLED" and not nd.inputs["Base Color"].is_linked:
                nd.inputs["Base Color"].default_value = (*rgb, 1.0)
                done = True
    mat.diffuse_color = (*rgb, 1.0)
    return done


def channel_markers():
    M = L.top_collection("MARINE")
    cfg = C.CHANNEL_MARKERS
    path = np.array(cfg["path"])
    seg = np.diff(path, axis=0)
    segl = np.hypot(seg[:, 0], seg[:, 1])
    cum = np.concatenate([[0], np.cumsum(segl)])
    n = 0
    for t in cfg["stations"]:
        s = t * cum[-1]
        i = min(np.searchsorted(cum, s) - 1, len(seg) - 1)
        i = max(i, 0)
        u = (s - cum[i]) / segl[i]
        p = path[i] + seg[i] * u
        d = seg[i] / segl[i]
        nrm = np.array([-d[1], d[0]])         # left of travel (outbound) = north-west side
        # red right returning: inbound travel is opposite, so red goes on the outbound-left side
        for spec, side in (("AST_ChannelMarker_Red", 1.0), ("AST_ChannelMarker_Green", -1.0)):
            q = p + nrm * cfg["offset"] * side
            rot = math.degrees(math.atan2(d[1], d[0]))
            c, r = L.place_real("marine", spec, M, (q[0], q[1], 0.0), rot, cat="marker", flags=("water",))
            n += c is not None
            if c is not None and spec == "AST_ChannelMarker_Red":
                pass
    L.log("channel markers: %d" % n)


# --------------------------------------------------------------------------- utilities
def utilities():
    U = L.top_collection("UTIL")
    cfg = C.POLES
    poles = []
    pole_xy = []
    order = []
    xs = list(np.arange(cfg["home_x"][0], cfg["home_x"][1] + 0.1, cfg["land_step"]))
    for i, x in enumerate(xs):
        order.append(("land", x, i))
    x = cfg["water_x0"]
    while x < cfg["far_x"][0] - 20:
        order.append(("water", x, 0))
        x += cfg["water_step"]
    for i, x in enumerate(np.arange(cfg["far_x"][0], cfg["far_x"][1] + 0.1, cfg["land_step"])):
        order.append(("land", x, i + 1))
    for kind, x, i in order:
        if kind == "water":
            y = cfg["water_y"]
            g = ground_z(x, y)
            if g > -0.3:
                kind, y = "land", cfg["land_y"]
        else:
            y = cfg["land_y"]
            g = ground_z(x, y)
            if g < 0.1:
                kind, y = "water", cfg["water_y"]
                g = ground_z(x, y)
        if kind == "water":
            ob = L.inst("roadside:AST_UtilityPole_Water", (x, y, 0.0), 0.0, 1.0, U, cat="pole", ground=False,
                        flags=("water",))
        else:
            v = "ABC"[i % 3]
            ob = L.inst("roadside:AST_UtilityPole_" + v, (x, y, g - 0.05), 0.0, 1.0, U, cat="pole")
        if ob is not None:
            poles.append(ob)
            pole_xy.append((x, y))
    bpy.context.view_layer.update()
    try:
        import wires
        W = L.sub_collection("UTIL_Wires", U)
        # split the line where it leaves the modelled land (> 1.3 km)
        wires.make_wires(poles, W, sag=cfg["sag"], seed=cfg["seed"], segments=36, keys=wires.KEYS,
                         lashing=True, name="Wire")
        L.log("utility poles: %d, wires made" % len(poles))
    except Exception as e:
        import traceback
        traceback.print_exc()
        L.log("WIRES FAILED:", e)
    # signs
    for (cn, x, y, rot) in C.SIGNS:
        L.inst("roadside:" + cn, (x, y, ground_z(x, y) - 0.05), rot, 1.0, U, cat="sign")
    d = C.DELINEATORS
    for (x0, x1) in d["x_ranges"]:
        for x in np.arange(x0, x1 + 0.1, d["step"]):
            for side, rot in ((-1, 90.0), (1, -90.0)):
                y = side * d["y"]
                g = ground_z(x, y)
                L.inst("roadside:AST_Delineator", (x, y, g - 0.05), rot, 1.0, U, cat="sign")
    return pole_xy


# --------------------------------------------------------------------------- street lights
def _streetlight_variant(tag, rgb):
    """Copy of the AST_StreetLight source with its own lamp colour (emissive copy + light colour)."""
    name = "AST_StreetLight_" + tag
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    base = L.src("roadside:AST_StreetLight")
    if base is None:
        return None
    new = bpy.data.collections.new(name)
    L.link_child(L.top_collection("SRC_Library"), new)
    new.instance_offset = base.instance_offset
    mapping = {}
    mats = {}
    for ob in base.all_objects:
        c = ob.copy()
        if ob.type == "LIGHT":
            c.data = ob.data.copy()
            c.data.color = rgb
            sp = C.STREET_LIGHTS.get("spot")
            if sp and c.data.type == "SPOT":     # a clear, soft-edged pool on the ground under every head
                c.data.energy = sp["energy"]
                c.data["e0"] = sp["energy"]
                c.data.spot_size = math.radians(sp["size_deg"])
                c.data.spot_blend = sp["blend"]
                c.data.shadow_soft_size = sp["radius"]
        for slot in getattr(c, "material_slots", []):
            m = slot.material
            if m is not None and m.name.startswith("M_Emis_"):
                if m.name not in mats:
                    nm = m.copy()
                    nm.name = "M_Emis_Street" + tag
                    for nd in nm.node_tree.nodes:
                        if nd.type == "EMISSION":
                            nd.inputs["Color"].default_value = (*rgb, 1.0)
                    mats[m.name] = nm
                slot.link = "OBJECT"
                slot.material = mats[m.name]
        if ob.type == "LIGHT":            # lights stay in an LGT_ child so set_time can switch them
            lg = bpy.data.collections.get("LGT_StreetLight_" + tag)
            if lg is None:
                lg = bpy.data.collections.new("LGT_StreetLight_" + tag)
                new.children.link(lg)
            lg.objects.link(c)
        else:
            new.objects.link(c)
        mapping[ob] = c
    for ob, c in mapping.items():
        if ob.parent in mapping:
            c.parent = mapping[ob.parent]
    return new


def street_lights():
    """Highway street lights on the north side (home key, bridge barrier, far key approach)."""
    cfg = C.STREET_LIGHTS
    U = L.sub_collection("UTIL_StreetLights", L.top_collection("UTIL"))
    warm = _streetlight_variant("Warm", cfg["warm"])
    cool = _streetlight_variant("Cool", cfg["cool"])
    if warm is None:
        return 0
    busy = [(x, y) for (_c, x, y, _r) in C.SIGNS] + [tuple(C.ROADSIGN["loc"])]
    busy += [(t[1], t[2]) for t in C.HUB_PROPS if t[0].endswith("AST_StreetLight")]
    d = C.DELINEATORS
    for (x0, x1) in d["x_ranges"]:
        busy += [(x, d["y"]) for x in np.arange(x0, x1 + 0.1, d["step"])]
    busy = np.array(busy)
    n = 0
    k = 0
    for seg in ("home", "bridge", "far"):
        s = cfg[seg]
        for x in np.arange(s["x0"], s["x1"] + 0.1, s["step"]):
            y = s["y"]
            ok = None
            for off in (0.0, 5.0, -5.0, 8.0):
                if np.min(np.hypot(busy[:, 0] - (x + off), busy[:, 1] - y)) >= cfg["clear"]:
                    ok = x + off
                    break
            if ok is None:
                continue
            x = ok
            if seg == "bridge":
                z = float(common.road_z(x)) + s["dz"]
                ground, flags = False, ("deck",)
            else:
                z = ground_z(x, y) - 0.05
                ground, flags = True, ()
            k += 1
            spec = cool if (cool is not None and k % cfg["cool_every"] == 0) else warm
            L.inst(spec, (x, y, z), 180.0, 1.0, U, cat="pole", ground=ground, flags=flags)
            n += 1
    L.log("street lights: %d (warm %s, every %dth cool)" % (n, cfg["warm"], cfg["cool_every"]))
    return n


# --------------------------------------------------------------------------- viaduct planting
def viaduct_veg():
    V = L.top_collection("VEG_Viaduct")
    rs = L.rng(51)
    n = 0
    for ob in list(bpy.data.objects):
        if not ob.name.startswith("VEG_Viaduct_") or ob.type != "EMPTY":
            continue
        kind = str(ob.get("veg", "shrub"))
        p = ob.matrix_world.translation
        if kind == "grass":
            for _ in range(rs.integers(2, 5)):
                x, y = p.x + rs.normal(0, 0.35), p.y + rs.normal(0, 0.3)
                L.inst(["veg:AST_GrassTuft_C", "veg:AST_GrassTuft_D", "veg:AST_Shrub_Deck_B"][rs.integers(0, 3)],
                       (x, y, p.z), rs.uniform(0, 360), rs.uniform(0.8, 1.3), V, cat="veg", ground=False,
                       flags=("viaduct",))
                n += 1
        else:
            L.inst(["veg:AST_Shrub_Deck_A", "veg:AST_Buttonwood_B", "veg:AST_SeaGrape_B"][rs.integers(0, 3)],
                   (p.x, p.y, p.z - 0.05), rs.uniform(0, 360), rs.uniform(0.7, 1.0), V, cat="veg", ground=False,
                   flags=("viaduct",))
            L.inst("veg:AST_Shrub_Deck_B", (p.x + rs.normal(0, 0.6), p.y + rs.normal(0, 0.5), p.z), rs.uniform(0, 360),
                   rs.uniform(0.8, 1.2), V, cat="veg", ground=False, flags=("viaduct",))
            n += 2
    L.log("viaduct planting: %d" % n)


# --------------------------------------------------------------------------- cameras
def cameras():
    CAM = L.top_collection("CAMERAS")
    for (name, loc, target, lens, opt) in C.CAMERAS:
        x, y, z = loc
        if z < 0:
            z = max(ground_z(x, y), 0.0) + (-z)
        cd = bpy.data.cameras.get(name) or bpy.data.cameras.new(name)
        ob = bpy.data.objects.get(name) or bpy.data.objects.new(name, cd)
        if ob.name not in CAM.objects:
            CAM.objects.link(ob)
        cd.lens = lens
        cd.sensor_width = 36.0
        cd.clip_start = 0.1 if z < 60 else 1.0
        cd.clip_end = C.CLIP_END
        ob.location = (x, y, z)
        if target is None:
            ob.rotation_euler = (0.0, 0.0, 0.0)
        else:
            d = Vector(target) - Vector((x, y, z))
            ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        if "ortho_scale" in opt:
            cd.type = "ORTHO"
            cd.ortho_scale = opt["ortho_scale"]
            cd.clip_start = 1.0
        if "fstop" in opt:
            cd.dof.use_dof = True
            cd.dof.aperture_fstop = opt["fstop"]
            f = opt.get("focus")
            cd.dof.focus_distance = (Vector(f) - Vector((x, y, z))).length if f else 20.0
    bpy.context.scene.camera = bpy.data.objects.get("CAM_A_Aerial")
