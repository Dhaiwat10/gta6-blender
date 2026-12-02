"""Little Heron Key - ground, seabed and water.  Output: assets/terrain.blend
Collections: AST_Terrain (Terrain_Near, Terrain_Far), AST_Water (Water).

Run (headless):
  "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_terrain.py"
Options after `--`:
  --quick            coarser meshes (x2 spacing) for iteration
  --norender         skip previews
  --views=a,b        only these previews (top, aerial, beach, dock, under, golden)
  --nosave           do not write the .blend
  --samples=N        preview samples (default 64)
"""
import sys, os, json, time, math, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import numpy as np
import common
import terrain_fn as TF
import terrain_mesh as TM
import terrain_shaders as TS

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
QUICK = "--quick" in ARGS
NO_RENDER = "--norender" in ARGS
NO_SAVE = "--nosave" in ARGS
VIEWS = None
SAMPLES = 64
for a in ARGS:
    if a.startswith("--views="):
        VIEWS = a.split("=", 1)[1].split(",")
    if a.startswith("--samples="):
        SAMPLES = int(a.split("=", 1)[1])

# ============================================================================ parameters
HERO = (-130.0, 140.0, -90.0, 130.0)          # finest terrain/water zone (xmin, xmax, ymin, ymax)
NEAR = (-330.0, 470.0, -270.0, 380.0)         # Terrain_Near extent (rest is Terrain_Far)
T_H0 = 0.625 if QUICK else 0.3125             # terrain spacing in the hero zone (m)
T_ROOT_LEVEL = 9 if QUICK else 10             # roots 320 m
T_ORIGIN, T_NROOT = (-6330.0, -6270.0), 40    # terrain covers x -6330..6470, y -6270..6530
T_GROWTH = 0.03                               # spacing growth per metre away from HERO
T_NEAR_MAX = 10.0                             # max cell size inside NEAR
FAR_LAND_H = 10.0                             # max cell size on far land (silhouette keys / islets / key ends)
FAR_LAND_GROWTH = 0.25                        # spacing growth away from far land (keeps the quadtree balanced)

W_H0 = 0.4 if QUICK else 0.2                  # finest water spacing (inside boat wakes) (m)
W_HERO = 2.0 * W_H0                           # water spacing in the hero zone (m)
W_ROOT = 6553.6
W_ROOT_LEVEL = int(round(math.log2(W_ROOT / W_H0)))
W_NROOT = 14                                  # 14 x 6553.6 m = 91.7 km square (> 40 km radius)
W_ORIGIN = (HERO[0] - 7 * W_ROOT, HERO[2] - 7 * W_ROOT)
W_GROWTH = 0.03
W_FLOOR_Z = -60.0                             # bottom of the closed water volume
W_LAND_CUT = 0.7                              # drop water cells where ground is above this

HMAP_RES = 1.0 if QUICK else 0.5              # textures/terrain_height.npy resolution (m)

# --- waves (geometry); shader-level ripples are in terrain_shaders.LOOK
WAVE_SEED = 7
WIND_TO = 290.0                               # waves travel toward this bearing (trade wind from ESE)
OCEAN_RMS = 0.045                             # rms wave height, ocean side (m)
OCEAN_LAMBDA = (1.2, 11.0)                    # wavelength range (m)
OCEAN_N = 36
BAY_RMS = 0.006                               # rms ripple height, bay side (m)
BAY_LAMBDA = (0.6, 3.5)
BAY_SPREAD = 95.0                             # directional spread of bay ripples (deg)
BAY_N = 40
LAP_AMP, LAP_LAMBDA = 0.012, 1.9              # lapping wavelets on the beach (m)

# --- boat wakes, baked into the water mesh (Kelvin V + prop wash + hull spray).
# x, y: hull origin (amidships, waterline); heading_deg: CCW from +X; speed m/s; length: wake length (m);
# beam / hull_len: hull size (m); amp: crest amplitude just astern (m).
WAKES = [dict(x=78.0, y=132.0, heading_deg=21.0, speed=9.0, length=75.0, beam=2.6, hull_len=7.6, amp=0.19)]
WAKE_GROWTH = 0.25                            # mesh spacing growth away from the wake footprint
KELVIN = math.asin(1.0 / 3.0)                 # 19.47 deg half-angle
WAKE_LAMBDA_HULL = 1.1                        # dominant (cusp-line) wavelength = this x hull length (planing regime)
WAKE_FEATHER = (0.40, 0.55)                   # short secondary wave system: wavelength factor, relative amplitude

CAMERAS = {
    "top":    ("CAM_H_Top", (40.0, 40.0, 230.0), (40.0, 40.0, 0.0), 35),
    "aerial": ("CAM_A_Aerial", (-185.0, 165.0, 46.0), (120.0, 5.0, 2.0), 28),
    "beach":  ("CAM_F_Beach", (-10.0, -38.0, 0.5), (120.0, -20.0, 3.0), 35),
    "dock":   ("CAM_T_DockEnd", (-30.0, 90.0, 1.6), (-85.0, 48.0, 0.2), 35),
    "under":  ("CAM_E_UnderBridge", (60.0, -3.0, 0.9), (300.0, 8.0, 3.0), 24),
    "golden2": ("CAM_C2_SunsetDock", (-30.0, 90.0, 2.8),
                (-30.0 + 200 * math.sin(math.radians(285)), 90.0 + 200 * math.cos(math.radians(285)), 0.5), 35),
    "land":   ("CAM_L_Interior", (-140.0, 14.0, 1.7), (-195.0, 42.0, 0.6), 35),
    "wake":   ("CAM_W_Wake", (-15.0, 80.0, 38.0), (60.0, 125.0, 0.0), 35),
    "waketop": ("CAM_W_WakeTop", (44.0, 120.0, 150.0), (44.0, 120.001, 0.0), 35),
    "golden": ("CAM_C_Sunset", (0.0, 50.0, 1.6),
               (0.0 + 200 * math.sin(math.radians(285)), 50.0 + 200 * math.cos(math.radians(285)), 1.0), 50),
}


def log(*a):
    print("[terrain]", *a, flush=True)


# ============================================================================ mesh helpers
def make_mesh(name, V, F, coll, mat_index=None):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", np.ascontiguousarray(V, dtype=np.float32).ravel())
    me.loops.add(F.size)
    me.loops.foreach_set("vertex_index", np.ascontiguousarray(F, dtype=np.int32).ravel())
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", np.arange(0, F.size, 3, dtype=np.int32))
    if mat_index is not None:
        me.polygons.foreach_set("material_index", mat_index.astype(np.int32))
    me.update(calc_edges=True)
    me.shade_smooth()
    obj = bpy.data.objects.new(name, me)
    common.link_obj(obj, coll)
    return obj


def subset(V, F):
    used, inv = np.unique(F.ravel(), return_inverse=True)
    return V[used], inv.reshape(F.shape), used


def set_attr(me, name, data, kind="FLOAT"):
    if kind == "COLOR":
        a = me.color_attributes.new(name, "FLOAT_COLOR", "POINT")
        a.data.foreach_set("color", np.ascontiguousarray(data, dtype=np.float32).ravel())
    else:
        a = me.attributes.new(name, "FLOAT", "POINT")
        a.data.foreach_set("value", np.ascontiguousarray(data, dtype=np.float32).ravel())


def sstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ============================================================================ height map
def build_heightmap():
    t = time.time()
    z, xs, ys = TF.height_grid(TF.HMAP_EXTENT, HMAP_RES)
    np.save(common.TEXTURES / "terrain_height.npy", z)
    meta = dict(file="terrain_height.npy", extent_xmin_xmax_ymin_ymax=list(TF.HMAP_EXTENT), resolution_m=HMAP_RES,
                shape_ny_nx=list(z.shape), dtype="float32", row0="ymin", col0="xmin",
                note="z = terrain_fn.height(x, y) sampled at x = xmin + col*res, y = ymin + row*res; sea level 0")
    (common.TEXTURES / "terrain_height.json").write_text(json.dumps(meta, indent=1))
    log(f"heightmap {z.shape} in {time.time() - t:.1f}s")
    return z


def hmap_lookup(H, x, y):
    x0, x1, y0, y1 = TF.HMAP_EXTENT
    fx = (x - x0) / HMAP_RES
    fy = (y - y0) / HMAP_RES
    ny, nx = H.shape
    inside = (fx >= 0) & (fx <= nx - 1.001) & (fy >= 0) & (fy <= ny - 1.001)
    ix = np.clip(np.floor(fx).astype(np.int64), 0, nx - 2)
    iy = np.clip(np.floor(fy).astype(np.int64), 0, ny - 2)
    tx = np.clip(fx - ix, 0, 1)
    ty = np.clip(fy - iy, 0, 1)
    z = (H[iy, ix] * (1 - tx) * (1 - ty) + H[iy, ix + 1] * tx * (1 - ty)
         + H[iy + 1, ix] * (1 - tx) * ty + H[iy + 1, ix + 1] * tx * ty)
    return z, inside


def ground_at(H, x, y):
    z, inside = hmap_lookup(H, x, y)
    z = z.astype(np.float64)
    out = ~inside
    if out.any():
        z[out] = TF.height(x[out], y[out])
    return z


# ============================================================================ terrain
def land_distance_field(res=20.0, iters=28):
    """Coarse distance (m) to land (z > -0.4) over the whole terrain extent (chamfer dilation)."""
    x0, y0 = T_ORIGIN
    ext = T_NROOT * T_H0 * (1 << T_ROOT_LEVEL)
    xs = np.arange(x0, x0 + ext + 1e-6, res)
    ys = np.arange(y0, y0 + ext + 1e-6, res)
    X, Y = np.meshgrid(xs, ys)
    z = TF.height(X, Y)
    D = np.where(z > -0.4, 0.0, 1e9)
    big = 1e9
    for _ in range(iters):
        Dn = D.copy()
        for sy, sx, c in ((0, 1, res), (0, -1, res), (1, 0, res), (-1, 0, res),
                          (1, 1, res * 1.4142), (1, -1, res * 1.4142), (-1, 1, res * 1.4142), (-1, -1, res * 1.4142)):
            sh = np.full_like(D, big)
            ys_ = slice(max(sy, 0), D.shape[0] + min(sy, 0)); yd = slice(max(-sy, 0), D.shape[0] + min(-sy, 0))
            xs_ = slice(max(sx, 0), D.shape[1] + min(sx, 0)); xd = slice(max(-sx, 0), D.shape[1] + min(-sx, 0))
            sh[ys_, xs_] = D[yd, xd] + c
            np.minimum(Dn, sh, out=Dn)
        D = Dn
    return x0, y0, res, D


def build_terrain(coll):
    t = time.time()
    lx0, ly0, lres, LD = land_distance_field()
    log(f"far-land distance field {LD.shape} ({time.time() - t:.1f}s)")

    def spacing(bx0, by0, bx1, by1):
        d = TM.box_dist(bx0, by0, bx1, by1, HERO)
        w = T_H0 + T_GROWTH * d
        innear = TM.box_dist(bx0 + 0.01, by0 + 0.01, bx1 - 0.01, by1 - 0.01, NEAR) <= 0
        w = np.where(innear, np.minimum(w, T_NEAR_MAX), w)
        # far land: <= FAR_LAND_H so canopy silhouettes / tree lines are resolved
        cx, cy = 0.5 * (bx0 + bx1), 0.5 * (by0 + by1)
        ix = np.clip(np.round((cx - lx0) / lres).astype(np.int64), 0, LD.shape[1] - 1)
        iy = np.clip(np.round((cy - ly0) / lres).astype(np.int64), 0, LD.shape[0] - 1)
        dl = np.maximum(LD[iy, ix] - 0.71 * (bx1 - bx0) - lres, 0.0)
        return np.minimum(w, FAR_LAND_H + FAR_LAND_GROWTH * dl)

    V2, F, _ = TM.build_quadtree(T_ORIGIN[0], T_ORIGIN[1], T_H0, T_ROOT_LEVEL, T_NROOT, T_NROOT, spacing)
    log(f"terrain quadtree: {len(V2)} verts {len(F)} tris ({time.time() - t:.1f}s)")
    t = time.time()
    cov = TF.land_cover(V2[:, 0], V2[:, 1])
    z = cov["z"].astype(np.float64)
    far = ~((V2[:, 0] > NEAR[0]) & (V2[:, 0] < NEAR[1]) & (V2[:, 1] > NEAR[2]) & (V2[:, 1] < NEAR[3]))
    if far.any():
        z[far] += TF.canopy_height(V2[far, 0], V2[far, 1])
    log(f"terrain heights+cover ({time.time() - t:.1f}s)")
    V = np.column_stack([V2, z])
    cen = V2[F].mean(1)
    near = (cen[:, 0] > NEAR[0]) & (cen[:, 0] < NEAR[1]) & (cen[:, 1] > NEAR[2]) & (cen[:, 1] < NEAR[3])
    cov_a = np.column_stack([cov["gravel"], cov["soil"], cov["mud"], cov["seagrass"]])
    cov_b = np.column_stack([cov["silt"], cov["scar"], cov["beach"], cov["canopy"]])
    cov_c = np.column_stack([cov["path"], cov["shore"], cov["fill"], np.zeros_like(cov["path"])])
    cov_d = np.column_stack([cov["groundcover"], cov["green"], cov["yard"], np.zeros_like(cov["path"])])
    bnd = TM.boundary_edges(F)
    ext = T_NROOT * T_H0 * (1 << T_ROOT_LEVEL)
    pb = V2[bnd.ravel()].reshape(-1, 2, 2)
    on_out = lambda p: ((np.abs(p[..., 0] - T_ORIGIN[0]) < 1e-3) | (np.abs(p[..., 0] - T_ORIGIN[0] - ext) < 1e-3)
                        | (np.abs(p[..., 1] - T_ORIGIN[1]) < 1e-3) | (np.abs(p[..., 1] - T_ORIGIN[1] - ext) < 1e-3))
    inner_bnd = int((~(on_out(pb[:, 0]) & on_out(pb[:, 1]))).sum())
    log(f"terrain boundary edges {len(bnd)}, interior cracks {inner_bnd} (must be 0)")
    mat = TS.terrain_material()
    objs = []
    for name, sel in (("Terrain_Near", near), ("Terrain_Far", ~near)):
        Vs, Fs, used = subset(V, F[sel])
        ob = make_mesh(name, Vs, Fs, coll)
        set_attr(ob.data, "cov_a", cov_a[used], "COLOR")
        set_attr(ob.data, "cov_b", cov_b[used], "COLOR")
        set_attr(ob.data, "cov_c", cov_c[used], "COLOR")
        set_attr(ob.data, "cov_d", cov_d[used], "COLOR")
        ob.data.materials.append(mat)
        objs.append(ob)
        log(f"{name}: {len(Vs)} verts, {len(Fs)} tris")
    return objs



# ============================================================================ boat wakes
def _wake_frame(w, x, y):
    th = math.radians(w["heading_deg"])
    fx, fy = math.cos(th), math.sin(th)
    dx, dy = x - w["x"], y - w["y"]
    return dx * fx + dy * fy, -dx * fy + dy * fx          # u forward, v to port


def wake_polys():
    """World-space footprint polygons (hull + Kelvin wedge + margin) for mesh refinement."""
    polys = []
    for w in WAKES:
        th = math.radians(w["heading_deg"])
        fx, fy = math.cos(th), math.sin(th)
        L, hb, hl = w["length"], 0.5 * w["beam"], 0.5 * w["hull_len"]
        tail = (L + 0.15 * w["hull_len"]) * math.tan(KELVIN) + hb + 4.0
        loc = [(hl + 2.5, -(hb + 2.5)), (hl + 2.5, hb + 2.5), (-L - 2.0, tail), (-L - 2.0, -tail)]
        polys.append([(w["x"] + u * fx - v * fy, w["y"] + u * fy + v * fx) for u, v in loc])
    return polys


def wake_dist(x, y):
    """Distance (m) outside the nearest wake footprint (0 inside); +inf without wakes."""
    d = np.full(np.shape(x), np.inf)
    for poly in wake_polys():
        d = np.minimum(d, np.maximum(-TF.poly_sd(x, y, poly), 0.0))
    return d


def wake_fields(x, y, h_local):
    """Returns (dz, damp, foam, aer): wake displacement, multiplier for the ambient waves,
    foam potential and aeration (0..1) at the water vertices."""
    dz = np.zeros_like(x)
    damp = np.ones_like(x)
    foam = np.zeros_like(x)
    aer = np.zeros_like(x)
    r2 = 1.0 / math.sqrt(2.0)
    for wi, w in enumerate(WAKES):
        u_all, v_all = _wake_frame(w, x, y)
        L, hb, hl = w["length"], 0.5 * w["beam"], 0.5 * w["hull_len"]
        sel = (u_all > -L - 12.0) & (u_all < hl + 10.0) & (np.abs(v_all) < (L + 12.0) * 0.42 + 8.0)
        if not sel.any():
            continue
        u, v, hs = u_all[sel], v_all[sel], h_local[sel]
        xs_, ys_ = x[sel], y[sel]
        nz = TF.fbm(xs_, ys_, 2.5, 2, 801 + wi)
        # ---- Kelvin pattern (stationary phase, two wave systems inside the 19.47 deg wedge)
        u0 = 0.15 * w["hull_len"]                    # wave source slightly forward of amidships
        X = u0 - u
        Xp = np.maximum(X, 0.05)
        Y = np.abs(v)
        tana = Y / Xp
        alpha = np.arctan(tana)
        disc = 1.0 - 8.0 * tana ** 2
        inside = disc > 0.0
        sq = np.sqrt(np.maximum(disc, 0.0))
        T1 = np.where(inside, 2.0 * tana / (1.0 + sq), r2)                     # transverse system
        T2 = np.where(inside, (1.0 + sq) / np.maximum(4.0 * tana, 1e-6), r2)   # divergent system
        r = np.hypot(Xp, Y)
        env_out = np.exp(-((alpha - KELVIN) / 0.02) ** 2)
        cusp = np.exp(-((KELVIN - alpha) / 0.075) ** 2)
        env_t = np.where(inside, 1.0, env_out)
        env_d = np.where(inside, 0.10 + 0.90 * cusp, env_out)      # divergent energy sits on the V arms
        decay = np.sqrt(6.0 / (6.0 + r))
        fade = (1.0 - sstep(0.7 * L, L, X)) * sstep(-0.5, 2.0, X)

        def system(lam_c, a_rel):
            lam_t = lam_c * 1.5                       # cusp waves: lambda = lambda_t * cos^2(35.26) = 2/3 lambda_t
            k0 = 2.0 * math.pi / lam_t
            out = np.zeros_like(X)
            ph2 = None
            for T, wt, env in ((T1, 0.30, env_t), (T2, 1.0, env_d)):
                ph = k0 * (Xp + Y * T) * np.sqrt(1.0 + T * T)
                lam = lam_t / (1.0 + T * T)
                aa = sstep(2.5 * hs, 4.5 * hs, lam) * sstep(0.12 * lam_c, 0.5 * lam_c, lam)   # short divergent waves carry little energy
                out += a_rel * wt * env * aa * (np.cos(ph) + 0.22 * np.cos(2.0 * ph))
                if wt == 1.0:
                    ph2 = (ph, aa)
            return out, ph2

        lam_c = WAKE_LAMBDA_HULL * w["hull_len"]
        h1, (ph_d, aa_d) = system(lam_c, 1.0)
        h2, _ = system(lam_c * WAKE_FEATHER[0], WAKE_FEATHER[1])
        hk = w["amp"] * decay * fade * (h1 + h2 * (1.0 - sstep(30.0, 70.0, r)))
        # ---- prop wash: churned strip 1.6-2.1 x beam wide directly astern
        Xt = -hl - u                                  # distance behind the transom
        half = hb * (0.8 + 0.25 * np.clip(Xt / L, 0.0, 1.0))
        wash = (1.0 - sstep(half - 0.5, half + 0.9, Y + 0.6 * nz)) * sstep(-0.4, 0.8, Xt) * (1.0 - sstep(0.5 * L, 0.97 * L, Xt))
        churn = 0.022 * TF.fbm(xs_, ys_, 1.1, 2, 811 + wi) * wash * (1.0 - sstep(0.0, 0.6 * L, Xt))
        aer_w = wash * np.clip(1.0 - Xt / (0.9 * L), 0.0, 1.0) ** 0.8
        foam_w = wash * np.clip(1.08 - Xt / (0.62 * L), 0.0, 1.0) ** 1.5 * (0.85 + 0.3 * nz)
        # breaking crests on the divergent arms close to the boat
        arm = np.where(inside, np.exp(-((KELVIN - alpha) / 0.12) ** 2), np.exp(-((alpha - KELVIN) / 0.035) ** 2))   # V-arm band
        crest = sstep(0.45, 0.92, np.cos(ph_d)) * arm * (1.0 - sstep(10.0, 48.0, r)) * sstep(0.0, 2.0, X)
        crest *= 0.75 + 0.5 * TF.fbm(xs_, ys_, 1.5, 2, 821 + wi)
        # ---- hull: flatten the water under the footprint, small bow bulge, side spray
        sd_h = TF.rbox_sd(u, v, -hl, hl, -hb, hb, 1.0) + 0.35 * np.maximum(u - (hl - 2.5), 0.0) * (np.abs(v) / hb)
        flat = 1.0 - sstep(-0.2, 1.4, sd_h)
        bulge = 0.05 * np.exp(-(sd_h / 0.6) ** 2) * sstep(-1.0, 2.0, u) * (1.0 - flat)
        side = (1.0 - sstep(0.0, 0.9 + 0.5 * (u > hl - 3.5) + 0.3 * nz, sd_h)) * (sd_h > -0.35)
        side *= 0.55 + 0.45 * sstep(hl - 3.5, hl - 1.5, u) + 0.3 * (u < -hl + 1.5)
        f = np.clip(np.maximum(np.maximum(foam_w, 0.8 * crest), side), 0.0, 1.0)
        aer_w = np.maximum(aer_w, 0.45 * arm * (1.0 - sstep(8.0, 55.0, r)) * sstep(0.0, 3.0, X))
        dmp = (1.0 - 0.75 * wash) * (1.0 - 0.95 * flat)
        dz[sel] += (hk * (1.0 - 0.6 * wash) + churn) * (1.0 - 0.95 * flat) + bulge
        damp[sel] *= dmp
        foam[sel] = np.maximum(foam[sel], f)
        aer[sel] = np.maximum(aer[sel], aer_w)
    return dz, damp, foam, aer

# ============================================================================ water
def water_spacing(bx0, by0, bx1, by1):
    d = TM.box_dist(bx0, by0, bx1, by1, HERO)
    w = W_HERO + W_GROWTH * d
    if WAKES:
        cx, cy = 0.5 * (bx0 + bx1), 0.5 * (by0 + by1)
        dw = np.maximum(wake_dist(cx, cy) - 0.71 * (bx1 - bx0), 0.0)
        w = np.minimum(w, W_H0 + WAKE_GROWTH * dw)
    return w


def wave_height(x, y, depth, shore_d, beach_w, h_local):
    rng = np.random.default_rng(WAVE_SEED)
    yy = y
    w_oc = 1.0 - sstep(-25.0, 15.0, yy)

    def train(n, lam_rng, p, rms, spread):
        lam = np.exp(rng.uniform(np.log(lam_rng[0]), np.log(lam_rng[1]), n))
        amp = lam ** p
        amp *= rms / math.sqrt(np.sum(amp ** 2) / 2.0)
        z = np.zeros_like(x)
        for i in range(n):
            ang = math.radians(WIND_TO + rng.normal(0.0, spread))
            k = 2 * math.pi / lam[i]
            ph = rng.uniform(0, 2 * math.pi)
            aa = sstep(2.5 * h_local, 4.5 * h_local, lam[i]) * sstep(0.01, 0.12 + 0.06 * lam[i], depth)
            z += amp[i] * aa * np.sin(k * (math.sin(ang) * x + math.cos(ang) * y) + ph)
        return z

    z_oc = train(OCEAN_N, OCEAN_LAMBDA, 1.2, OCEAN_RMS, 32.0)
    z_bay = train(BAY_N, BAY_LAMBDA, 1.0, BAY_RMS, BAY_SPREAD)
    z = w_oc * z_oc + (1 - w_oc) * z_bay + w_oc * 0.25 * z_bay
    # lapping wavelets: crests parallel to the shore, only in the last ~0.5 m of depth
    ph = 3.0 * TF.fbm(x, y, 25.0, 2, 501)
    win = sstep(0.0, 0.06, depth) * (1.0 - sstep(0.35, 0.8, depth))
    lap = LAP_AMP * win * (0.35 + 0.65 * beach_w) * (0.6 + 0.4 * TF.fbm(x, y, 9.0, 2, 502))
    aa = sstep(2.5 * h_local, 4.5 * h_local, LAP_LAMBDA)
    z += lap * aa * np.sin(2 * math.pi * shore_d / LAP_LAMBDA + ph)
    return z, w_oc


def build_water(coll, H):
    t = time.time()

    spacing = water_spacing

    def keep(bx0, by0, bx1, by1):
        k = np.ones(bx0.shape, bool)
        sm = (bx1 - bx0) <= 40.0
        sm &= (bx0 > TF.HMAP_EXTENT[0]) & (bx1 < TF.HMAP_EXTENT[1]) & (by0 > TF.HMAP_EXTENT[2]) & (by1 < TF.HMAP_EXTENT[3])
        idx = np.nonzero(sm)[0]
        lo = np.full(idx.size, np.inf)
        for fx, fy in ((0, 0), (1, 0), (0, 1), (1, 1), (0.5, 0.5)):
            px = bx0[idx] + fx * (bx1[idx] - bx0[idx])
            py = by0[idx] + fy * (by1[idx] - by0[idx])
            lo = np.minimum(lo, hmap_lookup(H, px, py)[0])
        # one-cell margin: also need the neighbours' corners; use a 1 m safety in height
        k[idx] = lo < W_LAND_CUT
        return k

    V2, F, _ = TM.build_quadtree(W_ORIGIN[0], W_ORIGIN[1], W_H0, W_ROOT_LEVEL, W_NROOT, W_NROOT, spacing, keep)
    log(f"water quadtree: {len(V2)} verts {len(F)} tris ({time.time() - t:.1f}s)")
    x, y = V2[:, 0], V2[:, 1]
    g = ground_at(H, x, y)
    nearw = (x > NEAR[0]) & (x < NEAR[1]) & (y > NEAR[2]) & (y < NEAR[3])
    depth0 = -g
    shore_d = np.zeros_like(x)
    beach_w = np.zeros_like(x)
    if nearw.any():
        c = TF.land_cover(x[nearw], y[nearw])
        shore_d[nearw] = c["shore_d"]
    beach_w = (sstep(-110, -85, x) * (1 - sstep(30, 48, x)) * (1 - sstep(-6, 6, y)) * (1 - sstep(1.2, 2.4, depth0)))
    # also the sandbar spit and the beach tip get lapping
    beach_w = np.maximum(beach_w, (1 - sstep(1.0, 2.0, depth0)) * sstep(30, 40, x) * (1 - sstep(115, 125, x)) * (1 - sstep(-10, 0, y)) * sstep(-60, -50, y))
    h_local = water_spacing(x, y, x, y)
    wz, w_oc = wave_height(x, y, depth0, shore_d, beach_w, h_local)
    wz = np.where(nearw | (h_local < 3.0), wz, 0.0)
    wdz, wdamp, wfoam, waer = wake_fields(x, y, h_local)
    wz = wz * wdamp + wdz
    log(f"wakes: {len(WAKES)}, verts in wake zone {(h_local < 0.25).sum()}, max wake dz {np.abs(wdz).max():.3f} m")
    depth = wz - g
    log(f"water heights/waves ({time.time() - t:.1f}s)")

    # ---- close the volume: walls on the outer square + floor fan
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    key = e[:, 0].astype(np.int64) * len(V2) + e[:, 1]
    rkey = e[:, 1].astype(np.int64) * len(V2) + e[:, 0]
    bnd = e[~np.isin(key, rkey)]
    X0, Y0 = W_ORIGIN
    X1, Y1 = X0 + W_NROOT * W_ROOT, Y0 + W_NROOT * W_ROOT
    pa, pb = V2[bnd[:, 0]], V2[bnd[:, 1]]
    eps = 1e-3

    def on_outer(p):
        return (np.abs(p[:, 0] - X0) < eps) | (np.abs(p[:, 0] - X1) < eps) | (np.abs(p[:, 1] - Y0) < eps) | (np.abs(p[:, 1] - Y1) < eps)

    outer = bnd[on_outer(pa) & on_outer(pb)]
    ring = np.unique(outer.ravel())
    nV = len(V2)
    low_id = np.full(nV, -1, np.int64)
    low_id[ring] = nV + np.arange(ring.size)
    centre_id = nV + ring.size
    Vt = np.column_stack([V2, wz])
    Vlow = np.column_stack([V2[ring], np.full(ring.size, W_FLOOR_Z)])
    Vall = np.vstack([Vt, Vlow, [[(X0 + X1) / 2, (Y0 + Y1) / 2, W_FLOOR_Z]]])
    a, b_ = outer[:, 0], outer[:, 1]
    al, bl = low_id[a], low_id[b_]
    walls = np.concatenate([np.stack([a, al, bl], 1), np.stack([a, bl, b_], 1)])
    floor = np.stack([np.full(len(outer), centre_id), bl, al], 1)
    Fall = np.vstack([F, walls, floor])
    mi = np.concatenate([np.zeros(len(F), np.int32), np.ones(len(walls) + len(floor), np.int32)])
    ob = make_mesh("Water", Vall, Fall, coll, mi)
    pad = np.zeros(len(Vall) - nV)
    set_attr(ob.data, "wdepth", np.concatenate([depth, pad + 60.0]))
    set_attr(ob.data, "wocean", np.concatenate([w_oc, pad + 1.0]))
    set_attr(ob.data, "wbeach", np.concatenate([beach_w, pad]))
    set_attr(ob.data, "wfoam", np.concatenate([wfoam, pad]))
    set_attr(ob.data, "waer", np.concatenate([waer, pad]))
    # open (non-outer) boundary edges are holes under dry land - report them
    log(f"Water: {len(Vall)} verts, {len(Fall)} tris; outer edges {len(outer)}, hole edges {len(bnd) - len(outer)}")
    return ob


# ============================================================================ wave slope tile
def make_slope_image(N=512, L=8.0, U=3.0, seed=11):
    g = 9.81
    k1 = 2 * np.pi * np.fft.fftfreq(N, d=L / N)
    KX, KY = np.meshgrid(k1, k1)
    K = np.hypot(KX, KY)
    K[0, 0] = 1e-6
    Lw = U * U / g
    cosw = KX / K
    P = np.exp(-1.0 / (K * Lw) ** 2) / K ** 4 * (0.25 + 0.75 * cosw ** 2) * np.exp(-(K * (2.5 * L / N)) ** 2)
    P[0, 0] = 0.0
    rng = np.random.default_rng(seed)
    hk = (rng.normal(size=K.shape) + 1j * rng.normal(size=K.shape)) * np.sqrt(P / 2)
    sx = np.real(np.fft.ifft2(1j * KX * hk))
    sy = np.real(np.fft.ifft2(1j * KY * hk))
    h = np.real(np.fft.ifft2(hk))
    s = math.sqrt(np.mean(sx ** 2 + sy ** 2) / 2)
    sx, sy = sx / s, sy / s
    h = h / h.std()
    px = np.stack([sx, sy, h, np.ones_like(h)], -1).astype(np.float32)
    np.save(common.TEXTURES / "water_slopes.npy", px[..., :3])      # reference copy (sx, sy, h)
    path = common.TEXTURES / "water_slopes.exr"
    # write the EXR through a scratch image, then load it as a normal file image and pack it
    tmp = bpy.data.images.new("T_WaterSlopes_tmp", N, N, alpha=True, float_buffer=True)
    tmp.colorspace_settings.name = "Non-Color"
    tmp.pixels.foreach_set(px.ravel())
    tmp.update()
    sc = bpy.context.scene
    ims = sc.render.image_settings
    old = (ims.file_format, ims.color_depth, ims.color_mode)
    ims.file_format = "OPEN_EXR"
    ims.color_depth = "32"
    ims.color_mode = "RGBA"
    tmp.save_render(str(path), scene=sc)
    ims.file_format, ims.color_depth, ims.color_mode = old
    bpy.data.images.remove(tmp)
    img = bpy.data.images.load(str(path))
    img.name = "T_WaterSlopes"
    img.colorspace_settings.name = "Non-Color"
    img.pack()
    chk = np.empty(N * N * 4, np.float32)
    img.pixels.foreach_get(chk)
    chk = chk.reshape(-1, 4)
    log("slope image check: std", chk.std(0).round(3), "max err", float(np.abs(chk[:, :3] - px.reshape(-1, 4)[:, :3]).max()))
    if chk[:, 0].std() < 0.5:
        raise RuntimeError("water slope image is blank")
    return img


# ============================================================================ previews
def render_views():
    common.setup_preview("day", ground=False)
    sc = bpy.context.scene
    sc.cycles.transparent_max_bounces = 16
    sc.cycles.volume_bounces = 0
    times = {}
    order = ["top", "aerial", "beach", "dock", "under", "land", "wake", "waketop", "golden", "golden2"]
    proxies = []
    if WAKES and (not VIEWS or any(v.startswith("wake") for v in VIEWS)):
        proxies = boat_proxies()
    for v in order:
        if VIEWS and v not in VIEWS:
            continue
        for o in proxies:
            o.hide_render = not v.startswith("wake")
        name, loc, tgt, lens = CAMERAS[v]
        if v.startswith("golden"):
            common.setup_preview("golden", ground=False)
            sc.cycles.transparent_max_bounces = 16
        cam = common.add_camera(name, loc, tgt, lens)
        cam.data.clip_end = 100000.0
        times[v] = common.render_preview(common.PREVIEWS / f"terrain_{v}.png", (960, 540), SAMPLES)
        if v.startswith("golden"):
            common.setup_preview("day", ground=False)
    log("RENDER_TIMES", {k: round(t, 1) for k, t in times.items()})
    for o in proxies:                      # preview-only stand-ins, never saved
        me = o.data
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(me)
    return times


def boat_proxies():
    """White box stand-ins for the boats (7.6 x 2.6 m, 0.4 m draft) - previews only."""
    obs = []
    mat = bpy.data.materials.new("TMP_BoatProxy")
    mat.use_nodes = True
    bs = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bs.inputs["Base Color"].default_value = (0.8, 0.8, 0.78, 1)
    for i, w in enumerate(WAKES):
        hl, hb = 0.5 * w["hull_len"], 0.5 * w["beam"]
        loc = [(-hl, -hb), (hl - 2.0, -hb), (hl, 0.0), (hl - 2.0, hb), (-hl, hb)]
        V = [(u, v, -0.4) for u, v in loc] + [(u, v, 0.7) for u, v in loc]
        n = len(loc)
        F = [list(range(n))[::-1], list(range(n, 2 * n))] + [[k, (k + 1) % n, n + (k + 1) % n, n + k] for k in range(n)]
        me = bpy.data.meshes.new(f"TMP_BoatProxy_{i}")
        me.from_pydata(V, [], F)
        me.materials.append(mat)
        ob = bpy.data.objects.new(f"TMP_BoatProxy_{i}", me)
        ob.location = (w["x"], w["y"], 0.0)
        ob.rotation_euler = (0.0, 0.0, math.radians(w["heading_deg"]))
        bpy.context.scene.collection.objects.link(ob)
        obs.append(ob)
    return obs


# ============================================================================ main
def main():
    t0 = time.time()
    common.reset_scene()
    common.enable_gpu()
    terr = common.new_collection("AST_Terrain")
    wat = common.new_collection("AST_Water")
    H = build_heightmap()
    tobjs = build_terrain(terr)
    TS.water_volume_group()
    slope = make_slope_image()
    w = build_water(wat, H)
    w.data.materials.append(TS.water_material(slope))
    w.data.materials.append(TS.water_floor_material())
    for a in ARGS:
        if a.startswith("--hide="):
            for nm in a.split("=", 1)[1].split(","):
                for o in bpy.data.objects:
                    if o.name.lower().startswith(nm.lower()):
                        o.hide_render = True
    ntri = sum(len(o.data.polygons) for o in tobjs)
    log(f"TERRAIN_TRIS {ntri}  WATER_TRIS {len(w.data.polygons)}  build {time.time() - t0:.1f}s")
    if not NO_RENDER:
        render_views()
    if not NO_SAVE:
        # write to a temp name, then atomically replace (terrain.blend stays loadable for other agents)
        tmp = common.ASSETS / "terrain_tmp_build.blend"
        common.save_blend(tmp)
        os.replace(tmp, common.ASSETS / "terrain.blend")
        log("replaced assets/terrain.blend")
    log(f"done in {time.time() - t0:.1f}s")


try:
    main()
except Exception:
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
