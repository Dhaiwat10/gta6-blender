"""Geometry / material helpers for build_houses.py (Keys stilt houses, cottage, shed).

Every building is a `Bld`: a set of `Part`s (one bmesh accumulator -> one mesh object with one
material and one obj.color). All parts share the building origin, so the object-space box
projection of the shared materials lines up across the building. A per-building deformer
(lean + roof sag) is applied to the parts flagged `deform` when the building is finished.
"""
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

import common


# ----------------------------------------------------------------------------- transforms

def frame(origin, u, v, w):
    """4x4 mapping local (a, b, c) -> origin + a*u + b*v + c*w."""
    u, v, w = Vector(u), Vector(v), Vector(w)
    return Matrix(((u.x, v.x, w.x, origin[0]),
                   (u.y, v.y, w.y, origin[1]),
                   (u.z, v.z, w.z, origin[2]),
                   (0, 0, 0, 1)))


def wall_frame(origin, u):
    """Vertical wall frame: local a = along wall (u), b = up, c = outward (u x up rotated)."""
    u = Vector((u[0], u[1], 0)).normalized()
    up = Vector((0, 0, 1))
    w = u.cross(up)            # u=+X -> w=-Y ; so callers pass u such that w points outward
    return frame(origin, u, up, w)


def T(x=0.0, y=0.0, z=0.0):
    return Matrix.Translation((x, y, z))


def Rz(deg):
    return Matrix.Rotation(math.radians(deg), 4, "Z")


# ----------------------------------------------------------------------------- part

class Part:
    def __init__(self, bld, key, mat, color=None, deform=True, auto=1.2, smooth=False):
        self.bld, self.key, self.mat, self.color = bld, key, mat, color
        self.deform, self.auto, self.smooth = deform, auto, smooth
        self.bm = bmesh.new()

    # -- low level --------------------------------------------------------------
    def _v(self, co, M):
        return self.bm.verts.new(M @ Vector(co) if M is not None else Vector(co))

    def poly(self, cos, M=None):
        vs = [self._v(c, M) for c in cos]
        if M is not None and M.to_3x3().determinant() < 0:
            vs = vs[::-1]
        try:
            f = self.bm.faces.new(vs)
            f.smooth = self.smooth
            return f
        except ValueError:
            return None

    def grid(self, c00, c10, c01, c11, nu=1, nv=1, M=None):
        """Bilinear patch; normal = (c10-c00) x (c01-c00)."""
        c00, c10, c01, c11 = Vector(c00), Vector(c10), Vector(c01), Vector(c11)
        flip = M is not None and M.to_3x3().determinant() < 0
        rows = []
        for j in range(nv + 1):
            t = j / nv
            a, b = c00.lerp(c01, t), c10.lerp(c11, t)
            rows.append([self._v(a.lerp(b, i / nu), M) for i in range(nu + 1)])
        for j in range(nv):
            for i in range(nu):
                q = [rows[j][i], rows[j][i + 1], rows[j + 1][i + 1], rows[j + 1][i]]
                if flip:
                    q = q[::-1]
                try:
                    f = self.bm.faces.new(q)
                    f.smooth = self.smooth
                except ValueError:
                    pass

    def _div(self, d):
        if self.auto is None:
            return 1
        return max(1, int(math.ceil(abs(d) / self.auto - 1e-6)))

    # -- primitives ---------------------------------------------------------------
    def box(self, mn, mx, M=None, div=None):
        x0, y0, z0 = mn
        x1, y1, z1 = mx
        if x0 > x1: x0, x1 = x1, x0
        if y0 > y1: y0, y1 = y1, y0
        if z0 > z1: z0, z1 = z1, z0
        if div is None:
            div = (self._div(x1 - x0), self._div(y1 - y0), self._div(z1 - z0))
        nx, ny, nz = div
        g = self.grid
        g((x0, y0, z0), (x0, y1, z0), (x1, y0, z0), (x1, y1, z0), ny, nx, M)   # -Z
        g((x0, y0, z1), (x1, y0, z1), (x0, y1, z1), (x1, y1, z1), nx, ny, M)   # +Z
        g((x0, y0, z0), (x1, y0, z0), (x0, y0, z1), (x1, y0, z1), nx, nz, M)   # -Y
        g((x0, y1, z0), (x0, y1, z1), (x1, y1, z0), (x1, y1, z1), nz, nx, M)   # +Y
        g((x0, y0, z0), (x0, y0, z1), (x0, y1, z0), (x0, y1, z1), nz, ny, M)   # -X
        g((x1, y0, z0), (x1, y1, z0), (x1, y0, z1), (x1, y1, z1), ny, nz, M)   # +X

    def hexa(self, co, M=None, skip=()):
        """8 corners in box order (bottom ccw from -x-y, then top). skip: face indices to omit."""
        bm = self.bm
        if M is not None:
            co = [M @ Vector(c) for c in co]
        vs = [bm.verts.new(Vector(c)) for c in co]
        # orientation check: signed volume of the hexahedron's frame
        e1 = vs[1].co - vs[0].co
        e2 = vs[3].co - vs[0].co
        e3 = vs[4].co - vs[0].co
        flip = e1.cross(e2).dot(e3) < 0
        fidx = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        for k, f in enumerate(fidx):
            if k in skip:
                continue
            if flip:
                f = f[::-1]
            try:
                fa = bm.faces.new([vs[i] for i in f])
                fa.smooth = self.smooth
            except ValueError:
                pass

    def obox(self, c, U, V, W, hu, hv, hw):
        """Oriented box centred at c with unit axes U, V, W and half sizes."""
        c, U, V, W = Vector(c), Vector(U), Vector(V), Vector(W)
        co = []
        for sw in (-1, 1):
            for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                co.append(c + U * (su * hu) + V * (sv * hv) + W * (sw * hw))
        self.hexa(co)

    def bar(self, p0, p1, w, h, up=(0, 0, 1), segs=None, roll=0.0):
        """Rectangular member from p0 to p1, width w (side), height h (toward `up`)."""
        p0, p1 = Vector(p0), Vector(p1)
        ax = p1 - p0
        L = ax.length
        if L < 1e-6:
            return
        a = ax / L
        upv = Vector(up)
        if abs(a.dot(upv.normalized())) > 0.98:
            upv = Vector((1, 0, 0)) if abs(a.x) < 0.9 else Vector((0, 1, 0))
        side = a.cross(upv).normalized()
        upv = side.cross(a).normalized()
        if roll:
            q = Matrix.Rotation(roll, 3, a)
            side, upv = q @ side, q @ upv
        n = segs if segs is not None else self._div(L)
        for i in range(n):
            s0, s1 = p0 + ax * (i / n), p0 + ax * ((i + 1) / n)
            self.obox((s0 + s1) / 2, a, side, upv, L / n / 2, w / 2, h / 2)

    def cyl(self, p0, p1, r0, r1=None, n=10, caps=True, ang0=0.0, smooth=None):
        bm = self.bm
        p0, p1 = Vector(p0), Vector(p1)
        r1 = r0 if r1 is None else r1
        ax = p1 - p0
        if ax.length < 1e-9:
            return
        z = ax.normalized()
        x = Vector((0, 0, 1)).cross(z)
        if x.length < 1e-6:
            x = Vector((1, 0, 0))
        x.normalize()
        y = z.cross(x)
        sm = self.smooth if smooth is None else smooth
        a = [ang0 + 2 * math.pi * i / n for i in range(n)]
        ring0 = [bm.verts.new(p0 + (x * math.cos(t) + y * math.sin(t)) * r0) for t in a]
        ring1 = [bm.verts.new(p1 + (x * math.cos(t) + y * math.sin(t)) * r1) for t in a]
        for i in range(n):
            j = (i + 1) % n
            f = bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))
            f.smooth = sm
        if caps:
            if r0 > 0:
                bm.faces.new(ring0[::-1])
            if r1 > 0:
                bm.faces.new(ring1)

    def tube(self, pts, r, n=6, caps=False):
        """Circle swept along a polyline (parallel transport)."""
        bm = self.bm
        pts = [Vector(p) for p in pts]
        if len(pts) < 2:
            return
        tans = []
        for i in range(len(pts)):
            a = pts[max(i - 1, 0)]
            b = pts[min(i + 1, len(pts) - 1)]
            tans.append((b - a).normalized())
        x = tans[0].orthogonal().normalized()
        rings = []
        for i, p in enumerate(pts):
            if i > 0:
                x = (x - tans[i] * x.dot(tans[i])).normalized()
            y = tans[i].cross(x)
            rings.append([bm.verts.new(p + (x * math.cos(2 * math.pi * k / n) + y * math.sin(2 * math.pi * k / n)) * r)
                          for k in range(n)])
        for i in range(len(rings) - 1):
            for k in range(n):
                k2 = (k + 1) % n
                f = bm.faces.new((rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]))
                f.smooth = True
        if caps:
            bm.faces.new(rings[0][::-1])
            bm.faces.new(rings[-1])

    def loft(self, sections, closed_ends=True, smooth=True):
        """sections: list of rings (lists of points, equal length, ccw seen from +axis)."""
        bm = self.bm
        rings = [[bm.verts.new(Vector(p)) for p in s] for s in sections]
        n = len(rings[0])
        for i in range(len(rings) - 1):
            for k in range(n):
                k2 = (k + 1) % n
                try:
                    f = bm.faces.new((rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]))
                    f.smooth = smooth
                except ValueError:
                    pass
        if closed_ends:
            for ring, rev in ((rings[0], True), (rings[-1], False)):
                try:
                    bm.faces.new(ring[::-1] if rev else ring)
                except ValueError:
                    pass

    def sphere(self, c, r, nu=8, nv=5, sz=1.0):
        rings = []
        c = Vector(c)
        for i in range(1, nv):
            th = math.pi * i / nv
            rings.append([c + Vector((r * math.sin(th) * math.cos(2 * math.pi * j / nu),
                                      r * math.sin(th) * math.sin(2 * math.pi * j / nu),
                                      r * sz * math.cos(th))) for j in range(nu)])
        bm = self.bm
        vr = [[bm.verts.new(p) for p in ring] for ring in rings]
        top, bot = bm.verts.new(c + Vector((0, 0, r * sz))), bm.verts.new(c - Vector((0, 0, r * sz)))
        for j in range(nu):
            k = (j + 1) % nu
            bm.faces.new((top, vr[0][j], vr[0][k])).smooth = True
            bm.faces.new((bot, vr[-1][k], vr[-1][j])).smooth = True
        for i in range(len(vr) - 1):
            for j in range(nu):
                k = (j + 1) % nu
                bm.faces.new((vr[i][j], vr[i + 1][j], vr[i + 1][k], vr[i][k])).smooth = True


# ----------------------------------------------------------------------------- building

class Bld:
    """One building = AST_<name> collection + LGT_<name> child + one root Empty."""

    def __init__(self, name, seed=1):
        self.name = name
        self.parts = {}
        self.lights = []      # (name, kind, loc, dir, params)
        self.rng = random.Random(seed)
        self.deformer = None  # callable(Vector)->Vector
        self.footprint = None  # (x0, y0, x1, y1) of the building (for centring); set by builder

    def part(self, key, mat, color=None, deform=True, auto=1.2, smooth=False):
        p = self.parts.get(key)
        if p is None:
            p = Part(self, key, mat, color, deform, auto, smooth)
            self.parts[key] = p
        return p

    def light(self, name, loc, direction, energy, color, size=0.12, shape="DISK", spread=160.0):
        self.lights.append(dict(name=name, loc=Vector(loc), dir=Vector(direction), energy=energy,
                                color=color, size=size, shape=shape, spread=spread))

    def finish(self, centre=True):
        coll = common.new_collection("AST_" + self.name)
        lgt = common.new_collection("LGT_" + self.name, coll)
        root = bpy.data.objects.new(self.name + "_Root", None)
        root.empty_display_type = "PLAIN_AXES"
        root.empty_display_size = 1.0
        common.link_obj(root, coll)
        shift = Vector((0, 0, 0))
        if centre and self.footprint is not None:
            x0, y0, x1, y1 = self.footprint
            shift = Vector((-(x0 + x1) / 2, -(y0 + y1) / 2, 0))
        objs = []
        for key, p in self.parts.items():
            bm = p.bm
            if len(bm.faces) == 0:
                bm.free()
                continue
            if p.deform and self.deformer is not None:
                for v in bm.verts:
                    v.co = self.deformer(v.co)
            for v in bm.verts:
                v.co += shift
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces) if False else None
            name = "%s_%s" % (self.name, key)
            me = bpy.data.meshes.new(name)
            bm.to_mesh(me)
            bm.free()
            me.update()
            ob = bpy.data.objects.new(name, me)
            me.materials.append(p.mat)
            if p.color is not None:
                c = p.color
                ob.color = (c[0], c[1], c[2], 1.0)
            common.link_obj(ob, coll)
            ob.parent = root
            objs.append(ob)
        for L in self.lights:
            ld = bpy.data.lights.new(self.name + "_" + L["name"], "AREA")
            ld.shape = L["shape"]
            ld.size = L["size"]
            ld.energy = L["energy"]
            ld.color = L["color"]
            try:
                ld.spread = math.radians(L["spread"])
            except Exception:
                pass
            ob = bpy.data.objects.new(self.name + "_" + L["name"], ld)
            ob.location = L["loc"] + shift
            d = L["dir"].normalized()
            ob.rotation_mode = "QUATERNION"
            ob.rotation_quaternion = (-d).to_track_quat("Z", "Y")
            common.link_obj(ob, lgt)
            ob.parent = root
        coll["footprint"] = list(self.footprint) if self.footprint else []
        self.coll, self.root, self.objects = coll, root, objs
        return coll


def tri_count(coll):
    n = 0
    for ob in coll.all_objects:
        if ob.type == "MESH":
            me = ob.data
            me.calc_loop_triangles()
            n += len(me.loop_triangles)
    return n


# ----------------------------------------------------------------------------- materials

_M = {}


def mat(name):
    """Library material through common.get_material (cached)."""
    if name not in _M:
        _M[name] = common.get_material(name)
    return _M[name]


def _new_mat(name):
    m = bpy.data.materials.get(name)
    if m is not None:
        return m, False
    m = bpy.data.materials.new(name)
    return m, True


def _bsdf(m):
    return next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def interior_material(name, wall=(0.55, 0.45, 0.35), shade=0.55):
    """Unlit room seen through a window: diffuse, darker toward the floor (never a void)."""
    m, new = _new_mat("M_House_Interior_" + name)
    if not new:
        return m
    nt = m.node_tree
    b = _bsdf(m)
    b.inputs["Roughness"].default_value = 0.9
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 1.3
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (wall[0] * shade * 0.6, wall[1] * shade * 0.6, wall[2] * shade * 0.6, 1)
    ramp.color_ramp.elements[1].color = (*wall, 1)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    m.diffuse_color = (*wall, 1)
    return m


def emissive_room(name, color, strength, wall=(0.6, 0.5, 0.4)):
    """M_Emis_<name>: common.emissive_material (LIGHTS_ON) + a diffuse room surface under it.
    Emission varies with a soft noise so lit rooms are not flat colour cards."""
    m = common.emissive_material(name, color=color, strength=strength)
    if m.get("houses_built"):
        return m
    nt = m.node_tree
    nodes, links = nt.nodes, nt.links
    em = next(n for n in nodes if n.type == "EMISSION")
    out = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
    mul = next(n for n in nodes if n.type == "MATH")
    tc = nodes.new("ShaderNodeTexCoord"); tc.location = (-600, -300)
    noise = nodes.new("ShaderNodeTexNoise"); noise.location = (-400, -300)
    noise.inputs["Scale"].default_value = 1.6
    links.new(tc.outputs["Object"], noise.inputs["Vector"])
    mr = nodes.new("ShaderNodeMapRange"); mr.location = (-200, -300)
    mr.inputs["To Min"].default_value = 0.45
    mr.inputs["To Max"].default_value = 1.35
    links.new(noise.outputs["Fac"], mr.inputs["Value"])
    mul2 = nodes.new("ShaderNodeMath"); mul2.operation = "MULTIPLY"; mul2.location = (100, -250)
    links.new(mul.outputs[0], mul2.inputs[0])
    links.new(mr.outputs["Result"], mul2.inputs[1])
    links.new(mul2.outputs[0], em.inputs["Strength"])
    b = nodes.new("ShaderNodeBsdfPrincipled"); b.location = (150, 300)
    b.inputs["Base Color"].default_value = (*wall, 1)
    b.inputs["Roughness"].default_value = 0.9
    add = nodes.new("ShaderNodeAddShader"); add.location = (350, 100)
    links.new(b.outputs[0], add.inputs[0])
    links.new(em.outputs[0], add.inputs[1])
    out.location = (550, 100)
    links.new(add.outputs[0], out.inputs["Surface"])
    m["houses_built"] = True
    return m


def emissive_bulb(name, color, strength):
    return common.emissive_material(name, color=color, strength=strength)


def curtain_material(name, color):
    """Thin fabric: diffuse + translucent so a lit room glows through it."""
    m, new = _new_mat("M_House_Curtain_" + name)
    if not new:
        return m
    nt = m.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    b = _bsdf(m)
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = 0.95
    tr = nt.nodes.new("ShaderNodeBsdfTranslucent")
    tr.inputs["Color"].default_value = (*color, 1)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = 0.45
    nt.links.new(b.outputs[0], mix.inputs[1])
    nt.links.new(tr.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    m.diffuse_color = (*color, 1)
    return m


def screen_material():
    """Insect screen: dark mesh, mostly see-through."""
    m, new = _new_mat("M_House_Screen")
    if not new:
        return m
    nt = m.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    b = _bsdf(m)
    b.inputs["Base Color"].default_value = (0.02, 0.02, 0.02, 1)
    b.inputs["Roughness"].default_value = 0.7
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = 0.55
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(b.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    m.diffuse_color = (0.1, 0.1, 0.1, 0.5)
    return m


def streak_material(name, color, axis, density=0.55, strength=0.85, top_fade=False):
    """Alpha decal of downslope streaks (rust on roofs, grime on walls, stain on piles).
    axis: object axis the streaks run along ('X', 'Y' or 'Z'). Object coordinates, metres."""
    m, new = _new_mat("M_House_" + name)
    if not new:
        return m
    nt = m.node_tree
    nodes, links = nt.nodes, nt.links
    b = _bsdf(m)
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = 0.85
    tc = nodes.new("ShaderNodeTexCoord")
    mp = nodes.new("ShaderNodeMapping")
    # streaks are long along `axis`; for roof streaks Z is long too (the slope climbs in Z)
    sc = {"X": (0.5, 16.0, 0.5), "Y": (16.0, 0.5, 0.5), "Z": (14.0, 14.0, 0.5)}[axis]
    mp.inputs["Scale"].default_value = sc
    links.new(tc.outputs["Object"], mp.inputs["Vector"])
    n1 = nodes.new("ShaderNodeTexNoise")
    n1.inputs["Scale"].default_value = 1.0
    n1.inputs["Detail"].default_value = 3.0
    links.new(mp.outputs["Vector"], n1.inputs["Vector"])
    # large patches decide where streaks occur
    n2 = nodes.new("ShaderNodeTexNoise")
    n2.inputs["Scale"].default_value = 0.45
    links.new(tc.outputs["Object"], n2.inputs["Vector"])
    r1 = nodes.new("ShaderNodeMapRange")
    r1.inputs["From Min"].default_value = density
    r1.inputs["From Max"].default_value = density + 0.18
    links.new(n1.outputs["Fac"], r1.inputs["Value"])
    r2 = nodes.new("ShaderNodeMapRange")
    r2.inputs["From Min"].default_value = 0.42
    r2.inputs["From Max"].default_value = 0.62
    links.new(n2.outputs["Fac"], r2.inputs["Value"])
    mul = nodes.new("ShaderNodeMath"); mul.operation = "MULTIPLY"
    links.new(r1.outputs["Result"], mul.inputs[0])
    links.new(r2.outputs["Result"], mul.inputs[1])
    mul2 = nodes.new("ShaderNodeMath"); mul2.operation = "MULTIPLY"
    mul2.inputs[1].default_value = strength
    links.new(mul.outputs[0], mul2.inputs[0])
    last = mul2
    if top_fade:   # stain fading upward in object z (pile bases)
        sep = nodes.new("ShaderNodeSeparateXYZ")
        links.new(tc.outputs["Object"], sep.inputs[0])
        fr = nodes.new("ShaderNodeMapRange")
        fr.inputs["From Min"].default_value = 0.05
        fr.inputs["From Max"].default_value = 0.75
        fr.inputs["To Min"].default_value = 1.0
        fr.inputs["To Max"].default_value = 0.0
        links.new(sep.outputs["Z"], fr.inputs["Value"])
        add = nodes.new("ShaderNodeMath"); add.operation = "MULTIPLY_ADD"
        links.new(fr.outputs["Result"], add.inputs[0])
        add.inputs[1].default_value = 0.75
        links.new(mul2.outputs[0], add.inputs[2])
        cl = nodes.new("ShaderNodeClamp")
        links.new(add.outputs[0], cl.inputs["Value"])
        mm = nodes.new("ShaderNodeMath"); mm.operation = "MULTIPLY"
        links.new(cl.outputs[0], mm.inputs[0])
        links.new(fr.outputs["Result"], mm.inputs[1])
        last = mm
    links.new(last.outputs[0], b.inputs["Alpha"])
    m.diffuse_color = (*color, 0.5)
    try:
        m.surface_render_method = "DITHERED"
    except Exception:
        pass
    return m


def flat_material(name, color, rough=0.6, metal=0.0):
    m, new = _new_mat("M_House_" + name)
    if new:
        b = _bsdf(m)
        b.inputs["Base Color"].default_value = (*color, 1)
        b.inputs["Roughness"].default_value = rough
        b.inputs["Metallic"].default_value = metal
        m.diffuse_color = (*color, 1)
    return m
