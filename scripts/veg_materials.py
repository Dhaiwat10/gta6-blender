"""Procedural vegetation materials (no image textures).

Leaves read point attributes written by the generators:
  leaf_rand (0..1 per leaf), branch_rand (0..1 per twig cluster),
  leafuv (u across -1..1, v along 0..1), depth (0 outer canopy .. 1 interior).
Bark reads wood_rand (per limb) and root (0/1); waterline effects use world z.
"""
import bpy

from veg_core import NB, srgb


def _new(name):
    m = bpy.data.materials.get(name)
    if m is not None:
        bpy.data.materials.remove(m)
    m = bpy.data.materials.new(name)
    return m


def leaf_material(name, stops, under=(0.20, 0.24, 0.10), under_mix=0.55, rough=0.34,
                  trans=0.28, trans_tint=(1.6, 1.9, 0.55), midrib=0.35, rib_col=None,
                  depth_dark=0.55, hue_var=0.035, val_var=0.35, blotch=0.18, spec=0.5,
                  viewport=None, sheen=0.0, veins=0.0, vein_freq=7.0, tip_col=None, tip_amt=0.0,
                  inst=None, young_col=None, young_amt=0.0, rough_var=0.12, young_val=0.0, tone=None):
    """Two-sided waxy leaf: Principled (gloss) mixed with Translucent (backlight).
    inst=(hue, value): per-instance shift from Object Info > Random (+-hue/2, +-value/2).
    young_col: lighter new-growth colour blended by the 'young' point attribute."""
    m = _new(name)
    b = NB(m)
    b.clear()
    out = b.n("ShaderNodeOutputMaterial", (900, 0))
    lr = b.attr("leaf_rand", (-1400, 300)).outputs["Fac"]
    br = b.attr("branch_rand", (-1400, 100)).outputs["Fac"]
    uv = b.attr("leafuv", (-1400, -100)).outputs["Vector"]
    dp = b.attr("depth", (-1400, -300)).outputs["Fac"]
    geo = b.n("ShaderNodeNewGeometry", (-1400, -500))
    # per-leaf colour from ramp
    col = b.ramp(lr, stops, loc=(-1150, 300))
    # per-branch hue / value drift
    hs = b.n("ShaderNodeHueSaturation", (-900, 300))
    b.v(hs.inputs["Hue"], b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", br, 0.5), hue_var), 0.5))
    b.v(hs.inputs["Saturation"], b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", br, 0.5), 0.35), 1.0))
    b.v(hs.inputs["Value"], b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", br, 0.5), val_var), 1.0))
    b.v(hs.inputs["Color"], col)
    col = hs.outputs[0]
    if young_val:   # new growth: same colour, a bit brighter
        yv = b.attr("young", (-1400, 650)).outputs["Fac"]
        ym = b.math("ADD", 1.0, b.math("MULTIPLY", yv, young_val))
        cc = b.n("ShaderNodeCombineColor", (-900, 650))
        for k in range(3):
            b.L(ym, cc.inputs[k])
        col = b.mix(1.0, col, cc.outputs[0], blend="MULTIPLY")
    if young_col is not None:
        yg = b.attr("young", (-1400, 500)).outputs["Fac"]
        col = b.mix(b.math("MULTIPLY", yg, b.math("ADD", young_amt * 0.7, b.math("MULTIPLY", lr, young_amt * 0.6))),
                    col, young_col)
    if inst is not None:
        oi = b.n("ShaderNodeObjectInfo", (-1150, 550))
        ih = b.n("ShaderNodeHueSaturation", (-700, 450))
        b.v(ih.inputs["Hue"], b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", oi.outputs["Random"], 0.5), inst[0]), 0.5))
        b.v(ih.inputs["Value"], b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", oi.outputs["Random"], 0.5), inst[1]), 1.0))
        b.v(ih.inputs["Color"], col)
        col = ih.outputs[0]
    # within-leaf blotches (object space, fine)
    tc = b.n("ShaderNodeTexCoord", (-1400, -700))
    nz = b.n("ShaderNodeTexNoise", (-1150, -600))
    nz.inputs["Scale"].default_value = 40.0
    nz.inputs["Detail"].default_value = 3.0
    b.L(tc.outputs["Object"], nz.inputs["Vector"])
    bl = b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", nz.outputs["Factor"], 0.5), 2 * blotch), 1.0)
    col = b.mix(1.0, col, b.math("MULTIPLY", bl, 1.0), blend="MULTIPLY")
    # midrib
    sep = b.n("ShaderNodeSeparateXYZ", (-1150, -100))
    b.L(uv, sep.inputs[0])
    au = b.math("ABSOLUTE", sep.outputs[0])
    rib = b.math("SUBTRACT", 1.0, b.math("DIVIDE", au, 0.12), clamp=True)
    rib = b.math("MULTIPLY", rib, midrib)
    col = b.mix(rib, col, rib_col or (0.30, 0.34, 0.10))
    if veins:   # pinnate secondary veins: lines v - 0.55|u| = const
        w = b.math("FRACT", b.math("MULTIPLY", b.math("SUBTRACT", sep.outputs[1], b.math("MULTIPLY", au, 0.55)), vein_freq))
        wd = b.math("MINIMUM", w, b.math("SUBTRACT", 1.0, w))
        ln = b.math("SUBTRACT", 1.0, b.math("DIVIDE", wd, 0.09), clamp=True)
        ln = b.math("MULTIPLY", ln, b.math("SUBTRACT", 1.0, b.math("DIVIDE", au, 0.95), clamp=True))
        col = b.mix(b.math("MULTIPLY", ln, veins), col, rib_col or (0.30, 0.34, 0.10))
    if tip_col is not None:   # dry / dead tips (grass blades)
        tv = b.math("POWER", sep.outputs[1], 3.0)
        tl = b.math("MULTIPLY", tv, b.math("MULTIPLY", tip_amt, b.math("ADD", 0.4, lr)), clamp=True)
        col = b.mix(tl, col, tip_col)
    # interior darkening (cheap fake occlusion on top of the path-traced one)
    dd = b.math("MULTIPLY", b.math("POWER", dp, 1.5), depth_dark)
    col = b.mix(dd, col, (0.0, 0.0, 0.0))
    # underside paler / greyer
    und = b.mix(under_mix, col, under)
    final = b.mix(geo.outputs["Backfacing"], col, und)
    if tone is not None:   # global grade (hue, saturation, value) of front and back colours
        tg = b.n("ShaderNodeHueSaturation", (100, 300))
        tg.inputs["Hue"].default_value = tone[0]
        tg.inputs["Saturation"].default_value = tone[1]
        tg.inputs["Value"].default_value = tone[2]
        b.L(final, tg.inputs["Color"])
        final = tg.outputs[0]
    bs = b.n("ShaderNodeBsdfPrincipled", (300, 200))
    b.L(final, bs.inputs["Base Color"])
    r = b.math("ADD", rough, b.math("MULTIPLY", lr, rough_var))
    r = b.math("ADD", r, b.math("MULTIPLY", geo.outputs["Backfacing"], 0.25))
    b.L(r, bs.inputs["Roughness"])
    bs.inputs["Specular IOR Level"].default_value = spec
    if sheen:
        bs.inputs["Sheen Weight"].default_value = sheen
        bs.inputs["Sheen Roughness"].default_value = 0.4
        bs.inputs["Sheen Tint"].default_value = (0.85, 0.88, 0.8, 1.0)
    tr = b.n("ShaderNodeBsdfTranslucent", (300, -200))
    b.L(b.mix(1.0, final, trans_tint, blend="MULTIPLY"), tr.inputs["Color"])
    ms = b.n("ShaderNodeMixShader", (650, 0))
    ms.inputs[0].default_value = trans
    b.L(bs.outputs[0], ms.inputs[1])
    b.L(tr.outputs[0], ms.inputs[2])
    b.L(ms.outputs[0], out.inputs["Surface"])
    vc = viewport or stops[0][1]
    m.diffuse_color = (*vc, 1.0)
    return m


def bark_material(name, dark, light, root_col=None, rough=0.85, bump=0.35, waterline=True,
                  grain=False, scale=6.0, lichen=None, cavity=0.0):
    m = _new(name)
    b = NB(m)
    b.clear()
    out = b.n("ShaderNodeOutputMaterial", (1000, 0))
    tc = b.n("ShaderNodeTexCoord", (-1500, 0))
    wr = b.attr("wood_rand", (-1500, 300)).outputs["Fac"]
    vec = tc.outputs["Object"]
    if grain:   # stretched along local X (driftwood lies along X)
        mp = b.n("ShaderNodeMapping", (-1300, 0))
        mp.inputs["Scale"].default_value = (0.12, 1.0, 1.0)
        b.L(vec, mp.inputs["Vector"])
        vec = mp.outputs[0]
    nz = b.n("ShaderNodeTexNoise", (-1100, 200))
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = 8.0
    nz.inputs["Roughness"].default_value = 0.6
    b.L(vec, nz.inputs["Vector"])
    f = b.math("ADD", nz.outputs["Factor"], b.math("MULTIPLY", b.math("SUBTRACT", wr, 0.5), 0.35))
    col = b.ramp(f, [(0.30, dark), (0.70, light)], loc=(-850, 200))
    if root_col is not None:
        ra = b.attr("root", (-1100, 450)).outputs["Fac"]
        rc = b.ramp(f, [(0.30, root_col[0]), (0.72, root_col[1])], loc=(-850, 450))
        col = b.mix(ra, col, rc)
    if lichen is not None:  # pale lichen / weathering patches
        nz2 = b.n("ShaderNodeTexNoise", (-1100, 650))
        nz2.inputs["Scale"].default_value = 2.5
        nz2.inputs["Detail"].default_value = 4.0
        b.L(vec, nz2.inputs["Vector"])
        lf = b.math("MULTIPLY", b.math("SUBTRACT", nz2.outputs["Factor"], 0.55), 5.0, clamp=True)
        col = b.mix(b.math("MULTIPLY", lf, 0.7), col, lichen)
    if cavity:   # darken cracks / concave detail (Cycles pointiness)
        gp = b.n("ShaderNodeNewGeometry", (-1100, 900))
        cv = b.math("MULTIPLY", b.math("SUBTRACT", 0.52, gp.outputs["Pointiness"]), 12.0, clamp=True)
        col = b.mix(b.math("MULTIPLY", cv, cavity), col, srgb(40, 36, 32))
    # bump
    nb = b.n("ShaderNodeTexNoise", (-1100, -250))
    nb.inputs["Scale"].default_value = scale * 5
    nb.inputs["Detail"].default_value = 6.0
    b.L(vec, nb.inputs["Vector"])
    height = nb.outputs["Factor"]
    rgh = rough
    if waterline:
        geo = b.n("ShaderNodeNewGeometry", (-1500, -500))
        sz = b.n("ShaderNodeSeparateXYZ", (-1300, -500))
        b.L(geo.outputs["Position"], sz.inputs[0])
        z = sz.outputs[2]
        # wet: 1 below -0.02, fading to 0 at 0.3 (splash/tide zone)
        wet = b.math("SUBTRACT", 1.0, b.math("DIVIDE", b.math("SUBTRACT", z, -0.02), 0.32), clamp=True)
        # barnacle band -0.25 .. 0.22
        band = b.math("MULTIPLY", b.math("DIVIDE", b.math("SUBTRACT", z, -0.30), 0.15, clamp=True),
                      b.math("SUBTRACT", 1.0, b.math("DIVIDE", b.math("SUBTRACT", z, 0.08), 0.16), clamp=True))
        vo = b.n("ShaderNodeTexVoronoi", (-1100, -700))
        vo.inputs["Scale"].default_value = 70.0
        b.L(tc.outputs["Object"], vo.inputs["Vector"])
        spot = b.math("SUBTRACT", 1.0, b.math("DIVIDE", vo.outputs["Distance"], 0.42), clamp=True)
        spot = b.math("MULTIPLY", b.math("POWER", spot, 0.6), band)
        col = b.mix(b.math("MULTIPLY", wet, 0.55), col, (0.0, 0.0, 0.0))
        col = b.mix(b.math("MULTIPLY", wet, 0.35), col, srgb(52, 58, 38))   # algae tint
        col = b.mix(b.math("MULTIPLY", spot, 0.9), col, srgb(150, 146, 132))
        height = b.math("ADD", height, b.math("MULTIPLY", spot, 1.5))
        rgh = b.math("SUBTRACT", rough, b.math("MULTIPLY", wet, 0.5))
    bm = b.n("ShaderNodeBump", (500, -300))
    bm.inputs["Strength"].default_value = bump
    bm.inputs["Distance"].default_value = 0.01
    b.L(height, bm.inputs["Height"])
    bs = b.n("ShaderNodeBsdfPrincipled", (700, 0))
    b.L(col, bs.inputs["Base Color"])
    b.v(bs.inputs["Roughness"], rgh)
    b.L(bm.outputs[0], bs.inputs["Normal"])
    b.L(bs.outputs[0], out.inputs["Surface"])
    m.diffuse_color = (*light, 1.0)
    return m


def simple_material(name, color, rough=0.6, trans=0.0, trans_col=None, var=0.0, attr="leaf_rand",
                    color2=None, sheen=0.0, spec=0.5):
    """Small helper: colour (optionally ramped by an attribute) + optional translucency."""
    m = _new(name)
    b = NB(m)
    b.clear()
    out = b.n("ShaderNodeOutputMaterial", (800, 0))
    if color2 is not None:
        a = b.attr(attr, (-800, 0)).outputs["Fac"]
        col = b.ramp(a, [(0.0, color), (1.0, color2)], loc=(-500, 0))
    else:
        col = color
    bs = b.n("ShaderNodeBsdfPrincipled", (200, 100))
    b.v(bs.inputs["Base Color"], col)
    bs.inputs["Roughness"].default_value = rough
    bs.inputs["Sheen Weight"].default_value = sheen
    bs.inputs["Specular IOR Level"].default_value = spec
    if trans > 0:
        tr = b.n("ShaderNodeBsdfTranslucent", (200, -200))
        b.v(tr.inputs["Color"], trans_col or col)
        ms = b.n("ShaderNodeMixShader", (550, 0))
        ms.inputs[0].default_value = trans
        b.L(bs.outputs[0], ms.inputs[1])
        b.L(tr.outputs[0], ms.inputs[2])
        b.L(ms.outputs[0], out.inputs["Surface"])
    else:
        b.L(bs.outputs[0], out.inputs["Surface"])
    m.diffuse_color = (*color, 1.0)
    return m


# ---------------------------------------------------------------------------- palettes
# Mangrove: deep, slightly blue-green, glossy. Values are linear.
MANGROVE_STOPS = [
    (0.00, srgb(52, 88, 40)),
    (0.45, srgb(68, 108, 52)),
    (0.80, srgb(82, 122, 56)),
    (0.988, srgb(94, 130, 56)),
    (0.993, srgb(140, 140, 52)),
    (0.997, srgb(175, 150, 46)),
    (1.00, srgb(190, 135, 40)),
]
MANGROVE_YOUNG = srgb(128, 160, 62)    # new growth on the outermost / topmost leaves
INST_VAR = (0.08, 0.30)                # per-instance hue +-4 %, value +-15 % (Object Info > Random)
MAT_VAR = (0.12, 0.50)
# tree / shrub leaf grade (hue 0.5 = none, saturation, value): cooler, ~15 % less saturated, ~25 % darker.
# Mangrove sunlit average lands near linear (0.045, 0.10, 0.03).
TONE = {"mangrove": (0.512, 0.85, 0.75), "gumbo": (0.506, 0.86, 0.82), "buttonwood": (0.512, 0.74, 0.76),
        "seagrape": (0.512, 0.85, 0.70), "scrub": (0.512, 0.85, 0.76), "scrub_grey": (0.51, 0.85, 0.80),
        "buttonwood_shrub": (0.51, 0.85, 0.82)}                 # ground mats: stronger per-instance hue +-6 %, value +-25 %
MANGROVE_FAR = (srgb(46, 80, 32), srgb(68, 104, 44))   # islet crowns: same hue family as M_Leaf_Mangrove


def far_canopy_material(name="M_Leaf_MangroveFar", scale=1.0, cols=None, inst=None):
    """Leaf-mass surface for islet crown domes: each crown (crown_rand) gets its own
    hue/value shift; leaf-cluster clumping and a fine leafy speckle in the albedo
    plus a leafy bump so it never reads as smooth stone; lower dome (depth) darkens
    into the gaps between crowns. Moderate waxy specular like the near leaves."""
    m = _new(name)
    b = NB(m)
    b.clear()
    out = b.n("ShaderNodeOutputMaterial", (1000, 0))
    cr = b.attr("crown_rand", (-1500, 300)).outputs["Fac"]
    dp = b.attr("depth", (-1500, 100)).outputs["Fac"]
    tc = b.n("ShaderNodeTexCoord", (-1500, -200))
    cl = b.n("ShaderNodeTexNoise", (-1200, -100))         # sub-crown leaf clumps ~1 m
    cl.inputs["Scale"].default_value = 0.9 * scale
    cl.inputs["Detail"].default_value = 4.0
    cl.inputs["Roughness"].default_value = 0.6
    b.L(tc.outputs["Object"], cl.inputs["Vector"])
    vo = b.n("ShaderNodeTexVoronoi", (-1200, -350))       # leaf clusters ~0.3 m
    vo.inputs["Scale"].default_value = 3.2 * scale
    b.L(tc.outputs["Object"], vo.inputs["Vector"])
    vs = b.n("ShaderNodeTexVoronoi", (-1200, -600))       # single-leaf speckle ~0.1 m
    vs.inputs["Scale"].default_value = 11.0 * scale
    b.L(tc.outputs["Object"], vs.inputs["Vector"])
    sp = b.n("ShaderNodeSeparateColor", (-950, -600))
    b.L(vs.outputs["Color"], sp.inputs[0])
    # per-crown base colour (hue/value shift), a few yellower crowns
    col = b.ramp(cr, cols or [(0.0, srgb(40, 72, 28)), (0.35, MANGROVE_FAR[0]), (0.75, MANGROVE_FAR[1]),
                              (0.96, srgb(84, 116, 46)), (1.0, srgb(110, 130, 50))], loc=(-800, 300))
    if inst is not None:
        oi = b.n("ShaderNodeObjectInfo", (-1100, 550))
        ih = b.n("ShaderNodeHueSaturation", (-600, 450))
        b.v(ih.inputs["Hue"], b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", oi.outputs["Random"], 0.5), inst[0]), 0.5))
        b.v(ih.inputs["Value"], b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", oi.outputs["Random"], 0.5), inst[1]), 1.0))
        b.v(ih.inputs["Color"], col)
        col = ih.outputs[0]
    clump = b.math("ADD", 0.5, b.math("MULTIPLY", cl.outputs["Factor"], 1.0))
    speck = b.math("ADD", 0.5, b.math("MULTIPLY", sp.outputs[0], 0.95))
    shade = b.math("MULTIPLY", clump, speck)
    mul = b.n("ShaderNodeMix", (-500, 0))
    mul.data_type = "RGBA"; mul.blend_type = "MULTIPLY"
    b.v(mul.inputs["Factor"], 1.0)
    b.L(col, mul.inputs[6])
    cc = b.n("ShaderNodeCombineColor", (-700, -300))
    for k in range(3):
        b.L(shade, cc.inputs[k])
    b.L(cc.outputs[0], mul.inputs[7])
    col = mul.outputs[2]
    # cluster edges darker (gaps between leaf clusters)
    gap = b.math("MULTIPLY", b.math("SUBTRACT", vo.outputs["Distance"], 0.55), 2.5, clamp=True)
    col = b.mix(b.math("MULTIPLY", gap, 0.65), col, srgb(6, 10, 4))
    # lower dome -> deep shadow green in the crevices between crowns
    col = b.mix(b.math("MULTIPLY", b.math("POWER", dp, 1.6), 0.75), col, srgb(5, 8, 4))
    h = b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", 1.0, vo.outputs["Distance"]), 0.7),
               b.math("MULTIPLY", cl.outputs["Factor"], 0.6))
    h = b.math("ADD", h, b.math("MULTIPLY", sp.outputs[1], 0.25))
    bm0 = b.n("ShaderNodeBump", (250, -450))             # sub-crown florets (~1 m): breaks the smooth dome
    bm0.inputs["Strength"].default_value = 1.0
    bm0.inputs["Distance"].default_value = 0.5 / scale
    b.L(cl.outputs["Factor"], bm0.inputs["Height"])
    bm = b.n("ShaderNodeBump", (400, -300))
    bm.inputs["Strength"].default_value = 0.6
    bm.inputs["Distance"].default_value = 0.1 / scale
    b.L(h, bm.inputs["Height"])
    b.L(bm0.outputs[0], bm.inputs["Normal"])
    bs = b.n("ShaderNodeBsdfPrincipled", (650, 100))
    b.L(col, bs.inputs["Base Color"])
    bs.inputs["Roughness"].default_value = 0.62
    bs.inputs["Specular IOR Level"].default_value = 0.25
    b.L(bm.outputs[0], bs.inputs["Normal"])
    b.L(bs.outputs[0], out.inputs["Surface"])
    m.diffuse_color = (*MANGROVE_FAR[0], 1.0)
    return m


def core_material(name="M_Leaf_MangroveCore", cols=None):
    """Opaque inner canopy core of near clumps: very dark green-brown, matte,
    leafy speckle/bump; reads as the shadowed interior behind the leaf layer."""
    m = _new(name)
    b = NB(m)
    b.clear()
    out = b.n("ShaderNodeOutputMaterial", (900, 0))
    tc = b.n("ShaderNodeTexCoord", (-1400, 0))
    sh = b.attr("leaf_rand", (-1400, 250)).outputs["Fac"]
    vo = b.n("ShaderNodeTexVoronoi", (-1100, -200))
    vo.inputs["Scale"].default_value = 9.0
    b.L(tc.outputs["Object"], vo.inputs["Vector"])
    sp = b.n("ShaderNodeSeparateColor", (-900, -200))
    b.L(vo.outputs["Color"], sp.inputs[0])
    f = b.math("ADD", b.math("MULTIPLY", sh, 0.6), b.math("MULTIPLY", sp.outputs[0], 0.4))
    col = b.ramp(f, cols or [(0.0, srgb(30, 36, 20)), (0.5, srgb(40, 49, 26)), (1.0, srgb(52, 62, 30))], loc=(-600, 200))
    oi = b.n("ShaderNodeObjectInfo", (-600, 450))
    ih = b.n("ShaderNodeHueSaturation", (-350, 300))
    b.v(ih.inputs["Value"], b.math("ADD", b.math("MULTIPLY", b.math("SUBTRACT", oi.outputs["Random"], 0.5), 0.3), 1.0))
    b.v(ih.inputs["Color"], col)
    col = ih.outputs[0]
    nzc = b.n("ShaderNodeTexNoise", (-300, -450))         # coarse leaf-cluster relief
    nzc.inputs["Scale"].default_value = 3.5
    nzc.inputs["Detail"].default_value = 4.0
    b.L(tc.outputs["Object"], nzc.inputs["Vector"])
    bm0 = b.n("ShaderNodeBump", (0, -450))
    bm0.inputs["Strength"].default_value = 1.0
    bm0.inputs["Distance"].default_value = 0.15
    b.L(nzc.outputs["Factor"], bm0.inputs["Height"])
    col = b.mix(b.math("MULTIPLY", b.math("SUBTRACT", 0.55, nzc.outputs["Factor"]), 1.2, clamp=True), col, srgb(10, 13, 7))
    bm = b.n("ShaderNodeBump", (200, -250))
    bm.inputs["Strength"].default_value = 0.8
    bm.inputs["Distance"].default_value = 0.05
    b.L(b.math("SUBTRACT", 1.0, vo.outputs["Distance"]), bm.inputs["Height"])
    b.L(bm0.outputs[0], bm.inputs["Normal"])
    bs = b.n("ShaderNodeBsdfPrincipled", (500, 0))
    b.L(col, bs.inputs["Base Color"])
    bs.inputs["Roughness"].default_value = 0.75
    bs.inputs["Specular IOR Level"].default_value = 0.2
    b.L(bm.outputs[0], bs.inputs["Normal"])
    b.L(bs.outputs[0], out.inputs["Surface"])
    m.diffuse_color = (0.006, 0.009, 0.004, 1.0)
    return m


def far_under_material(name="M_MangroveFar_Under"):
    """Under-canopy band of far islets: black shadow on top, grey-brown prop-root
    streaks in the middle, pale mud/root line at the water (object z)."""
    m = _new(name)
    b = NB(m)
    b.clear()
    out = b.n("ShaderNodeOutputMaterial", (900, 0))
    tc = b.n("ShaderNodeTexCoord", (-1400, 0))
    sz = b.n("ShaderNodeSeparateXYZ", (-1200, 200))
    b.L(tc.outputs["Object"], sz.inputs[0])
    z = sz.outputs[2]
    mp = b.n("ShaderNodeMapping", (-1200, -200))
    mp.inputs["Scale"].default_value = (5.0, 5.0, 0.6)
    b.L(tc.outputs["Object"], mp.inputs["Vector"])
    nz = b.n("ShaderNodeTexNoise", (-1000, -200))
    nz.inputs["Scale"].default_value = 3.0
    nz.inputs["Detail"].default_value = 3.0
    b.L(mp.outputs[0], nz.inputs["Vector"])
    streak = b.math("MULTIPLY", b.math("SUBTRACT", nz.outputs["Factor"], 0.48), 8.0, clamp=True)
    base = b.ramp(z, [(0.0, srgb(62, 56, 46)), (0.05, srgb(112, 100, 82)), (0.18, srgb(90, 80, 66)),
                      (0.38, srgb(36, 32, 26)), (0.8, srgb(9, 11, 8)), (1.0, srgb(6, 8, 5))], loc=(-800, 200))
    zone = b.math("MULTIPLY", b.math("DIVIDE", b.math("SUBTRACT", z, 0.05), 0.2, clamp=True),
                  b.math("SUBTRACT", 1.0, b.math("DIVIDE", b.math("SUBTRACT", z, 0.55), 0.4), clamp=True))
    col = b.mix(b.math("MULTIPLY", streak, zone), base, srgb(118, 100, 82))
    bs = b.n("ShaderNodeBsdfPrincipled", (500, 0))
    b.L(col, bs.inputs["Base Color"])
    bs.inputs["Roughness"].default_value = 0.85
    b.L(bs.outputs[0], out.inputs["Surface"])
    m.diffuse_color = (0.03, 0.03, 0.025, 1.0)
    return m


def make_all():
    """Create every vegetation material; returns dict short-name -> material."""
    M = {}
    M["leaf_mangrove"] = leaf_material("M_Leaf_Mangrove", MANGROVE_STOPS, under=srgb(130, 140, 74),
                                       rough=0.25, rough_var=0.10, trans=0.45, trans_tint=(2.1, 2.6, 1.4),
                                       midrib=0.30, rib_col=srgb(130, 140, 60), spec=0.55, depth_dark=0.4,
                                       inst=INST_VAR, young_val=0.15, tone=TONE["mangrove"])
    M["bark_mangrove"] = bark_material("M_Bark_Mangrove", srgb(40, 36, 32), srgb(86, 79, 70),
                                       root_col=(srgb(78, 46, 32), srgb(130, 104, 84)), lichen=srgb(150, 148, 135))
    M["leaf_mangrove_far"] = far_canopy_material()
    M["mangrove_far_under"] = far_under_material()
    M["mangrove_core"] = core_material()
    M["land_core"] = core_material("M_Leaf_LandCore", [(0.0, srgb(32, 42, 24)), (0.5, srgb(46, 58, 30)),
                                                        (1.0, srgb(62, 74, 36))])
    M["leaf_gumbo"] = leaf_material("M_Leaf_GumboLimbo", [
        (0.0, srgb(62, 104, 40)), (0.6, srgb(80, 122, 48)), (0.95, srgb(96, 134, 50)), (1.0, srgb(150, 140, 60))],
        under=srgb(140, 150, 90), rough=0.28, trans=0.35, trans_tint=(1.9, 2.3, 1.3), midrib=0.25,
        rib_col=srgb(140, 150, 80), spec=0.5, depth_dark=0.4, inst=INST_VAR, young_val=0.15, tone=TONE["gumbo"])
    M["leaf_btw_tree"] = leaf_material("M_Leaf_ButtonwoodTree", [
        (0.0, srgb(46, 78, 36)), (0.6, srgb(60, 94, 42)), (0.95, srgb(76, 106, 48)), (1.0, srgb(130, 120, 60))],
        under=srgb(120, 132, 96), rough=0.36, trans=0.3, trans_tint=(1.8, 2.2, 1.4), midrib=0.2,
        rib_col=srgb(120, 130, 80), depth_dark=0.4, inst=INST_VAR, young_val=0.15, tone=TONE["buttonwood"])
    M["leaf_baycedar"] = leaf_material("M_Leaf_BayCedar", [
        (0.0, srgb(86, 108, 74)), (0.6, srgb(102, 124, 86)), (1.0, srgb(124, 140, 100))],
        under=srgb(150, 160, 130), rough=0.5, trans=0.25, trans_tint=(1.7, 2.0, 1.4), midrib=0.1,
        depth_dark=0.35, hue_var=0.02, inst=INST_VAR, sheen=0.4, young_val=0.15, tone=TONE["scrub_grey"])
    M["leaf_saltbush"] = leaf_material("M_Leaf_Saltbush", [
        (0.0, srgb(66, 98, 44)), (0.6, srgb(84, 114, 52)), (1.0, srgb(104, 128, 60))],
        under=srgb(130, 144, 96), rough=0.42, trans=0.3, trans_tint=(1.8, 2.2, 1.3), midrib=0.15,
        depth_dark=0.4, inst=INST_VAR, young_val=0.15, tone=TONE["scrub"])
    M["leaf_purslane"] = leaf_material("M_Leaf_Purslane", [
        (0.0, srgb(70, 88, 58)), (0.55, srgb(86, 100, 66)), (0.75, srgb(108, 100, 70)), (1.0, srgb(128, 74, 60))],
        under=srgb(120, 120, 96), rough=0.3, trans=0.25, midrib=0.0, depth_dark=0.2, inst=MAT_VAR,
        hue_var=0.06, val_var=0.45)
    # ground mats: desaturated (purslane ~ (0.07, 0.10, 0.05), dune grass ~ (0.16, 0.15, 0.08) linear)
    M["mat_purslane"] = far_canopy_material("M_Mat_Purslane", scale=6.0, inst=MAT_VAR, cols=[
        (0.0, srgb(62, 78, 54)), (0.45, srgb(76, 90, 62)), (0.75, srgb(94, 96, 66)), (1.0, srgb(116, 82, 64))])
    M["mat_vine"] = far_canopy_material("M_Mat_BeachVine", scale=5.0, inst=MAT_VAR, cols=[
        (0.0, srgb(66, 78, 44)), (0.5, srgb(84, 94, 52)), (1.0, srgb(104, 106, 60))])
    M["mat_grass"] = far_canopy_material("M_Mat_DuneGrass", scale=7.0, inst=MAT_VAR, cols=[
        (0.0, srgb(92, 92, 62)), (0.5, srgb(112, 108, 78)), (1.0, srgb(140, 128, 94))])
    M["bark_gumbo"] = bark_material("M_Bark_GumboLimbo", srgb(122, 66, 50), srgb(178, 112, 88), rough=0.55,
                                    bump=0.15, waterline=False, scale=2.5, lichen=srgb(160, 150, 120))
    M["leaf_seagrape"] = leaf_material("M_Leaf_SeaGrape", [
        (0.0, srgb(48, 80, 32)), (0.55, srgb(62, 96, 38)), (0.95, srgb(78, 106, 40)),
        (0.97, srgb(120, 84, 36)), (0.985, srgb(150, 56, 30)), (1.0, srgb(120, 36, 28))],
        under=srgb(130, 132, 80), rough=0.3, trans=0.3, trans_tint=(1.8, 2.2, 1.3), midrib=0.55,
        rib_col=srgb(160, 80, 56), blotch=0.12, veins=0.35, vein_freq=6.0, depth_dark=0.45, inst=INST_VAR,
        young_val=0.15, tone=TONE["seagrape"])
    M["leaf_buttonwood"] = leaf_material("M_Leaf_Buttonwood", [
        (0.0, srgb(82, 96, 72)), (0.5, srgb(100, 114, 88)), (0.9, srgb(118, 128, 100)),
        (1.0, srgb(140, 126, 70))], under=srgb(150, 156, 140), under_mix=0.6, rough=0.55,
        trans=0.15, midrib=0.15, rib_col=srgb(150, 150, 120), hue_var=0.02, val_var=0.25, sheen=0.7,
        inst=INST_VAR, tone=TONE["buttonwood_shrub"])
    M["leaf_bougain"] = leaf_material("M_Leaf_Bougainvillea", [
        (0.0, srgb(34, 62, 22)), (0.7, srgb(48, 80, 28)), (1.0, srgb(70, 96, 32))],
        under=srgb(90, 110, 56), rough=0.38, trans=0.25, midrib=0.25)
    M["bract"] = leaf_material("M_Bract_Bougainvillea", [
        (0.0, srgb(150, 14, 110)), (0.5, srgb(180, 22, 132)), (0.85, srgb(200, 44, 150)),
        (1.0, srgb(170, 90, 140))], under=srgb(200, 60, 140), under_mix=0.35, rough=0.5, trans=0.45,
        trans_tint=(1.3, 0.6, 1.2), midrib=0.18, rib_col=srgb(230, 140, 170), depth_dark=0.4,
        hue_var=0.03, val_var=0.25, blotch=0.08)
    M["leaf_weed"] = leaf_material("M_Leaf_Weed", [
        (0.0, srgb(50, 70, 28)), (0.5, srgb(70, 88, 34)), (0.8, srgb(96, 100, 40)),
        (0.9, srgb(140, 122, 64)), (1.0, srgb(160, 140, 90))], under=srgb(110, 120, 70),
        rough=0.5, trans=0.25, midrib=0.25)
    M["grass"] = leaf_material("M_Leaf_Grass", [
        (0.0, srgb(82, 90, 52)), (0.35, srgb(108, 108, 66)), (0.55, srgb(150, 134, 84)),
        (0.8, srgb(178, 158, 108)), (1.0, srgb(196, 178, 130))], under=srgb(150, 140, 100),
        under_mix=0.3, rough=0.55, trans=0.3, trans_tint=(1.5, 1.4, 0.8), midrib=0.12,
        rib_col=srgb(170, 160, 110), depth_dark=0.55, hue_var=0.02, val_var=0.3, blotch=0.1,
        tip_col=srgb(176, 156, 108), tip_amt=1.2)
    M["seedhead"] = leaf_material("M_SeedHead_SeaOats", [
        (0.0, srgb(140, 116, 72)), (0.5, srgb(172, 146, 96)), (1.0, srgb(196, 174, 122))],
        under=srgb(160, 140, 100), under_mix=0.3, rough=0.6, trans=0.35, trans_tint=(1.5, 1.3, 0.8),
        midrib=0.2, rib_col=srgb(120, 96, 60), depth_dark=0.3, hue_var=0.02, val_var=0.3)
    M["leaf_vine"] = leaf_material("M_Leaf_BeachVine", [
        (0.0, srgb(62, 80, 40)), (0.6, srgb(78, 94, 46)), (0.92, srgb(96, 106, 52)),
        (1.0, srgb(150, 130, 60))], under=srgb(120, 130, 84), rough=0.35, trans=0.25, midrib=0.4, inst=MAT_VAR,
        rib_col=srgb(110, 120, 60))
    M["flower_vine"] = leaf_material("M_Flower_BeachVine", [
        (0.0, srgb(150, 60, 150)), (1.0, srgb(190, 90, 175))], under=srgb(210, 150, 200),
        rough=0.5, trans=0.4, trans_tint=(1.3, 0.8, 1.3), midrib=0.0, rib_col=srgb(110, 20, 90),
        depth_dark=0.75, blotch=0.05)
    M["wrack"] = leaf_material("M_Wrack", [
        (0.0, srgb(22, 18, 12)), (0.3, srgb(44, 34, 18)), (0.5, srgb(84, 64, 30)),
        (0.75, srgb(120, 92, 46)), (0.9, srgb(150, 128, 86)), (1.0, srgb(170, 150, 110))],
        under=srgb(60, 46, 28), under_mix=0.3, rough=0.55, trans=0.12, trans_tint=(1.2, 1.0, 0.6),
        midrib=0.0, depth_dark=0.6, hue_var=0.04, val_var=0.5, blotch=0.15)
    M["seed"] = simple_material("M_Seed_Buttonwood", srgb(70, 52, 36), rough=0.7, color2=srgb(110, 90, 60))
    M["stem_green"] = bark_material("M_Bark_Twig", srgb(70, 62, 44), srgb(112, 100, 74), rough=0.7,
                                    bump=0.15, waterline=False, scale=12.0)
    M["bark_buttonwood"] = bark_material("M_Bark_Buttonwood", srgb(66, 56, 48), srgb(126, 116, 104),
                                         rough=0.85, bump=0.4, waterline=False, scale=8.0,
                                         lichen=srgb(160, 156, 140))
    M["bark_seagrape"] = bark_material("M_Bark_SeaGrape", srgb(58, 50, 44), srgb(104, 94, 82),
                                       rough=0.8, bump=0.3, waterline=False, scale=5.0,
                                       lichen=srgb(170, 160, 140))
    M["driftwood"] = bark_material("M_Bark_Driftwood", srgb(104, 98, 90), srgb(176, 170, 158),
                                   rough=0.9, bump=1.0, waterline=False, grain=True, scale=9.0,
                                   lichen=srgb(150, 140, 122), cavity=0.85)
    M["straw"] = bark_material("M_Straw", srgb(140, 120, 80), srgb(190, 170, 124), rough=0.65,
                               bump=0.1, waterline=False, scale=20.0)
    return M
