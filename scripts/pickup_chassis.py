"""Wheels (treaded, contact-flattened tyres, white steel wheels, dog-dish caps), frame,
suspension, axle, drivetrain, exhaust, fuel tank, and the spare in the bed."""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import pickup_geo as G

D = {}
M = {}


def sstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def merge(dst, src, Mx, mirror=False):
    """Copy bmesh src into dst transformed by Mx (optionally mirrored in local Y first)."""
    tmp = src.copy()
    if mirror:
        bmesh.ops.scale(tmp, vec=(1, -1, 1), verts=tmp.verts)
        bmesh.ops.reverse_faces(tmp, faces=tmp.faces)
    bmesh.ops.transform(tmp, matrix=Mx, verts=tmp.verts)
    me = bpy.data.meshes.new("_m")
    tmp.to_mesh(me)
    tmp.free()
    dst.from_mesh(me)
    bpy.data.meshes.remove(me)


# --------------------------------------------------------------------------- tyre
def _cyl(r, th, w):
    return Vector((r * math.sin(th), w, r * math.cos(th)))


def tyre_bm(flatten=True):
    R = D["TYRE_R"]
    Rb = R - 0.013
    half = [(0.200, 0.098), (0.212, 0.109), (0.222, 0.117), (0.236, 0.1225), (0.266, 0.131), (0.296, 0.1345),
            (0.326, 0.133), (0.350, 0.128), (0.366, 0.121), (0.375, 0.112), (Rb, 0.100), (Rb, 0.07),
            (Rb, 0.035)]
    prof = [(r, -w) for r, w in half] + [(Rb, 0.0)] + [(r, w) for r, w in reversed(half)]
    bm = bmesh.new()
    G.revolve(bm, prof, D["TYRE_SEG"], axis="Y")
    base_tab = [(0.0, Rb), (0.100, Rb), (0.112, 0.375), (0.121, 0.366), (0.128, 0.350)]
    rbase = lambda w: G.lerp_table(base_tab, abs(w)) - 0.002
    rtop = lambda w: R - 0.75 * max(0.0, abs(w) - 0.094)

    P = D["TREAD_PITCHES"]
    p = 2 * math.pi / P
    for i in range(P):
        for sg in (1, -1):
            th0 = i * p + (0.5 * p if sg < 0 else 0.0)
            for (w0, w1, a0, a1, skew, nw) in ((0.008, 0.050, 0.0, 0.56, 0.22, 2),
                                               (0.060, 0.127, 0.30, 0.96, -0.10, 4)):
                Ta, Tb, Ba, Bb = [], [], [], []
                for k in range(nw + 1):
                    w = w0 + (w1 - w0) * k / nw
                    sh = skew * p * k / nw
                    for th, Lt, Lb in ((th0 + a0 * p + sh, Ta, Ba), (th0 + a1 * p + sh, Tb, Bb)):
                        Lt.append(bm.verts.new(_cyl(rtop(w), th, sg * w)))
                        Lb.append(bm.verts.new(_cyl(rbase(w), th, sg * w)))
                faces = []
                for k in range(nw):
                    faces.append(bm.faces.new((Ta[k], Tb[k], Tb[k + 1], Ta[k + 1])))
                    faces.append(bm.faces.new((Ba[k], Ta[k], Ta[k + 1], Ba[k + 1])))
                    faces.append(bm.faces.new((Tb[k], Bb[k], Bb[k + 1], Tb[k + 1])))
                faces.append(bm.faces.new((Ba[0], Bb[0], Tb[0], Ta[0])))
                faces.append(bm.faces.new((Ta[nw], Tb[nw], Bb[nw], Ba[nw])))
                # orient outward: top face normal must point away from the axle
                f = faces[0]
                f.normal_update()
                c = f.calc_center_median()
                if f.normal.dot(Vector((c.x, 0, c.z))) < 0:
                    bmesh.ops.reverse_faces(bm, faces=faces)
    if flatten:
        zc = D["AXLE_Z"]
        for v in bm.verts:
            if v.co.z < -zc:
                v.co.z = -zc
            if v.co.z < -0.29 and abs(v.co.y) > 0.085:
                v.co.y *= 1.0 + 0.06 * sstep((-v.co.z - 0.29) / (zc - 0.29))
    return bm


def wheel_bm():
    rim = [(0.160, -0.098), (0.192, -0.100), (0.204, -0.104), (0.207, -0.098), (0.201, -0.092), (0.192, -0.088),
           (0.190, -0.05), (0.168, -0.030), (0.168, 0.040), (0.190, 0.060), (0.192, 0.088), (0.201, 0.092),
           (0.207, 0.098), (0.204, 0.104), (0.192, 0.100), (0.186, 0.096)]
    n = D["WHEEL_SEG"]
    bm = bmesh.new()
    G.revolve(bm, rim, n, axis="Y")
    disc = [(0.176, 0.046), (0.168, 0.050), (0.155, 0.055), (0.115, 0.060), (0.100, 0.062), (0.080, 0.068),
            (0.065, 0.075), (0.050, 0.078), (0.0, 0.078)]
    st = len(bm.faces)
    rings = G.revolve(bm, disc, n, axis="Y")
    bm.faces.ensure_lookup_table()
    disc_faces = list(bm.faces[st:])
    # 8 slots cut between disc rings 2 (r .155) and 3 (r .115); revolve makes faces ring-pair by ring-pair
    slots = D["WHEEL_SLOTS"]
    per = n // slots
    kill = [disc_faces[2 * n + k] for k in range(n) if (k % per) < int(per * 0.58)]
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    dfs = [f for f in disc_faces if f.is_valid]
    bmesh.ops.solidify(bm, geom=dfs, thickness=0.004)
    return bm


def hubcap_bm():
    bm = bmesh.new()
    G.revolve(bm, [(0.0, 0.112), (0.04, 0.111), (0.08, 0.106), (0.105, 0.098), (0.118, 0.088),
                   (0.125, 0.076), (0.127, 0.066), (0.124, 0.062)], 48, axis="Y")
    return bm


def drum_bm():
    bm = bmesh.new()
    G.revolve(bm, [(0.0, -0.02), (0.14, -0.02), (0.15, -0.03), (0.15, -0.10), (0.06, -0.10)], 32, axis="Y")
    return bm


def wheels():
    tb, wb, hb, db = tyre_bm(True), wheel_bm(), hubcap_bm(), drum_bm()
    T, W, H, Dr = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    st = math.radians(D["STEER_DEG"])
    for (x, y, steer) in ((D["XF"], D["TRACK_HALF_F"], st), (D["XF"], -D["TRACK_HALF_F"], st),
                          (D["XR"], D["TRACK_HALF_R"], 0.0), (D["XR"], -D["TRACK_HALF_R"], 0.0)):
        Mx = Matrix.Translation((x, y, D["AXLE_Z"])) @ Matrix.Rotation(steer, 4, "Z")
        mir = y < 0
        for src, dst in ((tb, T), (wb, W), (hb, H), (db, Dr)):
            merge(dst, src, Mx, mir)
    G.bm_obj("Pickup_Tyres", T, M["tyre"], None, angle=40)
    o = G.bm_obj("Pickup_Wheels", W, M["metal"], D["WHEEL_COLOR"], angle=40)
    G.bm_obj("Pickup_Hubcaps", H, M["chrome"], None, angle=50)
    G.bm_obj("Pickup_Brakes", Dr, M["rust"], None, angle=40)
    # spare, upright against the bed front wall, leaning back a little
    sp = bmesh.new()
    spw = bmesh.new()
    R = D["TYRE_R"]
    lean = math.radians(7)
    cx = D["X_BED_FRONT"] - 0.05 - 0.135 - R * math.sin(lean) - 0.003
    Rm = Matrix(((0, -1, 0, 0), (1, 0, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)))
    Mx = Matrix.Translation((cx, D["SPARE_Y"], D["BED_FLOOR"] + 0.03 + R * math.cos(lean))) @ \
        Matrix.Rotation(lean, 4, "Y") @ Rm
    tbs = tyre_bm(False)
    merge(sp, tbs, Mx)
    tbs.free()
    merge(spw, wb, Mx)
    merge(spw, hb, Mx)
    G.bm_obj("Pickup_Spare_Tyre", sp, M["tyre"], None, angle=40)
    o = G.bm_obj("Pickup_Spare_Wheel", spw, M["metal"], D["WHEEL_COLOR"], angle=40)
    for b in (tb, wb, hb, db):
        b.free()


# --------------------------------------------------------------------------- frame + running gear
def rail_z(x):
    if x > -0.90:
        return 0.46
    if x < -1.30:
        return 0.58
    return 0.46 + 0.12 * sstep((-0.90 - x) / 0.40)


def chassis():
    fr = bmesh.new()
    prof = [(0.03, -0.085), (0.03, 0.085), (-0.03, 0.085), (-0.03, 0.075), (0.022, 0.075), (0.022, -0.075),
            (-0.03, -0.075), (-0.03, -0.085)]
    xs = [2.40 - (2.40 + 2.80) * k / 40 for k in range(41)]
    for s in (1, -1):
        pr = prof if s > 0 else [(-a, b) for a, b in prof][::-1]
        G.sweep(fr, [(x, s * 0.45, rail_z(x)) for x in xs], pr)
    for x in (2.30, 0.85, -0.55, -1.15, -2.25, -2.72):
        G.box(fr, (x, 0, rail_z(x)), (0.07, 0.86, 0.09))
    G.box(fr, (D["XF"], 0, 0.40), (0.24, 0.90, 0.10))                 # front suspension crossmember
    G.box(fr, (0.40, 0, 0.555), (1.40, 1.90, 0.01))                   # cab floor pan
    G.box(fr, (0.40, 0, 0.60), (1.30, 0.34, 0.09))                    # transmission tunnel
    for s in (1, -1):
        G.box(fr, (0.40, s * 0.97, 0.515), (1.38, 0.05, 0.05))      # rocker sills
    G.bm_obj("Pickup_Frame", fr, M["under"], None, angle=40)

    # engine, bellhousing, transmission, oil pan
    en = bmesh.new()
    G.box(en, (1.75, 0, 0.77), (0.80, 0.60, 0.42))
    G.box(en, (1.80, 0, 0.48), (0.60, 0.44, 0.16))
    G.cylinder(en, (1.35, 0, 0.62), (1.10, 0, 0.60), 0.24, 16, r1=0.16)
    G.cylinder(en, (1.10, 0, 0.60), (0.40, 0, 0.50), 0.14, 14, r1=0.08)
    G.box(en, (2.28, 0, 0.82), (0.05, 0.70, 0.45))                    # radiator core
    G.bm_obj("Pickup_Engine", en, M["under"], None, angle=40)

    # front suspension
    fs, coil = bmesh.new(), bmesh.new()
    xf = D["XF"]
    for s in (1, -1):
        bj = (xf, s * 0.70, 0.30)
        G.tube(fs, [(xf - 0.16, s * 0.40, 0.36), bj], 0.018, 8)
        G.tube(fs, [(xf + 0.17, s * 0.40, 0.36), bj], 0.018, 8)
        uj = (xf, s * 0.66, 0.55)
        G.tube(fs, [(xf - 0.10, s * 0.47, 0.58), uj], 0.014, 8)
        G.tube(fs, [(xf + 0.10, s * 0.47, 0.58), uj], 0.014, 8)
        G.box(fs, (xf, s * 0.71, 0.425), (0.07, 0.045, 0.27))
        G.cylinder(fs, (xf + 0.02, s * 0.53, 0.34), (xf + 0.02, s * 0.53, 0.60), 0.022, 10)
        pts = []
        turns, r0 = 5.5, 0.072
        for k in range(89):
            t = k / 88
            a = 2 * math.pi * turns * t
            pts.append((xf + 0.02 + r0 * math.cos(a), s * 0.53 + r0 * math.sin(a), 0.33 + 0.26 * t))
        G.tube(coil, pts, 0.011, 6)
    G.tube(fs, [(2.0, 0.64, 0.32), (2.24, 0.50, 0.40), (2.24, -0.50, 0.40), (2.0, -0.64, 0.32)], 0.012, 8)
    G.tube(fs, [(xf - 0.15, 0.70, 0.37), (xf - 0.15, -0.70, 0.37)], 0.013, 8)
    G.box(fs, (2.06, 0.40, 0.55), (0.14, 0.12, 0.12))
    G.bm_obj("Pickup_Front_Suspension", fs, M["under"], None, angle=40)

    # rear axle, diff, leaf springs
    ra = bmesh.new()
    xr, az = D["XR"], D["AXLE_Z"]
    G.cylinder(ra, (xr, -0.76, az), (xr, 0.76, az), 0.040, 14)
    G.cylinder(ra, (xr, -0.32, az), (xr, 0.42, az), 0.052, 14)
    st = len(ra.verts)
    G.revolve(ra, [(0.0, -0.125), (0.06, -0.112), (0.10, -0.08), (0.125, -0.03), (0.13, 0.0), (0.125, 0.04),
                   (0.10, 0.085), (0.06, 0.11), (0.0, 0.12)], 20, axis="X")
    G.xform(ra, Matrix.Translation((xr, 0.06, az - 0.01)), st)
    G.cylinder(ra, (xr - 0.10, 0.06, az - 0.01), (xr - 0.135, 0.06, az - 0.01), 0.115, 20)
    G.cylinder(ra, (xr + 0.10, 0.06, az - 0.005), (xr + 0.24, 0.06, az + 0.005), 0.065, 14, r1=0.042)
    G.bm_obj("Pickup_Rear_Axle", ra, M["under"], None, angle=40)
    sp = bmesh.new()
    leaf = [(-0.0045, -0.032), (0.0045, -0.032), (0.0045, 0.032), (-0.0045, 0.032)]
    for s in (1, -1):
        y = s * 0.49
        for i, L in enumerate((1.40, 1.18, 0.95, 0.70, 0.46)):
            pts = [(xr + L / 2 * (2 * k / 16 - 1), y, 0.305 + 0.18 * (L / 2 * (2 * k / 16 - 1)) ** 2 - i * 0.0095)
                   for k in range(17)]
            G.sweep(sp, pts, leaf, up=(0, 1, 0))
        for ex in (xr + 0.70, xr - 0.70):
            G.cylinder(sp, (ex, y - 0.035, 0.40), (ex, y + 0.035, 0.40), 0.02, 10)
        G.box(sp, (xr + 0.70, y, 0.47), (0.06, 0.05, 0.14))           # front hanger
        G.box(sp, (xr - 0.73, y, 0.47), (0.03, 0.08, 0.15))           # shackle
        G.box(sp, (xr, y, az - 0.06), (0.10, 0.08, 0.03))             # spring pad
        for dx in (-0.04, 0.04):
            G.tube(sp, [(xr + dx, y - 0.04, 0.29), (xr + dx, y - 0.045, az + 0.03), (xr + dx, y, az + 0.05),
                        (xr + dx, y + 0.045, az + 0.03), (xr + dx, y + 0.04, 0.29)], 0.007, 6)
        G.cylinder(sp, (xr - 0.12, y + s * 0.04, 0.33), (xr - 0.02, y + s * 0.02, 0.58), 0.022, 10)  # shock
    G.bm_obj("Pickup_Leaf_Springs", sp, M["rust"], None, angle=40)

    # driveshaft
    ds = bmesh.new()
    G.cylinder(ds, (0.40, 0, 0.50), (xr + 0.25, 0.06, az + 0.005), 0.038, 14)
    G.bm_obj("Pickup_Driveshaft", ds, M["under"], None, angle=40)

    # exhaust
    ex = bmesh.new()
    G.tube(ex, [(1.85, -0.36, 0.70), (1.62, -0.34, 0.48), (1.40, -0.31, 0.41), (1.10, -0.30, 0.39),
                (0.25, -0.30, 0.37)], 0.026, 10)
    G.cylinder(ex, (0.22, -0.30, 0.37), (-0.62, -0.30, 0.37), 0.095, 16)
    G.tube(ex, [(-0.60, -0.30, 0.37), (-0.95, -0.40, 0.38), (-1.20, -0.59, 0.47), (-1.45, -0.59, 0.53),
                (-1.90, -0.59, 0.53), (-2.10, -0.62, 0.45), (-2.22, -0.70, 0.40), (-2.28, -0.77, 0.37)], 0.026,
           10, cap=False)
    G.bm_obj("Pickup_Exhaust", ex, M["rust"], None, angle=40)

    # fuel tank
    ft = bmesh.new()
    G.box(ft, (-0.80, 0.65, 0.50), (0.50, 0.28, 0.22))
    o = G.bm_obj("Pickup_Fuel_Tank", ft, M["under"], None, angle=None)
    G.bevel(o, 0.02, 2, 30)
    G.bake(o, 35)


def build(d, m):
    D.update(d)
    M.update(m)
    wheels()
    chassis()
