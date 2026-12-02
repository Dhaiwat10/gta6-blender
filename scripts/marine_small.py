"""AST_Dinghy (3 m lapstrake wooden rowboat, tired paint) and AST_Kayak (3.6 m sit-on-top)."""
import math
import bmesh
from mathutils import Vector

import marine_geo as G
import marine_mats as MM
import marine_fittings as F
from marine_geo import MB, T, R, sstep, clamp
from marine_hull import Hull

DINGHY_TOP = (0.30, 0.52, 0.52)      # faded teal topsides
DINGHY_BOTTOM = (0.45, 0.16, 0.10)   # old copper-red bottom
DINGHY_INSIDE = (0.74, 0.71, 0.60)   # buff interior
BAILER_COLOR = (0.85, 0.85, 0.80)
KAYAK_COLOR = (0.88, 0.42, 0.12)
PADDLE_COLOR = (0.95, 0.76, 0.10)
THICK = 0.016
N_PLANK = 6


# ================================================================== dinghy
def d_beam(u):
    if u < 0.45:
        return 0.42 + 0.20 * math.sin(u / 0.45 * math.pi / 2)
    v = (u - 0.45) / 0.55
    return 0.62 * max(0.0, 1 - v ** 2) ** 0.65


def d_sheer(u):
    z = 0.37 + 0.16 * clamp((u - 0.4) / 0.6) ** 2
    if u < 0.4:
        z += 0.05 * (1 - u / 0.4) ** 2
    return z


def d_keel(u):
    z = -0.12
    if u < 0.3:
        z += 0.10 * (1 - u / 0.3) ** 2
    if u > 0.6:
        z += 0.27 * sstep((u - 0.6) / 0.4) ** 1.5
    return z


def d_expo(u):
    return 0.65 + 0.35 * (1 - sstep(u / 0.3)) + 0.45 * sstep((u - 0.6) / 0.4)


class OpenHull(Hull):
    def base(self, u, t):
        hb, zs, zk, a = d_beam(u), d_sheer(u), d_keel(u), d_expo(u)
        s = math.sin(t * math.pi / 2)
        return (hb * (s ** a if s > 0 else 0.0), zk + (zs - zk) * (1 - math.cos(t * math.pi / 2)))

    def normal(self, u, t):
        e = 1e-3
        y0, z0 = self.base(u, max(t - e, 0))
        y1, z1 = self.base(u, min(t + e, 1))
        dy, dz = y1 - y0, z1 - z0
        n = Vector((dz, -dy))
        if n.length < 1e-9:
            return Vector((0, -1))
        n.normalize()
        if n.x < 0 and n.y > 0:
            n = -n
        return n

    def half(self, u):
        pts, tags = [self.base(u, 0.0)], []
        lap = 0.011
        for k in range(N_PLANK):
            t0, t1 = k / N_PLANK, (k + 1) / N_PLANK
            if k > 0:
                p = Vector(self.base(u, t0)) + self.normal(u, t0) * lap
                pts.append(tuple(p))
            pts.append(self.base(u, (t0 + t1) / 2))
            pts.append(self.base(u, t1))
        i_sheer = len(pts) - 1
        ys, zs = pts[-1]
        pts.append((max(ys - THICK, 0.0), zs))
        nin = 10
        for i in range(nin, -1, -1):
            t = i / nin
            p = Vector(self.base(u, t)) - self.normal(u, t) * THICK
            pts.append((max(p.x, 0.0) if i > 0 else 0.0, p.y if i > 0 else self.base(u, 0)[1] + THICK))
        tags = ['hull'] * i_sheer + ['cap'] + ['inner'] * (nin + 1)
        return pts, tags, i_sheer

    def inner_y(self, x, z):
        y = self.y_at(x, z)
        return None if y is None else max(y - THICK - 0.004, 0.0)


def make_dinghy_hull():
    return OpenHull(L=3.0, x_t=-1.45, beam=d_beam, sheer=d_sheer, keel=d_keel,
                    chine_frac=lambda u: 0.8, deadrise=lambda u: 10, flare=lambda u: 1.0, deck=lambda u: 0.0,
                    rake=0.30, rake_u0=0.55, t_rake_deg=-16, u_tr=0.06)


def _keep(z_cut, below):
    def post(bm):
        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, 0, z_cut), plane_no=(0, 0, 1), dist=1e-5)
        kill = [f for f in bm.faces if (f.calc_center_median().z > z_cut) == below]
        bmesh.ops.delete(bm, geom=kill, context='FACES')
    return post


def build_dinghy(coll):
    H = make_dinghy_hull()
    paint = MM.lib('Wood_Painted')
    wood = MM.lib('Wood_Dock')
    galv = MM.lib('Metal_Galvanized')
    rope = MM.lib('Rope')
    v, f, t = H.geo(90)
    objs = []
    zc = 0.035
    objs.append(MB().add_tagged(v, f, t, {'hull': paint, 'transom': paint}).build(
        'Dinghy_Hull_Topsides', coll, smooth_angle=35, merge=1e-5, post=_keep(zc, False), color=DINGHY_TOP))
    objs.append(MB().add_tagged(v, f, t, {'hull': paint, 'transom': paint}).build(
        'Dinghy_Hull_Bottom', coll, smooth_angle=35, merge=1e-5, post=_keep(zc, True), color=DINGHY_BOTTOM))
    mbi = MB().add_tagged(v, f, t, {'inner': paint, 'cap': paint})

    # ribs (frames) following the inner surface
    for k in range(9):
        u = 0.09 + k * (0.84 - 0.09) / 8
        path = []
        for i in range(-12, 13):
            tt = abs(i) / 12
            p = Vector(H.base(u, tt)) - H.normal(u, tt) * (THICK + 0.008)
            y = p.x * (1 if i >= 0 else -1)
            path.append((H.xmap(u, abs(y), p.y), y, p.y))
        mbi.add(G.sweep(path, G.rrect2d(0.034, 0.016, 0.005, 1), up=(1, 0, 0), fixed_up=True), paint)
    objs.append(mbi.build('Dinghy_Interior', coll, smooth_angle=40, merge=1e-5, color=DINGHY_INSIDE))

    # transom plank (wineglass, raked aft)
    half = [H.base(0.0, i / 16) for i in range(17)]
    ring = [(-y, z) for y, z in reversed(half[1:])] + half + [(half[-1][0] * 0.5, half[-1][1] + 0.035),
                                                              (0.0, half[-1][1] + 0.045), (-half[-1][0] * 0.5, half[-1][1] + 0.035)]
    xs = lambda z: H.xmap(0.0, 0.0, z) - 0.004
    n = len(ring)
    vt = [(xs(z), y, z) for y, z in ring] + [(xs(z) + 0.028, y * 0.97, z) for y, z in ring]
    ft = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    mbt = MB().add((vt, ft), paint, smooth=False)
    objs.append(mbt.build('Dinghy_Transom', coll, smooth_angle=30, color=DINGHY_TOP))

    # bare wood: keel + stem, gunwale rails, thwarts, risers, breasthook, oars
    mbw = MB()
    kp = [(H.xmap(u, 0, d_keel(u)) + 0.0, 0.0, d_keel(u) - 0.016) for u in [i / 30 for i in range(30)]]
    zk1, zs1 = d_keel(1.0), d_sheer(1.0)
    kp += [(H.xmap(1.0, 0, z) + 0.016, 0.0, z) for z in [zk1 + (zs1 + 0.03 - zk1) * i / 8 for i in range(9)]]
    kp = G.catmull(kp[::2] + [kp[-1]], 4)
    mbw.add(G.sweep(kp, G.rrect2d(0.036, 0.034, 0.008, 1), up=(0, 1, 0), fixed_up=True), wood)
    for side in (-1, 1):
        ow = H.sheer_path(side, inset=-0.012, dz=-0.012, u0=0.0, u1=0.985, n=40)
        mbw.add(G.sweep(ow, G.rrect2d(0.042, 0.026, 0.008, 2), up=(0, 0, 1), fixed_up=True), wood)
        iw = H.sheer_path(side, inset=THICK + 0.014, dz=-0.016, u0=0.01, u1=0.93, n=36)
        mbw.add(G.sweep(iw, G.rrect2d(0.040, 0.024, 0.006, 1), up=(0, 0, 1), fixed_up=True), wood)
    # breasthook at the bow
    ub = 0.94
    yb = d_beam(ub) - THICK
    xb = H.xmap(ub, yb, d_sheer(ub))
    xt_ = H.xmap(0.995, 0, d_sheer(0.995))
    mbw.add(([(xb, -yb, d_sheer(ub) - 0.005), (xb, yb, d_sheer(ub) - 0.005), (xt_, 0, d_sheer(0.995) - 0.005),
              (xb, -yb, d_sheer(ub) - 0.03), (xb, yb, d_sheer(ub) - 0.03), (xt_, 0, d_sheer(0.995) - 0.03)],
             [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)]), wood, smooth=False)
    thwarts = []
    for (u, depth) in ((0.12, 0.40), (0.50, 0.23), (0.79, 0.20)):
        x = H.x_t + u * H.L
        zt = d_sheer(u) - 0.17
        yi = H.inner_y(x, zt) or 0.4
        mbw.add(G.rbox((x, 0, zt + 0.012), (depth, 2 * yi - 0.01, 0.025), 0.006, 1), wood)
        thwarts.append((x, zt + 0.025, yi))
        if u == 0.50:
            mbw.add(G.rbox((x, 0, zt - 0.20), (0.05, 0.05, 0.40), 0.005, 1), wood)   # mid pillar
    for side in (-1, 1):
        rs = []
        for i in range(25):
            u = 0.07 + i * (0.86 - 0.07) / 24
            x = H.x_t + u * H.L
            zr = d_sheer(u) - 0.17 - 0.012
            yi = H.inner_y(x, zr)
            if yi is not None:
                rs.append((x, side * (yi - 0.04), zr))
        mbw.add(G.sweep(rs, G.rrect2d(0.024, 0.07, 0.004, 1), up=(0, 0, 1), fixed_up=True), wood)
    # oarlocks
    xo = thwarts[1][0] - 0.28
    uo = H.u_of_x(xo)
    for side in (-1, 1):
        yo = side * (d_beam(uo) - 0.005)
        zo = d_sheer(uo)
        mbw.add(G.rbox((xo, yo, zo + 0.008), (0.16, 0.06, 0.022), 0.005, 1), wood)
        mbw.add(G.cyl((xo, yo, zo + 0.01), (xo, yo, zo + 0.045), 0.009, 10), galv)
        mbw.add(G.torus(0.032, 0.006, 16, 6, arc=math.pi), galv, M=T(xo, yo, zo + 0.077) @ R('X', 90) @ R('Z', 180))
    objs.append(mbw.build('Dinghy_Woodwork', coll, smooth_angle=40, recalc=True))

    # oars shipped fore-and-aft on the thwarts, blades forward
    mbo = MB()
    for side, dx in ((-1, 0.0), (1, 0.08)):
        a = Vector((thwarts[0][0] - 0.12 + dx, side * 0.17, thwarts[0][1] + 0.024))
        b = Vector((thwarts[2][0], side * 0.20, thwarts[2][1] + 0.024))
        d = (b - a).normalized()
        p0 = a - d * 0.05
        mbo.add(G.cyl(p0, p0 + d * 0.16, 0.017, 12), wood)
        mbo.add(G.cyl(p0 + d * 0.16, p0 + d * 1.45, 0.024, 12, r1=0.022), wood)
        mbo.add(G.cyl(p0 + d * 0.62, p0 + d * 0.82, 0.027, 12), MM.lib('Rubber'))
        q = d.to_track_quat('X', 'Z').to_matrix().to_4x4()
        blade = G.loft_x([(0.0, 0, 0, 0.022, 0.016), (0.08, 0, 0, 0.03, 0.012), (0.25, 0, 0, 0.065, 0.008, 2.6),
                          (0.55, 0, 0, 0.075, 0.006, 3.0), (0.63, 0, 0, 0.06, 0.006, 3.0), (0.65, 0, 0, 0.03, 0.005)], 16)
        mbo.add(blade, wood, M=T(*(p0 + d * 1.45)) @ q @ R('X', 4 + 8 * side))
    objs.append(mbo.build('Dinghy_Oars', coll, smooth_angle=40))

    # rainwater in the bottom
    zw = d_keel(0.5) + THICK + 0.05
    rows = []
    for i in range(41):
        x = -1.4 + 2.8 * i / 40
        yi = H.inner_y(x, zw)
        rows.append((x, yi if yi and yi > 0.004 else 0.0))
    valid = [r for r in rows if r[1] > 0]
    xs0, xs1 = valid[0][0] - 0.02, valid[-1][0] + 0.02
    wr = []
    for i in range(31):
        x = xs0 + (xs1 - xs0) * i / 30
        yi = H.inner_y(x, zw) or 0.0
        wr.append([(x, -yi + 2 * yi * j / 6, zw) for j in range(7)])
    vw, fw = G.loft(wr, closed=False)
    objs.append(MB().add((vw, fw), MM.bilge_water()).build('Dinghy_Rainwater', coll, smooth_angle=None, recalc=False))

    # bailer (cut-down bleach jug), floating/resting in the water
    def scoop(u, v):
        th = math.pi * (v - 0.5) * 1.15
        w = 0.07 * (0.55 + 0.45 * sstep(u * 3))
        h = 0.085 * (1 - 0.55 * u)
        return Vector((0.22 * u, w * math.sin(th), h * (1 - math.cos(th)) * 1.4 - 0.0))
    mbb = MB().add(G.grid_surface(scoop, 10, 12, thick=0.003), MM.lib('Plastic_Tint'))
    mbb.add(G.tube(G.catmull([(0.0, 0.0, 0.05), (-0.02, 0.0, 0.10), (0.03, 0.0, 0.125), (0.08, 0.0, 0.11)], 5), 0.012, 8),
            MM.lib('Plastic_Tint'))
    Mb = T(-0.55, 0.12, d_keel(0.37) + THICK + 0.012) @ R('Z', 140) @ R('X', 9)
    o = mbb.build('Dinghy_Bailer', coll, smooth_angle=50, color=BAILER_COLOR)
    o.data.transform(Mb)
    objs.append(o)

    # frayed painter: bow eye, over the stem head, loose bights on the bottom
    ze = 0.33
    xe = H.xmap(1.0, 0, ze) + 0.035
    mbp = MB()
    mbp.add(G.torus(0.025, 0.006, 16, 6), galv, M=T(xe, 0, ze) @ R('X', 90))
    pts = [(xe, 0.0, ze - 0.025), (xe + 0.05, 0.02, ze - 0.03), (xe + 0.07, 0.03, ze + 0.06),
           (H.xmap(1.0, 0, zs1) + 0.04, 0.02, zs1 + 0.045), (H.xmap(0.97, 0, zs1) - 0.02, 0.03, zs1 + 0.02)]
    for k, x in enumerate((1.05, 0.85, 0.78, 0.62, 0.70, 0.52, 0.40)):
        u = H.u_of_x(x)
        zb = d_keel(u) + THICK + 0.012
        y = (0.09, -0.06, 0.10, 0.04, -0.12, -0.05, 0.08)[k]
        if k == 0:
            pts.append((x + 0.1, 0.03, zb + 0.2))
        pts.append((x, y, zb))
    path = G.catmull(pts, 6)
    mbp.add(G.tube(path, 0.007, 8), rope)
    mbp.add(F.frayed_end(path[-1], Vector(path[-1]) - Vector(path[-2]), 0.007, 3, 0.06, seed=11), rope)
    objs.append(mbp.build('Dinghy_Painter', coll, smooth_angle=60))
    return objs, H


# ================================================================== kayak
K_L = 3.6


def k_hw(u):
    return 0.40 * math.sin(math.pi * u) ** (0.62 if u < 0.5 else 0.75)


def k_zc(u):
    return 0.075 + 0.11 * abs(2 * u - 1) ** 3


def k_ht(u):
    return 0.13 + 0.05 * sstep((u - 0.68) / 0.2) * (1 - sstep((u - 0.93) / 0.07))


def k_hb(u):
    return 0.135 * math.sin(math.pi * u) ** 0.45


def win(u, a, b, e=0.03):
    return sstep((u - a) / e) * (1 - sstep((u - b) / e))


def well_depth(u, y):
    seat = win(u, 0.33, 0.57) * (1 - sstep((abs(y) - 0.24) / 0.045)) * 0.155
    foot = win(u, 0.55, 0.69) * (1 - sstep((abs(y) - 0.21) / 0.04)) * 0.105
    tank = win(u, 0.10, 0.27) * (1 - sstep((abs(y) - 0.23) / 0.04)) * 0.085
    return max(seat, foot, tank)


def k_point(u, a):
    hw, zc = k_hw(u), k_zc(u)
    c, s = math.cos(a), math.sin(a)
    y = hw * G.se(c, 1, 3.4)
    if s >= 0:
        z = zc + k_ht(u) * G.se(s, 1, 2.2)
        z -= well_depth(u, y) * (s ** 0.3)
    else:
        z = zc + k_hb(u) * G.se(s, 1, 2.8)
        z -= 0.012 * math.exp(-(y / 0.035) ** 2)
    return (-K_L / 2 + u * K_L, y, z)


def deck_z(u, y):
    return k_point(u, math.acos(clamp(y / max(k_hw(u), 1e-4), -1, 1)))[2]


def build_kayak(coll):
    tint = MM.lib('Plastic_Tint')
    rub = MM.lib('Rubber')
    n = 64
    rings = []
    for i in range(1, 120):
        u = i / 120
        rings.append([k_point(u, G.TAU * j / n) for j in range(n)])
    v, f = G.loft(rings, True, False, False)
    tipS, tipB = (-K_L / 2 - 0.004, 0, k_zc(0) + 0.02), (K_L / 2 + 0.004, 0, k_zc(1) + 0.03)
    i0 = len(v)
    v = v + [tipS, tipB]
    last = (len(rings) - 1) * n
    for j in range(n):
        f.append((i0, (j + 1) % n, j))
        f.append((last + j, last + (j + 1) % n, i0 + 1))
    objs = [MB().add((v, f), tint).build('Kayak_Hull', coll, smooth_angle=50, color=KAYAK_COLOR)]

    mb = MB()
    # hatches: round day hatch and oval bow hatch
    for (u, rx, ry) in ((0.735, 0.11, 0.11), (0.86, 0.17, 0.12)):
        x = -K_L / 2 + u * K_L
        z = deck_z(u, 0.0)
        mb.add(G.loft_z([(z - 0.01, x, 0, rx + 0.015, ry + 0.015, 2.2), (z + 0.012, x, 0, rx + 0.012, ry + 0.012, 2.2),
                         (z + 0.022, x, 0, rx - 0.01, ry - 0.01, 2.2), (z + 0.026, x, 0, rx * 0.6, ry * 0.6, 2.2)], 40), rub)
    # pad eyes + bungees: bow deck criss-cross and tank well
    def deck_pt(u, y, dz=0.006):
        return (-K_L / 2 + u * K_L, y, deck_z(u, y) + dz)
    for (ua, ub, yw) in ((0.90, 0.95, 0.13), (0.11, 0.26, 0.22)):
        eyes = [(ua, -yw), (ua, yw), (ub, -yw * 0.8), (ub, yw * 0.8)]
        if ua < 0.5:
            eyes = [(ua, -0.25), (ua, 0.25), ((ua + ub) / 2, -0.27), ((ua + ub) / 2, 0.27), (ub, -0.25), (ub, 0.25)]
        for (uu, yy) in eyes:
            mb.add(G.torus(0.012, 0.004, 10, 5), rub, M=T(*deck_pt(uu, yy, 0.004)))
        segs = [(0, 3), (1, 2), (0, 1), (2, 3)] if len(eyes) == 4 else [(0, 3), (1, 2), (2, 5), (3, 4), (0, 1), (4, 5)]
        for a, b in segs:
            pa, pb = eyes[a], eyes[b]
            pts = []
            for k in range(9):
                tt = k / 8
                uu = pa[0] + (pb[0] - pa[0]) * tt
                yy = pa[1] + (pb[1] - pa[1]) * tt
                pts.append(deck_pt(uu, yy, 0.009 + 0.005 * math.sin(math.pi * tt)))
            mb.add(G.tube(pts, 0.0035, 6), rub)
    # carry toggles
    for u, s in ((0.012, -1), (0.988, 1)):
        x = -K_L / 2 + u * K_L
        z = k_zc(u) + 0.05
        mb.add(G.tube(G.catmull([(x - s * 0.03, -0.02, z), (x + s * 0.03, -0.03, z - 0.06), (x + s * 0.04, 0.0, z - 0.08),
                                 (x + s * 0.03, 0.03, z - 0.06), (x - s * 0.03, 0.02, z)], 4), 0.004, 6), MM.lib('Rope'))
        mb.add(G.cyl((x + s * 0.04, -0.045, z - 0.08), (x + s * 0.04, 0.045, z - 0.08), 0.012, 10), rub)
    # scupper holes in the seat/foot well
    for (u, y) in ((0.40, 0.10), (0.40, -0.10), (0.62, 0.08), (0.62, -0.08), (0.20, 0.0)):
        p = deck_pt(u, y, 0.002)
        mb.add(G.disk(0.018, 14, 0.0), rub, M=T(*p))
    # padded seat back
    xs = -K_L / 2 + 0.355 * K_L
    zs_ = deck_z(0.40, 0.0)
    mb.add(G.rbox((xs + 0.02, 0, zs_ + 0.025), (0.36, 0.40, 0.04), 0.015, 2), MM.vinyl_tint())
    mb.add(G.rbox((xs - 0.12, 0, zs_ + 0.15), (0.05, 0.38, 0.22), 0.02, 2), MM.vinyl_tint(), M=None)
    objs.append(mb.build('Kayak_Fittings', coll, smooth_angle=50, color=(0.08, 0.08, 0.09)))

    # paddle lying across the front of the seat well
    mbp = MB()
    up = 0.585
    xc = -K_L / 2 + up * K_L
    zc = deck_z(up, 0.3) + 0.016
    a = Vector((xc - 0.12, -1.1, zc + 0.02))
    b = Vector((xc + 0.12, 1.1, zc + 0.02))
    d = (b - a).normalized()
    mbp.add(G.cyl(a + d * 0.42, b - d * 0.42, 0.015, 12), MM.graphite())
    for end, s in ((a, 1), (b, -1)):
        q = (-d * s).to_track_quat('X', 'Z').to_matrix().to_4x4()
        blade = G.loft_x([(0.0, 0, 0, 0.018, 0.016), (0.06, 0, 0, 0.05, 0.008, 2.4), (0.22, 0, 0, 0.095, 0.006, 3.2),
                          (0.38, 0, 0, 0.09, 0.006, 3.2), (0.44, 0, 0, 0.05, 0.005, 2.6)], 16)
        mbp.add(blade, MM.lib('Plastic_Tint'), M=T(*(end + d * s * 0.44)) @ q)
    objs.append(mbp.build('Kayak_Paddle', coll, smooth_angle=45, color=PADDLE_COLOR))
    return objs
