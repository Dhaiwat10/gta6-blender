"""Geometry helpers for build_highway.py (headless Blender 5.3).

Everything is built in world coordinates with object origin at (0,0,0) and scale 1, so the
shared object-space materials project in metres.
"""
import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

import common


# --------------------------------------------------------------------------- mesh builder
class MB:
    """Accumulates verts/faces, per-point float attributes, per-face vector attributes
    (written to the CORNER domain) and per-face material indices, then makes one object."""

    def __init__(self):
        self.v = []
        self.f = []
        self.mi = []
        self.pa = {}
        self.fa = {}

    def add(self, verts, faces, pa=None, fa=None, mat=0):
        verts = np.asarray(verts, dtype=np.float64).reshape(-1, 3)
        n0, f0 = len(self.v), len(self.f)
        nv, nf = len(verts), len(faces)
        self.v.extend(map(tuple, verts.tolist()))
        self.f.extend(tuple(int(i) + n0 for i in f) for f in faces)
        self.mi.extend([mat] * nf)
        pa = pa or {}
        fa = fa or {}
        for k in set(self.pa) | set(pa):
            lst = self.pa.setdefault(k, [0.0] * n0)
            val = pa.get(k, 0.0)
            if np.isscalar(val):
                lst.extend([float(val)] * nv)
            else:
                val = np.asarray(val, dtype=np.float64).ravel()
                assert len(val) == nv, (k, len(val), nv)
                lst.extend(val.tolist())
        for k in set(self.fa) | set(fa):
            lst = self.fa.setdefault(k, [(0.0, 0.0, 0.0)] * f0)
            val = fa.get(k, (0.0, 0.0, 0.0))
            if isinstance(val, tuple):
                lst.extend([tuple(float(c) for c in val)] * nf)
            else:
                val = np.asarray(val, dtype=np.float64).reshape(-1, 3)
                assert len(val) == nf, (k, len(val), nf)
                lst.extend(map(tuple, val.tolist()))
        return n0

    def extend(self, other, mat_offset=0):
        """Append another MB (attributes merged by name)."""
        if not other.v:
            return
        pa = {k: v for k, v in other.pa.items()}
        fa = {k: np.asarray(v) for k, v in other.fa.items()}
        n0 = len(self.v)
        self.add(other.v, other.f, pa, fa)
        self.mi[len(self.mi) - len(other.f):] = [m + mat_offset for m in other.mi]
        return n0

    @property
    def ntris(self):
        return sum(len(f) - 2 for f in self.f)

    def build(self, name, coll, mats, smooth=False, sharp_deg=None):
        obj = common.mesh_from_pydata(name, self.v, self.f, coll, smooth=smooth)
        me = obj.data
        assert len(me.vertices) == len(self.v) and len(me.polygons) == len(self.f), \
            (name, len(me.vertices), len(self.v), len(me.polygons), len(self.f))
        for m in mats:
            me.materials.append(m)
        if len(mats) > 1:
            me.polygons.foreach_set("material_index", np.asarray(self.mi, np.int32))
        for k, lst in self.pa.items():
            a = me.attributes.new(k, "FLOAT", "POINT")
            a.data.foreach_set("value", np.asarray(lst, np.float32))
        if self.fa:
            lt = np.zeros(len(me.polygons), np.int32)
            me.polygons.foreach_get("loop_total", lt)
            for k, lst in self.fa.items():
                arr = np.repeat(np.asarray(lst, np.float32).reshape(-1, 3), lt, axis=0)
                a = me.attributes.new(k, "FLOAT_VECTOR", "CORNER")
                a.data.foreach_set("vector", arr.ravel())
        if smooth and sharp_deg is not None:
            me.set_sharp_from_angle(angle=math.radians(sharp_deg))
        me.update()
        return obj


# --------------------------------------------------------------------------- primitives
def loft_faces(N, M, closed=False):
    """Quad faces for N stations x M profile points (profile index fastest)."""
    J = M if closed else M - 1
    i = np.arange(N - 1)[:, None]
    j = np.arange(J)[None, :]
    j2 = (j + 1) % M
    a = i * M + j
    b = i * M + j2
    c = (i + 1) * M + j2
    d = (i + 1) * M + j
    return np.stack([a, b, c, d], -1).reshape(-1, 4).tolist()


def loft_x(xs, Y, Z, closed=False):
    """xs (N,), Y/Z (N,M). Profile CCW in the (y,z) plane gives outward normals."""
    xs = np.asarray(xs, float)
    Y = np.asarray(Y, float)
    Z = np.asarray(Z, float)
    N, M = Y.shape
    X = np.repeat(xs[:, None], M, 1)
    verts = np.stack([X, Y, Z], -1).reshape(-1, 3)
    return verts, loft_faces(N, M, closed)


def profile_normals(P, closed=False):
    """Outward (right-hand) 2D vertex normals of a CCW polyline P (M,2)."""
    P = np.asarray(P, float)
    M = len(P)
    if closed:
        E = np.roll(P, -1, 0) - P
    else:
        E = P[1:] - P[:-1]
    En = np.stack([E[:, 1], -E[:, 0]], -1)
    En /= np.maximum(np.linalg.norm(En, axis=1, keepdims=True), 1e-12)
    Vn = np.zeros_like(P)
    if closed:
        Vn = En + np.roll(En, 1, 0)
    else:
        Vn[:-1] += En
        Vn[1:] += En
    Vn /= np.maximum(np.linalg.norm(Vn, axis=1, keepdims=True), 1e-12)
    return Vn


def stations(x0, x1, step, extra=()):
    n = max(1, int(math.ceil((x1 - x0) / step)))
    xs = set(np.round(np.linspace(x0, x1, n + 1), 5).tolist())
    for e in extra:
        if x0 <= e <= x1:
            xs.add(round(float(e), 5))
    return np.array(sorted(xs))


def groove_stations(x0, x1, step, grooves, gw=0.012):
    """Stations plus a 3-row groove (x-gw, x, x+gw) at every groove position.
    Returns xs and a 0/1 inset flag per station."""
    extra = []
    for g in grooves:
        if x0 + 2 * gw < g < x1 - 2 * gw:
            extra += [g - gw, g, g + gw]
    xs = stations(x0, x1, step, extra)
    # drop plain stations that crowd a groove
    keep = []
    for x in xs:
        near = [g for g in grooves if abs(x - g) < 0.25 and abs(x - g) > gw + 1e-6]
        if near and not any(abs(x - e) < 1e-6 for e in (x0, x1)):
            continue
        keep.append(x)
    xs = np.array(keep)
    flag = np.zeros(len(xs))
    for g in grooves:
        flag[np.abs(xs - g) < 1e-6] = 1.0
    return xs, flag


def prism(poly, z0, z1, cap_bottom=True, cap_top=True):
    """Vertical prism from a CCW plan polygon [(x,y)...]. z0/z1 scalars or per-vertex arrays."""
    poly = np.asarray(poly, float)
    M = len(poly)
    z0 = np.broadcast_to(np.asarray(z0, float), (M,))
    z1 = np.broadcast_to(np.asarray(z1, float), (M,))
    verts = np.concatenate([np.c_[poly, z0], np.c_[poly, z1]])
    faces = [(j, (j + 1) % M, M + (j + 1) % M, M + j) for j in range(M)]
    if cap_top:
        faces.append(tuple(range(M, 2 * M)))
    if cap_bottom:
        faces.append(tuple(range(M - 1, -1, -1)))
    return verts, faces


def chamfer_rect(cx, cy, hx, hy, c):
    """CCW plan polygon of a rectangle with 45-degree chamfered corners."""
    c = min(c, hx * 0.49, hy * 0.49)
    return [(cx - hx + c, cy - hy), (cx + hx - c, cy - hy), (cx + hx, cy - hy + c), (cx + hx, cy + hy - c),
            (cx + hx - c, cy + hy), (cx - hx + c, cy + hy), (cx - hx, cy + hy - c), (cx - hx, cy - hy + c)]


def rect(cx, cy, hx, hy):
    return [(cx - hx, cy - hy), (cx + hx, cy - hy), (cx + hx, cy + hy), (cx - hx, cy + hy)]


def box(x0, x1, y0, y1, z0, z1):
    return prism(rect((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2), z0, z1)


def extrude_x(profile_yz, x0, x1, chamfer=0.0):
    """Closed CCW (y,z) profile extruded from x0 to x1 with ngon caps; optional end chamfer
    (extra ring shrunk toward the centroid)."""
    P = np.asarray(profile_yz, float)
    M = len(P)
    if chamfer > 0:
        cen = P.mean(0)
        d = P - cen
        L = np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
        Ps = P - d / L * chamfer
        rings = [(x0, Ps), (x0 + chamfer, P), (x1 - chamfer, P), (x1, Ps)]
    else:
        rings = [(x0, P), (x1, P)]
    xs = np.array([r[0] for r in rings])
    Y = np.array([r[1][:, 0] for r in rings])
    Z = np.array([r[1][:, 1] for r in rings])
    verts, faces = loft_x(xs, Y, Z, closed=True)
    N = len(rings)
    faces.append(tuple(range(M - 1, -1, -1)))                       # x0 cap (normal -x)
    faces.append(tuple(range((N - 1) * M, N * M)))                   # x1 cap (normal +x)
    return verts, faces


def cylinder(p0, p1, r0, r1=None, n=10, cap0=True, cap1=True, phase=0.0):
    """Cylinder/cone between points p0, p1."""
    r1 = r0 if r1 is None else r1
    p0 = Vector(p0)
    p1 = Vector(p1)
    ax = (p1 - p0)
    q = ax.normalized().to_track_quat("Z", "Y")
    R = q.to_matrix()
    verts = []
    for p, r in ((p0, r0), (p1, r1)):
        for k in range(n):
            a = 2 * math.pi * k / n + phase
            verts.append(tuple(p + R @ Vector((r * math.cos(a), r * math.sin(a), 0.0))))
    faces = [(k, (k + 1) % n, n + (k + 1) % n, n + k) for k in range(n)]
    if cap1:
        faces.append(tuple(range(n, 2 * n)))
    if cap0:
        faces.append(tuple(range(n - 1, -1, -1)))
    return verts, faces


def torus_ring(c, R, r, nu=20, nv=5, z_axis=(0, 0, 1)):
    c = Vector(c)
    verts = []
    for i in range(nu):
        u = 2 * math.pi * i / nu
        cu, su = math.cos(u), math.sin(u)
        for j in range(nv):
            v = 2 * math.pi * j / nv
            rr = R + r * math.cos(v)
            verts.append((c.x + rr * cu, c.y + rr * su, c.z + r * math.sin(v)))
    faces = []
    for i in range(nu):
        for j in range(nv):
            a = i * nv + j
            b = i * nv + (j + 1) % nv
            cc = ((i + 1) % nu) * nv + (j + 1) % nv
            d = ((i + 1) % nu) * nv + j
            faces.append((a, d, cc, b))
    return verts, faces


def transform(verts, M):
    M = Matrix(M)
    return [tuple(M @ Vector(v)) for v in verts]


def bevel(obj, width=0.03, segments=2, angle=30.0):
    m = obj.modifiers.new("Bevel", "BEVEL")
    m.width = width
    m.segments = segments
    m.limit_method = "ANGLE"
    m.angle_limit = math.radians(angle)
    try:
        m.use_clamp_overlap = True
    except Exception:
        pass
    return m


def solidify(obj, thickness=0.003):
    m = obj.modifiers.new("Solidify", "SOLIDIFY")
    m.thickness = thickness
    m.offset = 0.0
    return m


# --------------------------------------------------------------------------- smooth 1D noise
class Noise1D:
    """Deterministic smooth 1D value noise (cosine interpolated random knots)."""

    def __init__(self, rng, period, lo=-1.0, hi=1.0, x0=-1000.0, x1=2000.0):
        self.p = period
        self.x0 = x0
        n = int((x1 - x0) / period) + 3
        self.k = rng.uniform(lo, hi, n)

    def __call__(self, x):
        t = (np.asarray(x, float) - self.x0) / self.p
        i = np.floor(t).astype(int)
        f = t - i
        f = (1 - np.cos(np.pi * f)) * 0.5
        i = np.clip(i, 0, len(self.k) - 2)
        return self.k[i] * (1 - f) + self.k[i + 1] * f


# --------------------------------------------------------------------------- text -> mesh
def text_mesh(body, size=0.2, extrude=0.002, align="CENTER"):
    """Returns (verts, faces) of a text string in the XY plane (facing +Z), centred."""
    cu = bpy.data.curves.new("tmp_txt", "FONT")
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = align
    cu.align_y = "CENTER"
    ob = bpy.data.objects.new("tmp_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    verts = [tuple(v.co) for v in me.vertices]
    faces = [tuple(p.vertices) for p in me.polygons]
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    bpy.data.meshes.remove(me)
    return verts, faces


# --------------------------------------------------------------------------- rocks
def make_rock_mesh(name, size, rng, npts=44):
    """Angular quarried-limestone rock: convex hull of jittered ellipsoid points, a few
    dents pushed in, flattened base. size = longest dimension (m). Origin ~ centroid."""
    u = rng.normal(size=(npts, 3))
    u /= np.linalg.norm(u, axis=1, keepdims=True)
    ax = np.array([1.0, rng.uniform(0.68, 0.88), rng.uniform(0.42, 0.62)]) * size / 2
    r = rng.uniform(0.80, 1.0, npts)
    pts = u * ax * r[:, None]
    # flattened base / bedding planes
    zc = -0.62 * ax[2]
    pts[:, 2] = np.maximum(pts[:, 2], zc + rng.uniform(0, 0.03, npts) * size)
    bm = bmesh.new()
    for p in pts:
        bm.verts.new(p)
    res = bmesh.ops.convex_hull(bm, input=list(bm.verts), use_existing_faces=False)
    junk = list({g for g in res.get("geom_interior", []) + res.get("geom_unused", [])
                 if isinstance(g, bmesh.types.BMVert) and g.is_valid})
    if junk:
        bmesh.ops.delete(bm, geom=junk, context="VERTS")
    # dents: pull a few vertices inward to break pure convexity
    bm.verts.ensure_lookup_table()
    for v in bm.verts:
        if rng.random() < 0.18:
            v.co *= rng.uniform(0.82, 0.93)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(32))
    return me


def make_instancer(name, coll, src_coll, pts, rot, scl, ids):
    """Point cloud object whose Geometry Nodes modifier instances the children of src_coll
    (picked by int attribute 'rock_id', euler 'rot', uniform 'scl')."""
    n = len(pts)
    me = bpy.data.meshes.new(name)
    me.vertices.add(n)
    me.vertices.foreach_set("co", np.asarray(pts, np.float32).ravel())
    a = me.attributes.new("rot", "FLOAT_VECTOR", "POINT")
    a.data.foreach_set("vector", np.asarray(rot, np.float32).ravel())
    a = me.attributes.new("scl", "FLOAT", "POINT")
    a.data.foreach_set("value", np.asarray(scl, np.float32))
    a = me.attributes.new("rock_id", "INT", "POINT")
    a.data.foreach_set("value", np.asarray(ids, np.int32))
    me.update()
    obj = bpy.data.objects.new(name, me)
    common.link_obj(obj, coll)

    ng = bpy.data.node_groups.new(name + "_GN", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N = ng.nodes
    L = ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-800, 0)
    go = N.new("NodeGroupOutput"); go.location = (400, 0)
    ci = N.new("GeometryNodeCollectionInfo"); ci.location = (-500, -200)
    ci.inputs["Collection"].default_value = src_coll
    ci.inputs["Separate Children"].default_value = True
    ci.inputs["Reset Children"].default_value = True
    try:
        ci.transform_space = "ORIGINAL"
    except Exception:
        pass
    iop = N.new("GeometryNodeInstanceOnPoints"); iop.location = (100, 0)
    iop.inputs["Pick Instance"].default_value = True

    def named(nm, dt, y):
        na = N.new("GeometryNodeInputNamedAttribute")
        na.data_type = dt
        na.inputs["Name"].default_value = nm
        na.location = (-500, y)
        return na

    na_id = named("rock_id", "INT", -400)
    na_rot = named("rot", "FLOAT_VECTOR", -550)
    na_s = named("scl", "FLOAT", -700)
    e2r = N.new("FunctionNodeEulerToRotation"); e2r.location = (-250, -550)
    L.new(gi.outputs[0], iop.inputs["Points"])
    L.new(ci.outputs["Instances"], iop.inputs["Instance"])
    L.new(na_id.outputs["Attribute"], iop.inputs["Instance Index"])
    L.new(na_rot.outputs["Attribute"], e2r.inputs["Euler"])
    L.new(e2r.outputs["Rotation"], iop.inputs["Rotation"])
    L.new(na_s.outputs["Attribute"], iop.inputs["Scale"])
    L.new(iop.outputs["Instances"], go.inputs[0])
    mod = obj.modifiers.new("Riprap_Instances", "NODES")
    mod.node_group = ng
    return obj
