"""Seawall + timber dock structure (world coordinates), for build_dock.py."""
import math
import random

import bpy
from mathutils import Matrix, Vector, noise

import common
from dock_geo import MB, mat_loc_rot, rock_mesh, catenary
from dock_mats import M, simple, streak, copy_tinted

# ----------------------------------------------------------------------------- parameters
SEED = 6107

# seawall
WALL_Y = 56.0            # face line
WALL_X0, WALL_X1 = -62.0, -6.0
WALL_TOP = 1.1
CAP_H = 0.4
CAP_DEPTH = 0.60
CAP_OVERHANG = 0.06
RETURN_R = 1.5
RETURN_LEG = 1.6
PANEL_W = 0.60
PANEL_T = 0.25
PANEL_BOTTOM = -2.4
TIE_ROD_SPACING = 2.4
WEEP_SPACING = 3.0
PATCH_X = (-45.6, -42.9)      # cracked section patched with coral rock
LADDER_X = -40.6
FENDER_PILE_X = (-39.2, -47.5)
MOORING_RING_X = (-50.5, -19.0)
WALL_CLEAT_X = (-49.0, -44.2, -24.5, -15.0)

# dock
DECK_Z = 1.2
PLANK_W, PLANK_GAP, PLANK_T = 0.133, 0.007, 0.04      # pitch 0.14 = texture plank pitch
# M_Wood_Dock texture planks (0.14 m) have edges at object-y = 0.14k - 0.53*0.70 (library offset);
# boards are shifted by this phase so the modelled gaps sit on the texture's plank seams.
PLANK_PHASE = (-0.53 * 0.70) % 0.14
DECK_GROUPS = 6
PILE_R = 0.14
PILE_BOTTOM = -4.0
PIER_X = -30.0
PIER_HALF = 1.2
PIER_Y0, PIER_Y1 = 58.45, 92.0
LANDING = (-36.6, -28.8, 55.78, 58.45)                 # x0, x1, y0, y1
THEAD = (-37.0, -23.0, 92.0, 95.0)
FINGERS = [(-28.76, -22.8, 68.95), (-28.76, -22.8, 77.95)]   # x0, x1, y centre (1.0 wide)
FINGER_HALF = 0.5
BENT_Y = [58.45 + 3.0 * k for k in range(12)]          # main-pier bents
STEP_X = (-35.9, -34.1)                                # steps up to the shop deck opening
SHOP_DECK = (55.5, 1.6)


def seabed_z(y):
    """Basin depth under the dock, deepening slightly toward the head."""
    return -1.7 - 0.3 * max(0.0, min(1.0, (y - 58.0) / 37.0))


# ============================================================================= seawall


class Path2D:
    """Polyline sampled from lines/arcs with tangents and water-side normals."""

    def __init__(self):
        self.p, self.t = [], []

    def line(self, a, b, step=0.25):
        a, b = Vector(a), Vector(b)
        n = max(1, int((b - a).length / step))
        for i in range(n):
            self.p.append(a.lerp(b, i / n))
            self.t.append((b - a).normalized())

    def arc(self, c, r, a0, a1, step=0.1):
        c = Vector(c)
        n = max(2, int(abs(a1 - a0) * r / step))
        for i in range(n):
            a = a0 + (a1 - a0) * i / n
            self.p.append(c + Vector((math.cos(a), math.sin(a))) * r)
            d = -1 if a1 < a0 else 1
            self.t.append(Vector((-math.sin(a), math.cos(a))) * d)

    def end(self, p, t):
        self.p.append(Vector(p))
        self.t.append(Vector(t).normalized())

    def finalize(self):
        self.n = [Vector((-t.y, t.x)) for t in self.t]
        self.s = [0.0]
        for i in range(1, len(self.p)):
            self.s.append(self.s[-1] + (self.p[i] - self.p[i - 1]).length)
        return self

    def at(self, s):
        """Interpolated (p, t, n) at arc length s."""
        S = self.s
        s = max(0.0, min(S[-1], s))
        lo, hi = 0, len(S) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if S[mid] <= s:
                lo = mid
            else:
                hi = mid
        f = (s - S[lo]) / max(1e-9, S[hi] - S[lo])
        p = self.p[lo].lerp(self.p[hi], f)
        t = self.t[lo].lerp(self.t[hi], f).normalized()
        return p, t, Vector((-t.y, t.x))


def wall_path():
    P = Path2D()
    x0, x1, r = WALL_X0, WALL_X1, RETURN_R
    P.line((x0 - r, WALL_Y - r - RETURN_LEG), (x0 - r, WALL_Y - r))
    P.arc((x0, WALL_Y - r), r, math.pi, math.pi / 2)
    P.line((x0, WALL_Y), (x1, WALL_Y))
    P.arc((x1, WALL_Y - r), r, math.pi / 2, 0.0)
    P.line((x1 + r, WALL_Y - r), (x1 + r, WALL_Y - r - RETURN_LEG))
    P.end((x1 + r, WALL_Y - r - RETURN_LEG), (0, -1))
    return P.finalize()


def frame3(p, t, n, nz=0.0):
    """4x4 with local X = tangent, Y = water normal, Z up, at (p, z)."""
    X = Vector((t.x, t.y, 0))
    Y = Vector((n.x, n.y, 0))
    R = Matrix((X, Y, Vector((0, 0, 1)))).transposed().to_4x4()
    return Matrix.Translation((p.x, p.y, nz)) @ R


def sweep(mb, mat, path, s0, s1, prof, step=0.5, zfn=None):
    """Sweep closed profile [(n, z)] along path between arc lengths s0..s1."""
    ss = [s0]
    # include dense path samples inside (arcs) for smoothness
    for s in path.s:
        if s0 < s < s1 and s - ss[-1] > 0.08:
            ss.append(s)
    ss.append(s1)
    # refine long straight gaps
    out = [ss[0]]
    for a, b in zip(ss, ss[1:]):
        k = max(1, int((b - a) / step))
        for i in range(1, k + 1):
            out.append(a + (b - a) * i / k)
    rows = []
    for s in out:
        p, t, n = path.at(s)
        dz = zfn(s) if zfn else 0.0
        rows.append([Vector((p.x + n.x * pn, p.y + n.y * pn, pz + dz)) for (pn, pz) in prof])
    m = len(prof)
    verts = [v for r in rows for v in r]
    faces = []
    for i in range(len(rows) - 1):
        for j in range(m):
            jn = (j + 1) % m
            faces.append((i * m + j, (i + 1) * m + j, (i + 1) * m + jn, i * m + jn))
    faces.append(tuple(range(m)))
    faces.append(tuple(reversed(range((len(rows) - 1) * m, len(rows) * m))))
    mb.add(verts, faces, mat)


def build_seawall(coll, rnd):
    path = wall_path()
    L = path.s[-1]
    mat_old = M('Concrete_Old')
    mat_new = M('Concrete_New')
    galv = M('Metal_Galvanized')
    rust = M('Metal_Rust')

    # --- sheet-pile panels
    mb = MB('Seawall_Panels')
    s = 0.0
    k = 0
    while s < L - 0.05:
        w = min(PANEL_W, L - s)
        p, t, n = path.at(s + w / 2)
        jitter_n = -rnd.uniform(0.0, 0.012)
        lean = rnd.uniform(-0.006, 0.006)
        M4 = frame3(p, t, n) @ mat_loc_rot((0, jitter_n - PANEL_T / 2, (WALL_TOP - CAP_H + 0.05 + PANEL_BOTTOM) / 2),
                                           (lean, rnd.uniform(-0.004, 0.004), 0))
        hgt = (WALL_TOP - CAP_H + 0.05) - PANEL_BOTTOM
        mb.box(mat_old, (w - 0.012, PANEL_T, hgt), M4, bevel=0.018, seg=2)
        s += w
        k += 1
    mb.build(coll, sharp_angle=35)

    # --- poured cap with expansion joints and a slight wave
    mb = MB('Seawall_Cap')
    prof = [(CAP_OVERHANG, WALL_TOP - CAP_H), (CAP_OVERHANG, WALL_TOP - 0.025), (CAP_OVERHANG - 0.025, WALL_TOP),
            (CAP_OVERHANG - CAP_DEPTH + 0.01, WALL_TOP), (CAP_OVERHANG - CAP_DEPTH, WALL_TOP - 0.01),
            (CAP_OVERHANG - CAP_DEPTH, WALL_TOP - CAP_H)]
    joints = [0.0]
    while joints[-1] < L:
        joints.append(min(L, joints[-1] + rnd.uniform(7.0, 9.5)))
    for a, b in zip(joints, joints[1:]):
        off = rnd.uniform(-0.004, 0.004)
        sweep(mb, mat_old, path, a + 0.006, b - 0.006, prof, 0.5,
              zfn=lambda s, o=off: o + 0.006 * noise.noise(Vector((s * 0.35, 3.1, 0.0))))
    mb.build(coll, sharp_angle=35)

    # --- crack + coral-rock patch in the panel face
    build_patch(coll, rnd, path)

    # --- tie-rod plates, weep holes, streak decals
    hw = MB('Seawall_TieRods')
    deco_r = MB('Seawall_Streaks_Rust')
    deco_r.uv = []
    deco_a = MB('Seawall_Streaks_Algae')
    deco_a.uv = []
    weep = MB('Seawall_WeepHoles')
    m_rust_streak = streak('M_Dock_Streak_Rust', (0.20, 0.085, 0.03), 0.8)
    m_alg_streak = streak('M_Dock_Streak_Algae', (0.028, 0.035, 0.02), 0.9)
    m_pvc = simple('M_Dock_PVC', (0.62, 0.62, 0.6), 0.5)
    m_hole = simple('M_Dock_Hole', (0.005, 0.005, 0.005), 0.9)

    def decal(mb, x, z_top, w, h, nn=0.004):
        y = WALL_Y + nn
        verts = [(x - w / 2, y, z_top - h), (x + w / 2, y, z_top - h), (x + w / 2, y, z_top), (x - w / 2, y, z_top)]
        mb.add(verts, [(0, 1, 2, 3)], mb.mats[0] if mb.mats else None, uvs=[((0, 0), (1, 0), (1, 1), (0, 1))])

    deco_r.mi(m_rust_streak)
    deco_a.mi(m_alg_streak)
    x = WALL_X0 + 1.3
    while x < WALL_X1 - 0.8:
        if not (PATCH_X[0] - 0.3 < x < PATCH_X[1] + 0.3) and abs(x - LADDER_X) > 0.5:
            z = WALL_TOP - CAP_H - 0.28
            M4 = Matrix.Translation((x, WALL_Y, z))
            hw.box(rust, (0.24 + rnd.uniform(-.01, .01), 0.022, 0.24), M4 @ Matrix.Translation((0, 0.011, 0)) @
                   Matrix.Rotation(rnd.uniform(-0.05, 0.05), 4, 'Y'), bevel=0.004)
            hw.cyl(rust, 0.028, 0.04, 6, M4 @ Matrix.Translation((0, 0.02, 0)) @ Matrix.Rotation(-math.pi / 2, 4, 'X'),
                   smooth=False)
            hw.cyl(rust, 0.016, 0.075, 8, M4 @ Matrix.Translation((0, 0.02, 0)) @ Matrix.Rotation(-math.pi / 2, 4, 'X'))
            for i in range(rnd.randint(1, 3)):
                decal(deco_r, x + rnd.uniform(-0.1, 0.1), z - 0.05, rnd.uniform(0.07, 0.2), rnd.uniform(0.4, 1.1))
        x += TIE_ROD_SPACING
    x = WALL_X0 + 2.5
    while x < WALL_X1 - 0.5:
        if not (PATCH_X[0] - 0.4 < x < PATCH_X[1] + 0.4) and abs(x - LADDER_X) > 0.6:
            z = 0.32 + rnd.uniform(-0.03, 0.03)
            M4 = Matrix.Translation((x, WALL_Y - 0.05, z)) @ Matrix.Rotation(-math.pi / 2, 4, 'X')
            weep.lathe(m_pvc, [(0.034, 0.0), (0.045, 0.0), (0.045, 0.062), (0.034, 0.062), (0.034, 0.0)], 14, M4)
            weep.cyl(m_hole, 0.034, 0.01, 14, M4 @ Matrix.Translation((0, 0, 0.02)), caps=True)
            decal(deco_a, x + rnd.uniform(-0.02, 0.02), z - 0.02, rnd.uniform(0.12, 0.22), rnd.uniform(0.25, 0.4), 0.003)
            if rnd.random() < 0.5:
                decal(deco_r, x + rnd.uniform(-0.03, 0.03), z - 0.03, rnd.uniform(0.05, 0.1), rnd.uniform(0.3, 0.6), 0.0045)
        x += WEEP_SPACING + rnd.uniform(-0.3, 0.3)
    # long dark drip runs from the cap underside (rain run-off)
    for i in range(26):
        x = rnd.uniform(WALL_X0 + 0.5, WALL_X1 - 0.5)
        if PATCH_X[0] - 0.3 < x < PATCH_X[1] + 0.3:
            continue
        decal(deco_a, x, WALL_TOP - CAP_H - 0.005, rnd.uniform(0.15, 0.5), rnd.uniform(0.25, 0.65), 0.0035)
    hw.build(coll, sharp_angle=40)
    weep.build(coll, sharp_angle=40)
    deco_r.build(coll)
    deco_a.build(coll)

    build_wall_fittings(coll, rnd)
    build_riprap(coll, rnd, path)
    return path


def build_patch(coll, rnd, path):
    """Cracked section: irregular mortar patch with coral rocks set in it + crack lines."""
    x0, x1 = PATCH_X
    cx = (x0 + x1) / 2
    hw = (x1 - x0) / 2
    zc, hz = 0.5, 0.24
    mb = MB('Seawall_Patch_Mortar')
    mat_new = M('Concrete_New')
    # patch blob: grid in x,z, bulging out of the wall, irregular outline (verts outside outline flattened)
    nx, nz = 28, 14
    rows = []
    for j in range(nz + 1):
        row = []
        for i in range(nx + 1):
            u = -1 + 2 * i / nx
            v = -1 + 2 * j / nz
            ang = math.atan2(v, u)
            rad = math.hypot(u, v)
            edge = 0.86 + 0.12 * noise.noise(Vector((math.cos(ang) * 1.7, math.sin(ang) * 1.7, 4.2)))
            inside = max(0.0, 1.0 - (rad / edge) ** 3)
            bump = 0.012 * noise.noise(Vector((u * 4.0, v * 4.0, 1.3)))
            y = WALL_Y + 0.004 + (0.045 * inside ** 0.5 + bump * inside) if rad < edge else WALL_Y - 0.004
            row.append(Vector((cx + u * hw, y, zc + v * hz)))
        rows.append(row)
    mb.quad_strip(mat_new, rows, smooth=True)
    mb.build(coll)

    # coral rocks pressed into the mortar
    rocks = [rock_mesh(f'Seawall_PatchRock_{i}', SEED + 30 + i, (0.22 + 0.05 * i, 0.16 + 0.04 * i, 0.17 + 0.03 * i), 3, 0.3)
             for i in range(3)]
    for r in rocks:
        r.materials.append(M('Coral_Rock'))
    for k in range(13):
        u = rnd.uniform(-0.75, 0.75)
        v = rnd.uniform(-0.7, 0.7)
        if u * u + v * v > 0.6:
            continue
        ob = bpy.data.objects.new(f'Seawall_PatchRock.{k:02d}', rocks[k % 3])
        ob.location = (cx + u * hw, WALL_Y + 0.0, zc + v * hz)
        ob.rotation_euler = (rnd.uniform(0, 6.3), rnd.uniform(0, 6.3), rnd.uniform(0, 6.3))
        common.link_obj(ob, coll)

    # crack lines: thin dark ribbons on the panel face and the cap, radiating from the patch
    m_crack = simple('M_Dock_Crack', (0.012, 0.012, 0.01), 0.95)
    cr = MB('Seawall_Cracks')

    def crack(p, d, n, step, wid):
        pts = [Vector(p)]
        for i in range(n):
            d = (d + Vector((rnd.uniform(-0.6, 0.6), 0, rnd.uniform(-0.6, 0.6)))).normalized()
            pts.append(pts[-1] + d * step * rnd.uniform(0.6, 1.3))
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            t = (b - a).normalized()
            side = Vector((-t.z, 0, t.x)) * wid * (1 - i / len(pts)) * 0.5
            yy = 0.0045
            verts = [a - side, a + side, b + side * 0.8, b - side * 0.8]
            for vv in verts:
                vv.y = WALL_Y + yy if vv.z < WALL_TOP - CAP_H else WALL_Y + CAP_OVERHANG + 0.0015
            cr.add(verts, [(0, 1, 2, 3)], m_crack)
    crack((x1 - 0.1, 0, zc + 0.3), Vector((0.3, 0, 1)), 9, 0.07, 0.008)
    crack((x0 + 0.15, 0, zc + 0.35), Vector((-0.4, 0, 1)), 10, 0.07, 0.007)
    crack((x1, 0, zc - 0.2), Vector((1, 0, -0.3)), 14, 0.08, 0.008)
    crack((x0, 0, zc - 0.1), Vector((-1, 0, -0.2)), 9, 0.07, 0.006)
    # crack running up through the cap face
    crack((cx + 0.3, 0, WALL_TOP - CAP_H + 0.02), Vector((0.1, 0, 1)), 5, 0.07, 0.006)
    cr.build(coll)


def build_wall_fittings(coll, rnd):
    galv = M('Metal_Galvanized')
    rust = M('Metal_Rust')
    pile = M('Wood_Pile')

    # --- timber fender piles against the wall face
    mb = MB('Seawall_FenderPiles')
    for x in FENDER_PILE_X:
        base = Vector((x, WALL_Y + 0.17, -3.2))
        top = Vector((x + rnd.uniform(-0.03, 0.03), WALL_Y + 0.16 + rnd.uniform(0.0, 0.03), WALL_TOP + 0.45 + rnd.uniform(0, 0.25)))
        add_pile(mb, pile, base, top, 0.15, rnd, cap_angle=rnd.uniform(0.05, 0.15))
        # galvanised straps around the pile, bolted into the cap face and the panel face
        for z in (WALL_TOP - 0.2, -0.05):
            c = base.lerp(top, (z - base.z) / (top.z - base.z))
            pts = []
            for i in range(17):
                a = math.pi * i / 16
                pts.append(Vector((c.x + math.cos(a) * 0.162, c.y + math.sin(a) * 0.162 - 0.0, z)))
            pts = [Vector((c.x + 0.24, WALL_Y + (CAP_OVERHANG if z > 0.7 else 0.0) + 0.004, z))] + \
                  [Vector((c.x + 0.162, WALL_Y + 0.05 if z > 0.7 else WALL_Y + 0.01, z))] + pts + \
                  [Vector((c.x - 0.162, WALL_Y + 0.05 if z > 0.7 else WALL_Y + 0.01, z)),
                   Vector((c.x - 0.24, WALL_Y + (CAP_OVERHANG if z > 0.7 else 0.0) + 0.004, z))]
            mb.tube(galv, pts, 0.006, 6)
            for sx in (0.22, -0.22):
                mb.cyl(galv, 0.014, 0.02, 6, Matrix.Translation((c.x + sx, WALL_Y + (CAP_OVERHANG if z > 0.7 else 0.0), z)) @
                       Matrix.Rotation(-math.pi / 2, 4, 'X'), smooth=False)
    mb.build(coll, sharp_angle=40)

    # --- rusty steel ladder with gooseneck grab rails over the cap
    lad = MB('Seawall_Ladder')
    hwid = 0.22
    yf = WALL_Y + CAP_OVERHANG + 0.12
    for sx in (-hwid, hwid):
        x = LADDER_X + sx
        pts = [Vector((x, yf, -1.3)), Vector((x, yf, WALL_TOP + 0.55))]
        for i in range(1, 10):
            a = math.pi * i / 10
            pts.append(Vector((x, yf - 0.22 + 0.22 * math.cos(a), WALL_TOP + 0.55 + 0.22 * math.sin(a))))
        pts += [Vector((x, yf - 0.44, WALL_TOP + 0.55)), Vector((x, yf - 0.44, WALL_TOP + 0.02))]
        lad.tube(rust, pts, 0.021, 10)
        lad.cyl(rust, 0.05, 0.012, 10, Matrix.Translation((x, yf - 0.44, WALL_TOP)))   # base plate on cap
        # stand-off brackets to the wall face
        for z in (-0.6, 0.35):
            lad.box(rust, (0.04, yf - WALL_Y, 0.012), loc=(x, (yf + WALL_Y) / 2, z), bevel=0.002)
            lad.box(rust, (0.12, 0.01, 0.1), loc=(x, WALL_Y + 0.005, z), bevel=0.002)
    z = -1.2
    while z < WALL_TOP + 0.1:
        lad.cyl_between(rust, (LADDER_X - hwid, yf, z), (LADDER_X + hwid, yf, z), 0.016, 8)
        z += 0.3
    lad.build(coll, sharp_angle=40)

    # --- mooring rings (ring + eye plate in the cap face) and cleats on the cap
    rings = MB('Seawall_MooringRings')
    for x in MOORING_RING_X:
        y = WALL_Y + CAP_OVERHANG
        zc = WALL_TOP - 0.2
        rings.box(galv, (0.12, 0.012, 0.12), loc=(x, y + 0.006, zc), bevel=0.003)
        rings.torus(galv, 0.02, 0.012, 12, 8, Matrix.Translation((x, y + 0.03, zc)) @ Matrix.Rotation(math.pi / 2, 4, 'Y'))
        rings.torus(galv, 0.085, 0.011, 28, 8, Matrix.Translation((x, y + 0.035, zc - 0.095)) @
                    Matrix.Rotation(math.pi / 2 - 0.25, 4, 'X'))
    rings.build(coll, sharp_angle=40)
    return


def add_pile(mb, mat, base, top, r, rnd, cap_angle=0.0, seg=16):
    """Round timber pile: slightly irregular, tapering, bowed log from base to top."""
    base, top = Vector(base), Vector(top)
    axis = top - base
    Lp = axis.length
    d = axis.normalized()
    side = d.cross(Vector((0, 0, 1)))
    if side.length < 1e-3:
        side = Vector((1, 0, 0))
    side = Vector((1, 0, 0)) if side.length < 1e-6 else side.normalized()
    side = d.cross(Vector((0, 1, 0))).normalized() if abs(d.y) < 0.99 else Vector((1, 0, 0))
    up2 = d.cross(side).normalized()
    off = Vector((rnd.uniform(0, 99), rnd.uniform(0, 99), rnd.uniform(0, 99)))
    bow = Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), 0)) * 0.025
    nz = max(6, int(Lp / 0.6))
    zs = [i / nz for i in range(nz + 1)]
    verts, faces = [], []
    ell = rnd.uniform(0.0, 0.06)
    ea = rnd.uniform(0, math.pi)
    for i, f in enumerate(zs):
        c = base + axis * f + bow * math.sin(math.pi * f)
        rr = r * (1.06 - 0.12 * f)
        for k in range(seg):
            a = 2 * math.pi * k / seg
            e = 1 + ell * math.cos(2 * (a - ea))
            nn = noise.noise(off + Vector((math.cos(a) * 1.4, math.sin(a) * 1.4, f * Lp * 1.2)))
            rk = rr * e * (1 + 0.035 * nn)
            p = c + (side * math.cos(a) + up2 * math.sin(a)) * rk
            if i == nz:   # saw-cut top, slightly slanted
                p.z += math.tan(cap_angle) * (side * math.cos(a) * rk).x
            verts.append(p)
    for i in range(nz):
        for k in range(seg):
            kn = (k + 1) % seg
            faces.append((i * seg + k, i * seg + kn, (i + 1) * seg + kn, (i + 1) * seg + k))
    o = mb.add(verts, faces, mat, smooth=True)
    # top: inset chamfer ring + cap face
    ctr = len(verts)
    topc = sum(verts[nz * seg:], Vector()) / seg
    ins = [topc + (v - topc) * 0.9 + Vector((0, 0, 0.012)) for v in verts[nz * seg:]]
    o2 = mb.add(ins, [], mat)
    for k in range(seg):
        kn = (k + 1) % seg
        mb.f.append((o + nz * seg + k, o + nz * seg + kn, o2 + kn, o2 + k))
        mb.fm.append(mb.mi(mat))
        mb.fs.append(False)
        if mb.uv is not None:
            mb.uv.append(None)
    mb.f.append(tuple(o2 + k for k in range(seg)))
    mb.fm.append(mb.mi(mat))
    mb.fs.append(False)
    if mb.uv is not None:
        mb.uv.append(None)
    return topc


def build_riprap(coll, rnd, path):
    """Coral-rock riprap around both rounded returns: a few unique rocks, instanced."""
    sizes = [(0.80, 0.65, 0.50), (0.62, 0.55, 0.42), (0.50, 0.40, 0.36), (0.42, 0.34, 0.30), (0.34, 0.30, 0.24), (0.70, 0.48, 0.40)]
    meshes = []
    for i, sz in enumerate(sizes):
        me = rock_mesh(f'Riprap_Rock_{i}', SEED + i * 7, sz, 3, 0.28)
        me.materials.append(M('Coral_Rock'))
        meshes.append(me)
    k = 0
    for cxy, a0, a1 in (((WALL_X0, WALL_Y - RETURN_R), math.radians(85), math.radians(200)),
                        ((WALL_X1, WALL_Y - RETURN_R), math.radians(-20), math.radians(95))):
        cx, cy = cxy
        for i in range(34):
            a = rnd.uniform(a0, a1)
            rr = RETURN_R + rnd.uniform(0.2, 2.4)
            x, y = cx + math.cos(a) * rr, cy + math.sin(a) * rr
            dist = rr - RETURN_R
            # pile slopes away from the wall: top near the cap, toe in ~0.8 m water
            z = 0.75 - dist * 0.55 + rnd.uniform(-0.12, 0.12)
            mi = min(len(meshes) - 1, int(rnd.random() ** 0.8 * len(meshes)))
            if dist > 1.5:
                mi = rnd.choice([0, 1, 5])
            ob = bpy.data.objects.new(f'Riprap.{k:03d}', meshes[mi])
            ob.location = (x, y, z)
            ob.rotation_euler = (rnd.uniform(-0.4, 0.4), rnd.uniform(-0.4, 0.4), rnd.uniform(0, 6.28))
            common.link_obj(ob, coll)
            k += 1


# ============================================================================= dock


def plank(mb, mat, x0, x1, yc, ztop, w, t, rnd, warp=0.0, cup=0.0, twist=0.0, nseg=None):
    """One deck board along local X (x0..x1), centred at yc, top at ztop.
    Lofted 6-point profile with eased top edges; warp = end lift (m), cup/twist in radians."""
    Lb = x1 - x0
    nseg = nseg or max(2, int(Lb / 0.7))
    ch = 0.005
    prof = [(-w / 2, -t), (w / 2, -t), (w / 2, -ch), (w / 2 - ch, 0.0), (-w / 2 + ch, 0.0), (-w / 2, -ch)]
    verts, faces = [], []
    for i in range(nseg + 1):
        f = i / nseg
        x = x0 + Lb * f
        dz = warp * (2 * f - 1) ** 2 + rnd.uniform(-0.0006, 0.0006)
        roll = twist * (f - 0.5) * 2 + cup
        cr, sr = math.cos(roll), math.sin(roll)
        for (py, pz) in prof:
            verts.append((x, yc + py * cr - pz * sr, ztop + dz + py * sr + pz * cr))
    m = len(prof)
    for i in range(nseg):
        for j in range(m):
            jn = (j + 1) % m
            faces.append((i * m + j, i * m + jn, (i + 1) * m + jn, (i + 1) * m + j))
    faces.append(tuple(reversed(range(m))))
    faces.append(tuple(range(nseg * m, nseg * m + m)))
    mb.add(verts, faces, mat)


def deck_section(name, coll, origin, rot_z, length, width, rnd, ztop=DECK_Z, x_overhang=0.04,
                 stringers=(), end_skip=()):
    """Planks along local X (0..length), stacked along local Y (0..width, pitch 0.14).
    Object placed at origin with rotation rot_z. Returns the object."""
    mat = M('Wood_Dock')
    mat_rep = copy_tinted('Wood_Dock', 'M_Dock_Wood_Replaced', (1.35, 1.22, 1.02))
    # boards are split over DECK_GROUPS objects, each with its own texture shift along the board,
    # so the texture's butt joints are staggered instead of lining up across the deck
    groups = [MB(f'{name}_{g}') for g in range(DECK_GROUPS)]
    gshift = [rnd.uniform(0.0, 0.7) for g in range(DECK_GROUPS)]
    order = list(range(DECK_GROUPS))
    pitch = PLANK_W + PLANK_GAP
    n = int(round(width / pitch))
    for i in range(n):
        if i % DECK_GROUPS == 0:
            rnd.shuffle(order)
        g = order[i % DECK_GROUPS]
        mb = groups[g]
        sx = gshift[g]
        yc = pitch * i + pitch / 2 + PLANK_PHASE
        replaced = rnd.random() < 0.05
        warped = (not replaced) and rnd.random() < 0.08
        e0 = -x_overhang + rnd.uniform(-0.025, 0.02)
        e1 = length + x_overhang + rnd.uniform(-0.02, 0.025)
        w = PLANK_W + rnd.uniform(-0.002, 0.002) + (0.004 if replaced else 0)
        t = PLANK_T + (0.004 if replaced else 0)
        zt = ztop + rnd.uniform(-0.0015, 0.0015) + (0.003 if replaced else 0)
        warp = rnd.uniform(0.006, 0.016) if warped else rnd.uniform(0, 0.002)
        cup = rnd.uniform(-0.02, 0.02) if warped else rnd.uniform(-0.004, 0.004)
        twist = rnd.uniform(-0.025, 0.025) if warped else 0.0
        # long piers: boards are 2.4 m+ so one board spans; T-head boards span 3 m
        plank(mb, mat_rep if replaced else mat, e0 + sx, e1 + sx, yc + rnd.uniform(-0.002, 0.002), zt, w, t, rnd,
              warp, cup, twist, nseg=6 if warped else max(2, int(length / 0.8)))
    obs = []
    for g, mb in enumerate(groups):
        if not mb.f:
            continue
        ob = mb.build(coll, sharp_angle=30)
        shift = Matrix.Rotation(rot_z, 3, 'Z') @ Vector((gshift[g], PLANK_PHASE, 0))
        ob.location = Vector(origin) - shift
        ob.rotation_euler = (0, 0, rot_z)
        obs.append(ob)
    return obs


def pile_top_z(rnd, tall_p=0.25):
    if rnd.random() < tall_p:
        return DECK_Z + rnd.uniform(1.0, 1.9), True
    return DECK_Z + rnd.uniform(0.08, 0.45), False


class PileSet:
    """Collects piles, their tops (for caps/whipping) and bolt points."""

    def __init__(self, rnd):
        self.rnd = rnd
        self.mb = MB('Dock_Piles')
        self.tops = []   # (top_center Vector, tall, r)
        self.bolts = []  # (point, direction)

    def add(self, x, y, top=None, tall_p=0.25, force_tall=False, r=None):
        rnd = self.rnd
        r = r or PILE_R * rnd.uniform(0.92, 1.1)
        zt, tall = pile_top_z(rnd, 1.0 if force_tall else tall_p)
        if top is not None:
            zt, tall = top
        tilt = math.radians(rnd.uniform(0.3, 1.6))
        az = rnd.uniform(0, 2 * math.pi)
        # pile passes through (x, y) at deck level
        dx, dy = math.sin(tilt) * math.cos(az), math.sin(tilt) * math.sin(az)
        base = Vector((x + dx * (PILE_BOTTOM - DECK_Z), y + dy * (PILE_BOTTOM - DECK_Z), PILE_BOTTOM))
        topp = Vector((x + dx * (zt - DECK_Z), y + dy * (zt - DECK_Z), zt))
        tc = add_pile(self.mb, M('Wood_Pile'), base, topp, r, rnd, cap_angle=rnd.uniform(0, 0.12))
        self.tops.append((tc, tall, r))
        return (Vector((x, y, 0)), Vector((dx, dy, 1)).normalized())

    @staticmethod
    def at_z(p, z):
        """point on a pile axis (from add's return) at height z"""
        base, d = p
        return Vector((base.x + d.x / d.z * (z - DECK_Z), base.y + d.y / d.z * (z - DECK_Z), z))


def build_dock(coll, rnd):
    wood = M('Wood_Dock')
    galv = M('Metal_Galvanized')
    rubber = M('Rubber')
    ps = PileSet(rnd)
    frame = MB('Dock_Framing')        # stringers, headers, braces, fascia, rub rails
    hw = MB('Dock_Hardware')          # bolts, washers, hangers
    info = {'piles': ps}

    def bolt(p, d, L=0.34):
        d = Vector(d).normalized()
        a, b = Vector(p) - d * L / 2, Vector(p) + d * L / 2
        hw.cyl_between(galv, a, b, 0.009, 6)
        for q, s in ((a, 1), (b, -1)):
            M4 = Matrix.Translation(q + d * s * 0.004) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
            hw.cyl(galv, 0.026, 0.004, 10, M4 @ Matrix.Translation((0, 0, -0.002)), smooth=False)
            hw.cyl(galv, 0.016, 0.014, 6, M4 @ Matrix.Translation((0, 0, 0.002 if s < 0 else -0.016)), smooth=False)

    def member(a, b, w, h, roll=0.0, mat=None):
        frame.box_between(mat or wood, a, b, w, h, bevel=0.004, roll=roll)

    zs_top = DECK_Z - PLANK_T          # stringer top 1.16
    STR_H = 0.24
    HDR_H = 0.24
    zh_top = zs_top - STR_H            # header top

    def bent(p_a, p_b, along, brace=True, more=()):
        """Headers on both faces of a pile row + X-braces. p_a/p_b end pile handles (more = middle piles);
        along = unit dir of the stringers."""
        row = [p_a, *more, p_b]
        a0 = PileSet.at_z(p_a, zh_top - HDR_H / 2)
        b0 = PileSet.at_z(p_b, zh_top - HDR_H / 2)
        span = (b0 - a0).normalized()
        for s in (-1, 1):
            off = along * s * (PILE_R + 0.03)
            ext = span * 0.22
            member(a0 - ext + off, b0 + ext + off, 0.06, HDR_H, roll=0.0)
        # through bolts
        for pp in row:
            p = PileSet.at_z(pp, zh_top - HDR_H / 2)
            for dz in (-0.06, 0.06):
                bolt(p + Vector((0, 0, dz)), along, 2 * PILE_R + 0.2)
        if brace:
            za, zb = zh_top - HDR_H - 0.05, -0.95
            off = along * -(PILE_R + 0.09)
            pairs = []
            for u, v in zip(row, row[1:]):
                pairs += [(u, v), (v, u)]
            for (p, q) in pairs:
                a = PileSet.at_z(p, za) + off
                b = PileSet.at_z(q, zb) + off
                member(a, b, 0.05, 0.2, roll=0.0)
                bolt(PileSet.at_z(p, za - 0.06), along, 2 * PILE_R + 0.24)
                bolt(PileSet.at_z(q, zb + 0.06), along, 2 * PILE_R + 0.24)

    # ---------------- main pier piles + bents
    px = PIER_HALF + 0.20
    ex = Vector((1, 0, 0))
    ey = Vector((0, 1, 0))
    pier_piles = []
    for j, y in enumerate(BENT_Y):
        yj = y + (rnd.uniform(-0.08, 0.08) if 0 < j < len(BENT_Y) - 1 else 0)
        if j == 0:
            yj = y - 0.05
        # east piles near the finger slips are taller mooring piles
        tall_e = any(abs(yj - fy) < 2.0 for (_, _, fy) in FINGERS)
        pa = ps.add(PIER_X - px, yj, tall_p=0.15)
        pb = ps.add(PIER_X + px, yj, tall_p=0.6 if tall_e else 0.2)
        pier_piles.append((pa, pb, yj))
        if j == 0:
            # landing's outer bent continues west from the pier root
            lp = [ps.add(x, yj, tall_p=0.1) for x in (LANDING[0] - 0.15, LANDING[0] + 2.6)]
            bent(lp[0], pb, ey, more=(lp[1], pa))
        else:
            bent(pa, pb, ey)
    # longitudinal braces in every other span (outer faces of the piles)
    for j in range(0, len(pier_piles) - 1, 2):
        for side in (0, 1):
            p, q = pier_piles[j][side], pier_piles[j + 1][side]
            sx = -1 if side == 0 else 1
            off = ex * sx * (PILE_R + 0.03)
            member(PileSet.at_z(p, zh_top - HDR_H - 0.1) + off, PileSet.at_z(q, -0.9) + off, 0.05, 0.2, roll=0.0)
    # stringers (4) along the pier, from the landing to the T-head rim
    sxs = [-1.07, -0.36, 0.36, 1.07]
    for sx in sxs:
        a = Vector((PIER_X + sx, LANDING[3] - 0.1, zs_top - STR_H / 2))
        b = Vector((PIER_X + sx, PIER_Y1 + 0.05, zs_top - STR_H / 2))
        member(a, b, 0.05, STR_H, roll=0.0)
    # fascia boards along the deck edges
    for sx in (-1, 1):
        x = PIER_X + sx * (PIER_HALF + 0.02)
        frame.box(wood, (0.04, PIER_Y1 - LANDING[3], 0.2), loc=(x, (PIER_Y1 + LANDING[3]) / 2, DECK_Z - PLANK_T - 0.1),
                  bevel=0.004)
    deck_section('Dock_Deck_Main', coll, (PIER_X - PIER_HALF, PIER_Y0, 0), 0.0, 2 * PIER_HALF, PIER_Y1 - PIER_Y0, rnd)

    # ---------------- landing (root platform, on the seawall cap + one pile bent)
    lx0, lx1, ly0, ly1 = LANDING
    # ledger on the wall cap face
    member(Vector((lx0 - 0.1, WALL_Y + CAP_OVERHANG + 0.04, zs_top - 0.12)),
           Vector((lx1 + 0.1, WALL_Y + CAP_OVERHANG + 0.04, zs_top - 0.12)), 0.075, 0.24, roll=0.0)
    for x in [lx0 + 0.3 + 0.9 * i for i in range(9)]:
        bolt(Vector((x, WALL_Y + CAP_OVERHANG + 0.04, zs_top - 0.12)), ey, 0.22)
    # landing stringers along Y every ~0.6 m from cap to outer header
    x = lx0 + 0.1
    while x < lx1 - 0.05:
        member(Vector((x, ly0 + 0.36, zs_top - 0.12)), Vector((x, ly1 + 0.12, zs_top - 0.12)), 0.05, 0.24, roll=0.0)
        x += 0.6
    # sleepers on the cap top under the landing's south end
    frame.box(wood, (lx1 - lx0, 0.14, 0.05), loc=((lx0 + lx1) / 2, ly0 + 0.18, WALL_TOP + 0.025), bevel=0.004)
    frame.box(wood, (lx1 - lx0 + 0.1, 0.04, 0.2), loc=((lx0 + lx1) / 2, ly1 + 0.24, DECK_Z - PLANK_T - 0.1), bevel=0.004)
    frame.box(wood, (0.04, ly1 - ly0, 0.2), loc=(lx0 - 0.02, (ly0 + ly1) / 2, DECK_Z - PLANK_T - 0.1), bevel=0.004)
    deck_section('Dock_Deck_Landing', coll, (lx1, ly0, 0), math.pi / 2, ly1 - ly0, lx1 - lx0, rnd)

    # ---------------- steps up to the shop deck opening
    steps = MB('Dock_Steps')
    sx0, sx1 = STEP_X
    ysd, zsd = SHOP_DECK
    tread_z = 1.4
    for yy0, yy1, zt in ((ysd, ly0 + 0.0, tread_z),):
        # tread from 2 planks
        for i in range(2):
            plank(steps, wood, sx0, sx1, yy0 + 0.07 + i * 0.14, zt + rnd.uniform(-0.002, 0.002), PLANK_W, PLANK_T, rnd)
    # risers / stringers of the step box
    steps.box(wood, (sx1 - sx0, 0.03, tread_z - PLANK_T - WALL_TOP + 0.04),
              loc=((sx0 + sx1) / 2, ly0 + 0.015, (tread_z - PLANK_T + WALL_TOP) / 2), bevel=0.003)
    for x in (sx0 + 0.03, (sx0 + sx1) / 2, sx1 - 0.03):
        steps.box(wood, (0.05, ly0 - ysd + 0.05, tread_z - PLANK_T - WALL_TOP),
                  loc=(x, (ysd + ly0) / 2, (tread_z - PLANK_T + WALL_TOP) / 2), bevel=0.003)
    # handrails each side: posts + top rail + mid rail
    for x in (sx0 - 0.05, sx1 + 0.05):
        for y, zb in ((ysd + 0.05, tread_z - PLANK_T), (ly0 + 0.6, DECK_Z)):
            steps.box(wood, (0.09, 0.09, 1.0), loc=(x, y, zb + 0.5 - 0.0), bevel=0.006)
        a, b = Vector((x, ysd + 0.0, tread_z + 0.9)), Vector((x, ly0 + 0.65, DECK_Z + 0.95))
        steps.box_between(wood, a, b, 0.09, 0.04, bevel=0.006)
        a, b = Vector((x, ysd + 0.05, tread_z + 0.45)), Vector((x, ly0 + 0.6, DECK_Z + 0.48))
        steps.box_between(wood, a, b, 0.04, 0.09, bevel=0.004)
    steps.build(coll, sharp_angle=35)

    # ---------------- T-head
    tx0, tx1, ty0, ty1 = THEAD
    tbx = [-36.85, -33.45, -30.0, -26.55, -23.15]
    t_piles = []
    for i, x in enumerate(tbx):
        xx = x + (rnd.uniform(-0.06, 0.06) if 0 < i < 4 else 0)
        corner = i in (0, 4)
        pn = ps.add(xx, ty1 + 0.18, force_tall=corner or i == 2, tall_p=0.5)
        if abs(x - PIER_X) < 0.1:
            # under the pier deck: pile cut off below the stringers
            pso = ps.add(xx, ty0 - 0.18, top=(zh_top - 0.03, False))
        else:
            pso = ps.add(xx, ty0 - 0.18, force_tall=corner, tall_p=0.3)
        t_piles.append((pso, pn, xx))
        bent(pso, pn, ex)
    for k in range(len(t_piles) - 1):
        p, q = t_piles[k][1], t_piles[k + 1][1]
        member(PileSet.at_z(p, zh_top - HDR_H - 0.1) + ey * (PILE_R + 0.03),
               PileSet.at_z(q, -0.9) + ey * (PILE_R + 0.03), 0.05, 0.2)
    for sy in (ty0 + 0.12, ty0 + 1.0, ty0 + 2.0, ty1 - 0.12):
        member(Vector((tx0 + 0.05, sy, zs_top - STR_H / 2)), Vector((tx1 - 0.05, sy, zs_top - STR_H / 2)), 0.05, STR_H,
               roll=0.0)
    # rim + rub rails on the three water sides
    for (a, b) in (((tx0, ty1 + 0.02), (tx1, ty1 + 0.02)), ((tx0 - 0.02, ty0), (tx0 - 0.02, ty1)),
                   ((tx1 + 0.02, ty0), (tx1 + 0.02, ty1)), ((tx0, ty0 - 0.02), (PIER_X - PIER_HALF, ty0 - 0.02)),
                   ((PIER_X + PIER_HALF, ty0 - 0.02), (tx1, ty0 - 0.02))):
        member(Vector((*a, DECK_Z - PLANK_T - 0.1)), Vector((*b, DECK_Z - PLANK_T - 0.1)), 0.04, 0.2, roll=0.0)
    rub_rail(frame, hw, wood, rubber, galv, [((tx0 - 0.25, ty1 + 0.36), (tx1 + 0.25, ty1 + 0.36))], ey)
    rub_rail(frame, hw, wood, rubber, galv, [((tx0 - 0.065, ty0 - 0.02), (tx0 - 0.065, ty1 + 0.05))], -ex)
    rub_rail(frame, hw, wood, rubber, galv, [((tx1 + 0.065, ty0 - 0.02), (tx1 + 0.065, ty1 + 0.05))], ex)
    deck_section('Dock_Deck_THead', coll, (tx1, ty0, 0), math.pi / 2, ty1 - ty0, tx1 - tx0, rnd)

    # ---------------- finger piers (east side)
    f_info = []
    for fi, (fx0, fx1, fy) in enumerate(FINGERS):
        fps = []
        for x in (fx0 + 3.0, fx1 - 0.1):
            pa = ps.add(x, fy - FINGER_HALF - 0.17, tall_p=0.7 if x > fx1 - 1 else 0.3)
            pb = ps.add(x, fy + FINGER_HALF + 0.17, tall_p=0.7 if x > fx1 - 1 else 0.3)
            bent(pa, pb, ex, brace=True)
            fps.append((pa, pb))
        for sy in (-0.42, 0.0, 0.42):
            member(Vector((fx0 - 0.02, fy + sy, zs_top - 0.1)), Vector((fx1 + 0.12, fy + sy, zs_top - 0.1)), 0.05, 0.2,
                   roll=0.0)
        for sy in (-1, 1):
            member(Vector((fx0, fy + sy * (FINGER_HALF + 0.02), DECK_Z - PLANK_T - 0.1)),
                   Vector((fx1, fy + sy * (FINGER_HALF + 0.02), DECK_Z - PLANK_T - 0.1)), 0.04, 0.2, roll=0.0)
        member(Vector((fx1 + 0.02, fy - FINGER_HALF, DECK_Z - PLANK_T - 0.1)),
               Vector((fx1 + 0.02, fy + FINGER_HALF, DECK_Z - PLANK_T - 0.1)), 0.04, 0.2, roll=0.0)
        rub_rail(frame, hw, wood, rubber, galv, [((fx0 + 0.3, fy - FINGER_HALF - 0.36), (fx1 + 0.2, fy - FINGER_HALF - 0.36))], -ey)
        rub_rail(frame, hw, wood, rubber, galv, [((fx0 + 0.3, fy + FINGER_HALF + 0.36), (fx1 + 0.2, fy + FINGER_HALF + 0.36))], ey)
        deck_section(f'Dock_Deck_Finger_{fi + 1}', coll, (fx1, fy - FINGER_HALF, 0), math.pi / 2, 2 * FINGER_HALF,
                     fx1 - fx0, rnd, x_overhang=0.03)
        f_info.append(fps)
    info['fingers'] = f_info
    info['pier_piles'] = pier_piles
    info['thead_piles'] = t_piles

    # ---------------- pile caps (white cones) and rope whipping on pile tops
    caps = MB('Dock_PileCaps')
    whip = MB('Dock_PileWhipping')
    white = M('Plastic_Tint')
    rope = M('Rope')
    for i, (tc, tall, r) in enumerate(ps.tops):
        u = rnd.random()
        if tall and u < 0.55 or (not tall and u < 0.18):
            caps.lathe(white, [(r + 0.006, -0.07), (r + 0.012, -0.065), (r + 0.014, 0.0), (r + 0.01, 0.012),
                           (r * 0.5, 0.075), (r * 0.12, 0.1), (0.0, 0.104)], 20,
                       Matrix.Translation(tc + Vector((0, 0, 0.0))), smooth=False, close_bottom=True)
        elif tall and u < 0.9:
            z0 = tc.z - rnd.uniform(0.25, 0.45)
            turns = rnd.randint(9, 14)
            pts = []
            h = 0.026 * turns
            for k in range(turns * 14 + 1):
                a = 2 * math.pi * k / 14
                pts.append(Vector((tc.x + math.cos(a) * (r * 0.97 + 0.011), tc.y + math.sin(a) * (r * 0.97 + 0.011),
                                   z0 - h + h * k / (turns * 14))))
            whip.tube(rope, pts, 0.012, 6, caps=True)
    caps.build(coll, sharp_angle=30, color=(0.62, 0.63, 0.61))
    whip.build(coll)

    ps.mb.build(coll)
    frame.build(coll, sharp_angle=35)
    hw.build(coll, sharp_angle=40)
    return info


def rub_rail(frame, hw, wood, rubber, galv, segs, outward):
    """Timber rub rail outside the piles with a black rubber D-strip on its face."""
    for (a, b) in segs:
        a3 = Vector((a[0], a[1], DECK_Z - 0.12))
        b3 = Vector((b[0], b[1], DECK_Z - 0.12))
        frame.box_between(wood, a3, b3, 0.05, 0.16, bevel=0.006)
        d = (b3 - a3)
        prof_c = a3 + outward * 0.04
        pts = [prof_c + d * t for t in (0, 1)]
        # D strip as a half-tube (full tube is fine, mostly hidden)
        frame.tube(rubber, pts, 0.03, 10, caps=True)
