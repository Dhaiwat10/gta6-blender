"""Procedural palm materials (no image textures). Used by build_palms.py.

M_Palm_Leaf      coconut fronds   (palm_frond / palm_uv attributes; translucent, waxy)
M_Palm_Fan       sabal + thatch fan leaves (same graph, duller grey-olive palette, paler underside)
M_Palm_Trunk     coconut trunk    (trunk_coord: leaf-scar rings, vertical cracks, lichen)
M_Palm_Trunk_Sabal  grey sabal / thatch trunk
M_Palm_Fiber     brown burlap-like leaf-sheath fibre at the crown
M_Palm_Root      exposed root mat
M_Coconut        nuts (nut attribute: green -> yellow, dry brown husk)
M_Palm_Spathe    woody spathes, dry flower stalks, sabal boots
M_Palm_Flower    coconut inflorescence (cream-yellow)
Colours are linear (scene-referred).
"""
import bpy

LEAF_TRANSLUCENCY = 0.40        # mix factor Principled -> Translucent for green leaves


class NB:
    """Tiny node-graph helper."""

    def __init__(self, mat):
        self.nt = mat.node_tree
        for n in list(self.nt.nodes):
            self.nt.nodes.remove(n)
        self.x = 0

    def n(self, typ, **inputs):
        node = self.nt.nodes.new(typ)
        props = inputs.pop("_props", {})
        for k, v in props.items():
            setattr(node, k, v)
        for k, v in inputs.items():
            self.set(node.inputs[k] if isinstance(k, str) else node.inputs[k], v)
        return node

    def set(self, sock, v):
        if v is None:
            return
        if isinstance(v, bpy.types.NodeSocket):
            self.nt.links.new(v, sock)
        elif isinstance(v, bpy.types.Node):
            self.nt.links.new(v.outputs[0], sock)
        else:
            if sock.type == "RGBA" and isinstance(v, (int, float)):
                v = (v, v, v, 1.0)
            elif sock.type == "RGBA" and len(v) == 3:
                v = (*v, 1.0)
            elif sock.type == "VECTOR" and isinstance(v, (int, float)):
                v = (v, v, v)
            sock.default_value = v

    def math(self, op, a, b=None, c=None, clamp=False):
        m = self.n("ShaderNodeMath", _props={"operation": op, "use_clamp": clamp})
        self.set(m.inputs[0], a)
        if b is not None:
            self.set(m.inputs[1], b)
        if c is not None:
            self.set(m.inputs[2], c)
        return m.outputs[0]

    def mix(self, fac, a, b, blend="MIX"):
        m = self.n("ShaderNodeMix", _props={"data_type": "RGBA", "blend_type": blend, "clamp_factor": True})
        self.set(m.inputs[0], fac)
        self.set(m.inputs[6], a)
        self.set(m.inputs[7], b)
        return m.outputs[2]

    def ramp(self, fac, stops, interp="LINEAR"):
        r = self.n("ShaderNodeValToRGB")
        r.color_ramp.interpolation = interp
        els = r.color_ramp.elements
        while len(els) > len(stops):
            els.remove(els[-1])
        while len(els) < len(stops):
            els.new(0.5)
        for e, (p, c) in zip(els, stops):
            e.position = p
            e.color = (*c, 1.0) if len(c) == 3 else c
        self.set(r.inputs[0], fac)
        return r.outputs[0]

    def attr(self, name):
        a = self.n("ShaderNodeAttribute", _props={"attribute_type": "GEOMETRY", "attribute_name": name})
        s = self.n("ShaderNodeSeparateXYZ")
        self.nt.links.new(a.outputs["Vector"], s.inputs[0])
        return s.outputs[0], s.outputs[1], s.outputs[2]

    def maprange(self, v, a, b, c=0.0, d=1.0, interp="LINEAR"):
        m = self.n("ShaderNodeMapRange", _props={"interpolation_type": interp, "clamp": True})
        self.set(m.inputs[0], v)
        m.inputs[1].default_value, m.inputs[2].default_value = a, b
        m.inputs[3].default_value, m.inputs[4].default_value = c, d
        return m.outputs[0]

    def noise(self, vec=None, scale=5.0, detail=2.0, rough=0.5, dist=0.0, dims="3D", w=None):
        t = self.n("ShaderNodeTexNoise", _props={"noise_dimensions": dims})
        if vec is not None:
            self.set(t.inputs["Vector"], vec)
        if w is not None:
            self.set(t.inputs["W"], w)
        t.inputs["Scale"].default_value = scale
        t.inputs["Detail"].default_value = detail
        t.inputs["Roughness"].default_value = rough
        t.inputs["Distortion"].default_value = dist
        return t

    def combine(self, x, y, z=0.0):
        c = self.n("ShaderNodeCombineXYZ")
        self.set(c.inputs[0], x)
        self.set(c.inputs[1], y)
        self.set(c.inputs[2], z)
        return c.outputs[0]

    def hsv(self, col, h=0.5, s=1.0, v=1.0):
        n = self.n("ShaderNodeHueSaturation")
        self.set(n.inputs["Hue"], h)
        self.set(n.inputs["Saturation"], s)
        self.set(n.inputs["Value"], v)
        self.set(n.inputs["Color"], col)
        return n.outputs[0]

    def out(self, shader, disp=None):
        o = self.n("ShaderNodeOutputMaterial")
        self.set(o.inputs["Surface"], shader)
        return o

    def principled(self, **kw):
        b = self.n("ShaderNodeBsdfPrincipled")
        for k, v in kw.items():
            self.set(b.inputs[k.replace("_", " ")], v)
        return b


def _mat(name):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    return m


# ----------------------------------------------------------------------------- leaves
COCO_PALETTE = dict(
    age=[(0.00, (0.20, 0.29, 0.035)), (0.18, (0.105, 0.19, 0.026)), (0.50, (0.060, 0.125, 0.018)),
         (0.80, (0.062, 0.115, 0.017)), (0.86, (0.30, 0.25, 0.035)), (0.93, (0.26, 0.14, 0.04)),
         (1.00, (0.17, 0.12, 0.068))],
    stalk=[(0.0, (0.17, 0.22, 0.04)), (0.6, (0.13, 0.17, 0.035)), (0.86, (0.30, 0.21, 0.05)),
           (1.0, (0.22, 0.16, 0.09))],
    midrib=(0.30, 0.33, 0.08), tip=(0.21, 0.16, 0.07), translucent=(0.46, 0.62, 0.06),
    rough=0.34, under_v=1.18, under_s=0.80, hue_var=0.035,
)
FAN_PALETTE = dict(    # Sabal palmetto: duller, slightly grey-olive, waxy matte
    age=[(0.00, (0.15, 0.22, 0.06)), (0.25, (0.10, 0.155, 0.055)), (0.70, (0.088, 0.13, 0.05)),
         (0.82, (0.14, 0.15, 0.06)), (0.90, (0.28, 0.20, 0.07)), (1.00, (0.21, 0.155, 0.10))],
    stalk=[(0.0, (0.14, 0.17, 0.06)), (0.7, (0.11, 0.13, 0.06)), (1.0, (0.20, 0.15, 0.09))],
    midrib=(0.16, 0.20, 0.08), tip=(0.17, 0.12, 0.07), translucent=(0.26, 0.38, 0.06),
    rough=0.46, under_v=1.2, under_s=0.6, hue_var=0.03,
)


def leaf_material(name, pal):
    m = _mat(name)
    b = NB(m)
    age, frand, part = b.attr("palm_frond")
    u, v, lrand = b.attr("palm_uv")
    # frond colour from age (+ per-frond jitter of the lookup)
    age_j = b.math("ADD", age, b.math("MULTIPLY", b.math("SUBTRACT", frand, 0.5), 0.10))
    base = b.ramp(age_j, pal["age"])
    # per-frond and per-leaflet value / hue variation
    val = b.math("MULTIPLY_ADD", frand, 0.32, 0.84)
    val = b.math("MULTIPLY", val, b.math("MULTIPLY_ADD", lrand, 0.22, 0.89))
    hue = b.math("MULTIPLY_ADD", b.math("SUBTRACT", frand, 0.5), pal["hue_var"] * 2, 0.5)
    # streaks along the leaflet
    streak = b.noise(b.combine(b.math("MULTIPLY", u, 5.0), b.math("MULTIPLY", lrand, 40.0), b.math("MULTIPLY", v, 0.6)),
                     scale=1.6, detail=3.0, rough=0.6)
    val = b.math("MULTIPLY", val, b.maprange(streak.outputs["Factor"], 0.3, 0.7, 0.86, 1.12))
    col = b.hsv(base, h=hue, v=val)
    # pale midrib (|v| small)
    absv = b.math("ABSOLUTE", v)
    mid = b.math("MULTIPLY", b.maprange(absv, 0.10, 0.30, 1.0, 0.0), 0.55)
    col = b.mix(mid, col, pal["midrib"])
    # browned tips: length grows with leaflet random and frond age
    tiplen = b.math("ADD", b.math("MULTIPLY", b.math("POWER", lrand, 3.0), 0.16),
                    b.math("MULTIPLY", age, 0.10))
    tiplen = b.math("ADD", tiplen, 0.015)
    t0 = b.math("SUBTRACT", 1.0, tiplen)
    tipm = b.n("ShaderNodeMapRange", _props={"interpolation_type": "SMOOTHSTEP", "clamp": True})
    b.set(tipm.inputs[0], u)
    b.set(tipm.inputs[1], b.math("SUBTRACT", t0, 0.05))
    b.set(tipm.inputs[2], t0)
    col = b.mix(tipm.outputs[0], col, pal["tip"])
    # stalk (rachis / petiole)
    stalk = b.ramp(age, pal["stalk"])
    stalk = b.hsv(stalk, v=b.math("MULTIPLY_ADD", frand, 0.3, 0.85))
    col = b.mix(part, col, stalk)
    # underside paler, less saturated
    geo = b.n("ShaderNodeNewGeometry")
    under = b.hsv(col, s=pal["under_s"], v=pal["under_v"])
    dry = b.maprange(age, 0.8, 0.95, 0.0, 1.0)
    col = b.mix(b.math("MULTIPLY", geo.outputs["Backfacing"], b.math("SUBTRACT", 1.0, dry)), col, under)
    # roughness: waxy fresh leaves, matte dry ones
    rough = b.math("ADD", pal["rough"], b.math("MULTIPLY", dry, 0.4))
    rough = b.math("ADD", rough, b.math("MULTIPLY", b.math("ADD", tipm.outputs[0], part), 0.15))
    bsdf = b.principled(Base_Color=col, Roughness=rough)
    bsdf.inputs["Specular IOR Level"].default_value = 0.5
    # translucency: yellow-green glow when backlit; drops for dry fronds and the rachis
    trc = b.mix(0.55, col, pal["translucent"])
    trc = b.mix(b.math("MAXIMUM", dry, tipm.outputs[0]), trc, b.hsv(col, v=0.6))
    tr = b.n("ShaderNodeBsdfTranslucent")
    b.set(tr.inputs["Color"], trc)
    fac = b.math("MULTIPLY", LEAF_TRANSLUCENCY,
                 b.math("SUBTRACT", 1.0, b.math("MAXIMUM", b.math("MULTIPLY", dry, 0.6), part)))
    mx = b.n("ShaderNodeMixShader")
    b.set(mx.inputs[0], fac)
    b.set(mx.inputs[1], bsdf.outputs[0])
    b.set(mx.inputs[2], tr.outputs[0])
    b.out(mx.outputs[0])
    m.diffuse_color = (*pal["age"][2][1], 1.0)
    return m


# ----------------------------------------------------------------------------- trunks
def trunk_material(name, *, base_col, top_col, ring_spacing, ring_depth, crack_amt, lichen_amt,
                   rough=0.85, bump=0.6, groove_dark=0.35, ring_wobble=0.9):
    m = _mat(name)
    b = NB(m)
    s, circ, sn = b.attr("trunk_coord")
    obj = b.n("ShaderNodeTexCoord").outputs["Object"]
    # leaf-scar rings: sawtooth in a warped s, wobbling around the trunk, fading in and out
    warp1 = b.noise(None, scale=1.0, detail=1.0, dims="1D", w=b.math("MULTIPLY", s, 2.7))
    wob = b.noise(b.combine(b.math("MULTIPLY", circ, 1.5), b.math("MULTIPLY", s, 0.7)), scale=1.0, detail=2.0)
    ph = b.math("DIVIDE", b.math("ADD", s, b.math("MULTIPLY", b.math("SUBTRACT", warp1.outputs["Factor"], 0.5),
                                                  ring_spacing * 4.0)), ring_spacing)
    ph = b.math("ADD", ph, b.math("MULTIPLY", b.math("SUBTRACT", wob.outputs["Factor"], 0.5), ring_wobble))
    fr = b.math("FRACT", ph)
    vis = b.noise(b.combine(b.math("MULTIPLY", circ, 0.9), b.math("MULTIPLY", s, 1.3)), scale=1.0, detail=2.0)
    vis = b.maprange(vis.outputs["Factor"], 0.35, 0.62, 0.25, 1.0)
    ring_h = b.maprange(fr, 0.0, 0.22, 0.0, 1.0, interp="SMOOTHSTEP")          # sharp scar lip, slow slope
    ring_h = b.math("MULTIPLY", b.math("MULTIPLY", ring_h, b.maprange(fr, 0.6, 1.0, 1.0, 0.75)), vis)
    groove = b.math("MULTIPLY", b.maprange(fr, 0.0, 0.07, 1.0, 0.0), vis)
    # vertical fissures: valleys of a strongly stretched noise
    cr = b.noise(b.combine(b.math("MULTIPLY", circ, 7.0), b.math("MULTIPLY", s, 0.8)), scale=1.0, detail=4.0, rough=0.6)
    crack = b.maprange(cr.outputs["Factor"], 0.33, 0.39, 1.0, 0.0)
    crack = b.math("MULTIPLY", crack, crack_amt)
    fine = b.noise(obj, scale=45.0, detail=3.0, rough=0.7)
    # colour: grey below, browner toward the crown, weathering streaks and blotches
    col = b.mix(b.math("POWER", sn, 1.5), base_col, top_col)
    streak = b.noise(b.combine(b.math("MULTIPLY", circ, 5.0), b.math("MULTIPLY", s, 0.25)), scale=1.0, detail=3.0)
    blot = b.noise(obj, scale=2.2, detail=4.0, rough=0.6)
    v = b.math("MULTIPLY", b.maprange(blot.outputs["Factor"], 0.3, 0.7, 0.72, 1.18),
               b.maprange(streak.outputs["Factor"], 0.3, 0.7, 0.8, 1.12))
    col = b.hsv(col, v=v)
    algae = b.noise(obj, scale=1.3, detail=3.0)
    col = b.mix(b.math("MULTIPLY", b.maprange(algae.outputs["Factor"], 0.55, 0.68), 0.45), col, (0.07, 0.075, 0.05))
    col = b.mix(b.math("MULTIPLY", groove, groove_dark), col, b.hsv(col, v=0.5))
    col = b.mix(crack, col, b.hsv(col, v=0.4))
    # lichen patches (pale grey-green, some white crust)
    li = b.noise(obj, scale=3.2, detail=5.0, rough=0.65, dist=0.3)
    lm = b.math("MULTIPLY", b.maprange(li.outputs["Factor"], 0.58, 0.64, 0.0, 1.0), lichen_amt)
    lcol = b.mix(b.noise(obj, scale=20.0).outputs["Factor"], (0.40, 0.41, 0.35), (0.26, 0.29, 0.21))
    col = b.mix(lm, col, lcol)
    # dark soil / water stain at the foot
    foot = b.maprange(s, 0.0, 0.7, 1.0, 0.0)
    col = b.mix(b.math("MULTIPLY", foot, 0.55), col, b.hsv(col, s=1.2, v=0.5))
    h = b.math("SUBTRACT", b.math("MULTIPLY", ring_h, ring_depth), b.math("MULTIPLY", crack, 0.6))
    h = b.math("ADD", h, b.math("MULTIPLY", streak.outputs["Factor"], 0.3))
    h = b.math("ADD", h, b.math("MULTIPLY", fine.outputs["Factor"], 0.35))
    col = b.hsv(col, v=b.maprange(fine.outputs["Factor"], 0.3, 0.7, 0.85, 1.1))
    bp = b.n("ShaderNodeBump")
    bp.inputs["Strength"].default_value = bump
    bp.inputs["Distance"].default_value = 0.02
    b.set(bp.inputs["Height"], h)
    r = b.math("ADD", rough, b.math("MULTIPLY", lm, 0.1))
    bsdf = b.principled(Base_Color=col, Roughness=r, Normal=bp.outputs[0])
    b.out(bsdf)
    m.diffuse_color = (*base_col, 1.0)
    return m


def fiber_material(name="M_Palm_Fiber"):
    """Burlap-like leaf-sheath fibre: crossed fibre bands + noise holes (no alpha)."""
    m = _mat(name)
    b = NB(m)
    obj = b.n("ShaderNodeTexCoord").outputs["Object"]
    w1 = b.n("ShaderNodeTexWave", _props={"wave_type": "BANDS", "bands_direction": "DIAGONAL"})
    b.set(w1.inputs["Vector"], obj)
    w1.inputs["Scale"].default_value = 35.0
    w1.inputs["Distortion"].default_value = 6.0
    w1.inputs["Detail"].default_value = 3.0
    w2 = b.n("ShaderNodeTexWave", _props={"wave_type": "BANDS", "bands_direction": "Z"})
    b.set(w2.inputs["Vector"], obj)
    w2.inputs["Scale"].default_value = 28.0
    w2.inputs["Distortion"].default_value = 4.0
    fib = b.math("MULTIPLY", w1.outputs["Factor"], w2.outputs["Factor"])
    big = b.noise(obj, scale=6.0, detail=3.0)
    col = b.ramp(big.outputs["Factor"], [(0.3, (0.075, 0.045, 0.022)), (0.7, (0.20, 0.13, 0.065))])
    col = b.mix(b.maprange(fib, 0.0, 0.6, 0.65, 0.0), col, b.hsv(col, v=0.35))
    bp = b.n("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.7
    bp.inputs["Distance"].default_value = 0.01
    b.set(bp.inputs["Height"], fib)
    bsdf = b.principled(Base_Color=col, Roughness=0.92, Normal=bp.outputs[0])
    bsdf.inputs["Sheen Weight"].default_value = 0.3
    b.out(bsdf)
    m.diffuse_color = (0.15, 0.1, 0.05, 1)
    return m


def simple_material(name, col, rough, noise_scale=8.0, var=0.25, sheen=0.0):
    m = _mat(name)
    b = NB(m)
    obj = b.n("ShaderNodeTexCoord").outputs["Object"]
    nz = b.noise(obj, scale=noise_scale, detail=3.0)
    c = b.hsv(col, v=b.maprange(nz.outputs["Factor"], 0.3, 0.7, 1 - var, 1 + var))
    bsdf = b.principled(Base_Color=c, Roughness=rough)
    bsdf.inputs["Sheen Weight"].default_value = sheen
    b.out(bsdf)
    m.diffuse_color = (*col, 1.0)
    return m


def coconut_material(name="M_Coconut"):
    m = _mat(name)
    b = NB(m)
    state, rnd, _ = b.attr("nut")
    obj = b.n("ShaderNodeTexCoord").outputs["Object"]
    s_j = b.math("ADD", state, b.math("MULTIPLY", b.math("SUBTRACT", rnd, 0.5), 0.25))
    col = b.ramp(s_j, [(0.0, (0.07, 0.17, 0.025)), (0.45, (0.20, 0.27, 0.03)), (0.9, (0.45, 0.33, 0.05)),
                       (1.25, (0.30, 0.15, 0.05)), (1.6, (0.16, 0.085, 0.04)), (2.0, (0.12, 0.07, 0.035))])
    # ramps are 0..1: remap state 0..2 into it
    r = col.node
    for e, p in zip(r.color_ramp.elements, [0.0, 0.22, 0.45, 0.62, 0.8, 1.0]):
        e.position = p
    b.set(r.inputs[0], b.math("MULTIPLY", s_j, 0.5))
    nz = b.noise(obj, scale=14.0, detail=4.0)
    col2 = b.hsv(col, v=b.maprange(nz.outputs["Factor"], 0.3, 0.7, 0.8, 1.15))
    dryish = b.maprange(state, 1.0, 1.5, 0.0, 1.0)
    rough = b.math("MULTIPLY_ADD", dryish, 0.5, 0.38)
    bp = b.n("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.25
    b.set(bp.inputs["Height"], nz.outputs["Factor"])
    bsdf = b.principled(Base_Color=col2, Roughness=rough, Normal=bp.outputs[0])
    b.out(bsdf)
    m.diffuse_color = (0.1, 0.2, 0.03, 1)
    return m


def build_all():
    mats = {}
    mats["leaf"] = leaf_material("M_Palm_Leaf", COCO_PALETTE)
    mats["fan"] = leaf_material("M_Palm_Fan", FAN_PALETTE)
    mats["trunk"] = trunk_material("M_Palm_Trunk", base_col=(0.20, 0.185, 0.16), top_col=(0.16, 0.13, 0.095),
                                   ring_spacing=0.085, ring_depth=0.9, crack_amt=0.8, lichen_amt=0.8)
    mats["trunk_sabal"] = trunk_material("M_Palm_Trunk_Sabal", base_col=(0.22, 0.21, 0.19),
                                         top_col=(0.16, 0.145, 0.12), ring_spacing=0.10, ring_depth=0.35,
                                         crack_amt=1.0, lichen_amt=1.0, rough=0.9, bump=0.8,
                                         groove_dark=0.15, ring_wobble=2.0)
    mats["fiber"] = fiber_material()
    mats["root"] = simple_material("M_Palm_Root", (0.12, 0.065, 0.035), 0.8, noise_scale=25.0, var=0.4)
    mats["nut"] = coconut_material()
    mats["spathe"] = simple_material("M_Palm_Spathe", (0.22, 0.14, 0.075), 0.75, noise_scale=12.0, var=0.3)
    mats["flower"] = simple_material("M_Palm_Flower", (0.50, 0.38, 0.11), 0.6, noise_scale=30.0)
    return mats
