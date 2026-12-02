"""Land cover for the keys' interior: hardwood-hammock trees, dense scrub
thickets, sprawling ground-cover mats and large grass clumps. All built for
mass instancing: origin at base centre, z = 0 ground, scale applied."""
import math

import numpy as np

from veg_core import (UP, MeshAcc, Tree, cones, disc_leaf_template, fbm, leaf_template2f, leaf_template4f,
                      normalize, place_leaves, space_colonize, tube_tree, vnoise)
from veg_mangrove import (MANGROVE_LEAF4F, Envelope, _stem, canopy_core, flatten_dirs, orient_normals, rosettes,
                          spray_sites, young_flags)
import veg_ground as VG

# ---------------------------------------------------------------------------- parameters
# H/W: height / crown width (m); bc/be: canopy bottom at centre / rim; stems: multi-stem count;
# base_r: stem base spread; stem_top: height where stems hand over to space colonisation;
# D: growth step; leaf: template kind; leaf_len: (min, max) m; budget: triangle budget.
TREES = {
    # gumbo-limbo: tall, few thick sinuous coppery trunks, broad spreading irregular crown, small leaflets
    "HammockTree_A": dict(seed=701, H=6.8, W=6.6, lobes=6, bc=3.0, be=2.2, stems=3, base_r=(0.05, 0.35), lean=0.55,
                          stem_top=(2.4, 3.2), D=0.24, n_attr=3600, max_r=0.17, tip_r=0.006, sides=(3, 6), ln=1.1,
                          leaf="elliptic", leaf_len=(0.08, 0.11), pairs=(3, 5), spacing=0.045, core=0.74,
                          core_sub=4, budget=110_000, bark="bark_gumbo", leafmat="leaf_gumbo"),
    # buttonwood tree form: many leaning grey stems, dense rounded crown, small narrow leaves
    "HammockTree_B": dict(seed=702, H=5.0, W=5.2, lobes=5, bc=2.2, be=1.5, stems=6, base_r=(0.1, 0.55), lean=1.0,
                          stem_top=(1.4, 2.2), D=0.19, n_attr=3600, max_r=0.10, tip_r=0.004, sides=(3, 7), ln=0.8,
                          leaf="narrow", leaf_len=(0.07, 0.10), pairs=(3, 5), spacing=0.022, core=0.76,
                          core_sub=4, budget=100_000, bark="bark_buttonwood", leafmat="leaf_btw_tree"),
    # sea-grape tree form: low broad multi-stem crown of large round leaves
    "HammockTree_C": dict(seed=703, H=4.4, W=6.0, lobes=6, bc=1.9, be=1.2, stems=5, base_r=(0.1, 0.5), lean=1.2,
                          stem_top=(1.0, 1.7), D=0.22, n_attr=2600, max_r=0.12, tip_r=0.006, sides=(2, 4), ln=0.9,
                          leaf="disc", leaf_len=(0.15, 0.21), pairs=(2, 3), spacing=0.05, core=0.74,
                          core_sub=4, budget=90_000, bark="bark_seagrape", leafmat="leaf_seagrape"),
}
SCRUB = {
    # bay cedar: grey-green, small narrow crowded leaves, mounded
    "Scrub_A": dict(seed=711, H=1.25, W=3.0, lobes=5, bc=0.22, be=0.06, stems=9, base_r=(0.05, 0.6), lean=1.4,
                    stem_top=(0.2, 0.35), D=0.10, n_attr=900, max_r=0.03, tip_r=0.0025, sides=(2, 4), ln=0.45,
                    leaf="narrow", leaf_len=(0.06, 0.09), pairs=(3, 5), spacing=0.015, core=0.64, core_sub=3,
                    budget=24_000, bark="stem_green", leafmat="leaf_baycedar"),
    # saltbush: taller, upright, bright green
    "Scrub_B": dict(seed=712, H=1.6, W=2.4, lobes=4, bc=0.3, be=0.08, stems=8, base_r=(0.05, 0.4), lean=0.7,
                    stem_top=(0.25, 0.45), D=0.10, n_attr=900, max_r=0.03, tip_r=0.0025, sides=(2, 4), ln=0.5,
                    leaf="elliptic", leaf_len=(0.05, 0.08), pairs=(3, 5), spacing=0.016, core=0.64, core_sub=3,
                    budget=24_000, bark="stem_green", leafmat="leaf_saltbush"),
    # young sea grape thicket: low, broad, big round leaves
    "Scrub_C": dict(seed=713, H=0.9, W=3.6, lobes=6, bc=0.18, be=0.05, stems=7, base_r=(0.1, 0.9), lean=1.6,
                    stem_top=(0.12, 0.25), D=0.10, n_attr=1100, max_r=0.03, tip_r=0.003, sides=(1, 3), ln=0.5,
                    leaf="disc", leaf_len=(0.12, 0.17), pairs=(1, 2), spacing=0.04, core=0.64, core_sub=3,
                    budget=24_000, bark="bark_seagrape", leafmat="leaf_seagrape"),
}
GROUNDMATS = {
    # R: mean radius; hmax: mat height; hole: hole strength; kind: leaf layer
    "GroundCover_A": dict(seed=721, R=2.0, hmax=0.10, hole=0.55, kind="purslane", budget=9800),
    "GroundCover_B": dict(seed=722, R=2.4, hmax=0.13, hole=0.45, kind="vine", budget=9800),
    "GroundCover_C": dict(seed=723, R=1.8, hmax=0.07, hole=0.60, kind="grass", budget=9800),
}
CORE_SHRINK = 0.86    # land-plant cores sit 14 % inside the configured level ...
INNER_FRAC = 0.25     # ... with this share of rosette sites filling the layer between core and outer shell
MAT_RAGGED = 0.20     # high-frequency outline noise on ground mats (ragged edges)
MAT_EDGE_LEAVES = -0.10   # leaf layer may spill this far (field units) past the mat edge onto the sand
GRASSCLUMPS = {
    "GrassClump_A": dict(seed=731, n=225, h=(0.36, 0.62), lr=(0.0, 0.72), droop=1.05, width=0.008, stalks=8,
                         radius=0.14, nseg=4),
    "GrassClump_B": dict(seed=732, n=200, h=(0.42, 0.70), lr=(0.35, 1.0), droop=0.85, width=0.007, stalks=10,
                         radius=0.12, nseg=4),
}


# ---------------------------------------------------------------------------- trees and scrub
def _templates(kind):
    if kind == "disc":
        t = [disc_leaf_template(n=7, notch=0.10, cup=0.12, wave=0.03, seed=s) for s in range(3)]
        return t, t
    w = 1.0 if kind == "elliptic" else 0.72
    t4 = []
    for (t1, w1, t2, w2, f, c, b) in MANGROVE_LEAF4F:
        t4.append(leaf_template4f(t1, w1 * w, t2, w2 * w, f, c, b))
    t2 = [leaf_template2f(w=0.25 * w, fold=f, curl=c, bend=b) for (_t1, _w1, _t2, _w2, f, c, b) in MANGROVE_LEAF4F]
    return t4, t2


def build_crown_plant(name, coll, mats, cfg, verbose=True):
    """Multi-stem tree or shrub: crooked stems, space-colonised branches, twig
    sprays, an opaque dark canopy core and a dense outer leaf layer."""
    rng = np.random.default_rng(cfg["seed"])
    H, W = cfg["H"], cfg["W"]
    env = Envelope(rng, H, W, cfg["lobes"], bottom_c=cfg["bc"], bottom_e=cfg["be"])
    attr = env.sample(rng, cfg["n_attr"])
    tree = Tree()
    for s in range(cfg["stems"]):
        a = 2 * np.pi * s / cfg["stems"] + rng.uniform(-0.5, 0.5)
        r = rng.uniform(*cfg["base_r"])
        base = np.array([r * math.cos(a), r * math.sin(a), -0.04])
        lean = np.array([math.cos(a), math.sin(a), 0.0]) * cfg["lean"] * rng.uniform(0.6, 1.2)
        _stem(tree, rng, base, rng.uniform(*cfg["stem_top"]), lean, D=cfg["D"] * 0.85)
    grow_z = cfg["stem_top"][0] * 0.8
    space_colonize(tree, attr, lambda p: p[2] > grow_z, D=cfg["D"], di=cfg["D"] * 6.0, dk=cfg["D"] * 1.3,
                   iters=220, tropism=(0, 0, 0.05), jitter=0.12, rng=rng)
    P = np.array(tree.pos)
    par = np.array(tree.parent)
    jit = np.column_stack([fbm(P * 1.7 / max(H / 5, 0.3), 2, seed=s) for s in (1, 2, 3)]) * cfg["D"] * 0.25
    jit[par < 0] = 0
    tree.pos = list(P + jit)
    tree.finalize(tip_r=cfg["tip_r"], exp=2.05, max_r=cfg["max_r"])
    acc = MeshAcc()
    wood = tube_tree(acc, tree, 0, rng=rng)
    term = [i for i in range(len(tree.P)) if not tree.children[i] and tree.par[i] >= 0]
    tipP = tree.P[term]
    tipD = normalize(tipP - tree.P[tree.par[term]])
    te, _ = env.e(tipP)
    TA, TB, TR, allP, allD = spray_sites(rng, tipP, tipD, tree.P[tree.par[term]], te, cfg["sides"], ln=cfg["ln"])
    wood += cones(acc, TA, TB, TR * min(1.0, H / 4.0) + 0.0008, 0, wood_rand=rng.uniform(size=len(TA)))
    # core
    core_lv = cfg["core"] * CORE_SHRINK
    CV, CF, cshade = canopy_core(env, level=core_lv, subdiv=cfg["core_sub"], seed=cfg["seed"], hang=0.0, rough=1.0)
    acc.add(CV, CF, 2, leaf_rand=cshade, depth=np.ones(len(CV)))
    core_tris = len(CF)
    # leaf layer
    t4, t2 = _templates(cfg["leaf"])
    per4 = np.mean([len(t[1]) for t in t4]); per2 = np.mean([len(t[1]) for t in t2])
    leaf_budget = cfg["budget"] - wood - core_tris - 200
    est = int(leaf_budget / (0.3 * per4 + 0.7 * per2))
    npair = np.mean(cfg["pairs"]) * 2
    n_surf = max(50, int((est * 1.25 - len(allP) * npair) / npair))
    n_in = int(n_surf * INNER_FRAC)       # inner leaf layer between the (shrunk) core and the outer shell
    SP = np.vstack([env.sample_surface(rng, n_surf - n_in, hang=0.0),
                    env.sample_surface(rng, max(n_in, 1), e_lo=core_lv + 0.02, hole_thr=0.6, hang=0.0)])
    e_s, k_s = env.e(SP)
    SD = normalize(env.normal(SP, k_s) * 0.7 + UP * 0.5 + rng.normal(0, 0.45, SP.shape))
    sites = np.vstack([allP, SP]); sdirs = np.vstack([allD, SD])
    LP, LD, LL, LR = rosettes(rng, sites, sdirs, n_pairs=cfg["pairs"], spacing=cfg["spacing"], length=cfg["leaf_len"])
    LD = flatten_dirs(LD, 0.6)
    e, k = env.e(LP)
    depth = np.clip((1.0 - e) * 2.4, 0, 1)
    outward = env.normal(LP, k)
    outward[:, 2] = np.maximum(outward[:, 2], -0.3)
    nrm = orient_normals(rng, LD, outward, depth, up_w=0.6, out_w=0.85, rnd=0.35)
    keep = (e > core_lv - 0.02) & (LP[:, 2] > 0.03)
    LP, LD, LL, LR, depth, nrm, e = LP[keep], LD[keep], LL[keep], LR[keep], depth[keep], nrm[keep], e[keep]
    n4 = min(int((e > 0.95).sum()), int(leaf_budget * 0.4 / per4)) if per4 != per2 else 0
    n2 = int((leaf_budget - n4 * per4) / per2)
    order = np.argsort(-e + rng.uniform(0, 0.08, len(LP)))
    sel = order[:n4 + n2]
    is4 = np.zeros(len(LP), bool); is4[sel[:n4]] = True
    insel = np.zeros(len(LP), bool); insel[sel] = True
    young = young_flags(rng, e, LP[:, 2] / H, np.sort(sel))
    lr = rng.uniform(size=len(LP))
    br = 0.5 + 0.5 * vnoise(sites[LR] * 1.3, seed=cfg["seed"])
    var = rng.integers(len(t4), size=len(LP))
    ws = rng.uniform(0.85, 1.15, len(LP))
    ltris = 0
    for group, tm_list in ((is4, t4), (~is4, t2)):
        for vi, tm in enumerate(tm_list):
            m = insel & group & (var == vi)
            ltris += place_leaves(acc, tm, LP[m] + LD[m] * 0.005, LD[m], nrm[m], LL[m], width_scale=ws[m], mat=1,
                                  leaf_rand=lr[m], branch_rand=br[m], depth=depth[m], young=young[m])
    obj = acc.build(name, coll, [mats[cfg["bark"]], mats[cfg["leafmat"]], mats["land_core"]])
    if verbose:
        print(f"[veg] {name}: nodes {len(tree.P)} tips {len(term)} wood {wood} core {core_tris} "
              f"leaves {insel.sum()} leaf tris {ltris} total {acc.tri_count()}")
    return obj, acc.tri_count()


# ---------------------------------------------------------------------------- ground-cover mats
def _mat_field(R, seed, hmax, hole):
    ph = (seed % 97) * 0.37

    def F(P2):
        r = np.linalg.norm(P2, axis=1)
        th = np.arctan2(P2[:, 1], P2[:, 0])
        lob = fbm(np.column_stack([np.cos(th) * 1.3 + ph, np.sin(th) * 1.3, np.full(len(th), ph)]), 3, seed=seed)
        reff = R * (1 + 0.38 * lob)
        f = 1 - r / reff + 0.22 * fbm(np.column_stack([P2 * 0.9, np.full(len(r), 1.0)]), 3, seed=seed + 1) \
            + MAT_RAGGED * fbm(np.column_stack([P2 * 2.6, np.full(len(r), 5.0)]), 2, seed=seed + 7)
        f = f - 0.35 * np.clip((fbm(np.column_stack([P2 * 4.0, np.full(len(r), 6.0)]), 2, seed=seed + 8) - 0.45) * 5, 0, 1)
        hn = fbm(np.column_stack([P2 * 1.5, np.full(len(r), 2.0)]), 2, seed=seed + 3)
        f = f - hole * np.clip((hn - 0.22) * 4.0, 0, 1)
        h = hmax * np.clip(f * 2.5, 0, 1) ** 0.7 * (0.6 + 0.4 * (0.5 + 0.5 * fbm(
            np.column_stack([P2 * 2.5, np.full(len(r), 3.0)]), 2, seed=seed + 4)))
        return f, h
    return F


def build_groundmat(name, coll, mats, cfg):
    """Flat sprawling mat with a lobed outline and holes: a low leafy surface
    (canopy material) carrying a leaf / blade layer that breaks its silhouette."""
    rng = np.random.default_rng(cfg["seed"])
    R, kind = cfg["R"], cfg["kind"]
    F = _mat_field(R, cfg["seed"], cfg["hmax"], cfg["hole"])
    cell = 0.2
    n = int(2.8 * R / cell) + 1
    xs = np.linspace(-1.4 * R, 1.4 * R, n)
    X, Y = np.meshgrid(xs, xs, indexing="ij")
    P2 = np.column_stack([X.ravel(), Y.ravel()])
    P2 = P2 + rng.uniform(-0.04, 0.04, P2.shape)
    f, h = F(P2)
    inside = (f > 0).reshape(n, n)
    i, j = np.meshgrid(np.arange(n - 1), np.arange(n - 1), indexing="ij")
    cnt = inside[:-1, :-1].astype(int) + inside[1:, :-1] + inside[1:, 1:] + inside[:-1, 1:]
    ok = cnt >= 2
    q = np.stack([i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1], -1)[ok]
    used = np.unique(q)
    remap = -np.ones(n * n, int); remap[used] = np.arange(len(used))
    PU, fu, hu = P2[used].copy(), f[used], h[used].copy()
    out = fu <= 0
    for _ in range(3):      # Newton steps onto the zero contour (smooth lobed outline)
        eps = 0.02
        fx = (F(PU[out] + [eps, 0])[0] - F(PU[out] - [eps, 0])[0]) / (2 * eps)
        fy = (F(PU[out] + [0, eps])[0] - F(PU[out] - [0, eps])[0]) / (2 * eps)
        g = np.column_stack([fx, fy])
        g2 = np.maximum(np.sum(g * g, 1), 1e-6)
        step = -(F(PU[out])[0] / g2)[:, None] * g
        ln = np.linalg.norm(step, axis=1, keepdims=True)
        PU[out] += step * np.minimum(1.0, cell * 0.7 / np.maximum(ln, 1e-9))
    hu[out] = 0.0
    V = np.column_stack([PU, hu + 0.004])
    acc = MeshAcc()
    crand = 0.5 + 0.5 * fbm(np.column_stack([V[:, :2] * 0.6, np.zeros(len(V))]), 2, seed=cfg["seed"] + 6)
    acc.add(V, remap[q], 0, crown_rand=crand, depth=np.clip(1 - V[:, 2] / cfg["hmax"], 0, 1) * 0.6)
    mat_tris = acc.tri_count()
    budget = cfg["budget"] - mat_tris

    def sites(m):
        S = rng.uniform(-1.4 * R, 1.4 * R, (m * 3, 2))
        fs, hs = F(S)
        k = fs > MAT_EDGE_LEAVES
        return S[k][:m], hs[k][:m]

    lr_mode = None
    if kind == "purslane":
        nl = int(budget / 2)
        S, hs = sites(nl // 3 + 1)
        base = np.column_stack([S, hs + rng.uniform(0.0, 0.03, len(S))])
        d = normalize(np.column_stack([rng.normal(0, 1, (len(S), 2)), rng.uniform(0.2, 1.0, len(S))]))
        LP, LD, LL, LR = rosettes(rng, base, d, n_pairs=(1, 2), spacing=0.012, length=(0.03, 0.05))
        LP, LD, LL, LR = LP[:nl], LD[:nl], LL[:nl], LR[:nl]
        nrm = normalize(UP + rng.normal(0, 0.45, LP.shape))
        tm = leaf_template2f(t=0.5, w=0.3, fold=0.25, curl=0.15)
        place_leaves(acc, tm, LP, LD, nrm, LL, width_scale=rng.uniform(0.8, 1.2, len(LP)), mat=1,
                     leaf_rand=rng.uniform(size=len(LP)), branch_rand=crand_at(LP, cfg["seed"]), depth=np.zeros(len(LP)))
        mlist = [mats["mat_purslane"], mats["leaf_purslane"]]
    elif kind == "vine":
        nflow = 10
        tm = VG.bilobed_leaf(n=6, notch=0.3, fold=0.22)
        nl = int((budget - nflow * 42) / len(tm[1]))
        S, hs = sites(nl)
        LP = np.column_stack([S, hs + rng.uniform(0.005, 0.05, len(S))])
        a = rng.uniform(0, 2 * np.pi, len(S))
        LD = normalize(np.column_stack([np.cos(a), np.sin(a), rng.uniform(-0.1, 0.5, len(S))]))
        nrm = normalize(UP + rng.normal(0, 0.35, LP.shape))
        place_leaves(acc, tm, LP, LD, nrm, rng.uniform(0.06, 0.10, len(LP)), width_scale=rng.uniform(0.9, 1.15, len(LP)),
                     mat=1, leaf_rand=rng.uniform(size=len(LP)), branch_rand=crand_at(LP, cfg["seed"]), depth=np.zeros(len(LP)))
        FS, fh = sites(nflow)
        for p2, hh in zip(FS, fh):
            base = np.array([p2[0], p2[1], hh + 0.03])
            ax = normalize(np.array([rng.normal(0, 0.4), rng.normal(0, 0.4), 1.0]))
            VG.funnel(acc, rng, base, ax, mat=2)
        mlist = [mats["mat_vine"], mats["leaf_vine"], mats["flower_vine"]]
    else:   # dune grass mat
        per = (3 - 1) * 4 + 2
        nb = int(budget / per)
        S, hs = sites(nb)
        base = np.column_stack([S, hs * 0.5 - 0.005])
        az = rng.uniform(0, 2 * np.pi, len(S))
        VG.blades(acc, rng, base, az, rng.uniform(0.3, 1.1, len(S)), rng.uniform(0.08, 0.24, len(S)),
                  rng.uniform(0.003, 0.005, len(S)), rng.uniform(0.3, 1.2, len(S)), nseg=3, mat=1,
                  leaf_rand=rng.uniform(0.0, 1.0, len(S)), depth=np.full(len(S), 0.3))
        mlist = [mats["mat_grass"], mats["grass"]]
    obj = acc.build(name, coll, mlist)
    return obj, acc.tri_count()


def crand_at(P, seed):
    return 0.5 + 0.5 * vnoise(P * 1.2, seed=seed)


# ---------------------------------------------------------------------------- registry
def registry(M):
    R = []
    for d in (TREES, SCRUB):
        for name, cfg in d.items():
            R.append((name, lambda c, n=name, cfg=cfg: build_crown_plant(n, c, M, cfg)))
    for name, cfg in GROUNDMATS.items():
        R.append((name, lambda c, n=name, cfg=cfg: build_groundmat(n, c, M, cfg)))
    for name, cfg in GRASSCLUMPS.items():
        R.append((name, lambda c, n=name, cfg=cfg: VG.build_tuft(n, c, M, cfg)))
    return R
