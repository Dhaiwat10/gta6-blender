"""Materials authored by the highway/bridge asset (build_highway.py).

M_Road_Asphalt      procedural sun-bleached asphalt + thermoplastic markings + wear (object coords)
M_Road_BridgeDeck   tined concrete riding surface, same markings, joint staining at every pier
M_HW_Concrete       M_Concrete_New (library) copied at build time + attribute-driven extras:
                    per-segment/per-pier tint, joint leaks, scupper weeps, tyre scuffs, guano
M_HW_Marker_Body / M_HW_Marker_Lens, M_HW_GaugeBoard, M_HW_GaugeNumerals, M_HW_DrainHole,
M_HW_TerminalSheeting

The road surfaces read world/object position directly: x = along the road, y = lateral
(centreline y = 0), so all road objects must stay at the origin, unrotated.
"""
import bpy

import common

# --- layout constants shared with the build script (spec 4.1 / 4.2)
LANE_CENTRES = (-1.8, 1.8)
WHEEL_PATHS = (-2.7, -0.9, 0.9, 2.7)
JOINT_X0, SPAN = 20.0, 320.0 / 9.0
SCUPPER_PITCH = SPAN / 2.0
SCUPPER_OFF_N, SCUPPER_OFF_S = 9.0, 13.0
GAUGE_CLEAR_M = None   # set by build script (clearance at z=0 under the nav span)


class NB:
    """Tiny shader node builder."""

    def __init__(self, mat):
        self.t = mat.node_tree
        self.n = self.t.nodes
        self.l = self.t.links
        self._k = 0

    def node(self, typ, **kw):
        nd = self.n.new(typ)
        for k, v in kw.items():
            setattr(nd, k, v)
        nd.location = (-200 * (self._k // 25) - 400, -180 * (self._k % 25))
        self._k += 1
        return nd

    def put(self, sock, val):
        if val is None:
            return
        if isinstance(val, bpy.types.NodeSocket):
            self.l.new(val, sock)
            return
        if sock.type == "RGBA":
            if isinstance(val, (int, float)):
                val = (val, val, val, 1.0)
            elif len(val) == 3:
                val = (val[0], val[1], val[2], 1.0)
        elif sock.type == "VECTOR" and isinstance(val, (int, float)):
            val = (val, val, val)
        sock.default_value = val

    # ---- scalar math
    def m(self, op, a, b=None, c=None, clamp=False):
        nd = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.put(nd.inputs[0], a)
        if b is not None:
            self.put(nd.inputs[1], b)
        if c is not None:
            self.put(nd.inputs[2], c)
        return nd.outputs[0]

    def add(self, a, b): return self.m("ADD", a, b)
    def sub(self, a, b): return self.m("SUBTRACT", a, b)
    def mul(self, a, b): return self.m("MULTIPLY", a, b)
    def div(self, a, b): return self.m("DIVIDE", a, b)
    def mad(self, a, b, c): return self.m("MULTIPLY_ADD", a, b, c)       # a*b + c
    def mx(self, a, b): return self.m("MAXIMUM", a, b)
    def mn(self, a, b): return self.m("MINIMUM", a, b)
    def ab(self, a): return self.m("ABSOLUTE", a)
    def inv(self, a): return self.m("SUBTRACT", 1.0, a)
    def floor(self, a): return self.m("FLOOR", a)
    def fract(self, a): return self.m("FRACT", a)
    def gt(self, a, b): return self.m("GREATER_THAN", a, b)
    def clamp01(self, a): return self.m("ADD", a, 0.0, clamp=True)

    def lerp(self, a, b, f):
        nd = self.node("ShaderNodeMix", data_type="FLOAT", clamp_factor=True)
        self.put(nd.inputs[0], f)
        self.put(nd.inputs[2], a)
        self.put(nd.inputs[3], b)
        return nd.outputs[0]

    def mr(self, v, a, b, c=0.0, d=1.0, interp="LINEAR", clamp=True):
        nd = self.node("ShaderNodeMapRange", interpolation_type=interp, clamp=clamp)
        for i, val in zip(range(5), (v, a, b, c, d)):
            self.put(nd.inputs[i], val)
        return nd.outputs[0]

    def ss(self, v, a, b):           # smoothstep 0..1
        return self.mr(v, a, b, 0.0, 1.0, "SMOOTHSTEP")

    def band(self, v, lo, hi, soft):
        return self.mul(self.ss(v, self.sub(lo, soft) if not isinstance(lo, (int, float)) else lo - soft,
                                self.add(lo, soft) if not isinstance(lo, (int, float)) else lo + soft),
                        self.inv(self.ss(v, hi - soft, hi + soft)))

    # ---- vectors
    def vec(self, x, y, z):
        nd = self.node("ShaderNodeCombineXYZ")
        for i, v in enumerate((x, y, z)):
            self.put(nd.inputs[i], v)
        return nd.outputs[0]

    def sep(self, v):
        nd = self.node("ShaderNodeSeparateXYZ")
        self.put(nd.inputs[0], v)
        return nd.outputs[0], nd.outputs[1], nd.outputs[2]

    def vm(self, op, a, b=None):
        nd = self.node("ShaderNodeVectorMath", operation=op)
        self.put(nd.inputs[0], a)
        if b is not None:
            self.put(nd.inputs[1], b)
        return nd.outputs["Value"] if op in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else nd.outputs["Vector"]

    # ---- textures
    def noise(self, vec, scale=1.0, detail=2.0, rough=0.5, dim="3D", w=None, distort=0.0):
        nd = self.node("ShaderNodeTexNoise", noise_dimensions=dim)
        if dim != "1D":
            self.put(nd.inputs["Vector"], vec)
        if w is not None:
            self.put(nd.inputs["W"], w)
        self.put(nd.inputs["Scale"], scale)
        self.put(nd.inputs["Detail"], detail)
        self.put(nd.inputs["Roughness"], rough)
        self.put(nd.inputs["Distortion"], distort)
        return nd.outputs["Factor"]

    def n1(self, w, scale=1.0, detail=2.0, rough=0.5):
        return self.noise(None, scale, detail, rough, dim="1D", w=w)

    def voronoi(self, vec, scale, feature="F1", out="Distance", rand=1.0):
        nd = self.node("ShaderNodeTexVoronoi", feature=feature)
        self.put(nd.inputs["Vector"], vec)
        self.put(nd.inputs["Scale"], scale)
        self.put(nd.inputs["Randomness"], rand)
        return nd.outputs[out]

    def white(self, w):
        nd = self.node("ShaderNodeTexWhiteNoise", noise_dimensions="1D")
        self.put(nd.inputs["W"], w)
        return nd.outputs["Value"]

    def attr(self, name, out="Factor"):
        nd = self.node("ShaderNodeAttribute", attribute_type="GEOMETRY", attribute_name=name)
        return nd.outputs[out]

    # ---- colour
    def mixc(self, f, a, b, blend="MIX"):
        nd = self.node("ShaderNodeMix", data_type="RGBA", blend_type=blend, clamp_factor=True)
        self.put(nd.inputs[0], f)
        self.put(nd.inputs[6], a)
        self.put(nd.inputs[7], b)
        return nd.outputs[2]

    def cmul(self, a, b):
        return self.mixc(1.0, a, b, "MULTIPLY")

    def gray(self, v, tint=(1.0, 1.0, 1.0)):
        return self.vm("MULTIPLY", self.vec(v, v, v), tint)

    def principled(self, col, rough, height=None, bump_dist=1.0, bump_strength=1.0, **extra):
        p = self.node("ShaderNodeBsdfPrincipled")
        self.put(p.inputs["Base Color"], col)
        self.put(p.inputs["Roughness"], rough)
        if height is not None:
            bp = self.node("ShaderNodeBump")
            self.put(bp.inputs["Height"], height)
            self.put(bp.inputs["Distance"], bump_dist)
            self.put(bp.inputs["Strength"], bump_strength)
            self.l.new(bp.outputs["Normal"], p.inputs["Normal"])
        for k, v in extra.items():
            self.put(p.inputs[k.replace("_", " ")], v)
        o = self.node("ShaderNodeOutputMaterial")
        o.location = (400, 0)
        p.location = (100, 0)
        self.l.new(p.outputs[0], o.inputs["Surface"])
        return p


def fresh(name):
    old = bpy.data.materials.get(name)
    if old is not None:
        old.name = name + "__old"
        bpy.data.materials.remove(old)
    mat = bpy.data.materials.new(name)
    mat.node_tree.nodes.clear()
    return mat, NB(mat)


# =========================================================================== road surfaces
def road_material(name="M_Road_Asphalt", deck=False):
    mat, b = fresh(name)
    tc = b.node("ShaderNodeTexCoord")
    P = tc.outputs["Object"]
    x, y, z = b.sep(P)
    ay = b.ab(y)
    edge_w = 5.6 if deck else 5.5

    # ------------------------------------------------------------- base surface
    if deck:
        n1 = b.noise(P, 0.3, 3, 0.55)
        n2 = b.noise(P, 3.5, 4, 0.6)
        n3 = b.noise(P, 70.0, 2, 0.5)
        v = b.mul(b.mul(b.mad(n1, 0.24, 0.86), b.mad(n2, 0.14, 0.93)), b.mul(b.mad(n3, 0.12, 0.94), 0.30))
        spk = b.voronoi(P, 260.0, out="Color")
        spk = b.ss(b.sep(spk)[0], 0.82, 0.9)
        v = b.mul(v, b.mad(spk, -0.35, 1.0))
        base = b.gray(v, (1.0, 0.975, 0.93))
        rough = b.mad(n2, 0.08, 0.78)
        # transverse tining grooves, ~19 mm pitch with jitter; untined 0.35 m gutter strip
        t = b.add(b.mul(x, 52.0), b.mul(b.n1(x, 2.3, 2), 2.0))
        t = b.add(t, b.mul(y, 0.04))
        g = b.fract(t)
        groove = b.mul(b.ss(g, 0.78, 0.84), b.inv(b.ss(g, 0.90, 0.96)))
        tmask = b.mul(b.inv(b.ss(ay, edge_w - 0.42, edge_w - 0.3)), b.mr(b.noise(P, 0.8, 2), 0.3, 0.6, 0.55, 1.0))
        h = b.add(b.mul(b.mul(groove, tmask), -0.0028), b.mul(n3, 0.0006))
        stone = b.mul(spk, 0.0)
    else:
        vc = b.voronoi(P, 150.0, out="Color")
        vd = b.voronoi(P, 150.0, out="Distance")
        cr = b.sep(vc)[0]
        stone = b.ss(cr, 0.42, 0.52)
        relief = b.inv(b.ss(vd, 0.12, 0.42))
        sr = b.mul(stone, relief)
        chip = b.mad(b.sep(vc)[1], 0.16, 0.26)          # each chip its own shade
        binder = b.mad(b.noise(P, 30.0, 2), 0.05, 0.095)
        v = b.lerp(binder, chip, b.mul(sr, 0.9))
        m1 = b.noise(P, 0.11, 3, 0.55)
        m2 = b.noise(P, 1.2, 3, 0.55)
        v = b.mul(v, b.mul(b.mad(m1, 0.30, 0.85), b.mad(m2, 0.16, 0.92)))
        base = b.gray(v, (1.0, 0.985, 0.955))
        rough = b.mad(b.noise(P, 6.0, 2), 0.08, 0.84)
        h = b.add(b.mul(sr, 0.0035), b.mul(b.noise(P, 45.0, 2), 0.0012))
        stone = sr

    # ------------------------------------------------------------- wheel paths / oil
    wob = b.mul(b.sub(b.n1(x, 0.04, 2), 0.5), 0.35)
    yy = b.add(y, wob)
    wp = None
    for c in WHEEL_PATHS:
        d = b.ab(b.sub(yy, c))
        k = b.mr(d, 0.18, 0.55, 1.0, 0.0, "SMOOTHSTEP")
        wp = k if wp is None else b.add(wp, k)
    wp = b.mul(wp, b.mr(b.noise(b.vec(b.mul(x, 0.3), b.mul(y, 2.0), 0.0), 1.0, 3), 0.3, 0.7, 0.55, 1.0))
    if deck:
        base = b.mixc(b.mul(wp, 0.45), base, (0.075, 0.072, 0.068))   # rubber deposit on concrete
        rough = b.lerp(rough, 0.58, wp)
    else:
        base = b.vm("SCALE", base, None) if False else base
        base = b.mixc(b.mul(wp, 0.38), base, b.vm("MULTIPLY", base, (0.55, 0.55, 0.56)))
        rough = b.lerp(rough, 0.55, wp)
        h = b.mul(h, b.mad(wp, -0.55, 1.0))

    oil = None
    for c in LANE_CENTRES:
        d = b.ab(b.sub(yy, c))
        k = b.mr(d, 0.10, 0.42, 1.0, 0.0, "SMOOTHSTEP")
        oil = k if oil is None else b.add(oil, k)
    spots = b.ss(b.noise(b.vec(b.mul(x, 1.3), b.mul(y, 4.5), 0.0), 1.0, 3, 0.6), 0.5, 0.68)
    blot = b.ss(b.noise(b.vec(b.mul(x, 0.12), b.mul(y, 0.5), 2.0), 1.0, 2), 0.35, 0.6)
    oil = b.mul(oil, b.mad(spots, 0.75, 0.25))
    oil = b.mul(oil, b.mad(blot, 0.6, 0.4))
    base = b.mixc(b.mul(oil, 0.55), base, (0.035, 0.033, 0.031))
    rough = b.lerp(rough, 0.42, b.mul(oil, 0.8))

    # ------------------------------------------------------------- patches (asphalt only)
    if not deck:
        for (Lp, seed, lmin, lvar, small) in ((41.0, 3.1, 2.5, 7.0, False), (67.0, 9.7, 0.9, 0.9, True)):
            cp = b.floor(b.div(x, Lp))
            q = [b.white(b.add(cp, seed + 13.37 * i)) for i in range(6)]
            present = b.gt(q[0], 0.5 if not small else 0.55)
            x0 = b.add(b.mul(cp, Lp), b.mad(q[1], Lp - 12.0, 2.0))
            x1 = b.add(x0, b.mad(q[2], lvar, lmin))
            east = b.gt(q[3], 0.5)
            if small:
                yc = b.mad(q[4], 6.0, -3.0)
                y0 = b.sub(yc, b.mad(q[5], 0.5, 0.45))
                y1 = b.add(yc, b.mad(q[5], 0.5, 0.45))
            else:
                y0 = b.lerp(b.mad(q[4], 0.5, 0.3), b.mad(q[4], 0.4, -3.45), east)
                y1 = b.lerp(b.mad(q[5], -0.4, 3.45), b.mad(q[5], -0.4, -0.3), east)
            ew = b.mul(b.sub(b.noise(P, 3.0, 2), 0.5), 0.05)
            dmin = b.mn(b.mn(b.sub(x, x0), b.sub(x1, x)), b.mn(b.sub(y, y0), b.sub(y1, y)))
            dmin = b.add(dmin, ew)
            inside = b.mul(b.ss(dmin, -0.005, 0.005), present)
            seal = b.mul(b.mul(b.ss(dmin, -0.05, -0.02), b.inv(b.ss(dmin, 0.02, 0.05))), present)
            pv = b.mad(b.noise(P, 25.0, 2), 0.03, 0.07)
            pcol = b.gray(pv, (1.0, 0.99, 0.97))
            base = b.mixc(inside, base, pcol)
            rough = b.lerp(rough, 0.78, inside)
            h = b.lerp(h, b.mul(b.noise(P, 60.0, 2), 0.0012), inside)
            base = b.mixc(b.mul(seal, 0.9), base, (0.025, 0.024, 0.023))
            rough = b.lerp(rough, 0.35, seal)

    # ------------------------------------------------------------- markings (spec 4.1)
    ew = b.add(b.mul(b.sub(b.noise(b.vec(x, b.mul(y, 0.2), 0.0), 7.0, 2), 0.5), 0.014),
               b.mul(b.sub(b.noise(P, 45.0, 2), 0.5), 0.006))
    ae = b.add(ay, ew)
    yel = b.band(ae, 0.05, 0.15, 0.003)
    wht = b.band(ae, 3.575, 3.725, 0.003)
    wbig = b.ss(b.noise(b.vec(b.mul(x, 0.45), b.mul(y, 3.0), 5.0), 1.0, 4, 0.62), 0.53, 0.66)
    wfine = b.ss(b.noise(P, 16.0, 3, 0.7), 0.56, 0.7)
    if not deck:
        wfine = b.mx(wfine, b.mul(stone, 0.9))           # aggregate tops poke through
    keep = b.mul(b.inv(wbig), b.mad(wfine, -0.85, 1.0))
    tcr = b.voronoi(b.vec(x, b.mul(y, 1.6), 0.0), 7.0, "DISTANCE_TO_EDGE")
    tcrack = b.mul(b.inv(b.ss(tcr, 0.004, 0.011)), b.ss(b.noise(P, 1.3, 3), 0.45, 0.62))
    my = b.mul(yel, keep)
    mw = b.mul(wht, keep)
    fade = b.noise(P, 0.6, 3)
    ycol = b.mixc(b.mad(fade, 0.3, 0.15), (0.62, 0.37, 0.045), (0.52, 0.42, 0.20))
    wcol = b.gray(b.mad(fade, 0.12, 0.56), (1.0, 0.99, 0.965))
    base = b.mixc(my, base, ycol)
    base = b.mixc(mw, base, wcol)
    mk = b.add(my, mw)
    base = b.mixc(b.mul(b.mul(tcrack, mk), 0.45), base, (0.06, 0.06, 0.06))
    rough = b.lerp(rough, 0.5, mk)
    h = b.add(h, b.mul(b.add(yel, wht), b.mad(keep, 0.0022, 0.0006)))
    h = b.sub(h, b.mul(b.mul(tcrack, mk), 0.0015))

    # ------------------------------------------------------------- sand at the edges
    sn = b.noise(P, 0.9, 3, 0.6)
    sn2 = b.noise(P, 7.0, 2, 0.5)
    sand = b.ss(b.add(ay, b.mul(b.sub(sn, 0.5), 0.9)), edge_w - 0.8, edge_w - 0.1)
    sand = b.mul(sand, b.ss(sn2, 0.3, 0.62))
    sand = b.add(sand, b.mul(b.ss(b.noise(P, 2.5, 3), 0.62, 0.78), 0.25))
    sand = b.clamp01(sand)
    base = b.mixc(b.mul(sand, 0.85), base, b.gray(b.mad(sn2, 0.1, 0.42), (1.0, 0.9, 0.72)))
    rough = b.lerp(rough, 0.95, sand)
    h = b.add(h, b.mul(sand, b.mul(sn2, 0.0015)))

    # ------------------------------------------------------------- edge ravel (land)
    if not deck:
        ez = b.ss(ay, edge_w - 0.55, edge_w - 0.1)
        al = b.inv(b.ss(b.voronoi(b.vec(x, y, 0.0), 3.5, "DISTANCE_TO_EDGE"), 0.01, 0.025))
        al = b.mul(b.mul(al, ez), b.ss(b.noise(P, 0.4, 2), 0.4, 0.55))
        base = b.mixc(b.mul(ez, 0.35), base, b.vm("MULTIPLY", base, (0.7, 0.7, 0.7)))
        base = b.mixc(b.mul(al, 0.85), base, (0.02, 0.02, 0.02))
        h = b.sub(h, b.mul(al, 0.004))

    # ------------------------------------------------------------- cracks + tar snakes
    tar = None
    crk = None
    # transverse
    L = 6.5 if deck else 9.5
    xw = b.add(x, b.mul(b.sub(b.noise(b.vec(b.mul(y, 0.35), b.mul(x, 0.05), 3.1), 1.0, 2), 0.5), 1.2))
    xw = b.add(xw, b.mul(b.sub(b.noise(b.vec(b.mul(y, 2.5), b.mul(x, 0.3), 1.7), 1.0, 2), 0.5), 0.12))
    cell = b.floor(b.div(xw, L))
    h1 = b.white(cell)
    h2 = b.white(b.add(cell, 31.7))
    h3 = b.white(b.add(cell, 67.3))
    cpos = b.mul(b.mad(h1, 0.7, b.add(cell, 0.15)), L)
    d = b.ab(b.sub(xw, cpos))
    present = b.gt(h2, 0.72 if deck else 0.3)
    span = b.ss(b.n1(b.mad(y, 0.25, b.mul(h1, 20.0)), 1.0, 2), 0.32, 0.42)
    tm = b.mul(present, span)
    if deck:
        crk = b.mul(b.inv(b.ss(d, 0.0008, 0.0025)), tm)
    else:
        sealed = b.gt(h3, 0.35)
        tw = b.mad(b.n1(b.mul(y, 3.0), 1.0, 2), 0.02, 0.018)
        tar = b.mul(b.mul(b.inv(b.ss(d, b.mul(tw, 0.7), tw)), tm), sealed)
        crk = b.mul(b.mul(b.inv(b.ss(d, 0.0015, 0.006)), tm), b.inv(sealed))
        # longitudinal: centreline joint, edge-line joint both sides, a wheel-path edge
        for yc, sd in ((0.28, 1.0), (-3.86, 2.0), (3.86, 3.0), (-2.05, 4.0)):
            yw = b.sub(y, yc)
            yw = b.add(yw, b.mul(b.sub(b.noise(b.vec(b.mul(x, 0.07), sd, 0.0), 1.0, 2), 0.5), 0.5))
            yw = b.add(yw, b.mul(b.sub(b.noise(b.vec(b.mul(x, 0.8), sd, 2.0), 1.0, 2), 0.5), 0.05))
            dl = b.ab(yw)
            pres = b.ss(b.n1(b.mad(x, 0.02, sd * 7.0), 1.0, 2), 0.44, 0.5)
            sl = b.gt(b.n1(b.mad(x, 0.013, sd * 3.0), 1.0, 1), 0.42)
            tw2 = b.mad(b.n1(b.mul(x, 2.0), 1.0, 2), 0.02, 0.02)
            tar = b.mx(tar, b.mul(b.mul(b.inv(b.ss(dl, b.mul(tw2, 0.7), tw2)), pres), sl))
            crk = b.mx(crk, b.mul(b.mul(b.inv(b.ss(dl, 0.0015, 0.006)), pres), b.inv(sl)))
        # map cracking in the outer wheel paths
        mc = b.inv(b.ss(b.voronoi(b.vec(x, b.mul(y, 1.3), 0.0), 2.2, "DISTANCE_TO_EDGE"), 0.003, 0.009))
        mcm = b.mul(b.mr(b.ab(b.sub(ay, 2.7)), 0.2, 0.5, 1.0, 0.0), b.ss(b.noise(P, 0.12, 2), 0.55, 0.63))
        crk = b.mx(crk, b.mul(mc, mcm))
    if tar is not None:
        base = b.mixc(tar, base, (0.022, 0.021, 0.02))
        rough = b.lerp(rough, 0.3, tar)
        h = b.add(h, b.mul(tar, 0.0015))
    base = b.mixc(b.mul(crk, 0.85), base, (0.012, 0.012, 0.012))
    h = b.sub(h, b.mul(crk, 0.004))

    # ------------------------------------------------------------- deck: joint staining
    if deck:
        s = b.div(b.sub(x, JOINT_X0), SPAN)
        dj = b.mul(b.ab(b.sub(s, b.m("ROUND", s))), SPAN)
        jn = b.noise(P, 1.3, 3, 0.6)
        stain = b.mul(b.inv(b.ss(dj, 0.22, b.mad(jn, 1.4, 0.7))), b.mad(jn, 0.6, 0.4))
        base = b.mixc(b.mul(stain, 0.7), base, (0.045, 0.04, 0.035))
        rust = b.mul(b.inv(b.ss(dj, 0.2, 0.55)), b.ss(b.noise(P, 4.0, 2), 0.4, 0.6))
        base = b.mixc(b.mul(rust, 0.6), base, (0.13, 0.065, 0.03))
        rough = b.lerp(rough, 0.5, b.mul(stain, 0.6))
        # scupper rust stain on the deck around each drain
        ph_n = b.div(b.sub(x, JOINT_X0 + SCUPPER_OFF_N), SCUPPER_PITCH)
        ph_s = b.div(b.sub(x, JOINT_X0 + SCUPPER_OFF_S), SCUPPER_PITCH)
        ph = b.lerp(ph_s, ph_n, b.gt(y, 0.0))
        dd = b.mul(b.ab(b.sub(b.fract(b.add(ph, 0.5)), 0.5)), SCUPPER_PITCH)
        sc = b.mul(b.inv(b.ss(b.add(dd, b.mul(b.sub(ay, 5.42), 2.0)), 0.25, 1.1)), b.ss(ay, 4.6, 5.2))
        base = b.mixc(b.mul(b.mul(sc, b.noise(P, 3.0, 2)), 0.8), base, (0.12, 0.07, 0.035))

    b.principled(base, rough, h, 1.0, 1.0)
    return mat


# =========================================================================== structural concrete
def _src_socket(b, sock):
    for lk in b.t.links:
        if lk.to_socket == sock:
            return lk.from_socket
    return None


def derived_concrete(name="M_HW_Concrete", src_name="Concrete_New"):
    """Copy of the library M_Concrete_New with attribute-driven extras spliced in front of
    the BSDF (attributes absent on an object evaluate to 0 = no effect)."""
    src = common.get_material(src_name, color=(0.42, 0.41, 0.38), roughness=0.8)
    old = bpy.data.materials.get(name)
    if old is not None:
        old.name = name + "__old"
        bpy.data.materials.remove(old)
    mat = src.copy()
    mat.name = name
    mat.use_fake_user = False
    mat["derived_from"] = src.name
    mat["source_is_placeholder"] = bool(src.get("placeholder", False))
    if "placeholder" in mat:
        del mat["placeholder"]
    b = NB(mat)
    out = next((n for n in b.n if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None) \
        or next((n for n in b.n if n.type == "OUTPUT_MATERIAL"), None)
    bsdf = None
    if out is not None:
        s = _src_socket(b, out.inputs["Surface"])
        if s is not None and s.node.type == "BSDF_PRINCIPLED":
            bsdf = s.node
    bsdf = bsdf or next(n for n in b.n if n.type == "BSDF_PRINCIPLED")
    bc = _src_socket(b, bsdf.inputs["Base Color"])
    if bc is None:
        rgb = b.node("ShaderNodeRGB")
        rgb.outputs[0].default_value = bsdf.inputs["Base Color"].default_value
        bc = rgb.outputs[0]
    rg = _src_socket(b, bsdf.inputs["Roughness"])
    if rg is None:
        val = b.node("ShaderNodeValue")
        val.outputs[0].default_value = bsdf.inputs["Roughness"].default_value
        rg = val.outputs[0]

    geo = b.node("ShaderNodeNewGeometry")
    Pw = geo.outputs["Position"]
    px, py, pz = b.sep(Pw)
    nz = b.sep(geo.outputs["Normal"])[2]

    tint = b.attr("hw_tint", "Vector")
    col = b.vm("MULTIPLY", bc, b.vm("ADD", tint, (1.0, 1.0, 1.0)))
    mot = b.noise(Pw, 0.45, 3, 0.55)
    col = b.vm("SCALE", col, None) if False else b.mixc(1.0, col, b.gray(b.mad(mot, 0.14, 0.93)), "MULTIPLY")
    rough = rg

    dtop = b.attr("hw_dtop")
    # --- joint leaks (piers / abutment seats)
    leak = b.attr("hw_leak")
    sn = b.noise(b.vec(b.mul(px, 7.0), b.mul(py, 7.0), b.mul(pz, 0.3)), 1.0, 4, 0.6)
    sn2 = b.noise(b.vec(b.mul(px, 1.8), b.mul(py, 1.8), b.mul(pz, 0.1)), 1.0, 2, 0.5)
    streak = b.mul(b.ss(sn, 0.46, 0.64), b.mr(sn2, 0.3, 0.65, 0.3, 1.0))
    lk = b.mul(b.mul(leak, streak), b.mr(dtop, 0.0, 5.0, 1.0, 0.2))
    col = b.mixc(b.mul(lk, 0.8), col, b.vm("MULTIPLY", col, (0.30, 0.28, 0.25)))
    rb = b.mul(b.mul(leak, b.inv(b.ss(dtop, 0.05, 0.7))), b.ss(b.noise(Pw, 3.0, 2), 0.4, 0.6))
    col = b.mixc(b.mul(rb, 0.55), col, (0.17, 0.09, 0.045))

    # --- scupper weeps down the fascia / wing underside
    weep = b.attr("hw_weep")
    ph_n = b.div(b.sub(px, JOINT_X0 + SCUPPER_OFF_N), SCUPPER_PITCH)
    ph_s = b.div(b.sub(px, JOINT_X0 + SCUPPER_OFF_S), SCUPPER_PITCH)
    ph = b.lerp(ph_s, ph_n, b.gt(py, 0.0))
    dd = b.mul(b.ab(b.sub(b.fract(b.add(ph, 0.5)), 0.5)), SCUPPER_PITCH)
    w = b.mad(dtop, 0.22, 0.10)
    core = b.inv(b.ss(dd, b.mul(w, 0.25), w))
    st = b.ss(b.noise(b.vec(b.mul(px, 22.0), b.mul(py, 22.0), b.mul(pz, 0.6)), 1.0, 3, 0.6), 0.38, 0.62)
    wp = b.mul(b.mul(b.mul(weep, core), st), b.mr(dtop, 0.05, 2.2, 1.0, 0.15))
    col = b.mixc(b.mul(wp, 0.8), col, (0.15, 0.08, 0.04))
    # general dirt along the deck edge (all girder faces with weep flag)
    ed = b.mul(b.mul(weep, b.ss(b.noise(b.vec(b.mul(px, 3.0), b.mul(py, 3.0), b.mul(pz, 0.4)), 1.0, 3), 0.45, 0.7)), 0.35)
    col = b.mixc(ed, col, b.vm("MULTIPLY", col, (0.55, 0.52, 0.48)))

    # --- tyre scuffs on barrier traffic faces
    scf = b.attr("hw_scuff")
    hab = b.attr("hw_hab")
    bandm = b.mul(b.ss(hab, 0.03, 0.09), b.inv(b.ss(hab, 0.26, 0.5)))
    strk = b.ss(b.noise(b.vec(b.mul(px, 0.35), b.mul(py, 25.0), b.mul(pz, 25.0)), 1.0, 3, 0.6), 0.55, 0.7)
    zones = b.ss(b.n1(b.mul(px, 0.04), 1.0, 2), 0.35, 0.6)
    scuff = b.mul(b.mul(b.mul(scf, bandm), strk), b.mad(zones, 0.75, 0.25))
    col = b.mixc(b.mul(scuff, 0.85), col, (0.025, 0.024, 0.023))
    rough = b.lerp(rough, 0.55, scuff)
    foot = b.mul(b.mul(scf, b.inv(b.ss(hab, 0.0, 0.14))), b.ss(b.noise(Pw, 2.0, 3), 0.3, 0.6))
    col = b.mixc(b.mul(foot, 0.6), col, (0.24, 0.21, 0.16))

    # --- guano on upward faces of caps / footings
    gu = b.attr("hw_guano")
    up = b.ss(nz, 0.6, 0.9)
    gsp = b.inv(b.ss(b.voronoi(Pw, 7.0), 0.05, 0.28))
    gpat = b.ss(b.noise(Pw, 0.7, 2), 0.42, 0.6)
    gm = b.mul(b.mul(b.mul(gu, up), gsp), gpat)
    col = b.mixc(b.mul(gm, 0.85), col, (0.72, 0.71, 0.66))
    rough = b.lerp(rough, 0.95, gm)

    b.l.new(col, bsdf.inputs["Base Color"])
    b.l.new(rough, bsdf.inputs["Roughness"])
    return mat


# =========================================================================== small materials
def simple(name, col, rough, metallic=0.0, **extra):
    mat, b = fresh(name)
    p = b.principled(col, rough, **extra)
    p.inputs["Metallic"].default_value = metallic
    return mat


def marker_materials():
    body, b = fresh("M_HW_Marker_Body")
    P = b.node("ShaderNodeTexCoord").outputs["Object"]
    dirt = b.noise(P, 40.0, 3)
    col = b.mixc(b.mad(dirt, 0.5, 0.05), (0.62, 0.40, 0.03), (0.32, 0.27, 0.18))
    b.principled(col, b.mad(dirt, 0.3, 0.35), b.mul(dirt, 0.0005))
    lens = simple("M_HW_Marker_Lens", (0.75, 0.38, 0.03), 0.12, Coat_Weight=1.0, Coat_Roughness=0.05)
    return body, lens


def gauge_materials(clear_m):
    mat, b = fresh("M_HW_GaugeBoard")
    geo = b.node("ShaderNodeNewGeometry")
    Pw = geo.outputs["Position"]
    z = b.sep(Pw)[2]
    u = b.attr("hw_u")
    k = b.div(b.sub(clear_m, z), 0.3048)                     # clearance reading in feet
    dft = b.mul(b.ab(b.sub(b.fract(b.add(k, 0.5)), 0.5)), 0.3048)
    full = b.mul(b.inv(b.ss(dft, 0.011, 0.015)), b.band(u, 0.07, 0.40, 0.004))
    dh = b.mul(b.ab(b.sub(b.fract(k), 0.5)), 0.3048)
    half = b.mul(b.inv(b.ss(dh, 0.007, 0.010)), b.band(u, 0.07, 0.24, 0.004))
    frame = b.add(b.inv(b.ss(u, 0.025, 0.035)), b.ss(u, 0.965, 0.975))
    ink = b.clamp01(b.add(b.add(full, half), frame))
    n = b.noise(Pw, 3.0, 4, 0.6)
    paint = b.gray(b.mad(n, 0.12, 0.62), (1.0, 0.99, 0.95))
    col = b.mixc(ink, paint, (0.02, 0.02, 0.02))
    wet = b.inv(b.ss(b.add(z, b.mul(b.sub(n, 0.5), 0.3)), 0.15, 0.55))
    col = b.mixc(b.mul(wet, 0.9), col, (0.05, 0.07, 0.03))
    rust = b.mul(b.ss(b.noise(b.vec(b.mul(b.sep(Pw)[0], 9.0), b.mul(b.sep(Pw)[1], 9.0), b.mul(z, 0.5)), 1.0, 3), 0.6, 0.72), 0.7)
    col = b.mixc(rust, col, (0.25, 0.13, 0.06))
    b.principled(col, b.lerp(0.55, 0.35, wet))
    num = simple("M_HW_GaugeNumerals", (0.02, 0.02, 0.02), 0.5)
    return mat, num


def sheeting_material():
    mat, b = fresh("M_HW_TerminalSheeting")
    P = b.node("ShaderNodeTexCoord").outputs["Object"]
    x, y, z = b.sep(P)
    s = b.fract(b.div(b.add(b.add(y, z), b.mul(x, 0.0)), 0.14))
    stripe = b.ss(s, 0.48, 0.52)
    dirt = b.noise(P, 8.0, 3)
    col = b.mixc(stripe, (0.75, 0.55, 0.02), (0.02, 0.02, 0.02))
    col = b.mixc(b.mul(dirt, 0.35), col, (0.3, 0.27, 0.2))
    b.principled(col, 0.35, Coat_Weight=0.5)
    return mat


def preview_materials():
    water = simple("M_PRV_Water", (0.035, 0.085, 0.10), 0.06)
    land = simple("M_PRV_Land", (0.42, 0.40, 0.34), 0.95)
    emb = simple("M_PRV_Embankment", (0.50, 0.48, 0.43), 0.95)
    return water, land, emb


def joint_steel():
    """Armour angles of the strip-seal joints: tyre-polished dark steel on top, rusty sides/edges."""
    mat, b = fresh("M_HW_JointSteel")
    P = b.node("ShaderNodeTexCoord").outputs["Object"]
    nz = b.sep(b.node("ShaderNodeNewGeometry").outputs["Normal"])[2]
    n = b.noise(P, 6.0, 4, 0.6)
    n2 = b.noise(P, 45.0, 3, 0.6)
    topf = b.ss(nz, 0.75, 0.95)
    rust = b.add(b.mul(b.inv(topf), b.mad(n, 0.5, 0.45)), b.mul(topf, b.mul(b.ss(n, 0.6, 0.78), 0.55)))
    rust = b.clamp01(rust)
    steel = b.gray(b.mad(n2, 0.12, 0.30), (1.0, 1.0, 1.02))
    col = b.mixc(rust, steel, b.mixc(n2, (0.10, 0.05, 0.025), (0.05, 0.035, 0.03)))
    rough = b.lerp(b.mad(n2, 0.15, 0.32), 0.85, rust)
    b.principled(col, rough, b.mul(b.mul(rust, n2), 0.0008), Metallic=b.inv(rust))
    return mat
