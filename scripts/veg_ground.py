"""Ground cover and beach litter: sea oats, grass tufts, railroad vine, wrack,
driftwood, coral-rock rubble."""
import math

import numpy as np

import common
from veg_core import (UP, MeshAcc, cones, fbm, icosphere, leaf_template4f, normalize, perp_basis,
                      place_leaves, rotate_about, tube, vnoise)

TUFTS = {   # name: seed, blades, height range, dry fraction range of leaf_rand, droop, seed stalks
    "GrassTuft_A": dict(seed=401, n=70, h=(0.10, 0.20), lr=(0.0, 0.45), droop=0.9, width=0.0035, stalks=0),
    "GrassTuft_B": dict(seed=402, n=80, h=(0.18, 0.34), lr=(0.45, 1.0), droop=1.3, width=0.003, stalks=0),
    "GrassTuft_C": dict(seed=403, n=60, h=(0.22, 0.40), lr=(0.0, 0.95), droop=1.0, width=0.004, stalks=6),
    "GrassTuft_D": dict(seed=404, n=36, h=(0.15, 0.30), lr=(0.1, 0.8), droop=0.7, width=0.007, stalks=3),
}
SEAOATS = {
    "SeaOats_A": dict(seed=501, culms=7, blades=210, h=1.45),
    "SeaOats_B": dict(seed=502, culms=4, blades=150, h=1.10),
    "SeaOats_C": dict(seed=503, culms=9, blades=240, h=1.60),
}


# ---------------------------------------------------------------------------- grass blades
def blades(acc, rng, base, az, incl, length, width, droop, nseg=5, mat=0, fold=0.35, twist=None,
           leaf_rand=None, branch_rand=None, depth=None):
    """Vectorised grass/strap blades: V-folded strip (3 verts across) that
    starts at inclination `incl` (rad from vertical) and droops by `droop` rad
    toward the tip. Returns tri count."""
    N = len(base)
    t = np.linspace(0, 1, nseg + 1)
    th = incl[:, None] + droop[:, None] * t[None] ** 1.5
    ca, sa = np.cos(az)[:, None], np.sin(az)[:, None]
    dirs = np.stack([np.sin(th) * ca, np.sin(th) * sa, np.cos(th)], -1)
    step = (length / nseg)[:, None, None]
    pos = np.concatenate([np.zeros((N, 1, 3)), np.cumsum(dirs[:, :-1] * step, axis=1)], 1) + base[:, None, :]
    side0 = np.stack([-np.sin(az), np.cos(az), np.zeros(N)], -1)[:, None, :].repeat(nseg + 1, 1)
    tw = (twist if twist is not None else rng.normal(0, 0.6, N))[:, None] * t[None]
    cr = np.cross(dirs, side0)
    side = np.cos(tw)[..., None] * side0 + np.sin(tw)[..., None] * cr
    nrm = normalize(np.cross(side, dirs))
    w = width[:, None] * np.clip((1 - t[None]) * 2.2, 0, 1) ** 0.7
    L = pos - side * w[..., None]
    R = pos + side * w[..., None]
    M = pos + nrm * (fold * w)[..., None]
    # verts: per blade 3*nseg + 1 (tip)
    V = np.stack([L[:, :nseg], M[:, :nseg], R[:, :nseg]], 2).reshape(N, 3 * nseg, 3)
    V = np.concatenate([V, pos[:, nseg:nseg + 1]], 1)
    nv = 3 * nseg + 1
    F = []
    for k in range(nseg - 1):
        l0, m0, r0 = 3 * k, 3 * k + 1, 3 * k + 2
        l1, m1, r1 = l0 + 3, m0 + 3, r0 + 3
        F += [(l0, m0, m1), (l0, m1, l1), (m0, r0, r1), (m0, r1, m1)]
    k = nseg - 1
    F += [(3 * k, 3 * k + 1, nv - 1), (3 * k + 1, 3 * k + 2, nv - 1)]
    F = np.array(F)
    FF = (F[None] + (np.arange(N) * nv)[:, None, None]).reshape(-1, 3)
    uv = np.zeros((nv, 3))
    for k in range(nseg):
        uv[3 * k:3 * k + 3, 0] = (-1, 0, 1)
        uv[3 * k:3 * k + 3, 1] = t[k]
    uv[-1, 1] = 1.0
    lr = leaf_rand if leaf_rand is not None else rng.uniform(size=N)
    br = branch_rand if branch_rand is not None else np.full(N, rng.uniform())
    dp = depth if depth is not None else np.zeros(N)
    # interior blades darker near the base
    dvert = np.repeat(dp, nv) * np.tile(1 - uv[:, 1] * 0.7, N)
    acc.add(V.reshape(-1, 3), FF, mat, leafuv=np.tile(uv, (N, 1)), leaf_rand=np.repeat(lr, nv),
            branch_rand=np.repeat(br, nv), depth=dvert)
    return len(FF)


def _tuft_base(rng, n, radius):
    r = radius * np.sqrt(rng.uniform(size=n))
    a = rng.uniform(0, 2 * np.pi, n)
    return np.column_stack([r * np.cos(a), r * np.sin(a), np.full(n, -0.01)]), a, r / max(radius, 1e-6)


def build_tuft(name, coll, mats, cfg):
    rng = np.random.default_rng(cfg["seed"])
    acc = MeshAcc()
    n = cfg["n"]
    base, a, rr = _tuft_base(rng, n, cfg.get("radius", 0.035 + 0.1 * cfg["h"][1]))
    az = a + rng.normal(0, 0.5, n)
    incl = 0.12 + 0.75 * rr * rng.uniform(0.6, 1.0, n)
    length = rng.uniform(*cfg["h"], n) / np.cos(np.minimum(incl, 1.2)) ** 0.3
    droop = cfg["droop"] * rng.uniform(0.3, 1.1, n) * (0.4 + rr)
    lr = rng.uniform(*cfg["lr"], n)
    blades(acc, rng, base, az, incl, length, np.full(n, cfg["width"]) * rng.uniform(0.7, 1.3, n), droop,
           nseg=cfg.get("nseg", 4), mat=0, leaf_rand=lr, branch_rand=rng.uniform(size=n), depth=(1 - rr) * 0.8)
    for k in range(cfg["stalks"]):
        _seed_stalk(acc, rng, cfg["h"][1] * rng.uniform(1.1, 1.5), mats, spike=True)
    obj = acc.build(name, coll, [mats["grass"], mats["straw"], mats["seedhead"]])
    return obj, acc.tri_count()


def _seed_stalk(acc, rng, h, mats, spike=True, base=None):
    """Thin culm with a narrow spike of tiny spikelets (grass tufts)."""
    base = np.zeros(3) if base is None else base
    a = rng.uniform(0, 2 * np.pi)
    lean = rng.uniform(0.05, 0.35)
    n = 6
    t = np.linspace(0, 1, n)
    C = base + np.column_stack([np.sin(lean * t * 1.5) * np.cos(a) * h * 0.5 * t, np.sin(lean * t * 1.5) * np.sin(a) * h * 0.5 * t, h * t])
    tube(acc, C, np.full(n, 0.0012), 3, 1, wood_rand=rng.uniform())
    if spike:
        k = rng.integers(6, 11)
        tt = rng.uniform(0.75, 1.0, k)
        P = np.array([np.interp(x, t, C[:, j]) for x in tt for j in range(3)]).reshape(-1, 3)
        d = normalize(np.array([0, 0, 1.0]) + rng.normal(0, 0.35, (k, 3)))
        place_leaves(acc, leaf_template4f(0.35, 0.28, 0.7, 0.2, 0.3, 0.0), P, d, rng.normal(0, 1, (k, 3)),
                     rng.uniform(0.006, 0.012, k), mat=2, leaf_rand=rng.uniform(size=k),
                     branch_rand=np.full(k, rng.uniform()), depth=np.zeros(k))


# ---------------------------------------------------------------------------- sea oats
def build_seaoats(name, coll, mats, cfg):
    rng = np.random.default_rng(cfg["seed"])
    acc = MeshAcc()
    H = cfg["h"]
    n = cfg["blades"]
    base, a, rr = _tuft_base(rng, n, 0.14)
    az = a + rng.normal(0, 0.6, n)
    incl = 0.10 + 0.55 * rr * rng.uniform(0.5, 1.0, n)
    length = rng.uniform(0.35, 0.85, n) * (0.55 + 0.45 * H / 1.4)
    droop = rng.uniform(0.6, 1.8, n) * (0.5 + rr)
    lr = np.where(rng.uniform(size=n) < 0.16, rng.uniform(0.65, 1.0, n), rng.uniform(0.0, 0.45, n))
    blades(acc, rng, base, az, incl, length, rng.uniform(0.0035, 0.0055, n), droop, nseg=6, mat=0,
           fold=0.6, leaf_rand=lr, branch_rand=rng.uniform(size=n), depth=(1 - rr) * 0.9)
    # culms with drooping panicles
    for c in range(cfg["culms"]):
        h = H * rng.uniform(0.8, 1.0)
        ca = rng.uniform(0, 2 * np.pi)
        b0 = np.array([np.cos(ca), np.sin(ca), 0]) * rng.uniform(0, 0.08)
        lean = rng.uniform(0.04, 0.22)
        n_s = 10
        t = np.linspace(0, 1, n_s)
        arc = lean * t ** 2 * h + 0.10 * h * t ** 4   # nods over at the top
        C = np.column_stack([b0[0] + np.cos(ca) * arc, b0[1] + np.sin(ca) * arc, h * t - 0.06 * h * t ** 5])
        C[0, 2] = -0.01
        tube(acc, C, 0.0028 * (1 - 0.6 * t), 4, 1, wood_rand=rng.uniform())
        # culm leaves (a couple of sheathing blades low on the culm)
        k = 2
        bp = C[2:4]
        blades(acc, rng, bp, np.full(k, ca) + rng.normal(0, 0.8, k), rng.uniform(0.3, 0.6, k), rng.uniform(0.3, 0.5, k),
               np.full(k, 0.004), rng.uniform(0.8, 1.4, k), nseg=5, mat=0, fold=0.5,
               leaf_rand=rng.uniform(0.0, 0.5, k), depth=np.zeros(k))
        # panicle: branches from the top 30 % of the culm, spikelets hang along them
        nb = rng.integers(9, 15)
        head_br = rng.uniform()
        for j in range(nb):
            tt = 1.0 - 0.32 * (j / nb) * rng.uniform(0.85, 1.0)
            P0 = np.array([np.interp(tt, t, C[:, q]) for q in range(3)])
            ba = ca + rng.normal(0, 1.4)
            bl = rng.uniform(0.05, 0.12) * (1.3 - 0.6 * (1 - tt) / 0.32)
            B = np.array([np.cos(ba) * 0.6, np.sin(ba) * 0.6, -0.55]) + rng.normal(0, 0.15, 3)
            bpts = np.array([P0, P0 + normalize(B + [0, 0, 0.6]) * bl * 0.5, P0 + normalize(B) * bl])
            tube(acc, bpts, np.array([0.0012, 0.001, 0.0007]), 3, 1, wood_rand=rng.uniform())
            ns = rng.integers(4, 8)
            st = rng.uniform(0.25, 1.0, ns)
            SP = np.array([np.interp(x, [0, 0.5, 1], bpts[:, q]) for x in st for q in range(3)]).reshape(-1, 3)
            d = normalize(np.array([0, 0, -1.0]) + rng.normal(0, 0.35, (ns, 3)) + normalize(B) * 0.3)
            nr = rng.normal(0, 1, (ns, 3))
            place_leaves(acc, leaf_template4f(0.4, 0.36, 0.75, 0.24, 0.12, 0.0), SP, d, nr,
                         rng.uniform(0.02, 0.032, ns), width_scale=rng.uniform(0.8, 1.1, ns), mat=2,
                         leaf_rand=rng.uniform(size=ns), branch_rand=np.full(ns, head_br), depth=np.zeros(ns))
    obj = acc.build(name, coll, [mats["grass"], mats["straw"], mats["seedhead"]])
    return obj, acc.tri_count()


# ---------------------------------------------------------------------------- railroad vine
def bilobed_leaf(n=14, notch=0.32, fold=0.22):
    """Goat's-foot leaf: round, notched at the tip, folded along the midrib."""
    ang = np.linspace(-np.pi / 2, 1.5 * np.pi, n, endpoint=False)
    r = 0.5 * (1 - notch * np.exp(-((ang - np.pi / 2) / 0.28) ** 2) - 0.1 * np.exp(-((ang + np.pi / 2) / 0.3) ** 2))
    x = r * np.cos(ang) * 1.05
    y = 0.5 + r * np.sin(ang)
    z = fold * np.abs(x) - 0.08 * (y - 0.5) ** 2
    V = np.vstack([[0, 0.48, 0], np.stack([x, y, z], -1)])
    UV = np.vstack([[0, 0.48], np.stack([x / 0.5, y], -1)])
    T = np.array([(0, 1 + k, 1 + (k + 1) % n) for k in range(n)])
    return V, T, UV


def funnel(acc, rng, base, axis, length=0.05, mouth=0.034, mat=2, br=0.5):
    """Morning-glory funnel flower, 5 shallow lobes. ~30 tris."""
    axis = normalize(axis[None])[0]
    a, b = perp_basis(axis[None]); a, b = a[0], b[0]
    seg = 10
    ang = 2 * np.pi * np.arange(seg) / seg
    rings = []
    for tt, rad in ((0.0, 0.004), (0.55, 0.009), (1.0, mouth)):
        lip = 1.0 if tt == 1.0 else 0.0
        rr = rad * (1 + 0.12 * np.cos(5 * ang) * lip)
        z = tt * length - 0.006 * (1 - np.cos(5 * ang)) * lip
        rings.append(base + axis * z[..., None] * np.ones((seg, 1)) + (np.cos(ang)[:, None] * a + np.sin(ang)[:, None] * b) * rr[:, None])
    V = np.vstack(rings)
    F = []
    for k in range(2):
        for j in range(seg):
            jn = (j + 1) % seg
            F += [(k * seg + j, k * seg + jn, (k + 1) * seg + jn), (k * seg + j, (k + 1) * seg + jn, (k + 1) * seg + j)]
    v = np.repeat([0.0, 0.55, 1.0], seg)
    acc.add(V, np.array(F), mat, leafuv=np.column_stack([np.zeros(len(V)), v, np.zeros(len(V))]),
            leaf_rand=np.full(len(V), rng.uniform()), branch_rand=np.full(len(V), br), depth=1 - v)
    return len(F)


def build_beachvine(name, coll, mats, seed=601, radius=1.35):
    rng = np.random.default_rng(seed)
    acc = MeshAcc()
    leafP, leafD, leafN, leafL = [], [], [], []
    flowers = []

    def runner(p, heading, length, r0, depth):
        pts = [p.copy()]
        step = 0.06
        h = heading
        for i in range(int(length / step)):
            h += rng.normal(0, 0.12)
            q = pts[-1] + np.array([math.cos(h), math.sin(h), 0]) * step
            q[2] = 0.006 + 0.008 * max(0, vnoise(q[None] * 3, seed)[0])
            pts.append(q)
            if i > 0:     # node: leaf on a petiole, alternating sides
                side = 1 if i % 2 else -1
                pa = h + side * rng.uniform(0.5, 1.2)
                pl = rng.uniform(0.04, 0.10)
                pe = q + np.array([math.cos(pa) * 0.5, math.sin(pa) * 0.5, rng.uniform(0.5, 1.1)]) * pl
                cones(acc, q[None], pe[None], [0.0018], 1, wood_rand=[rng.uniform()])
                d = normalize(np.array([math.cos(pa), math.sin(pa), rng.uniform(-0.2, 0.4)]))
                leafP.append(pe); leafD.append(d)
                leafN.append(normalize(np.array([0, 0, 1.0]) + rng.normal(0, 0.35, 3)))
                leafL.append(rng.uniform(0.06, 0.11))
                if rng.uniform() < 0.05 and len(flowers) < 14:
                    flowers.append((q + np.array([0, 0, 0.01]), h + side * rng.uniform(1.4, 2.2)))
            if depth < 2 and rng.uniform() < 0.11:
                runner(q, h + rng.choice([-1, 1]) * rng.uniform(0.4, 0.9), length * rng.uniform(0.3, 0.6), r0 * 0.8, depth + 1)
        P = np.array(pts)
        tube(acc, P, np.full(len(P), r0), 4, 1, wood_rand=rng.uniform())

    for k in range(8):
        hd = 2 * np.pi * k / 8 + rng.uniform(-0.3, 0.3)
        runner(np.array([0, 0, 0.01]), hd, radius * rng.uniform(0.7, 1.05), 0.0045, 0)
    LP, LD, LN, LL = map(np.array, (leafP, leafD, leafN, leafL))
    nl = len(LP)
    place_leaves(acc, bilobed_leaf(), LP, LD, LN, LL, width_scale=rng.uniform(0.9, 1.15, nl), mat=0,
                 leaf_rand=rng.uniform(size=nl), branch_rand=0.5 + 0.5 * vnoise(LP * 1.5, seed), depth=np.zeros(nl))
    for p, h in flowers:
        ax = normalize(np.array([math.cos(h) * 0.5, math.sin(h) * 0.5, 1.0]))
        stem_end = p + ax * 0.03
        cones(acc, p[None], stem_end[None], [0.0015], 1, wood_rand=[0.5])
        funnel(acc, rng, stem_end, ax, mat=2)
    obj = acc.build(name, coll, [mats["leaf_vine"], mats["stem_green"], mats["flower_vine"]])
    return obj, acc.tri_count()


# ---------------------------------------------------------------------------- wrack
def build_wrack(name, coll, mats, seed, length, width):
    rng = np.random.default_rng(seed)
    acc = MeshAcc()
    # low lumpy mat along a sinuous strand line (long axis X). Its height goes
    # below z = 0 outside the ragged outline, so the sand clips it to an organic edge.
    res = 0.03
    nx, ny = int(length / res), int(width * 2.0 / res)
    xs = np.linspace(-length / 2 - 0.1, length / 2 + 0.1, nx)
    ys = np.linspace(-width, width, ny)
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    P2 = np.column_stack([X.ravel(), Y.ravel(), np.zeros(X.size)])
    cy = 0.12 * width * np.sin(X / length * 5.0 + rng.uniform(0, 6))
    half = width / 2 * (0.6 + 0.5 * fbm(np.column_stack([X.ravel() * 1.3, np.zeros(X.size), np.zeros(X.size)]), 2, seed=seed).reshape(X.shape))
    half *= np.clip((length / 2 - np.abs(X)) / (0.22 * length), 0, 1) ** 0.6
    rag = 0.3 * width * fbm(P2 * 5.0, 3, seed=seed + 2).reshape(X.shape)
    f = half + rag - np.abs(Y - cy)
    lump = 0.55 + 0.45 * fbm(P2 * 11, 3, seed=seed + 4).reshape(X.shape)
    holes = np.clip(fbm(P2 * 7.0, 2, seed=seed + 3).reshape(X.shape) - 0.3, 0, None)
    Z = 0.038 * np.clip(f / 0.14, 0, 1) ** 0.7 * lump - 0.012 - 0.08 * holes
    Z = np.where(f < 0, -0.012 + f * 0.2, Z)
    V = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    idx = np.arange(X.size).reshape(X.shape)
    above = Z > -0.002
    cell = above[:-1, :-1] | above[1:, :-1] | above[1:, 1:] | above[:-1, 1:]
    i, j = np.nonzero(cell)
    F = np.stack([idx[i, j], idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1]], -1)
    used = np.unique(F)
    remap = -np.ones(len(V), np.int64); remap[used] = np.arange(len(used))
    Vu = V[used]
    lrm = np.clip(0.3 + 0.4 * fbm(Vu * 6, 2, seed=seed + 6), 0, 1)
    acc.add(Vu, remap[F], 0, leaf_rand=lrm, branch_rand=np.full(len(Vu), 0.4), depth=np.full(len(Vu), 0.45),
            leafuv=np.zeros((len(Vu), 3)) + [0.8, 0.5, 0])
    m = Z > 0.0
    # loose strands (sargassum sprigs + seagrass blades) lying on and around the mat
    pts = np.column_stack([X[m], Y[m], Z[m]])
    ns = int(len(pts) * 0.75)
    pick = pts[rng.integers(len(pts), size=ns)]
    sel = pick[:, :2] + rng.normal(0, 0.025, (ns, 2))
    zb = pick[:, 2] * rng.uniform(0.6, 1.1, ns) + 0.002
    base = np.column_stack([sel, zb])
    az = rng.uniform(0, 2 * np.pi, ns)
    seagrass = rng.uniform(size=ns) < 0.3
    length_s = np.where(seagrass, rng.uniform(0.08, 0.22, ns), rng.uniform(0.04, 0.10, ns))
    width_s = np.where(seagrass, rng.uniform(0.006, 0.010, ns), rng.uniform(0.003, 0.005, ns))
    lr = np.where(seagrass, rng.uniform(0.45, 1.0, ns), rng.uniform(0.0, 0.55, ns))
    # lying flat: ~horizontal start, curling slightly down into the pile
    blades(acc, rng, base, az, rng.uniform(1.5, 1.62, ns), length_s, width_s, rng.uniform(0.05, 0.35, ns), nseg=3,
           mat=0, fold=np.float64(0.0), twist=rng.normal(0, 0.2, ns), leaf_rand=lr, branch_rand=rng.uniform(size=ns),
           depth=rng.uniform(0, 0.5, ns))
    # sargassum sprigs: little rosettes of serrated leaflets around a stem point
    nc = int(ns * 0.35)
    cpt = base[rng.integers(ns, size=nc)] + np.column_stack([rng.normal(0, 0.03, (nc, 2)), np.full(nc, 0.004)])
    k = 6
    cb = np.repeat(cpt, k, axis=0)
    caz = rng.uniform(0, 2 * np.pi, nc * k)
    blades(acc, rng, cb, caz, rng.uniform(1.25, 1.6, nc * k), rng.uniform(0.02, 0.05, nc * k),
           rng.uniform(0.003, 0.0045, nc * k), rng.uniform(0.1, 0.5, nc * k), nseg=2, mat=0, fold=np.float64(0.2),
           leaf_rand=np.repeat(rng.uniform(0.1, 0.6, nc), k), branch_rand=np.repeat(rng.uniform(size=nc), k),
           depth=np.full(nc * k, 0.2))
    # sargassum float bladders: tiny berries
    nb = int(ns * 0.5)
    bv, bf = icosphere(0)
    bp = base[rng.integers(ns, size=nb)] + np.column_stack([rng.normal(0, 0.03, (nb, 2)), np.full(nb, 0.004)])
    r = rng.uniform(0.002, 0.0035, nb)
    V = (bv[None] * r[:, None, None] + bp[:, None, :]).reshape(-1, 3)
    F = (bf[None] + (np.arange(nb) * len(bv))[:, None, None]).reshape(-1, 3)
    acc.add(V, F, 0, leaf_rand=np.repeat(rng.uniform(0.3, 0.6, nb), len(bv)), branch_rand=np.full(len(V), 0.5),
            depth=np.full(len(V), 0.2), leafuv=np.zeros((len(V), 3)) + [0.8, 0.5, 0])
    obj = acc.build(name, coll, [mats["wrack"]])
    return obj, acc.tri_count()


# ---------------------------------------------------------------------------- driftwood
def _wood_piece(acc, rng, pts, radii, sides, seed, crack=0.18, mat=0):
    tmp = MeshAcc()
    tube(tmp, pts, radii, sides, mat, cap=True)
    V = tmp.verts[0]
    n = len(pts)
    ring = np.minimum(np.arange(len(V)) // sides, n - 1)
    C = pts[ring]
    rad = V - C
    rl = np.linalg.norm(rad, axis=1, keepdims=True)
    u = rad / np.maximum(rl, 1e-9)
    # twisted grain grooves + knots
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])[ring]
    ang = np.arctan2(u[:, 1], u[:, 0]) + np.arctan2(u[:, 2], 1)
    groove = np.abs(np.sin(ang * 12 + along * 2.2 + 3 * vnoise(V * 4, seed)))
    shape = 0.14 * vnoise(np.column_stack([u[:, 0] * 1.6, u[:, 1] * 1.6, u[:, 2] * 1.6 + along * 0.7]), seed + 7)
    disp = 1 - crack * (1 - groove) ** 8 + 0.07 * fbm(V * 7, 3, seed=seed + 1) + shape
    V = C + rad * disp[:, None]
    # jagged broken ends: push first/last ring verts along the axis
    T0 = normalize(pts[1] - pts[0]); T1 = normalize(pts[-1] - pts[-2])
    r_end = radii.max()
    first = ring == 0
    last = ring == n - 1
    V[first] -= T0 * (rng.uniform(0, 1.0, first.sum()) ** 2 * r_end * 0.6)[:, None]
    V[last] += T1 * (rng.uniform(0, 1.0, last.sum()) ** 2 * r_end * 0.9)[:, None]
    # close the start end too (no hollow pipe ends)
    V = np.vstack([V, pts[0] - T0 * radii[0] * 0.25])
    c0 = len(V) - 1
    j = np.arange(sides)
    cap0 = np.stack([np.full(sides, c0), (j + 1) % sides, j], -1)
    off = acc.add(V, tmp.faces[0], mat, wood_rand=np.full(len(V), rng.uniform()))
    for f in tmp.faces[1:] + [cap0]:
        acc.faces.append(f + off); acc.mats.append(np.full(len(f), mat, np.int32))
    return sum(len(f) * (f.shape[1] - 2) for f in tmp.faces) + sides


def build_driftwood(name, coll, mats, seed, kind):
    rng = np.random.default_rng(seed)
    acc = MeshAcc()
    if kind == "log":
        L, R = 2.3, 0.14
        n = 48
        t = np.linspace(0, 1, n)
        P = np.column_stack([(t - 0.5) * L, 0.12 * np.sin(t * 3 + 1) * L * 0.1, np.zeros(n)])
        rad = R * (1.15 - 0.45 * t) * (1 + 0.5 * np.exp(-t * 10))      # root flare at one end
        P[:, 2] = rad * 0.85
        _wood_piece(acc, rng, P, rad, 18, seed, crack=0.32)
        for k in range(4):   # broken branch stubs
            tt = rng.uniform(0.25, 0.9)
            c = np.array([np.interp(tt, t, P[:, q]) for q in range(3)])
            rc = np.interp(tt, t, rad)
            a = rng.uniform(0.3, 2.8) * rng.choice([-1, 1])
            d = normalize(np.array([0.4, math.cos(a), abs(math.sin(a))]))
            ln = rng.uniform(0.12, 0.4)
            sp = np.array([c, c + d * ln * 0.5 + rng.normal(0, 0.02, 3), c + d * ln])
            _wood_piece(acc, rng, sp, np.array([rc * 0.38, rc * 0.3, rc * 0.22]), 8, seed + k + 5, crack=0.2)
    else:   # forked branch lying on the sand
        def limb(p0, d, ln, r0, depth):
            n = max(4, int(ln / 0.08))
            pts = [p0]
            dd = d.copy()
            for i in range(n):
                dd = normalize(dd + rng.normal(0, 0.12, 3) * [1, 1, 0.2])
                pts.append(pts[-1] + dd * ln / n)
            P = np.array(pts)
            r = r0 * np.linspace(1, 0.55, len(P))
            P[:, 2] = r * 0.9 + 0.08 * np.clip(np.linspace(0, 1, len(P)) * (depth == 0), 0, 1) * 0
            _wood_piece(acc, rng, P, r, 10 if r0 > 0.03 else 7, int(rng.integers(999)), crack=0.12)
            if depth < 2:
                for k in range(rng.integers(1, 3)):
                    j = int(len(P) * rng.uniform(0.35, 0.8))
                    a = rng.choice([-1, 1]) * rng.uniform(0.4, 0.9)
                    d2 = rotate_about(dd[None], UP[None], [a])[0]
                    limb(P[j], d2, ln * rng.uniform(0.35, 0.55), r[j] * 0.7, depth + 1)
        limb(np.array([-0.8, 0, 0]), np.array([1.0, 0, 0]), 1.7, 0.045, 0)
    for o_v in acc.verts:   # sink slightly into the sand
        o_v[:, 2] -= 0.015
    obj = acc.build(name, coll, [mats["driftwood"]])
    return obj, acc.tri_count()


# ---------------------------------------------------------------------------- coral rock rubble
def build_rocks(name, coll, mats, seed, sizes, spread):
    rng = np.random.default_rng(seed)
    acc = MeshAcc()
    placed = []
    for s in sorted(sizes, reverse=True):
        for _ in range(60):
            c = rng.normal(0, spread * 0.5, 2)
            if all(np.linalg.norm(c - q) > (s + r) * 0.42 for q, r in placed):
                break
        placed.append((c, s))
        V0, F0 = icosphere(3 if s > 0.22 else 2)
        sd = int(rng.integers(9999))
        P = V0 * 1.0
        r = 1 + 0.32 * fbm(P * 1.1, 3, seed=sd) + 0.10 * fbm(P * 3.5, 2, seed=sd + 1)
        pits = np.clip(vnoise(P * 6.5, sd + 2) - 0.25, 0, None) * 0.45 + np.clip(vnoise(P * 14, sd + 3) - 0.35, 0, None) * 0.25
        P = P * (r - pits)[:, None]
        P[:, 2] *= rng.uniform(0.5, 0.8)
        rot = rng.uniform(0, 2 * np.pi)
        cr, sr = math.cos(rot), math.sin(rot)
        P = P @ np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]]).T
        P = P * (s / 2) / np.abs(P[:, :2]).max()
        P[:, 2] -= P[:, 2].min() + (P[:, 2].max() - P[:, 2].min()) * rng.uniform(0.15, 0.3)
        P[:, :2] += c
        acc.add(P, F0, 0)
    mat = common.get_material("Coral_Rock", color=(0.60, 0.56, 0.48), roughness=0.92)
    obj = acc.build(name, coll, [mat])
    return obj, acc.tri_count()


# ---------------------------------------------------------------------------- registry
def registry(M):
    R = []
    for n, cfg in SEAOATS.items():
        R.append((n, lambda c, n=n, cfg=cfg: build_seaoats(n, c, M, cfg)))
    for n, cfg in TUFTS.items():
        R.append((n, lambda c, n=n, cfg=cfg: build_tuft(n, c, M, cfg)))
    R.append(("BeachVine_A", lambda c: build_beachvine("BeachVine_A", c, M)))
    R.append(("Wrack_A", lambda c: build_wrack("Wrack_A", c, M, 701, 2.6, 0.45)))
    R.append(("Wrack_B", lambda c: build_wrack("Wrack_B", c, M, 702, 1.6, 0.32)))
    R.append(("Driftwood_A", lambda c: build_driftwood("Driftwood_A", c, M, 801, "log")))
    R.append(("Driftwood_B", lambda c: build_driftwood("Driftwood_B", c, M, 802, "branch")))
    R.append(("RockScatter_A", lambda c: build_rocks("RockScatter_A", c, M, 901, [0.42, 0.28, 0.22, 0.16, 0.12, 0.1], 0.9)))
    R.append(("RockScatter_B", lambda c: build_rocks("RockScatter_B", c, M, 902, [0.3, 0.24, 0.2, 0.18, 0.15, 0.13, 0.12, 0.1, 0.1], 1.1)))
    R.append(("RockScatter_C", lambda c: build_rocks("RockScatter_C", c, M, 903, [0.5, 0.2, 0.14, 0.11], 0.8)))
    return R
