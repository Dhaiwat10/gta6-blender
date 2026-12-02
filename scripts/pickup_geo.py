"""Mesh helpers for the procedural pickup (build_pickup.py and pickup_*.py).

Truck space: +X = front, +Y = left (driver side), +Z = up, origin = centre of the
wheelbase on the ground. Every object keeps its origin at the truck origin (identity
transform under the root Empty), so object-space shader masks are in truck metres.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import common

STATE = {"coll": None, "root": None}


# --------------------------------------------------------------------------- objects
def new_obj(name, me, mat=None, color=None):
    obj = bpy.data.objects.new(name, me)
    common.link_obj(obj, STATE["coll"])
    if STATE["root"] is not None:
        obj.parent = STATE["root"]
    if mat is not None:
        set_mat(obj, mat)
    if color is not None:
        obj.color = (*color[:3], 1.0)
    return obj


def set_mat(obj, mats, face_idx=None):
    if not isinstance(mats, (list, tuple)):
        mats = [mats]
    me = obj.data
    me.materials.clear()
    for m in mats:
        me.materials.append(m)
    if face_idx is not None:
        me.polygons.foreach_set("material_index", face_idx)
    else:
        me.polygons.foreach_set("material_index", [0] * len(me.polygons))
    me.update()


def bm_obj(name, bm, mat=None, color=None, angle=35.0, free=True):
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(me)
    if free:
        bm.free()
    obj = new_obj(name, me, mat, color)
    if angle is not None:
        shade(obj, angle)
    return obj


def shade(obj, angle=35.0):
    me = obj.data
    if angle is None or angle <= 0:
        me.shade_flat()
        return
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(angle))


def bake(obj, angle=35.0):
    """Apply the modifier stack via the depsgraph (no operator context needed)."""
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
    old = obj.data
    mats = list(old.materials)
    obj.modifiers.clear()
    obj.data = me
    me.name = old.name
    if old.users == 0:
        bpy.data.meshes.remove(old)
    me.materials.clear()
    for m in mats:
        me.materials.append(m)
    if angle is not None:
        shade(obj, angle)
    return obj


def bevel(obj, width, segs=3, angle=30.0, clamp=True):
    m = obj.modifiers.new("Bevel", "BEVEL")
    m.width = width
    m.segments = segs
    m.limit_method = "ANGLE"
    m.angle_limit = math.radians(angle)
    m.use_clamp_overlap = clamp
    m.miter_outer = "MITER_ARC"
    return m


def solidify(obj, thickness, offset=-1.0):
    m = obj.modifiers.new("Solidify", "SOLIDIFY")
    m.thickness = thickness
    m.offset = offset
    m.use_even_offset = True
    return m


def boolean(obj, cutter_bm, op="DIFFERENCE", angle=35.0, check=None):
    """Boolean obj against a bmesh of closed cutters (consumed). Applies the whole stack."""
    me = bpy.data.meshes.new("_cut")
    cutter_bm.to_mesh(me)
    cutter_bm.free()
    cut = bpy.data.objects.new("_cut", me)
    bpy.context.scene.collection.objects.link(cut)
    cut.hide_render = True
    # inside-out operands break the boolean: make the target's signed volume positive
    tb = bmesh.new()
    tb.from_mesh(obj.data)
    vol = tb.calc_volume(signed=True)
    if vol < 0:
        bmesh.ops.reverse_faces(tb, faces=tb.faces)
        tb.to_mesh(obj.data)
        print("[pickup] %s: flipped inside-out operand (vol %.4f)" % (obj.name, vol))
    tb.free()
    orig = obj.data.copy()
    for solver in ("EXACT", "MANIFOLD", "FLOAT"):
        m = obj.modifiers.new("Bool", "BOOLEAN")
        m.operation = op
        m.solver = solver
        m.object = cut
        if solver == "EXACT":
            m.use_self = True       # cutter pieces overlap (seams, slots)
        bake(obj, angle)
        if check is None or check(obj):
            break
        print("[pickup] %s: boolean %s failed the check, retrying" % (obj.name, solver))
        bad = obj.data
        obj.data = orig.copy()
        bpy.data.meshes.remove(bad)
    bpy.data.meshes.remove(orig)
    bpy.data.objects.remove(cut)
    bpy.data.meshes.remove(me)
    return obj


def top_area(obj, zmin):
    """Area of upward faces above zmin (sanity check that a roof survived a boolean)."""
    me = obj.data
    return sum(p.area for p in me.polygons if p.normal.z > 0.8 and p.center.z > zmin)


def tri_count(obj):
    if obj.type != "MESH":
        return 0
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


# --------------------------------------------------------------------------- 2D outlines
def fillet_poly(pts, radii, seg=6):
    """Closed 2D polygon with rounded corners (quadratic Bezier fillets)."""
    n = len(pts)
    if not isinstance(radii, (list, tuple)):
        radii = [radii] * n
    out = []
    for i in range(n):
        p0, p1, p2 = Vector(pts[i - 1]), Vector(pts[i]), Vector(pts[(i + 1) % n])
        r = radii[i]
        if r <= 0:
            out.append(p1.copy())
            continue
        d1, d2 = (p0 - p1), (p2 - p1)
        l1, l2 = d1.length, d2.length
        d1.normalize(); d2.normalize()
        ang = d1.angle(d2)
        t = r / max(math.tan(ang / 2.0), 1e-4)
        t = min(t, 0.48 * l1, 0.48 * l2)
        a, b = p1 + d1 * t, p1 + d2 * t
        for k in range(seg + 1):
            s = k / seg
            out.append((1 - s) ** 2 * a + 2 * (1 - s) * s * p1 + s * s * b)
    # drop near-duplicates
    res = []
    for p in out:
        if not res or (p - res[-1]).length > 1e-5:
            res.append(p)
    if (res[0] - res[-1]).length < 1e-5:
        res.pop()
    return [(p.x, p.y) for p in res]


def rrect(cx, cy, w, h, r, seg=5):
    x0, x1, y0, y1 = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
    return fillet_poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], r, seg)


def offset_poly(pts, d):
    """Offset a CCW polygon outward by d (miter, fine for gentle shapes)."""
    n = len(pts)
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    sgn = 1.0 if area > 0 else -1.0
    out = []
    for i in range(n):
        p0, p1, p2 = Vector(pts[i - 1]), Vector(pts[i]), Vector(pts[(i + 1) % n])
        e1, e2 = (p1 - p0).normalized(), (p2 - p1).normalized()
        n1 = Vector((e1.y, -e1.x)) * sgn
        n2 = Vector((e2.y, -e2.x)) * sgn
        nm = (n1 + n2)
        if nm.length < 1e-6:
            nm = n1
        nm.normalize()
        k = 1.0 / max(nm.dot(n1), 0.3)
        q = p1 + nm * d * k
        out.append((q.x, q.y))
    return out


# --------------------------------------------------------------------------- bmesh builders
def _start(bm):
    return len(bm.verts)


def new_verts(bm, start):
    bm.verts.ensure_lookup_table()
    return bm.verts[start:]


def xform(bm, M, start=0):
    bmesh.ops.transform(bm, matrix=M, verts=list(new_verts(bm, start)))


def _plane_map(axis, u, v, a):
    if axis == "Y":
        return Vector((u, a, v))
    if axis == "X":
        return Vector((a, u, v))
    return Vector((u, v, a))


def prism(bm, poly, axis, a0, a1):
    """Closed prism: 2D poly in the plane normal to `axis`, extruded from a0 to a1.
    axis 'Y': poly is (x, z); 'X': (y, z); 'Z': (x, y). Returns list of new faces."""
    v0 = [bm.verts.new(_plane_map(axis, u, v, a0)) for u, v in poly]
    v1 = [bm.verts.new(_plane_map(axis, u, v, a1)) for u, v in poly]
    faces = [bm.faces.new(v0[::-1]), bm.faces.new(v1)]
    n = len(poly)
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((v0[i], v0[j], v1[j], v1[i])))
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    return faces


def box(bm, c, s):
    """Axis-aligned box centre c, size s."""
    x0, x1 = c[0] - s[0] / 2, c[0] + s[0] / 2
    poly = [(x0, c[2] - s[2] / 2), (x1, c[2] - s[2] / 2), (x1, c[2] + s[2] / 2), (x0, c[2] + s[2] / 2)]
    return prism(bm, poly, "Y", c[1] - s[1] / 2, c[1] + s[1] / 2)


def box_m(bm, M, s, c=(0, 0, 0)):
    st = _start(bm)
    box(bm, c, s)
    xform(bm, M, st)


def bisect(bm, axis, values):
    no = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}[axis]
    for val in values:
        co = [0.0, 0.0, 0.0]
        co["XYZ".index(axis)] = val
        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        bmesh.ops.bisect_plane(bm, geom=geom, plane_co=co, plane_no=no, dist=1e-5)


def planar_poly_verts(poly, origin, u, v):
    origin, u, v = Vector(origin), Vector(u), Vector(v)
    return [origin + u * p[0] + v * p[1] for p in poly]


def planar_prism(bm, poly, origin, u, v, d0, d1):
    """Prism of a 2D poly in the plane (origin, u, v), extruded along n = u x v from d0 to d1."""
    n = Vector(u).cross(Vector(v)).normalized()
    pts = planar_poly_verts(poly, origin, u, v)
    v0 = [bm.verts.new(p + n * d0) for p in pts]
    v1 = [bm.verts.new(p + n * d1) for p in pts]
    faces = [bm.faces.new(v0[::-1]), bm.faces.new(v1)]
    m = len(pts)
    for i in range(m):
        j = (i + 1) % m
        faces.append(bm.faces.new((v0[i], v0[j], v1[j], v1[i])))
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    return faces


def planar_face(bm, poly, origin, u, v, d=0.0):
    n = Vector(u).cross(Vector(v)).normalized()
    pts = planar_poly_verts(poly, origin, u, v)
    return bm.faces.new([bm.verts.new(p + n * d) for p in pts])


def _frames(pts, closed):
    n = len(pts)
    P = [Vector(p) for p in pts]
    T = []
    for i in range(n):
        if closed:
            t = P[(i + 1) % n] - P[i - 1]
        else:
            t = P[min(i + 1, n - 1)] - P[max(i - 1, 0)]
        T.append(t.normalized())
    ref = Vector((0, 0, 1)) if abs(T[0].z) < 0.9 else Vector((1, 0, 0))
    N = [(ref - T[0] * ref.dot(T[0])).normalized()]
    for i in range(1, n):
        q = T[i - 1].rotation_difference(T[i])
        nn = q @ N[-1]
        nn = (nn - T[i] * nn.dot(T[i])).normalized()
        N.append(nn)
    B = [T[i].cross(N[i]) for i in range(n)]
    return P, T, N, B


def tube(bm, pts, r, seg=8, closed=False, cap=True, radii=None):
    """Circular tube along a polyline (parallel-transport frames)."""
    P, T, N, B = _frames(pts, closed)
    rings = []
    for i in range(len(P)):
        rr = radii[i] if radii is not None else r
        ring = []
        for k in range(seg):
            a = 2 * math.pi * k / seg
            ring.append(bm.verts.new(P[i] + (N[i] * math.cos(a) + B[i] * math.sin(a)) * rr))
        rings.append(ring)
    m = len(rings)
    for i in range(m if closed else m - 1):
        r0, r1 = rings[i], rings[(i + 1) % m]
        for k in range(seg):
            bm.faces.new((r0[k], r0[(k + 1) % seg], r1[(k + 1) % seg], r1[k]))
    if cap and not closed:
        bm.faces.new(rings[0][::-1])
        bm.faces.new(rings[-1])


def sweep(bm, path, prof, up=(0, 0, 1), closed_path=False, cap=True, scale=None):
    """Sweep a closed 2D profile (u, v) along a path; u = tangent x up (horizontal), v = u x tangent."""
    upv = Vector(up)
    P = [Vector(p) for p in path]
    n = len(P)
    rings = []
    for i in range(n):
        if closed_path:
            t = P[(i + 1) % n] - P[i - 1]
        else:
            t = P[min(i + 1, n - 1)] - P[max(i - 1, 0)]
        t.normalize()
        u = t.cross(upv)
        if u.length < 1e-6:
            u = t.cross(Vector((0, 1, 0)))
        u.normalize()
        v = u.cross(t).normalized()
        s = scale[i] if scale is not None else 1.0
        rings.append([bm.verts.new(P[i] + (u * a + v * b) * s) for a, b in prof])
    m = len(prof)
    faces = []
    for i in range(n if closed_path else n - 1):
        r0, r1 = rings[i], rings[(i + 1) % n]
        for k in range(m):
            faces.append(bm.faces.new((r0[k], r0[(k + 1) % m], r1[(k + 1) % m], r1[k])))
    if cap and not closed_path:
        faces.append(bm.faces.new(rings[0][::-1]))
        faces.append(bm.faces.new(rings[-1]))
        bmesh.ops.recalc_face_normals(bm, faces=faces)
    return faces


def revolve(bm, prof, n, axis="Y", closed_prof=False, cap_start=False, cap_end=False):
    """Lathe a (r, h) profile around axis Y (wheel axis) or Z. Returns rings."""
    rings = []
    for (r, h) in prof:
        ring = []
        for k in range(n):
            a = 2 * math.pi * k / n
            if axis == "Y":
                co = (r * math.sin(a), h, r * math.cos(a))
            elif axis == "X":
                co = (h, r * math.sin(a), r * math.cos(a))
            else:
                co = (r * math.cos(a), r * math.sin(a), h)
            ring.append(bm.verts.new(co))
        rings.append(ring)
    m = len(rings)
    for i in range(m if closed_prof else m - 1):
        r0, r1 = rings[i], rings[(i + 1) % m]
        for k in range(n):
            bm.faces.new((r0[k], r0[(k + 1) % n], r1[(k + 1) % n], r1[k]))
    if cap_start and prof[0][0] > 1e-6:
        bm.faces.new(rings[0][::-1])
    if cap_end and prof[-1][0] > 1e-6:
        bm.faces.new(rings[-1])
    return rings


def cylinder(bm, p0, p1, r, seg=12, r1=None):
    """Capped cylinder (or cone frustum) between two points."""
    st = _start(bm)
    L = (Vector(p1) - Vector(p0)).length
    revolve(bm, [(r, 0.0), (r1 if r1 is not None else r, L)], seg, axis="Z", cap_start=True, cap_end=True)
    d = (Vector(p1) - Vector(p0)).normalized()
    q = Vector((0, 0, 1)).rotation_difference(d)
    xform(bm, Matrix.Translation(p0) @ q.to_matrix().to_4x4(), st)


def lerp_table(table, x):
    """Piecewise-linear lookup in [(x, y), ...] sorted by x."""
    if x <= table[0][0]:
        return table[0][1]
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x <= x1:
            t = (x - x0) / (x1 - x0)
            return y0 + (y1 - y0) * t
    return table[-1][1]


def text_mesh(body, size, extrude, font_align="CENTER"):
    """Text -> mesh data (default Bfont). Glyphs lie in XY, facing +Z, extruded +-extrude."""
    cu = bpy.data.curves.new("_txt", "FONT")
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = font_align
    cu.align_y = "CENTER"
    cu.resolution_u = 3
    ob = bpy.data.objects.new("_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    return me


def mesh_into_bm(bm, me, M):
    st = _start(bm)
    tmp = bmesh.new()
    tmp.from_mesh(me)
    bmesh.ops.transform(tmp, matrix=M, verts=tmp.verts)
    me2 = bpy.data.meshes.new("_tmp")
    tmp.to_mesh(me2)
    tmp.free()
    bm.from_mesh(me2)
    bpy.data.meshes.remove(me2)
    return st
