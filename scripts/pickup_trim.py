"""Trim and lamps of the procedural pickup: grille, headlamps, signals, bumpers, tow hooks,
taillights, markers, mirrors, wipers, handles, side mouldings, cowl, antenna, plate, sticker."""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import pickup_body as B
import pickup_geo as G

D = {}
M = {}


def obj_bev(name, bm, mat, bev=0.004, segs=2, color=None, angle=30.0):
    o = G.bm_obj(name, bm, mat, color, angle=None)
    if bev:
        G.bevel(o, bev, segs, angle)
    G.bake(o, 35.0)
    return o


# --------------------------------------------------------------------------- front end
def front_end():
    xf = D["X_FRONT"]
    gx = xf - 0.008                       # grille surround front face
    zt, zb = 1.124, 0.672
    yo = 0.775
    # dark radiator support / cavity behind everything
    bm = bmesh.new()
    G.box(bm, (xf - 0.085, 0, 0.90), (0.02, 1.56, 0.50))
    G.bm_obj("Pickup_Radiator", bm, M["black"], None, angle=None)
    # grille surround (chrome-plated): top, bottom, end posts, two dividers
    bm = bmesh.new()
    d = 0.045
    for c, s in (((gx - d / 2, 0, zt - 0.013), (d, 2 * yo, 0.026)),
                 ((gx - d / 2, 0, zb + 0.014), (d, 2 * yo, 0.028)),
                 ((gx - d / 2, yo - 0.013, (zt + zb) / 2), (d, 0.026, zt - zb)),
                 ((gx - d / 2, -yo + 0.013, (zt + zb) / 2), (d, 0.026, zt - zb)),
                 ((gx - d / 2, 0.492, (zt + zb) / 2), (d, 0.022, zt - zb)),
                 ((gx - d / 2, -0.492, (zt + zb) / 2), (d, 0.022, zt - zb))):
        G.box(bm, c, s)
    obj_bev("Pickup_Grille_Surround", bm, M["chrome"], 0.004, 2)
    # centre bars (silver-painted plastic) with a black mesh behind
    bm = bmesh.new()
    nb = D["GRILLE_BARS"]
    for k in range(nb):
        z = zb + 0.05 + (zt - zb - 0.10) * k / (nb - 1)
        G.box(bm, (gx - 0.022, 0, z), (0.028, 0.96, 0.020))
    G.box(bm, (gx - 0.024, 0, (zt + zb) / 2), (0.026, 0.018, zt - zb - 0.04))
    o = obj_bev("Pickup_Grille_Bars", bm, M["plastic"], 0.004, 2, color=D["GRILLE_COLOR"])
    bm = bmesh.new()
    G.box(bm, (gx - 0.05, 0, (zt + zb) / 2), (0.006, 0.97, zt - zb - 0.02))
    G.bm_obj("Pickup_Grille_Mesh", bm, M["black"], None, angle=None)

    # lamp bays: bezel plates with holes for two stacked headlamps + amber signal
    yl = 0.6275
    lamps = []
    for s in (1, -1):
        lamps += [((s * yl, 1.036), 0.188, 0.104, "hl"), ((s * yl, 0.902), 0.188, 0.104, "hl"),
                  ((s * yl, 0.752), 0.196, 0.060, "am")]
    bm = bmesh.new()
    for s in (1, -1):
        G.box(bm, (gx - 0.008, s * yl, (zt + zb) / 2 - 0.004), (0.014, 0.236, zt - zb - 0.054))
    bez = obj_bev("Pickup_Headlamp_Bezel", bm, M["chrome"], 0.003, 2)
    cut = bmesh.new()
    for (cy, cz), w, h, kind in lamps:
        G.prism(cut, G.rrect(cy, cz, w + 0.008, h + 0.008, 0.018, 4), "X", gx - 0.05, gx + 0.05)
    G.boolean(bez, cut)
    # reflector cups (chrome) and lenses
    hl, am, cup = bmesh.new(), bmesh.new(), bmesh.new()
    for (cy, cz), w, h, kind in lamps:
        tgt = hl if kind == "hl" else am
        st = len(tgt.verts)
        G.prism(tgt, G.rrect(cy, cz, w, h, 0.016, 4), "X", gx - 0.030, gx - 0.012)
        # slight dome on the lens face
        for v in G.new_verts(tgt, st):
            if v.co.x > gx - 0.013:
                ry, rz = (v.co.y - cy) / (w / 2), (v.co.z - cz) / (h / 2)
                v.co.x += 0.004 * max(0.0, 1 - 0.6 * (ry * ry + rz * rz))
        G.prism(cup, G.rrect(cy, cz, w + 0.006, h + 0.006, 0.02, 4), "X", gx - 0.07, gx - 0.03)
    o = obj_bev("Pickup_Headlamp_Lens", hl, M["headlight"], 0.003, 2)
    o.visible_shadow = False
    o = obj_bev("Pickup_Signal_Lens", am, M["lens_amber"], 0.003, 2)
    o.visible_shadow = False
    G.bm_obj("Pickup_Headlamp_Bucket", cup, M["chrome"], None, angle=None)

    # lower valance and air dam behind the bumper
    bm = bmesh.new()
    G.box(bm, (xf - 0.05, 0, 0.56), (0.03, 1.58, 0.22))
    o = obj_bev("Pickup_Valance", bm, M["paint"], 0.006, 2, color=D["BODY_COLOR"])
    B.set_props(o, 1.0, 0.4, 1.3, 0.0)

    # side markers
    bm = bmesh.new()
    for s in (1, -1):
        y = s * (B.yout(0.88) + 0.002)
        G.box(bm, (2.25, y, 0.885), (0.075, 0.008, 0.034))
    o = obj_bev("Pickup_Marker_Front", bm, M["lens_amber"], 0.002, 1)
    bm = bmesh.new()
    for s in (1, -1):
        y = s * (B.yout(0.95) + 0.002)
        G.box(bm, (D["X_TAIL"] + 0.09, y, 0.95), (0.075, 0.008, 0.034))
    obj_bev("Pickup_Marker_Rear", bm, M["marker_red"], 0.002, 1)


def front_bumper():
    x, yh, R = D["X_BUMPER_F"] - 0.025, 0.86, 0.14
    path = []
    for k in range(8, -1, -1):
        a = math.radians(78 * k / 8)
        path.append((x - R + R * math.cos(a), -(yh + R * math.sin(a)), 0))
    for k in range(1, 12):
        path.append((x, -yh + 2 * yh * k / 12, 0))
    for k in range(0, 9):
        a = math.radians(78 * k / 8)
        path.append((x - R + R * math.cos(a), yh + R * math.sin(a), 0))
    prof = [(-0.11, 0.645), (-0.02, 0.66), (0.005, 0.655), (0.02, 0.632), (0.026, 0.60), (0.026, 0.49),
            (0.02, 0.462), (0.005, 0.44), (-0.02, 0.432), (-0.11, 0.44)]
    bm = bmesh.new()
    G.sweep(bm, path, prof)
    G.bm_obj("Pickup_Bumper_Front", bm, M["chrome"], None, angle=40)
    # brackets + tow hooks
    bm = bmesh.new()
    for s in (1, -1):
        G.box(bm, (x - 0.20, s * 0.45, 0.50), (0.30, 0.05, 0.10))
    G.bm_obj("Pickup_Bumper_Front_Brackets", bm, M["under"], None, angle=None)
    bm = bmesh.new()
    for s in (1, -1):
        y = s * 0.40
        G.tube(bm, [(2.30, y, 0.405), (2.47, y, 0.405), (2.545, y, 0.392), (2.585, y, 0.415),
                    (2.588, y, 0.452), (2.575, y, 0.47)], 0.012, 8)
    o = G.bm_obj("Pickup_TowHooks", bm, M["metal"], D["TOWHOOK_COLOR"], angle=40)


def rear_bumper():
    x, yh, R = D["X_BUMPER_R"] + 0.05, 0.88, 0.12
    path = []
    for k in range(8, -1, -1):
        a = math.radians(80 * k / 8)
        path.append((x + R - R * math.cos(a), yh + R * math.sin(a), 0))
    for k in range(1, 12):
        path.append((x, yh - 2 * yh * k / 12, 0))
    for k in range(0, 9):
        a = math.radians(80 * k / 8)
        path.append((x + R - R * math.cos(a), -(yh + R * math.sin(a)), 0))
    prof = [(-0.10, 0.585), (0.035, 0.585), (0.048, 0.577), (0.051, 0.562), (0.051, 0.402),
            (0.047, 0.387), (0.032, 0.38), (-0.10, 0.385)]
    bm = bmesh.new()
    G.sweep(bm, path, prof)
    G.bm_obj("Pickup_Bumper_Rear", bm, M["chrome"], None, angle=40)
    bm = bmesh.new()
    for s in (1, -1):
        G.box(bm, (x + 0.16, s * 0.45, 0.50), (0.26, 0.05, 0.09))
    G.bm_obj("Pickup_Bumper_Rear_Brackets", bm, M["under"], None, angle=None)
    # tow ball on the step
    bm = bmesh.new()
    G.cylinder(bm, (x - 0.02, 0, 0.585), (x - 0.02, 0, 0.62), 0.03, 16)
    G.cylinder(bm, (x - 0.02, 0, 0.62), (x - 0.02, 0, 0.645), 0.012, 12)
    st = len(bm.verts)
    G.revolve(bm, [(0.0, -0.025), (0.012, -0.022), (0.021, -0.013), (0.025, 0.0), (0.021, 0.013),
                   (0.012, 0.022), (0.0, 0.025)], 16, axis="Z")
    G.xform(bm, Matrix.Translation((x - 0.02, 0, 0.665)), st)
    G.bm_obj("Pickup_TowBall", bm, M["chrome"], None, angle=50)
    # licence plate (invented Florida-style number)
    px = x - 0.051 - 0.003
    bm = bmesh.new()
    G.box(bm, (px, 0, 0.483), (0.004, 0.305, 0.152))
    o = obj_bev("Pickup_Plate", bm, M["plate"], 0.003, 1)
    bm = bmesh.new()
    R3 = lambda tx, tz: Matrix(((0, 0, -1, tx), (-1, 0, 0, 0.0), (0, 1, 0, tz), (0, 0, 0, 1)))
    for txt, size, z in ((D["PLATE_TEXT"], 0.072, 0.478), ("FLORIDA", 0.022, 0.540), ("Little Heron Key", 0.016, 0.424)):
        me = G.text_mesh(txt, size, 0.0012)
        G.mesh_into_bm(bm, me, R3(px - 0.0028, z))
        bpy.data.meshes.remove(me)
    G.bm_obj("Pickup_Plate_Text", bm, M["plate_ink"], None, angle=30)
    # faded bumper sticker (UV mapped)
    bm = bmesh.new()
    sx = x - 0.051 - 0.0012
    y0, y1, z0, z1 = 0.32, 0.60, 0.452, 0.527
    vs = [bm.verts.new((sx, y, z)) for y, z in ((y1, z0), (y0, z0), (y0, z1), (y1, z1))]
    f = bm.faces.new(vs)
    uvl = bm.loops.layers.uv.new("UVMap")
    for loop in f.loops:
        y, z = loop.vert.co.y, loop.vert.co.z
        loop[uvl].uv = ((y1 - y) / (y1 - y0), (z - z0) / (z1 - z0))
    G.bm_obj("Pickup_Bumper_Sticker", bm, M["sticker"], None, angle=None)


def taillights():
    x1 = D["X_TAIL"]
    house, red, rev, inner = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    for s in (1, -1):
        G.box(house, (x1 - 0.006, s * 0.903, 0.94), (0.012, 0.15, 0.41))
        G.box(inner, (x1 - 0.0127, s * 0.903, 1.065), (0.0008, 0.13, 0.13))
        G.box(rev, (x1 - 0.018, s * 0.903, 0.802), (0.012, 0.13, 0.104))
        G.box(red, (x1 - 0.018, s * 0.903, 0.932), (0.012, 0.13, 0.128))
        if s > 0 or not D["CRACKED_TAIL"]:
            G.box(red, (x1 - 0.018, s * 0.903, 1.066), (0.012, 0.13, 0.128))
        else:
            # cracked upper lens: two shards with a missing chip
            y0, z0 = -0.968, 1.002
            crack = [(0.02, 0.128), (0.043, 0.097), (0.058, 0.088), (0.086, 0.052), (0.13, 0.024)]
            A = [crack[0], crack[1], (0.072, 0.104), (0.095, 0.060), crack[4], (0.13, 0.128)]
            Bp = [(0.0, 0.0), (0.13, 0.0), crack[4], crack[3], crack[2], crack[1], crack[0], (0.0, 0.128)]
            for poly, dx in ((A, 0.0025), (Bp, 0.0)):
                pp = [(y0 + a, z0 + b) for a, b in G.offset_poly(poly, -0.0008)]
                G.prism(red, pp, "X", x1 - 0.024 + dx, x1 - 0.012 + dx)
    obj_bev("Pickup_Taillight_Housing", house, M["chrome"], 0.003, 1)
    G.bm_obj("Pickup_Taillight_Inner", inner, M["black"], None, angle=None)
    o = obj_bev("Pickup_Taillight_Lens", red, M["taillight"], 0.002, 1)
    o.visible_shadow = False
    obj_bev("Pickup_Reverse_Lens", rev, M["lens_clear"], 0.002, 1)


# --------------------------------------------------------------------------- side details
def side_trim():
    z = 0.80
    segs = [(2.37, 2.10), (1.25, 1.135), (1.10, -0.035), (-0.07, -0.29), (-0.385, -1.235),
            (-2.115, -2.78)]
    prof = [(0.0, -0.0085), (0.004, -0.006), (0.0062, 0.0), (0.004, 0.006), (0.0, 0.0085)]
    bm = bmesh.new()
    for s in (1, -1):
        y = s * (B.yout(z) - 0.0005)
        for a, b in segs:
            xa, xb = (a, b) if s > 0 else (b, a)
            pts = [(xa + (xb - xa) * k / 6, y, z) for k in range(7)]
            if a > 2.2:   # follow the plan-view taper at the fender front
                pts = [(px, py - s * B.front_taper(px), pz) for px, py, pz in pts]
            G.sweep(bm, pts, prof)
    G.bm_obj("Pickup_Side_Moulding", bm, M["chrome"], None, angle=40)


def door_handles():
    ch, bl = bmesh.new(), bmesh.new()
    for s in (1, -1):
        y = s * B.yout(1.17)
        G.box(bl, (0.10, s * (abs(y) + 0.001), 1.168), (0.20, 0.004, 0.06))
        G.box(ch, (0.11, s * (abs(y) + 0.009), 1.172), (0.16, 0.012, 0.024))
        G.cylinder(ch, (0.245, s * abs(y), 1.17), (0.245, s * (abs(y) + 0.008), 1.17), 0.011, 12)
    obj_bev("Pickup_Door_Handles", ch, M["chrome"], 0.003, 2)
    G.bm_obj("Pickup_Door_Handle_Pads", bl, M["black"], None, angle=None)


def mirrors():
    arms, heads, glass = bmesh.new(), bmesh.new(), bmesh.new()
    for s in (1, -1):
        yd = s * 0.99
        ym = s * 1.165
        G.tube(arms, [(0.99, yd, 1.255), (0.985, s * 1.06, 1.30), (0.985, ym, 1.43)], 0.0085, 8)
        G.tube(arms, [(0.99, yd, 1.02), (0.985, s * 1.07, 1.06), (0.985, ym, 1.14)], 0.0085, 8)
        for z in (1.255, 1.02):
            G.box(arms, (0.99, s * 0.993, z), (0.05, 0.012, 0.04))
        G.box(heads, (0.99, ym, 1.285), (0.038, 0.165, 0.27))
        G.box(glass, (0.969, ym, 1.285), (0.004, 0.150, 0.255))
    obj_bev("Pickup_Mirror_Arms", arms, M["chrome"], 0.002, 1)
    obj_bev("Pickup_Mirror_Heads", heads, M["plastic"], 0.01, 3, color=(0.02, 0.02, 0.022))
    G.bm_obj("Pickup_Mirror_Glass", glass, M["chrome"], None, angle=None)


def wipers_and_cowl():
    O, u, v, _ = B.FR["ws"]
    n = u.cross(v).normalized()
    arm, blade = bmesh.new(), bmesh.new()
    for up_, vp_ in D["WIPER_PIVOTS"]:
        P = lambda a, b, c: O + u * a + v * b + n * c
        G.cylinder(arm, P(up_, vp_ - 0.01, -0.01), P(up_, vp_ - 0.01, 0.03), 0.014, 10)
        G.tube(arm, [P(up_, vp_ - 0.01, 0.03), P(up_ - 0.06, vp_ + 0.05, 0.022), P(up_ - 0.44, vp_ + 0.072, 0.013)],
               0.0055, 6)
        st = len(blade.verts)
        G.box(blade, (0, 0, 0), (0.42, 0.012, 0.016))
        Rm = Matrix((list(u) + [0], list(v) + [0], list(n) + [0], [0, 0, 0, 1])).transposed()
        c = P(up_ - 0.44, vp_ + 0.075, 0.009)
        G.xform(blade, Matrix.Translation(c) @ Rm, st)
    G.bm_obj("Pickup_Wiper_Arms", arm, M["plastic"], (0.015, 0.015, 0.017), angle=40)
    G.bm_obj("Pickup_Wiper_Blades", blade, M["rubber"], None, angle=None)
    # cowl louvre slats
    p0 = Vector((D["X_CAB_FRONT"], 0, 1.212))
    p1 = Vector((D["X_WS_BASE"], 0, D["Z_BELT"]))
    sdir = (p1 - p0).normalized()
    nc = Vector((-sdir.z, 0, sdir.x)) if sdir.x < 0 else Vector((sdir.z, 0, -sdir.x))
    if nc.z < 0:
        nc = -nc
    mid = (p0 + p1) * 0.5 + nc * 0.003
    bm = bmesh.new()
    Rs = Matrix((list(-sdir) + [0], [0, 1, 0, 0], list(nc) + [0], [0, 0, 0, 1])).transposed()
    for k in range(34):
        y = -0.66 + 1.32 * k / 33
        st = len(bm.verts)
        G.box(bm, (0, 0, 0), (0.055, 0.012, 0.005))
        G.xform(bm, Matrix.Translation(mid + Vector((0, y, 0))) @ Rs, st)
    G.bm_obj("Pickup_Cowl_Louvre", bm, M["black"], None, angle=None)


def antenna():
    x, y = 1.80, -0.93
    z0 = B.ztop(x)
    bm = bmesh.new()
    G.cylinder(bm, (x, y, z0 - 0.01), (x, y, z0 + 0.025), 0.011, 10, r1=0.008)
    tip = (x - 0.06, y, z0 + 0.80)
    pts = [(x + (tip[0] - x) * k / 6, y, z0 + 0.025 + (tip[2] - z0 - 0.025) * k / 6) for k in range(7)]
    G.tube(bm, pts, 0.003, 6, radii=[0.0035 - 0.002 * k / 6 for k in range(7)])
    G.bm_obj("Pickup_Antenna", bm, M["chrome"], None, angle=50)


def mud_flaps():
    bm = bmesh.new()
    for s in (1, -1):
        G.box(bm, (D["XR"] - 0.50, s * 0.86, 0.43), (0.008, 0.22, 0.30))
    o = obj_bev("Pickup_MudFlaps", bm, M["rubber"], 0.004, 1)


def build(d, m):
    D.update(d)
    M.update(m)
    front_end()
    front_bumper()
    rear_bumper()
    taillights()
    side_trim()
    door_handles()
    mirrors()
    wipers_and_cowl()
    antenna()
    mud_flaps()
