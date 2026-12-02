"""Cab interior (bench seat, dash, gauges, steering wheel, mirror, visors, dome lamp, rod,
tackle box) and the load in the bed (cooler, buckets, lobster-trap slat box, rope coil,
rods over the tailgate)."""
import math
import random

import bmesh
from mathutils import Matrix, Vector

import pickup_geo as G

D = {}
M = {}


def bev_obj(name, bm, mat, color=None, bev=0.01, segs=2, angle=30.0):
    o = G.bm_obj(name, bm, mat, color, angle=None)
    if bev:
        G.bevel(o, bev, segs, angle)
    G.bake(o, 35.0)
    return o


# --------------------------------------------------------------------------- interior
def interior():
    bm = bmesh.new()
    G.box(bm, (0.42, 0, 0.572), (1.34, 1.86, 0.026))
    G.box(bm, (0.74, 0, 0.625), (0.60, 0.36, 0.10))
    bev_obj("Pickup_Cab_Floor", bm, M["rubber"], None, 0.02, 2)

    seat = D["SEAT_COLOR"]
    cush, back = bmesh.new(), bmesh.new()
    n = 8
    for k in range(n):
        y = -0.80 + 1.60 * (k + 0.5) / n
        G.box(cush, (0.24, y, 0.885), (0.44, 1.60 / n - 0.006, 0.13))
        st = len(back.verts)
        G.box(back, (-0.065, 0, 0.29), (0.13, 1.60 / n - 0.006, 0.58))
        G.xform(back, Matrix.Translation((0.03, y, 0.93)) @ Matrix.Rotation(math.radians(-14), 4, "Y"), st)
    o = bev_obj("Pickup_Seat_Cushion", cush, M["vinyl"], seat, 0.03, 3)
    o = bev_obj("Pickup_Seat_Back", back, M["vinyl"], seat, 0.03, 3)
    bm = bmesh.new()
    G.box(bm, (0.24, 0, 0.72), (0.40, 1.56, 0.20))
    G.bm_obj("Pickup_Seat_Base", bm, M["black"], None, angle=None)

    dash = D["DASH_COLOR"]
    bm = bmesh.new()
    G.box(bm, (0.87, 0, 1.08), (0.34, 1.86, 0.24))
    G.box(bm, (0.885, 0, 1.195), (0.33, 1.84, 0.03))
    G.box(bm, (0.715, 0.42, 1.10), (0.05, 0.50, 0.16))
    bev_obj("Pickup_Dash", bm, M["plastic"], dash, 0.012, 2)
    bm = bmesh.new()
    for y, r in ((0.30, 0.056), (0.54, 0.056), (0.42, 0.03)):
        G.cylinder(bm, (0.69, y, 1.10 if r > 0.04 else 1.045), (0.688, y, 1.10 if r > 0.04 else 1.045), r, 20)
    G.bm_obj("Pickup_Gauges", bm, M["gauge"], None, angle=None)
    bm = bmesh.new()
    G.box(bm, (0.70, 0.0, 1.06), (0.02, 0.18, 0.05))
    G.bm_obj("Pickup_Radio", bm, M["chrome"], None, angle=None)

    # steering wheel + column
    C = Vector((0.57, 0.42, 1.10))
    d = Vector((0.883, 0, -0.469)).normalized()
    e1 = Vector((0, 1, 0))
    e2 = d.cross(e1).normalized()
    sw = bmesh.new()
    rim = [C + 0.19 * (math.cos(2 * math.pi * k / 40) * e1 + math.sin(2 * math.pi * k / 40) * e2) for k in range(40)]
    G.tube(sw, rim, 0.015, 8, closed=True)
    for a in (0.0, math.pi, 1.5 * math.pi):
        G.tube(sw, [C, C + 0.185 * (math.cos(a) * e1 + math.sin(a) * e2)], 0.012, 6)
    G.cylinder(sw, C - d * 0.02, C + d * 0.05, 0.05, 16)
    G.cylinder(sw, C + d * 0.05, C + d * 0.42, 0.026, 12)
    G.bm_obj("Pickup_Steering_Wheel", sw, M["plastic"], (0.03, 0.026, 0.022), angle=40)

    # rear-view mirror, visors, dome lamp
    bm = bmesh.new()
    G.box(bm, (0.585, 0, 1.70), (0.03, 0.24, 0.07))
    G.tube(bm, [(0.59, 0, 1.73), (0.61, 0, 1.76)], 0.007, 6)
    bev_obj("Pickup_Inner_Mirror", bm, M["black"], None, 0.008, 2)
    bm = bmesh.new()
    for s in (1, -1):
        G.box(bm, (0.47, s * 0.32, 1.762), (0.16, 0.42, 0.012))
    bev_obj("Pickup_Visors", bm, M["vinyl"], (0.30, 0.26, 0.20), 0.005, 2)
    bm = bmesh.new()
    G.box(bm, (-0.04, 0, 1.789), (0.14, 0.07, 0.012))
    o = bev_obj("Pickup_Dome_Lamp", bm, M["dome"], None, 0.004, 2)
    o.visible_shadow = False

    # rod lying on the dash, tackle box on the passenger seat
    rod(Vector((0.96, -0.80, 1.222)), Vector((0.80, 0.80, 1.226)), 1.62, "Pickup_Dash_Rod", sag=0.0)
    bm = bmesh.new()
    G.box(bm, (0.26, -0.45, 1.03), (0.36, 0.20, 0.16))
    tb = bev_obj("Pickup_TackleBox", bm, M["plastic"], D["TACKLE_COLOR"], 0.012, 2)
    bm = bmesh.new()
    G.box(bm, (0.26, -0.45, 1.118), (0.365, 0.205, 0.02))
    G.tube(bm, [(0.16, -0.45, 1.128), (0.18, -0.45, 1.16), (0.34, -0.45, 1.16), (0.36, -0.45, 1.128)], 0.008, 6)
    bev_obj("Pickup_TackleBox_Lid", bm, M["plastic"], (0.05, 0.07, 0.06), 0.005, 2)


# --------------------------------------------------------------------------- rod helper
def rod(butt, tip, length, name, sag=0.05):
    d = (tip - butt).normalized()
    pts, radii = [], []
    nseg = 24
    for k in range(nseg + 1):
        t = k / nseg
        p = butt + d * (length * t)
        p.z -= sag * t * t
        pts.append(p)
        radii.append(0.0095 * (1 - t) + 0.0022 * t)
    bm = bmesh.new()
    G.tube(bm, pts, 0.008, 8, radii=radii)
    G.bm_obj(name, bm, M["plastic"], D["ROD_COLOR"], angle=40)
    # grip, reel
    side = d.cross(Vector((0, 0, 1)))
    if side.length < 1e-3:
        side = Vector((0, 1, 0))
    side.normalize()
    down = side.cross(d).normalized()
    if down.z > 0:
        down = -down
    bm = bmesh.new()
    G.tube(bm, [butt, butt + d * 0.36], 0.0135, 10)
    G.bm_obj(name + "_Grip", bm, M["black"], None, angle=40)
    bm = bmesh.new()
    rp = butt + d * 0.45
    G.cylinder(bm, rp, rp + down * 0.055, 0.006, 8)
    G.cylinder(bm, rp + down * 0.055 - d * 0.03, rp + down * 0.055 + d * 0.03, 0.026, 14)
    G.cylinder(bm, rp + down * 0.055 + d * 0.03, rp + down * 0.055 + d * 0.06, 0.031, 16, r1=0.024)
    G.box_m(bm, Matrix.Translation(rp + down * 0.055 + side * 0.04), (0.012, 0.05, 0.012))
    G.bm_obj(name + "_Reel", bm, M["galv"], None, angle=40)


# --------------------------------------------------------------------------- bed load
def bucket(name, c, color):
    bm = bmesh.new()
    prof = [(0.0, 0.0), (0.135, 0.0), (0.138, 0.012), (0.143, 0.12), (0.147, 0.124), (0.146, 0.13),
            (0.150, 0.29), (0.156, 0.295), (0.155, 0.302), (0.158, 0.335), (0.163, 0.34), (0.163, 0.358),
            (0.155, 0.37), (0.147, 0.37), (0.142, 0.36), (0.128, 0.016), (0.0, 0.016)]
    G.revolve(bm, prof, 40, axis="Z")
    G.xform(bm, Matrix.Translation(c))
    o = G.bm_obj(name, bm, M["plastic"], color, angle=40)
    bm = bmesh.new()
    pts = []
    for k in range(17):
        a = math.pi * k / 16
        pts.append((c[0] + 0.155 * math.cos(a) * 0.15, c[1] + 0.162 * math.cos(a), c[2] + 0.345 + 0.04 * math.sin(a)))
    G.tube(bm, pts, 0.0028, 6)
    G.bm_obj(name + "_Handle", bm, M["galv"], None, angle=50)
    return o


def lobster_trap(x0, x1, y0, y1, z0):
    rnd = random.Random(D["SEED"] + 7)
    h = 0.40
    wood = bmesh.new()

    def slat(c, s, rot=0.0):
        st = len(wood.verts)
        G.box(wood, (0, 0, 0), s)
        G.xform(wood, Matrix.Translation(c) @ Matrix.Rotation(rot, 4, "X"), st)

    for k in range(3):                                         # runners
        y = y0 + 0.03 + (y1 - y0 - 0.06) * k / 2
        slat(((x0 + x1) / 2, y, z0 + 0.02), (x1 - x0, 0.045, 0.04))
    for k in range(6):                                         # long sides
        z = z0 + 0.06 + (h - 0.08) * k / 5
        for y in (y0 + 0.008, y1 - 0.008):
            slat(((x0 + x1) / 2 + rnd.uniform(-0.01, 0.01), y, z), (x1 - x0 - 0.02, 0.016, 0.042),
                 rnd.uniform(-0.03, 0.03))
        for x in (x0 + 0.008, x1 - 0.008):                    # ends
            st = len(wood.verts)
            G.box(wood, (x, (y0 + y1) / 2 + rnd.uniform(-0.01, 0.01), z), (0.016, y1 - y0 - 0.03, 0.042))
    for k in range(8):                                         # top
        y = y0 + 0.04 + (y1 - y0 - 0.08) * k / 7
        slat(((x0 + x1) / 2, y, z0 + h - 0.008), (x1 - x0, 0.045, 0.016), rnd.uniform(-0.02, 0.02))
    for x in (x0 + 0.02, x1 - 0.02):                           # corner posts
        for y in (y0 + 0.02, y1 - 0.02):
            G.box(wood, (x, y, z0 + h / 2), (0.035, 0.035, h - 0.02))
    G.bm_obj("Pickup_Trap_Slats", wood, M["wood"], None, angle=None)
    bm = bmesh.new()
    G.box(bm, ((x0 + x1) / 2, (y0 + y1) / 2, z0 + 0.06), (x1 - x0 - 0.06, y1 - y0 - 0.06, 0.04))
    G.bm_obj("Pickup_Trap_Ballast", bm, M["concrete"], None, angle=None)
    bm = bmesh.new()
    G.tube(bm, [(x1 - 0.05, y0 + 0.1, z0 + h), (x1 - 0.1, (y0 + y1) / 2, z0 + h + 0.03), (x1 - 0.05, y1 - 0.1, z0 + h)],
           0.006, 6)
    G.bm_obj("Pickup_Trap_Bridle", bm, M["rope"], None, angle=50)


def rope_coil(c, z0):
    rnd = random.Random(D["SEED"] + 3)
    pts = []
    turns, layers = 5, 3
    nper = 26
    phase = [rnd.uniform(0, 6.28) for _ in range(6)]
    for L in range(layers):
        for k in range(turns * nper):
            t = k / nper
            a = 2 * math.pi * t
            r = 0.17 + 0.018 * math.sin(a * 1.0 + phase[L]) + 0.012 * math.sin(3 * a + phase[L + 3]) - 0.006 * (k / (turns * nper))
            z = z0 + 0.013 + L * 0.022 + 0.004 * math.sin(2 * a + phase[L])
            pts.append(Vector((c[0] + r * math.cos(a), c[1] + r * math.sin(a), z)))
    # loose tail trailing over the floor
    last = pts[-1]
    for k in range(1, 12):
        pts.append(Vector((last.x - 0.03 * k, last.y - 0.012 * k + 0.004 * math.sin(k), z0 + 0.012 + max(0.0, 0.06 - 0.008 * k))))
    bm = bmesh.new()
    G.tube(bm, pts, 0.011, 6)
    G.bm_obj("Pickup_Rope_Coil", bm, M["rope"], None, angle=50)


def bed_load():
    fz = D["BED_FLOOR"] + 0.011
    # white marine cooler
    cx, cy = -0.70, 0.43
    bm = bmesh.new()
    G.box(bm, (cx, cy, fz + 0.19), (0.42, 0.70, 0.38))
    bev_obj("Pickup_Cooler", bm, M["plastic"], D["COOLER_COLOR"], 0.03, 3)
    bm = bmesh.new()
    G.box(bm, (cx, cy, fz + 0.405), (0.44, 0.72, 0.05))
    bev_obj("Pickup_Cooler_Lid", bm, M["plastic"], D["COOLER_COLOR"], 0.02, 3)
    bm = bmesh.new()
    for s in (1, -1):
        y = cy + s * 0.355
        G.tube(bm, [(cx + 0.09, y, fz + 0.30), (cx + 0.06, y + s * 0.03, fz + 0.27), (cx - 0.06, y + s * 0.03, fz + 0.27),
                    (cx - 0.09, y, fz + 0.30)], 0.007, 6)
    for y in (cy - 0.2, cy + 0.2):
        G.box(bm, (cx - 0.213, y, fz + 0.36), (0.012, 0.05, 0.04))
    G.bm_obj("Pickup_Cooler_Handles", bm, M["black"], None, angle=40)
    bucket("Pickup_Bucket_A", (-1.08, 0.25, fz), D["BUCKET_COLORS"][0])
    bucket("Pickup_Bucket_B", (-1.00, -0.25, fz), D["BUCKET_COLORS"][1])
    lobster_trap(-2.45, -1.85, -0.52, 0.36, fz)
    rope_coil((-2.53, 0.58), fz)
    # two rods lying on the cooler lid, over the trap, tips poking out past the tailgate
    for y0, y1, nm in ((0.16, 0.02, "Pickup_Bed_Rod_A"), (0.30, 0.46, "Pickup_Bed_Rod_B")):
        butt = Vector((-0.62, y0, fz + 0.43 + 0.012))
        tip = Vector((-0.62 - 2.4, y1, fz + 0.43 + 0.13))
        rod(butt, tip, 2.4, nm, sag=0.06)


def build(d, m):
    D.update(d)
    M.update(m)
    interior()
    bed_load()
