"""Spun-concrete distribution poles (land variants A/B/C) and the over-water pole on a pile cluster.

Pole-local convention (same on every variant, see reports/roadside.md):
  origin = pole base centre (ground; for the water pole the waterline, with the pole base on the
  pile cap at z = WATER_CAP_TOP); conductors run along local +-X (place poles along the line with the
  line direction = local X); crossarm spans local Y; road/"front" side = +Y.
  Attachment empties WIRE_phaseA/B/C, WIRE_neutral, WIRE_comm (+ '.<variant>' suffix; the base name
  before the first '.' is identical on all variants, and each carries a custom prop 'wire_point').
"""
import math
import random

import bpy
from mathutils import Matrix, Vector

import common
import rs_geo as G
import rs_lum
import rs_mats

# ----------------------------------------------------------------------------- parameters
POLE_H = 12.0          # above base
POLE_EMBED = 0.35      # modelled below base (hides the ground seam)
R_BASE = 0.175
R_TOP = 0.105
ARM_Z = 11.25          # crossarm centre height
ARM_LEN = 3.05
ARM_W, ARM_H = 0.089, 0.114
PHASE_Y = 1.30         # outer insulators at y = -1.30 (A) and +1.30 (C)
NEUTRAL_Z = 9.0
COMM_Z = 6.4
LIGHT_ARM_Z = 8.2
TAG_Z = 1.85
WATER_CAP_TOP = 1.5
WATER_PILE_BOTTOM = -8.0
LEAN = {'A': (0.0, 0.0), 'B': (0.7, 90.0), 'C': (1.1, 270.0), 'W': (0.45, 180.0)}  # deg, toward bearing (deg from +X)


def r_at(z):
    return R_BASE + (R_TOP - R_BASE) * max(0.0, min(z, POLE_H)) / POLE_H


def surf(z, az_deg, off=0.0):
    """Point on the pole surface at height z, azimuth (deg from +X toward +Y), offset outward."""
    a = math.radians(az_deg)
    r = r_at(z) + off
    return Vector((r * math.cos(a), r * math.sin(a), z))


# ----------------------------------------------------------------------------- parts

def shaft(mb, mat, rng, z0=-POLE_EMBED):
    prof = []
    nz = 28
    for i in range(nz + 1):
        z = z0 + (POLE_H - 0.03 - z0) * i / nz
        prof.append((r_at(z) + rng.uniform(-0.0015, 0.0015), z))
    rt = r_at(POLE_H)
    prof += [(rt * 0.97, POLE_H - 0.005), (rt * 0.85, POLE_H + 0.012), (rt * 0.5, POLE_H + 0.022), (0.002, POLE_H + 0.026)]
    mb.add(G.lathe(prof, 32, True, True), mat)


def holes(mb, mat, skip):
    """Pre-cast through-holes of the spun pole: dark discs flush on the surface."""
    for az in (0.0, 90.0, 180.0, 270.0):
        z = 4.9
        while z < 11.9:
            if not any(abs(z - s) < 0.13 for s in skip):
                M = Matrix.Translation(surf(z, az, 0.0012)) @ G.R('Z', az) @ G.R('Y', 90)
                mb.add(G.disc(0.012, 8), mat, M)
            z += 0.305


def through_bolt(mbS, mat, z, az, length=None, washer=0.05):
    """Horizontal bolt through the pole along azimuth az with square washers + nuts both sides."""
    r = r_at(z)
    L = length if length is not None else 2 * r + 0.10
    a = math.radians(az)
    d = Vector((math.cos(a), math.sin(a), 0))
    p0 = Vector((0, 0, z)) - d * (L / 2)
    p1 = Vector((0, 0, z)) + d * (L / 2)
    mbS.add(G.cyl_between(p0, p1, 0.008, 8), mat)
    for sgn in (-1, 1):
        c = Vector((0, 0, z)) + d * sgn * (r + 0.004)
        M, _ = G.align_z(c, c + d * sgn)
        mbS.add(G.box(washer, washer, 0.006, (0, 0, 0.003)), mat, M)
        mbS.add(G.cyl(0.014, 0.014, 0.014, 6, 0.006), mat, M)


def pin_insulator(mbP, mbS, base, mat_p, mat_s, mat_tie):
    """Porcelain pin insulator (two sheds, top groove) on a galvanised pin. base = pin collar top.
    Returns the conductor attachment point (top groove, conductor centre)."""
    M = Matrix.Translation(base)
    mbS.add(G.cyl(0.02, 0.016, 0.05, 10, -0.03), mat_s, M)
    prof = [(0.018, 0.035), (0.05, 0.014), (0.068, 0.012), (0.074, 0.02), (0.07, 0.03), (0.05, 0.055),
            (0.06, 0.066), (0.062, 0.074), (0.042, 0.096), (0.036, 0.11), (0.032, 0.118), (0.037, 0.126),
            (0.038, 0.134), (0.03, 0.142), (0.032, 0.15), (0.02, 0.158), (0.001, 0.16)]
    mbP.add(G.lathe(prof, 20, True, True), mat_p, M)
    mbS.add(G.torus(0.034, 0.0035, 16, 5), mat_tie, M @ G.T(0, 0, 0.122))
    return base + Vector((0, 0, 0.152 + 0.009))


def crossarm_obj(name, coll, mat, rng):
    """Timber crossarm: own object, local Z along the arm so Wood_Pile grain runs along it."""
    mb = G.MB()
    w, h = ARM_W, ARM_H
    # slightly irregular sawn timber, cut ends with a chamfer
    prof = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    mb.add(G.prism(prof, -ARM_LEN / 2, ARM_LEN / 2), mat)
    # a split/check along the top (thin dark groove simulated by a sliver)
    ob = mb.obj(name, coll, bevel=0.008, bevel_seg=2)
    return ob


def place_crossarm(ob):
    x = r_at(ARM_Z) + ARM_W / 2
    ob.matrix_world = Matrix.Translation((x, 0, ARM_Z)) @ G.R('X', -90) @ G.R('Z', 0)


def steel_crossarm(mbS, mat):
    """Galvanised steel channel arm (variant B)."""
    x = r_at(ARM_Z) + 0.05
    prof = [(-0.05, -0.05), (0.05, -0.05), (0.05, -0.044), (-0.044, -0.044), (-0.044, 0.044), (0.05, 0.044),
            (0.05, 0.05), (-0.05, 0.05)]
    M = Matrix.Translation((x, 0, ARM_Z)) @ G.R('X', -90)
    mbS.add(G.prism(prof, -ARM_LEN / 2, ARM_LEN / 2), mat, M)
    for y in (-ARM_LEN / 2, ARM_LEN / 2):   # end caps
        mbS.add(G.box(0.1, 0.006, 0.1, (x, y, ARM_Z)), mat)


def arm_hardware(mbS, mbP, mat_s, mat_p, mat_tie, steel=False):
    pts = {}
    x = r_at(ARM_Z) + (0.05 if steel else ARM_W / 2)
    top = ARM_Z + (0.05 if steel else ARM_H / 2)
    through_bolt(mbS, mat_s, ARM_Z, 0.0, 2 * r_at(ARM_Z) + ARM_W + 0.08)
    # flat braces: arm (y = +-0.72) down to the pole 0.6 m below
    for sgn in (-1, 1):
        a = Vector((x - 0.01, sgn * 0.72, ARM_Z - ARM_H / 2 - 0.004))
        b = Vector((r_at(ARM_Z - 0.62) + 0.01, sgn * 0.02, ARM_Z - 0.62))
        M, L = G.align_z(b, a)
        mbS.add(G.box(0.006, 0.04, L, (0.0, 0.0, L / 2)), mat_s, M)
        mbS.add(G.cyl_between(a + Vector((-0.06, 0, 0)), a + Vector((0.06, 0, 0)), 0.007, 6), mat_s)
    through_bolt(mbS, mat_s, ARM_Z - 0.62, 0.0)
    for key, y in (('phaseA', -PHASE_Y), ('phaseC', PHASE_Y)):
        pts[key] = pin_insulator(mbP, mbS, Vector((x, y, top + 0.028)), mat_p, mat_s, mat_tie)
        mbS.add(G.cyl(0.02, 0.02, 0.012, 8, 0.0), mat_s, Matrix.Translation((x, y, top)))
    # pole-top pin bracket for phase B
    zt = POLE_H
    mbS.add(G.box(0.012, 0.07, 0.45, (r_at(zt - 0.25) + 0.006, 0, zt - 0.2)), mat_s)
    mbS.add(G.box(0.10, 0.07, 0.012, (r_at(zt) * 0.4 + 0.02, 0, zt + 0.03)), mat_s)
    through_bolt(mbS, mat_s, zt - 0.32, 0.0)
    pts['phaseB'] = pin_insulator(mbP, mbS, Vector((0.0, 0.0, zt + 0.066)), mat_p, mat_s, mat_tie)
    return pts


def neutral_spool(mbS, mbP, mat_s, mat_p):
    z = NEUTRAL_Z
    r = r_at(z)
    through_bolt(mbS, mat_s, z, 90.0)
    # clevis: two plates projecting toward -Y, spool between them (vertical axis)
    yc = -(r + 0.11)
    for dz in (-0.05, 0.05):
        mbS.add(G.box(0.05, 0.14, 0.006, (0, -(r + 0.07), z + dz)), mat_s)
    mbS.add(G.box(0.07, 0.008, 0.12, (0, -(r + 0.004), z)), mat_s)
    mbS.add(G.cyl(0.006, 0.006, 0.12, 6, z - 0.06), mat_s, Matrix.Translation((0, yc, 0)))
    prof = [(0.036, z - 0.045), (0.038, z - 0.04), (0.028, z - 0.02), (0.024, z), (0.028, z + 0.02), (0.038, z + 0.04),
            (0.036, z + 0.045)]
    mbP.add(G.lathe(prof, 16, True, True), mat_p, Matrix.Translation((0, yc, 0)))
    return Vector((0, yc - 0.024 - 0.007, z))


def comm_bracket(mbS, mat_s):
    z = COMM_Z
    r = r_at(z)
    through_bolt(mbS, mat_s, z, 90.0)
    # extension bracket + suspension clamp
    mbS.add(G.box(0.05, 0.16, 0.012, (0, -(r + 0.08), z + 0.03)), mat_s)
    mbS.add(G.box(0.07, 0.008, 0.1, (0, -(r + 0.004), z + 0.01)), mat_s)
    mbS.add(G.box(0.04, 0.035, 0.05, (0, -(r + 0.15), z + 0.005)), mat_s)
    return Vector((0, -(r + 0.15), z - 0.005))


def ground_wire(mbC, mbS, mat_c, mat_s, z_bottom=0.0, az=150.0):
    pts = [surf(POLE_H + 0.03, az, 0.004)]
    z = POLE_H - 0.3
    while z > z_bottom:
        pts.append(surf(z, az, 0.004))
        z -= 0.5
    pts.append(surf(z_bottom - 0.05, az, 0.004))
    mbC.add(G.tube(pts, 0.0028, 6, True), mat_c)
    # moulding over the lower 2.4 m
    prof = [(0.0, -0.016), (0.012, -0.012), (0.018, 0.0), (0.012, 0.012), (0.0, 0.016)]
    a = math.radians(az)
    out = Vector((math.cos(a), math.sin(a), 0))
    side = Vector((-math.sin(a), math.cos(a), 0))
    v, f = [], []
    segs = 6
    for i in range(segs + 1):
        zz = z_bottom - 0.05 + (2.45 * i / segs)
        c = surf(zz, az, 0.0)
        for (u, w) in prof:
            v.append(tuple(c + out * u + side * w))
    k = len(prof)
    for i in range(segs):
        for j in range(k - 1):
            f.append((i * k + j, i * k + j + 1, (i + 1) * k + j + 1, (i + 1) * k + j))
    mbS.add((v, f), mat_s)
    for zz in (z_bottom + 0.3, z_bottom + 1.2, z_bottom + 2.2):   # straps
        c = surf(zz, az, 0.0)
        M = Matrix.Translation(c) @ G.R('Z', az)
        mbS.add(G.box(0.03, 0.05, 0.02, (0.012, 0, 0)), mat_s, M)


def pole_tag(mbT, mbI, mat_t, mat_i, text, z=TAG_Z, az=90.0):
    c = surf(z, az, 0.004)
    M = Matrix.Translation(c) @ G.R('Z', az - 90) @ G.FACE
    outl = G.rounded_outline(G.rect_corners(0.115, 0.07), 0.008, 0, 3)
    mbT.add(G.prism(outl, -0.0015, 0.0), mat_t, M)
    tv, tf, _ = G.text_fit(text, 0.03, 0, 0.0, 'narrow', 0.1, 1.05, 2, z=0.0005)
    mbI.add((tv, tf), mat_i, M)
    for sx in (-0.047, 0.047):
        mbT.add(G.cyl(0.004, 0.004, 0.003, 6, 0.0), mat_t, M @ G.T(sx, 0, 0))


def transformer(mbX, mbS, mbP, mats, rng):
    """Pole-mount distribution transformer on the -X face with hanger brackets, primary bushing,
    secondary bushings, arrester and kVA stencil. Returns primary bushing top (local)."""
    zc = 9.85
    r = r_at(zc)
    cx = -(r + 0.30)
    M = Matrix.Translation((cx, 0, 0))
    prof = [(0.0, 9.36), (0.25, 9.36), (0.262, 9.38), (0.262, 9.42), (0.258, 9.44), (0.258, 10.2), (0.268, 10.22),
            (0.268, 10.26), (0.24, 10.29), (0.12, 10.33), (0.0, 10.34)]
    mbX.add(G.lathe(prof, 32, False, False), mats['tank'], M)
    for zz in (9.62, 9.98):   # radiator-free tank: stiffening rings
        mbX.add(G.torus(0.26, 0.006, 32, 4), mats['tank'], M @ G.T(0, 0, zz))
    # hanger brackets
    for zz in (9.55, 10.1):
        mbS.add(G.box(0.06, 0.24, 0.05, (-(r + 0.03), 0, zz)), mats['galv'])
        through_bolt(mbS, mats['galv'], zz, 0.0)
    mbS.add(G.box(0.03, 0.2, 0.7, (-(r + 0.045), 0, 9.83)), mats['galv'])
    # primary bushing on the lid
    pb = Vector((cx + 0.05, 0.06, 10.31))
    prof_b = [(0.035, 0.0), (0.05, 0.02), (0.03, 0.04), (0.045, 0.06), (0.028, 0.08), (0.04, 0.1), (0.022, 0.12),
              (0.015, 0.15), (0.001, 0.16)]
    mbP.add(G.lathe(prof_b, 14), mats['porcelain'], Matrix.Translation(pb))
    # arrester (polymer)
    ab = Vector((cx - 0.1, -0.1, 10.31))
    prof_a = [(0.03, 0.0)] + [(0.045 if i % 2 else 0.028, 0.02 + 0.025 * i) for i in range(8)] + [(0.02, 0.22), (0.001, 0.23)]
    mbP.add(G.lathe(prof_a, 12), mats['polymer'], Matrix.Translation(ab))
    # secondary bushings facing -X
    for k, y in enumerate((-0.12, 0.0, 0.12)):
        p0 = Vector((cx - 0.255, y, 10.08))
        mbP.add(G.cyl_between(p0, p0 + Vector((-0.07, 0, 0)), 0.022, 10), mats['porcelain'])
        mbS.add(G.cyl_between(p0 + Vector((-0.07, 0, 0)), p0 + Vector((-0.11, 0, 0)), 0.01, 6), mats['galv'])
    # kVA stencil on the road-facing side
    sm = Matrix.Translation((cx, 0.262, 9.8)) @ G.R('Z', 0) @ G.FACE
    tv, tf, _ = G.text_fit('25', 0.07, 0, 0, 'narrow', z=0.001)
    mbP.add((tv, tf), mats['ink'], sm)
    return pb + Vector((0, 0, 0.16)), ab + Vector((0, 0, 0.23))


def cutout(mbP, mbS, mbF, base, mats, tilt=20.0):
    """Fused cutout: porcelain body, angled fuse tube, contacts. Returns (top contact, bottom contact)."""
    M = Matrix.Translation(base) @ G.R('Y', tilt)
    prof = [(0.03, -0.18)] + [(0.05 if i % 2 else 0.032, -0.16 + 0.04 * i) for i in range(9)] + [(0.03, 0.2)]
    mbP.add(G.lathe(prof, 14), mats['porcelain'], M)
    mbS.add(G.box(0.05, 0.05, 0.04, (0, 0, 0.21)), mats['galv'], M)
    mbS.add(G.box(0.05, 0.05, 0.04, (0, 0, -0.2)), mats['galv'], M)
    mbS.add(G.box(0.03, 0.12, 0.03, (0, 0, 0.0)), mats['galv'], M)      # mounting bracket stub
    mbF.add(G.cyl_between((0.08, 0, -0.17), (0.08, 0, 0.17), 0.016, 12), mats['fuse'], M)
    mbS.add(G.cyl_between((0.08, 0, 0.17), (0.08, 0, 0.21), 0.019, 10), mats['galv'], M)
    mbS.add(G.box(0.1, 0.03, 0.02, (0.04, 0, 0.215)), mats['galv'], M)
    mbS.add(G.box(0.1, 0.03, 0.02, (0.04, 0, -0.2)), mats['galv'], M)
    return M @ Vector((0.0, 0, 0.24)), M @ Vector((0.0, 0, -0.23))


def jumper(mbC, pts, mat, r=0.006):
    """Sagging jumper lead through the given points (Catmull-like via midpoint droop)."""
    out = []
    for i in range(len(pts) - 1):
        a, b = Vector(pts[i]), Vector(pts[i + 1])
        for k in range(8):
            t = k / 8
            p = a.lerp(b, t)
            p.z -= 0.08 * math.sin(math.pi * t) * min(1.0, (a - b).length)
            out.append(p)
    out.append(Vector(pts[-1]))
    mbC.add(G.tube(out, r, 6, True), mat)


def riser(mbR, mbS, mats, az=-60.0, z_top=10.25):
    pts = [surf(z, az, 0.075) for z in (-0.3, z_top)]
    mbR.add(G.cyl_between(pts[0], pts[1], 0.038, 14), mats['riser'])
    # weatherhead / terminator bend at the top
    top = pts[1]
    mbR.add(G.cyl_between(top, top + Vector((0, 0, 0.12)), 0.04, 12), mats['riser'])
    z = 0.8
    while z < z_top:
        c = surf(z, az, 0.0)
        M = Matrix.Translation(c) @ G.R('Z', az)
        mbS.add(G.box(0.09, 0.1, 0.03, (0.04, 0, 0)), mats['galv'], M)
        z += 1.5
    # U-guard over the bottom
    a = math.radians(az)
    out = Vector((math.cos(a), math.sin(a), 0))
    side = Vector((-math.sin(a), math.cos(a), 0))
    v, f = [], []
    prof = [(-0.065, 0.0), (-0.06, 0.03), (-0.035, 0.05), (0.0, 0.055), (0.035, 0.05), (0.06, 0.03), (0.065, 0.0)]
    for zz in (-0.1, 2.4):
        c = surf(zz, az, 0.04)
        for (u, w) in prof:
            v.append(tuple(c + side * u + out * w))
    k = len(prof)
    f = [(j, j + 1, k + j + 1, k + j) for j in range(k - 1)]
    mbS.add((v, f), mats['galv'])
    # terminator pothead
    pot = top + Vector((0, 0, 0.12))
    prof_t = [(0.04, 0)] + [(0.05 if i % 2 else 0.03, 0.02 + 0.03 * i) for i in range(6)] + [(0.02, 0.21), (0.001, 0.22)]
    mbR.add(G.lathe(prof_t, 12), mats['polymer'], Matrix.Translation(pot))
    return pot + Vector((0, 0, 0.22))


def guy(mbS, mbY, mbP, mats, anchor=(0.0, -6.6, 0.0), z_att=11.0):
    att = surf(z_att, 270.0, 0.03)
    through_bolt(mbS, mats['galv'], z_att, 90.0)
    mbS.add(G.box(0.06, 0.06, 0.12, tuple(surf(z_att, 270.0, 0.01))), mats['galv'])
    anc = Vector(anchor) + Vector((0, 0, 0.28))
    d = (anc - att)
    # strain insulator (fiberglass rod) 1.5 m below the attachment
    s0 = att + d.normalized() * 1.4
    s1 = s0 + d.normalized() * 1.2
    mbS.add(G.cyl_between(att, s0, 0.0055, 6), mats['galv'])
    mbP.add(G.cyl_between(s0, s1, 0.012, 8), mats['fiberglass'])
    for p in (s0, s1):
        mbS.add(G.cyl_between(p - d.normalized() * 0.06, p + d.normalized() * 0.06, 0.017, 8), mats['galv'])
    mbS.add(G.cyl_between(s1, anc, 0.0055, 6), mats['galv'])
    # preformed grips at the anchor end
    mbS.add(G.cyl_between(anc, anc - d.normalized() * 0.5, 0.009, 6), mats['galv'])
    # anchor rod eye + rod into the ground
    mbS.add(G.torus(0.035, 0.008, 12, 5), mats['galv'], Matrix.Translation(anc) @ G.R('X', 90))
    mbS.add(G.cyl_between(anc - Vector((0, 0, 0.035)), anc + (anc - att).normalized() * 0.9, 0.012, 8), mats['rust'])
    # yellow guy guard, 2.4 m up the wire from the anchor
    g0 = anc - d.normalized() * 0.15
    g1 = anc - d.normalized() * 2.55
    M, L = G.align_z(g0, g1)
    prof = [(0.03 * math.cos(G.TAU * j / 14), 0.018 * math.sin(G.TAU * j / 14)) for j in range(14)]
    mbY.add(G.prism(prof, 0.0, L), mats['guard'], M)
    for t in (0.0, L):
        mbS.add(G.box(0.07, 0.04, 0.02, (0, 0, t)), mats['galv'], M)
    return att


def comm_terminal(mbX, mbS, mats, z=5.4):
    r = r_at(z)
    mbX.add(G.box(0.16, 0.1, 0.34, (0, -(r + 0.07), z)), mats['comm_box'])
    mbX.add(G.box(0.17, 0.11, 0.02, (0, -(r + 0.07), z + 0.18)), mats['comm_box'])
    mbS.add(G.box(0.03, 0.03, 0.42, (0, -(r + 0.012), z)), mats['galv'])
    mbX.add(G.cyl_between((0.03, -(r + 0.07), z - 0.17), (0.03, -(r + 0.07), z - 0.5), 0.006, 6), mats['ink'])


# ----------------------------------------------------------------------------- assembly

def _mats():
    d = rs_mats.all_misc()
    d['galv'] = rs_mats.lib('Metal_Galvanized')
    d['rust'] = rs_mats.lib('Metal_Rust')
    d['concrete'] = rs_mats.pole_concrete()
    d['wood'] = rs_mats.lib('Wood_Pile')
    d['tank'] = rs_mats.lib('Metal_Painted')
    d['riser'] = rs_mats.lib('Plastic_Tint')
    d['guard'] = rs_mats.lib('Plastic_Tint')
    d['comm_box'] = rs_mats.lib('Plastic_Tint')
    d['fiberglass'] = rs_mats.simple('M_Fiberglass_Rod', (0.45, 0.33, 0.12), 0.4, coat=0.4, noise_amt=0.25)
    d['housing'] = rs_mats.lib('Metal_Painted')
    return d


def _empties(coll, pts, suffix, lean_M):
    out = []
    for key in ('phaseA', 'phaseB', 'phaseC', 'neutral', 'comm'):
        e = G.empty(f'WIRE_{key}.{suffix}', coll, pts[key], 0.12, 'SPHERE', {'wire_point': key})
        out.append(e)
    return out


def build_pole(variant, coll, rng, base_z=0.0, lgt_coll=None):
    """variant in 'A' (transformer, cutouts, riser), 'B' (street-light arm, steel arm), 'C' (plain,
    guyed, comm terminal), 'W' (water: plain, on the pile cap). Objects are built in pole-local
    space with the base at z=0, then offset by base_z and leaned."""
    m = _mats()
    sfx = variant
    objs = []
    mbC, mbS, mbP, mbX, mbF, mbR, mbY, mbT, mbI, mbH, mbL = (G.MB() for _ in range(11))
    mbHole = G.MB()
    sh = G.MB()
    shaft(sh, m['concrete'], rng, -POLE_EMBED if variant != 'W' else -0.05)
    skip = [ARM_Z, ARM_Z - 0.62, POLE_H - 0.32, NEUTRAL_Z, COMM_Z, 9.55, 10.1, 11.0, LIGHT_ARM_Z, 10.7]
    holes(mbHole, m['hole'], skip)
    steel = variant == 'B'
    pts = {}
    if steel:
        steel_crossarm(mbS, m['galv'])
    pts.update(arm_hardware(mbS, mbP, m['galv'], m['porcelain'], m['galv'], steel))
    pts['neutral'] = neutral_spool(mbS, mbP, m['galv'], m['porcelain'])
    pts['comm'] = comm_bracket(mbS, m['galv'])
    ground_wire(mbC, mbS, m['copper'], m['galv'], 0.0)
    pole_tag(mbT, mbI, m['tag'], m['ink'], {'A': '61-114', 'B': '61-115', 'C': '61-116', 'W': '61-121'}[variant])

    tint = {}
    if variant == 'A':
        prim, arr = transformer(mbX, mbS, mbP, m, rng)
        # cutout bracket toward +Y at 10.7, cutout fed from phase C
        zc = 10.7
        r = r_at(zc)
        through_bolt(mbS, m['galv'], zc, 90.0)
        mbS.add(G.box(0.05, 0.62, 0.05, (0, r + 0.3, zc)), m['galv'])
        top, bot = cutout(mbP, mbS, mbF, Vector((0.0, r + 0.42, zc + 0.02)), m, 20)
        jumper(mbC, [pts['phaseC'] + Vector((0, -0.05, -0.005)), top], m['copper'], 0.005)
        jumper(mbC, [bot, prim], m['copper'], 0.005)
        jumper(mbC, [prim + Vector((0, 0, -0.03)), arr], m['copper'], 0.004)
        # riser with its own cutout fed from phase A
        pot = riser(mbR, mbS, m, -60.0, 10.25)
        zc2 = 10.85
        through_bolt(mbS, m['galv'], zc2, -90.0 + 180)
        mbS.add(G.box(0.05, 0.5, 0.05, (0, -(r + 0.24), zc2)), m['galv'])
        top2, bot2 = cutout(mbP, mbS, mbF, Vector((0.0, -(r + 0.38), zc2 + 0.02)), m, -20)
        jumper(mbC, [pts['phaseA'] + Vector((0, 0.05, -0.005)), top2], m['copper'], 0.005)
        jumper(mbC, [bot2, pot], m['copper'], 0.005)
        # secondary drop: neutral to transformer secondaries
        jumper(mbC, [pts['neutral'] + Vector((0, 0.0, -0.02)), Vector((-(r + 0.66), 0.0, 10.08))], m['ink'], 0.007)
        tint = {'tank': (0.20, 0.23, 0.22, 1), 'riser': (0.26, 0.27, 0.27, 1)}
    elif variant == 'B':
        z = LIGHT_ARM_Z
        r = r_at(z)
        through_bolt(mbS, m['galv'], z, 90.0)
        through_bolt(mbS, m['galv'], z - 0.45, 90.0)
        mbS.add(G.box(0.09, 0.012, 0.6, (0, r + 0.006, z - 0.2)), m['galv'])
        arm = [Vector((0, r + 0.01, z)), Vector((0, r + 0.6, z + 0.16)), Vector((0, r + 1.3, z + 0.32)),
               Vector((0, r + 1.75, z + 0.36))]
        mbS.add(G.tube(arm, [0.03, 0.028, 0.025, 0.024], 12, True), m['galv'])
        mbS.add(G.cyl_between(Vector((0, r + 0.01, z - 0.45)), Vector((0, r + 0.6, z + 0.15)), 0.014, 8), m['galv'])
        M = Matrix.Translation(arm[-1]) @ G.R('Z', 90) @ G.R('Y', -3)
        lens = rs_lum.cobra(mbH, mbL, M, 0.85, m['housing'], rs_lum.lit_material('PoleLED', (1.0, 0.86, 0.68), 9.0),
                            m['ink'])
        # supply cable from the neutral rack area down into the arm
        jumper(mbC, [pts['neutral'] + Vector((0.0, 0.03, -0.03)), Vector((0.02, r + 0.03, z + 0.05))], m['ink'], 0.005)
        if lgt_coll is not None:
            spot = rs_lum.spot('LGT_PoleLight_B', lgt_coll, lens + Vector((0, 0, -0.02)), (0, 0.17, -1), 800.0, 125.0,
                               0.65, 0.07, (1.0, 0.86, 0.7))
            objs.append(spot)
        tint = {'housing': (0.33, 0.34, 0.33, 1)}
    elif variant == 'C':
        guy(mbS, mbY, mbP, m)
        comm_terminal(mbX, mbS, m)
        tint = {'guard': (0.85, 0.55, 0.02, 1), 'comm_box': (0.20, 0.22, 0.20, 1)}

    def mk(mb, name, **kw):
        if mb.empty():
            return None
        o = mb.obj(f'{name}_{sfx}', coll, **kw)
        objs.append(o)
        return o

    pole = mk(sh, 'Pole_Shaft', sharp=0)
    mk(mbHole, 'Pole_Holes', smooth=False)
    mk(mbS, 'Pole_Hardware', bevel=0.0)
    mk(mbP, 'Pole_Insulators', sharp=60)
    mk(mbC, 'Pole_Leads', sharp=0)
    mk(mbF, 'Pole_FuseTubes')
    mk(mbT, 'Pole_Tag')
    mk(mbI, 'Pole_TagText', smooth=False)
    ox = mk(mbX, 'Pole_Transformer' if variant == 'A' else 'Pole_Box', bevel=0.004 if variant == 'C' else 0.0)
    orr = mk(mbR, 'Pole_Riser')
    oy = mk(mbY, 'Pole_GuyGuard')
    oh = mk(mbH, 'Pole_Luminaire')
    mk(mbL, 'Pole_LuminaireLens', smooth=False)
    if variant == 'A':
        ox.color = tint['tank']
        orr.color = tint['riser']
    if variant == 'B':
        oh.color = tint['housing']
    if variant == 'C':
        oy.color = tint['guard']
        ox.color = tint['comm_box']
    if not steel:
        arm = crossarm_obj(f'Pole_Crossarm_{sfx}', coll, m['wood'], rng)
        place_crossarm(arm)
        objs.append(arm)
    empties = _empties(coll, pts, sfx, None)
    objs += empties
    # base offset + lean, applied as object transforms (meshes stay in pole-local space, so the
    # height-driven concrete overlay keeps working)
    deg, bearing = LEAN[variant]
    b = math.radians(bearing)
    axis = Vector((-math.sin(b), math.cos(b), 0))
    L = Matrix.Translation((0, 0, base_z)) @ Matrix.Rotation(math.radians(deg), 4, axis)
    bpy.context.view_layer.update()
    for o in objs:
        o.matrix_world = L @ o.matrix_world
    bpy.context.view_layer.update()
    return objs


def build_water_base(coll, rng):
    """Pile cluster (4 x 14" square prestressed piles) + cap, origin at the waterline."""
    mo = rs_mats.lib('Concrete_Old')
    mn = rs_mats.lib('Concrete_New')
    mg = rs_mats.lib('Metal_Galvanized')
    mr = rs_mats.lib('Metal_Rust')
    mb = G.MB()
    s = 0.36
    c = 0.025
    prof = [(-s / 2 + c, -s / 2), (s / 2 - c, -s / 2), (s / 2, -s / 2 + c), (s / 2, s / 2 - c), (s / 2 - c, s / 2),
            (-s / 2 + c, s / 2), (-s / 2, s / 2 - c), (-s / 2, -s / 2 + c)]
    cap_bot = WATER_CAP_TOP - 0.6
    for (px, py) in ((-0.48, -0.48), (0.48, -0.48), (0.48, 0.48), (-0.48, 0.48)):
        rot = rng.uniform(-2.5, 2.5)
        M = Matrix.Translation((px, py, 0)) @ G.R('Z', rot)
        mb.add(G.prism(prof, WATER_PILE_BOTTOM, cap_bot + 0.05), mo, M)
    piles = mb.obj('WaterPole_Piles', coll, bevel=0.006, bevel_seg=1)
    cap = G.MB()
    cp = [(-0.88, -0.88), (0.88, -0.88), (0.88, 0.88), (-0.88, 0.88)]
    cap.add(G.prism(cp, cap_bot, WATER_CAP_TOP), mo)
    # grout collar around the pole base
    cap.add(G.lathe([(R_BASE + 0.09, WATER_CAP_TOP - 0.01), (R_BASE + 0.07, WATER_CAP_TOP + 0.06),
                     (R_BASE + 0.005, WATER_CAP_TOP + 0.09)], 32, False, False), mn)
    capo = cap.obj('WaterPole_Cap', coll, bevel=0.03, bevel_seg=2)
    hw = G.MB()
    for (px, py) in ((-0.7, -0.7), (0.7, 0.7), (0.7, -0.7), (-0.7, 0.7)):   # lifting loops, rusted
        hw.add(G.torus(0.05, 0.012, 12, 5, math.pi, 0.0), mr, Matrix.Translation((px, py, WATER_CAP_TOP)) @ G.R('X', 90) @ G.R('Z', 45 * 0))
    # ground conductor down a pile into the water
    gw = [Vector((-R_BASE - 0.02, 0.10, WATER_CAP_TOP + 0.05)), Vector((-0.9, 0.1, WATER_CAP_TOP - 0.02)),
          Vector((-0.89, 0.1, cap_bot)), Vector((-0.67, 0.30, cap_bot - 0.1)), Vector((-0.67, 0.30, -1.5))]
    hw.add(G.tube(gw, 0.003, 6), rs_mats.all_misc()['copper'])
    hwo = hw.obj('WaterPole_Fittings', coll)
    return [piles, capo, hwo]
