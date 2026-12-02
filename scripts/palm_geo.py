"""Procedural palm geometry (numpy). Used by build_palms.py.

Everything is generated as raw vertex / face arrays in a MeshBuilder and turned into a
Blender mesh in one go (foreach_set), so a 70 k-triangle crown builds in well under a second.

Per-vertex attributes written for the shaders (FLOAT_VECTOR, point domain):
  palm_frond = (age 0 fresh .. 1 dead, per-frond random, part)   part: 0 leaf blade, 1 rachis/petiole
  palm_uv    = (u along leaflet/segment 0 base .. 1 tip, v across -1..1 (0 = midrib), per-leaflet random)
  trunk_coord= (arc length s [m], circumferential [m], s / trunk length)
  nut        = (state 0 green .. 1 ripe yellow, 2 dry brown husk, per-nut random, 0)
"""
import math

import bpy
import numpy as np

Z = np.array([0.0, 0.0, 1.0])
DOWN = np.array([0.0, 0.0, -1.0])


# ----------------------------------------------------------------------------- vector helpers
def nrm(v):
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def rodrigues(v, k, ang):
    """Rotate vectors v about unit axes k by ang (broadcasting)."""
    ang = np.asarray(ang)[..., None]
    c, s = np.cos(ang), np.sin(ang)
    kv = np.sum(k * v, axis=-1, keepdims=True)
    return v * c + np.cross(k, v) * s + k * kv * (1.0 - c)


def smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def interp_keys(x, keys):
    """Piecewise-linear lookup in [(x0, y0), (x1, y1), ...]."""
    xs, ys = zip(*keys)
    return np.interp(x, xs, ys)


def perp_frame(T, hint=None):
    """Return (N, B) with N = world-up made perpendicular to T (fallback: hint)."""
    T = nrm(T)
    up = np.broadcast_to(Z, T.shape)
    N = up - np.sum(up * T, axis=-1, keepdims=True) * T
    bad = np.linalg.norm(N, axis=-1) < 1e-3
    if np.any(bad):
        h = np.broadcast_to(np.array([1.0, 0, 0]) if hint is None else hint, T.shape)
        Nh = h - np.sum(h * T, axis=-1, keepdims=True) * T
        N = np.where(bad[..., None], Nh, N)
    N = nrm(N)
    B = np.cross(T, N)
    return N, B


# ----------------------------------------------------------------------------- mesh builder
class MeshBuilder:
    ATTRS = {"palm_frond": 3, "palm_uv": 3, "trunk_coord": 3, "nut": 3}

    def __init__(self):
        self.V, self.T, self.Q, self.TM, self.QM = [], [], [], [], []
        self.TF, self.QF = [], []          # per-face 'flat shaded' flags
        self.A = {k: [] for k in self.ATTRS}
        self.nv = 0

    def add(self, verts, tris=None, quads=None, mat=0, flat=False, **attrs):
        verts = np.asarray(verts, dtype=np.float64).reshape(-1, 3)
        n = len(verts)
        off = self.nv
        self.V.append(verts)
        if tris is not None and len(tris):
            t = np.asarray(tris, dtype=np.int64).reshape(-1, 3) + off
            self.T.append(t)
            self.TM.append(np.full(len(t), mat, np.int32))
            self.TF.append(np.full(len(t), flat, bool))
        if quads is not None and len(quads):
            q = np.asarray(quads, dtype=np.int64).reshape(-1, 4) + off
            self.Q.append(q)
            self.QM.append(np.full(len(q), mat, np.int32))
            self.QF.append(np.full(len(q), flat, bool))
        for k, dim in self.ATTRS.items():
            if k in attrs and attrs[k] is not None:
                a = np.asarray(attrs[k], dtype=np.float64)
                a = np.broadcast_to(a, (n, dim)) if a.ndim == 1 or a.shape[0] != n else a.reshape(n, dim)
                self.A[k].append(np.array(a))
            else:
                self.A[k].append(None)
        self.nv += n
        return off

    def tri_count(self):
        return sum(len(t) for t in self.T) + 2 * sum(len(q) for q in self.Q)

    def transform(self, M3=None, offset=None):
        """Apply rotation matrix / offset to every vertex added so far."""
        for i, v in enumerate(self.V):
            if M3 is not None:
                v = v @ np.asarray(M3).T
            if offset is not None:
                v = v + offset
            self.V[i] = v

    def all_verts(self):
        return np.concatenate(self.V) if self.V else np.zeros((0, 3))

    def to_mesh(self, name, smooth_shade=True):
        V = self.all_verts()
        T = np.concatenate(self.T) if self.T else np.zeros((0, 3), np.int64)
        Q = np.concatenate(self.Q) if self.Q else np.zeros((0, 4), np.int64)
        TM = np.concatenate(self.TM) if self.TM else np.zeros(0, np.int32)
        QM = np.concatenate(self.QM) if self.QM else np.zeros(0, np.int32)
        me = bpy.data.meshes.new(name)
        me.vertices.add(len(V))
        me.vertices.foreach_set("co", V.astype(np.float32).ravel())
        loops = np.concatenate([T.ravel(), Q.ravel()]).astype(np.int32)
        me.loops.add(len(loops))
        me.loops.foreach_set("vertex_index", loops)
        nt, nq = len(T), len(Q)
        me.polygons.add(nt + nq)
        starts = np.concatenate([np.arange(nt) * 3, nt * 3 + np.arange(nq) * 4]).astype(np.int32)
        me.polygons.foreach_set("loop_start", starts)
        me.polygons.foreach_set("loop_total", np.concatenate([np.full(nt, 3), np.full(nq, 4)]).astype(np.int32))
        me.polygons.foreach_set("material_index", np.concatenate([TM, QM]).astype(np.int32))
        me.update(calc_edges=True)
        me.validate(clean_customdata=False)
        for k, dim in self.ATTRS.items():
            parts = self.A[k]
            if all(p is None for p in parts):
                continue
            full = np.concatenate([p if p is not None else np.zeros((len(self.V[i]), dim))
                                   for i, p in enumerate(parts)])
            at = me.attributes.new(k, "FLOAT_VECTOR", "POINT")
            at.data.foreach_set("vector", full.astype(np.float32).ravel())
        if smooth_shade:
            me.shade_smooth()
            TF = np.concatenate(self.TF) if self.TF else np.zeros(0, bool)
            QF = np.concatenate(self.QF) if self.QF else np.zeros(0, bool)
            fl = np.concatenate([TF, QF])
            if len(fl) == nt + nq and fl.any():
                at = me.attributes.get("sharp_face") or me.attributes.new("sharp_face", "BOOLEAN", "FACE")
                at.data.foreach_set("value", fl)
        me.update()
        return me


# ----------------------------------------------------------------------------- strips (leaflets, fan segments)
_strip_cache = {}


def _strip_faces(R):
    """Face template for one strip of R rows x 3 verts + 1 tip vertex."""
    if R not in _strip_cache:
        q = []
        for k in range(R - 1):
            L0, M0, R0 = 3 * k, 3 * k + 1, 3 * k + 2
            L1, M1, R1 = L0 + 3, M0 + 3, R0 + 3
            q += [(L0, L1, M1, M0), (M0, M1, R1, R0)]
        tip = 3 * R
        L, M, Rr = 3 * (R - 1), 3 * (R - 1) + 1, 3 * (R - 1) + 2
        t = [(L, tip, M), (M, tip, Rr)]
        _strip_cache[R] = (np.array(q, np.int64).reshape(-1, 4), np.array(t, np.int64))
    return _strip_cache[R]


def strips(mb, base, d0, n0, L, W, droop, fold, us, wprof, droop_exp=1.6, wind=None,
           roll=None, kink=None, ground=None, mat=0, frond_attr=None, lrand=None, rng=None):
    """Thin V-folded strips that bend toward gravity (leaflets, fan segments).

    base, d0, n0 : (n,3) attachment point, initial direction, upper-surface normal
    L, W         : (n,) length and max width
    droop        : (n,) total bend toward -Z at the tip [rad] (capped at straight down)
    fold         : (n,) V-fold: edge lift as a fraction of half-width (induplicate, edges up)
    us, wprof    : row positions in [0,1) and relative width at each row; tip vertex at u=1
    kink         : (n,) extra bend [rad] applied from u=0.5 (broken leaflets)
    ground       : clamp z >= ground (fallen fronds)
    """
    n = len(base)
    if n == 0:
        return
    us = np.asarray(us, float)
    R = len(us)
    uu = np.append(us, 1.0)
    d0 = nrm(d0)
    cosg = d0 @ DOWN
    ang0 = np.arccos(np.clip(cosg, -1, 1))
    gp = DOWN[None, :] - cosg[:, None] * d0
    gl = np.linalg.norm(gp, axis=1)
    gp = np.where(gl[:, None] > 1e-6, gp / np.maximum(gl, 1e-9)[:, None], -nrm(n0))
    ax = nrm(np.cross(d0, gp))

    def ang_at(u):
        th = droop[:, None] * u[None, :] ** droop_exp
        if kink is not None:
            th = th + kink[:, None] * smooth((u[None, :] - 0.45) / 0.15)
        return np.minimum(th, ang0[:, None] * 0.985)

    um = 0.5 * (uu[1:] + uu[:-1])
    thm = ang_at(um)
    dirm = np.cos(thm)[..., None] * d0[:, None, :] + np.sin(thm)[..., None] * gp[:, None, :]
    if wind is not None:
        dirm = nrm(dirm + wind[None, None, :] * um[None, :, None])
    steps = dirm * (np.diff(uu)[None, :, None] * L[:, None, None])
    pos = np.concatenate([base[:, None, :], base[:, None, :] + np.cumsum(steps, axis=1)], axis=1)

    th = ang_at(uu)
    dirr = np.cos(th)[..., None] * d0[:, None, :] + np.sin(th)[..., None] * gp[:, None, :]
    if wind is not None:
        dirr = nrm(dirr + wind[None, None, :] * uu[None, :, None])
    nr = rodrigues(np.broadcast_to(n0[:, None, :], dirr.shape), ax[:, None, :], th)
    if roll is not None:
        nr = rodrigues(nr, dirr, roll[:, None] * uu[None, :])
    w = nrm(np.cross(dirr, nr))
    nr = np.cross(w, dirr)

    hw = 0.5 * W[:, None] * np.asarray(wprof)[None, :]          # (n,R)
    P = pos[:, :R]
    lift = (fold[:, None] * hw)[..., None] * nr[:, :R]
    left = P + w[:, :R] * hw[..., None] + lift
    right = P - w[:, :R] * hw[..., None] + lift
    rows = np.stack([left, P, right], axis=2).reshape(n, 3 * R, 3)
    verts = np.concatenate([rows, pos[:, R:R + 1]], axis=1)       # (n, 3R+1, 3)
    if ground is not None:
        jit = 0.0 if rng is None else rng.uniform(0, 0.012, verts.shape[:2])
        verts[..., 2] = np.maximum(verts[..., 2], ground + jit)
    nvs = 3 * R + 1
    qt, tt = _strip_faces(R)
    offs = (np.arange(n) * nvs)[:, None, None]
    quads = (qt[None] + offs).reshape(-1, 4)
    tris = (tt[None] + offs).reshape(-1, 3)
    u_attr = np.concatenate([np.repeat(us, 3), [1.0]])
    v_attr = np.concatenate([np.tile([1.0, 0.0, -1.0], R), [0.0]])
    if lrand is None:
        lrand = np.zeros(n)
    uv = np.stack([np.broadcast_to(u_attr, (n, nvs)), np.broadcast_to(v_attr, (n, nvs)),
                   np.broadcast_to(lrand[:, None], (n, nvs))], axis=-1).reshape(-1, 3)
    fa = None
    if frond_attr is not None:
        fa = np.asarray(frond_attr, float)
        fa = np.broadcast_to(fa, (n, 3)) if fa.ndim == 1 else fa
        fa = np.repeat(fa, nvs, axis=0)
    mb.add(verts.reshape(-1, 3), tris=tris, quads=quads, mat=mat, palm_uv=uv, palm_frond=fa)


# ----------------------------------------------------------------------------- tubes along a polyline
def tube(mb, pts, radius, sides=6, flat=None, N=None, close_tip=True, cap_base=False, mat=0,
         uscale=None, **attrs):
    """Generalised tube along pts (m,3). radius (m,) ; flat (m,) = height/width ratio of the
    elliptical section, the ellipse's short axis along N (m,3, defaults to world-up frame).
    close_tip collapses the last ring to a point.  Returns (vertex offset, ring count)."""
    pts = np.asarray(pts, float)
    m = len(pts)
    radius = np.broadcast_to(np.asarray(radius, float), (m,))
    T = np.gradient(pts, axis=0)
    T = nrm(T)
    if N is None:
        N, B = perp_frame(T)
    else:
        N = nrm(N - np.sum(N * T, axis=1, keepdims=True) * T)
        B = np.cross(T, N)
    fl = np.ones(m) if flat is None else np.broadcast_to(np.asarray(flat, float), (m,))
    a = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    ca, sa = np.cos(a), np.sin(a)
    ring = (pts[:, None, :] + radius[:, None, None] * (B[:, None, :] * ca[None, :, None]
                                                       + N[:, None, :] * (fl[:, None] * sa)[..., None]))
    if close_tip:
        ring[-1] = pts[-1]
    V = ring.reshape(-1, 3)
    i = np.arange(m - 1)[:, None]
    j = np.arange(sides)[None, :]
    a0 = i * sides + j
    a1 = i * sides + (j + 1) % sides
    quads = np.stack([a0, a1, a1 + sides, a0 + sides], axis=-1).reshape(-1, 4)
    tris = None
    if cap_base:
        c = len(V)
        V = np.vstack([V, pts[0]])
        tris = np.stack([np.full(sides, c), (np.arange(sides) + 1) % sides, np.arange(sides)], axis=-1)
    ext = {}
    for k, v in attrs.items():
        v = np.asarray(v, float)
        if v.ndim == 2 and v.shape[0] == m:      # per-ring attribute
            v = np.repeat(v, sides, axis=0)
            if cap_base:
                v = np.vstack([v, v[:1]])
        ext[k] = v
    off = mb.add(V, tris=tris, quads=quads, mat=mat, **ext)
    return off, m


# ----------------------------------------------------------------------------- frond (pinnate leaf)
def rachis_curve(origin, azim, elev0, bend, length, m=18, twist=0.0, wind=None, rng=None,
                 wobble=0.03, ground=None):
    """Arcing rachis: elevation drops by `bend` along the length (gravity), plus lateral wobble.
    Returns pts (m,3), T, N, B (N = frond 'up' after twist), t (m,) normalised arc length."""
    t = np.linspace(0.0, 1.0, m)
    el = elev0 - bend * t ** 1.35
    az = azim + (rng.normal(0, wobble) if rng is not None else 0.0) * np.sin(t * math.pi * 1.3)
    T = np.stack([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)], axis=-1)
    if wind is not None:
        T = nrm(T + wind[None, :] * (t ** 2)[:, None])
    ds = length / (m - 1)
    pts = origin + np.concatenate([[np.zeros(3)], np.cumsum(0.5 * (T[1:] + T[:-1]) * ds, axis=0)])
    if ground is not None:
        pts[:, 2] = np.maximum(pts[:, 2], ground)
        T = nrm(np.gradient(pts, axis=0))
    hint = np.array([-math.sin(azim), math.cos(azim), 0.0])
    N, B = perp_frame(T, hint=np.cross(hint, T[0]) if abs(T[0][2]) > 0.98 else None)
    if abs(twist) > 1e-6:
        tw = twist * t ** 2
        N = rodrigues(N, T, tw)
        B = np.cross(T, N)
    return pts, T, N, B, t


def frond(mb_leaf, origin, azim, elev0, bend, length, age, frand, rng, *, n_side=100,
          petiole_frac=0.2, lmax=1.1, wmax=0.045, wind=None, twist=0.0, spear=False,
          dead=False, ground=None, leaflet_detail=1.0, base_width=0.28, missing=0.02,
          frac_present=1.0, posture=None, alpha_scale=1.0, elev_add=0.0, rows_long=4, torn=0.0):
    """One coconut frond into mb_leaf (petiole+rachis as mat 1, leaflets as mat 0).
    age in [0,1] drives leaflet posture (young: V up, stiff; old: hanging) and colour."""
    m = 16
    age_p = age if posture is None else posture
    pts, T, N, B, t = rachis_curve(origin, azim, elev0, bend, length, m=m, twist=twist, wind=wind,
                                   rng=rng, ground=ground)
    # --- petiole + rachis tube: broad clasping base, then a slim rachis
    pf = petiole_frac
    width = np.where(t < 0.06, lerp(base_width, 0.095, smooth(t / 0.06)),
                     lerp(0.095, 0.058, smooth((t - 0.06) / max(pf - 0.06, 1e-3))))
    width = np.where(t > pf, lerp(0.058, 0.012, np.clip((t - pf) / (1 - pf), 0, 1) ** 0.8), width)
    flat = np.where(t < 0.06, 0.45, 0.7)
    fa_r = np.array([age, frand, 1.0])
    uv_r = np.stack([t, np.zeros(m), np.full(m, frand)], axis=-1)
    tube(mb_leaf, pts, 0.5 * width, sides=5, flat=flat, N=N, close_tip=True, mat=1,
         palm_frond=fa_r, palm_uv=uv_r)
    if spear:
        return pts
    # --- leaflets
    nsd = int(n_side * frac_present)
    t0, t1 = pf + 0.01, 0.985
    for side in (-1.0, 1.0):
        x = np.linspace(0.0, 1.0, nsd)
        x = np.clip(x + rng.normal(0, 0.25 / nsd, nsd), 0, 1)
        x = np.sort(x) ** 1.08            # slightly denser toward the base
        tk = t0 + x * (t1 - t0)
        keep = rng.random(nsd) > (missing + (0.25 if dead else 0.0))
        if torn > 0 and rng.random() < 0.5:        # wind-torn gap: a run of leaflets ripped off one side
            x0 = rng.uniform(0.15, 0.8)
            keep &= ~((x > x0) & (x < x0 + torn) & (rng.random(nsd) < 0.85))
        tk, x = tk[keep], x[keep]
        k = len(tk)
        if k == 0:
            continue
        P = np.stack([np.interp(tk, t, pts[:, i]) for i in range(3)], axis=-1)
        Tk = nrm(np.stack([np.interp(tk, t, T[:, i]) for i in range(3)], axis=-1))
        Nk = np.stack([np.interp(tk, t, N[:, i]) for i in range(3)], axis=-1)
        Nk = nrm(Nk - np.sum(Nk * Tk, axis=1, keepdims=True) * Tk)
        Bk = np.cross(Tk, Nk)
        rw = np.interp(tk, t, 0.5 * width)
        base = P + side * Bk * rw[:, None] * 0.8
        # length / width profiles along the frond
        Lp = np.where(x < 0.33, lerp(0.5, 1.0, smooth(x / 0.33)),
                      1.0 - 0.72 * np.clip((x - 0.33) / 0.67, 0, 1) ** 1.25)
        L = lmax * Lp * rng.normal(1.0, 0.07, k)
        W = wmax * np.where(x < 0.4, lerp(0.7, 1.0, x / 0.4), lerp(1.0, 0.55, (x - 0.4) / 0.6)) * rng.normal(1, 0.08, k)
        # insertion angle from the rachis (forward-swept), V-elevation above frond plane
        alpha = np.radians(lerp(76.0, 38.0, x) + rng.normal(0, 4, k)) * alpha_scale
        e_mid = lerp(22.0, -25.0, age_p) + elev_add if not dead else -60.0
        elev = np.radians(e_mid + 6.0 * (1 - x) + rng.normal(0, 7, k))
        droop = np.radians(lerp(15.0, 80.0, age_p) * (0.75 + 0.5 * x) + rng.normal(0, 10, k))
        if dead:
            alpha = np.radians(lerp(35.0, 15.0, x) + rng.normal(0, 6, k))
            droop = np.radians(110.0 + rng.normal(0, 15, k))
        droop = np.clip(droop, 0.05, 2.6)
        lat = np.cos(elev)[:, None] * side * Bk + np.sin(elev)[:, None] * Nk
        d0 = nrm(np.cos(alpha)[:, None] * Tk + np.sin(alpha)[:, None] * lat)
        lat_n = np.cos(elev)[:, None] * Nk - np.sin(elev)[:, None] * side * Bk
        n0 = nrm(lat_n - np.sum(lat_n * d0, axis=1, keepdims=True) * d0)
        # breakage: shortened (wind-torn) and kinked leaflets
        r = rng.random(k)
        L = np.where(r < 0.06 + 0.1 * age, L * rng.uniform(0.35, 0.75, k), L)
        kink = np.where(rng.random(k) < 0.035 + 0.05 * age_p, np.radians(rng.uniform(40, 100, k)), 0.0)
        fold = np.full(k, 0.55 if not dead else 0.9) + rng.normal(0, 0.1, k)
        roll = np.radians(rng.normal(0, 12, k)) + side * np.radians(lerp(0, 25, age_p))
        lrand = rng.random(k)
        fa = np.array([age, frand, 0.0])
        long_ = L > 0.7 * leaflet_detail
        g_long = ([0.0, 0.25, 0.5, 0.75], [0.45, 0.95, 1.0, 0.7]) if rows_long == 4 else \
            ([0.0, 0.18, 0.38, 0.58, 0.78], [0.45, 0.9, 1.0, 0.9, 0.6])
        groups = [(long_, g_long[0], g_long[1]),
                  (~long_ & (L > 0.25), [0.0, 0.36, 0.7], [0.5, 1.0, 0.65]),
                  (L <= 0.25, [0.0, 0.5], [0.6, 0.8])]
        for msk, us, wp in groups:
            if not np.any(msk):
                continue
            strips(mb_leaf, base[msk], d0[msk], n0[msk], L[msk], W[msk], droop[msk], fold[msk],
                   us, wp, droop_exp=1.7, wind=wind, roll=roll[msk], kink=kink[msk],
                   ground=ground, mat=0, frond_attr=fa, lrand=lrand[msk], rng=rng)
    return pts


def leaf_sheath(mb, center, axis, r, h0, h1, az, half_w, age, frand, rng, nx=7, ny=4, mat=1):
    """Clasping leaf base: a curved sheet wrapped around the crown head, narrowing upward
    into the petiole (coconut leaf bases overlap in a spiral to form the crown 'knob')."""
    axis = nrm(axis)
    N, B = perp_frame(axis[None, :])
    N, B = N[0], B[0]
    V, uv = [], []
    for j in range(ny):
        f = j / (ny - 1)
        hw = half_w * lerp(1.0, 0.3, f ** 0.8)
        rr = r * (1.0 + 0.25 * f ** 2)
        for i in range(nx):
            a = az + hw * (2 * i / (nx - 1) - 1)
            jit = 1.0 + 0.02 * rng.standard_normal()
            V.append(center + axis * lerp(h0, h1, f) + rr * jit * (math.cos(a) * N + math.sin(a) * B))
            uv.append((0.0, 0.0, frand))
    V = np.array(V)
    i = np.arange(nx - 1)[None, :]
    j = np.arange(ny - 1)[:, None]
    a0 = j * nx + i
    quads = np.stack([a0, a0 + 1, a0 + 1 + nx, a0 + nx], axis=-1).reshape(-1, 4)
    mb.add(V, quads=quads, mat=mat, palm_frond=np.array([age, frand, 1.0]), palm_uv=np.array(uv))


def spear(mb_leaf, origin, direction, length, frand):
    """Unopened spear leaf: a slim pointed spike of tightly folded leaflets."""
    m = 9
    t = np.linspace(0, 1, m)
    d = nrm(direction)
    bendv = nrm(np.cross(d, np.cross(np.array([1.0, 0.3, 0]), d)))
    pts = origin + d[None, :] * (t * length)[:, None] + bendv[None, :] * (0.06 * length * t ** 2)[:, None]
    r = 0.045 * (1 - t) ** 0.8 + 0.004
    tube(mb_leaf, pts, r, sides=6, close_tip=True, mat=0,
         palm_frond=np.array([0.0, frand, 0.0]),
         palm_uv=np.stack([t, np.zeros(m), np.full(m, frand)], axis=-1))


# ----------------------------------------------------------------------------- fan leaf (palmate / costapalmate)
def fan_leaf(mb, hast, F, U, R, *, theta_max, nseg, split, fold, arch, droop, pleat=0.5,
             costa=0.0, pitch=0.0, age=0.3, frand=0.0, rng=None, rows_plate=3,
             us=(0.0, 0.28, 0.52, 0.76), wp=(1.0, 0.85, 0.6, 0.35), seg_jitter=0.08, wind=None,
             missing=0.0, cup=0.0):
    """Fan blade at hastula `hast`, forward axis F (petiole end tangent), up U.
    The undivided plate (r < split*R) is a pleated surface; beyond it each segment is a free
    strip that droops under gravity (strips()). fold = costapalmate fold of the two halves
    down about the costa [rad]; arch = downward arch along F (fraction of R)."""
    F = nrm(F)
    U = nrm(U - np.dot(U, F) * F)
    if pitch:
        F, U = F * math.cos(pitch) + U * math.sin(pitch), U * math.cos(pitch) - F * math.sin(pitch)
    S = np.cross(U, F)   # left-hand side when looking along F with U up -> right-handed (F,S,U)
    nv = 2 * nseg + 1
    th = np.linspace(-theta_max, theta_max, nv)
    rs = split * R
    r = np.linspace(0.035 * R, rs, rows_plate + 1)

    def local(rr, tt, zz):
        x = rr * np.cos(tt)
        y = rr * np.sin(tt)
        z = zz.copy()
        # cup (thatch): rim lifts
        z = z + cup * rr ** 2 / R
        # costapalmate fold of each half around the costa (x axis)
        sgn = np.sign(y)
        ramp = smooth(np.abs(tt) / 0.5)
        psi = fold * ramp
        y2 = y * np.cos(psi) + sgn * z * np.sin(psi)
        z2 = -np.abs(y) * np.sin(psi) + z * np.cos(psi)
        # arch along the costa
        z2 = z2 - arch * R * (np.maximum(x, 0) / R) ** 2
        return x, y2, z2

    def to_world(x, y, z):
        return hast + x[..., None] * F + y[..., None] * S + z[..., None] * U

    RR, TT = np.meshgrid(r, th, indexing="ij")          # (rows, nv)
    dth = th[1] - th[0]
    ridge = (np.arange(nv) % 2 == 0)                     # segment boundaries are ridges (induplicate)
    ZZ = np.where(ridge[None, :], pleat * RR * dth, 0.0)
    x, y, z = local(RR, TT, ZZ)
    Pw = to_world(x, y, z)                               # (rows, nv, 3)
    rows = len(r)
    i = np.arange(rows - 1)[:, None]
    j = np.arange(nv - 1)[None, :]
    a0 = i * nv + j
    quads = np.stack([a0, a0 + nv, a0 + nv + 1, a0 + 1], axis=-1).reshape(-1, 4)
    # orientation: make plate normals face +U side
    p = Pw.reshape(-1, 3)
    q0 = quads[len(quads) // 2]
    fn = np.cross(p[q0[1]] - p[q0[0]], p[q0[3]] - p[q0[0]])
    if np.dot(fn, U) < 0:
        quads = quads[:, ::-1]
    # plate: u runs -0.3 (hastula) .. 0 (split line); v = 1 on ridges, 0 in the segment valleys
    uvp = np.stack([-np.repeat(1 - r / rs, nv) * 0.3, np.tile(np.where(ridge, 1.0, 0.0), rows),
                    np.full(rows * nv, frand)], axis=-1)
    fa = np.array([age, frand, 0.0])
    mb.add(p, quads=quads, mat=0, palm_frond=fa, palm_uv=uvp, flat=True)
    # free segments
    cj = np.arange(1, nv, 2)                             # segment centres
    k = len(cj)
    keep = (rng.random(k) > missing) if rng is not None else np.ones(k, bool)
    base = Pw[-1, cj]
    prev = Pw[-2, cj]
    d0 = nrm(base - prev)
    left, right = Pw[-1, cj - 1], Pw[-1, cj + 1]
    W = np.linalg.norm(left - right, axis=1) * 1.05
    n0 = nrm(np.cross(d0, nrm(left - right)))
    if np.mean(np.sum(n0 * U, axis=1)) < 0:
        n0 = -n0
    Lf = (R - rs) * (1 + (rng.normal(0, seg_jitter, k) if rng is not None else 0))
    Lf *= np.where(rng.random(k) < 0.08, rng.uniform(0.5, 0.8, k), 1.0) if rng is not None else 1.0
    dr = np.full(k, droop) * (rng.normal(1, 0.15, k) if rng is not None else 1)
    foldv = np.full(k, min(pleat * 0.9, 0.9))
    lr = rng.random(k) if rng is not None else np.zeros(k)
    strips(mb, base[keep], d0[keep], n0[keep], Lf[keep], W[keep], np.clip(dr[keep], 0, 2.8), foldv[keep],
           us, wp, droop_exp=1.4, wind=wind, mat=0, frond_attr=fa, lrand=lr[keep])


# ----------------------------------------------------------------------------- trunk
def trunk_centerline(height, rng, *, tilt0=0.15, tilt_az=0.0, recover=0.7, recover_len=0.5,
                     wobble=0.04, wobble_waves=1.3, ds=0.1, az_drift=0.3):
    """Integrate a trunk axis from the ground until z reaches `height`.
    tilt(s) = tilt0*(1 - recover*smooth(s/(recover_len*S))) + S-curve wobble."""
    pts = [np.zeros(3)]
    s = 0.0
    S_est = height / max(math.cos(tilt0) * 0.9, 0.3)
    ph = rng.uniform(0, 2 * math.pi, 2)
    while pts[-1][2] < height and s < 3 * height:
        u = s / S_est
        tilt = tilt0 * (1 - recover * smooth(u / recover_len)) + wobble * math.sin(2 * math.pi * wobble_waves * u + ph[0])
        az = tilt_az + az_drift * math.sin(math.pi * u + ph[1])
        d = np.array([math.sin(tilt) * math.cos(az), math.sin(tilt) * math.sin(az), math.cos(tilt)])
        pts.append(pts[-1] + d * ds)
        s += ds
    P = np.array(pts)
    # trim exactly to height
    if P[-1][2] > height:
        a = (height - P[-2][2]) / (P[-1][2] - P[-2][2])
        P[-1] = P[-2] + a * (P[-1] - P[-2])
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    sarc = np.concatenate([[0], np.cumsum(seg)])
    return P, sarc


def trunk(mb, P, sarc, radius_fn, rng, sides=18, step=0.12, base_sink=0.12, head_len=0.0,
          head_scale=1.0, mat_head=1, ellip=0.04, noise_amp=0.035):
    """Tube along the centreline with parallel-transported frames, per-vertex trunk_coord,
    a sunk base and optionally a swollen fibrous crown head (mat_head) over the last head_len m."""
    S = sarc[-1]
    srow = np.arange(0.0, S + 1e-6, step)
    if srow[-1] < S - 1e-3:
        srow = np.append(srow, S)
    # extra rows near the base for the bole flare
    srow = np.unique(np.concatenate([srow, [0.03, 0.07, 0.18, 0.28]]))
    C = np.stack([np.interp(srow, sarc, P[:, i]) for i in range(3)], axis=-1)
    T = nrm(np.gradient(C, axis=0))
    # parallel transport
    Nn = np.zeros_like(T)
    n = np.array([1.0, 0, 0])
    n = nrm(n - np.dot(n, T[0]) * T[0])
    for i in range(len(T)):
        n = nrm(n - np.dot(n, T[i]) * T[i])
        Nn[i] = n
    Bn = np.cross(T, Nn)
    a = np.linspace(0, 2 * math.pi, sides + 1)            # duplicated seam column
    rad = radius_fn(srow, S)
    # low-frequency noise on radius: per row and per angle
    ph = rng.uniform(0, 6.28, 4)
    noise = (1 + noise_amp * (np.sin(srow * 2.1 + ph[0]) * 0.6 + np.sin(srow * 5.3 + ph[1]) * 0.4))[:, None] \
        * (1 + ellip * np.cos(2 * a + ph[2])[None, :] + 0.02 * np.sin(3 * a + ph[3])[None, :])
    head0 = S - head_len
    hs = np.where(srow > head0, 1 + (head_scale - 1) * np.sin(np.clip((srow - head0) / max(head_len, 1e-3), 0, 1) * math.pi * 0.62), 1.0)
    R = rad[:, None] * noise * hs[:, None]
    ring = C[:, None, :] + R[..., None] * (Nn[:, None, :] * np.cos(a)[None, :, None] + Bn[:, None, :] * np.sin(a)[None, :, None])
    # sink the base below ground
    ring[0, :, 2] -= base_sink
    rows = len(srow)
    V = ring.reshape(-1, 3)
    nv = sides + 1
    i = np.arange(rows - 1)[:, None]
    j = np.arange(sides)[None, :]
    a0 = i * nv + j
    quads = np.stack([a0, a0 + 1, a0 + 1 + nv, a0 + nv], axis=-1).reshape(-1, 4)
    circ = (a[None, :] * rad[:, None] * 1.0)
    tc = np.stack([np.repeat(srow, nv), circ.ravel(), np.repeat(srow / S, nv)], axis=-1)
    row_of_quad = np.repeat(np.arange(rows - 1), sides)
    is_head = (srow[row_of_quad] >= head0 - 1e-6) & (head_len > 0)
    off = mb.add(V, quads=quads[~is_head], mat=0, trunk_coord=tc)
    if np.any(is_head):
        mb.Q.append(quads[is_head] + off)
        mb.QM.append(np.full(int(is_head.sum()), mat_head, np.int32))
    # top cap (cone to a point slightly above)
    top = C[-1] + T[-1] * 0.05
    ti = mb.add(top[None, :], trunk_coord=np.array([[S, 0, 1.0]]))
    last = (rows - 1) * nv + off
    tris = np.stack([last + np.arange(sides), last + np.arange(sides) + 1, np.full(sides, ti)], axis=-1)
    mb.T.append(tris)
    mb.TM.append(np.full(sides, mat_head if head_len > 0 else 0, np.int32))
    return C, T, srow


def roots(mb, rng, n=48, r_bole=0.3, spread=(0.45, 0.95), mat=0, rmax=0.013):
    """Exposed root mat: many thin roots erupting from the bole foot and diving into the soil."""
    az = np.sort(rng.uniform(0, 2 * math.pi, n))
    for i in range(n):
        z0 = rng.uniform(0.0, 0.28) ** 1.3
        r0 = r_bole * (1.0 - 0.5 * z0) * 0.95
        r1 = r0 + rng.uniform(*spread) * (1.0 if rng.random() < 0.7 else 0.4)
        p0 = np.array([r0 * math.cos(az[i]), r0 * math.sin(az[i]), z0])
        az2 = az[i] + rng.normal(0, 0.12)
        p2 = np.array([r1 * math.cos(az2), r1 * math.sin(az2), -0.05])
        mid = 0.45 * p0 + 0.55 * p2 + np.array([0, 0, 0.03 + 0.06 * rng.random() + 0.3 * z0])
        t = np.linspace(0, 1, 5)[:, None]
        pts = (1 - t) ** 2 * p0 + 2 * (1 - t) * t * mid + t ** 2 * p2
        rr = rng.uniform(0.4, 1.0) * rmax * (1 - 0.55 * t[:, 0])
        tube(mb, pts, rr, sides=3, close_tip=True, mat=mat)


def mound(mb, r_in, r_out, h, rng, sides=24, mat=0, z0=0.0):
    """Low conical skirt (root mat / soil mound) around the bole."""
    a = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    jit = 1 + 0.18 * rng.standard_normal(sides) * 0.5
    inner = np.stack([r_in * np.cos(a), r_in * np.sin(a), np.full(sides, z0 + h)], axis=-1)
    mid = np.stack([0.5 * (r_in + r_out) * np.cos(a) * jit, 0.5 * (r_in + r_out) * np.sin(a) * jit,
                    np.full(sides, z0 + h * 0.35)], axis=-1)
    outer = np.stack([r_out * np.cos(a) * jit, r_out * np.sin(a) * jit, np.full(sides, z0 - 0.04)], axis=-1)
    V = np.vstack([inner, mid, outer])
    j = np.arange(sides)
    jn = (j + 1) % sides
    q1 = np.stack([j, j + sides, jn + sides, jn], axis=-1)
    q2 = np.stack([j + sides, j + 2 * sides, jn + 2 * sides, jn + sides], axis=-1)
    mb.add(V, quads=np.vstack([q1, q2]), mat=mat)


def coconut(mb, center, axis, length=0.27, width=0.22, state=0.0, nrand=0.0, rng=None, mat=0,
            husked=False):
    """Trigonal ovoid coconut; axis points from the stalk end toward the tip."""
    axis = nrm(axis)
    N, B = perp_frame(axis[None, :])
    N, B = N[0], B[0]
    nu, nvv = 10, 7
    t = np.linspace(0, 1, nvv + 2)[1:-1]               # exclude poles
    a = np.linspace(0, 2 * math.pi, nu, endpoint=False)
    rot = rng.uniform(0, 6.28) if rng is not None else 0.0
    prof = np.sin(t * math.pi) ** 0.8 * (1 + 0.12 * (0.5 - t))   # fuller at the stalk end
    tri = 1 + (0.07 if not husked else 0.03) * np.cos(3 * (a + rot))
    rr = 0.5 * width * prof[:, None] * tri[None, :]
    zz = (t - 0.5) * length
    V = (center + zz[:, None, None] * axis + rr[..., None] * (np.cos(a)[None, :, None] * N + np.sin(a)[None, :, None] * B)).reshape(-1, 3)
    p0 = center - 0.5 * length * axis
    p1 = center + 0.52 * length * axis
    V = np.vstack([V, p0, p1])
    i = np.arange(nvv - 1)[:, None]
    j = np.arange(nu)[None, :]
    a0 = i * nu + j
    a1 = i * nu + (j + 1) % nu
    quads = np.stack([a0, a0 + nu, a1 + nu, a1], axis=-1).reshape(-1, 4)
    ip0, ip1 = nu * nvv, nu * nvv + 1
    jj = np.arange(nu)
    tris = np.vstack([np.stack([np.full(nu, ip0), jj, (jj + 1) % nu], axis=-1),
                      np.stack([np.full(nu, ip1), (nvv - 1) * nu + (jj + 1) % nu, (nvv - 1) * nu + jj], axis=-1)])
    mb.add(V, tris=tris, quads=quads, mat=mat, nut=np.array([state, nrand, 0.0]))
