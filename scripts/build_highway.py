"""Overseas highway + Heron Cut Bridge (SCENE_SPEC 4.1 / 4.2).

Builds, in world coordinates, collection AST_Highway with children
  AST_Road    land asphalt ribbons, bridge riding surface, pavement markers, W-beam guardrail
  AST_Bridge  segmental box girder, F-shape barriers, expansion joints, scuppers, 8 hammerhead
              piers + footings, bearings, abutments + wing walls, coral riprap (GN instances),
              timber fender systems, navigation lights, clearance gauges
renders previews/highway_*.png and saves assets/highway.blend.

Run:
  "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_highway.py"
Options after "--":  --views road,under,aerial,side,joint,footing,dusk   (default all)
                     --norender   (build + save only)      --verify   (internal: reopen check)
Modules: highway_geo.py (mesh helpers), highway_mats.py (materials), highway_parts.py (furniture).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math
import subprocess
import time

import bpy
import numpy as np

import common
import highway_geo as G
import highway_mats as HM

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
BLEND = common.ASSETS / "highway.blend"

# =========================================================================== parameters
SEED = 61
X_WEST, X_EAST = -700.0, 1300.0          # road extent
DENSE = (-230.0, 480.0)                  # 0.5 m stations here, 2 m elsewhere
ABUT_W, ABUT_E = 20.0, 340.0
NSPAN = 9
SPAN = (ABUT_E - ABUT_W) / NSPAN
XJ = [ABUT_W + SPAN * k for k in range(NSPAN + 1)]     # expansion joints (abutments + piers)
XP = XJ[1:-1]                                          # 8 piers
NAV_SPAN = (XJ[4], XJ[5])
LAND_HALF = 5.5            # asphalt half width on land
TOE = 5.6                  # barrier toe (riding surface half width on the bridge)
DECK_HALF = 6.0
BAR_H = 0.85
CROWN = 0.02
GD = 2.1                   # girder depth at centreline
JGAP = 0.05                # expansion joint gap
SEGS = 12                  # precast segments per span (~2.96 m)
APPROACH = 12.0            # approach slab / barrier-on-wing length behind each abutment
X_APP_W, X_APP_E = ABUT_W - APPROACH, ABUT_E + APPROACH   # 8.0, 352.0
WING_LEN = 12.5
FOOT_TOP, FOOT_BOT = 1.0, -8.5
FOOT_HX, FOOT_HY, FOOT_CH = 2.25, 3.5, 0.6     # 4.5 x 7.0 m, chamfer
COL_HX, COL_HY = 0.9, 1.5
CAP_HX, CAP_HY = 1.2, 3.3
BEAR_DX, BEAR_Y = 0.55, 2.0
BEAR_STACK = 0.14          # masonry plate + elastomer + sole plate
PED_MIN = 0.15
SEAT_FRONT = 1.4           # abutment seat projects this far in front of the joint
SCUPPER_OFF_N, SCUPPER_OFF_S = HM.SCUPPER_OFF_N, HM.SCUPPER_OFF_S
SCUPPER_PITCH = HM.SCUPPER_PITCH
MARKER_PITCH = 12.0

# girder half section (y, z below the centreline road top), CCW from soffit centre to deck top
GIRDER_HALF = [(0.0, -2.1), (2.5, -2.1), (2.55, -2.05), (3.2, -0.85), (3.6, -0.62), (5.81, -0.43),
               (5.81, -0.41), (5.84, -0.41), (5.84, -0.43), (5.97, -0.43), (6.0, -0.40), (6.0, -0.14),
               (5.98, -0.1196), (5.6, -0.112)]
# F-shape barrier, north side, (y, height above toe), CCW closed
BARRIER_N = [(5.6, -0.04), (6.003, -0.04), (6.003, 0.80), (5.992, 0.835), (5.967, 0.85), (5.83, 0.85),
             (5.803, 0.842), (5.79, 0.82), (5.731, 0.30), (5.722, 0.262), (5.707, 0.236), (5.612, 0.095),
             (5.603, 0.08), (5.6, 0.06), (5.6, 0.0)]


def rz(x):
    return common.road_z(x)


def top(x, y):
    return common.road_z(x) - CROWN * np.abs(y)


def tint(rng, s=0.035, w=0.012):
    v = rng.normal(0, s)
    ww = rng.normal(0, w)
    return (v + ww, v, v - ww * 1.2)


# =========================================================================== road surfaces
def road_stations(x0, x1):
    parts = []
    for a, b, st in ((-1e5, DENSE[0], 2.0), (DENSE[0], DENSE[1], 0.5), (DENSE[1], 1e5, 2.0)):
        lo, hi = max(x0, a), min(x1, b)
        if hi > lo:
            parts.append(G.stations(lo, hi, st))
    return np.unique(np.round(np.concatenate(parts), 5))


def build_land_road(coll, mat, rng):
    H = [5.25, 4.9, 4.4, 3.75, 3.55, 3.0, 2.7, 2.4, 1.8, 1.2, 0.9, 0.6, 0.12]
    lat_in = np.array(H + [0.0] + [-h for h in reversed(H)])
    rut = lambda y: -0.006 * sum(np.exp(-((np.abs(y) - c) / 0.3) ** 2) for c in (0.9, 2.7))
    droop = lambda y: -0.025 * common.smoothstep((np.abs(y) - 4.6) / 0.9)
    objs = []
    for name, x0, x1 in (("Road_Asphalt_West", X_WEST, X_APP_W), ("Road_Asphalt_East", X_APP_E, X_EAST)):
        xs = road_stations(x0, x1)
        edges = []
        for _ in range(2):
            n1, n2 = G.Noise1D(rng, 0.9), G.Noise1D(rng, 3.1)
            nb = G.Noise1D(rng, 2.6, 0.0, 1.0)
            e = LAND_HALF + 0.035 * n1(xs) + 0.05 * n2(xs) - 0.22 * common.smoothstep((nb(xs) - 0.78) / 0.2)
            edges.append(np.maximum(e, 5.33))
        en, es = edges
        wave = 0.008 * G.Noise1D(rng, 7.0)(xs)
        N = len(xs)
        Y = np.zeros((N, len(lat_in) + 4))
        Y[:, 0] = en + 0.06
        Y[:, 1] = en
        Y[:, 2:-2] = lat_in[None, :]
        Y[:, -2] = -es
        Y[:, -1] = -es - 0.06
        Z = top(xs[:, None], Y) + rut(Y) + droop(Y) + wave[:, None]
        Z[:, 0] = Z[:, 1] - 0.07
        Z[:, -1] = Z[:, -2] - 0.07
        mb = G.MB()
        mb.add(*G.loft_x(xs, Y, Z))
        objs.append(mb.build(name, coll, [mat]))
    return objs


def deck_pieces():
    p = [(X_APP_W, XJ[0] - JGAP / 2)]
    p += [(XJ[i] + JGAP / 2, XJ[i + 1] - JGAP / 2) for i in range(NSPAN)]
    p += [(XJ[-1] + JGAP / 2, X_APP_E)]
    return p


def build_deck_surface(coll, mat):
    lat = np.array([TOE, 5.3, 4.2, 3.0, 1.5, 0.0, -1.5, -3.0, -4.2, -5.3, -TOE])
    mb = G.MB()
    for a, b in deck_pieces():
        xs = G.stations(a, b, 0.5)
        Y = np.tile(lat, (len(xs), 1))
        mb.add(*G.loft_x(xs, Y, top(xs[:, None], Y)))
    return mb.build("Road_Deck_Surface", coll, [mat])


# =========================================================================== girder
def girder_profile():
    H = np.array(GIRDER_HALF)
    left = np.array([(-y, z) for (y, z) in H[:0:-1]])
    return np.concatenate([left, H])


def build_girder(coll, mat, rng):
    P = girder_profile()
    Nrm = G.profile_normals(P)
    M = len(P)
    mb = G.MB()
    for i in range(NSPAN):
        a, b = XJ[i] + JGAP / 2, XJ[i + 1] - JGAP / 2
        segL = (b - a) / SEGS
        joints = [a + segL * m for m in range(1, SEGS)]
        xs, flag = G.groove_stations(a, b, 1.0, joints, gw=0.012)
        inset = 0.016 * flag[:, None]
        Y = P[None, :, 0] - Nrm[None, :, 0] * inset
        Zr = P[None, :, 1] - Nrm[None, :, 1] * inset
        Z = rz(xs)[:, None] + Zr
        verts, faces = G.loft_x(xs, Y, Z)
        N = len(xs)
        # per-face segment tint (+ a span-level offset)
        span_t = np.array(tint(rng, 0.02, 0.006))
        seg_t = [np.array(tint(rng, 0.055, 0.014)) + span_t for _ in range(SEGS)]
        rows = np.repeat(np.arange(N - 1), M - 1)
        xm = 0.5 * (xs[rows] + xs[rows + 1])
        si = np.clip(((xm - a) / segL).astype(int), 0, SEGS - 1)
        ft = np.array([seg_t[s] for s in si])
        # end caps (ngons over the whole closed section)
        faces.append(tuple(range(M - 1, -1, -1)))
        faces.append(tuple(range((N - 1) * M, N * M)))
        ft = np.concatenate([ft, [seg_t[0], seg_t[-1]]])
        ay = np.abs(verts[:, 1])
        weep = (ay > 3.75).astype(float)
        dtop = rz(verts[:, 0]) - verts[:, 2]
        mb.add(verts, faces, pa=dict(hw_weep=weep, hw_dtop=dtop), fa=dict(hw_tint=ft))
    return mb.build("Bridge_Girder", coll, [mat])


# =========================================================================== barriers
def barrier_profile(side):
    P = np.array(BARRIER_N)
    if side < 0:
        P = np.array([(-y, h) for (y, h) in P[::-1]])
    return P


def barrier_pieces():
    p = [(X_APP_W, XJ[0] - 0.02, 4.0)]
    p += [(XJ[i] + 0.02, XJ[i + 1] - 0.02, SPAN / 6) for i in range(NSPAN)]
    p += [(XJ[-1] + 0.02, X_APP_E, 4.0)]
    return p


def build_barriers(coll, mat, rng):
    mb = G.MB()
    ch = 0.025
    for side in (1, -1):
        P = barrier_profile(side)
        M = len(P)
        Nrm = G.profile_normals(P, closed=True)
        cen = P.mean(0)
        dP = P - cen
        Ps = P - dP / np.linalg.norm(dP, axis=1, keepdims=True) * ch
        scuff = ((np.abs(P[:, 0]) < 5.95) & (P[:, 1] > -0.01)).astype(float)
        for a, b, pitch in barrier_pieces():
            grooves = list(np.arange(a + pitch, b - 1.0, pitch))
            xs, flag = G.groove_stations(a + ch, b - ch, 1.0, grooves, gw=0.01)
            inset = 0.012 * flag[:, None]
            Y = P[None, :, 0] - Nrm[None, :, 0] * inset
            Hh = P[None, :, 1] - Nrm[None, :, 1] * inset
            # chamfered end rings
            xs = np.concatenate([[a], xs, [b]])
            Y = np.vstack([Ps[:, 0], Y, Ps[:, 0]])
            Hh = np.vstack([Ps[:, 1], Hh, Ps[:, 1]])
            base = rz(xs) - CROWN * TOE
            Z = base[:, None] + Hh
            verts, faces = G.loft_x(xs, Y, Z, closed=True)
            N = len(xs)
            faces.append(tuple(range(M - 1, -1, -1)))
            faces.append(tuple(range((N - 1) * M, N * M)))
            hab = Hh.ravel()
            sc = np.tile(scuff, N)
            mb.add(verts, faces, pa=dict(hw_hab=hab, hw_scuff=sc), fa=dict(hw_tint=tint(rng, 0.025, 0.008)))
    return mb.build("Bridge_Barriers", coll, [mat])


# =========================================================================== expansion joints
def build_joints(coll, m_steel, m_rubber, m_galv):
    mb = G.MB()
    ys = np.array([TOE, 0.0, -TOE])
    for xj in XJ:
        z0 = rz(xj)
        t = z0 - CROWN * np.abs(ys)
        for s in (-1, 1):
            xa, xb = sorted((xj + s * JGAP / 2, xj + s * 0.22))
            prof = [(TOE, t[0] + 0.003), (0.0, t[1] + 0.003), (-TOE, t[2] + 0.003),
                    (-TOE, t[2] - 0.045), (0.0, t[1] - 0.045), (TOE, t[0] - 0.045)]
            mb.add(*G.extrude_x(prof, xa, xb), mat=0)
            # bolt heads
            for yb in np.arange(-5.35, 5.36, 0.3):
                zb = z0 - CROWN * abs(yb) + 0.003
                v, f = G.cylinder((xj + s * 0.15, yb, zb - 0.002), (xj + s * 0.15, yb, zb + 0.007), 0.017, 0.014, n=6)
                mb.add(v, f, mat=0)
        # neoprene gland: shallow V trough between the armour plates
        gx = [xj - JGAP / 2, xj, xj + JGAP / 2]
        gz = [-0.012, -0.034, -0.012]
        verts = [(gx[i], ys[j], t[j] + gz[i]) for j in range(3) for i in range(3)]
        faces = [(j * 3 + i, j * 3 + i + 1, (j + 1) * 3 + i + 1, (j + 1) * 3 + i) for j in range(2) for i in range(2)]
        mb.add(verts, faces, mat=1)
        # sliding cover plates over the barrier gap (traffic face + top), both sides
        for side in (1, -1):
            P = barrier_profile(side)
            Nrm = G.profile_normals(P, closed=True)
            sel = [k for k in range(len(P)) if abs(P[k, 0]) < 5.995 and P[k, 1] > 0.02]
            Q = np.concatenate([P[sel] + Nrm[sel] * 0.008, (P[sel] + Nrm[sel] * 0.002)[::-1]])
            Q[:, 1] += rz(xj) - CROWN * TOE
            if side < 0:
                Q = Q[::-1]
            mb.add(*G.extrude_x(Q, xj - 0.16, xj + 0.16), mat=2)
    return mb.build("Bridge_Expansion_Joints", coll, [m_steel, m_rubber, m_galv])


# =========================================================================== scuppers
def scupper_positions():
    out = []
    for i in range(NSPAN):
        for m in range(2):
            out.append((XJ[i] + SCUPPER_OFF_N + m * SCUPPER_PITCH, 1))
            out.append((XJ[i] + SCUPPER_OFF_S + m * SCUPPER_PITCH, -1))
    return out


def build_scuppers(coll, m_iron, m_hole, m_pipe):
    mb = G.MB()
    for x, s in scupper_positions():
        yc = s * 5.43
        zt = rz(x) - CROWN * 5.43
        hx, hy = 0.23, 0.15
        # dark hole under the bars
        v = [(x - hx, yc - hy, zt + 0.0015), (x + hx, yc - hy, zt + 0.0015), (x + hx, yc + hy, zt + 0.0015), (x - hx, yc + hy, zt + 0.0015)]
        mb.add(v, [(0, 1, 2, 3)], mat=1)
        # frame
        fw = 0.035
        for (x0, x1, y0, y1) in ((x - hx, x + hx, yc - hy, yc - hy + fw), (x - hx, x + hx, yc + hy - fw, yc + hy),
                                 (x - hx, x - hx + fw, yc - hy, yc + hy), (x + hx - fw, x + hx, yc - hy, yc + hy)):
            mb.add(*G.box(x0, x1, y0, y1, zt - 0.005, zt + 0.006), mat=0)
        for k in range(1, 8):
            xb = x - hx + 2 * hx * k / 8
            mb.add(*G.box(xb - 0.011, xb + 0.011, yc - hy, yc + hy, zt - 0.005, zt + 0.005), mat=0)
        # downspout below the wing
        v, f = G.cylinder((x, yc, rz(x) - 0.40), (x, s * 5.47, rz(x) - 0.98), 0.075, 0.075, n=10)
        mb.add(v, f, mat=2)
        v, f = G.cylinder((x, yc, rz(x) - 0.47), (x, yc, rz(x) - 0.52), 0.10, 0.10, n=10)   # collar
        mb.add(v, f, mat=2)
    return mb.build("Bridge_Scuppers", coll, [m_iron, m_hole, m_pipe])


# =========================================================================== piers / abutments
def _attrs(verts, ztop, leak, guano):
    verts = np.asarray(verts, float)
    return dict(hw_dtop=ztop - verts[:, 2], hw_leak=leak, hw_guano=guano)


def build_piers(coll, mat, rng):
    objs, bearings = [], []
    for k, xp in enumerate(XP, start=1):
        mb = G.MB()
        tt = tint(rng, 0.045, 0.014)
        leak = rng.uniform(0.35, 1.0)
        guano = rng.uniform(0.25, 1.0)
        zg = {sx: rz(xp + sx * BEAR_DX) - GD for sx in (-1, 1)}
        z_ct = min(zg.values()) - BEAR_STACK - PED_MIN
        avail = z_ct - FOOT_TOP
        cd = float(np.clip(avail - 0.55, 0.95, 1.55))
        fa = dict(hw_tint=tt)
        v, f = G.prism(G.chamfer_rect(xp, 0.0, FOOT_HX, FOOT_HY, FOOT_CH), FOOT_BOT, FOOT_TOP)
        mb.add(v, f, pa=_attrs(v, z_ct, leak * 0.5, guano), fa=fa)
        v, f = G.prism(G.chamfer_rect(xp, 0.0, COL_HX, COL_HY, 0.22), FOOT_TOP - 0.05, z_ct - cd + 0.2)
        mb.add(v, f, pa=_attrs(v, z_ct, leak, 0.0), fa=fa)
        zb = z_ct - cd
        prof = [(-COL_HY, zb), (COL_HY, zb), (CAP_HY, z_ct - 0.9), (CAP_HY, z_ct), (-CAP_HY, z_ct), (-CAP_HY, z_ct - 0.9)]
        v, f = G.extrude_x(prof, xp - CAP_HX, xp + CAP_HX, chamfer=0.03)
        mb.add(v, f, pa=_attrs(v, z_ct, leak, guano * 0.7), fa=fa)
        for sx in (-1, 1):
            xb = xp + sx * BEAR_DX
            for yb in (-BEAR_Y, BEAR_Y):
                zp = zg[sx] - BEAR_STACK
                v, f = G.box(xb - 0.42, xb + 0.42, yb - 0.42, yb + 0.42, z_ct - 0.02, zp)
                mb.add(v, f, pa=_attrs(v, z_ct, leak, 0.0), fa=fa)
                bearings.append((xb, yb, zp))
        obj = mb.build(f"Bridge_Pier_{k:02d}", coll, [mat])
        G.bevel(obj, 0.035, 2, 35)
        obj["pier_height_m"] = round(z_ct - FOOT_TOP, 2)
        objs.append(obj)
    return objs, bearings


def build_abutments(coll, mat, rng):
    objs, bearings = [], []
    for name, xa, s in (("Bridge_Abutment_W", ABUT_W, 1), ("Bridge_Abutment_E", ABUT_E, -1)):
        mb = G.MB()
        tt = tint(rng, 0.04, 0.012)
        fa = dict(hw_tint=tt)
        xb = xa + s * BEAR_DX
        zg = rz(xb) - GD
        seat_z = zg - BEAR_STACK - PED_MIN
        xf, xk = xa + s * SEAT_FRONT, xa - s * 1.2
        v, f = G.box(min(xf, xk), max(xf, xk), -6.8, 6.8, -0.8, seat_z)
        mb.add(v, f, pa=_attrs(v, seat_z, 0.6, 0.3), fa=fa)
        xw = xa - s * JGAP / 2
        v, f = G.box(min(xk, xw), max(xk, xw), -DECK_HALF, DECK_HALF, seat_z - 0.05, rz(xa) - 0.13)
        mb.add(v, f, pa=_attrs(v, seat_z, 0.6, 0.0), fa=fa)
        # cheek walls at the ends of the seat
        for sy in (-1, 1):
            v, f = G.box(min(xf, xw), max(xf, xw), sy * 6.1 - 0.35, sy * 6.1 + 0.35, seat_z - 0.05, seat_z + 1.1)
            v = np.asarray(v)
            mb.add(v, f, pa=_attrs(v, seat_z, 0.4, 0.2), fa=fa)
        # U wing walls under the approach barriers
        xe = xa - s * WING_LEN
        for sy in (-1, 1):
            y0, y1 = sorted((sy * TOE, sy * 6.1))
            x0, x1 = sorted((xw, xe))
            poly = G.rect((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2)
            z1 = [rz(px) - CROWN * TOE - 0.02 for px, py in poly]
            v, f = G.prism(poly, -0.6, z1)
            mb.add(v, f, pa=_attrs(v, seat_z, 0.0, 0.0), fa=fa)
        for yb in (-BEAR_Y, BEAR_Y):
            zp = zg - BEAR_STACK
            v, f = G.box(xb - 0.42, xb + 0.42, yb - 0.42, yb + 0.42, seat_z - 0.02, zp)
            mb.add(v, f, pa=_attrs(v, seat_z, 0.6, 0.0), fa=fa)
            bearings.append((xb, yb, zp))
        obj = mb.build(name, coll, [mat])
        G.bevel(obj, 0.035, 2, 35)
        objs.append(obj)
    return objs, bearings


def build_bearings(coll, bearings, m_rubber, m_steel):
    mb = G.MB()
    for (x, y, z) in bearings:
        mb.add(*G.box(x - 0.36, x + 0.36, y - 0.36, y + 0.36, z, z + 0.03), mat=1)
        z0, z1 = z + 0.03, z + 0.11
        h, bul = 0.30, 0.008
        ring = lambda r, zz: [(x - r, y - r, zz), (x + r, y - r, zz), (x + r, y + r, zz), (x - r, y + r, zz)]
        verts = ring(h, z0) + ring(h + bul, (z0 + z1) / 2) + ring(h, z1)
        faces = []
        for rr in range(2):
            for j in range(4):
                a, b = rr * 4 + j, rr * 4 + (j + 1) % 4
                faces.append((a, b, b + 4, a + 4))
        faces += [(8, 9, 10, 11), (3, 2, 1, 0)]
        mb.add(verts, faces, mat=0)
        mb.add(*G.box(x - 0.34, x + 0.34, y - 0.34, y + 0.34, z1, z1 + 0.03), mat=1)
    return mb.build("Bridge_Bearings", coll, [m_rubber, m_steel])


# =========================================================================== stats / previews
def tri_report(root):
    dg = bpy.context.evaluated_depsgraph_get()
    owners = {o.name for o in root.all_objects}
    per = {}
    cache = {}
    for inst in dg.object_instances:
        ob = inst.object
        if ob.type != "MESH":
            continue
        owner = inst.parent.original.name if inst.is_instance and inst.parent else ob.original.name
        if owner not in owners:
            continue
        me = ob.data
        key = (me.name, len(me.polygons))
        if key not in cache:
            lt = np.zeros(len(me.polygons), np.int32)
            me.polygons.foreach_get("loop_total", lt)
            cache[key] = int((lt - 2).sum())
        per[owner] = per.get(owner, 0) + cache[key]
    return per


def main():
    t0 = time.time()
    common.reset_scene()
    rng = np.random.default_rng(SEED)
    root = common.new_collection("AST_Highway")
    c_road = common.new_collection("AST_Road", root)
    c_br = common.new_collection("AST_Bridge", root)

    import highway_parts as HP
    C = sys.modules[__name__]

    # ---------------- materials
    m_asph = HM.road_material("M_Road_Asphalt", deck=False)
    m_deck = HM.road_material("M_Road_BridgeDeck", deck=True)
    m_conc = HM.derived_concrete("M_HW_Concrete", "Concrete_New")
    m_galv = common.get_material("Metal_Galvanized", color=(0.55, 0.56, 0.57), roughness=0.4, metallic=1.0)
    m_rust = common.get_material("Metal_Rust", color=(0.22, 0.11, 0.06), roughness=0.85)
    m_rub = common.get_material("Rubber", color=(0.03, 0.03, 0.03), roughness=0.75)
    m_coral = common.get_material("Coral_Rock", color=(0.45, 0.42, 0.36), roughness=0.95)
    m_wood = common.get_material("Wood_Pile", color=(0.25, 0.2, 0.15), roughness=0.85)
    m_paint = common.get_material("Metal_Painted", color=(0.3, 0.3, 0.3), roughness=0.5)
    m_hole = HM.simple("M_HW_DrainHole", (0.008, 0.008, 0.008), 0.9)
    mats = dict(asph=m_asph, deck=m_deck, conc=m_conc, galv=m_galv, rust=m_rust, rub=m_rub, coral=m_coral,
                wood=m_wood, paint=m_paint)
    print("[highway] library materials:", {k: ("placeholder" if m.get("placeholder") else "lib") for k, m in mats.items()
                                          if k not in ("asph", "deck", "conc")},
          "concrete source placeholder:", m_conc.get("source_is_placeholder"))

    # ---------------- road
    build_land_road(c_road, m_asph, rng)
    build_deck_surface(c_road, m_deck)
    HP.build_markers(C, c_road, rng)
    HP.build_guardrail(C, c_road, rng, mats)

    # ---------------- bridge
    build_girder(c_br, m_conc, rng)
    build_barriers(c_br, m_conc, rng)
    build_joints(c_br, HM.joint_steel(), m_rub, m_galv)
    build_scuppers(c_br, m_rust, m_hole, m_rust)
    piers, b1 = build_piers(c_br, m_conc, rng)
    abuts, b2 = build_abutments(c_br, m_conc, rng)
    build_bearings(c_br, b1 + b2, m_rub, m_galv)
    HP.build_riprap(C, c_br, rng, m_coral)
    HP.build_fenders(C, c_br, rng, mats)
    HP.build_nav_lights(C, c_br, mats)
    HP.build_gauges(C, c_br, rng)

    for o in root.all_objects:
        assert tuple(o.scale) == (1.0, 1.0, 1.0), o.name
    per = tri_report(root)
    total = sum(per.values())
    print("[highway] TRIANGLES total", total)
    for k in sorted(per, key=per.get, reverse=True):
        print(f"[highway]   {k:32s} {per[k]:8d}")
    print("[highway] pier heights:", {o.name: o["pier_height_m"] for o in piers})
    print(f"[highway] build {time.time() - t0:.1f}s")

    if "--norender" not in ARGS:
        views = None
        for a in ARGS:
            if a.startswith("--views"):
                views = ARGS[ARGS.index(a) + 1].split(",")
        HP.previews(C, views)
    common.save_blend(BLEND)
    with open(common.REPORTS / "highway_tris.txt", "w") as fh:
        fh.write(f"total {total}\n" + "".join(f"{k} {v}\n" for k, v in sorted(per.items())))
    print(f"[highway] done {time.time() - t0:.1f}s")
    if "--subverify" in ARGS:   # off by default: a nested Blender would wait for a second machine slot
        r = subprocess.run([bpy.app.binary_path, "-b", "--factory-startup", "--python", os.path.abspath(__file__),
                            "--", "--verify"], capture_output=True, text=True)
        out = [l for l in r.stdout.splitlines() if "VERIFY" in l]
        print("\n".join(out))
        if r.returncode != 0 or not any("VERIFY_OK" in l for l in out):
            print(r.stdout[-3000:], r.stderr[-3000:])
            raise SystemExit("verify failed")


def verify():
    bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    root = bpy.data.collections["AST_Highway"]
    kids = sorted(c.name for c in root.children)
    assert kids == ["AST_Bridge", "AST_Road"], kids
    n = len(root.all_objects)
    print("VERIFY collections", kids, "objects", n,
          "road", sorted(o.name for o in bpy.data.collections["AST_Road"].objects),
          "bridge objs", len(bpy.data.collections["AST_Bridge"].objects))
    per = tri_report(root)
    print("VERIFY triangles", sum(per.values()))
    print("VERIFY_OK")


try:
    verify() if "--verify" in ARGS else main()
except BaseException:
    import traceback
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
