"""Materials for the terrain asset: M_Terrain, M_Water, M_Water_Floor, NG_WaterVolume.
Imported by build_terrain.py (needs bpy). All look knobs are the constants in LOOK below.
"""
import math
import bpy

# ============================================================================ look knobs
LOOK = dict(
    # --- water volume (per metre). Clear-seawater absorption, then tuned by eye.
    ABSORPTION=(1.10, 0.130, 0.045),     # sigma_a R, G, B  [1/m] (start 0.40/0.065/0.025, tuned)
    ABSORPTION_SCALE=1.0,
    SCATTER=(0.022, 0.026, 0.030),       # sigma_s R, G, B  [1/m]  (fine particulates, near grey)
    SCATTER_ANISO=0.75,                  # Henyey-Greenstein g (forward scattering)
    # --- water surface
    WATER_IOR=1.33,
    ROUGH_GLASSY=0.004,                  # roughness inside glassy patches
    ROUGH_RIPPLED=0.035,                 # roughness inside cat's-paw patches
    WAVE_TILE_M=(8.0, 2.9, 41.0),        # world size of the 3 slope-map samples (m)
    WAVE_TILE_ROT=(0.0, 61.0, 23.0),     # their rotations (deg)
    SLOPE_BAY=0.07,                      # capillary slope amplitude, bay (north)
    SLOPE_OCEAN=0.11,                    # capillary slope amplitude, ocean side (south)
    SLOPE_SWELL=0.05,                    # long-wave slope added on the ocean side (far field)
    CATPAW_SCALE=55.0,                   # size of cat's-paw patches (m)
    CATPAW_MIN=0.22,                     # ripple strength inside glassy slicks (fraction)
    SHALLOW_CALM_DEPTH=0.35,              # waves/ripples fade out toward 0 depth over this (m)
    # --- shoreline foam
    FOAM_DEPTH=0.07,                      # swash/foam band: water depth below this (m)
    FOAM_BAY=0.35, FOAM_OCEAN=1.0,       # foam amount bay / ocean side
    FOAM_LACE=0.10,                      # faint lacy foam a few metres offshore on the beach
    FOAM_PATCHES=0.45,                   # sparse drifting foam patches just off the ocean beach
    FOAM_COLOR=0.80,                     # foam albedo (white, rough diffuse)
    # --- boat wakes (attributes wfoam / waer baked by build_terrain.WAKES)
    AER_COLOR=(0.30, 0.68, 0.62),        # aerated prop-wash water (lighter turquoise)
    AER_MIX=0.38,                        # how much of the aerated diffuse replaces the glass
    WAKE_ROUGH=0.12,                     # extra roughness in churned water
    # --- terrain (scene-linear albedo, sunlit)
    SAND_A=(0.66, 0.61, 0.51), SAND_B=(0.56, 0.52, 0.44),          # wet / underwater sand (sets the water colour)
    DRY_SAND_A=(0.585, 0.545, 0.47), DRY_SAND_B=(0.54, 0.505, 0.435),  # dry beach sand, albedo ~0.50-0.56
    WET_DARK=0.60, UNDERWATER_DARK=0.92, WET_TOP=0.16,
    SEAGRASS_DARK=(0.042, 0.044, 0.019), SEAGRASS_LIGHT=(0.088, 0.084, 0.042), SEAGRASS_MID=(0.055, 0.068, 0.028),
    SEAGRASS_COVER=0.88,                 # opacity of seagrass over sand where dense
    SILT=(0.25, 0.24, 0.20), MUD=(0.10, 0.085, 0.062),
    GRAVEL_A=(0.50, 0.475, 0.415), GRAVEL_B=(0.41, 0.39, 0.34),     # limerock pad / shoulders ~0.40-0.48
    TYRE_TRACKS=0.20, PUDDLE_STAINS=0.30,                           # darkening amounts on the limerock
    SOIL=(0.235, 0.195, 0.14), SOIL_B=(0.20, 0.165, 0.115),          # inland soil ~0.16-0.22
    GRASS_DRY=(0.27, 0.24, 0.13), GRASS_GREEN=(0.12, 0.14, 0.05),
    RUBBLE=(0.36, 0.345, 0.30), CANOPY=(0.032, 0.048, 0.022), CANOPY_B=(0.055, 0.070, 0.035),
    WRACK=(0.08, 0.055, 0.03),
    # ground-cover mats over the soil (land_cover 'groundcover' / 'green')
    GC_GREEN=(0.072, 0.100, 0.038), GC_OLIVE=(0.125, 0.130, 0.065), GC_GREY=(0.115, 0.125, 0.095),
    GC_STRAW=(0.33, 0.28, 0.165), GC_BUMP=0.035,
    YARD=(0.42, 0.395, 0.335),           # house yards: packed sandy soil / crushed rock, lighter than the scrub
    CAUSTIC_CELL=0.6,                    # caustic cell size (m)
    CAUSTIC_CELL_VAR=0.72,               # second caustic layer cell scale, blended in patches
    CAUSTIC_STRENGTH=1.2,                # albedo modulation amplitude of caustics
    CAUSTIC_DEPTH=(0.03, 0.3, 1.5, 4.0), # fade in 0.03..0.3 m, full to 1.5 m, gone by 4 m
    RIPPLE_BUMP=0.010, SEABED_RIPPLE_BUMP=0.02,
    PATH=(0.48, 0.45, 0.385), FILL=(0.40, 0.38, 0.33), LITTER=(0.17, 0.13, 0.07),
    SLOPE_NEAR=0.05,                     # extra fine ripple octave within ~25 m of the camera
    SLOPE_FADE=(30.0, 120.0), ROUGH_FAR=0.025,   # small slope octaves -> roughness with distance
)


CAUSTIC_FADE = (18.0, 55.0)  # caustics fade out with camera distance (m) - avoids moire from the air
VOLUME_MODE = "principled"   # or "separate" (Absorption + Scatter nodes)

# ============================================================================ node builder
class NB:
    def __init__(self, tree):
        self.t = tree
        self.N = tree.nodes
        self.L = tree.links

    def node(self, typ, **kw):
        n = self.N.new(typ)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def put(self, sock, v):
        if v is None:
            return
        if isinstance(v, bpy.types.NodeSocket):
            self.L.new(v, sock)
            return
        if sock.type == "RGBA":
            if isinstance(v, (int, float)):
                v = (v, v, v, 1.0)
            elif len(v) == 3:
                v = (*v, 1.0)
        elif sock.type == "VECTOR" and isinstance(v, (int, float)):
            v = (v, v, v)
        sock.default_value = v

    def math(self, op, a, b=None, c=None, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.put(n.inputs[0], a)
        if b is not None:
            self.put(n.inputs[1], b)
        if c is not None:
            self.put(n.inputs[2], c)
        return n.outputs[0]

    def add(self, a, b): return self.math("ADD", a, b)
    def sub(self, a, b): return self.math("SUBTRACT", a, b)
    def mul(self, a, b): return self.math("MULTIPLY", a, b)
    def madd(self, a, b, c): return self.math("MULTIPLY_ADD", a, b, c)
    def clamp01(self, a): return self.math("ADD", a, 0.0, clamp=True)
    def one_minus(self, a): return self.math("SUBTRACT", 1.0, a, clamp=True)

    def vmath(self, op, a, b=None, c=None, scale=None):
        n = self.node("ShaderNodeVectorMath", operation=op)
        self.put(n.inputs[0], a)
        if b is not None:
            self.put(n.inputs[1], b)
        if c is not None:
            self.put(n.inputs[2], c)
        if scale is not None:
            self.put(n.inputs["Scale"], scale)
        return n.outputs["Value"] if op in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else n.outputs["Vector"]

    def mixf(self, f, a, b):
        n = self.node("ShaderNodeMix", data_type="FLOAT", clamp_factor=True)
        self.put(n.inputs[0], f); self.put(n.inputs[2], a); self.put(n.inputs[3], b)
        return n.outputs[0]

    def mixc(self, f, a, b, blend="MIX"):
        n = self.node("ShaderNodeMix", data_type="RGBA", blend_type=blend, clamp_factor=True)
        self.put(n.inputs[0], f); self.put(n.inputs[6], a); self.put(n.inputs[7], b)
        return n.outputs[2]

    def mixv(self, f, a, b):
        n = self.node("ShaderNodeMix", data_type="VECTOR", clamp_factor=True)
        self.put(n.inputs[0], f); self.put(n.inputs[4], a); self.put(n.inputs[5], b)
        return n.outputs[1]

    def sstep(self, a, b, x):
        n = self.node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP", clamp=True)
        self.put(n.inputs[0], x); self.put(n.inputs[1], a); self.put(n.inputs[2], b)
        n.inputs[3].default_value = 0.0; n.inputs[4].default_value = 1.0
        return n.outputs[0]

    def remap(self, x, a, b, c, d, clamp=True):
        n = self.node("ShaderNodeMapRange", interpolation_type="LINEAR", clamp=clamp)
        self.put(n.inputs[0], x)
        for i, v in zip((1, 2, 3, 4), (a, b, c, d)):
            self.put(n.inputs[i], v)
        return n.outputs[0]

    def noise(self, vec, scale, detail=2.0, rough=0.5, dims="3D", distortion=0.0, lac=2.0):
        n = self.node("ShaderNodeTexNoise", noise_dimensions=dims)
        self.put(n.inputs["Vector"], vec)
        self.put(n.inputs["Scale"], scale)
        self.put(n.inputs["Detail"], detail)
        self.put(n.inputs["Roughness"], rough)
        self.put(n.inputs["Lacunarity"], lac)
        self.put(n.inputs["Distortion"], distortion)
        return n.outputs["Factor"], n.outputs["Color"]

    def voronoi(self, vec, scale, feature="F1", dims="3D", rand=1.0, smooth=None):
        n = self.node("ShaderNodeTexVoronoi", feature=feature, voronoi_dimensions=dims)
        self.put(n.inputs["Vector"], vec)
        self.put(n.inputs["Scale"], scale)
        self.put(n.inputs["Randomness"], rand)
        if smooth is not None:
            self.put(n.inputs["Smoothness"], smooth)
        return n

    def sep(self, v):
        n = self.node("ShaderNodeSeparateXYZ")
        self.put(n.inputs[0], v)
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def comb(self, x, y, z):
        n = self.node("ShaderNodeCombineXYZ")
        self.put(n.inputs[0], x); self.put(n.inputs[1], y); self.put(n.inputs[2], z)
        return n.outputs[0]

    def seprgb(self, c):
        n = self.node("ShaderNodeSeparateColor")
        self.put(n.inputs[0], c)
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def rotz(self, v, deg, invert=False):
        n = self.node("ShaderNodeVectorRotate", rotation_type="Z_AXIS", invert=invert)
        self.put(n.inputs["Vector"], v)
        n.inputs["Angle"].default_value = math.radians(deg)
        return n.outputs[0]

    def attr(self, name):
        n = self.node("ShaderNodeAttribute", attribute_type="GEOMETRY", attribute_name=name)
        return n

    def layout(self):
        # cheap automatic layout: columns by dependency depth (for humans opening the file)
        depth = {}
        def d(n, seen=()):
            if n in depth:
                return depth[n]
            if n in seen:
                return 0
            ins = [l.from_node for l in self.L if l.to_node == n]
            depth[n] = 0 if not ins else 1 + max(d(m, seen + (n,)) for m in ins)
            return depth[n]
        rows = {}
        for n in self.N:
            k = d(n)
            rows.setdefault(k, []).append(n)
        mx = max(rows) if rows else 0
        for k, ns in rows.items():
            for i, n in enumerate(ns):
                n.location = ((k - mx) * 220.0, -i * 180.0)


def _fresh_material(name):
    m = bpy.data.materials.get(name)
    if m is not None:
        bpy.data.materials.remove(m)
    m = bpy.data.materials.new(name)
    for n in list(m.node_tree.nodes):
        m.node_tree.nodes.remove(n)
    return m


# ============================================================================ water volume
def water_volume_group(look=LOOK):
    name = "NG_WaterVolume"
    g = bpy.data.node_groups.get(name)
    if g is not None:
        bpy.data.node_groups.remove(g)
    g = bpy.data.node_groups.new(name, "ShaderNodeTree")
    g.interface.new_socket("Volume", in_out="OUTPUT", socket_type="NodeSocketShader")
    b = NB(g)
    out = b.node("NodeGroupOutput")
    sa = [c * look["ABSORPTION_SCALE"] for c in look["ABSORPTION"]]
    ss = list(look["SCATTER"])
    if VOLUME_MODE == "principled":
        # one closure: sigma_s = D*Color, sigma_a = D*(1-Color)*(1-AbsorptionColor)  (Cycles definition)
        D = 1.0
        pv = b.node("ShaderNodeVolumePrincipled")
        col = [c / D for c in ss]
        absc = [1.0 - a / (D * (1.0 - c)) for a, c in zip(sa, col)]
        pv.inputs["Color"].default_value = (*col, 1.0)
        pv.inputs["Absorption Color"].default_value = (*absc, 1.0)
        pv.inputs["Density"].default_value = D
        pv.inputs["Anisotropy"].default_value = look["SCATTER_ANISO"]
        pv.label = "sigma_s = D*Color, sigma_a = D*(1-Color)*(1-AbsColor)"
        b.L.new(pv.outputs[0], out.inputs[0])
    else:
        D = max(1.0, max(sa) * 1.05)
        ab = b.node("ShaderNodeVolumeAbsorption")
        ab.inputs["Color"].default_value = (1 - sa[0] / D, 1 - sa[1] / D, 1 - sa[2] / D, 1.0)
        ab.inputs["Density"].default_value = D
        Ds = max(ss)
        sc = b.node("ShaderNodeVolumeScatter", phase="HENYEY_GREENSTEIN")
        sc.inputs["Color"].default_value = (ss[0] / Ds, ss[1] / Ds, ss[2] / Ds, 1.0)
        sc.inputs["Density"].default_value = Ds
        sc.inputs["Anisotropy"].default_value = look["SCATTER_ANISO"]
        add = b.node("ShaderNodeAddShader")
        b.L.new(ab.outputs[0], add.inputs[0])
        b.L.new(sc.outputs[0], add.inputs[1])
        b.L.new(add.outputs[0], out.inputs[0])
    b.layout()
    return g


def _volume_out(b, out, group):
    gn = b.node("ShaderNodeGroup")
    gn.node_tree = group
    b.L.new(gn.outputs[0], out.inputs["Volume"])


# ============================================================================ water surface
def water_material(slope_img, look=LOOK):
    vg = bpy.data.node_groups.get("NG_WaterVolume") or water_volume_group(look)
    m = _fresh_material("M_Water")
    b = NB(m.node_tree)
    out = b.node("ShaderNodeOutputMaterial")
    geo = b.node("ShaderNodeNewGeometry")
    P = geo.outputs["Position"]
    depth = b.attr("wdepth").outputs["Fac"]
    ocean = b.attr("wocean").outputs["Fac"]
    beach = b.attr("wbeach").outputs["Fac"]
    wfoam = b.attr("wfoam").outputs["Fac"]      # boat wake foam potential (0..1)
    waer = b.attr("waer").outputs["Fac"]        # boat wake aeration (prop wash)

    # ---- slope maps (spectral ripple tile) at three scales / rotations
    def slope_sample(size, rot, off):
        uv = b.rotz(P, rot)
        uv = b.vmath("MULTIPLY_ADD", uv, (1.0 / size, 1.0 / size, 0.0), off)
        tex = b.node("ShaderNodeTexImage", interpolation="Linear", extension="REPEAT")
        tex.image = slope_img
        b.put(tex.inputs[0], uv)
        sx, sy, _ = b.seprgb(tex.outputs["Color"])
        s = b.comb(sx, sy, 0.0)
        return b.rotz(s, rot, invert=True)

    T, R = look["WAVE_TILE_M"], look["WAVE_TILE_ROT"]
    s1 = slope_sample(T[0], R[0], (0.0, 0.0, 0.0))
    s2 = slope_sample(T[1], R[1], (0.37, 0.71, 0.0))
    s3 = slope_sample(T[2], R[2], (0.13, 0.52, 0.0))

    # ---- cat's paws: large soft patches of ripple vs glassy slick, streaked along the wind
    pw = b.vmath("MULTIPLY", b.rotz(P, 15.0), (1.0 / look["CATPAW_SCALE"], 2.6 / look["CATPAW_SCALE"], 0.0))
    cp, _ = b.noise(pw, 1.0, detail=4.0, rough=0.55, distortion=0.4)
    cp2, _ = b.noise(P, 1.0 / 260.0, detail=2.0)
    cpm = b.sstep(0.36, 0.66, b.madd(cp2, 0.5, b.mul(cp, 0.75)))
    catpaw = b.remap(cpm, 0.0, 1.0, look["CATPAW_MIN"], 1.0)
    region = b.mixf(ocean, look["SLOPE_BAY"], look["SLOPE_OCEAN"])
    calm = b.sstep(0.0, look["SHALLOW_CALM_DEPTH"], depth)
    calm = b.remap(calm, 0.0, 1.0, 0.4, 1.0)
    amp = b.mul(b.mul(b.mul(region, catpaw), calm), b.one_minus(b.mul(waer, 0.6)))
    small = b.vmath("ADD", b.vmath("SCALE", s1, scale=0.8), b.vmath("SCALE", s2, scale=0.45))
    s4 = slope_sample(0.85, 113.0, (0.21, 0.64, 0.0))
    camd = b.node("ShaderNodeCameraData")
    nearw = b.one_minus(b.sstep(6.0, 28.0, camd.outputs["View Distance"]))   # fades out before it can moire
    sn = b.vmath("SCALE", s4, scale=b.mul(nearw, look["SLOPE_NEAR"] / max(look["SLOPE_BAY"], 1e-3)))
    small = b.vmath("ADD", small, sn)
    # far away the small slope octaves are sub-pixel: they would tile/moire through refraction,
    # so trade them for microfacet roughness
    dfar = b.sstep(look["SLOPE_FADE"][0], look["SLOPE_FADE"][1], camd.outputs["View Distance"])
    small = b.vmath("SCALE", small, scale=b.one_minus(b.mul(dfar, 0.7)))
    sl = b.vmath("SCALE", small, scale=amp)
    sw = b.vmath("SCALE", s3, scale=b.mul(b.mul(ocean, look["SLOPE_SWELL"]), calm))
    sl = b.vmath("ADD", sl, sw)
    nrm = b.vmath("NORMALIZE", b.vmath("SUBTRACT", geo.outputs["Normal"], sl))

    rough = b.mixf(b.mul(cpm, b.mixf(ocean, 0.6, 1.0)), look["ROUGH_GLASSY"], look["ROUGH_RIPPLED"])
    rough = b.add(rough, b.mul(dfar, look["ROUGH_FAR"]))
    rough = b.add(rough, b.mul(waer, look["WAKE_ROUGH"]))

    # ---- swash / foam line driven by the per-vertex depth
    fb = b.one_minus(b.sstep(0.0, look["FOAM_DEPTH"], depth))
    fn1, _ = b.noise(b.vmath("MULTIPLY", P, (1.0, 1.0, 0.0)), 1.3, detail=6.0, rough=0.62, distortion=0.3)
    vo = b.voronoi(b.vmath("MULTIPLY", P, (1.0, 1.0, 0.0)), 2.6, feature="DISTANCE_TO_EDGE")
    lace = b.one_minus(b.sstep(0.0, 0.09, vo.outputs["Distance"]))
    fn = b.add(b.mul(fn1, 0.8), b.mul(lace, 0.35))
    gate, _ = b.noise(P, 0.09, detail=3.0, rough=0.6)
    foam_line = b.mul(fb, b.sstep(0.52, 0.78, b.add(fn, b.mul(fb, 0.22))))
    foam_line = b.mul(foam_line, b.sstep(0.32, 0.52, gate))
    energy = b.mixf(b.clamp01(b.add(ocean, b.mul(beach, 0.8))), look["FOAM_BAY"], look["FOAM_OCEAN"])
    foam = b.mul(foam_line, energy)
    # faint lace offshore of the ocean beach (0.1 .. 1.2 m deep)
    lb = b.mul(b.sstep(0.06, 0.2, depth), b.one_minus(b.sstep(0.6, 1.4, depth)))
    lacy = b.mul(b.mul(lb, b.mul(lace, b.sstep(0.55, 0.7, fn1))), b.mul(beach, look["FOAM_LACE"]))
    foam = b.clamp01(b.add(foam, lacy))
    # a few drifting foam patches just offshore of the ocean beach (0.15 .. 1.5 m deep)
    pb = b.mul(b.sstep(0.12, 0.3, depth), b.one_minus(b.sstep(1.0, 1.8, depth)))
    pn, _ = b.noise(b.vmath("MULTIPLY", P, (1.0, 1.0, 0.0)), 0.16, detail=3.0, rough=0.6)
    patch = b.mul(b.sstep(0.70, 0.76, pn), b.add(b.mul(lace, 0.8), b.mul(b.sstep(0.6, 0.75, fn1), 0.5)))
    foam = b.clamp01(b.add(foam, b.mul(b.mul(patch, pb), b.mul(beach, look["FOAM_PATCHES"]))))
    # boat wake foam: solid near the stern, breaking into lace toward the tail
    lw_v = b.voronoi(b.vmath("MULTIPLY", P, (1.0, 1.0, 0.0)), 1.1, feature="DISTANCE_TO_EDGE")
    wl = b.one_minus(b.sstep(0.0, 0.14, lw_v.outputs["Distance"]))
    wn, _ = b.noise(b.vmath("MULTIPLY", P, (1.0, 1.0, 0.0)), 2.2, detail=5.0, rough=0.6, distortion=0.4)
    wpat = b.add(b.mul(wn, 0.75), b.mul(wl, 0.45))
    wthr = b.mul(b.one_minus(wfoam), 1.1)
    wfm = b.mul(b.sstep(wthr, b.add(wthr, 0.14), wpat), b.sstep(0.03, 0.12, wfoam))
    foam = b.math("MAXIMUM", foam, wfm)

    glass = b.node("ShaderNodeBsdfGlass", distribution="GGX")
    glass.inputs["Color"].default_value = (1, 1, 1, 1)
    glass.inputs["IOR"].default_value = look["WATER_IOR"]
    b.put(glass.inputs["Roughness"], rough)
    b.put(glass.inputs["Normal"], nrm)
    fbsdf = b.node("ShaderNodeBsdfDiffuse")
    fc = look["FOAM_COLOR"]
    fbsdf.inputs["Color"].default_value = (fc, fc * 1.01, fc * 1.01, 1)
    fbsdf.inputs["Roughness"].default_value = 0.6
    # aerated prop wash: bubbles under the surface scatter -> lighter turquoise, partly diffuse
    abs_ = b.node("ShaderNodeBsdfDiffuse")
    abs_.inputs["Color"].default_value = (*look["AER_COLOR"], 1)
    aer = b.node("ShaderNodeMixShader")
    b.put(aer.inputs[0], b.mul(waer, look["AER_MIX"]))
    b.L.new(glass.outputs[0], aer.inputs[1])
    b.L.new(abs_.outputs[0], aer.inputs[2])
    surf = b.node("ShaderNodeMixShader")
    b.put(surf.inputs[0], foam)
    b.L.new(aer.outputs[0], surf.inputs[1])
    b.L.new(fbsdf.outputs[0], surf.inputs[2])
    # shadow rays pass straight through the interface -> direct sun on the seabed
    lp = b.node("ShaderNodeLightPath")
    tr = b.node("ShaderNodeBsdfTransparent")
    tr.inputs["Color"].default_value = (1, 1, 1, 1)
    sh = b.node("ShaderNodeMixShader")
    b.put(sh.inputs[0], b.mul(lp.outputs["Is Shadow Ray"], b.one_minus(b.mul(foam, 0.7))))
    b.L.new(surf.outputs[0], sh.inputs[1])
    b.L.new(tr.outputs[0], sh.inputs[2])
    b.L.new(sh.outputs[0], out.inputs["Surface"])
    _volume_out(b, out, vg)
    b.layout()
    m.diffuse_color = (0.1, 0.45, 0.5, 1.0)
    return m


def water_floor_material(look=LOOK):
    """Walls / floor of the closed water volume: dark, same volume, so absorption is right
    where the modelled seabed ends."""
    vg = bpy.data.node_groups.get("NG_WaterVolume") or water_volume_group(look)
    m = _fresh_material("M_Water_Floor")
    b = NB(m.node_tree)
    out = b.node("ShaderNodeOutputMaterial")
    d = b.node("ShaderNodeBsdfDiffuse")
    d.inputs["Color"].default_value = (0.01, 0.012, 0.012, 1)
    b.L.new(d.outputs[0], out.inputs["Surface"])
    _volume_out(b, out, vg)
    b.layout()
    return m


# ============================================================================ terrain
def terrain_material(look=LOOK, lib_images=None):
    m = _fresh_material("M_Terrain")
    b = NB(m.node_tree)
    out = b.node("ShaderNodeOutputMaterial")
    geo = b.node("ShaderNodeNewGeometry")
    P = geo.outputs["Position"]
    _, _, z = b.sep(P)
    _, _, nz = b.sep(geo.outputs["Normal"])
    ca = b.attr("cov_a")
    cb = b.attr("cov_b")
    gravel, soil, mud = b.seprgb(ca.outputs["Color"])
    seag = ca.outputs["Alpha"]
    silt, scar, beach = b.seprgb(cb.outputs["Color"])
    path, shore, fill = b.seprgb(b.attr("cov_c").outputs["Color"])
    canopy = cb.outputs["Alpha"]
    gcov, ggreen, gyard = b.seprgb(b.attr("cov_d").outputs["Color"])
    depth = b.math("MAXIMUM", b.mul(z, -1.0), 0.0)

    # ---- shared noises
    n_macro, _ = b.noise(P, 0.045, detail=4.0, rough=0.55)
    n_mid, _ = b.noise(P, 0.55, detail=4.0, rough=0.55)
    n_small, _ = b.noise(P, 4.0, detail=3.0, rough=0.6)
    n_grain, _ = b.noise(P, 160.0, detail=1.0)

    # ---- sand
    sand = b.mixc(b.sstep(0.3, 0.7, b.madd(n_mid, 0.7, b.mul(n_macro, 0.3))), look["SAND_A"], look["SAND_B"])
    # dry sand above the wet band is darker / warmer than the seabed sand (keeps sunlit beach < 0.58)
    sand_dry = b.mixc(b.sstep(0.3, 0.7, b.madd(n_mid, 0.7, b.mul(n_macro, 0.3))), look["DRY_SAND_A"], look["DRY_SAND_B"])
    sand = b.mixc(b.sstep(0.03, 0.25, z), sand, sand_dry)
    gf = b.remap(n_grain, 0.25, 0.75, 0.92, 1.05)
    sand = b.mixc(1.0, sand, b.comb(gf, gf, gf), "MULTIPLY")
    # ripples (beach + shallow seabed), crests roughly parallel to the shore
    rp = b.rotz(P, 72.0)
    wv = b.node("ShaderNodeTexWave", wave_type="BANDS", bands_direction="X", wave_profile="SIN")
    b.put(wv.inputs["Vector"], rp)
    wv.inputs["Scale"].default_value = 3.3
    wv.inputs["Distortion"].default_value = 7.0
    wv.inputs["Detail"].default_value = 2.5
    wv.inputs["Detail Scale"].default_value = 0.8
    ripple = wv.outputs["Factor"]
    ripple_w = b.mul(b.one_minus(b.sstep(0.9, 1.4, z)), b.one_minus(b.sstep(1.5, 3.0, depth)))
    ripple_w = b.mul(ripple_w, b.one_minus(b.add(seag, b.add(gravel, b.add(soil, b.add(mud, b.add(silt, fill)))))))
    # footprints on the beach: elongated voronoi dents in patches
    fp_v = b.voronoi(b.vmath("MULTIPLY", b.rotz(P, 20.0), (2.4, 1.2, 0.0)), 1.0, feature="F1", rand=0.9)
    fp = b.one_minus(b.sstep(0.16, 0.26, fp_v.outputs["Distance"]))
    fp_mask = b.mul(b.sstep(0.55, 0.62, n_small), b.mul(beach, b.mul(b.sstep(0.06, 0.15, z), b.one_minus(b.sstep(0.9, 1.2, z)))))
    fp = b.mul(fp, fp_mask)

    # ---- seagrass
    t1, _ = b.noise(P, 0.7, detail=4.0, rough=0.6)
    t2, _ = b.noise(P, 0.16, detail=3.0)
    sg_col = b.mixc(b.sstep(0.35, 0.65, t1), look["SEAGRASS_DARK"], look["SEAGRASS_MID"])
    sg_col = b.mixc(b.mul(b.sstep(0.5, 0.75, t2), 0.8), sg_col, look["SEAGRASS_LIGHT"])
    sgn1, _ = b.noise(P, 1.1, detail=4.0, rough=0.6)
    sgn2, _ = b.noise(P, 9.0, detail=2.0)
    sg_d = b.add(seag, b.add(b.mul(b.sub(sgn1, 0.5), 0.40), b.mul(b.sub(sgn2, 0.5), 0.08)))
    sgm, _ = b.noise(P, 0.12, detail=3.0, rough=0.5)
    sg = b.mul(b.sstep(0.28, 0.72, sg_d), b.mul(b.remap(sgm, 0.3, 0.7, 0.85, 1.0), look["SEAGRASS_COVER"]))
    sg = b.mul(sg, b.one_minus(scar))

    # ---- silt, mud
    silt_col = b.mixc(b.sstep(0.3, 0.7, n_mid), look["SILT"], b.mixc(0.5, look["SILT"], look["SAND_B"]))
    silt_f = b.mul(silt, b.remap(n_small, 0.3, 0.7, 0.75, 1.0))
    mud_col = b.mixc(b.sstep(0.3, 0.7, n_small), look["MUD"], (0.15, 0.13, 0.095))
    mud_f = b.sstep(0.25, 0.65, b.add(mud, b.mul(b.sub(n_mid, 0.5), 0.6)))

    # ---- gravel (crushed limestone)
    gv = b.voronoi(P, 38.0, feature="F1", rand=1.0)
    stone = b.one_minus(b.sstep(0.05, 0.42, gv.outputs["Distance"]))
    g_col = b.mixc(b.sstep(0.2, 0.8, b.seprgb(gv.outputs["Color"])[0]), look["GRAVEL_B"], look["GRAVEL_A"])
    g_col = b.mixc(b.mul(b.one_minus(stone), 0.6), g_col, (0.40, 0.39, 0.35))
    g_f = b.sstep(0.3, 0.6, b.add(gravel, b.mul(b.sub(n_small, 0.5), 0.4)))
    # tyre tracks: thin curving parallel bands (period ~1.75 m) in patches
    tw = b.node("ShaderNodeTexWave", wave_type="BANDS", bands_direction="X", wave_profile="SIN")
    b.put(tw.inputs["Vector"], b.rotz(P, 8.0))
    tw.inputs["Scale"].default_value = 0.18
    tw.inputs["Distortion"].default_value = 3.5
    tw.inputs["Detail"].default_value = 1.0
    tw.inputs["Detail Scale"].default_value = 0.35
    tr_n, _ = b.noise(P, 0.07, detail=2.0)
    tracks = b.mul(b.sstep(0.80, 0.93, tw.outputs["Factor"]), b.sstep(0.45, 0.6, tr_n))
    # puddle stains: dried silty blotches with a darker rim
    ps_n, _ = b.noise(P, 0.11, detail=3.0, rough=0.55)
    stain = b.sstep(0.60, 0.65, ps_n)
    rim = b.mul(stain, b.one_minus(b.sstep(0.65, 0.70, ps_n)))
    g_dark = b.add(b.mul(tracks, look["TYRE_TRACKS"]), b.add(b.mul(stain, look["PUDDLE_STAINS"] * 0.6), b.mul(rim, look["PUDDLE_STAINS"] * 0.4)))
    g_m = b.one_minus(g_dark)
    g_col = b.mixc(1.0, g_col, b.comb(g_m, b.mul(g_m, 0.99), b.mul(g_m, 0.97)), "MULTIPLY")

    # ---- soil with sparse dry grass and coral-rock rubble
    gr_n, _ = b.noise(P, 1.6, detail=5.0, rough=0.65)
    grass = b.sstep(0.52, 0.66, b.add(gr_n, b.mul(b.sub(n_mid, 0.5), 0.5)))
    grass_col = b.mixc(b.sstep(0.4, 0.65, n_macro), look["GRASS_DRY"], look["GRASS_GREEN"])
    rv = b.voronoi(P, 3.2, feature="F1", rand=1.0)
    rub_n, _ = b.noise(P, 0.9, detail=2.0)
    rubble = b.mul(b.one_minus(b.sstep(0.12, 0.3, rv.outputs["Distance"])), b.sstep(0.55, 0.7, rub_n))
    soil_base = b.mixc(b.sstep(0.35, 0.65, n_small), look["SOIL"], look["SOIL_B"])
    soil_col = b.mixc(b.mul(grass, 0.6), soil_base, grass_col)
    soil_col = b.mixc(rubble, soil_col, look["RUBBLE"])
    lv = b.voronoi(P, 9.0, feature="F1", rand=1.0)
    litter = b.mul(b.one_minus(b.sstep(0.18, 0.32, lv.outputs["Distance"])), b.sstep(0.45, 0.6, n_mid))
    soil_col = b.mixc(b.mul(litter, 0.7), soil_col, look["LITTER"])
    s_f = b.sstep(0.12, 0.8, b.add(soil, b.mul(b.sub(n_small, 0.5), 0.4)))

    # ---- compose albedo
    # broad tone variation of the seabed sand (bars, shell hash, algae film) - reads from the air
    tone = b.remap(n_macro, 0.3, 0.7, 0.86, 1.08)
    sand = b.mixc(b.sstep(0.0, 0.3, depth), sand, b.mixc(1.0, sand, b.comb(tone, tone, tone), "MULTIPLY"))
    col = b.mixc(silt_f, sand, silt_col)
    col = b.mixc(sg, col, sg_col)
    col = b.mixc(mud_f, col, mud_col)
    col = b.mixc(s_f, col, soil_col)
    gt = b.remap(n_mid, 0.3, 0.7, 0.86, 1.06)
    g_col = b.mixc(1.0, g_col, b.comb(gt, gt, gt), "MULTIPLY")
    col = b.mixc(g_f, col, g_col)
    # path: compacted sand / limerock, no grass
    p_f = b.sstep(0.2, 0.8, b.add(path, b.mul(b.sub(n_small, 0.5), 0.3)))
    col = b.mixc(p_f, col, b.mixc(b.sstep(0.3, 0.7, n_small), look["PATH"], look["GRAVEL_B"]))
    # fill: limerock / riprap-coloured embankment and spill slopes
    fv = b.voronoi(P, 2.6, feature="F1", rand=1.0)
    f_rock = b.one_minus(b.sstep(0.15, 0.4, fv.outputs["Distance"]))
    fill_col = b.mixc(f_rock, look["FILL"], b.mixc(b.sstep(0.3, 0.7, b.seprgb(fv.outputs["Color"])[1]), look["RUBBLE"], look["GRAVEL_B"]))
    f_f = b.sstep(0.2, 0.7, fill)
    col = b.mixc(f_f, col, fill_col)
    # ground-cover mats (weeds / grass / creepers): olive .. green .. grey-green, straw where dry
    gn1, _ = b.noise(P, 0.65, detail=5.0, rough=0.6)
    gn2, _ = b.noise(P, 3.0, detail=3.0, rough=0.6)
    gn3, _ = b.noise(P, 0.25, detail=3.0)
    yard_c = b.mixc(b.sstep(0.35, 0.65, n_small), look["YARD"], look["PATH"])
    col = b.mixc(b.mul(b.sstep(0.2, 0.8, gyard), 0.85), col, yard_c)
    gc_f = b.sstep(0.32, 0.56, b.add(gcov, b.add(b.mul(b.sub(gn1, 0.5), 0.55), b.mul(b.sub(gn2, 0.5), 0.18))))
    gcc = b.mixc(b.sstep(0.0, 0.45, ggreen), look["GC_STRAW"], look["GC_OLIVE"])
    gcc = b.mixc(b.sstep(0.45, 1.0, ggreen), gcc, look["GC_GREEN"])
    gcc = b.mixc(b.mul(b.sstep(0.55, 0.75, gn3), 0.6), gcc, look["GC_GREY"])
    gcc = b.mixc(b.mul(b.sstep(0.64, 0.74, gn1), 0.45), gcc, look["SOIL_B"])          # dead / bare spots
    gj = b.remap(gn2, 0.3, 0.7, 0.82, 1.15)
    gcc = b.mixc(1.0, gcc, b.comb(gj, gj, gj), "MULTIPLY")
    col = b.mixc(gc_f, col, gcc)
    # wrack line (sargassum) at the high-water mark on the beach
    wr_n, _ = b.noise(P, 0.8, detail=4.0)
    wz = b.add(z, b.mul(b.sub(n_mid, 0.5), 0.12))
    wrack = b.mul(b.mul(b.sstep(0.30, 0.36, wz), b.one_minus(b.sstep(0.42, 0.50, wz))), b.sstep(0.5, 0.62, wr_n))
    wrack = b.mul(wrack, b.mul(b.math("MAXIMUM", beach, shore), b.one_minus(g_f)))
    # shell hash: scattered bright / dark fragments on beach and shallow sand
    sh = b.voronoi(P, 28.0, feature="F1", rand=1.0)
    shell = b.mul(b.one_minus(b.sstep(0.08, 0.16, sh.outputs["Distance"])), b.sstep(0.62, 0.7, b.seprgb(sh.outputs["Color"])[0]))
    shell = b.mul(shell, b.mul(b.one_minus(b.add(g_f, b.add(s_f, b.add(sg, gc_f)))), b.one_minus(b.sstep(1.5, 2.5, depth))))
    col = b.mixc(b.mul(shell, 0.6), col, b.mixc(b.sstep(0.4, 0.6, b.seprgb(sh.outputs["Color"])[2]), (0.86, 0.83, 0.76), (0.30, 0.27, 0.22)))
    col = b.mixc(wrack, col, look["WRACK"])
    # wet band and underwater
    wet = b.one_minus(b.sstep(look["WET_TOP"] * 0.45, look["WET_TOP"], b.add(z, b.mul(b.sub(n_mid, 0.5), 0.10))))
    under = b.sstep(-0.01, -0.12, z)
    dark = b.mixf(wet, 1.0, look["WET_DARK"])
    dark = b.mixf(under, dark, look["UNDERWATER_DARK"])
    dark = b.mixf(b.mul(fp, wet), dark, b.mul(dark, 0.85))
    col = b.mixc(1.0, col, b.comb(dark, dark, dark), "MULTIPLY")

    # ---- fake caustics (a game-style caustic network modulating the seabed)
    Pxy = b.vmath("MULTIPLY", P, (1.0, 1.0, 0.0))
    csc = 1.0 / look["CAUSTIC_CELL"]
    cw1 = b.noise(Pxy, csc * 0.45, detail=2.0)[1]
    cw2 = b.noise(Pxy, csc * 1.7, detail=1.0)[1]
    cpos = b.vmath("ADD", Pxy, b.vmath("SCALE", b.vmath("SUBTRACT", cw1, (0.5, 0.5, 0.5)), scale=0.9 * look["CAUSTIC_CELL"]))
    cpos = b.vmath("ADD", cpos, b.vmath("SCALE", b.vmath("SUBTRACT", cw2, (0.5, 0.5, 0.5)), scale=0.25 * look["CAUSTIC_CELL"]))
    wvd, _ = b.noise(b.vmath("MULTIPLY", b.rotz(Pxy, 20.0), (0.35, 1.2, 0.0)), 1.0, detail=2.0)
    cpos = b.vmath("ADD", cpos, b.comb(b.mul(b.sub(wvd, 0.5), 0.5 * look["CAUSTIC_CELL"]), 0.0, 0.0))
    v1 = b.voronoi(cpos, csc, feature="DISTANCE_TO_EDGE", dims="2D")
    v2 = b.voronoi(b.vmath("ADD", b.rotz(cpos, 37.0), (3.1, 7.7, 0.0)), csc * 0.52, feature="DISTANCE_TO_EDGE", dims="2D")
    wn, _ = b.noise(Pxy, csc * 0.3, detail=2.0)
    lw = b.remap(wn, 0.3, 0.7, 0.05, 0.16)               # line width varies
    c1 = b.math("POWER", b.one_minus(b.math("DIVIDE", v1.outputs["Distance"], lw, clamp=True)), 3.0)
    c2 = b.math("POWER", b.one_minus(b.math("DIVIDE", v2.outputs["Distance"], b.mul(lw, 1.3), clamp=True)), 3.0)
    # a third, larger-celled network blended in patches so the cell size is not regular
    v1b = b.voronoi(b.vmath("ADD", b.rotz(cpos, 71.0), (11.3, 4.1, 0.0)), csc * look["CAUSTIC_CELL_VAR"], feature="DISTANCE_TO_EDGE", dims="2D")
    c1b = b.math("POWER", b.one_minus(b.math("DIVIDE", v1b.outputs["Distance"], b.mul(lw, 1.15), clamp=True)), 3.0)
    cbl, _ = b.noise(Pxy, 0.11, detail=2.0)
    c1 = b.mixf(b.sstep(0.38, 0.62, cbl), c1, c1b)
    cn, _ = b.noise(Pxy, 0.18, detail=3.0)
    caus = b.mul(b.math("MAXIMUM", c1, b.mul(c2, 0.75)), b.remap(cn, 0.3, 0.7, 0.35, 1.5))
    cam = b.node("ShaderNodeCameraData")
    cfar = b.one_minus(b.sstep(CAUSTIC_FADE[0], CAUSTIC_FADE[1], cam.outputs["View Distance"]))   # no sub-pixel caustic grain far away
    cd = look["CAUSTIC_DEPTH"]
    cwt = b.mul(b.sstep(cd[0], cd[1], depth), b.one_minus(b.sstep(cd[2], cd[3], depth)))
    cwt = b.mul(b.mul(cwt, look["CAUSTIC_STRENGTH"]), cfar)
    cmul = b.madd(cwt, b.sub(caus, 0.18), 1.0)
    col = b.mixc(1.0, col, b.comb(cmul, cmul, cmul), "MULTIPLY")
    # far-key canopy
    can_f = b.sstep(0.08, 0.45, canopy)
    cvor = b.voronoi(P, 0.16, feature="F1", rand=1.0)                              # ~6 m crowns
    can_col = b.mixc(b.sstep(0.25, 0.75, b.seprgb(cvor.outputs["Color"])[0]), look["CANOPY"], look["CANOPY_B"])
    can_col = b.mixc(b.mul(b.sstep(0.3, 0.7, n_mid), 0.5), can_col, (0.026, 0.040, 0.020))
    col = b.mixc(can_f, col, can_col)
    col = b.mixc(1.0, col, (0.92, 0.92, 0.92), "DARKEN")   # keep albedo physical

    # ---- roughness
    rough = b.mixf(wet, 0.92, 0.15)
    rough = b.mixf(under, rough, 0.55)
    rough = b.mixf(g_f, rough, 0.82)
    rough = b.mixf(mud_f, rough, b.mixf(wet, 0.8, 0.3))
    rough = b.mixf(gc_f, rough, 0.9)
    rough = b.mixf(b.mul(tracks, g_f), rough, 0.72)
    rough = b.mixf(can_f, rough, 0.95)

    # ---- relief (bump, metres)
    h = b.mul(b.mul(ripple, ripple_w), look["RIPPLE_BUMP"])
    h = b.add(h, b.mul(n_grain, 0.0012))
    # seabed wave ripples (~0.8 m) in sandy flats, bump only, faded with camera distance
    wv2 = b.node("ShaderNodeTexWave", wave_type="BANDS", bands_direction="X", wave_profile="SIN")
    b.put(wv2.inputs["Vector"], b.rotz(P, 18.0))
    wv2.inputs["Scale"].default_value = 0.39
    wv2.inputs["Distortion"].default_value = 3.0
    wv2.inputs["Detail"].default_value = 1.5
    camr = b.node("ShaderNodeCameraData")
    rw2 = b.mul(b.mul(b.sstep(0.15, 0.4, depth), b.one_minus(b.sstep(2.5, 4.0, depth))),
                b.one_minus(b.sstep(20.0, 70.0, camr.outputs["View Distance"])))
    rw2 = b.mul(rw2, b.one_minus(b.add(sg, b.add(silt_f, mud_f))))
    h = b.add(h, b.mul(b.mul(wv2.outputs["Factor"], rw2), look["SEABED_RIPPLE_BUMP"]))
    h = b.add(h, b.mul(fp, -0.018))
    h = b.add(h, b.mul(b.mul(stone, g_f), 0.016))
    h = b.add(h, b.mul(b.mul(rubble, s_f), 0.05))
    h = b.add(h, b.mul(b.mul(grass, s_f), 0.012))
    h = b.add(h, b.mul(b.mul(sg, sgn2), 0.02))
    h = b.add(h, b.mul(wrack, 0.012))
    h = b.add(h, b.mul(b.mul(f_rock, f_f), 0.08))
    h = b.add(h, b.mul(shell, 0.003))
    h = b.add(h, b.mul(n_small, 0.02))
    # mats: clumpy relief + tufts so they do not read as paint at eye level
    tv = b.voronoi(P, 6.0, feature="F1", rand=1.0)
    tuft = b.one_minus(b.sstep(0.0, 0.45, tv.outputs["Distance"]))
    h = b.add(h, b.mul(gc_f, b.add(b.mul(gn2, look["GC_BUMP"]), b.add(b.mul(tuft, 0.018), b.mul(gn1, 0.03)))))
    h = b.add(h, b.mul(b.mul(tracks, g_f), -0.012))
    h = b.add(h, b.mul(b.mul(can_f, b.one_minus(b.sstep(0.0, 0.9, cvor.outputs["Distance"]))), 1.2))   # crowns
    bump = b.node("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 1.0
    bump.inputs["Distance"].default_value = 1.0
    b.put(bump.inputs["Height"], h)

    bsdf = b.node("ShaderNodeBsdfPrincipled")
    b.put(bsdf.inputs["Base Color"], col)
    b.put(bsdf.inputs["Roughness"], rough)
    b.put(bsdf.inputs["Specular IOR Level"], b.mixf(b.add(can_f, b.mul(gc_f, 0.5)), 0.5, 0.15))
    b.put(bsdf.inputs["Normal"], bump.outputs["Normal"])
    b.L.new(bsdf.outputs[0], out.inputs["Surface"])
    b.layout()
    m.diffuse_color = (0.25, 0.24, 0.17, 1.0)
    return m
