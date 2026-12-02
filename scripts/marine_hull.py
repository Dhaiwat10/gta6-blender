"""Lofted planing-hull form for build_marine.py.

A hull is a loft of closed cross-section rings along u in [0,1] (0 = transom, 1 = stem).
Each ring (mirrored about y=0) runs: keel -> bottom (deadrise, optional lifting strakes)
-> chine with reverse-chine flat -> flared topsides -> rounded sheer -> gunwale cap ->
inner coaming -> cambered deck -> and back down the other side. The transom is the n-gon
of ring 0 (raked), the stem is where the rings collapse onto the centre plane (raked).
Deck height per u gives casting decks / cockpit sole steps automatically.
"""
import math
import bmesh
import numpy as np
from mathutils import Vector

from marine_geo import sstep, clamp


class Hull:
    def __init__(self, L, x_t, beam, sheer, keel, chine_frac, deadrise, flare, deck,
                 rake=0.5, rake_u0=0.5, t_rake_deg=12.0, u_tr=0.03, chine_w=0.04, cap_w=0.1, rr=0.02,
                 camber=0.01, n_bot=12, n_top=10, n_deck=10, strakes=(), strake_w=0.02, conv=0.02,
                 steps=(), keel_w=0.0):
        self.L, self.x_t = L, x_t
        self.beam, self.sheer, self.keel = beam, sheer, keel
        self.chine_frac, self.deadrise, self.flare, self.deck = chine_frac, deadrise, flare, deck
        self.rake, self.rake_u0, self.t_rake, self.u_tr = rake, rake_u0, math.radians(t_rake_deg), u_tr
        self.chine_w, self.cap_w, self.rr, self.camber = chine_w, cap_w, rr, camber
        self.n_bot, self.n_top, self.n_deck = n_bot, n_top, n_deck
        self.strakes, self.strake_w, self.conv = tuple(strakes), strake_w, conv
        self.steps = steps
        self.keel_w = keel_w
        self.zk_min = min(keel(u / 50.0) for u in range(51))
        self.zk0 = keel(0.0)

    # ----------------------------------------------------------- sections
    def half(self, u):
        """Half ring (+y) from keel (y=0) round to the deck centre (y=0).
        Returns pts [(y,z)], tags per segment, index of the sheer top."""
        ys = max(self.beam(u), 0.0)
        zs = self.sheer(u)
        zk = self.keel(u)
        yc = ys * self.chine_frac(u)
        tdr = math.tan(math.radians(self.deadrise(u)))
        cw = min(self.chine_w * (1 - sstep((u - 0.8) / 0.2)), 0.45 * max(ys - yc, 0.0))
        sw = self.strake_w * (1 - sstep((u - 0.62) / 0.3))
        kw = self.keel_w * (1 - sstep((u - 0.85) / 0.15))

        def zb(y):
            t = y / yc if yc > 1e-9 else 0.0
            return zk + tdr * y - self.conv * yc * math.sin(math.pi * t)

        ts = sorted(set([i / self.n_bot for i in range(self.n_bot + 1)] + list(self.strakes)))
        pts, tags = [], []
        for t in ts:
            y = yc * t
            if t == 0.0 and self.keel_w > 0:
                pts.append((0.0, zk - 0.0))
                pts.append((kw * 0.5, zk + 0.002))
                tags += ['hull', 'hull']
                continue
            pts.append((max(y, kw * 0.5 + 1e-4 * t) if t > 0 else y, zb(y)))
            tags.append('hull')
            if t in self.strakes:
                pts.append((y + sw, zb(y) - 0.002 * (sw > 1e-4)))
                tags.append('hull')
        zc = pts[-1][1]
        # reverse-chine flat
        pts.append((yc + cw, zc - 0.004 * (cw > 1e-4)))
        tags.append('hull')
        y0, z0 = yc + cw, zc
        rr = min(self.rr, max(zs - z0, 0.0) * 0.3, max(ys, 1e-4) * 0.3)
        p = self.flare(u)
        for i in range(1, self.n_top + 1):
            t = i / self.n_top
            pts.append((y0 + (ys - y0) * t ** p, z0 + (zs - rr - z0) * t))
            tags.append('hull')
        # sheer round-over
        for k in range(1, 4):
            a = k / 3 * math.pi / 2
            pts.append((ys - rr + rr * math.cos(a), zs - rr + rr * math.sin(a)))
            tags.append('cap')
        i_sheer = len(pts) - 1
        # gunwale cap
        cwc = min(self.cap_w, 0.5 * ys)
        ci = ys - cwc
        r2 = min(0.012, cwc * 0.3)
        pts.append((ci + r2, zs)); tags.append('cap')
        pts.append((ci + r2 * 0.3, zs - r2 * 0.3)); tags.append('cap')
        pts.append((ci, zs - r2)); tags.append('cap')
        zd = min(self.deck(u), zs - r2 - 0.004)
        outer = pts[:i_sheer + 1]

        def y_out(z):
            for (ya, za), (yb_, zb_) in zip(outer[:-1], outer[1:]):
                if (za - z) * (zb_ - z) <= 0 and abs(zb_ - za) > 1e-9:
                    return ya + (yb_ - ya) * (z - za) / (zb_ - za)
            return ys
        wall = 0.045
        yb = max(min(ci - 0.05 * (zs - zd), y_out(zd) - wall), 0.3 * ci, 0.0)
        zm = 0.5 * (zs - r2 + zd)
        ym = max(min(0.5 * (ci + yb), y_out(zm) - wall), 0.0)
        pts.append((ym, zm)); tags.append('cap')
        pts.append((yb, zd)); tags.append('deck')
        for j in range(1, self.n_deck + 1):
            y = yb * (1 - j / self.n_deck)
            pts.append((y, zd + self.camber * (1 - (y / yb) ** 2 if yb > 1e-6 else 1.0)))
            tags.append('deck')
        tags.pop()  # tags are per segment: len(pts)-1
        return pts, tags, i_sheer

    def xmap(self, u, y, z):
        x = self.x_t + u * self.L
        if u < self.u_tr:
            x += (z - self.zk0) * math.tan(self.t_rake) * (1 - u / self.u_tr)
        w = sstep((u - self.rake_u0) / (1 - self.rake_u0))
        if w > 0:
            zs = self.sheer(u)
            x -= self.rake * clamp((zs - z) / max(zs - self.zk_min, 1e-6)) * w
        return x

    def stations(self, n=110):
        us = []
        for i in range(n + 1):
            t = i / n
            us.append((t + (1 - (1 - t) ** 2.5)) / 2.0)
        for k in range(1, 6):
            us.append(self.u_tr * k / 6)
        for s in self.steps:
            us += [s - 0.004, s + 0.004]
        us = sorted(set(round(u, 6) for u in us if 0 <= u <= 1))
        return us

    # ----------------------------------------------------------- mesh
    def geo(self, n=110):
        us = self.stations(n)
        verts, faces, ftags = [], [], []
        ring_len = None
        st = None
        zds = [self.deck(u) for u in us]
        for u in us:
            half, tags, _ = self.half(u)
            m = len(half) - 1
            left = [(-y, z) for (y, z) in reversed(half[1:-1])]
            ring2d = half + left
            if st is None:
                st = tags[:m] + [tags[m - 1]] + [tags[m - 2 - k] for k in range(m - 2)] + [tags[0]]
            if ring_len is None:
                ring_len = len(ring2d)
            assert len(ring2d) == ring_len, (u, len(ring2d), ring_len)
            verts.extend((self.xmap(u, y, z), y, z) for (y, z) in ring2d)
        n_r = ring_len
        for i in range(len(us) - 1):
            a, b = i * n_r, (i + 1) * n_r
            step = abs(zds[i] - zds[i + 1]) > 0.03
            for j in range(n_r):
                j2 = (j + 1) % n_r
                faces.append((a + j, b + j, b + j2, a + j2))
                ftags.append('bulkhead' if (step and st[j] == 'deck') else st[j])
        faces.append(tuple(range(n_r)))
        ftags.append('transom')
        return verts, faces, ftags

    # ----------------------------------------------------------- queries
    def u_of_x(self, x):
        return clamp((x - self.x_t) / self.L)

    def sheer_at(self, x):
        u = self.u_of_x(x)
        return self.beam(u), self.sheer(u)

    def deck_at(self, x):
        u = self.u_of_x(x)
        half, tags, i_s = self.half(u)
        k = tags.index('deck')
        return half[k][0], half[k][1]          # coaming foot y, deck z

    def inner_y(self, x, z=None):
        """inner coaming y at x (top of coaming)"""
        u = self.u_of_x(x)
        half, tags, i_s = self.half(u)
        return half[i_s + 3][0]

    def y_at(self, x, z, n=300):
        """outer hull half-breadth at (x, z), searching the hull+sheer part of the sections."""
        key = round(z, 4)
        if not hasattr(self, '_ycache'):
            self._ycache = {}
        if key not in self._ycache:
            xs, ys = [], []
            for i in range(n + 1):
                u = i / n
                half, tags, i_s = self.half(u)
                pts = half[:i_s + 1]
                for (y0, z0), (y1, z1) in zip(pts[:-1], pts[1:]):
                    if (z0 - z) * (z1 - z) <= 0 and abs(z1 - z0) > 1e-9:
                        t = (z - z0) / (z1 - z0)
                        y = y0 + (y1 - y0) * t
                        xs.append(self.xmap(u, y, z))
                        ys.append(y)
                        break
            o = np.argsort(xs)
            self._ycache[key] = (np.array(xs)[o], np.array(ys)[o])
        xs, ys = self._ycache[key]
        if len(xs) == 0 or x < xs[0] or x > xs[-1]:
            return None
        return float(np.interp(x, xs, ys))

    def x_range_at(self, z):
        self.y_at(0.0, z)
        xs, _ = self._ycache[round(z, 4)]
        return float(xs[0]), float(xs[-1])

    def sheer_path(self, side, inset=0.0, dz=0.0, u0=0.0, u1=1.0, n=60, outer=True):
        pts = []
        for i in range(n + 1):
            u = u0 + (u1 - u0) * i / n
            ys, zs = self.beam(u), self.sheer(u)
            pts.append((self.xmap(u, ys, zs), side * max(ys - inset, 0.0), zs + dz))
        return pts


def paint_post(z_levels, hull_mi, assign):
    """MB post-callback: bisect at horizontal planes and re-assign hull faces by height.
    assign(zc) -> material index for a hull face with centroid height zc."""
    def post(bm):
        for zl in z_levels:
            geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
            bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, 0, zl), plane_no=(0, 0, 1), dist=1e-5)
        for f in bm.faces:
            if f.material_index == hull_mi:
                f.material_index = assign(f.calc_center_median().z)
    return post
