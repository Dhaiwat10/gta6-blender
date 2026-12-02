"""Coastal shrubs: sea grape, silver buttonwood, bougainvillea, deck weeds."""
import math

import numpy as np

from veg_core import (UP, MeshAcc, Tree, bezier, cones, disc_leaf_template, fbm, icosphere,
                      leaf_template4f, normalize, perp_basis, place_leaves, rotate_about,
                      space_colonize, tube, tube_tree, vnoise)
from veg_mangrove import Envelope, flatten_dirs, orient_normals, rosettes, spray_sites
import veg_ground as VG

SHRUB_TRI_BUDGET = 59_000

SEAGRAPE = {
    "SeaGrape_A": dict(seed=301, H=2.9, W=3.6, lobes=4, stems=5, n_attr=1300, sprawl=0.9),
    "SeaGrape_B": dict(seed=302, H=2.2, W=3.0, lobes=3, stems=4, n_attr=1000, sprawl=1.2),
}
BUTTONWOOD = {
    "Buttonwood_A": dict(seed=311, H=2.6, W=2.4, lobes=4, stems=3, n_attr=1300),
    "Buttonwood_B": dict(seed=312, H=1.7, W=1.9, lobes=3, stems=4, n_attr=1000),
}


# ---------------------------------------------------------------------------- helpers
def alt_leaves(rng, tips, dirs, n_range, spacing, length, alpha=(35, 75)):
    """Alternate (spiral 137.5 deg) leaves along the last part of each twig."""
    P, D, Ln, Ri = [], [], [], []
    a_all, b_all = perp_basis(dirs)
    for i, (t, d) in enumerate(zip(tips, dirs)):
        n = rng.integers(*n_range)
        phi = rng.uniform(0, 2 * np.pi)
        for k in range(n):
            age = k / max(1, n - 1)
            al = np.radians(rng.uniform(alpha[0], alpha[0] + 15) + age * (alpha[1] - alpha[0]))
            phi += np.radians(137.5) + rng.normal(0, 0.2)
            ld = np.cos(al) * d + np.sin(al) * (np.cos(phi) * a_all[i] + np.sin(phi) * b_all[i])
            P.append(t - d * (k * spacing)); D.append(ld)
            Ln.append(rng.uniform(*length) * (0.65 + 0.35 * min(1, age * 2 + 0.2)))
            Ri.append(i)
    return np.array(P), np.array(D), np.array(Ln), np.array(Ri)


def _bush_skeleton(rng, cfg, env, stem_top, sprawl=0.4, D=0.12, di=0.7, dk=0.16, min_z=0.15,
                   tip_r=0.004, max_r=0.06):
    attr = env.sample(rng, cfg["n_attr"], shell=0.3, inner_p=0.08)
    tree = Tree()
    for s in range(cfg["stems"]):
        a = 2 * np.pi * s / cfg["stems"] + rng.uniform(-0.5, 0.5)
        p = np.array([math.cos(a), math.sin(a), 0]) * rng.uniform(0.02, 0.18)
        p[2] = -0.05
        ids = [tree.add(p, -1)]
        d = normalize(np.array([math.cos(a) * sprawl, math.sin(a) * sprawl, 1.0]))
        top = stem_top * rng.uniform(0.6, 1.1)
        while tree.pos[ids[-1]][2] < top:
            d = normalize(d + rng.normal(0, 0.15, 3) + UP * 0.03)
            ids.append(tree.add(tree.pos[ids[-1]] + d * D, ids[-1]))
    space_colonize(tree, attr, lambda p: p[2] > min_z, D=D, di=di, dk=dk, iters=160, tropism=(0, 0, 0.03),
                   jitter=0.1, rng=rng)
    P = np.array(tree.pos)
    par = np.array(tree.parent)
    jit = np.column_stack([fbm(P * 3.0, 2, seed=s) for s in (1, 2, 3)]) * 0.025
    jit[par < 0] = 0
    tree.pos = list(P + jit)
    tree.finalize(tip_r=tip_r, exp=2.1, max_r=max_r)
    return tree


def _tips(tree):
    term = [i for i in range(len(tree.P)) if not tree.children[i] and tree.par[i] >= 0]
    tp = tree.P[term]
    return tp, normalize(tp - tree.P[tree.par[term]]), tree.P[tree.par[term]]


def _place_budget(acc, rng, tmpls, LP, LD, LL, nrm, budget_tris, mat, lr, br, depth, ws=(0.85, 1.15)):
    per = np.mean([len(t[1]) for t in tmpls])
    nmax = int(budget_tris / per)
    if len(LP) > nmax:
        sel = np.sort(rng.choice(len(LP), nmax, replace=False))
        LP, LD, LL, nrm, lr, br, depth = LP[sel], LD[sel], LL[sel], nrm[sel], lr[sel], br[sel], depth[sel]
    var = rng.integers(len(tmpls), size=len(LP))
    tris = 0
    for vi, tm in enumerate(tmpls):
        m = var == vi
        tris += place_leaves(acc, tm, LP[m], LD[m], nrm[m], LL[m], width_scale=rng.uniform(*ws, m.sum()), mat=mat,
                             leaf_rand=lr[m], branch_rand=br[m], depth=depth[m])
    return tris, len(LP)


# ---------------------------------------------------------------------------- sea grape
def build_seagrape(name, coll, mats, cfg):
    rng = np.random.default_rng(cfg["seed"])
    env = Envelope(rng, cfg["H"], cfg["W"], cfg["lobes"], bottom_c=0.5, bottom_e=0.25)
    tree = _bush_skeleton(rng, cfg, env, 0.7, sprawl=cfg["sprawl"], D=0.14, di=0.8, dk=0.2, min_z=0.2,
                          tip_r=0.006, max_r=0.07)
    acc = MeshAcc()
    wood = tube_tree(acc, tree, 0, rng=rng, sides_fn=lambda r: 7 if r > 0.035 else 5 if r > 0.015 else 4 if r > 0.008 else 3)
    tp, td, pp = _tips(tree)
    e, _ = env.e(tp)
    TA, TB, TR, SP, SD = spray_sites(rng, tp, td, pp, e, (1, 3))
    wood += cones(acc, TA, TB, TR * 1.6, 0, wood_rand=rng.uniform(size=len(TA)))
    LP, LD, LL, LR = alt_leaves(rng, SP, SD, (4, 8), 0.035, (0.10, 0.20), alpha=(25, 70))
    # stout petioles
    pet = LP + LD * 0.02
    wood += cones(acc, LP, pet, np.full(len(LP), 0.0028), 0, wood_rand=rng.uniform(size=len(LP)))
    ee, kk = env.e(LP)
    depth = np.clip((1 - ee) * 2.0, 0, 1)
    out = env.normal(LP, kk)
    out[:, 2] = np.maximum(out[:, 2], -0.1)
    # sea grape leaves stand fairly upright: normal mostly horizontal-outward
    nrm = orient_normals(rng, LD, out, depth, up_w=0.45, out_w=0.9, rnd=0.45)
    lr = rng.uniform(size=len(LP))
    br = (0.5 + 0.5 * vnoise(SP[LR] * 1.2, cfg["seed"]))
    tmpls = [disc_leaf_template(12, notch=0.14, cup=c, wave=w, seed=k, aspect=a)
             for k, (c, w, a) in enumerate([(0.10, 0.03, 1.0), (0.16, 0.02, 0.95), (0.05, 0.05, 1.05), (0.12, 0.04, 1.0)])]
    ltris, nl = _place_budget(acc, rng, tmpls, pet, LD, LL, nrm, SHRUB_TRI_BUDGET - acc.tri_count(), 1, lr, br, depth)
    obj = acc.build(name, coll, [mats["bark_seagrape"], mats["leaf_seagrape"]])
    print(f"[veg] {name}: wood {wood} leaves {nl}")
    return obj, acc.tri_count()


# ---------------------------------------------------------------------------- buttonwood
def build_buttonwood(name, coll, mats, cfg):
    rng = np.random.default_rng(cfg["seed"])
    env = Envelope(rng, cfg["H"], cfg["W"], cfg["lobes"], bottom_c=0.45, bottom_e=0.3)
    tree = _bush_skeleton(rng, cfg, env, 0.9, sprawl=0.25, D=0.11, di=0.6, dk=0.14, min_z=0.25,
                          tip_r=0.003, max_r=0.05)
    acc = MeshAcc()
    wood = tube_tree(acc, tree, 0, rng=rng)
    tp, td, pp = _tips(tree)
    e, _ = env.e(tp)
    TA, TB, TR, SP, SD = spray_sites(rng, tp, td, pp, e, (2, 5), ln=0.5)
    wood += cones(acc, TA, TB, TR * 0.8, 0, wood_rand=rng.uniform(size=len(TA)))
    LP, LD, LL, LR = alt_leaves(rng, SP, SD, (7, 14), 0.014, (0.05, 0.09), alpha=(30, 65))
    ee, kk = env.e(LP)
    depth = np.clip((1 - ee) * 2.0, 0, 1)
    out = env.normal(LP, kk)
    out[:, 2] = np.maximum(out[:, 2], -0.1)
    nrm = orient_normals(rng, LD, out, depth, up_w=0.7, out_w=0.7, rnd=0.5)
    # seed cones (the "buttons"): small clusters at some twig ends
    sv, sf = icosphere(0)
    ci = rng.choice(len(SP), size=min(len(SP), 50), replace=False)
    cp = []
    for i in ci:
        for k in range(rng.integers(3, 7)):
            cp.append(SP[i] + SD[i] * 0.01 + rng.normal(0, 0.012, 3))
    cp = np.array(cp)
    r = rng.uniform(0.004, 0.0065, len(cp))
    V = (sv[None] * r[:, None, None] + cp[:, None, :]).reshape(-1, 3)
    F = (sf[None] + (np.arange(len(cp)) * len(sv))[:, None, None]).reshape(-1, 3)
    acc.add(V, F, 2, leaf_rand=np.repeat(rng.uniform(size=len(cp)), len(sv)))
    lr = rng.uniform(size=len(LP))
    br = 0.5 + 0.5 * vnoise(SP[LR] * 2.0, cfg["seed"])
    tmpls = [leaf_template4f(0.32, 0.15, 0.70, 0.12, f, c, b) for f, c, b in ((0.15, 0.08, 0), (0.2, 0.0, 0.05), (0.1, 0.15, -0.05))]
    ltris, nl = _place_budget(acc, rng, tmpls, LP + LD * 0.004, LD, LL, nrm, SHRUB_TRI_BUDGET - acc.tri_count(), 1,
                              lr, br, depth, ws=(0.8, 1.2))
    obj = acc.build(name, coll, [mats["bark_buttonwood"], mats["leaf_buttonwood"], mats["seed"]])
    print(f"[veg] {name}: wood {wood} leaves {nl}")
    return obj, acc.tri_count()


# ---------------------------------------------------------------------------- bougainvillea
def build_bougainvillea(name, coll, mats, seed=321, H=2.0, R=1.4, n_canes=24):
    rng = np.random.default_rng(seed)
    acc = MeshAcc()
    wood = 0
    shoots = []   # (pos, dir, outer factor)
    for c in range(n_canes):
        a = 2 * np.pi * c / n_canes + rng.uniform(-0.3, 0.3)
        o = np.array([math.cos(a), math.sin(a), 0])
        top = H * rng.uniform(0.7, 1.0)
        reach = R * rng.uniform(0.5, 1.05)
        end_z = top * rng.uniform(0.35, 0.75)
        P0 = o * rng.uniform(0.02, 0.2) + [0, 0, -0.03]
        P1 = P0 + UP * top * rng.uniform(0.5, 0.85) + o * reach * rng.uniform(0.15, 0.4)
        P2 = o * reach * 0.85 + UP * (top * 1.05)
        P3 = o * reach + UP * end_z
        C = bezier(P0, P1, P2, P3, 22)
        C += np.column_stack([fbm(C * 2 + c, 2, seed=s) for s in (1, 2, 3)]) * 0.04
        r = 0.012 * (1 - 0.7 * np.linspace(0, 1, len(C)))
        wood += tube(acc, C, r, 5, 0, wood_rand=rng.uniform())
        # lateral shoots along the outer 70 %
        for j in range(5, len(C) - 1):
            if rng.uniform() < 0.92:
                d0 = normalize(C[j + 1] - C[j])
                ax, _ = perp_basis(d0[None])
                ax = rotate_about(ax, d0[None], [rng.uniform(0, 6.28)])[0]
                d = normalize(rotate_about(d0[None], ax[None], [rng.uniform(0.5, 1.1)])[0] + UP * 0.2)
                ln = rng.uniform(0.10, 0.30)
                q = C[j] + d * ln
                wood += cones(acc, C[j][None], q[None], [0.003], 0, wood_rand=[rng.uniform()])
                shoots.append((q, d, j / len(C)))
    SP = np.array([s[0] for s in shoots]); SD = np.array([s[1] for s in shoots]); SO = np.array([s[2] for s in shoots])
    # leaves along shoots
    LP, LD, LL, LR = alt_leaves(rng, SP, SD, (4, 8), 0.03, (0.05, 0.09), alpha=(30, 70))
    out = normalize(LP - np.array([0, 0, H * 0.4]))
    nrm = orient_normals(rng, LD, out, np.zeros(len(LP)), up_w=0.8, out_w=0.6, rnd=0.45)
    lt = [leaf_template4f(0.34, 0.30, 0.72, 0.21, f, c, 0) for f, c in ((0.14, 0.1), (0.2, 0.02), (0.1, 0.16))]
    nl = len(LP)
    wood_leaf, nl = _place_budget(acc, rng, lt, LP + LD * 0.01, LD, LL, nrm, 18000, 1, rng.uniform(size=nl),
                                 rng.uniform(size=len(SP))[LR], np.zeros(nl))
    # bract clusters: triads of papery bracts at the outer shoot tips
    bt = [leaf_template4f(0.38, 0.36, 0.74, 0.26, 0.25, -0.12, 0), leaf_template4f(0.36, 0.38, 0.72, 0.28, 0.18, -0.06, 0.04)]
    BP, BD, BN, BL, BR, BRR = [], [], [], [], [], []
    for (q, d, of) in shoots:
        if rng.uniform() > 0.35 + 0.65 * of:
            continue
        ntri = rng.integers(6, 16)
        cl_br = rng.uniform()
        faded = rng.uniform() < 0.12
        for k in range(ntri):
            c = q + d * rng.uniform(0.0, 0.06) + normalize(rng.normal(0, 1, 3) + d) * rng.uniform(0.01, 0.07)
            ax = normalize(d + rng.normal(0, 0.6, 3) + UP * 0.4)
            a, b = perp_basis(ax[None]); a, b = a[0], b[0]
            ph = rng.uniform(0, 6.28)
            for m in range(3):
                ang = ph + m * 2 * np.pi / 3
                radial = math.cos(ang) * a + math.sin(ang) * b
                tilt = math.radians(rng.uniform(25, 45))
                bd = math.cos(tilt) * ax + math.sin(tilt) * radial
                BP.append(c); BD.append(bd); BN.append(radial); BL.append(rng.uniform(0.028, 0.042))
                BR.append(rng.uniform() * (0.6 if not faded else 1.0) + (0.4 if faded else 0)); BRR.append(cl_br)
    BP, BD, BN, BL, BR, BRR = map(np.array, (BP, BD, BN, BL, BR, BRR))
    budget = SHRUB_TRI_BUDGET - acc.tri_count()
    btris, nb = _place_budget(acc, rng, bt, BP, BD, BL, BN, budget, 2, BR, BRR, np.zeros(len(BP)), ws=(0.85, 1.15))
    obj = acc.build(name, coll, [mats["stem_green"], mats["leaf_bougain"], mats["bract"]])
    print(f"[veg] {name}: wood {wood} leaves {nl} bracts {nb}")
    return obj, acc.tri_count()


# ---------------------------------------------------------------------------- deck weeds
def build_deck_a(name, coll, mats, seed=331):
    """Scrappy woody weed (young pepper-tree / sea-grape-like) with some dead twigs."""
    rng = np.random.default_rng(seed)
    cfg = dict(H=1.15, W=1.0, lobes=3, stems=3, n_attr=260)
    env = Envelope(rng, cfg["H"], cfg["W"], cfg["lobes"], bottom_c=0.3, bottom_e=0.15)
    tree = _bush_skeleton(rng, cfg, env, 0.35, sprawl=0.35, D=0.07, di=0.4, dk=0.09, min_z=0.08,
                          tip_r=0.0022, max_r=0.02)
    acc = MeshAcc()
    wood = tube_tree(acc, tree, 0, rng=rng, sides_fn=lambda r: 5 if r > 0.01 else 4 if r > 0.005 else 3)
    tp, td, pp = _tips(tree)
    alive = rng.uniform(size=len(tp)) > 0.2      # some dead leafless tips
    e, _ = env.e(tp)
    TA, TB, TR, SP, SD = spray_sites(rng, tp[alive], td[alive], pp[alive], e[alive], (1, 3))
    wood += cones(acc, TA, TB, TR * 0.6, 0, wood_rand=rng.uniform(size=len(TA)))
    LP, LD, LL, LR = alt_leaves(rng, SP, SD, (4, 9), 0.02, (0.04, 0.08), alpha=(30, 75))
    ee, kk = env.e(LP)
    depth = np.clip((1 - ee) * 2.0, 0, 1)
    out = env.normal(LP, kk)
    nrm = orient_normals(rng, LD, out, depth, up_w=0.8, out_w=0.5, rnd=0.6)
    lr = rng.beta(1.2, 1.6, len(LP))
    br = rng.uniform(size=len(SP))[LR]
    lt = [leaf_template4f(0.3, 0.2, 0.72, 0.15, f, c, b) for f, c, b in ((0.15, 0.15, 0.0), (0.2, 0.25, 0.08), (0.1, 0.05, -0.05))]
    _place_budget(acc, rng, lt, LP + LD * 0.005, LD, LL, nrm, 30000, 1, lr, br, depth)
    obj = acc.build(name, coll, [mats["stem_green"], mats["leaf_weed"]])
    return obj, acc.tri_count()


def build_deck_b(name, coll, mats, seed=332):
    """Grassy weed clump with tall seed stalks and a broadleaf rosette."""
    rng = np.random.default_rng(seed)
    acc = MeshAcc()
    n = 90
    base, a, rr = VG._tuft_base(rng, n, 0.08)
    az = a + rng.normal(0, 0.6, n)
    incl = 0.15 + 0.7 * rr
    VG.blades(acc, rng, base, az, incl, rng.uniform(0.25, 0.6, n), rng.uniform(0.003, 0.005, n),
              rng.uniform(0.5, 1.4, n) * (0.4 + rr), nseg=5, mat=0, leaf_rand=rng.beta(1.5, 1.2, n),
              depth=(1 - rr) * 0.8)
    for k in range(7):
        VG._seed_stalk(acc, rng, rng.uniform(0.7, 1.15), mats, base=np.append(rng.normal(0, 0.04, 2), 0.0))
    # broadleaf rosette (sow-thistle-like), leaves lying low and arching
    nl = 9
    ang = np.cumsum(np.full(nl, np.radians(137.5))) + rng.uniform(0, 6)
    d = np.column_stack([np.cos(ang), np.sin(ang), rng.uniform(0.15, 0.6, nl)])
    P = np.column_stack([np.cos(ang) * 0.03 + 0.12, np.sin(ang) * 0.03 - 0.05, np.full(nl, 0.01)])
    from veg_core import leaf_template
    lt = leaf_template(((0.25, 0.16), (0.5, 0.2), (0.78, 0.14)), fold=0.18, curl=0.25)
    place_leaves(acc, lt, P, d, np.tile([0, 0, 1.0], (nl, 1)) + rng.normal(0, 0.2, (nl, 3)), rng.uniform(0.12, 0.2, nl),
                 mat=3, leaf_rand=rng.uniform(0, 0.85, nl), branch_rand=np.full(nl, 0.5), depth=np.zeros(nl))
    obj = acc.build(name, coll, [mats["grass"], mats["straw"], mats["seedhead"], mats["leaf_weed"]])
    return obj, acc.tri_count()


# ---------------------------------------------------------------------------- registry
def registry(M):
    R = []
    for n, cfg in SEAGRAPE.items():
        R.append((n, lambda c, n=n, cfg=cfg: build_seagrape(n, c, M, cfg)))
    for n, cfg in BUTTONWOOD.items():
        R.append((n, lambda c, n=n, cfg=cfg: build_buttonwood(n, c, M, cfg)))
    R.append(("Bougainvillea_A", lambda c: build_bougainvillea("Bougainvillea_A", c, M)))
    R.append(("Shrub_Deck_A", lambda c: build_deck_a("Shrub_Deck_A", c, M)))
    R.append(("Shrub_Deck_B", lambda c: build_deck_b("Shrub_Deck_B", c, M)))
    return R
