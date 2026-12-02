"""Little Heron Key - palm trees (fully procedural).

Run:
  "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_palms.py"
Options after `--`:
  --only Coco_C,Young_A   build only these palms (iteration; file is NOT saved)
  --views lineup,crown    render only these previews (lineup crown leaflets backlit shadow) ; --views none
  --nosave                do not write assets/palms.blend

Output: assets/palms.blend with one collection per palm (origin = trunk base at ground, +Z up),
previews/palms_*.png. Geometry: scripts/palm_geo.py, materials: scripts/palm_mats.py.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math
import time

import bpy
import numpy as np

import common
import importlib
import palm_geo as G
import palm_mats as PM
importlib.reload(G)
importlib.reload(PM)

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def _arg(flag, default=None):
    return ARGS[ARGS.index(flag) + 1] if flag in ARGS else default


ONLY = _arg("--only")
ONLY = set(ONLY.split(",")) if ONLY else None
VIEWS = _arg("--views", "lineup,crown,trunk,props,leaflets,fans,backlit,shadow").split(",")
SAVE = ONLY is None and "--nosave" not in ARGS
BLEND = common.ASSETS / "palms.blend"

# ----------------------------------------------------------------------------- parameters
SEED = 6161
WIND = np.array([0.16, 0.05, 0.0])          # consistent leaflet wind bias (toward +X, slightly +Y)
WIND_RACHIS = np.array([0.07, 0.02, 0.0])
GOLDEN = math.radians(137.508)

# coconut palms: name, target overall height, trunk-top height, fronds, frond length, lean
COCOS = [
    dict(name="Palm_Coco_A", trunk_h=4.2, n=26, flen=4.5, tilt=0.10, seed=11, n_side=90, bunches=1),
    dict(name="Palm_Coco_B", trunk_h=5.8, n=28, flen=4.9, tilt=0.12, seed=12, n_side=90, bunches=2),
    dict(name="Palm_Coco_C", trunk_h=7.6, n=28, flen=5.1, tilt=0.09, seed=13, n_side=90, bunches=2),
    dict(name="Palm_Coco_D", trunk_h=9.6, n=28, flen=5.0, tilt=0.07, seed=14, n_side=90, bunches=1),
    # strongly leaning beach palm: ~30 deg at the base, curving back up toward the crown, leans +X
    dict(name="Palm_Coco_E", trunk_h=5.8, n=27, flen=4.9, tilt=math.radians(33), recover=0.75,
         recover_len=0.9, seed=15, n_side=90, bunches=2),
]
YOUNGS = [
    dict(name="Palm_Young_A", n=11, flen=3.3, seed=21, nut=True, n_side=70),
    dict(name="Palm_Young_B", n=9, flen=2.8, seed=22, nut=False, n_side=62),
]
SABALS = [
    dict(name="Palm_Sabal_A", trunk_h=4.9, n=40, seed=31, boots=0.5, dead=3),
    dict(name="Palm_Sabal_B", trunk_h=3.9, n=38, seed=32, boots=2.0, dead=0),
]
THATCH = dict(name="Palm_Thatch_A", trunk_h=2.75, n=21, seed=41)

FROND_ELEV = [(0.0, 86), (0.05, 76), (0.14, 58), (0.3, 40), (0.5, 22), (0.68, 4), (0.8, -14),
              (0.88, -30), (0.95, -48), (1.0, -35)]
FROND_BEND = [(0.0, 6), (0.05, 14), (0.14, 32), (0.3, 50), (0.5, 60), (0.68, 62), (0.8, 55),
              (0.88, 45), (0.95, 30), (1.0, 50)]

MATS = {}


# ----------------------------------------------------------------------------- helpers
def obj_from(mb, name, coll, mats, smooth=True):
    me = mb.to_mesh(name, smooth_shade=smooth)
    for m in mats:
        me.materials.append(m)
    o = bpy.data.objects.new(name, me)
    common.link_obj(o, coll)
    return o


def tri_count(objs):
    n = 0
    for o in objs:
        if o.type == "MESH":
            lt = np.zeros(len(o.data.polygons), np.int32)
            o.data.polygons.foreach_get("loop_total", lt)
            n += int((lt - 2).sum())
    return n


def sheath_patch(mb, C, T, r, z0, z1, a0, a1, rng, mat=0, nx=6, ny=3):
    """Ragged burlap-like fibre sheet wrapped around the crown head."""
    N, B = G.perp_frame(T[None, :])
    N, B = N[0], B[0]
    a = np.linspace(a0, a1, nx)
    z = np.linspace(z0, z1, ny)
    V = []
    for j, zz in enumerate(z):
        for i, aa in enumerate(a):
            rr = r * (1.0 + 0.04 * rng.standard_normal()) + 0.012 * j
            fr = -rng.uniform(0, 0.12) if j == ny - 1 else 0.0
            V.append(C + T * (zz + fr) + rr * (math.cos(aa) * N + math.sin(aa) * B))
    V = np.array(V)
    i = np.arange(nx - 1)[None, :]
    jj = np.arange(ny - 1)[:, None]
    a0_ = jj * nx + i
    quads = np.stack([a0_, a0_ + 1, a0_ + 1 + nx, a0_ + nx], axis=-1).reshape(-1, 4)
    mb.add(V, quads=quads, mat=mat)


def inflorescence(mb_f, mb_s, base, out_dir, rng, length=0.75):
    """Branched coconut flower stalk with its boat-shaped woody spathe."""
    out_dir = G.nrm(out_dir)
    t = np.linspace(0, 1, 7)[:, None]
    pts = base + out_dir * (t * length * 0.8) + np.array([0, 0, 1.0]) * (0.25 * length * t - 0.75 * length * t ** 2)
    G.tube(mb_f, pts, 0.022 * (1 - 0.5 * t[:, 0]), sides=5, close_tip=False)
    for k in range(18):
        tt = rng.uniform(0.35, 1.0)
        p = np.array([np.interp(tt, t[:, 0], pts[:, i]) for i in range(3)])
        d = G.nrm(rng.normal(0, 1, 3) * np.array([1, 1, 0.3]) + np.array([0, 0, -1.6]) + out_dir * 0.4)
        L = rng.uniform(0.22, 0.42)
        q = np.linspace(0, 1, 4)[:, None]
        pp = p + d * (q * L) + np.array([0, 0, -0.08]) * q ** 2
        G.tube(mb_f, pp, 0.006 * (1 - 0.6 * q[:, 0]), sides=3, close_tip=True)
    # spathe: open canoe above the stalk
    sp = base + np.array([0, 0, 0.05]) + out_dir[None, :] * (np.linspace(0, 1, 7)[:, None] * length * 0.95) \
        + np.array([0, 0, 1.0]) * (0.1 - 0.6 * np.linspace(0, 1, 7) ** 2)[:, None] * length
    T = G.nrm(np.gradient(sp, axis=0))
    N, B = G.perp_frame(T)
    a = np.linspace(-0.2 * math.pi, 1.2 * math.pi, 7)
    r = 0.075 * np.sin(np.linspace(0.15, 1, 7) * math.pi) ** 0.6 + 0.01
    V = sp[:, None, :] + r[:, None, None] * (B[:, None, :] * np.cos(a)[None, :, None] + N[:, None, :] * np.sin(a)[None, :, None])
    V = V.reshape(-1, 3)
    na = len(a)
    ii = np.arange(6)[:, None]
    jj = np.arange(na - 1)[None, :]
    a0 = ii * na + jj
    mb_s.add(V, quads=np.stack([a0, a0 + na, a0 + na + 1, a0 + 1], axis=-1).reshape(-1, 4))


def nut_bunch(mb_n, mb_f, base, out_dir, rng, n_nuts, ripeness):
    out_dir = G.nrm(out_dir)
    t = np.linspace(0, 1, 6)[:, None]
    end = base + out_dir * 0.32 + np.array([0, 0, -0.32])
    mid = base + out_dir * 0.24 + np.array([0, 0, 0.0])
    pts = (1 - t) ** 2 * base + 2 * (1 - t) * t * mid + t ** 2 * end
    G.tube(mb_f, pts, 0.042 * (1 - 0.4 * t[:, 0]), sides=6, close_tip=False)
    # nuts on a rough sphere around the stalk end, lower hemisphere mostly
    k = np.arange(n_nuts) + 0.5
    phi = np.arccos(1 - 2 * k / (n_nuts * 1.45))       # skip the top cap
    th = GOLDEN * k
    dirs = np.stack([np.sin(phi) * np.cos(th), np.sin(phi) * np.sin(th), np.cos(phi)], axis=-1) * np.array([1, 1, -1])
    dirs = G.nrm(dirs + rng.normal(0, 0.12, dirs.shape) + out_dir * 0.35)
    for d in dirs:
        size = rng.uniform(0.9, 1.1)
        c = end + d * 0.17 * size + np.array([0, 0, -0.05])
        st = float(np.clip(ripeness + rng.normal(0, 0.18), 0, 1))
        G.coconut(mb_n, c, G.nrm(d + np.array([0, 0, -0.4])), 0.27 * size, 0.215 * size, state=st,
                  nrand=rng.random(), rng=rng)


def coconut_crown(mb_leaf, mb_det, top, axis, cfg, rng, head_r, n_side, posture_shift=0.0):
    """Spiral crown of fronds around the crown head at `top`."""
    N = cfg["n"]
    az0 = rng.uniform(0, 2 * math.pi)
    for i in range(N):
        a = i / (N - 1)
        az = az0 + i * GOLDEN + rng.normal(0, 0.12)
        dirh = np.array([math.cos(az), math.sin(az), 0.0])
        h_off = -(0.08 + 0.8 * a ** 0.9)
        origin = top + axis * h_off + dirh * head_r * (1.0 + 0.16 * a)
        frand = rng.random()
        if i == 0:
            G.spear(mb_leaf, top + axis * 0.0, G.nrm(axis + rng.normal(0, 0.05, 3)), rng.uniform(1.6, 2.1), frand)
            continue
        if i == N - 1:
            age_c = 1.0
        elif i == N - 2:
            age_c = 0.93
        elif i == N - 3:
            age_c = 0.86
        else:
            age_c = min(a * 0.78, 0.78)
        elev = math.radians(G.interp_keys(a, FROND_ELEV) + rng.normal(0, 7))
        bend = math.radians(G.interp_keys(a, FROND_BEND) * rng.uniform(0.85, 1.15))
        length = cfg["flen"] * (0.6 + 0.4 * G.smooth(a / 0.22)) * rng.normal(1.0, 0.05)
        dead = i == N - 1
        if dead:
            length *= 0.92
        opening = G.smooth((a - 0.02) / 0.1)
        G.frond(mb_leaf, origin, az, elev, bend, length, age_c, frand, rng, n_side=n_side,
                posture=min(1.0, a + posture_shift), wind=WIND_RACHIS, twist=rng.normal(0, 0.35) * (0.3 + a),
                dead=dead, alpha_scale=0.25 + 0.75 * opening, elev_add=(1 - opening) * 40,
                missing=0.02 + 0.06 * a, base_width=0.15 + 0.03 * a, torn=0.12 * a)
        # clasping sheath of the leaf base around the crown head
        G.leaf_sheath(mb_leaf, top, axis, head_r * (0.92 + 0.16 * a), h_off - 0.42, h_off + 0.06, az,
                      rng.uniform(0.8, 1.15), age_c, frand, rng)


def build_coconut(cfg):
    rng = np.random.default_rng(SEED + cfg["seed"])
    coll = common.new_collection("AST_" + cfg["name"])
    S_tr = G.MeshBuilder()
    P, sarc = G.trunk_centerline(cfg["trunk_h"], rng, tilt0=cfg["tilt"], tilt_az=0.0,
                                 recover=cfg.get("recover", 0.55), recover_len=cfg.get("recover_len", 0.6),
                                 wobble=0.035, wobble_waves=1.1, az_drift=0.25 if cfg["tilt"] < 0.3 else 0.1)
    r_t = 0.14 * rng.uniform(0.95, 1.06)

    def rad(s, S):
        r = r_t * (1 + 1.05 * np.exp(-s / 0.6)) * (1 - 0.13 * s / S) + 0.07 * np.exp(-s / 0.08)
        return r
    head_len = 0.85
    C, T, srow = G.trunk(S_tr, P, sarc, rad, rng, sides=16, step=0.12, head_len=head_len, head_scale=1.45)
    top, axis = C[-1], T[-1]
    head_r = rad(np.array([sarc[-1]]), sarc[-1])[0] * 1.45
    # details: roots, mound, sheath fibre, bunches, flowers
    D = G.MeshBuilder()            # mat 0 root, 1 fibre, 2 coconut, 3 spathe, 4 flower
    D_root, D_fib, D_nut, D_sp, D_fl = (G.MeshBuilder() for _ in range(5))
    G.roots(D_root, rng, n=150, r_bole=rad(np.array([0.0]), 1)[0], spread=(0.12, 0.45))
    G.mound(D_root, rad(np.array([0.0]), 1)[0] * 0.95, 0.75, 0.10, rng)
    for k in range(6):
        a0 = rng.uniform(0, 2 * math.pi)
        sheath_patch(D_fib, top, axis, head_r * 1.02, -head_len * rng.uniform(0.7, 1.0), -rng.uniform(0.05, 0.3),
                     a0, a0 + rng.uniform(0.8, 1.6), rng)
    for b in range(cfg["bunches"]):
        az = rng.uniform(0, 2 * math.pi)
        d = np.array([math.cos(az), math.sin(az), 0.0])
        nut_bunch(D_nut, D_fl, top + axis * (-0.55 - 0.1 * b) + d * head_r * 0.9, d, rng,
                  int(rng.integers(7, 12)), ripeness=[0.15, 0.6][b % 2])
    if cfg["trunk_h"] > 6:
        az = rng.uniform(0, 2 * math.pi)
        d = np.array([math.cos(az), math.sin(az), 0.25])
        inflorescence(D_fl, D_sp, top + axis * -0.35 + d * head_r * 0.8, d, rng)
    # crown
    L = G.MeshBuilder()
    coconut_crown(L, D, top, axis, cfg, rng, head_r, cfg["n_side"])
    objs = [obj_from(S_tr, cfg["name"] + "_Trunk", coll, [MATS["trunk"], MATS["fiber"]]),
            obj_from(L, cfg["name"] + "_Crown", coll, [MATS["leaf"], MATS["leaf"]])]
    det = merge_builders([(D_root, 0), (D_fib, 1), (D_nut, 2), (D_sp, 3), (D_fl, 4)])
    objs.append(obj_from(det, cfg["name"] + "_Detail", coll,
                         [MATS["root"], MATS["fiber"], MATS["nut"], MATS["spathe"], MATS["flower"]]))
    return coll, objs, top


def merge_builders(pairs):
    out = G.MeshBuilder()
    for mb, mat in pairs:
        if not mb.V:
            continue
        V = mb.all_verts()
        off = out.nv
        out.V.append(V)
        for k in out.A:
            parts = mb.A[k]
            if all(p is None for p in parts):
                out.A[k].append(None)
            else:
                out.A[k].append(np.concatenate([p if p is not None else np.zeros((len(mb.V[i]), 3))
                                                for i, p in enumerate(parts)]))
        for t in mb.T:
            out.T.append(t + off)
            out.TM.append(np.full(len(t), mat, np.int32))
        for q in mb.Q:
            out.Q.append(q + off)
            out.QM.append(np.full(len(q), mat, np.int32))
        out.nv += len(V)
    return out


def build_young(cfg):
    rng = np.random.default_rng(SEED + cfg["seed"])
    coll = common.new_collection("AST_" + cfg["name"])
    # short swollen stem base (no trunk yet)
    S_tr = G.MeshBuilder()
    P, sarc = G.trunk_centerline(0.45, rng, tilt0=0.12, recover=0.5, wobble=0.0)

    def rad(s, S):
        return 0.16 * (1 + 0.5 * np.exp(-s / 0.15))
    C, T, _ = G.trunk(S_tr, P, sarc, rad, rng, sides=14, step=0.1, head_len=0.3, head_scale=1.1, base_sink=0.08)
    top, axis = C[-1], T[-1]
    D_root, D_fib, D_nut = G.MeshBuilder(), G.MeshBuilder(), G.MeshBuilder()
    G.roots(D_root, rng, n=22, r_bole=0.22, spread=(0.3, 0.6))
    for k in range(4):
        a0 = rng.uniform(0, 2 * math.pi)
        sheath_patch(D_fib, top, axis, 0.19, -0.35, -0.02, a0, a0 + 1.4, rng)
    if cfg["nut"]:      # the sprouted nut it grew from, half buried, brown husk
        G.coconut(D_nut, np.array([0.22, -0.12, 0.05]), G.nrm(np.array([1, -0.4, 0.15])), 0.29, 0.23,
                  state=2.0, nrand=0.4, rng=rng, husked=True)
    L = G.MeshBuilder()
    N = cfg["n"]
    az0 = rng.uniform(0, 6.28)
    for i in range(N):
        a = i / (N - 1)
        az = az0 + i * GOLDEN + rng.normal(0, 0.15)
        dirh = np.array([math.cos(az), math.sin(az), 0])
        origin = top + axis * (-0.35 * a) + dirh * 0.08
        frand = rng.random()
        if i == 0:
            G.spear(L, top, G.nrm(axis), 1.1, frand)
            continue
        age_c = min(a * 0.7, 0.7) if i < N - 1 else 0.9
        elev = math.radians(G.interp_keys(a, [(0, 84), (0.15, 74), (0.5, 55), (0.8, 38), (1.0, 22)]) + rng.normal(0, 6))
        bend = math.radians(G.interp_keys(a, [(0, 10), (0.2, 30), (0.6, 60), (1.0, 70)]) * rng.uniform(0.85, 1.15))
        length = cfg["flen"] * (0.65 + 0.35 * G.smooth(a / 0.3)) * rng.normal(1, 0.05)
        opening = G.smooth((a - 0.05) / 0.15)
        G.frond(L, origin, az, elev, bend, length, age_c, frand, rng, n_side=cfg["n_side"],
                posture=a * 0.85, petiole_frac=0.28, lmax=0.78, wmax=0.04, wind=WIND_RACHIS,
                twist=rng.normal(0, 0.3), alpha_scale=0.3 + 0.7 * opening, elev_add=(1 - opening) * 35,
                base_width=0.16, missing=0.015, rows_long=5, leaflet_detail=0.62)
    objs = [obj_from(S_tr, cfg["name"] + "_Trunk", coll, [MATS["trunk"], MATS["fiber"]]),
            obj_from(L, cfg["name"] + "_Crown", coll, [MATS["leaf"], MATS["leaf"]])]
    det = merge_builders([(D_root, 0), (D_fib, 1), (D_nut, 2)])
    objs.append(obj_from(det, cfg["name"] + "_Detail", coll, [MATS["root"], MATS["fiber"], MATS["nut"]]))
    return coll, objs, top


def petiole(mb, origin, az, elev, bend, length, age, frand, rng, w0=0.12, w1=0.035, sides=5):
    pts, T, N, B, t = G.rachis_curve(origin, az, elev, bend, length, m=8, rng=rng, wobble=0.02)
    w = G.lerp(w0, w1, G.smooth(t / 0.25)) * (1 - 0.3 * t)
    G.tube(mb, pts, 0.5 * w, sides=sides, flat=np.where(t < 0.2, 0.4, 0.75), N=N, close_tip=False, mat=1,
           palm_frond=np.array([age, frand, 1.0]), palm_uv=np.stack([t, np.zeros(len(t)), np.full(len(t), frand)], -1))
    return pts[-1], T[-1], N[-1]


def boots(mb, C, T, srow, s0, s1, rng, r_fn, S, count, mat=0):
    """Criss-cross split leaf bases ('boots') on a sabal trunk between arc lengths s0..s1."""
    az0 = rng.uniform(0, 6.28)
    for k in range(count):
        s = s0 + (s1 - s0) * (k + rng.random() * 0.6) / count
        c = np.array([np.interp(s, srow, C[:, i]) for i in range(3)])
        ax = G.nrm(np.array([np.interp(s, srow, T[:, i]) for i in range(3)]))
        az = az0 + k * GOLDEN
        h = G.nrm(np.array([math.cos(az), math.sin(az), 0]) - ax * 0.0)
        side = np.cross(ax, h)
        r = r_fn(np.array([s]), S)[0]
        base = c + h * r * 0.9
        out = math.radians(rng.uniform(18, 40))
        L = rng.uniform(0.22, 0.36) * (0.5 if rng.random() < 0.25 else 1.0)
        for sgn in (-1, 1):
            spread = math.radians(rng.uniform(10, 22)) * sgn
            d = G.nrm(ax * math.cos(out) + h * math.sin(out) + side * math.sin(spread))
            wv = G.nrm(np.cross(d, h))
            th = G.nrm(np.cross(wv, d))
            wd = 0.035 * rng.uniform(0.8, 1.2)
            p0 = base + side * sgn * 0.02
            p1 = p0 + d * L
            V = []
            for p, ww in ((p0, wd), (p1, wd * 0.55)):
                for sw, st in ((-1, 0), (1, 0), (1, 1), (-1, 1)):
                    V.append(p + wv * sw * ww + th * st * 0.018)
            quads = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7)]
            mb.add(np.array(V), quads=quads, mat=mat)


def fan_crown(L, top, axis, cfg, rng, kind):
    N = cfg["n"]
    az0 = rng.uniform(0, 6.28)
    ndead = cfg.get("dead", 0)
    for i in range(N + ndead):
        dead = i >= N
        a = i / (N - 1) if not dead else 1.0
        az = az0 + i * GOLDEN + rng.normal(0, 0.12)
        dirh = np.array([math.cos(az), math.sin(az), 0])
        frand = rng.random()
        if kind == "sabal":
            origin = top + axis * (-0.75 * a ** 0.9) + dirh * (0.10 + 0.12 * a)
            if i == 0:
                G.spear(L, top, G.nrm(axis + rng.normal(0, 0.04, 3)), 1.5, frand)
                continue
            elev = G.interp_keys(a, [(0, 78), (0.15, 62), (0.4, 35), (0.65, 8), (0.85, -25), (1.0, -50)])
            if dead:
                elev = rng.uniform(-80, -70)
            elev = math.radians(elev + rng.normal(0, 8))
            plen = rng.uniform(0.85, 1.25) * (0.75 + 0.25 * G.smooth(a / 0.2))
            hast, F, Nn = petiole(L, origin, az, elev, math.radians(rng.uniform(5, 18)), plen,
                                  0.97 if dead else a * 0.8, frand, rng, w0=0.16, w1=0.035)
            Rb = rng.uniform(1.1, 1.35) * (0.8 + 0.2 * G.smooth(a / 0.2))
            age_c = 0.97 if dead else min(a * 0.8, 0.8)
            G.fan_leaf(L, hast, F, Nn, Rb, theta_max=math.radians(rng.uniform(90, 108)), nseg=44,
                       split=rng.uniform(0.38, 0.48), fold=math.radians(rng.uniform(68, 85) + (10 if dead else 0)),
                       arch=0.45 + 0.15 * a, droop=math.radians(rng.uniform(75, 105) + 25 * a + (30 if dead else 0)),
                       pleat=1.0, age=age_c, frand=frand, rng=rng, pitch=math.radians(rng.uniform(5, 20)),
                       rows_plate=3, us=(0.0, 0.22, 0.42, 0.62, 0.8), wp=(1.0, 0.85, 0.65, 0.45, 0.25),
                       wind=WIND * 0.6, missing=0.03 + 0.1 * a)
        else:  # thatch
            origin = top + axis * (-0.35 * a) + dirh * (0.04 + 0.04 * a)
            if i == 0:
                G.spear(L, top, G.nrm(axis), 0.9, frand)
                continue
            elev = math.radians(G.interp_keys(a, [(0, 80), (0.2, 60), (0.5, 38), (0.8, 12), (1.0, -10)]) + rng.normal(0, 7))
            plen = rng.uniform(0.85, 1.1)
            hast, F, Nn = petiole(L, origin, az, elev, math.radians(rng.uniform(3, 12)), plen, a * 0.75, frand,
                                  rng, w0=0.07, w1=0.016, sides=4)
            G.fan_leaf(L, hast, F, Nn, rng.uniform(0.5, 0.6), theta_max=math.radians(rng.uniform(160, 170)), nseg=46,
                       split=rng.uniform(0.4, 0.48), fold=0.0, arch=0.08, cup=0.10,
                       droop=math.radians(rng.uniform(35, 60) + 25 * a), pleat=0.9, age=min(a * 0.75, 0.75),
                       frand=frand, rng=rng, pitch=math.radians(rng.uniform(25, 45)), rows_plate=3,
                       us=(0.0, 0.3, 0.55, 0.8), wp=(1.0, 0.8, 0.55, 0.3), wind=WIND * 0.4, missing=0.02)


def build_sabal(cfg):
    rng = np.random.default_rng(SEED + cfg["seed"])
    coll = common.new_collection("AST_" + cfg["name"])
    S_tr = G.MeshBuilder()
    P, sarc = G.trunk_centerline(cfg["trunk_h"], rng, tilt0=0.05, recover=0.4, wobble=0.015, az_drift=0.5)
    r0 = 0.19 * rng.uniform(0.95, 1.05)

    def rad(s, S):
        return r0 * (1 + 0.25 * np.exp(-s / 0.35)) * (1 - 0.05 * s / S)
    C, T, srow = G.trunk(S_tr, P, sarc, rad, rng, sides=16, step=0.14, head_len=0.7, head_scale=1.3,
                         noise_amp=0.02)
    top, axis = C[-1], T[-1]
    S = sarc[-1]
    D_root, D_boot = G.MeshBuilder(), G.MeshBuilder()
    G.roots(D_root, rng, n=40, r_bole=r0 * 1.25, spread=(0.3, 0.6))
    G.mound(D_root, r0 * 1.2, 0.55, 0.07, rng)
    if cfg["boots"] > 0:
        boots(D_boot, C, T, srow, S - cfg["boots"] - 0.4, S - 0.4, rng, rad, S, int(cfg["boots"] * 30))
    L = G.MeshBuilder()
    fan_crown(L, top, axis, cfg, rng, "sabal")
    objs = [obj_from(S_tr, cfg["name"] + "_Trunk", coll, [MATS["trunk_sabal"], MATS["fiber"]]),
            obj_from(L, cfg["name"] + "_Crown", coll, [MATS["fan"], MATS["fan"]])]
    det = merge_builders([(D_root, 0), (D_boot, 1)])
    objs.append(obj_from(det, cfg["name"] + "_Detail", coll, [MATS["root"], MATS["boot"]]))
    return coll, objs, top


def build_thatch(cfg):
    rng = np.random.default_rng(SEED + cfg["seed"])
    coll = common.new_collection("AST_" + cfg["name"])
    S_tr = G.MeshBuilder()
    P, sarc = G.trunk_centerline(cfg["trunk_h"], rng, tilt0=0.08, recover=0.5, wobble=0.03, az_drift=0.4)

    def rad(s, S):
        return 0.065 * (1 + 0.45 * np.exp(-s / 0.25))
    C, T, srow = G.trunk(S_tr, P, sarc, rad, rng, sides=12, step=0.12, head_len=0.45, head_scale=1.6,
                         noise_amp=0.02)
    top, axis = C[-1], T[-1]
    D_root, D_fib = G.MeshBuilder(), G.MeshBuilder()
    G.roots(D_root, rng, n=18, r_bole=0.1, spread=(0.2, 0.4))
    for k in range(4):
        a0 = rng.uniform(0, 6.28)
        sheath_patch(D_fib, top, axis, 0.1, -0.45, -0.05, a0, a0 + 1.5, rng)
    L = G.MeshBuilder()
    fan_crown(L, top, axis, cfg, rng, "thatch")
    objs = [obj_from(S_tr, cfg["name"] + "_Trunk", coll, [MATS["trunk_sabal"], MATS["fiber"]]),
            obj_from(L, cfg["name"] + "_Crown", coll, [MATS["fan"], MATS["fan"]])]
    det = merge_builders([(D_root, 0), (D_fib, 1)])
    objs.append(obj_from(det, cfg["name"] + "_Detail", coll, [MATS["root"], MATS["fiber"]]))
    return coll, objs, top


def build_fallen_frond():
    rng = np.random.default_rng(SEED + 51)
    coll = common.new_collection("AST_Frond_Fallen")
    L = G.MeshBuilder()
    G.frond(L, np.array([0.0, 0.0, 0.05]), 0.0, math.radians(1), math.radians(3), 4.4, 1.0, 0.3, rng,
            n_side=90, posture=0.3, ground=0.02, missing=0.12, twist=0.35, base_width=0.3, torn=0.15)
    V = L.all_verts()
    c = 0.5 * (V.min(0) + V.max(0))
    L.transform(offset=np.array([-c[0], -c[1], 0.0]))
    o = obj_from(L, "Frond_Fallen", coll, [MATS["leaf"], MATS["leaf"]])
    return coll, [o], None


def build_coconuts_ground():
    rng = np.random.default_rng(SEED + 52)
    coll = common.new_collection("AST_Coconuts_Ground")
    N = G.MeshBuilder()
    spec = [((0.0, 0.0), 2.0, True, 0.30), ((0.36, 0.12), 1.5, True, 0.28), ((-0.2, 0.32), 0.9, False, 0.27),
            ((0.15, -0.34), 0.3, False, 0.26)]
    for (x, y), st, husk, L in spec:
        az = rng.uniform(0, 6.28)
        ax = np.array([math.cos(az), math.sin(az), rng.uniform(-0.15, 0.1)])
        w = L * 0.8
        G.coconut(N, np.array([x, y, w * 0.5 - 0.02]), G.nrm(ax), L, w, state=st, nrand=rng.random(), rng=rng,
                  husked=husk)
    o = obj_from(N, "Coconuts_Ground", coll, [MATS["nut"]])
    return coll, [o], None


# ----------------------------------------------------------------------------- previews
def instance(coll, loc, rot_z=0.0, name=None, parent=None):
    o = bpy.data.objects.new(name or ("PRV_" + coll.name), None)
    o.instance_type = "COLLECTION"
    o.instance_collection = coll
    o.location = loc
    o.rotation_euler = (0, 0, rot_z)
    common.link_obj(o, parent)
    return o


def render_previews(built):
    prv = common.new_collection(common.PREVIEW_COLLECTION)
    for name in built:
        lc = bpy.context.view_layer.layer_collection.children.get(name)
        if lc:
            lc.exclude = True
    inst = []

    def clear():
        for o in inst:
            bpy.data.objects.remove(o)
        inst.clear()

    def P(name):
        return common.PREVIEWS / f"palms_{name}.png"
    have = lambda *ns: all(("AST_" + n) in built for n in ns)

    if "lineup" in VIEWS:
        common.setup_preview("day", ground=True)
        order = [n for n in built]
        x = 0.0
        for k, n in enumerate(order):
            w = built[n]["radius"]
            x += max(w * 0.75, 1.3)
            inst.append(instance(bpy.data.collections[n], (x, 6.0 * (k % 2), 0), name="PRV_" + n, parent=prv))
            x += max(w * 0.75, 1.3)
        post = bpy.data.objects.get("PRV_HumanPost")
        if post is None:
            pm = G.MeshBuilder()
            G.tube(pm, np.array([[0, 0, 0], [0, 0, 1.8]]), 0.06, sides=12, close_tip=False)
            post = obj_from(pm, "PRV_HumanPost", prv, [common.get_material("PRV_Post", color=(0.6, 0.1, 0.08))])
        post.location = (x + 1.0, -2.0, 0)
        mid = 0.5 * x
        common.add_camera("CAM_PRV_Lineup", (mid, -1.05 * x, 4.0), (mid, 3.0, 5.0), lens=35)
        common.render_preview(P("lineup"), samples=64)
        clear()

    hero = "AST_Palm_Coco_C" if "AST_Palm_Coco_C" in built else next(iter(built))
    if "crown" in VIEWS:
        common.setup_preview("day", ground=True)
        inst.append(instance(bpy.data.collections[hero], (0, 0, 0), parent=prv))
        top = built[hero]["top"]
        common.add_camera("CAM_PRV_Crown", (top[0] + 3.0, top[1] - 2.6, 1.6), (top[0], top[1], top[2] - 0.5), lens=24)
        common.render_preview(P("crown_below"), samples=64)
        clear()

    if "trunk" in VIEWS:
        common.setup_preview("day", ground=True)
        bn = "AST_Palm_Coco_B" if "AST_Palm_Coco_B" in built else hero
        inst.append(instance(bpy.data.collections[bn], (0, 0, 0), parent=prv))
        common.add_camera("CAM_PRV_Trunk", (1.6, -2.6, 1.3), (0.1, 0, 0.9), lens=35)
        common.render_preview(P("trunk_base"), samples=64)
        clear()

    if "props" in VIEWS and have("Frond_Fallen", "Coconuts_Ground"):
        common.setup_preview("day", ground=True)
        inst.append(instance(bpy.data.collections["AST_Frond_Fallen"], (0, 0, 0), parent=prv))
        inst.append(instance(bpy.data.collections["AST_Coconuts_Ground"], (1.2, -1.3, 0), parent=prv))
        common.add_camera("CAM_PRV_Props", (2.6, -4.2, 1.7), (0.3, -0.4, 0.0), lens=35)
        common.render_preview(P("props"), samples=64)
        clear()

    if "leaflets" in VIEWS:
        common.setup_preview("day", ground=True)
        yn = "AST_Palm_Young_A" if "AST_Palm_Young_A" in built else hero
        inst.append(instance(bpy.data.collections[yn], (0, 0, 0), parent=prv))
        common.add_camera("CAM_PRV_Leaflets", (1.6, -1.9, 1.5), (0.6, -0.5, 1.4), lens=40)
        common.render_preview(P("leaflets_close"), samples=64)
        # lower fronds of a mature palm from 5 m
        an = "AST_Palm_Coco_A" if "AST_Palm_Coco_A" in built else hero
        clear()
        inst.append(instance(bpy.data.collections[an], (0, 0, 0), parent=prv))
        top = built[an]["top"]
        common.add_camera("CAM_PRV_Lower", (top[0] + 4.0, top[1] - 3.0, top[2] - 1.0), (top[0], top[1], top[2] - 0.6), lens=35)
        common.render_preview(P("lower_fronds"), samples=64)
        clear()

    if "fans" in VIEWS and have("Palm_Sabal_A", "Palm_Sabal_B", "Palm_Thatch_A"):
        common.setup_preview("day", ground=True)
        for k, n in enumerate(["Palm_Sabal_A", "Palm_Sabal_B", "Palm_Thatch_A"]):
            inst.append(instance(bpy.data.collections["AST_" + n], (k * 5.5, 0, 0), parent=prv))
        common.add_camera("CAM_PRV_Fans", (5.5, -13.0, 2.2), (5.5, 0, 3.6), lens=35)
        common.render_preview(P("fans"), samples=64)
        top = built["AST_Palm_Sabal_B"]["top"]
        common.add_camera("CAM_PRV_FanClose", (5.5 + 3.0, -2.6, 2.4), (5.5 + top[0], top[1], top[2] + 0.2), lens=35)
        common.render_preview(P("fan_close"), samples=64)
        clear()

    if "backlit" in VIEWS:
        common.setup_preview("golden", ground=True)
        bn = "AST_Palm_Coco_B" if "AST_Palm_Coco_B" in built else hero
        inst.append(instance(bpy.data.collections[bn], (0, 0, 0), parent=prv))
        top = built[bn]["top"]
        sd = common.sun_dir(285, 7)
        h = np.array([sd.x, sd.y, 0.0])
        h /= np.linalg.norm(h)
        side = np.array([-h[1], h[0], 0])
        cam = -h * 13.0 + side * 1.2 + np.array([0, 0, 3.6])
        tgt = np.array([top[0], top[1], top[2] - 0.6]) - side * 0.3
        common.add_camera("CAM_PRV_Backlit", tuple(cam), tuple(tgt), lens=32)
        common.render_preview(P("backlit_golden"), samples=64)
        clear()

    if "shadow" in VIEWS:
        common.setup_preview("day", ground=True)
        sn = "AST_Palm_Coco_B" if "AST_Palm_Coco_B" in built else hero
        inst.append(instance(bpy.data.collections[sn], (0, 0, 0), parent=prv))
        top = built[sn]["top"]
        sd = common.sun_dir(215, 58)
        off = -np.array([sd.x, sd.y]) / math.tan(math.radians(58)) * top[2]
        c = np.array([top[0], top[1]]) + off * 0.85
        common.add_camera("CAM_PRV_Shadow", (c[0], c[1], 30.0), (c[0], c[1] + 1e-3, 0.0), lens=30)
        common.render_preview(P("shadow_top"), samples=64)
        clear()

    for name in built:
        lc = bpy.context.view_layer.layer_collection.children.get(name)
        if lc:
            lc.exclude = False
    # leave a lineup of instances in the preview collection? keep file clean: none.


# ----------------------------------------------------------------------------- main
def main():
    t0 = time.time()
    common.reset_scene()
    MATS.update(PM.build_all())
    MATS["boot"] = PM.simple_material("M_Palm_Boot", (0.16, 0.13, 0.095), 0.85, noise_scale=10.0, var=0.3)
    jobs = []
    for c in COCOS:
        jobs.append((c["name"], lambda c=c: build_coconut(c)))
    for c in YOUNGS:
        jobs.append((c["name"], lambda c=c: build_young(c)))
    for c in SABALS:
        jobs.append((c["name"], lambda c=c: build_sabal(c)))
    jobs.append((THATCH["name"], lambda: build_thatch(THATCH)))
    jobs.append(("Frond_Fallen", build_fallen_frond))
    jobs.append(("Coconuts_Ground", build_coconuts_ground))
    built = {}
    for name, fn in jobs:
        short = name.replace("Palm_", "")
        if ONLY and short not in ONLY and name not in ONLY:
            continue
        t = time.time()
        coll, objs, top = fn()
        V = np.concatenate([_verts(o) for o in objs])
        tris = tri_count(objs)
        if top is None:
            top = np.array([0.0, 0.0, V[:, 2].max()])
        crown_r = float(np.max(np.hypot(V[:, 0] - top[0], V[:, 1] - top[1])))
        built[coll.name] = dict(tris=tris, height=float(V[:, 2].max()), radius=crown_r, top=top,
                                bbox=(V.min(0), V.max(0)))
        print(f"BUILT {coll.name:24s} tris={tris:6d} height={V[:, 2].max():5.2f} crown_r={crown_r:4.2f} "
              f"top=({top[0]:.2f},{top[1]:.2f},{top[2]:.2f}) bbox_x=({V[:, 0].min():.2f},{V[:, 0].max():.2f}) "
              f"[{time.time() - t:.1f}s]")
    print(f"GEOMETRY {time.time() - t0:.1f}s, total tris {sum(b['tris'] for b in built.values())}")
    if "none" not in VIEWS:
        render_previews(built)
    if SAVE:
        common.save_blend(BLEND)
    print(f"DONE {time.time() - t0:.1f}s")
    return built


def _verts(o):
    v = np.zeros(len(o.data.vertices) * 3, np.float32)
    o.data.vertices.foreach_get("co", v)
    return v.reshape(-1, 3)


try:
    main()
except BaseException:
    import traceback
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
