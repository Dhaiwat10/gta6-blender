"""Vegetation core: numpy mesh accumulator, tubes, leaf templates, noise,
space colonisation and node-building helpers. Used by build_vegetation.py.
"""
import math

import bpy
import numpy as np
from mathutils.kdtree import KDTree

UP = np.array([0.0, 0.0, 1.0])


# ============================================================================ noise
def _hash(ix, iy, iz, seed):
    h = (ix.astype(np.uint64) * np.uint64(73856093)) ^ (iy.astype(np.uint64) * np.uint64(19349663)) \
        ^ (iz.astype(np.uint64) * np.uint64(83492791)) ^ np.uint64((seed * 2654435761) & 0xFFFFFFFF)
    h = (h ^ (h >> np.uint64(13))) * np.uint64(1274126177)
    h = h ^ (h >> np.uint64(16))
    return (h & np.uint64(0xFFFFFF)).astype(np.float64) / float(0xFFFFFF)


def vnoise(p, seed=0):
    """3D value noise, p (N,3) -> (N,) in [-1, 1]."""
    p = np.atleast_2d(np.asarray(p, np.float64))
    i = np.floor(p).astype(np.int64)
    f = p - i
    u = f * f * (3.0 - 2.0 * f)
    ix, iy, iz = i[:, 0], i[:, 1], i[:, 2]
    c = {}
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                c[dx, dy, dz] = _hash(ix + dx, iy + dy, iz + dz, seed)
    ux, uy, uz = u[:, 0], u[:, 1], u[:, 2]
    x00 = c[0, 0, 0] + ux * (c[1, 0, 0] - c[0, 0, 0])
    x10 = c[0, 1, 0] + ux * (c[1, 1, 0] - c[0, 1, 0])
    x01 = c[0, 0, 1] + ux * (c[1, 0, 1] - c[0, 0, 1])
    x11 = c[0, 1, 1] + ux * (c[1, 1, 1] - c[0, 1, 1])
    y0 = x00 + uy * (x10 - x00)
    y1 = x01 + uy * (x11 - x01)
    return 2.0 * (y0 + uz * (y1 - y0)) - 1.0


def fbm(p, octaves=4, lac=2.03, gain=0.5, seed=0):
    p = np.atleast_2d(np.asarray(p, np.float64))
    amp, tot, norm = 1.0, 0.0, 0.0
    for o in range(octaves):
        tot = tot + amp * vnoise(p * (lac ** o), seed + 17 * o)
        norm += amp
        amp *= gain
    return tot / norm


def normalize(v, axis=-1):
    v = np.asarray(v, np.float64)
    n = np.linalg.norm(v, axis=axis, keepdims=True)
    return v / np.maximum(n, 1e-12)


def perp_basis(d):
    """For unit vectors d (N,3) return two unit vectors perpendicular to d."""
    d = np.atleast_2d(d)
    ref = np.where(np.abs(d[:, 2:3]) < 0.9, UP[None, :], np.array([[1.0, 0, 0]]))
    a = normalize(np.cross(d, ref))
    b = np.cross(d, a)
    return a, b


def rotate_about(v, axis, ang):
    """Rodrigues rotation of vectors v (N,3) about unit axes (N,3) by angles (N,)."""
    v = np.atleast_2d(v); axis = np.atleast_2d(axis)
    ang = np.asarray(ang, np.float64).reshape(-1, 1)
    c, s = np.cos(ang), np.sin(ang)
    return v * c + np.cross(axis, v) * s + axis * np.sum(axis * v, axis=1, keepdims=True) * (1 - c)


# ============================================================================ mesh accumulator
class MeshAcc:
    """Accumulates geometry as numpy blocks and builds one Blender mesh with
    material indices and point-domain float / vector attributes."""

    def __init__(self):
        self.verts, self.faces, self.mats = [], [], []
        self.nv = 0
        self.attrs = {}   # name -> [dim, list of (offset, array)]

    def add(self, verts, faces, mat=0, **attrs):
        verts = np.asarray(verts, np.float64).reshape(-1, 3)
        faces = np.asarray(faces, np.int64)
        if faces.ndim == 1:
            faces = faces.reshape(1, -1)
        off = self.nv
        n = len(verts)
        self.verts.append(verts)
        self.faces.append(faces + off)
        self.mats.append(np.full(len(faces), mat, np.int32) if np.isscalar(mat) else np.asarray(mat, np.int32))
        for k, v in attrs.items():
            v = np.asarray(v, np.float64)
            if v.ndim == 0 or (v.ndim == 1 and len(v) == 3 and n != 3 and k.endswith("_v")):
                v = np.broadcast_to(v, (n,) + v.shape).copy()
            elif v.ndim == 1 and len(v) != n:
                raise ValueError(f"attr {k}: len {len(v)} != {n}")
            dim = 1 if v.ndim == 1 else v.shape[1]
            entry = self.attrs.setdefault(k, [dim, []])
            entry[1].append((off, v))
        self.nv += n
        return off

    def tri_count(self):
        return int(sum(len(f) * (f.shape[1] - 2) for f in self.faces))

    def build(self, name, coll, materials, smooth=True):
        V = np.concatenate(self.verts) if self.verts else np.zeros((0, 3))
        loops, starts, mats = [], [], []
        pos = 0
        for f, m in zip(self.faces, self.mats):
            if len(f) == 0:
                continue
            k = f.shape[1]
            loops.append(f.ravel())
            starts.append(pos + np.arange(len(f)) * k)
            pos += len(f) * k
            mats.append(m)
        L = np.concatenate(loops).astype(np.int32)
        S = np.concatenate(starts).astype(np.int32)
        M = np.concatenate(mats).astype(np.int32)
        me = bpy.data.meshes.new(name)
        me.vertices.add(len(V))
        me.vertices.foreach_set("co", V.astype(np.float32).ravel())
        me.loops.add(len(L))
        me.loops.foreach_set("vertex_index", L)
        me.polygons.add(len(S))
        me.polygons.foreach_set("loop_start", S)
        me.update(calc_edges=True)
        me.polygons.foreach_set("material_index", M)
        for mat in materials:
            me.materials.append(mat)
        for k, (dim, blocks) in self.attrs.items():
            arr = np.zeros((len(V), dim) if dim > 1 else len(V), np.float32)
            for off, v in blocks:
                arr[off:off + len(v)] = v
            if dim == 1:
                a = me.attributes.new(k, "FLOAT", "POINT")
                a.data.foreach_set("value", arr.ravel())
            elif dim == 3:
                a = me.attributes.new(k, "FLOAT_VECTOR", "POINT")
                a.data.foreach_set("vector", arr.ravel())
            elif dim == 2:
                a = me.attributes.new(k, "FLOAT2", "POINT")
                a.data.foreach_set("vector", arr.ravel())
        me.validate(clean_customdata=False)
        if smooth:
            me.shade_smooth()
        obj = bpy.data.objects.new(name, me)
        coll.objects.link(obj)
        return obj


# ============================================================================ tubes
def tube(acc, pts, radii, sides, mat=0, cap=False, rand_twist=0.0, **attrs):
    """Generalised cylinder along polyline pts (n,3) with radii (n,).
    Parallel-transport frames, outward normals. Extra per-vertex attrs are
    scalars (broadcast) or (n,) arrays along the path. Returns tri count."""
    pts = np.asarray(pts, np.float64)
    radii = np.asarray(radii, np.float64)
    n = len(pts)
    if n < 2:
        return 0
    T = np.zeros_like(pts)
    T[1:-1] = pts[2:] - pts[:-2]
    T[0] = pts[1] - pts[0]
    T[-1] = pts[-1] - pts[-2]
    T = normalize(T)
    N = np.zeros_like(pts)
    a, _ = perp_basis(T[0:1])
    N[0] = a[0]
    for i in range(1, n):
        v = N[i - 1] - T[i] * np.dot(N[i - 1], T[i])
        ln = np.linalg.norm(v)
        if ln < 1e-8:
            v, _ = perp_basis(T[i:i + 1]); v = v[0]; ln = 1.0
        N[i] = v / ln
    B = np.cross(T, N)
    ang = 2 * np.pi * np.arange(sides) / sides + rand_twist
    ca, sa = np.cos(ang), np.sin(ang)
    ring = pts[:, None, :] + radii[:, None, None] * (ca[None, :, None] * N[:, None, :] + sa[None, :, None] * B[:, None, :])
    V = ring.reshape(-1, 3)
    i = np.arange(n - 1)[:, None]
    j = np.arange(sides)[None, :]
    jn = (j + 1) % sides
    a0 = i * sides + j; a1 = i * sides + jn; a2 = (i + 1) * sides + jn; a3 = (i + 1) * sides + j
    F = np.stack([a0, a1, a2, a3], -1).reshape(-1, 4)
    if cap:
        V = np.vstack([V, pts[-1:] + T[-1:] * radii[-1] * 0.5])
        c = len(V) - 1
        last = (n - 1) * sides
        capf = np.stack([last + np.arange(sides), last + (np.arange(sides) + 1) % sides, np.full(sides, c)], -1)
        # pad tris to quads is not needed: add separately
    vat = {}
    for k, v in attrs.items():
        v = np.asarray(v, np.float64)
        if v.ndim == 0:
            vv = np.full(len(V), float(v))
        else:
            vv = np.repeat(v, sides)
            if cap:
                vv = np.append(vv, v[-1])
        vat[k] = vv
    if cap:
        off = acc.add(V, F, mat, **vat)
        acc.faces.append(capf + off)
        acc.mats.append(np.full(len(capf), mat, np.int32))
        return len(F) * 2 + sides
    acc.add(V, F, mat, **vat)
    return len(F) * 2


def bezier(p0, p1, p2, p3, n):
    t = np.linspace(0, 1, n)[:, None]
    return ((1 - t) ** 3) * p0 + 3 * ((1 - t) ** 2) * t * p1 + 3 * (1 - t) * t * t * p2 + (t ** 3) * p3


def resample(pts, step):
    """Resample a polyline to roughly uniform spacing."""
    pts = np.asarray(pts, np.float64)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    n = max(2, int(math.ceil(s[-1] / step)) + 1)
    t = np.linspace(0, s[-1], n)
    return np.stack([np.interp(t, s, pts[:, k]) for k in range(3)], -1)


# ============================================================================ leaves
def leaf_template(stations=((0.3, 0.42), (0.7, 0.40)), fold=0.12, curl=0.10, bend=0.0, cup=0.0):
    """Unit-length leaf: base at origin, length along +y, width along x,
    upper surface +z. `stations` are (t, half-width) of interior cross
    sections (3 verts each: left, midrib, right). Fold raises the edges (V),
    curl droops toward the tip, bend curves sideways, cup curls the margins
    down (convex). Returns verts (n,3), tris (m,3), uv (n,2) (u across -1..1, v along 0..1)."""
    verts, uv = [(0.0, 0.0, 0.0)], [(0.0, 0.0)]
    for t, hw in stations:
        for side in (-1, 0, 1):
            x = side * hw
            verts.append((x, t, 0.0)); uv.append((float(side), t))
    verts.append((0.0, 1.0, 0.0)); uv.append((0.0, 1.0))
    V = np.array(verts, np.float64); UV = np.array(uv, np.float64)
    # shape
    ax = np.abs(V[:, 0])
    V[:, 2] += fold * ax - cup * ax * ax * 4
    V[:, 2] -= curl * V[:, 1] ** 2
    V[:, 0] += bend * V[:, 1] ** 2
    ns = len(stations)
    tris = []
    L = lambda k: 1 + 3 * k
    M = lambda k: 2 + 3 * k
    R = lambda k: 3 + 3 * k
    tip = 1 + 3 * ns
    tris += [(0, M(0), L(0)), (0, R(0), M(0))]
    for k in range(ns - 1):
        tris += [(L(k), M(k), M(k + 1)), (L(k), M(k + 1), L(k + 1)),
                 (M(k), R(k), R(k + 1)), (M(k), R(k + 1), M(k + 1))]
    tris += [(L(ns - 1), M(ns - 1), tip), (M(ns - 1), R(ns - 1), tip)]
    return V, np.array(tris, np.int64), UV


def leaf_template6(t1=0.35, w1=0.21, t2=0.74, w2=0.17, fold=0.12, curl=0.10, bend=0.0):
    """6-triangle leaf (hexagonal outline, folded at the midrib in the lower half)."""
    V = np.array([(0, 0, 0), (-w1, t1, 0), (0, t1, 0), (w1, t1, 0), (-w2, t2, 0), (w2, t2, 0), (0, 1, 0)], np.float64)
    UV = np.array([(0, 0), (-1, t1), (0, t1), (1, t1), (-1, t2), (1, t2), (0, 1)], np.float64)
    ax = np.abs(V[:, 0])
    V[:, 2] += fold * ax
    V[:, 2] -= curl * V[:, 1] ** 2
    V[:, 0] += bend * V[:, 1] ** 2
    T = np.array([(0, 2, 1), (0, 3, 2), (1, 2, 4), (2, 6, 4), (2, 5, 6), (2, 3, 5)], np.int64)
    return V, T, UV


def leaf_template4(t1=0.30, w1=0.22, t2=0.74, w2=0.17, curl=0.12, twist=0.06, bend=0.0):
    """4-triangle leaf (hexagonal outline, no midrib vertex): curled along its
    length and slightly twisted (one side up) instead of folded."""
    V = np.array([(0, 0, 0), (-w1, t1, 0), (w1, t1, 0), (-w2, t2, 0), (w2, t2, 0), (0, 1, 0)], np.float64)
    UV = np.array([(0, 0), (-1, t1), (1, t1), (-1, t2), (1, t2), (0, 1)], np.float64)
    V[:, 2] -= curl * V[:, 1] ** 2
    V[:, 2] += twist * V[:, 0] * V[:, 1] * 4
    V[:, 0] += bend * V[:, 1] ** 2
    T = np.array([(0, 2, 1), (1, 2, 4), (1, 4, 3), (3, 4, 5)], np.int64)
    return V, T, UV


def leaf_template4f(t1=0.30, w1=0.22, t2=0.72, w2=0.17, fold=0.14, curl=0.10, bend=0.0):
    """4-triangle leaf: hexagonal outline with the midrib (base->tip) as a fold edge."""
    V = np.array([(0, 0, 0), (-w1, t1, 0), (-w2, t2, 0), (0, 1, 0), (w2, t2, 0), (w1, t1, 0)], np.float64)
    UV = np.array([(0, 0), (-1, t1), (-1, t2), (0, 1), (1, t2), (1, t1)], np.float64)
    V[:, 2] += fold * np.abs(V[:, 0])
    V[:, 2] -= curl * V[:, 1] ** 2
    V[:, 0] += bend * V[:, 1] ** 2
    T = np.array([(0, 2, 1), (0, 3, 2), (0, 4, 3), (0, 5, 4)], np.int64)
    return V, T, UV


def leaf_template2f(t=0.48, w=0.25, fold=0.16, curl=0.10, bend=0.0):
    """2-triangle leaf: diamond outline folded along the midrib (bulk canopy leaves)."""
    V = np.array([(0, 0, 0), (-w, t, 0), (0, 1, 0), (w, t, 0)], np.float64)
    UV = np.array([(0, 0), (-1, t), (0, 1), (1, t)], np.float64)
    V[:, 2] += fold * np.abs(V[:, 0])
    V[:, 2] -= curl * V[:, 1] ** 2
    V[:, 0] += bend * V[:, 1] ** 2
    T = np.array([(0, 2, 1), (0, 3, 2)], np.int64)
    return V, T, UV


def mesh_neighbors_mean(vals, F, nv):
    """Mean of per-vertex values over mesh neighbours (edges of triangles F)."""
    E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    E = np.concatenate([E, E[:, ::-1]])
    s = np.zeros((nv,) + vals.shape[1:])
    c = np.zeros(nv)
    np.add.at(s, E[:, 0], vals[E[:, 1]])
    np.add.at(c, E[:, 0], 1)
    return s / np.maximum(c, 1).reshape((-1,) + (1,) * (vals.ndim - 1))


def cones(acc, A, B, r, mat=0, **attrs):
    """Batch of thin 3-sided cones from A (N,3) to B (N,3) with base radius r (N,):
    3 tris each - for the finest twigs. Per-cone attrs (N,) copied to verts."""
    A = np.atleast_2d(A); B = np.atleast_2d(B)
    N = len(A)
    if N == 0:
        return 0
    d = normalize(B - A)
    a, b = perp_basis(d)
    r = np.asarray(r, np.float64).reshape(-1, 1)
    V = np.empty((N, 4, 3))
    for k in range(3):
        ang = 2 * np.pi * k / 3
        V[:, k] = A + r * (np.cos(ang) * a + np.sin(ang) * b)
    V[:, 3] = B
    F0 = np.array([(0, 1, 3), (1, 2, 3), (2, 0, 3)])
    F = (F0[None] + (np.arange(N) * 4)[:, None, None]).reshape(-1, 3)
    vat = {k: np.repeat(np.asarray(v, np.float64), 4) for k, v in attrs.items()}
    acc.add(V.reshape(-1, 3), F, mat, **vat)
    return len(F)


def icosphere(subdiv=1):
    t = (1 + 5 ** 0.5) / 2
    V = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
         (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    F = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
         (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
         (8, 6, 7), (9, 8, 1)]
    V = [np.array(v, float) / np.linalg.norm(v) for v in V]
    for _ in range(subdiv):
        cache = {}
        def mid(a, b):
            k = (min(a, b), max(a, b))
            if k not in cache:
                m = V[a] + V[b]
                V.append(m / np.linalg.norm(m))
                cache[k] = len(V) - 1
            return cache[k]
        nf = []
        for a, b, c in F:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        F = nf
    return np.array(V), np.array(F, np.int64)


def disc_leaf_template(n=12, notch=0.12, cup=0.10, wave=0.03, seed=0, aspect=1.0):
    """Round leaf (sea grape / railroad vine): centre + rim fan. Base (petiole
    attachment) at origin, blade centred at (0, 0.5). Returns verts, tris, uv."""
    rng = np.random.default_rng(seed)
    ang = np.linspace(-np.pi / 2, 1.5 * np.pi, n, endpoint=False)  # start at the base (-y)
    r = 0.5 * np.ones(n)
    # heart-shaped notch at the base
    r *= 1.0 - notch * np.exp(-((ang + np.pi / 2) / 0.35) ** 2)
    x = r * np.cos(ang) * aspect
    y = 0.5 + r * np.sin(ang)
    z = -cup * (x ** 2 + (y - 0.5) ** 2) * 4 + wave * np.sin(ang * 5 + rng.uniform(0, 6))
    V = np.vstack([[0, 0.5, 0.02], np.stack([x, y, z], -1)])
    UV = np.vstack([[0, 0.5], np.stack([x / 0.5, y], -1)])
    tris = [(0, 1 + k, 1 + (k + 1) % n) for k in range(n)]
    return V, np.array(tris, np.int64), UV


def place_leaves(acc, tmpl, pos, d, nrm, length, width_scale=None, mat=1, **attrs):
    """Instance a leaf template at positions pos (N,3): blade axis d (N,3),
    desired upper-surface normal nrm (N,3) (orthogonalised against d),
    length (N,). Per-leaf attrs (N,) or (N,k) are copied to every vertex.
    Adds point attribute 'leafuv'. Returns tri count."""
    V0, F0, UV0 = tmpl
    N = len(pos)
    if N == 0:
        return 0
    d = normalize(d)
    n = normalize(nrm - d * np.sum(nrm * d, 1, keepdims=True))
    x = np.cross(d, n)
    ws = np.ones(N) if width_scale is None else np.asarray(width_scale)
    L = np.asarray(length, np.float64).reshape(-1, 1, 1)
    loc = V0[None, :, :]
    W = (loc[..., 0:1] * ws[:, None, None] * x[:, None, :] + loc[..., 1:2] * d[:, None, :] + loc[..., 2:3] * n[:, None, :]) * L
    W = W + pos[:, None, :]
    nv = len(V0)
    F = (F0[None, :, :] + (np.arange(N) * nv)[:, None, None]).reshape(-1, 3)
    vat = {"leafuv": np.tile(np.column_stack([UV0, np.zeros(nv)]), (N, 1))}
    for k, v in attrs.items():
        v = np.asarray(v, np.float64)
        vat[k] = np.repeat(v, nv, axis=0)
    acc.add(W.reshape(-1, 3), F, mat, **vat)
    return len(F)


# ============================================================================ space colonisation
class Tree:
    def __init__(self):
        self.pos = []      # list of np arrays
        self.parent = []   # parent index or -1
        self.radius = None

    def add(self, p, parent):
        self.pos.append(np.asarray(p, np.float64))
        self.parent.append(parent)
        return len(self.pos) - 1

    def finalize(self, tip_r=0.004, exp=2.3, max_r=None, stem_ids=()):
        P = np.array(self.pos)
        par = np.array(self.parent)
        n = len(P)
        children = [[] for _ in range(n)]
        for i, p in enumerate(par):
            if p >= 0:
                children[p].append(i)
        self.children = children
        r = np.full(n, tip_r)
        order = np.argsort(-self.depth_array(par))  # deepest first
        acc = np.zeros(n)
        for i in order:
            if not children[i]:
                acc[i] = tip_r ** exp
            else:
                acc[i] = sum(acc[c] for c in children[i])
        r = acc ** (1.0 / exp)
        if max_r is not None:
            r = np.minimum(r, max_r)
        self.radius = r
        self.P = P
        self.par = par
        return r

    def depth_array(self, par):
        d = np.zeros(len(par), np.int64)
        for i, p in enumerate(par):
            d[i] = 0 if p < 0 else d[p] + 1
        return d

    def limbs(self):
        """Decompose into limbs: each limb is a list of node ids starting at the
        branching parent (so tubes connect) and following the thickest child."""
        out = []
        roots = [i for i, p in enumerate(self.par) if p < 0]
        stack = [(r, None) for r in roots]
        while stack:
            start, attach = stack.pop()
            limb = [attach] if attach is not None else []
            cur = start
            while True:
                limb.append(cur)
                ch = self.children[cur]
                if not ch:
                    break
                ch = sorted(ch, key=lambda c: -self.radius[c])
                for c in ch[1:]:
                    stack.append((c, cur))
                cur = ch[0]
            out.append(limb)
        return out


def space_colonize(tree, attr, grow_ok, D=0.16, di=1.4, dk=0.28, iters=120, tropism=(0, 0, 0.0),
                   jitter=0.0, rng=None):
    """Grow `tree` toward attraction points attr (M,3). grow_ok(pos)->bool
    decides which existing nodes may sprout. Mutates tree."""
    rng = rng or np.random.default_rng(0)
    attr = np.asarray(attr, np.float64)
    alive = np.ones(len(attr), bool)
    trop = np.asarray(tropism, np.float64)
    eligible = [i for i, p in enumerate(tree.pos) if grow_ok(p)]
    for it in range(iters):
        if not alive.any() or not eligible:
            break
        kd = KDTree(len(eligible))
        for k, i in enumerate(eligible):
            kd.insert(tree.pos[i], k)
        kd.balance()
        pull = {}
        for a in np.nonzero(alive)[0]:
            co, k, dist = kd.find(attr[a])
            if dist < dk:
                alive[a] = False
                continue
            if dist > di:
                continue
            i = eligible[k]
            v = (attr[a] - tree.pos[i]) / dist
            pull.setdefault(i, []).append(v)
        if not pull:
            break
        new = []
        kda = KDTree(len(tree.pos))
        for k2, p2 in enumerate(tree.pos):
            kda.insert(p2, k2)
        kda.balance()
        for i, vs in pull.items():
            v = np.sum(vs, 0)
            ln = np.linalg.norm(v)
            if ln < 1e-3:
                continue
            v = v / ln + trop
            if jitter:
                v = v + rng.normal(0, jitter, 3)
            v = v / np.linalg.norm(v)
            p = tree.pos[i] + v * D
            # guard against the classic SC knot: never place a node on top of another one
            if kda.find(p)[2] < D * 0.45 or any(np.linalg.norm(tree.pos[q] - p) < D * 0.45 for q in new[-20:]):
                continue
            j = tree.add(p, i)
            new.append(j)
        if not new:
            break
        eligible.extend(new)
        # kill points reached by new nodes
        kd2 = KDTree(len(new))
        for k, j in enumerate(new):
            kd2.insert(tree.pos[j], k)
        kd2.balance()
        for a in np.nonzero(alive)[0]:
            if kd2.find_range(attr[a], dk):
                alive[a] = False
    return tree


def tube_tree(acc, tree, mat=0, min_r=0.0012, simplify=True, sides_fn=None, rng=None, **const_attrs):
    """Tubes for every limb of a finalized Tree. Returns tri count."""
    rng = rng or np.random.default_rng(1)
    tris = 0
    sides_fn = sides_fn or (lambda r: 8 if r > 0.05 else 6 if r > 0.022 else 5 if r > 0.012 else 4 if r > 0.0065 else 3)
    for limb in tree.limbs():
        ids = np.array(limb)
        P = tree.P[ids]
        R = tree.radius[ids].copy()
        if len(ids) >= 2 and limb[0] is not None and tree.par[limb[1]] == limb[0] and len(ids) > 1:
            # first node is the attach point on the parent: keep child radius there
            R[0] = R[1]
        if R.max() < min_r:
            continue
        if simplify and len(P) > 3:
            keep = [0]
            for k in range(1, len(P) - 1):
                a = P[k] - P[keep[-1]]; b = P[k + 1] - P[k]
                cosang = np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9)
                thr = 0.985 if R[k] > 0.015 else 0.94
                if cosang < thr or np.linalg.norm(P[k] - P[keep[-1]]) > 0.6:
                    keep.append(k)
            keep.append(len(P) - 1)
            P = P[keep]; R = R[keep]
        R[-1] *= 0.6
        tris += tube(acc, P, R, sides_fn(R.max()), mat, rand_twist=rng.uniform(0, 6.28),
                     wood_rand=rng.uniform(), **const_attrs)
    return tris


# ============================================================================ node helpers
class NB:
    """Tiny node-tree builder."""

    def __init__(self, mat):
        self.nt = mat.node_tree
        self.nodes = self.nt.nodes
        self.links = self.nt.links
        self.x = -1400

    def clear(self):
        for n in list(self.nodes):
            self.nodes.remove(n)

    def n(self, typ, loc=None, **props):
        node = self.nodes.new(typ)
        for k, v in props.items():
            setattr(node, k, v)
        if loc:
            node.location = loc
        return node

    def L(self, a, b):
        self.links.new(a, b)

    def v(self, sock, val):
        if isinstance(val, bpy.types.NodeSocket):
            self.links.new(val, sock)
        else:
            if sock.type == "RGBA" and len(val) == 3:
                val = (*val, 1.0)
            sock.default_value = val

    def attr(self, name, loc=None):
        a = self.n("ShaderNodeAttribute", loc)
        a.attribute_type = "GEOMETRY"
        a.attribute_name = name
        return a

    def math(self, op, a, b=None, loc=None, clamp=False):
        m = self.n("ShaderNodeMath", loc, operation=op)
        m.use_clamp = clamp
        self.v(m.inputs[0], a)
        if b is not None:
            self.v(m.inputs[1], b)
        return m.outputs[0]

    def mix(self, fac, a, b, blend="MIX", loc=None):
        m = self.n("ShaderNodeMix", loc)
        m.data_type = "RGBA"
        m.blend_type = blend
        self.v(m.inputs["Factor"], fac)
        self.v(m.inputs[6], a)   # A (color)
        self.v(m.inputs[7], b)   # B (color)
        return m.outputs[2]

    def ramp(self, fac, stops, interp="LINEAR", loc=None):
        r = self.n("ShaderNodeValToRGB", loc)
        cr = r.color_ramp
        cr.interpolation = interp
        while len(cr.elements) < len(stops):
            cr.elements.new(0.5)
        for el, (p, c) in zip(cr.elements, stops):
            el.position = p
            el.color = (*c, 1.0) if len(c) == 3 else c
        self.v(r.inputs[0], fac)
        return r.outputs[0]


def srgb(r, g, b):
    """sRGB 0-255 -> linear tuple."""
    def f(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b))
