"""Red mangrove clumps, seedlings and far islet canopy masses."""
import math

import numpy as np

from veg_core import (UP, MeshAcc, Tree, bezier, cones, fbm, icosphere, leaf_template, leaf_template2f, leaf_template4,
                      leaf_template4f, leaf_template6, mesh_neighbors_mean, normalize, perp_basis,
                      place_leaves, resample, rotate_about, space_colonize, tube, tube_tree, vnoise)

# ---------------------------------------------------------------------------- parameters
CLUMPS = {
    #  name           seed  height width stems lobes attr  leaf_per  prop roots  tri budget
    "Mangrove_A": dict(seed=11, H=5.6, W=8.0, stems=4, lobes=5, n_attr=5600, props=46, sides=(4, 9), pairs=(3, 5), budget=218_000),
    "Mangrove_B": dict(seed=23, H=4.8, W=6.8, stems=3, lobes=4, n_attr=5000, props=36, sides=(4, 9), pairs=(3, 5), budget=148_000, skirt=0.62),
    "Mangrove_C": dict(seed=37, H=4.3, W=6.2, stems=3, lobes=4, n_attr=4200, props=32, sides=(5, 10), pairs=(3, 5), budget=148_000, skirt=0.70),
    "Mangrove_D": dict(seed=51, H=6.6, W=9.4, stems=5, lobes=6, n_attr=4400, props=52, sides=(4, 8), pairs=(3, 5), budget=218_000),
}
CLUMP_TRI_BUDGET = 148_000      # default when a clump has no "budget"
LEAF_LEN = (0.10, 0.135)
ROOT_BOTTOM = -0.8
WATERLINE = 0.0
CORE_LEVEL = 0.76               # opaque dark canopy core at this fraction of the envelope
CORE_SUBDIV = 4                 # icosphere subdivisions of the core (5120 tris)
OUTER_E = 0.95                  # leaves beyond this envelope fraction get the 4-tri template, others 2-tri
HANG = 0.35                     # lower canopy edge may hang this far below the envelope bottom at the rim
YOUNG_FRAC = 0.15               # outermost / topmost leaf fraction flagged as lighter new growth ("young")
# clumps with "skirt": z of the hanging outer leaf skirt (fillers; closes the strip between water and leaves)

ISLETS = {  # far: packed low-poly crown domes; mid: finer crowns plus a real leaf layer on the edge crowns
    "MangroveIslet_Far_A": dict(seed=101, D=30.0, budget=39_000, mid=False),
    "MangroveIslet_Far_B": dict(seed=202, D=60.0, budget=39_000, mid=False),
    "MangroveIslet_Far_C": dict(seed=303, D=110.0, budget=39_000, mid=False),
    "MangroveIslet_Mid_A": dict(seed=404, D=25.0, budget=118_000, mid=True),
    "MangroveIslet_Mid_B": dict(seed=505, D=45.0, budget=118_000, mid=True),
}
CROWN_R = (2.0, 4.0)            # crown radius range (4-8 m across)
ISLET_LEAF_LEN = (0.14, 0.20)   # mid-islet leaves, slightly oversized so they still register at 100-250 m

# 6-tri leaf variants for clumps: (t1, w1, t2, w2, fold, curl, bend)
MANGROVE_LEAF6 = [
    (0.36, 0.22, 0.74, 0.17, 0.12, 0.10, 0.00),
    (0.34, 0.23, 0.72, 0.18, 0.18, 0.05, 0.04),
    (0.38, 0.21, 0.76, 0.16, 0.07, 0.16, -0.05),
    (0.35, 0.24, 0.73, 0.18, 0.12, -0.04, 0.02),
]
MANGROVE_LEAF4F = [   # (t1, w1, t2, w2, fold, curl, bend)
    (0.30, 0.23, 0.72, 0.18, 0.14, 0.10, 0.0),
    (0.32, 0.22, 0.70, 0.19, 0.20, 0.05, 0.04),
    (0.28, 0.24, 0.73, 0.17, 0.09, 0.16, -0.04),
    (0.31, 0.23, 0.71, 0.18, 0.15, -0.03, 0.02),
]
MANGROVE_LEAF4 = [
    (0.30, 0.23, 0.74, 0.17, 0.12, 0.05, 0.0),
    (0.32, 0.22, 0.72, 0.18, 0.06, -0.06, 0.04),
    (0.28, 0.24, 0.75, 0.16, 0.18, 0.03, -0.04),
]
# 8-tri leaf variants (seedlings, close-up): (stations, fold, curl, bend)
MANGROVE_LEAF_VARIANTS = [
    (((0.30, 0.21), (0.68, 0.19)), 0.10, 0.10, 0.00),
    (((0.32, 0.22), (0.70, 0.18)), 0.16, 0.05, 0.04),
    (((0.28, 0.20), (0.66, 0.20)), 0.06, 0.16, -0.05),
    (((0.30, 0.23), (0.70, 0.20)), 0.12, -0.04, 0.02),
]


# ---------------------------------------------------------------------------- canopy envelope
class Envelope:
    def __init__(self, rng, H, W, n_lobes, bottom_c=2.0, bottom_e=1.15):
        R = W / 2
        self.R, self.H, self.bc, self.be = R, H, bottom_c, bottom_e
        lobes = [((0, 0, H * 0.58), (R * 0.70, R * 0.64, H * 0.36))]
        a0 = rng.uniform(0, 2 * np.pi)
        for k in range(n_lobes):
            a = a0 + 2 * np.pi * k / n_lobes + rng.uniform(-0.4, 0.4)
            d = R * rng.uniform(0.38, 0.58)
            cz = H * rng.uniform(0.40, 0.60)
            rr = R * rng.uniform(0.34, 0.48)
            lobes.append(((d * math.cos(a), d * math.sin(a), cz), (rr, rr * rng.uniform(0.8, 1.1), H * rng.uniform(0.22, 0.32))))
        # emergent crown reaching full height
        a = rng.uniform(0, 2 * np.pi); d = R * 0.15
        lobes.append(((d * math.cos(a), d * math.sin(a), H * 0.70), (R * 0.36, R * 0.34, H * 0.30)))
        self.c = np.array([l[0] for l in lobes], np.float64)
        self.r = np.array([l[1] for l in lobes], np.float64)
        self.seed = int(rng.integers(1000))

    def e(self, P):
        P = np.atleast_2d(P)
        q = (P[:, None, :] - self.c[None]) / self.r[None]
        en = np.linalg.norm(q, axis=2)
        k = np.argmin(en, axis=1)
        e = en[np.arange(len(P)), k]
        e = e * (1.0 + 0.13 * fbm(P * 0.9, 3, seed=self.seed))
        return e, k

    def bottom(self, P):
        rr = np.linalg.norm(P[:, :2], axis=1) / self.R
        return self.bc + (self.be - self.bc) * np.clip(rr, 0, 1.3) ** 1.6

    def normal(self, P, k):
        q = (P - self.c[k]) / self.r[k] ** 2
        n = normalize(q)
        return n

    def sample_surface(self, rng, n, e_lo=0.80, hole_thr=0.46, hang=HANG):
        """Rosette sites for the outer leaf layer: the shell e_lo..1.0, with the
        bottom allowed to hang lower toward the rim. Few small holes."""
        out = []
        R, H = self.R, self.H
        it = 0
        while sum(len(o) for o in out) < n and it < 400:
            it += 1
            C = np.column_stack([rng.uniform(-R * 1.2, R * 1.2, 8000), rng.uniform(-R * 1.2, R * 1.2, 8000),
                                 rng.uniform(self.be - hang, H, 8000)])
            e, _ = self.e(C)
            rr = np.linalg.norm(C[:, :2], axis=1) / R
            bot = self.bottom(C) - hang * np.clip((rr - 0.55) / 0.45, 0, 1)
            ok = (e < 1.0) & (e > e_lo) & (C[:, 2] > bot)
            hole = fbm(C * 0.8, 2, seed=self.seed + 5) > hole_thr
            out.append(C[ok & ~hole])
        return np.vstack(out)[:n]

    def sample(self, rng, n, shell=0.16, inner_p=0.04):
        out = []
        R, H = self.R, self.H
        while sum(len(o) for o in out) < n:
            C = np.column_stack([rng.uniform(-R * 1.2, R * 1.2, 4000), rng.uniform(-R * 1.2, R * 1.2, 4000),
                                 rng.uniform(self.be * 0.9, H, 4000)])
            e, _ = self.e(C)
            ok = (e < 1.0) & (C[:, 2] > self.bottom(C))
            near = e > 1.0 - shell
            # holes: drop points in low-frequency noise pockets to create gaps in the dome
            hole = fbm(C * 0.55, 2, seed=self.seed + 5) > 0.32
            keep = ok & ~hole & (near | (rng.uniform(size=len(C)) < inner_p))
            out.append(C[keep])
        return np.vstack(out)[:n]


def canopy_core(env, level=CORE_LEVEL, subdiv=CORE_SUBDIV, seed=0, hang=HANG, rough=0.0):
    """Closed lumpy shell at `level` of the canopy envelope: star-shaped from the
    canopy centre (outermost crossing per ray), smoothed, fbm lumps, underside
    clamped just above the envelope bottom. Returns verts, tris, per-vertex shade."""
    V0, F = icosphere(subdiv)
    C = np.array([0.0, 0.0, env.H * 0.55])
    ts = np.linspace(0.05, max(env.R * 1.3, env.H), 110)
    P = (C[None, None, :] + V0[:, None, :] * ts[None, :, None]).reshape(-1, 3)
    e, _ = env.e(P)
    inside = (e < level).reshape(len(V0), len(ts))
    idx = len(ts) - 1 - np.argmax(inside[:, ::-1], axis=1)
    r = np.where(inside.any(1), ts[idx], 0.0)
    r = np.maximum(r, np.percentile(r, 10))
    for _ in range(4):
        r = 0.45 * r + 0.55 * mesh_neighbors_mean(r, F, len(V0))
    P = C + V0 * r[:, None]
    lump = 0.24 * fbm(P * 0.9, 3, seed=seed + 31) + 0.09 * fbm(P * 2.6, 2, seed=seed + 32)
    if rough:   # extra fine knobbly displacement (relative to the core size) so no smooth patch survives
        sz = max(env.R, 0.5)
        lump = lump * (sz / 3.5) + rough * sz * (0.08 * fbm(P / sz * 6.0, 2, seed=seed + 35)
                                                 + 0.05 * np.abs(fbm(P / sz * 13.0, 2, seed=seed + 36)))
    P = P + V0 * lump[:, None]
    rr = np.linalg.norm(P[:, :2], axis=1) / env.R
    zmin = env.bottom(P) + 0.12 - 0.6 * hang * np.clip((rr - 0.55) / 0.45, 0, 1) \
        + 0.12 * fbm(P * 1.3, 2, seed=seed + 33)
    P[:, 2] = np.maximum(P[:, 2], zmin)
    shade = 0.5 + 0.5 * fbm(P * 0.7, 2, seed=seed + 34)
    fn = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    if np.sum(fn * (P[F].mean(1) - C)) < 0:
        F = F[:, ::-1].copy()
    return P, F, shade


# ---------------------------------------------------------------------------- helpers
def _stem(tree, rng, base, top_z, lean_dir, D=0.17):
    """Crooked stem polyline from base up to top_z. Returns node ids."""
    ids = [tree.add(base, -1)]
    p = np.array(base, np.float64)
    d = normalize(np.array([lean_dir[0] * 0.35, lean_dir[1] * 0.35, 1.0]))
    while p[2] < top_z:
        d = normalize(d + rng.normal(0, 0.18, 3) + np.array([lean_dir[0], lean_dir[1], 0]) * 0.05 + UP * 0.05)
        if d[2] < 0.45:
            d = normalize(d + UP * 0.5)
        p = p + d * D
        ids.append(tree.add(p, ids[-1]))
    return ids


def spray_sites(rng, tipP, tipD, parP, e, n_side=(2, 6), ln=1.0):
    """Twig sprays on space-colonisation tips: a continuation plus side twigs
    (some forked). Returns twig segments (A, B, r) and rosette sites (pos, dir)."""
    A, B, R, SP, SD = [], [], [], [], []
    for p, d, pp, ee in zip(tipP, tipD, parP, e):
        outer = ee > 0.70
        q = p + normalize(d + rng.normal(0, 0.3, 3)) * rng.uniform(0.10, 0.20) * ln
        A.append(p); B.append(q); R.append(0.0035)
        SP.append(q); SD.append(normalize(q - p))
        nside = rng.integers(*n_side) if outer else rng.integers(0, 2)
        for _ in range(nside):
            base = p if rng.uniform() < 0.5 else (p + pp) / 2
            ax, _b = perp_basis(d[None])
            ax = rotate_about(ax, d[None], [rng.uniform(0, 6.28)])[0]
            dd = rotate_about(d[None], ax[None], [rng.uniform(0.5, 1.05)])[0]
            dd = normalize(dd + UP * 0.15)
            q1 = base + dd * rng.uniform(0.12, 0.28) * ln
            A.append(base); B.append(q1); R.append(0.003)
            SP.append(q1); SD.append(dd)
            if rng.uniform() < 0.4:
                d2 = normalize(dd + rng.normal(0, 0.45, 3))
                m = (base + q1) / 2
                q2 = m + d2 * rng.uniform(0.09, 0.18) * ln
                A.append(m); B.append(q2); R.append(0.0025)
                SP.append(q2); SD.append(d2)
    return np.array(A), np.array(B), np.array(R), np.array(SP), np.array(SD)


def _leaf_tmpls(variants):
    return [leaf_template(st, fold=f, curl=c, bend=b) for st, f, c, b in variants]


def rosettes(rng, tips, dirs, n_pairs=(2, 5), spacing=0.014, length=LEAF_LEN, young=0.7):
    """Decussate leaf pairs crowded at twig ends. Returns per-leaf arrays:
    base position, blade direction, length, rosette index."""
    P, Dd, Ln, Ri = [], [], [], []
    a_all, b_all = perp_basis(dirs)
    for i, (t, d) in enumerate(zip(tips, dirs)):
        npair = rng.integers(n_pairs[0], n_pairs[1] + 1)
        phi0 = rng.uniform(0, 2 * np.pi)
        a, b = a_all[i], b_all[i]
        for k in range(npair):
            age = k / max(1, npair - 1)
            alpha = np.radians(rng.uniform(18, 32) + age * rng.uniform(25, 50))
            for s in (0, np.pi):
                phi = phi0 + k * np.pi / 2 + s + rng.normal(0, 0.25)
                ld = np.cos(alpha) * d + np.sin(alpha) * (np.cos(phi) * a + np.sin(phi) * b)
                P.append(t - d * (k * spacing))
                Dd.append(ld)
                Ln.append(rng.uniform(*length) * (young + (1 - young) * min(1.0, age * 1.5 + 0.2)))
                Ri.append(i)
    return np.array(P), np.array(Dd), np.array(Ln), np.array(Ri)


def orient_normals(rng, D, outward, depth, up_w=0.95, out_w=0.55, rnd=0.40):
    """Leaf upper-surface normals: toward the sky and outward on the outside,
    more random inside the canopy."""
    n = UP[None] * up_w + outward * out_w + rng.normal(0, 1, D.shape) * (rnd + 0.5 * depth[:, None])
    return normalize(n)


def flatten_dirs(D, k=0.55):
    D = D.copy()
    D[:, 2] *= k
    return normalize(D)


# ---------------------------------------------------------------------------- prop roots
def prop_root(acc, rng, S, o, span, r0, z_end=ROOT_BOTTOM, mat=0, depth=0, max_depth=2, tris=None):
    """Arching stilt root from S outward along horizontal o, ending at z_end,
    with chance of secondary arches springing from it."""
    S = np.asarray(S, np.float64)
    E = S + o * span
    E[2] = z_end - rng.uniform(0, 0.08)
    h = S[2] - E[2]
    P1 = S + o * span * rng.uniform(0.35, 0.6) + UP * h * rng.uniform(-0.12, 0.22)
    P2 = E + UP * h * rng.uniform(0.30, 0.62) - o * span * rng.uniform(0.0, 0.12)
    n = max(7, int((span + h) / 0.17))
    C = bezier(S, P1, P2, E, n)
    # wobble
    t = np.linspace(0, 1, n)
    a, b = perp_basis(normalize(np.gradient(C, axis=0)))
    w = np.sin(np.pi * t) ** 0.7
    seed = int(rng.integers(1 << 20))
    amp = rng.uniform(0.025, 0.06)
    C = C + a * (amp * w * vnoise(np.column_stack([t * 3, np.zeros(n), np.zeros(n) + seed % 97]), seed))[:, None] \
          + b * (amp * w * vnoise(np.column_stack([t * 3, np.ones(n) * 5, np.zeros(n) + seed % 89]), seed + 1))[:, None]
    R = r0 * (1.0 - 0.22 * t) * (1 + 0.35 * np.exp(-t * 12))
    tris[0] += tube(acc, C, R, 5 if r0 > 0.015 else 4, mat, rand_twist=rng.uniform(0, 6), root=1.0,
                    wood_rand=rng.uniform())
    if depth < max_depth:
        nsec = rng.choice([0, 1, 1, 2]) if depth == 0 else rng.choice([0, 0, 1])
        for _ in range(nsec):
            k = int(n * rng.uniform(0.25, 0.55))
            S2 = C[k]
            ang = rng.choice([-1, 1]) * rng.uniform(0.35, 1.0)
            o2 = rotate_about(o[None], UP[None], [ang])[0]
            o2[2] = 0
            o2 = normalize(o2)
            prop_root(acc, rng, S2, o2, rng.uniform(0.5, 1.3), r0 * rng.uniform(0.6, 0.8), z_end, mat,
                      depth + 1, max_depth, tris)
    return C


def aerial_root(acc, rng, S, mat=0, tris=None):
    z_end = rng.uniform(ROOT_BOTTOM, 1.2)
    n = max(4, int((S[2] - z_end) / 0.25))
    t = np.linspace(0, 1, n)
    drift = rng.normal(0, 0.12, 2)
    C = np.column_stack([S[0] + drift[0] * t + rng.normal(0, 0.01, n), S[1] + drift[1] * t + rng.normal(0, 0.01, n),
                         S[2] + (z_end - S[2]) * t])
    r = rng.uniform(0.004, 0.009)
    tris[0] += tube(acc, C, r * (1 - 0.3 * t), 4, mat, root=1.0, wood_rand=rng.uniform())


def young_flags(rng, e, zrel, sel, frac=YOUNG_FRAC):
    """1.0 for the outermost / topmost `frac` of the selected leaves (new growth)."""
    score = np.minimum(e, 1.0) + 0.35 * zrel + rng.uniform(0, 0.12, len(e))
    y = np.zeros(len(e))
    if len(sel):
        thr = np.quantile(score[sel], 1 - frac)
        y[sel] = (score[sel] >= thr).astype(float)
    return y


def envelope_radius(env, th, z, e_max=0.97):
    """Outermost horizontal radius of the envelope at height z for angles th."""
    rs = np.linspace(0.05, env.R * 1.4, 70)
    P = np.stack([np.cos(th)[:, None] * rs[None], np.sin(th)[:, None] * rs[None],
                  np.full((len(th), len(rs)), z)], -1).reshape(-1, 3)
    e, _ = env.e(P)
    ins = (e < e_max).reshape(len(th), len(rs))
    idx = len(rs) - 1 - np.argmax(ins[:, ::-1], axis=1)
    return np.where(ins.any(1), rs[idx], env.R * 0.6)


def _skirt(acc, env, rng, z_bot, seed, n_th=72):
    """Hanging outer leaf skirt for filler clumps: a dark curtain (core material)
    from the canopy edge down to z_bot just inside the rim, plus rosette sites in
    front of it with drooping sprays. Returns sites, dirs, curtain tris."""
    z_top = env.be + 0.9
    th = 2 * np.pi * np.arange(n_th) / n_th
    rs = envelope_radius(env, th, z_top)
    rs = 0.5 * rs + 0.25 * (np.roll(rs, 1) + np.roll(rs, -1))
    zb = z_bot + 0.18 * fbm(np.column_stack([np.cos(th) * 2, np.sin(th) * 2, np.zeros(n_th)]), 2, seed=seed + 41)
    levels = [(z_top + 0.3, 0.80), (z_top - 0.2, 0.86), (0.5 * (z_top + z_bot), 0.89), (None, 0.91)]
    rings = []
    for z, f in levels:
        zz = zb + 0.05 if z is None else np.full(n_th, z)
        rings.append(np.column_stack([np.cos(th) * rs * f, np.sin(th) * rs * f, zz]))
    V = np.vstack(rings)
    j = np.arange(n_th); jn = (j + 1) % n_th
    F = np.concatenate([np.stack([k * n_th + j, k * n_th + jn, (k + 1) * n_th + jn, (k + 1) * n_th + j], -1)
                        for k in range(len(rings) - 1)])
    f0 = V[F[0]]
    if np.dot(np.cross(f0[1] - f0[0], f0[3] - f0[0]), [np.cos(th[0]), np.sin(th[0]), 0]) < 0:
        F = F[:, ::-1]
    acc.add(V, F, 2, leaf_rand=0.5 + 0.5 * fbm(V * 0.8, 2, seed=seed + 42), depth=np.ones(len(V)))
    # sites in front of the curtain
    n = int(n_th * 22)
    t = rng.uniform(0, 2 * np.pi, n)
    ri = np.interp(t, np.append(th, 2 * np.pi), np.append(rs, rs[0]))
    zbi = np.interp(t, np.append(th, 2 * np.pi), np.append(zb, zb[0]))
    z = rng.uniform(0, 1, n) ** 0.8 * (z_top + 0.2 - zbi) + zbi
    r = ri * rng.uniform(0.90, 1.0, n)
    KP = np.column_stack([np.cos(t) * r, np.sin(t) * r, z])
    KD = normalize(np.column_stack([np.cos(t), np.sin(t), np.full(n, -0.6)]) + rng.normal(0, 0.4, (n, 3)))
    return KP, KD, len(F) * 2


# ---------------------------------------------------------------------------- clump
def build_clump(name, coll, mats, cfg, leaf_scale=1.0, verbose=True):
    rng = np.random.default_rng(cfg["seed"])
    H, W = cfg["H"], cfg["W"]
    env = Envelope(rng, H, W, cfg["lobes"])
    attr = env.sample(rng, cfg["n_attr"])
    tree = Tree()
    stems = []
    for s in range(cfg["stems"]):
        a = 2 * np.pi * s / cfg["stems"] + rng.uniform(-0.5, 0.5)
        r = rng.uniform(0.15, 0.7)
        base = np.array([r * math.cos(a), r * math.sin(a), 0.0])
        base[2] = ROOT_BOTTOM if rng.uniform() < 0.45 else rng.uniform(0.35, 0.75)
        lean = np.array([math.cos(a), math.sin(a), 0.0])
        ids = _stem(tree, rng, base, rng.uniform(1.5, 2.3), lean)
        stems.append(ids)
    space_colonize(tree, attr, lambda p: p[2] > 1.15, D=0.2, di=1.2, dk=0.26, iters=200,
                   tropism=(0, 0, 0.04), jitter=0.12, rng=rng)
    # crookedness
    P = np.array(tree.pos)
    par = np.array(tree.parent)
    jit = np.column_stack([fbm(P * 1.7, 2, seed=s) for s in (1, 2, 3)]) * 0.05
    jit[par < 0] = 0
    tree.pos = list(P + jit)
    tree.finalize(tip_r=0.0055, exp=2.05, max_r=0.13)
    acc = MeshAcc()
    wood = [tube_tree(acc, tree, 0, rng=rng, root=0.0)]
    # ---- prop roots
    tris = [0]
    stem_nodes = [i for ids in stems for i in ids]
    for ids in stems:
        Pz = tree.P[ids]
        lo = max(Pz[0, 2], 0.25)
        if Pz[0, 2] > 0.0:   # floating base: the trunk splits into a fan of props
            S0 = Pz[0]
            nf = rng.integers(4, 7)
            a0 = rng.uniform(0, 6.28)
            for k in range(nf):
                a = a0 + 6.28 * k / nf + rng.uniform(-0.4, 0.4)
                o = np.array([math.cos(a), math.sin(a), 0.0])
                prop_root(acc, rng, S0 - UP * 0.02, o, rng.uniform(0.35, 0.9), tree.radius[ids[0]] * rng.uniform(0.45, 0.6),
                          tris=tris, max_depth=1)
        cz = tree.P[ids, 2]
        nr = max(3, int(cfg["props"] / len(stems) * 0.62))
        for _ in range(nr):
            zt = lo + 1.7 * rng.uniform() ** 1.6
            i = ids[int(np.argmin(np.abs(cz - zt)))]
            S = tree.P[i]
            o = np.array([S[0], S[1], 0.0])
            o = normalize(o if np.linalg.norm(o) > 0.05 else rng.normal(0, 1, 3) * [1, 1, 0])
            o = normalize(rotate_about(o[None], UP[None], [rng.uniform(-1.4, 1.4)])[0] * [1, 1, 0])
            span = 0.3 + (S[2] - ROOT_BOTTOM) * rng.uniform(0.35, 0.85)
            prop_root(acc, rng, S, o, span, rng.uniform(0.017, 0.027), tris=tris)
    # from low branches
    br = [i for i in range(len(tree.P)) if 0.9 < tree.P[i, 2] < 2.1 and tree.radius[i] > 0.012
          and np.linalg.norm(tree.P[i, :2]) > 0.9 and i not in stem_nodes]
    rng.shuffle(br)
    chosen = []
    for i in br:
        if all(np.linalg.norm(tree.P[i] - tree.P[j]) > 0.7 for j in chosen):
            chosen.append(i)
        if len(chosen) >= int(cfg["props"] * 0.3):
            break
    for i in chosen:
        S = tree.P[i]
        o = normalize(np.array([S[0], S[1], 0.0]))
        o = normalize(rotate_about(o[None], UP[None], [rng.uniform(-0.8, 0.8)])[0] * [1, 1, 0])
        prop_root(acc, rng, S, o, rng.uniform(0.4, 1.0) + 0.25 * S[2], rng.uniform(0.012, 0.019), tris=tris, max_depth=1)
    # aerial roots
    hi = [i for i in range(len(tree.P)) if 1.8 < tree.P[i, 2] < 4.2 and tree.radius[i] > 0.008]
    for i in rng.choice(hi, size=min(len(hi), 12), replace=False):
        aerial_root(acc, rng, tree.P[i], tris=tris)
    wood.append(tris[0])
    # ---- twigs + leaves
    term = [i for i in range(len(tree.P)) if not tree.children[i] and tree.par[i] >= 0]
    tipP = tree.P[term]
    tipD = normalize(tipP - tree.P[tree.par[term]])
    te, _ = env.e(tipP)
    TA, TB, TR, allP, allD = spray_sites(rng, tipP, tipD, tree.P[tree.par[term]], te, cfg.get("sides", (3, 7)))
    wood[0] += cones(acc, TA, TB, TR, 0, root=np.zeros(len(TA)), wood_rand=rng.uniform(size=len(TA)))
    budget = cfg.get("budget", CLUMP_TRI_BUDGET)
    # ---- opaque dark canopy core: no sky / water through the middle of the dome
    CV, CF, cshade = canopy_core(env, seed=cfg["seed"])
    acc.add(CV, CF, 2, leaf_rand=cshade, depth=np.ones(len(CV)))
    btris = len(CF)
    # ---- rosette sites: twig sprays + a dense outer leaf layer over the core
    tmpl4 = [leaf_template4f(*v) for v in MANGROVE_LEAF4F]
    tmpl2 = [leaf_template2f(fold=f, curl=c, bend=b) for (_t1, _w1, _t2, _w2, f, c, b) in MANGROVE_LEAF4F]
    leaf_tri_budget = budget - sum(wood) - btris - 300
    est_leaves = int(leaf_tri_budget / 2.5)
    n_tw_leaves = int(len(allP) * np.mean(cfg.get("pairs", (2, 5))) * 2)
    n_surf = max(0, int((est_leaves * 1.25 - n_tw_leaves) / 8.0))
    SP = env.sample_surface(rng, n_surf)
    e_s, k_s = env.e(SP)
    out_s = env.normal(SP, k_s)
    hang_s = SP[:, 2] < env.bottom(SP) + 0.3          # lower edge: drooping sprays
    SD = normalize(out_s * 0.7 + UP * np.where(hang_s, -0.35, 0.55)[:, None] + rng.normal(0, 0.45, SP.shape))
    sites = np.vstack([allP, SP])
    sdirs = np.vstack([allD, SD])
    if cfg.get("skirt"):
        KP, KD, ktris = _skirt(acc, env, rng, cfg["skirt"], cfg["seed"])
        btris += ktris
        leaf_tri_budget -= ktris
        sites = np.vstack([sites, KP])
        sdirs = np.vstack([sdirs, KD])
    LP, LD, LL, LR = rosettes(rng, sites, sdirs, n_pairs=cfg.get("pairs", (2, 5)), spacing=0.03,
                              length=(LEAF_LEN[0] * leaf_scale, LEAF_LEN[1] * leaf_scale))
    LD = flatten_dirs(LD, 0.6)
    e, k = env.e(LP)
    depth = np.clip((1.0 - e) * 2.4, 0, 1)
    outward = env.normal(LP, k)
    outward[:, 2] = np.maximum(outward[:, 2], -0.35)
    nrm = orient_normals(rng, LD, outward, depth, up_w=0.55, out_w=0.9, rnd=0.35)
    # leaves buried in the core are invisible
    keep = e > CORE_LEVEL - 0.02
    LP, LD, LL, LR, depth, nrm, e = LP[keep], LD[keep], LL[keep], LR[keep], depth[keep], nrm[keep], e[keep]
    outer = e > OUTER_E
    # budget: outermost leaves 4 tris, bulk 2 tris; drop the deepest first
    n4 = int(outer.sum())
    if n4 * 4 > leaf_tri_budget * 0.45:
        n4 = int(leaf_tri_budget * 0.45 / 4)
    n2 = int((leaf_tri_budget - n4 * 4) / 2)
    score = -e + rng.uniform(0, 0.08, len(LP))
    order = np.argsort(score)
    sel = order[:n4 + n2]
    is4 = np.zeros(len(LP), bool)
    is4[sel[:n4]] = True
    sel = np.sort(sel)
    branch_rand = 0.5 + 0.5 * vnoise(sites[LR] * 0.9, seed=cfg["seed"])
    leaf_rand = rng.uniform(size=len(LP))
    young = young_flags(rng, e, LP[:, 2] / env.H, sel)
    var = rng.integers(len(tmpl4), size=len(LP))
    ws = rng.uniform(0.85, 1.15, len(LP))
    ltris = 0
    for group, tmpls in ((is4, tmpl4), (~is4, tmpl2)):
        for vi, tm in enumerate(tmpls):
            m = np.zeros(len(LP), bool)
            m[sel] = True
            m &= group & (var == vi)
            ltris += place_leaves(acc, tm, LP[m] + LD[m] * 0.008, LD[m], nrm[m], LL[m],
                                  width_scale=ws[m], mat=1,
                                  leaf_rand=leaf_rand[m], branch_rand=branch_rand[m], depth=depth[m], young=young[m])
    obj = acc.build(name, coll, [mats["bark_mangrove"], mats["leaf_mangrove"], mats["mangrove_core"]])
    if verbose:
        print(f"[veg] {name}: core {btris} nodes {len(tree.P)} tips {len(term)} surf sites {len(SP)} "
              f"leaves {len(sel)} (4-tri {n4}) wood {wood[0]} roots {wood[1]} leaf tris {ltris} total {acc.tri_count()}")
    return obj, acc.tri_count()


# ---------------------------------------------------------------------------- seedling
def build_seedling(name, coll, mats, seed, height):
    rng = np.random.default_rng(seed)
    acc = MeshAcc()
    tris = [0]
    base_z = rng.uniform(0.12, 0.22)
    n = 8
    t = np.linspace(0, 1, n)
    lean = rng.normal(0, 0.06, 2)
    C = np.column_stack([lean[0] * t ** 1.5 + rng.normal(0, 0.006, n), lean[1] * t ** 1.5 + rng.normal(0, 0.006, n),
                         base_z + (height - base_z) * t])
    C[0, 2] = -0.25
    C[0, :2] = 0
    r0 = 0.006 + 0.007 * height
    tris[0] += tube(acc, C, r0 * (1 - 0.6 * t), 5, 0, root=0.0, wood_rand=rng.uniform())
    # stilt roots from the lower stem
    for k in range(rng.integers(3, 6)):
        S = np.array([0, 0, rng.uniform(base_z, base_z + 0.18 * height)])
        a = rng.uniform(0, 2 * np.pi)
        o = np.array([math.cos(a), math.sin(a), 0.0])
        prop_root(acc, rng, S, o, rng.uniform(0.10, 0.28) * (0.6 + height), r0 * rng.uniform(0.45, 0.7),
                  z_end=-0.18, depth=1, max_depth=1, tris=tris)
    # branches near the top
    tips, dirs = [C[-1]], [normalize(C[-1] - C[-2])]
    for k in range(rng.integers(1, 4)):
        j = int(n * rng.uniform(0.55, 0.85))
        a = rng.uniform(0, 2 * np.pi)
        d = normalize(np.array([math.cos(a), math.sin(a), rng.uniform(0.5, 1.0)]))
        ln = rng.uniform(0.12, 0.28) * height
        q = C[j] + d * ln + np.array([0, 0, -0.02])
        tris[0] += tube(acc, np.array([C[j], (C[j] + q) / 2 + [0, 0, 0.02], q]), np.array([r0 * 0.5, r0 * 0.4, r0 * 0.25]), 4, 0,
                        root=0.0, wood_rand=rng.uniform())
        tips.append(q); dirs.append(d)
    tips, dirs = np.array(tips), np.array(dirs)
    LP, LD, LL, LR = rosettes(rng, tips, dirs, n_pairs=(3, 5), spacing=0.03, length=(0.08, 0.12), young=0.6)
    LD = flatten_dirs(LD, 0.5)
    out = normalize(LP - np.array([0, 0, height * 0.8]))
    nrm = orient_normals(rng, LD, out, np.zeros(len(LP)), rnd=0.3)
    tmpls = _leaf_tmpls(MANGROVE_LEAF_VARIANTS)
    var = rng.integers(len(tmpls), size=len(LP))
    lr = rng.uniform(size=len(LP)); br = rng.uniform(size=len(tips))[LR]
    for vi, tm in enumerate(tmpls):
        m = var == vi
        place_leaves(acc, tm, LP[m] + LD[m] * 0.01, LD[m], nrm[m], LL[m], mat=1,
                     leaf_rand=lr[m], branch_rand=br[m], depth=np.zeros(m.sum()))
    obj = acc.build(name, coll, [mats["bark_mangrove"], mats["leaf_mangrove"]])
    return obj, acc.tri_count()




# ---------------------------------------------------------------------------- islets (far + mid)
# crown dome resolution options (azimuth segments, elevation rings), best first
DOME_LODS = [(24, 10), (20, 9), (18, 8), (16, 7), (14, 6), (12, 5), (11, 5), (10, 4), (9, 4), (10, 3), (9, 3), (8, 3), (7, 3), (6, 3)]
EL_MIN_INNER, EL_MIN_EDGE = -25.0, -60.0
CROWN_PACK = (0.66, 0.64, 0.62, 0.60)   # interior crown spacing as a fraction of (r_i + r_j): heavy overlap


def _outline_fn(seed, R0, ph):
    """Irregular, somewhat elongated islet outline radius as a function of angle."""
    el = 1.0 + 0.25 * (ph[0] % 1.0)                 # elongation 1.0-1.25
    rot = ph[1]

    def Rf(th):
        c, s = np.cos(th), np.sin(th)
        ell = 1.0 / np.sqrt((np.cos(th - rot) / el) ** 2 + (np.sin(th - rot) * el) ** 2)
        p1 = np.column_stack([c * 1.4 + ph[0], s * 1.4 + ph[1], np.zeros_like(c) + ph[2]])
        p2 = np.column_stack([c * R0 / 5 + ph[1], s * R0 / 5 + ph[2], np.zeros_like(c)])
        return R0 * ell * (1 + 0.30 * fbm(p1, 3, seed=seed)) + (1.0 + 0.04 * R0) * fbm(p2, 2, seed=seed + 1)
    return Rf


def _pack_crowns(rng, Rf, R0):
    """A ring of edge crowns along the outline, then dart-thrown interior crowns
    (big first, then smaller to plug holes). Returns centres, radii, edge flags."""
    th = np.linspace(0, 2 * np.pi, 2048, endpoint=False)
    O = np.column_stack([Rf(th) * np.cos(th), Rf(th) * np.sin(th)])
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(O, -1, 0) - O, axis=1))])
    C, Rr, E = [], [], []
    pos = rng.uniform(0, 1)
    while pos < s[-1] - 1.5:
        r = rng.uniform(1.8, 3.4)
        i = int(np.searchsorted(s, pos)) % len(O)
        rad = O[i] / np.linalg.norm(O[i])
        C.append(O[i] - rad * r * rng.uniform(0.25, 0.8)); Rr.append(r); E.append(True)
        pos += r * rng.uniform(0.95, 1.3)
    for (lo, hi, tries), k in zip(((3.0, CROWN_R[1], 3000), (2.4, 3.2, 4000), (CROWN_R[0], 2.6, 6000), (1.7, 2.2, 6000)),
                                  CROWN_PACK):
        Ca, Ra = np.array(C), np.array(Rr)
        for _ in range(tries):
            r = rng.uniform(lo, hi)
            q = rng.uniform(-R0 * 1.35, R0 * 1.35, 2)
            if np.linalg.norm(q) > Rf(np.array([math.atan2(q[1], q[0])]))[0] - r * 0.9:
                continue
            if np.all(np.linalg.norm(Ca - q, axis=1) > k * (Ra + r)):
                C.append(q); Rr.append(r); E.append(False)
                Ca, Ra = np.array(C), np.array(Rr)
    return np.array(C), np.array(Rr), np.array(E)


def _dome_points(cen, r, a, zc, off, dirs, lump_amp, lump_f, seed):
    """Points on lumpy crown domes. dirs (..., 3) unit directions per crown
    (leading axis = crown). Lumps are fbm over the direction, offset per crown."""
    sh = dirs.shape
    p = dirs.reshape(sh[0], -1, 3)
    q = (p * lump_f + off[:, None, :]).reshape(-1, 3)
    f = 1.0 + lump_amp * fbm(q, 3, seed=seed).reshape(sh[0], -1) \
        + 0.4 * lump_amp * fbm(q * 2.7, 2, seed=seed + 1).reshape(sh[0], -1)
    P = np.empty_like(p)
    P[..., 0] = cen[:, None, 0] + r[:, None] * p[..., 0] * f
    P[..., 1] = cen[:, None, 1] + r[:, None] * p[..., 1] * f
    P[..., 2] = zc[:, None] + a[:, None] * p[..., 2] * f
    return P.reshape(sh)


def _dome_mesh(acc, rng, cen, r, a, zc, off, crand, seg, nr, el_min, floor, lump_amp, lump_f, seed, cap):
    """Batch of crown domes (pole + nr rings down to el_min). Returns tri count."""
    n = len(cen)
    if n == 0:
        return 0
    els = np.radians(np.linspace(90, el_min, nr + 1)[1:])
    az = 2 * np.pi * np.arange(seg) / seg
    tw = rng.uniform(0, 2 * np.pi, n)
    A = np.broadcast_to(az[None, None, :] + tw[:, None, None], (n, nr, seg))
    ce = np.cos(els)[None, :, None]
    dirs = np.stack([ce * np.cos(A), ce * np.sin(A), np.broadcast_to(np.sin(els)[None, :, None], A.shape)], -1)
    dirs = np.concatenate([np.broadcast_to(UP, (n, 1, 1, 3)).reshape(n, 1, 3), dirs.reshape(n, -1, 3)], 1)
    P = _dome_points(cen, r, a, zc, off, dirs, lump_amp, lump_f, seed)
    if floor is not None:
        P[..., 2] = np.maximum(P[..., 2], floor[:, None])
    nv = 1 + nr * seg
    j = np.arange(seg); jn = (j + 1) % seg
    F = [np.stack([np.zeros(seg, int), 1 + jn, 1 + j], -1)]
    for k in range(nr - 1):
        a0 = 1 + k * seg + j; a1 = 1 + k * seg + jn; b0 = 1 + (k + 1) * seg + j; b1 = 1 + (k + 1) * seg + jn
        F += [np.stack([a0, a1, b1], -1), np.stack([a0, b1, b0], -1)]
    F = np.concatenate(F)
    depth = np.concatenate([[0.0], np.repeat(np.clip(1.0 - np.sin(els), 0, 1), seg)])
    V = P.reshape(-1, 3)
    FF = (F[None] + (np.arange(n) * nv)[:, None, None]).reshape(-1, 3)
    # outward check on the first crown
    t0 = P[0][F]
    fn = np.cross(t0[:, 1] - t0[:, 0], t0[:, 2] - t0[:, 0])
    if np.sum(fn * (t0.mean(1) - np.array([cen[0, 0], cen[0, 1], zc[0]]))) < 0:
        FF = FF[:, ::-1].copy()
    acc.add(V, FF, 0, crown_rand=np.repeat(crand, nv), depth=np.tile(depth, n), leaf_rand=np.repeat(crand, nv))
    tris = len(FF)
    if cap:   # close the flattened underside of edge crowns (dark, under-canopy material)
        ring = P[:, -seg:, :]
        cc = ring.mean(1)
        Vc = np.concatenate([ring, cc[:, None, :]], 1).reshape(-1, 3)
        Fc = np.stack([j, np.full(seg, seg), jn], -1)
        Fc = (Fc[None] + (np.arange(n) * (seg + 1))[:, None, None]).reshape(-1, 3)
        tc = Vc[Fc[:3]]
        if np.cross(tc[0, 1] - tc[0, 0], tc[0, 2] - tc[0, 0])[2] > 0:
            Fc = Fc[:, ::-1].copy()
        acc.add(Vc, Fc, 1, crown_rand=np.repeat(crand, seg + 1), depth=np.ones(len(Vc)), leaf_rand=np.repeat(crand, seg + 1))
        tris += len(Fc)
    return tris


def build_islet(name, coll, mats, cfg):
    """Mangrove islet as a carpet of packed, individual lumpy crown domes, with
    lower edge crowns overhanging a dark under-canopy / prop-root band and a pale
    mud line at the waterline. Mid islets get finer crowns plus a leaf layer."""
    seed, D, budget, mid = cfg["seed"], cfg["D"], cfg["budget"], cfg["mid"]
    rng = np.random.default_rng(seed)
    R0 = D / 2
    Rf = _outline_fn(seed, R0, rng.uniform(0, 100, 3))
    cen, rad, edge = _pack_crowns(rng, Rf, R0)
    n = len(cen)
    ang = np.arctan2(cen[:, 1], cen[:, 0])
    de = Rf(ang) - np.linalg.norm(cen, axis=1)
    f = np.clip((de - 1.0) / 8.0, 0, 1) ** 0.7
    ht = 3.2 + 3.0 * f + 1.3 * fbm(np.column_stack([cen * 0.07, np.full(n, 3.0)]), 2, seed=seed + 5) \
        + rng.uniform(-0.5, 0.5, n)
    em = (rng.uniform(size=n) < 0.05) & ~edge
    ht[em] += rng.uniform(0.8, 1.5, em.sum())
    a = rad * np.where(edge, rng.uniform(0.55, 0.72, n), rng.uniform(0.50, 0.70, n))
    ht[edge] = np.clip(ht[edge], 2.8, 4.0)
    zc = ht - a
    off = rng.uniform(-50, 50, (n, 3))
    crand = rng.uniform(size=n)
    floor = 1.0 + 0.3 * (0.5 + 0.5 * fbm(np.column_stack([cen * 0.3, np.zeros(n)]), 2, seed=seed + 2))
    lump_amp, lump_f = (0.17, 2.8) if mid else (0.14, 2.4)
    # ---- skirt loops (under-canopy -> prop roots -> pale waterline -> mud)
    perim = 2 * np.pi * R0 * 1.15
    n_out = int(np.clip(perim / 0.9, 64, 700))
    th = 2 * np.pi * np.arange(n_out) / n_out
    Ro = Rf(th)
    radial = np.column_stack([np.cos(th), np.sin(th), np.zeros(n_out)])
    O = radial * Ro[:, None]
    nz = lambda k, s: fbm(np.column_stack([O[:, :2] * s, np.full(n_out, float(k))]), 2, seed=seed + k)
    und = O - radial * 0.8; und[:, 2] = 1.15 + 0.1 * nz(11, 0.4)
    rt = O - radial * (0.3 + 0.15 * nz(12, 0.3))[:, None]; rt[:, 2] = 0.7 + 0.15 * nz(13, 0.5)
    wl = O + radial * (0.15 + 0.1 * nz(14, 0.3))[:, None]; wl[:, 2] = 0.03
    mud = O + radial * 0.6; mud[:, 2] = -0.5
    skirt_tris = 3 * 2 * n_out + n_out
    # ---- crown resolution from the budget
    n_e, n_i = int(edge.sum()), int((~edge).sum())
    crown_budget = (budget * (0.42 if mid else 1.0)) - skirt_tris - 200
    cost = lambda sg, nr: n_i * sg * (1 + 2 * (nr - 1)) + n_e * (sg * (1 + 2 * nr) + sg)
    lods = DOME_LODS if mid else DOME_LODS[2:]
    seg, nr = next(((sg, k) for sg, k in lods if cost(sg, k) <= crown_budget), lods[-1])
    acc = MeshAcc()
    tris = 0
    I = ~edge
    tris += _dome_mesh(acc, rng, cen[I], rad[I], a[I], zc[I], off[I], crand[I], seg, nr, EL_MIN_INNER, None,
                       lump_amp, lump_f, seed + 20, cap=False)
    tris += _dome_mesh(acc, rng, cen[edge], rad[edge], a[edge], zc[edge], off[edge], crand[edge], seg, nr + 1,
                       EL_MIN_EDGE, floor[edge], lump_amp, lump_f, seed + 20, cap=True)
    loops = [und, rt, wl, mud]
    for k in range(3):
        A_, B_ = loops[k], loops[k + 1]
        Vb = np.vstack([A_, B_])
        j = np.arange(n_out); jn = (j + 1) % n_out
        Fq = np.stack([j, jn, n_out + jn, n_out + j], -1)
        f0 = Vb[Fq[0]]
        nrm = np.cross(f0[1] - f0[0], f0[3] - f0[0])
        if np.dot(nrm, radial[0]) + nrm[2] < 0:
            Fq = Fq[:, ::-1]
        acc.add(Vb, Fq, 1, depth=np.ones(2 * n_out))
    # dark floor under the crowns (shows in the gaps between crowns)
    Vf = np.vstack([und, [[0, 0, 1.15]]])
    Ff = np.stack([np.arange(n_out), (np.arange(n_out) + 1) % n_out, np.full(n_out, n_out)], -1)
    if np.cross(Vf[Ff[0, 1]] - Vf[Ff[0, 0]], Vf[Ff[0, 2]] - Vf[Ff[0, 0]])[2] < 0:
        Ff = Ff[:, ::-1]
    acc.add(Vf, Ff, 1, depth=np.ones(n_out + 1))
    tris += skirt_tris
    nleaf = 0
    mats_list = [mats["leaf_mangrove_far"], mats["mangrove_far_under"]]
    if mid:
        # ---- leaf layer on the outward/upper faces of edge crowns and on crown tops
        leaf_budget = budget - acc.tri_count() - 300
        n_sites = max(0, int(leaf_budget / 2 / 6.0 * 1.1))
        w_c = np.where(edge, 1.0, 0.35) * rad ** 2
        ci = rng.choice(n, size=n_sites, p=w_c / w_c.sum())
        el = np.arcsin(rng.uniform(np.sin(np.radians(-40)), np.sin(np.radians(88)), n_sites))
        el = np.where(edge[ci], el, np.abs(el) * 0.5 + np.radians(40))
        azs = rng.uniform(0, 2 * np.pi, n_sites)
        dd = np.column_stack([np.cos(el) * np.cos(azs), np.cos(el) * np.sin(azs), np.sin(el)])
        P = np.empty((n_sites, 3))
        for c in np.unique(ci):
            m = ci == c
            P[m] = _dome_points(cen[c:c + 1], rad[c:c + 1], a[c:c + 1], zc[c:c + 1], off[c:c + 1], dd[m][None],
                                lump_amp, lump_f, seed + 20)[0]
        outward = normalize(dd * np.array([1, 1, 1.4]))
        P = P + outward * rng.uniform(-0.02, 0.12, n_sites)[:, None]
        radial_c = normalize(np.column_stack([cen[ci], np.zeros(n_sites)]))
        vis = (np.sum(outward * radial_c, 1) > -0.25) | (el > np.radians(35))
        ok = vis & (P[:, 2] > floor[ci] + 0.05)
        P, outward, ci = P[ok], outward[ok], ci[ok]
        SD = normalize(outward * 0.8 + UP * 0.35 + rng.normal(0, 0.4, P.shape))
        LP, LD, LL, LR = rosettes(rng, P, SD, n_pairs=(2, 4), spacing=0.035, length=ISLET_LEAF_LEN)
        LD = flatten_dirs(LD, 0.6)
        nrm = orient_normals(rng, LD, outward[LR], np.zeros(len(LP)), up_w=0.6, out_w=0.9, rnd=0.35)
        nmax = int(leaf_budget / 2)
        if len(LP) > nmax:
            s_ = np.sort(rng.choice(len(LP), nmax, replace=False))
            LP, LD, LL, LR, nrm = LP[s_], LD[s_], LL[s_], LR[s_], nrm[s_]
        tm2 = [leaf_template2f(fold=fo, curl=cu, bend=be) for (_t1, _w1, _t2, _w2, fo, cu, be) in MANGROVE_LEAF4F]
        var = rng.integers(len(tm2), size=len(LP))
        lr = rng.uniform(size=len(LP))
        for vi, tm in enumerate(tm2):
            m = var == vi
            nleaf += place_leaves(acc, tm, LP[m], LD[m], nrm[m], LL[m], width_scale=rng.uniform(0.85, 1.15, m.sum()),
                                  mat=2, leaf_rand=lr[m], branch_rand=crand[ci[LR[m]]], depth=np.zeros(m.sum()))
        mats_list.append(mats["leaf_mangrove"])
    obj = acc.build(name, coll, mats_list)
    print(f"[veg] {name}: crowns {n} (edge {n_e}) dome lod {seg}x{nr} leaf tris {nleaf} total {acc.tri_count()}")
    return obj, acc.tri_count()
