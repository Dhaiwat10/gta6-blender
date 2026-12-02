"""Geometry helpers for build_dock.py (marina: seawall, dock, tiki hut).

MB = mesh builder: accumulates primitives (with per-face material) as plain python
vertex/face lists and emits one mesh object. All primitives are built in metres at
their final size (no object scale), so the shared box-projected materials work.
"""
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector, noise

import common

Z = Vector((0, 0, 1))


def mat_loc_rot(loc=(0, 0, 0), rot=(0, 0, 0)):
    """4x4 from location + XYZ euler (radians)."""
    from mathutils import Euler
    return Matrix.Translation(Vector(loc)) @ Euler(rot, 'XYZ').to_matrix().to_4x4()


def frame_from_dir(d, up=Z):
    """Rotation (3x3) whose local Z points along d."""
    d = Vector(d).normalized()
    return d.to_track_quat('Z', 'Y' if abs(d.dot(up)) > 0.99 else 'X').to_matrix()


def segment_matrix(a, b):
    """Matrix placing a unit Z-up primitive from point a toward point b (no scale)."""
    a, b = Vector(a), Vector(b)
    R = frame_from_dir(b - a).to_4x4()
    return Matrix.Translation(a) @ R


class MB:
    def __init__(self, name):
        self.name = name
        self.v = []
        self.f = []
        self.fm = []
        self.fs = []      # smooth flag per face
        self.uv = None    # optional: list per face of uv tuples
        self.mats = []

    # ------------------------------------------------------------------ core
    def mi(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def add(self, verts, faces, mat, M=None, smooth=False, uvs=None):
        o = len(self.v)
        if M is not None:
            verts = [M @ Vector(p) for p in verts]
        self.v.extend(tuple(p) for p in verts)
        i = self.mi(mat)
        for k, fc in enumerate(faces):
            self.f.append(tuple(o + j for j in fc))
            self.fm.append(i)
            self.fs.append(smooth)
            if uvs is not None or self.uv is not None:
                if self.uv is None:
                    self.uv = [None] * (len(self.f) - 1)
                self.uv.append(uvs[k] if uvs is not None else None)
        return o

    def add_bm(self, bm, mat, M=None, smooth=False):
        bm.verts.index_update()
        verts = [v.co.copy() for v in bm.verts]
        faces = [[v.index for v in f.verts] for f in bm.faces]
        self.add(verts, faces, mat, M, smooth)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def build(self, coll, sharp_angle=None, name=None, recalc=True, loc=None, rot=None, color=None):
        name = name or self.name
        me = self.mesh(name, sharp_angle, recalc)
        ob = bpy.data.objects.new(name, me)
        if loc is not None:
            ob.location = loc
        if rot is not None:
            ob.rotation_euler = rot
        if color is not None:
            ob.color = (*color[:3], 1.0)
        common.link_obj(ob, coll)
        return ob

    def mesh(self, name=None, sharp_angle=None, recalc=True):
        name = name or self.name
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        if recalc and self.uv is None:
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            bm.to_mesh(me)
            bm.free()
        if self.fm:
            me.polygons.foreach_set('material_index', self.fm)
        for m in self.mats:
            me.materials.append(m)
        if self.uv is not None:
            uvl = me.uv_layers.new(name='UVMap')
            k = 0
            for fi, poly in enumerate(me.polygons):
                fu = self.uv[fi] if fi < len(self.uv) else None
                for j, li in enumerate(poly.loop_indices):
                    uvl.data[li].uv = fu[j] if fu else (0.0, 0.0)
        me.validate(clean_customdata=False)
        if sharp_angle is not None:
            me.shade_smooth()
            me.set_sharp_from_angle(angle=math.radians(sharp_angle))
        else:
            me.polygons.foreach_set('use_smooth', self.fs)
        me.update()
        return me

    # ------------------------------------------------------------------ primitives
    def box(self, mat, size, M=None, bevel=0.0, seg=1, loc=None, rot=None):
        """Box of given size centred at origin, optional bevel, placed by M (or loc/rot)."""
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((size[0], size[1], size[2], 1.0)))
        if bevel > 0:
            bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(bevel, 0.49 * min(size)), segments=seg,
                            profile=0.5, affect='EDGES', clamp_overlap=True)
        if M is None:
            M = mat_loc_rot(loc or (0, 0, 0), rot or (0, 0, 0))
        self.add_bm(bm, mat, M, smooth=False)
        bm.free()

    def box_between(self, mat, a, b, w, h, bevel=0.0, roll=0.0):
        """Rectangular member from a to b; w = width (local X), h = depth (local Y)."""
        a, b = Vector(a), Vector(b)
        L = (b - a).length
        d = (b - a).normalized()
        # local frame: z along member, x horizontal-ish
        side = d.cross(Z)
        if side.length < 1e-4:
            side = Vector((1, 0, 0))
        side.normalize()
        up = side.cross(d)
        R = Matrix((side, up, d)).transposed()
        R = R @ Matrix.Rotation(roll, 3, 'Z')
        M = Matrix.Translation((a + b) / 2) @ R.to_4x4()
        self.box(mat, (w, h, L), M, bevel)

    def cyl(self, mat, r, h, seg=12, M=None, r2=None, caps=True, smooth=True, base=True):
        """Cylinder/cone along +Z from z=0 to z=h, placed by M."""
        r2 = r if r2 is None else r2
        verts, faces = [], []
        for k in range(seg):
            a = 2 * math.pi * k / seg
            verts.append((r * math.cos(a), r * math.sin(a), 0))
        for k in range(seg):
            a = 2 * math.pi * k / seg
            verts.append((r2 * math.cos(a), r2 * math.sin(a), h))
        for k in range(seg):
            n = (k + 1) % seg
            faces.append((k, n, seg + n, seg + k))
        self.add(verts, faces, mat, M, smooth)
        if caps:
            fc = []
            if base:
                fc.append(tuple(reversed(range(seg))))
            if r2 > 1e-5:
                fc.append(tuple(range(seg, 2 * seg)))
            o = len(self.v) - 2 * seg
            for c in fc:
                self.f.append(tuple(o + j for j in c))
                self.fm.append(self.mi(mat))
                self.fs.append(False)
                if self.uv is not None:
                    self.uv.append(None)

    def cyl_between(self, mat, a, b, r, seg=10, r2=None, caps=True):
        a, b = Vector(a), Vector(b)
        self.cyl(mat, r, (b - a).length, seg, segment_matrix(a, b), r2=r2, caps=caps)

    def lathe(self, mat, prof, seg=16, M=None, smooth=True, close_top=False, close_bottom=False):
        """Surface of revolution of profile [(r, z), ...] around Z."""
        n = len(prof)
        verts = []
        for (r, z) in prof:
            for k in range(seg):
                a = 2 * math.pi * k / seg
                verts.append((r * math.cos(a), r * math.sin(a), z))
        faces = []
        for i in range(n - 1):
            for k in range(seg):
                kn = (k + 1) % seg
                faces.append((i * seg + k, i * seg + kn, (i + 1) * seg + kn, (i + 1) * seg + k))
        if close_bottom:
            faces.append(tuple(reversed(range(seg))))
        if close_top:
            faces.append(tuple(range((n - 1) * seg, n * seg)))
        self.add(verts, faces, mat, M, smooth)

    def tube(self, mat, pts, r, seg=8, closed=False, caps=True, rfn=None, smooth=True, M=None):
        """Sweep a circle along polyline pts (parallel-transport frames)."""
        P = [Vector(p) for p in pts]
        n = len(P)
        if n < 2:
            return
        T = []
        for i in range(n):
            if closed:
                t = P[(i + 1) % n] - P[i - 1]
            elif i == 0:
                t = P[1] - P[0]
            elif i == n - 1:
                t = P[-1] - P[-2]
            else:
                t = P[i + 1] - P[i - 1]
            if t.length < 1e-9:
                t = Vector((0, 0, 1)) if not T else T[-1]
            T.append(t.normalized())
        ref = Vector((0, 0, 1)) if abs(T[0].z) < 0.9 else Vector((1, 0, 0))
        N = (ref - T[0] * ref.dot(T[0])).normalized()
        verts = []
        for i in range(n):
            if i > 0:
                q = T[i - 1].rotation_difference(T[i])
                N = q @ N
                N = (N - T[i] * N.dot(T[i])).normalized()
            Bn = T[i].cross(N)
            rr = rfn(i / (n - 1)) * r if rfn else r
            for k in range(seg):
                a = 2 * math.pi * k / seg
                verts.append(P[i] + (N * math.cos(a) + Bn * math.sin(a)) * rr)
        faces = []
        rings = n if closed else n - 1
        for i in range(rings):
            i2 = (i + 1) % n
            for k in range(seg):
                kn = (k + 1) % seg
                faces.append((i * seg + k, i * seg + kn, i2 * seg + kn, i2 * seg + k))
        if caps and not closed:
            faces.append(tuple(reversed(range(seg))))
            faces.append(tuple(range((n - 1) * seg, n * seg)))
        self.add(verts, faces, mat, M, smooth)

    def torus(self, mat, R, r, su=24, sv=10, M=None, squash=1.0, square=0.0):
        """Torus in XY plane. squash scales the tube's Z; square>0 pushes the section toward a rounded square."""
        verts, faces = [], []
        for i in range(su):
            u = 2 * math.pi * i / su
            cu, sn = math.cos(u), math.sin(u)
            for j in range(sv):
                v = 2 * math.pi * j / sv
                cx, cz = math.cos(v), math.sin(v)
                if square > 0:
                    e = 1.0 / (1.0 + square * 3)
                    cx = math.copysign(abs(cx) ** e, cx)
                    cz = math.copysign(abs(cz) ** e, cz)
                rr = R + r * cx
                verts.append((rr * cu, rr * sn, r * cz * squash))
        for i in range(su):
            for j in range(sv):
                a = i * sv + j
                b = ((i + 1) % su) * sv + j
                c = ((i + 1) % su) * sv + (j + 1) % sv
                d = i * sv + (j + 1) % sv
                faces.append((a, b, c, d))
        self.add(verts, faces, mat, M, True)

    def quad_strip(self, mat, rows, M=None, smooth=True, uv=False):
        """Grid surface from rows of points rows[i][j]; faces between consecutive rows."""
        nr, nc = len(rows), len(rows[0])
        verts = [p for row in rows for p in row]
        faces, uvs = [], []
        for i in range(nr - 1):
            for j in range(nc - 1):
                faces.append((i * nc + j, i * nc + j + 1, (i + 1) * nc + j + 1, (i + 1) * nc + j))
                if uv:
                    u0, u1 = j / (nc - 1), (j + 1) / (nc - 1)
                    v0, v1 = 1 - i / (nr - 1), 1 - (i + 1) / (nr - 1)
                    uvs.append(((u0, v0), (u1, v0), (u1, v1), (u0, v1)))
        self.add(verts, faces, mat, M, smooth, uvs=uvs if uv else None)


# ---------------------------------------------------------------------- shapes


def catenary(a, b, sag, n=16):
    a, b = Vector(a), Vector(b)
    pts = []
    for i in range(n + 1):
        t = i / n
        p = a.lerp(b, t)
        p.z -= sag * 4 * t * (1 - t)
        pts.append(p)
    return pts


def rock_mesh(name, seed, size=(0.6, 0.5, 0.4), subdiv=3, rough=0.25):
    """Irregular coral-limestone boulder, origin at its bottom centre-ish (z=0 ~ 25% height)."""
    rnd = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=0.5)
    off = Vector((rnd.uniform(-50, 50), rnd.uniform(-50, 50), rnd.uniform(-50, 50)))
    # random flat facets (fractured limestone)
    planes = []
    for _ in range(rnd.randint(3, 6)):
        nrm = Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-0.6, 1))).normalized()
        planes.append((nrm, rnd.uniform(0.28, 0.42)))
    for v in bm.verts:
        p = v.co.copy()
        d = p.normalized()
        n1 = noise.fractal(d * 1.6 + off, 0.5, 2.0, 4)
        n2 = noise.noise(d * 6.0 + off * 1.3)
        rr = 0.5 * (1 + rough * n1 + 0.08 * n2)
        q = d * rr
        for nrm, dist in planes:
            h = q.dot(nrm)
            if h > dist:
                q -= nrm * (h - dist) * 0.85
        # pitted surface (coral rock is full of holes)
        pit = noise.cell(q * 9.0 + off)
        q *= 1.0 - 0.035 * max(0.0, 0.5 - pit)
        v.co = Vector((q.x * size[0], q.y * size[1], q.z * size[2]))
    zmin = min(v.co.z for v in bm.verts)
    for v in bm.verts:
        v.co.z -= zmin + 0.25 * size[2]
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(50))
    return me


def text_verts_faces(body, size=0.2, extrude=0.003, font=None, align='CENTER', align_y='CENTER'):
    """Mesh data (verts, faces) of text laid in XY plane (reads toward +X), extruded along +Z."""
    cu = bpy.data.curves.new("_tmp_txt", 'FONT')
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = align
    cu.align_y = align_y
    if font is not None:
        cu.font = font
    ob = bpy.data.objects.new("_tmp_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    verts = [v.co.copy() for v in me.vertices]
    faces = [tuple(p.vertices) for p in me.polygons]
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    bpy.data.meshes.remove(me)
    return verts, faces


def hand_text(mb, mat, body, size, M, rnd, extrude=0.002, jitter=1.0, spacing=0.08):
    """Hand-lettered text: per-character placement jitter (rotation, baseline, scale).
    Text lies in local XY, reading +X, centred at origin, extruded +Z; placed by M."""
    chars = []
    x = 0.0
    for ch in body:
        if ch == ' ':
            x += size * 0.38
            continue
        v, f = text_verts_faces(ch, size, extrude, align='LEFT', align_y='BOTTOM_BASELINE')
        if not v:
            x += size * 0.38
            continue
        xmin = min(p.x for p in v)
        xmax = max(p.x for p in v)
        chars.append((x - xmin, v, f, xmax - xmin))
        x += (xmax - xmin) + size * spacing
    total = x - size * spacing
    for (x0, v, f, w) in chars:
        s = 1.0 + rnd.uniform(-0.05, 0.05) * jitter
        rot = math.radians(rnd.uniform(-3.5, 3.5) * jitter)
        dy = rnd.uniform(-0.03, 0.03) * size * jitter
        cx = x0 + w / 2 - total / 2
        L = (Matrix.Translation((cx, dy - 0.36 * size, 0)) @ Matrix.Rotation(rot, 4, 'Z') @
             Matrix.Diagonal((s, s, 1, 1)) @ Matrix.Translation((-w / 2, 0, 0)))
        xm = min(q.x for q in v)
        vv = [Vector((p.x - xm, p.y, p.z)) for p in v]
        mb.add(vv, f, mat, M @ L, smooth=False)
    return total


def plain_text(mb, mat, body, size, M, extrude=0.002):
    v, f = text_verts_faces(body, size, extrude, align='CENTER')
    mb.add(v, f, mat, M, smooth=False)


def tri_count_obj(ob):
    me = ob.data
    if me is None or ob.type != 'MESH':
        return 0
    me.calc_loop_triangles()
    return len(me.loop_triangles)


def coll_tris(coll):
    seen = 0
    for ob in coll.all_objects:
        if ob.type == 'MESH':
            seen += tri_count_obj(ob)
    return seen


def instance(me, name, coll, loc=(0, 0, 0), rot=(0, 0, 0), color=None):
    """Linked duplicate (shares mesh data)."""
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    ob.rotation_euler = rot
    if color is not None:
        ob.color = (*color[:3], 1.0)
    common.link_obj(ob, coll)
    return ob


def sign_frame(loc, n, up=(0, 0, 1)):
    """4x4: local X = reading direction, Y = up, Z = facing direction n."""
    n = Vector(n).normalized()
    u = Vector(up)
    r = u.cross(n).normalized()
    u = n.cross(r).normalized()
    return Matrix.Translation(Vector(loc)) @ Matrix((r, u, n)).transposed().to_4x4()


def light(coll, name, kind, loc, energy, color, radius=0.05, rot=(0, 0, 0), spot=None, size=None):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy
    ld.color = color
    if kind in ('POINT', 'SPOT'):
        ld.shadow_soft_size = radius
    if kind == 'SPOT' and spot:
        ld.spot_size = spot[0]
        ld.spot_blend = spot[1]
    if kind == 'AREA' and size:
        ld.shape = 'RECTANGLE'
        ld.size = size[0]
        ld.size_y = size[1]
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    ob.rotation_euler = rot
    common.link_obj(ob, coll)
    return ob
