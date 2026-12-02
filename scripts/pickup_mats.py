"""Materials for the procedural pickup. Own materials are M_Pickup_* (object space = truck
metres, so they keep working when the asset is moved); shared ones come from the library
through common.get_material.

M_Pickup_Paint / M_Pickup_Primer read per-object custom properties (Attribute node, OBJECT):
  rust  0..2   rust bloom amount (edges, rockers, arch lips, windscreen base, tailgate seam)
  oxid  0..1   chalky oxidised clear coat (mostly on upward faces)
  dirt  0..1.5 limestone dust (lower body splash, crevices, flat tops)
  band  0/1    white side band between the body creases (side-facing faces only)
and the paint colour from obj.color (linear RGB), band colour from the RGB node BAND_COLOR.
"""
import math

import bpy

import common


class NB:
    """Tiny node-graph builder."""

    def __init__(self, mat):
        self.nt = mat.node_tree
        self.mat = mat

    def node(self, t, **kw):
        n = self.nt.nodes.new(t)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def put(self, sock, val):
        if isinstance(val, bpy.types.NodeSocket):
            self.nt.links.new(val, sock)
        elif val is not None:
            if isinstance(val, (int, float)) and hasattr(sock, "default_value") and \
                    hasattr(sock.default_value, "__len__"):
                sock.default_value = [val] * len(sock.default_value)
            else:
                sock.default_value = val

    def math(self, op, a, b=None, c=None, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.put(n.inputs[0], a)
        if b is not None:
            self.put(n.inputs[1], b)
        if c is not None:
            self.put(n.inputs[2], c)
        return n.outputs[0]

    def add(self, *xs):
        r = xs[0]
        for x in xs[1:]:
            r = self.math("ADD", r, x)
        return r

    def mul(self, *xs):
        r = xs[0]
        for x in xs[1:]:
            r = self.math("MULTIPLY", r, x)
        return r

    def inv(self, a):
        return self.math("SUBTRACT", 1.0, a)

    def clamp01(self, a):
        return self.math("ADD", a, 0.0, clamp=True)

    def vmath(self, op, a, b=None, scale=None):
        n = self.node("ShaderNodeVectorMath", operation=op)
        self.put(n.inputs[0], a)
        if b is not None:
            self.put(n.inputs[1], b)
        if scale is not None:
            self.put(n.inputs["Scale"], scale)
        if op in ("LENGTH", "DOT_PRODUCT", "DISTANCE"):
            return n.outputs["Value"]
        return n.outputs["Vector"]

    def sep(self, v):
        n = self.node("ShaderNodeSeparateXYZ")
        self.put(n.inputs[0], v)
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def comb(self, x, y, z):
        n = self.node("ShaderNodeCombineXYZ")
        self.put(n.inputs[0], x); self.put(n.inputs[1], y); self.put(n.inputs[2], z)
        return n.outputs[0]

    def mr(self, v, f0, f1, t0=0.0, t1=1.0, smooth=True):
        n = self.node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP" if smooth else "LINEAR",
                      clamp=True)
        self.put(n.inputs[0], v)
        self.put(n.inputs[1], f0); self.put(n.inputs[2], f1)
        self.put(n.inputs[3], t0); self.put(n.inputs[4], t1)
        return n.outputs[0]

    def mixc(self, fac, a, b, blend="MIX"):
        n = self.node("ShaderNodeMix", data_type="RGBA", blend_type=blend, clamp_factor=True)
        ins = {s.identifier: s for s in n.inputs}
        self.put(ins["Factor_Float"], fac)
        self.put(ins["A_Color"], a)
        self.put(ins["B_Color"], b)
        return {s.identifier: s for s in n.outputs}["Result_Color"]

    def mixf(self, fac, a, b):
        n = self.node("ShaderNodeMix", data_type="FLOAT", clamp_factor=True)
        ins = {s.identifier: s for s in n.inputs}
        self.put(ins["Factor_Float"], fac)
        self.put(ins["A_Float"], a)
        self.put(ins["B_Float"], b)
        return {s.identifier: s for s in n.outputs}["Result_Float"]

    def noise(self, vec, scale, detail=2.0, rough=0.5, dist=0.0):
        n = self.node("ShaderNodeTexNoise")
        self.put(n.inputs["Vector"], vec)
        self.put(n.inputs["Scale"], scale)
        self.put(n.inputs["Detail"], detail)
        self.put(n.inputs["Roughness"], rough)
        self.put(n.inputs["Distortion"], dist)
        return n.outputs["Fac"], n.outputs["Color"]

    def voronoi(self, vec, scale, feature="F1", rand=1.0):
        n = self.node("ShaderNodeTexVoronoi", feature=feature)
        self.put(n.inputs["Vector"], vec)
        self.put(n.inputs["Scale"], scale)
        self.put(n.inputs["Randomness"], rand)
        return n.outputs["Distance"], n.outputs.get("Color")

    def rgb(self, col, name=None):
        n = self.node("ShaderNodeRGB")
        n.outputs[0].default_value = (*col[:3], 1.0)
        if name:
            n.name = n.label = name
        return n.outputs[0]

    def value(self, v, name=None):
        n = self.node("ShaderNodeValue")
        n.outputs[0].default_value = v
        if name:
            n.name = n.label = name
        return n.outputs[0]

    def prop(self, name):
        n = self.node("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name=name)
        return n.outputs["Fac"]

    def texco(self):
        n = self.node("ShaderNodeTexCoord")
        return n.outputs["Object"], n.outputs["Normal"]

    def bsdf(self):
        return next(n for n in self.nt.nodes if n.type == "BSDF_PRINCIPLED")

    def output(self):
        return next(n for n in self.nt.nodes if n.type == "OUTPUT_MATERIAL")

    def bump(self, height, strength, distance=0.002, normal=None):
        n = self.node("ShaderNodeBump")
        self.put(n.inputs["Strength"], strength)
        self.put(n.inputs["Distance"], distance)
        self.put(n.inputs["Height"], height)
        if normal is not None:
            self.put(n.inputs["Normal"], normal)
        return n.outputs["Normal"]

    def ao(self, dist, inside=False, samples=8):
        n = self.node("ShaderNodeAmbientOcclusion", inside=inside, only_local=True, samples=samples)
        self.put(n.inputs["Distance"], dist)
        return n.outputs["AO"]


def _new(name):
    m = bpy.data.materials.get(name)
    if m is not None:
        bpy.data.materials.remove(m)
    return bpy.data.materials.new(name)


# --------------------------------------------------------------------------- car paint
def make_paint(name, primer=False, band_color=(0.80, 0.79, 0.74), band_z=(0.80, 1.065),
               arch_x=1.675):
    mat = _new(name)
    nb = NB(mat)
    b = nb.bsdf()
    P, N = nb.texco()
    px, py, pz = nb.sep(P)
    nx, ny, nz = nb.sep(N)
    oi = nb.node("ShaderNodeObjectInfo")
    base = oi.outputs["Color"]
    rustp, oxp, dirtp, bandp = nb.prop("rust"), nb.prop("oxid"), nb.prop("dirt"), nb.prop("band")
    wearp = nb.prop("wear")   # extra all-over rust/scuff (bed floor)

    # --- two-tone side band (side-facing faces only, between the creases)
    if not primer:
        bandc = nb.rgb(band_color, "BAND_COLOR")
        z0 = nb.value(band_z[0], "BAND_Z0")
        z1 = nb.value(band_z[1], "BAND_Z1")
        inb = nb.mul(nb.mr(pz, nb.math("SUBTRACT", z0, 0.003), nb.math("ADD", z0, 0.003)),
                     nb.inv(nb.mr(pz, nb.math("SUBTRACT", z1, 0.003), nb.math("ADD", z1, 0.003))))
        side = nb.mr(nb.math("ABSOLUTE", ny), 0.55, 0.8)
        band = nb.mul(inb, side, bandp)
        base = nb.mixc(band, base, bandc)

    # --- large-scale fade mottling
    mott, _ = nb.noise(P, 0.9, 3.0, 0.55)
    base = nb.mixc(nb.mr(mott, 0.3, 0.7, 0.0, 0.35), base, nb.mixc(0.5, base, (0.75, 0.75, 0.72, 1)))

    # --- oxidation (chalky clear coat) mostly on upward faces
    up = nb.mr(nz, 0.25, 0.85)
    oxn, _ = nb.noise(P, 1.3, 4.0, 0.6)
    oxf, _ = nb.noise(P, 9.0, 2.0, 0.5)
    ox = nb.mul(oxp, nb.add(nb.mul(up, 0.85), 0.18),
                nb.mr(nb.add(oxn, nb.mul(oxf, 0.25)), 0.38, 0.72))
    ox = nb.clamp01(ox)
    chalk = nb.mixc(0.55, base, (0.62, 0.62, 0.60, 1))
    col = nb.mixc(nb.mul(ox, 0.9), base, chalk)

    # --- rust zones
    low = nb.inv(nb.mr(pz, 0.47, 0.74))
    ax = nb.math("SUBTRACT", nb.math("ABSOLUTE", px), arch_x)
    az = nb.math("SUBTRACT", pz, 0.43)
    ad = nb.math("SQRT", nb.add(nb.mul(ax, ax), nb.mul(az, az)))
    archz = nb.mul(nb.inv(nb.mr(nb.math("ABSOLUTE", nb.math("SUBTRACT", ad, 0.50)), 0.015, 0.12)),
                   nb.mr(pz, 0.45, 0.56))
    wx = nb.math("SUBTRACT", px, 1.03)
    wz = nb.math("SUBTRACT", pz, 1.30)
    wsd = nb.math("SQRT", nb.add(nb.mul(wx, wx), nb.mul(wz, wz)))
    wsz = nb.inv(nb.mr(wsd, 0.04, 0.17))
    rearz = nb.mul(nb.mr(nb.math("MULTIPLY", px, -1.0), 2.55, 2.78), nb.inv(nb.mr(pz, 0.62, 1.05)))
    zone = nb.add(nb.mul(low, 0.85), archz, nb.mul(wsz, 0.9), nb.mul(rearz, 0.8), 0.06, wearp)
    edge = nb.inv(nb.ao(0.012, inside=True, samples=6))
    edge = nb.mr(edge, 0.05, 0.6)
    n1, _ = nb.noise(P, 3.2, 6.0, 0.62)
    n2, _ = nb.noise(P, 16.0, 3.0, 0.6)
    brk = nb.clamp01(nb.add(nb.mul(n1, 0.75), nb.mul(n2, 0.5), -0.33))
    amt = nb.mul(rustp, nb.add(nb.mul(zone, nb.add(0.5, nb.mul(edge, 1.4))), nb.mul(edge, 0.22)),
                 nb.mul(brk, 1.9))
    rust = nb.mr(amt, 0.46, 0.58)
    blister = nb.clamp01(nb.math("SUBTRACT", nb.mr(amt, 0.28, 0.46), rust))
    rn, _ = nb.noise(P, 38.0, 4.0, 0.6)
    rustc = nb.mixc(nb.mr(rn, 0.35, 0.65), (0.085, 0.032, 0.014, 1), (0.34, 0.12, 0.035, 1))
    col = nb.mixc(nb.mul(blister, 0.55), col, nb.mixc(0.5, col, (0.16, 0.08, 0.03, 1), "MULTIPLY"))
    col = nb.mixc(rust, col, rustc)

    # --- limestone dust: lower-body splash, crevices, flat tops
    crev = nb.mr(nb.inv(nb.ao(0.05, inside=False, samples=6)), 0.1, 0.7)
    splv = nb.vmath("MULTIPLY", P, (7.0, 7.0, 1.6))
    spl, _ = nb.noise(splv, 1.0, 5.0, 0.62)
    lowd = nb.mul(nb.inv(nb.mr(pz, 0.28, 1.0)), nb.mr(spl, 0.32, 0.62))
    topn, _ = nb.noise(P, 5.0, 3.0, 0.5)
    topd = nb.mul(nb.mr(nz, 0.6, 0.95), nb.mr(topn, 0.3, 0.7), 0.4)
    dust = nb.clamp01(nb.mul(dirtp, nb.add(lowd, topd, nb.mul(crev, 0.55))))
    col = nb.mixc(nb.mul(dust, 0.85), col, (0.50, 0.465, 0.40, 1))

    # --- surface response
    rough0 = 0.62 if primer else 0.30
    rough = nb.mixf(ox, rough0, 0.74)
    rough = nb.mixf(blister, rough, 0.6)
    rough = nb.mixf(rust, rough, 0.88)
    rough = nb.mixf(dust, rough, 0.9)
    coat = nb.mul(nb.inv(ox), nb.inv(rust), nb.inv(dust), 0.0 if primer else 0.55)
    nb.put(b.inputs["Base Color"], col)
    nb.put(b.inputs["Roughness"], rough)
    nb.put(b.inputs["Coat Weight"], coat)
    nb.put(b.inputs["Coat Roughness"], 0.12)
    rb, _ = nb.noise(P, 90.0, 3.0, 0.6)
    bb, _ = nb.noise(P, 160.0, 2.0, 0.5)
    op, _ = nb.noise(P, 240.0, 1.0, 0.5)
    h = nb.add(nb.mul(rust, rb, 1.0), nb.mul(blister, bb, 0.6), nb.mul(op, 0.04))
    nb.put(b.inputs["Normal"], nb.bump(h, 0.35, 0.0015))
    return mat


# --------------------------------------------------------------------------- misc own materials
def make_under():
    mat = _new("M_Pickup_Under")
    nb = NB(mat)
    b = nb.bsdf()
    P, N = nb.texco()
    n1, _ = nb.noise(P, 2.5, 5.0, 0.65)
    n2, _ = nb.noise(P, 20.0, 3.0, 0.6)
    r = nb.mr(nb.add(n1, nb.mul(n2, 0.4)), 0.55, 0.75)
    col = nb.mixc(r, (0.018, 0.017, 0.016, 1), (0.085, 0.038, 0.016, 1))
    _, _, pz = nb.sep(P)
    col = nb.mixc(nb.mul(nb.inv(nb.mr(pz, 0.15, 0.6)), 0.3), col, (0.30, 0.28, 0.24, 1))
    nb.put(b.inputs["Base Color"], col)
    nb.put(b.inputs["Roughness"], nb.mixf(r, 0.6, 0.9))
    nb.put(b.inputs["Normal"], nb.bump(nb.mul(r, n2), 0.3, 0.002))
    return mat


def make_tyre():
    mat = _new("M_Pickup_Tyre")
    nb = NB(mat)
    b = nb.bsdf()
    P, N = nb.texco()
    nx, ny, nz = nb.sep(N)
    _, _, pz = nb.sep(P)
    side = nb.mr(nb.math("ABSOLUTE", ny), 0.45, 0.8)
    n1, _ = nb.noise(P, 6.0, 4.0, 0.6)
    tread = (0.05, 0.048, 0.046, 1)
    wall = (0.045, 0.039, 0.033, 1)
    col = nb.mixc(side, tread, wall)
    dust = nb.mul(nb.add(nb.mul(nb.inv(nb.mr(pz, 0.04, 0.5)), 0.8), 0.15), nb.mr(n1, 0.35, 0.7))
    col = nb.mixc(nb.mul(dust, 0.6), col, (0.42, 0.39, 0.33, 1))
    nb.put(b.inputs["Base Color"], col)
    nb.put(b.inputs["Roughness"], nb.mixf(side, 0.72, 0.86))
    fb, _ = nb.noise(P, 300.0, 2.0, 0.5)
    nb.put(b.inputs["Normal"], nb.bump(fb, 0.15, 0.001))
    return mat


def make_vinyl():
    mat = _new("M_Pickup_Vinyl")
    nb = NB(mat)
    b = nb.bsdf()
    P, N = nb.texco()
    nx, ny, nz = nb.sep(N)
    base = nb.node("ShaderNodeObjectInfo").outputs["Color"]
    d, _ = nb.voronoi(P, 22.0, "DISTANCE_TO_EDGE")
    cr = nb.inv(nb.mr(d, 0.0, 0.035))
    n1, _ = nb.noise(P, 4.0, 3.0, 0.5)
    crk = nb.mul(cr, nb.mr(n1, 0.45, 0.65), nb.mr(nz, 0.2, 0.8))
    col = nb.mixc(nb.mul(nb.mr(nz, 0.3, 0.9), 0.45), base, nb.mixc(0.5, base, (0.7, 0.66, 0.58, 1)))
    col = nb.mixc(crk, col, (0.05, 0.035, 0.025, 1))
    nb.put(b.inputs["Base Color"], col)
    nb.put(b.inputs["Roughness"], nb.mixf(crk, 0.55, 0.8))
    nb.put(b.inputs["Normal"], nb.bump(nb.inv(crk), 0.4, 0.002))
    return mat


def make_glass(name, wipers=None, ws_origin=(1.052, 0.0, 1.268), ws_up=(-0.6753, 0.0, 0.7377)):
    """Old dirty glass: Transparent/Glossy by Fresnel, mixed with a dust film.
    wipers: list of (u, v) pivots in windscreen plane coords (u = truck y, v = up the glass)."""
    mat = _new(name)
    nb = NB(mat)
    nt = nb.nt
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nb.node("ShaderNodeOutputMaterial")
    P, N = nb.texco()
    tr = nb.node("ShaderNodeBsdfTransparent")
    tr.inputs["Color"].default_value = (0.80, 0.86, 0.83, 1)
    gl = nb.node("ShaderNodeBsdfGlossy")
    gl.inputs["Roughness"].default_value = 0.02
    fr = nb.node("ShaderNodeFresnel")
    fr.inputs["IOR"].default_value = 1.52
    m1 = nb.node("ShaderNodeMixShader")
    nt.links.new(fr.outputs[0], m1.inputs[0])
    nt.links.new(tr.outputs[0], m1.inputs[1])
    nt.links.new(gl.outputs[0], m1.inputs[2])
    n1, _ = nb.noise(P, 7.0, 7.0, 0.62)
    n2, _ = nb.noise(P, 45.0, 3.0, 0.6)
    _, _, pz = nb.sep(P)
    dirt = nb.add(nb.mr(nb.add(n1, nb.mul(n2, 0.3)), 0.45, 0.9, 0.03, 0.22),
                  nb.mul(nb.inv(nb.mr(pz, 1.25, 1.55)), 0.12))
    if wipers:
        rel = nb.vmath("SUBTRACT", P, ws_origin)
        u = nb.sep(rel)[1]
        v = nb.vmath("DOT_PRODUCT", rel, ws_up)
        clean_tot = None
        arc_tot = None
        for (up_, vp_) in wipers:
            du = nb.math("SUBTRACT", u, up_)
            dv = nb.math("SUBTRACT", v, vp_)
            r = nb.math("SQRT", nb.add(nb.mul(du, du), nb.mul(dv, dv)))
            ang = nb.math("ARCTAN2", dv, nb.math("MULTIPLY", du, -1.0))
            ring = nb.mul(nb.mr(r, 0.22, 0.25), nb.inv(nb.mr(r, 0.63, 0.66)))
            sect = nb.inv(nb.mr(ang, 1.80, 1.88))
            clean = nb.mul(ring, sect)
            arc = nb.add(nb.mul(nb.mr(r, 0.63, 0.66), nb.inv(nb.mr(r, 0.68, 0.74)), sect),
                         nb.mul(nb.mr(ang, 1.80, 1.88), nb.inv(nb.mr(ang, 1.92, 2.05)), ring))
            clean_tot = clean if clean_tot is None else nb.math("MAXIMUM", clean_tot, clean)
            arc_tot = arc if arc_tot is None else nb.math("MAXIMUM", arc_tot, arc)
        dirt = nb.add(nb.mul(dirt, nb.inv(nb.mul(clean_tot, 0.85))), nb.mul(arc_tot, 0.35))
    dirt = nb.clamp01(dirt)
    dp = nb.node("ShaderNodeBsdfPrincipled")
    dp.inputs["Base Color"].default_value = (0.56, 0.53, 0.46, 1)
    dp.inputs["Roughness"].default_value = 0.85
    m2 = nb.node("ShaderNodeMixShader")
    nt.links.new(dirt, m2.inputs[0])
    nt.links.new(m1.outputs[0], m2.inputs[1])
    nt.links.new(dp.outputs[0], m2.inputs[2])
    nt.links.new(m2.outputs[0], out.inputs["Surface"])
    return mat


def make_lens(name, base, rough=0.2, metallic=0.0, coat=1.0, flute=0.0):
    mat = _new(name)
    nb = NB(mat)
    b = nb.bsdf()
    nb.put(b.inputs["Base Color"], (*base, 1))
    nb.put(b.inputs["Roughness"], rough)
    nb.put(b.inputs["Metallic"], metallic)
    nb.put(b.inputs["Coat Weight"], coat)
    nb.put(b.inputs["Coat Roughness"], 0.05)
    if flute:
        P, N = nb.texco()
        w = nb.node("ShaderNodeTexWave", wave_type="BANDS", bands_direction="Y")
        nb.put(w.inputs["Vector"], P)
        nb.put(w.inputs["Scale"], 18.0)
        nb.put(b.inputs["Normal"], nb.bump(w.outputs["Fac"], flute, 0.002))
    return mat


def emissive_lens(name, emis_col, strength, base, rough=0.2, metallic=0.0, flute=0.0, haze=0.0):
    """common.emissive_material (keeps the LIGHTS_ON switch) + a lens BSDF added on top,
    so the lens still reads as a lens when the lights are off."""
    mat = common.emissive_material(name, emis_col, strength)
    nt = mat.node_tree
    nb = NB(mat)
    out = nb.output()
    em = next(n for n in nt.nodes if n.type == "EMISSION")
    b = nb.node("ShaderNodeBsdfPrincipled")
    b.inputs["Base Color"].default_value = (*base, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Coat Weight"].default_value = 1.0
    b.inputs["Coat Roughness"].default_value = 0.04 + haze
    P, N = nb.texco()
    if flute:
        w = nb.node("ShaderNodeTexWave", wave_type="BANDS", bands_direction="Y")
        nb.put(w.inputs["Vector"], P)
        nb.put(w.inputs["Scale"], 20.0)
        nb.put(b.inputs["Normal"], nb.bump(w.outputs["Fac"], flute, 0.002))
    if haze:
        hn, _ = nb.noise(P, 12.0, 4.0, 0.6)
        nb.put(b.inputs["Roughness"], nb.mr(hn, 0.3, 0.7, rough, rough + haze))
    add = nb.node("ShaderNodeAddShader")
    nt.links.new(b.outputs[0], add.inputs[0])
    nt.links.new(em.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs["Surface"])
    return mat


def make_sticker():
    """Faded, half-peeled bumper sticker; needs a UV map (0..1 over the sticker)."""
    mat = _new("M_Pickup_Sticker")
    nb = NB(mat)
    nt = nb.nt
    b = nb.bsdf()
    uvn = nb.node("ShaderNodeUVMap")
    uv = uvn.outputs[0]
    u, v, _ = nb.sep(uv)
    wave = nb.math("ADD", nb.mul(nb.math("SINE", nb.mul(u, 9.0)), 0.12), 0.45)
    bandm = nb.mul(nb.mr(v, nb.math("SUBTRACT", wave, 0.12), nb.math("SUBTRACT", wave, 0.09)),
                   nb.inv(nb.mr(v, nb.math("ADD", wave, 0.09), nb.math("ADD", wave, 0.12))))
    ex = nb.math("SUBTRACT", u, 0.78)
    ey = nb.math("SUBTRACT", v, 0.55)
    ell = nb.math("SQRT", nb.add(nb.mul(ex, ex, 9.0), nb.mul(ey, ey, 1.6)))
    disc = nb.inv(nb.mr(ell, 0.24, 0.27))
    col = nb.mixc(bandm, (0.30, 0.52, 0.62, 1), (0.85, 0.83, 0.76, 1))
    col = nb.mixc(disc, col, (0.80, 0.42, 0.20, 1))
    col = nb.mixc(0.45, col, (0.75, 0.74, 0.70, 1))
    obj = nb.node("ShaderNodeTexCoord").outputs["Object"]
    n1, _ = nb.noise(obj, 18.0, 5.0, 0.65)
    du = nb.math("MINIMUM", u, nb.inv(u))
    dv = nb.math("MINIMUM", v, nb.inv(v))
    edge = nb.math("MINIMUM", nb.mul(du, 4.0), dv)
    peel = nb.mr(nb.add(nb.mul(nb.inv(edge), 0.9), nb.mul(n1, 0.6)), 1.05, 1.12)
    nb.put(b.inputs["Base Color"], col)
    nb.put(b.inputs["Roughness"], 0.6)
    tr = nb.node("ShaderNodeBsdfTransparent")
    mx = nb.node("ShaderNodeMixShader")
    out = nb.output()
    nt.links.new(peel, mx.inputs[0])
    nt.links.new(b.outputs[0], mx.inputs[1])
    nt.links.new(tr.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], out.inputs["Surface"])
    return mat


def make_flat(name, col, rough=0.5, metallic=0.0):
    mat = _new(name)
    b = NB(mat).bsdf()
    b.inputs["Base Color"].default_value = (*col, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    return mat


# --------------------------------------------------------------------------- all materials
def build_all(cfg):
    M = {}
    M["paint"] = make_paint("M_Pickup_Paint", band_color=cfg["BAND_COLOR"], band_z=cfg["BAND_Z"])
    M["primer"] = make_paint("M_Pickup_Primer", primer=True)
    M["under"] = make_under()
    M["tyre"] = make_tyre()
    M["vinyl"] = make_vinyl()
    M["glass"] = make_glass("M_Pickup_Glass")
    M["windscreen"] = make_glass("M_Pickup_Windscreen", wipers=cfg["WIPER_PIVOTS"])
    M["lens_amber"] = emissive_lens("Pickup_Parking", (1.0, 0.45, 0.06), 4.0, (0.55, 0.22, 0.03), 0.15,
                                    haze=0.2)
    M["lens_clear"] = make_lens("M_Pickup_LensClear", (0.55, 0.55, 0.52), 0.12, 0.6, flute=0.15)
    M["headlight"] = emissive_lens("Headlight", cfg["HEADLIGHT_COLOR"], cfg["HEADLIGHT_LENS_STRENGTH"],
                                   (0.62, 0.56, 0.40), 0.18, metallic=0.65, flute=0.25, haze=0.3)
    M["taillight"] = emissive_lens("Taillight", (1.0, 0.035, 0.02), cfg["TAILLIGHT_LENS_STRENGTH"],
                                   (0.28, 0.012, 0.008), 0.15, haze=0.15)
    M["marker_red"] = make_lens("M_Pickup_LensRed", (0.25, 0.01, 0.008), 0.18)
    M["dome"] = emissive_lens("Pickup_Dome", (1.0, 0.80, 0.58), 2.0, (0.7, 0.68, 0.62), 0.4)
    M["sticker"] = make_sticker()
    M["plate"] = make_flat("M_Pickup_Plate", (0.70, 0.69, 0.64), 0.45, 0.2)
    M["plate_ink"] = make_flat("M_Pickup_PlateInk", (0.015, 0.09, 0.045), 0.4)
    M["black"] = make_flat("M_Pickup_Black", (0.012, 0.012, 0.013), 0.6)
    M["gauge"] = make_flat("M_Pickup_Gauge", (0.55, 0.53, 0.47), 0.35)
    # shared library
    for k, nm in (("metal", "Metal_Painted"), ("chrome", "Chrome"), ("rubber", "Rubber"),
                  ("rust", "Metal_Rust"), ("plastic", "Plastic_Tint"), ("fiberglass", "Fiberglass_White"),
                  ("rope", "Rope"), ("wood", "Wood_Dock"), ("concrete", "Concrete_Old"),
                  ("galv", "Metal_Galvanized")):
        M[k] = common.get_material(nm)
    return M
