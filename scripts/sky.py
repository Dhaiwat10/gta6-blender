"""Atmosphere package for Little Heron Key: time-of-day sky, volumetric cumulus, humid haze, sun.

Importable, no side effects on import:

    import sys; sys.path.insert(0, str(SCRIPTS)); import sky
    sky.apply_sky('golden', mode='baked')      # time in TIMES, mode in MODES

Modes
  'baked'       world = baked 360 deg equirect dome textures/sky_<time>.exr (sky + clouds + cirrus,
                no sun disc, no haze); fastest; clouds do not cast shadows.
  'volumetric'  world = Sky Texture (+ cirrus layer) and the real cloud volumes (AST_Clouds,
                appended from assets/sky.blend): cloud shadows, light shafts, slowest.
  'procedural'  world = Sky Texture (+ cirrus layer) only, no clouds; for dusk = 'twilight'.
  'twilight'    analytic dusk sky (amber band -> magenta -> deep blue, earth shadow + Belt of
                Venus opposite the sun, ridged cirrus streaks / mare's tails), dithered.
  'hdri'        world = Poly Haven pure-sky photo (textures/hdri_info.json), its sun painted out (hdri_prep.py) and
                replaced by Sun_Key at the photo's own sun position (day elev 48, not 58);
                golden composites the procedural cirrus over the photo (cirrus=None -> per time).
In every mode: Sun_Key (0.53 deg) + Sun_CloudRim (dusk only, light-linked to the clouds) in
LGT_Sky, the haze volume AST_Haze/Haze_Volume with the preset density, film exposure, AgX + look.
Calling again with another preset or mode switches cleanly (everything is created-or-updated by name).

Equirect convention (Blender Environment Texture, used by the bakes): u = 0.25 + bearing/360
(mod 1), i.e. image centre = east (+X), left quarter = north (+Y), bearing grows to the right;
v = 0.5 + elevation/180 (top row = zenith). The bakes are rendered in exactly that frame, so the
dome needs no rotation: its sun glow lines up with Sun_Key.
"""
import math
from pathlib import Path

import bpy
from mathutils import Vector

import common

SKY_BLEND = common.ASSETS / "sky.blend"
CLOUD_DIR = common.TEXTURES / "clouds"
MODES = ("baked", "volumetric", "procedural", "hdri", "twilight")   # twilight = procedural (dusk look)

# --------------------------------------------------------------------------- preset table
# Radiometric units follow the MULTIPLE_SCATTERING Sky Texture at strength 1 (W/m^2-ish):
# sun_energy / sun_color reproduce the sky model's own sun disc (common.PRESETS, measured).
# haze_density: extinction 1/m of the humid boundary layer (0..HAZE_TOP m).
# cloud_ms: RGB skylight fill inside clouds (emission x precomputed sky-visibility grid): cool shadow sides.
# cloud_density: extinction per unit VDB density (1/m); cloud_ms_scale: extinction factor per
#   multiple-scattering octave (lower = brighter, flatter interiors).
# cirrus: opacity of the cirrus veil, gain on the horizon-sky colour that lights it.
# rim_*: dusk only - warm sun below the horizon lighting only the clouds from below (light linking).
# glow_gain: twilight band at the sun bearing (orange at the horizon -> magenta ~10 deg up), relative
#   to the horizon-sky luminance of the same azimuth; glow_width: azimuth falloff exponent.
_P = common.PRESETS
TIMES = {
    "day": dict(
        bearing=_P["day"]["bearing"], elev=_P["day"]["elev"],
        sun_energy=_P["day"]["sun_energy"], sun_color=_P["day"]["sun_color"],
        exposure=-4.6, look="AgX - Medium High Contrast",
        sky_air=1.0, sky_aerosol=0.9, sky_ozone=1.0,
        haze_density=0.5e-4, haze_albedo=(0.88, 0.94, 1.0), haze_g=0.72,
        cloud_ms=(0.08, 0.10, 0.14), cloud_density=0.18, cloud_albedo=(0.99, 0.99, 0.99), cloud_ms_scale=0.7,
        cirrus_opacity=0.35, cirrus_gain=1.4,
        rim_energy=0.0, rim_color=(1.0, 0.5, 0.3), rim_elev=0.0, glow_gain=0.0, glow_width=4.0,
        sea_tint=(0.50, 0.60, 0.66),
    ),
    "golden": dict(
        bearing=_P["golden"]["bearing"], elev=_P["golden"]["elev"],
        sun_energy=_P["golden"]["sun_energy"], sun_color=_P["golden"]["sun_color"],
        exposure=-4.0, look="AgX - Medium High Contrast",
        sky_air=1.0, sky_aerosol=1.6, sky_ozone=1.0,
        haze_density=0.85e-4, haze_albedo=(1.0, 0.97, 0.92), haze_g=0.68,
        cloud_ms=(0.30, 0.40, 0.70), cloud_density=0.25, cloud_albedo=(1.0, 1.0, 1.0), cloud_ms_scale=0.9,
        cirrus_opacity=0.40, cirrus_gain=1.6,
        rim_energy=0.0, rim_color=(1.0, 0.5, 0.3), rim_elev=0.0, glow_gain=0.0, glow_width=4.0,
        sea_tint=(0.50, 0.55, 0.60),
    ),
    "dusk": dict(
        bearing=_P["dusk"]["bearing"], elev=_P["dusk"]["elev"],
        sun_energy=0.0, sun_color=_P["dusk"]["sun_color"],
        exposure=2.4, look="AgX - Medium High Contrast",
        sky_air=1.0, sky_aerosol=1.3, sky_ozone=1.0,
        haze_density=0.3e-4, haze_albedo=(0.86, 0.90, 1.0), haze_g=0.75,
        cloud_ms=(0.0, 0.0, 0.0), cloud_density=0.08, cloud_albedo=(0.86, 0.86, 0.9),
        cirrus_opacity=0.40, cirrus_gain=2.2,
        rim_energy=1.0, rim_color=(1.0, 0.40, 0.22), rim_elev=-1.5, glow_gain=0.9, glow_width=2.0, cloud_keep=0.35,
        sea_tint=(0.45, 0.52, 0.62),
    ),
}

# Poly Haven pure-sky HDRIs (rotation + photo sun position: textures/hdri_info.json).
# scripts/hdri_prep.py writes textures/hdri_<time>_clean.exr: the photographed sun (partly clipped:
# it gives only 3.1:1 day / 1.4:1 golden on a horizontal card) is painted out within 2.5 deg, and
# the golden moon (elev 9, bearing 107) too, so Sun_Key alone carries direct light (no double sun).
# Calibration (build_sky.py --calibrate, horizontal 0.8 card, HDRI units x strength):
#   day    E_sky 1.54, Sun_Key 9.3 -> lit/shadow 5.4:1, sunlit card 2.04 ~ sunlit cloud tops 2.23,
#          blue sky at 45 deg 3.0 stops below the card (photo property; 2.6 stops at 4:1)
#   golden E_sky 2.32, Sun_Key 50 at 6.1 deg -> 2.5:1 (sunlit card 1.48)
# day exposure puts the sunlit 0.8 card at 0.87 display through AgX (Medium High Contrast); golden
# is 1.1 EV under that (+0.10 would blow out the sky toward the sun; sun-facing walls still ~0.96).
HDRI = {
    "day":    dict(sun_energy=9.3, sun_color=(1.0, 0.93, 0.82), sun_angle=0.55, exposure=-0.35,
                   haze_density=0.25e-4, haze_albedo=(0.86, 0.93, 1.0), haze_g=0.75),
    "golden": dict(sun_energy=50.0, sun_color=(1.0, 0.59, 0.20), sun_angle=1.5, exposure=-1.0,
                   haze_density=0.15e-4, haze_albedo=(1.0, 0.93, 0.84), haze_g=0.30,   # low g/density: backlit land stays dark
                   cirrus=True, cirrus_opacity=0.75),
    "dusk":   dict(sun_energy=0.0, sun_color=(1.0, 0.5, 0.3), sun_angle=1.5, exposure=1.0,
                   haze_density=0.2e-4, haze_albedo=(0.86, 0.90, 1.0), haze_g=0.70),
}
HDRI_INFO = common.TEXTURES / "hdri_info.json"



def hdri_info(time):
    import json
    h = dict(json.load(open(HDRI_INFO))[time])
    h.update(HDRI[time])
    h["path"] = common.ROOT / h["file"]
    h["clean_path"] = common.TEXTURES / f"hdri_{time}_clean.exr"
    return h


def exposure(time, mode="baked"):
    """Film exposure apply_sky() sets for (time, mode) - also recorded as scene['sky_exposure']."""
    if mode == "hdri":
        return HDRI[time]["exposure"]
    if mode in ("twilight", "procedural") and time in PAINTED:
        return PAINTED_SET[time]["exposure"]
    return TIMES[time]["exposure"]


HAZE_TOP = 700.0          # m, top of the humid boundary layer (cloud bases sit at ~1000 m)
HAZE_HALF = 30000.0       # m, half-width of the haze box (scene horizon ~40 km)
HAZE_BOTTOM = -30.0       # m, below the seabed so no face is coplanar with the water
CIRRUS_WIND_BEARING = 250.0
SUN_ANGLE_DEG = 0.53
MIE_DIAMETER_UM = 18.0    # cloud droplet diameter for the Mie phase function
CLOUD_MS_SCALE = 0.55     # extinction multiplier per scattering order after the first (octaves)
CLOUD_MS_OCTAVES = 2      # cap on the octave exponent
CLOUD_MS_START = 2        # first ray depth that gets the octave treatment
CLOUD_MS_G = 0.45         # HG anisotropy used for the multiple-scattering orders

COLL_ROOT = "AST_Sky"
COLL_LGT = "LGT_Sky"
COLL_CLOUDS = "AST_Clouds"
COLL_HAZE = "AST_Haze"
WORLD_NAME = "World_Sky"


# --------------------------------------------------------------------------- small helpers
def _node(nt, type_, name, loc=(0, 0), label=None):
    n = nt.nodes.get(name)
    if n is None or n.bl_idname != type_:
        if n is not None:
            nt.nodes.remove(n)
        n = nt.nodes.new(type_)
        n.name = name
    n.label = label or name
    n.location = loc
    return n


def _math(nt, name, op, a=None, b=None, loc=(0, 0)):
    n = _node(nt, "ShaderNodeMath", name, loc)
    n.operation = op
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            nt.links.new(v, n.inputs[i])
    return n


def _vmath(nt, name, op, a=None, b=None, loc=(0, 0)):
    n = _node(nt, "ShaderNodeVectorMath", name, loc)
    n.operation = op
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (tuple, list)):
            n.inputs[i].default_value = v
        else:
            nt.links.new(v, n.inputs[i])
    return n


def _value(nt, name, v, loc=(0, 0)):
    n = _node(nt, "ShaderNodeValue", name, loc)
    n.outputs[0].default_value = v
    return n


def _rgb(nt, name, c, loc=(0, 0)):
    n = _node(nt, "ShaderNodeRGB", name, loc)
    n.outputs[0].default_value = (*c[:3], 1.0)
    return n


def _set_enum(obj, prop, value):
    try:
        setattr(obj, prop, value)
        return True
    except TypeError as e:
        print(f"[sky] cannot set {prop}={value!r}: {e}")
        return False


def sun_vector(time):
    p = TIMES[time]
    return common.sun_dir(p["bearing"], p["elev"])


def _collection(name, parent=None):
    return common.new_collection(name, parent)


# --------------------------------------------------------------------------- materials
def cloud_material():
    """M_Cloud. Physically: Mie-phase scattering (water droplets, MIE_DIAMETER_UM) on the
    'density' grid, albedo 1. Cheap multiple-scattering approximation (Wrenninge-style octaves
    inside a path tracer): every ray launched after the first scattering event (Light Path
    'Ray Depth' >= 1, incl. its shadow rays) sees the extinction scaled by CLOUD_MS_SCALE^depth
    and a softer HG phase (CLOUD_MS_G), so light diffuses through the cloud in a few bounces
    instead of hundreds, while camera rays and first-order shadow rays keep full density (crisp
    edges, hard self-shadowing, dark bases). Plus a small ambient fill (emission weighted by the
    precomputed 'ambient' sky-visibility grid, colour CLOUD_MS) for the deepest cavities."""
    mat = bpy.data.materials.get("M_Cloud") or bpy.data.materials.new("M_Cloud")
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = _node(nt, "ShaderNodeOutputMaterial", "Out", (1100, 0))
    a_den = _node(nt, "ShaderNodeAttribute", "Attr_density", (-800, 100))
    a_den.attribute_name = "density"
    a_den.attribute_type = "GEOMETRY"
    a_amb = _node(nt, "ShaderNodeAttribute", "Attr_ambient", (-800, -300))
    a_amb.attribute_name = "ambient"
    a_amb.attribute_type = "GEOMETRY"
    dens = _value(nt, "CLOUD_DENSITY", 0.045, (-800, 300))
    lp = _node(nt, "ShaderNodeLightPath", "LightPath", (-1000, 600))
    oscale = _value(nt, "CLOUD_MS_SCALE", CLOUD_MS_SCALE, (-800, 500))
    start = _value(nt, "CLOUD_MS_START", float(CLOUD_MS_START), (-1000, 800))
    dsub = _math(nt, "oct_sub", "SUBTRACT", lp.outputs["Ray Depth"], start.outputs[0], (-850, 750))
    dpos = _math(nt, "oct_pos", "MAXIMUM", dsub.outputs[0], -1.0, (-850, 700))
    dadd = _math(nt, "oct_add", "ADD", dpos.outputs[0], 1.0, (-850, 650))
    dmin = _math(nt, "oct_depth", "MINIMUM", dadd.outputs[0], float(CLOUD_MS_OCTAVES), (-800, 650))
    opow = _math(nt, "oct_pow", "POWER", oscale.outputs[0], dmin.outputs[0], (-600, 550))
    sig0 = _math(nt, "sigma0", "MULTIPLY", a_den.outputs["Fac"], dens.outputs[0], (-550, 200))
    sig = _math(nt, "sigma", "MULTIPLY", sig0.outputs[0], opow.outputs[0], (-350, 300))
    sca = _node(nt, "ShaderNodeVolumeScatter", "Scatter_Mie", (100, 300))
    if not _set_enum(sca, "phase", "MIE"):
        sca.inputs["Anisotropy"].default_value = 0.8
    sca.inputs["Diameter"].default_value = MIE_DIAMETER_UM
    alb = _rgb(nt, "CLOUD_ALBEDO", (1, 1, 1), (-150, 650))
    nt.links.new(alb.outputs[0], sca.inputs["Color"])
    nt.links.new(sig.outputs[0], sca.inputs["Density"])
    sca2 = _node(nt, "ShaderNodeVolumeScatter", "Scatter_MS", (100, 100))
    _set_enum(sca2, "phase", "HENYEY_GREENSTEIN")
    g2 = _value(nt, "CLOUD_MS_G", CLOUD_MS_G, (-150, 0))
    nt.links.new(g2.outputs[0], sca2.inputs["Anisotropy"])
    nt.links.new(alb.outputs[0], sca2.inputs["Color"])
    nt.links.new(sig.outputs[0], sca2.inputs["Density"])
    is_ms = _math(nt, "is_ms", "GREATER_THAN", dmin.outputs[0], 0.5, (-150, 500))
    mixp = _node(nt, "ShaderNodeMixShader", "Phase_Mix", (400, 250))
    nt.links.new(is_ms.outputs[0], mixp.inputs[0])
    nt.links.new(sca.outputs[0], mixp.inputs[1])
    nt.links.new(sca2.outputs[0], mixp.inputs[2])
    ms = _rgb(nt, "CLOUD_MS", (0, 0, 0), (-350, -500))
    e_str = _math(nt, "fill_weight", "MULTIPLY", sig0.outputs[0], a_amb.outputs["Fac"], (-150, -250))
    emi = _node(nt, "ShaderNodeEmission", "Fill_Emission", (100, -250))
    nt.links.new(ms.outputs[0], emi.inputs["Color"])
    nt.links.new(e_str.outputs[0], emi.inputs["Strength"])
    add = _node(nt, "ShaderNodeAddShader", "Add", (700, 0))
    nt.links.new(mixp.outputs[0], add.inputs[0])
    nt.links.new(emi.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs["Volume"])
    _set_enum(mat.cycles, "volume_interpolation", "LINEAR")
    return mat


def haze_material():
    mat = bpy.data.materials.get("M_Haze") or bpy.data.materials.new("M_Haze")
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = _node(nt, "ShaderNodeOutputMaterial", "Out", (500, 0))
    dens = _value(nt, "HAZE_DENSITY", 1.3e-4, (-300, 0))
    alb = _rgb(nt, "HAZE_ALBEDO", (1, 1, 1), (-300, 200))
    g = _value(nt, "HAZE_G", 0.6, (-300, -150))
    sca = _node(nt, "ShaderNodeVolumeScatter", "Scatter", (100, 0))
    _set_enum(sca, "phase", "HENYEY_GREENSTEIN")
    nt.links.new(dens.outputs[0], sca.inputs["Density"])
    nt.links.new(alb.outputs[0], sca.inputs["Color"])
    nt.links.new(g.outputs[0], sca.inputs["Anisotropy"])
    nt.links.new(sca.outputs[0], out.inputs["Volume"])
    _set_enum(mat.cycles, "volume_sampling", "MULTIPLE_IMPORTANCE")
    return mat


# --------------------------------------------------------------------------- world
def build_world(time, mode="procedural", sun_disc=True, sun=None, sky_scale=1.0, cirrus=False):
    """World_Sky node tree. mode 'baked' -> Environment Texture of the baked dome; otherwise
    MULTIPLE_SCATTERING Sky Texture + cirrus veil + below-horizon sea fill.
    mode 'hdri' -> Poly Haven sky, rotated per hdri_info.json, photo sun removed so Sun_Key replaces it.
    sun_disc: add the sun disc for camera rays only (Sun_Key does the lighting).
    sun: dict(bearing, elev, energy, color) of the key light, default = TIMES[time]."""
    p = TIMES[time]
    sun = sun or dict(bearing=p["bearing"], elev=p["elev"], energy=p["sun_energy"], color=p["sun_color"])
    scene = bpy.context.scene
    world = bpy.data.worlds.get(WORLD_NAME) or bpy.data.worlds.new(WORLD_NAME)
    scene.world = world
    nt = world.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = _node(nt, "ShaderNodeOutputWorld", "Out", (2300, 0))
    bg = _node(nt, "ShaderNodeBackground", "Background", (2100, 0))
    nt.links.new(bg.outputs[0], out.inputs["Surface"])
    tc = _node(nt, "ShaderNodeTexCoord", "TexCoord", (-1600, 0))
    d = tc.outputs["Generated"]       # world: Generated = ray direction
    sep = _node(nt, "ShaderNodeSeparateXYZ", "Dir_XYZ", (-1400, 0))
    nt.links.new(d, sep.inputs[0])

    if mode == "hdri":
        h = hdri_info(time)
        mp = _node(nt, "ShaderNodeMapping", "HDRI_Rotation", (-1200, 300))
        mp.vector_type = "POINT"
        mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(h["mapping_z_rotation_deg"]))
        nt.links.new(d, mp.inputs["Vector"])
        env = _node(nt, "ShaderNodeTexEnvironment", "SKY_HDRI", (-900, 300))
        clean = h["clean_path"].exists()
        if not clean:
            print(f"[sky] {h['clean_path'].name} missing (run scripts/hdri_prep.py): photo sun not removed")
        env.image = bpy.data.images.load(str(h["clean_path"] if clean else h["path"]), check_existing=True)
        env.interpolation = "Linear"
        nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
        sc = _vmath(nt, "HDRI_Out", "SCALE", env.outputs["Color"], None, (100, 300))
        sc.inputs["Scale"].default_value = h["suggested_strength"]
        if cirrus:
            alpha, _edge = _cirrus_alpha(nt, sep, h.get("cirrus_opacity", 0.8))
            ws = _solar_weight(nt, d, sun["bearing"], 2.0, "hc")
            # lit = photo luminance x gain x tint: warm toward the sun, pale/cool away; never darker
            _, lum = _lum_norm(nt, "hc_base", sc.outputs[0], (300, 700))
            tint = _node(nt, "ShaderNodeMix", "hc_tint", (450, 800))
            tint.data_type = "RGBA"
            nt.links.new(ws, tint.inputs["Factor"])
            tint.inputs[6].default_value = (*h.get("cirrus_cool", (1.05, 1.08, 1.20)), 1)
            tint.inputs[7].default_value = (*h.get("cirrus_warm", (1.75, 1.30, 0.85)), 1)
            lit = _vmath(nt, "hc_lit", "SCALE", tint.outputs[2], None, (600, 750))
            nt.links.new(lum, lit.inputs["Scale"])
            mixc = _node(nt, "ShaderNodeMix", "hc_mix", (750, 500))
            mixc.data_type = "RGBA"
            nt.links.new(alpha, mixc.inputs["Factor"])
            nt.links.new(sc.outputs[0], mixc.inputs[6])
            nt.links.new(lit.outputs[0], mixc.inputs[7])
            base = mixc.outputs[2]
        else:
            base = sc.outputs[0]
    elif mode == "baked":
        env = _node(nt, "ShaderNodeTexEnvironment", "SKY_Dome", (600, 0))
        path = common.TEXTURES / f"sky_{time}.exr"
        img = bpy.data.images.load(str(path), check_existing=True)
        if img.filepath != str(path):
            img.filepath = str(path)
        img.reload()
        try:
            img.colorspace_settings.name = "Linear Rec.709"
        except TypeError:
            pass
        env.image = img
        env.interpolation = "Linear"
        nt.links.new(d, env.inputs["Vector"])
        base = env.outputs["Color"]
    elif mode == "twilight" or (mode == "procedural" and time in PAINTED):
        base = _painted(nt, d, sep, p, PAINTED[time], common.sun_dir(sun["bearing"], sun["elev"]))
    else:
        # sky evaluated with z clamped at the horizon (below-horizon handled by the sea fill)
        zc = _math(nt, "z_clamp", "MAXIMUM", sep.outputs["Z"], 0.0015, (-1200, -100))
        cmb = _node(nt, "ShaderNodeCombineXYZ", "Dir_Clamped", (-1000, 0))
        nt.links.new(sep.outputs["X"], cmb.inputs["X"])
        nt.links.new(sep.outputs["Y"], cmb.inputs["Y"])
        nt.links.new(zc.outputs[0], cmb.inputs["Z"])
        nrm = _vmath(nt, "Dir_Norm", "NORMALIZE", cmb.outputs[0], loc=(-800, 0))
        sky = _node(nt, "ShaderNodeTexSky", "SKY_Tex", (-500, 200))
        _configure_sky_node(sky, p)
        nt.links.new(nrm.outputs[0], sky.inputs["Vector"])
        # horizon-sky colour in the same azimuth (lights the cirrus): elevation ~2.3 deg
        hxy = _vmath(nt, "Hor_XY", "MULTIPLY", d, (1.0, 1.0, 0.0), (-1200, -400))
        hl = _vmath(nt, "Hor_Len", "LENGTH", hxy.outputs[0], loc=(-1000, -500))
        hz = _math(nt, "Hor_Z", "MULTIPLY", hl.outputs["Value"], 0.04, (-850, -500))
        hc = _node(nt, "ShaderNodeCombineXYZ", "Hor_Dir", (-700, -400))
        hsep = _node(nt, "ShaderNodeSeparateXYZ", "Hor_Sep", (-900, -350))
        nt.links.new(hxy.outputs[0], hsep.inputs[0])
        nt.links.new(hsep.outputs["X"], hc.inputs["X"])
        nt.links.new(hsep.outputs["Y"], hc.inputs["Y"])
        nt.links.new(hz.outputs[0], hc.inputs["Z"])
        hn = _vmath(nt, "Hor_Norm", "NORMALIZE", hc.outputs[0], loc=(-550, -400))
        sky_h = _node(nt, "ShaderNodeTexSky", "SKY_Horizon", (-350, -400))
        _configure_sky_node(sky_h, p)
        nt.links.new(hn.outputs[0], sky_h.inputs["Vector"])
        sky_col, hor_col = sky.outputs["Color"], sky_h.outputs["Color"]
        if p.get("glow_gain", 0.0) > 0:
            sky_col, hor_col = _twilight_glow(nt, d, sep, sky_col, hor_col, p)
        base = _cirrus(nt, d, sep, sky_col, hor_col, p)

    # below the horizon: horizon colour x sea tint, darkening with depression
    if mode not in ("baked", "hdri"):
        below = _math(nt, "below", "LESS_THAN", sep.outputs["Z"], 0.0, (900, -300))
        depth = _math(nt, "below_depth", "MULTIPLY", sep.outputs["Z"], -6.0, (700, -450))
        depth_c = _math(nt, "below_depth_c", "MINIMUM", depth.outputs[0], 1.0, (850, -450))
        dark = _node(nt, "ShaderNodeMix", "sea_dark", (1000, -450))
        dark.data_type = "RGBA"
        nt.links.new(depth_c.outputs[0], dark.inputs["Factor"])
        dark.inputs[6].default_value = (*p["sea_tint"], 1)                       # at the horizon (Fresnel)
        dark.inputs[7].default_value = (*(c * 0.06 for c in p["sea_tint"]), 1)  # looking down: ~3 %
        seacol = _vmath(nt, "sea_col", "MULTIPLY", base, dark.outputs[2], (1150, -300))
        mixb = _node(nt, "ShaderNodeMix", "below_mix", (1300, 0))
        mixb.data_type = "RGBA"
        nt.links.new(below.outputs[0], mixb.inputs["Factor"])
        nt.links.new(base, mixb.inputs[6])
        nt.links.new(seacol.outputs[0], mixb.inputs[7])
        base = mixb.outputs[2]

    # sun disc for camera rays only (Sun_Key lamp does all the lighting): limb-darkened disc of
    # SUN_DISC_DEG plus a soft aureole (two exponentials), in radiance units of the lamp energy.
    s = common.sun_dir(sun["bearing"], sun["elev"])
    if sun_disc and sun["energy"] > 0 and sun["elev"] > -0.5:
        R = math.radians(SUN_DISC_DEG) / 2
        omega = 2 * math.pi * (1 - math.cos(R))
        L0 = sun["energy"] / (omega * (1 - SUN_LIMB_U / 3)) / max(sky_scale, 1e-6)
        th = _vmath(nt, "sun_theta", "DISTANCE", d, tuple(s), (700, 300))         # ~angle (rad)
        r = _math(nt, "sun_r", "DIVIDE", th.outputs["Value"], R, (850, 300))
        r2 = _math(nt, "sun_r2", "MULTIPLY", r.outputs[0], r.outputs[0], (950, 300))
        om = _math(nt, "sun_1mr2", "SUBTRACT", 1.0, r2.outputs[0], (1050, 300))
        om.use_clamp = True
        mu = _math(nt, "sun_mu", "SQRT", om.outputs[0], None, (1150, 300))
        limb = _math(nt, "sun_limb", "MULTIPLY_ADD", mu.outputs[0], SUN_LIMB_U, (1250, 300))
        limb.inputs[2].default_value = 1.0 - SUN_LIMB_U                        # 1 - u (1 - mu)
        inside = _math(nt, "sun_inside", "LESS_THAN", r.outputs[0], 1.0, (1250, 450))
        dsk = _math(nt, "sun_discprof", "MULTIPLY", limb.outputs[0], inside.outputs[0], (1350, 350))
        # aureole: A1 exp(-(th-R)/w1) + A2 exp(-(th-R)/w2), outside the disc
        ex = _math(nt, "sun_out", "SUBTRACT", th.outputs["Value"], R, (850, 600))
        ex.use_clamp = True
        aur = None
        for i, (amp, w) in enumerate(SUN_AUREOLE):
            e1 = _math(nt, f"sun_aur{i}_x", "MULTIPLY", ex.outputs[0], -1.0 / math.radians(w), (1000, 600 + 120 * i))
            e2 = _math(nt, f"sun_aur{i}_e", "EXPONENT", e1.outputs[0], None, (1120, 600 + 120 * i))
            e3 = _math(nt, f"sun_aur{i}_a", "MULTIPLY", e2.outputs[0], amp, (1240, 600 + 120 * i))
            aur = e3 if aur is None else _math(nt, f"sun_aur{i}_sum", "ADD", aur.outputs[0], e3.outputs[0], (1340, 650))
        aur_o = _math(nt, "sun_aur_out", "MULTIPLY", aur.outputs[0], 1.0, (1400, 600))
        nt.links.new(inside.outputs[0], aur_o.inputs[1])
        aur_m = _math(nt, "sun_aur_mask", "SUBTRACT", aur.outputs[0], aur_o.outputs[0], (1500, 600))
        prof = _math(nt, "sun_prof", "ADD", dsk.outputs[0], aur_m.outputs[0], (1550, 400))
        lp = _node(nt, "ShaderNodeLightPath", "LightPath", (1400, 800))
        gate = _math(nt, "sun_gate", "MULTIPLY", prof.outputs[0], lp.outputs["Is Camera Ray"], (1650, 400))
        col = _vmath(nt, "sun_rad", "SCALE", tuple(c for c in sun["color"]), None, (1650, 550))
        col.inputs["Scale"].default_value = L0
        disc = _vmath(nt, "sun_disc", "SCALE", col.outputs[0], None, (1750, 450))
        nt.links.new(gate.outputs[0], disc.inputs["Scale"])
        addd = _vmath(nt, "sun_add", "ADD", base, disc.outputs[0], (1850, 200))
        base = addd.outputs[0]
    nt.links.new(base, bg.inputs["Color"])
    bg.inputs["Strength"].default_value = sky_scale
    try:
        world.cycles.sampling_method = "MANUAL"
        world.cycles.sample_map_resolution = 2048
    except Exception:
        pass
    return world


def _configure_sky_node(sky, p):
    _set_enum(sky, "sky_type", "MULTIPLE_SCATTERING")
    sky.sun_disc = False
    sky.sun_elevation = math.radians(p["elev"])
    sky.sun_rotation = math.radians(p["bearing"])   # 5.3: rotation == compass bearing
    sky.altitude = 10.0
    sky.air_density = p["sky_air"]
    sky.aerosol_density = p["sky_aerosol"]
    sky.ozone_density = p["sky_ozone"]


GLOW_RAMP = (    # (sin elevation, linear RGB) hue of the twilight band at the sun bearing
    (0.00, (1.00, 0.40, 0.08)),
    (0.06, (1.00, 0.28, 0.14)),
    (0.14, (0.80, 0.20, 0.42)),
    (0.28, (0.35, 0.12, 0.32)),
    (0.45, (0.0, 0.0, 0.0)),
)
GLOW_BOOST = 1.5     # band luminance relative to the sky model's own luminance there


def _lum_norm(nt, name, col, loc):
    """col / luminance(col) and luminance(col)."""
    bw = _node(nt, "ShaderNodeRGBToBW", name + "_lum", loc)
    nt.links.new(col, bw.inputs[0])
    mx = _math(nt, name + "_lumsafe", "MAXIMUM", bw.outputs[0], 1e-4, (loc[0] + 150, loc[1]))
    dv = _vmath(nt, name + "_norm", "DIVIDE", col, None, (loc[0] + 300, loc[1]))
    cmb = _node(nt, "ShaderNodeCombineXYZ", name + "_lum3", (loc[0] + 300, loc[1] - 150))
    for k in ("X", "Y", "Z"):
        nt.links.new(mx.outputs[0], cmb.inputs[k])
    nt.links.new(cmb.outputs[0], dv.inputs[1])
    return dv.outputs[0], bw.outputs[0]


def _twilight_glow(nt, d, sep, sky_col, hor_col, p):
    """Dusk band at the sun bearing: re-hues the sky toward ramp(elevation) (orange at the horizon,
    magenta ~5-10 deg up) at GLOW_BOOST x the sky's own luminance, weighted by an azimuth falloff,
    so the band never just whitens under AgX. The cirrus light gets the same treatment."""
    s = common.sun_dir(p["bearing"], 0.0)
    hxy = _vmath(nt, "gl_xy", "MULTIPLY", d, (1.0, 1.0, 0.0), (-1200, -800))
    hn = _vmath(nt, "gl_xyn", "NORMALIZE", hxy.outputs[0], loc=(-1050, -800))
    az = _vmath(nt, "gl_az", "DOT_PRODUCT", hn.outputs[0], (s.x, s.y, 0.0), (-900, -800))
    az01 = _math(nt, "gl_az01", "MULTIPLY_ADD", az.outputs["Value"], 0.5, (-750, -800))
    az01.inputs[2].default_value = 0.5
    azp = _math(nt, "gl_azpow", "POWER", az01.outputs[0], p["glow_width"], (-600, -800))
    gain = _value(nt, "GLOW_GAIN", p["glow_gain"], (-600, -650))
    azg = _math(nt, "gl_azg", "MULTIPLY", azp.outputs[0], gain.outputs[0], (-450, -800))
    ramp = _node(nt, "ShaderNodeValToRGB", "gl_ramp", (-750, -1050))
    cr = ramp.color_ramp
    cr.interpolation = "EASE"
    while len(cr.elements) < len(GLOW_RAMP):
        cr.elements.new(0.5)
    for el, (pos, col) in zip(cr.elements, GLOW_RAMP):
        el.position = pos
        el.color = (*col, 1.0)
    zc = _math(nt, "gl_z", "MAXIMUM", sep.outputs["Z"], 0.0, (-900, -1050))
    nt.links.new(zc.outputs[0], ramp.inputs["Fac"])
    hue, rl = _lum_norm(nt, "gl_ramp", ramp.outputs["Color"], (-500, -1100))
    r0 = GLOW_RAMP[0][1]
    l0 = 0.2126 * r0[0] + 0.7152 * r0[1] + 0.0722 * r0[2]
    fz = _math(nt, "gl_fz", "MULTIPLY", rl, 1.0 / l0, (-150, -1000))
    fb = _math(nt, "gl_below", "MULTIPLY_ADD", sep.outputs["Z"], 25.0, (-150, -1150))   # fade out below the horizon
    fb.inputs[2].default_value = 1.0
    fb.use_clamp = True
    f0 = _math(nt, "gl_f0", "MULTIPLY", fz.outputs[0], azg.outputs[0], (0, -900))
    f = _math(nt, "gl_f", "MULTIPLY", f0.outputs[0], fb.outputs[0], (100, -950))
    f.use_clamp = True
    _, sl = _lum_norm(nt, "gl_sky", sky_col, (-150, -650))
    tl = _math(nt, "gl_tl", "MULTIPLY", sl, GLOW_BOOST, (150, -650))
    tgt = _vmath(nt, "gl_tgt", "SCALE", hue, None, (300, -800))
    nt.links.new(tl.outputs[0], tgt.inputs["Scale"])
    mix = _node(nt, "ShaderNodeMix", "gl_mix", (450, -700))
    mix.data_type = "RGBA"
    nt.links.new(f.outputs[0], mix.inputs["Factor"])
    nt.links.new(sky_col, mix.inputs[6])
    nt.links.new(tgt.outputs[0], mix.inputs[7])
    # cirrus light: horizon band hue (ramp at ~2 deg) at this azimuth
    _, hl = _lum_norm(nt, "gl_hor", hor_col, (-150, -1300))
    r1 = GLOW_RAMP[1][1]
    l1 = 0.2126 * r1[0] + 0.7152 * r1[1] + 0.0722 * r1[2]
    htl = _math(nt, "gl_htl", "MULTIPLY", hl, GLOW_BOOST / l1, (150, -1300))
    htg = _vmath(nt, "gl_htgt", "SCALE", r1, None, (300, -1300))
    nt.links.new(htl.outputs[0], htg.inputs["Scale"])
    hf = _math(nt, "gl_hf", "MINIMUM", azg.outputs[0], 1.0, (300, -1150))
    hmix = _node(nt, "ShaderNodeMix", "gl_hmix", (450, -1200))
    hmix.data_type = "RGBA"
    nt.links.new(hf.outputs[0], hmix.inputs["Factor"])
    nt.links.new(hor_col, hmix.inputs[6])
    nt.links.new(htg.outputs[0], hmix.inputs[7])
    return mix.outputs[2], hmix.outputs[2]


SUN_DISC_DEG = 0.62              # camera-visible disc (limb-darkened), lamp keeps its own angle
SUN_LIMB_U = 0.6                 # linear limb-darkening coefficient
SUN_AUREOLE = ((1.5e-5, 1.2), (2.0e-6, 4.0))   # (fraction of disc-centre radiance, e-fold width deg)

# Dusk twilight sky (mode 'twilight' / dusk 'procedural'): radiance ramps against elevation (deg),
# solar side (bearing 295) and anti-solar side, mixed by ((1 + cos dAz) / 2) ** PAINTED['dusk']['mix_pow'].
TWILIGHT_SOLAR = (
    (0.0, (0.42, 0.17, 0.045)), (2.0, (0.36, 0.13, 0.05)), (5.0, (0.25, 0.085, 0.07)),
    (9.0, (0.15, 0.065, 0.09)), (15.0, (0.07, 0.042, 0.10)), (24.0, (0.028, 0.034, 0.11)),
    (35.0, (0.011, 0.028, 0.10)), (60.0, (0.006, 0.017, 0.07)), (90.0, (0.004, 0.012, 0.05)),
)
TWILIGHT_ANTI = (                # earth shadow 0-3 deg, Belt of Venus 4-12 deg, then blue
    (0.0, (0.030, 0.040, 0.075)), (2.5, (0.036, 0.046, 0.082)), (4.5, (0.090, 0.058, 0.078)),
    (8.0, (0.115, 0.066, 0.085)), (12.0, (0.068, 0.052, 0.088)), (18.0, (0.024, 0.038, 0.094)),
    (35.0, (0.011, 0.028, 0.09)), (60.0, (0.006, 0.017, 0.07)), (90.0, (0.004, 0.012, 0.05)),
)
TWILIGHT_CORE = ((0.0, (0.60, 0.24, 0.05)), (3.0, (0.22, 0.08, 0.025)), (8.0, (0.04, 0.015, 0.012)), (16.0, (0.0, 0.0, 0.0)))
# Golden hour, painted (('golden', 'procedural')): sun 285/7. Radiance in the units of Sun_Key.
GOLDEN_SOLAR = (
    (0.0, (1.60, 0.85, 0.42)), (3.0, (1.65, 1.00, 0.55)), (8.0, (1.40, 1.08, 0.72)),
    (14.0, (0.82, 0.78, 0.76)), (20.0, (0.42, 0.51, 0.72)), (30.0, (0.25, 0.40, 0.78)),
    (50.0, (0.22, 0.38, 0.75)), (90.0, (0.18, 0.33, 0.72)),
)
GOLDEN_ANTI = (                  # lavender-pink haze band 2-6 deg, powder blue, mid blue overhead
    (0.0, (0.74, 0.60, 0.70)), (3.0, (0.74, 0.62, 0.74)), (6.0, (0.60, 0.60, 0.82)),
    (12.0, (0.42, 0.56, 0.86)), (30.0, (0.26, 0.42, 0.80)), (60.0, (0.20, 0.36, 0.74)), (90.0, (0.18, 0.33, 0.72)),
)
GOLDEN_AUREOLE = (               # added around the sun against angular distance (deg): wide 15-25 deg glow
    (0.0, (6.0, 4.3, 2.4)), (2.0, (3.4, 2.5, 1.45)), (6.0, (1.55, 1.15, 0.70)), (12.0, (0.45, 0.33, 0.20)),
    (20.0, (0.09, 0.065, 0.04)), (30.0, (0.03, 0.02, 0.012)), (40.0, (0.0, 0.0, 0.0)),
)

# per-time painted sky: ramps + cirrus lighting. cirrus_floor: below floor_elev (fraction of 90 deg)
# the cirrus is at least floor x the sky behind it (never darker than the sky there).
PAINTED = {
    "dusk": dict(solar=TWILIGHT_SOLAR, anti=TWILIGHT_ANTI, core=TWILIGHT_CORE, core_pow=10.0, aureole=None,
                 mix_pow=1.3, gain=1.0, cirrus_solar=(0.30, 0.11, 0.055), cirrus_else=(0.055, 0.042, 0.058),
                 cirrus_zenith=0.10, cirrus_falloff=2.6, cirrus_floor=1.12, floor_elev=4.0,
                 edge_boost=0.8, core_dark=0.25, opacity=0.8),
    "golden": dict(solar=GOLDEN_SOLAR, anti=GOLDEN_ANTI, core=None, aureole=GOLDEN_AUREOLE,
                   mix_pow=1.6, gain=1.0, cirrus_solar=(1.60, 1.20, 0.75), cirrus_else=(0.80, 0.72, 0.72),
                   cirrus_zenith=0.55, cirrus_falloff=1.0, cirrus_floor=1.15, floor_elev=1.0,
                   edge_boost=0.6, core_dark=0.15, opacity=0.55),
}
# Sun_Key / exposure / haze of the painted skies (golden calibrated by build_sky.py --calibrate).
PAINTED_SET = {
    "dusk": dict(exposure=1.2, haze=dict(haze_density=0.12e-4)),
    "golden": dict(exposure=-1.0, sun_energy=32.0,
                   haze=dict(haze_density=0.15e-4, haze_albedo=(1.0, 0.93, 0.84), haze_g=0.30)),
}
# Cirrus: three layers (heading deg, along-scale, across-scale, noise scale, distortion, ridge window,
# weight, seed). Domain-warped and projected on a curved shell (z + CIRRUS_SHELL) so streaks do not
# all converge to one vanishing point; each layer has its own coverage patches.
CIRRUS_LAYERS = (
    (250.0, 0.10, 0.90, 1.6, 0.25, (0.94, 0.992), 1.00, 1.7),
    (218.0, 0.14, 1.20, 1.2, 0.35, (0.95, 0.993), 0.80, 4.1),
    (283.0, 0.16, 0.70, 1.1, 0.55, (0.965, 0.995), 0.75, 7.3),    # hooked mare's tails
)
CIRRUS_SHELL = 0.12
CIRRUS_WARP = 0.5
CIRRUS_COVER = (0.47, 0.61)              # per-layer coverage mask window (total cover ~10-20 %)


def _ramp(nt, name, table, fac, loc, interp="B_SPLINE", scale=1.0):
    n = _node(nt, "ShaderNodeValToRGB", name, loc)
    cr = n.color_ramp
    cr.interpolation = interp
    while len(cr.elements) < len(table):
        cr.elements.new(0.5)
    for el, (deg, col) in zip(list(cr.elements), table):
        el.position = deg / 90.0
        el.color = (*(c * scale for c in col), 1.0)
    nt.links.new(fac, n.inputs["Fac"])
    return n.outputs["Color"]


def _elev_fac(nt, sep, name, loc):
    """elevation / 90 deg, clamped to 0..1 (below the horizon -> 0)."""
    z = _math(nt, name + "_z", "MAXIMUM", sep.outputs["Z"], 0.0, loc)
    z1 = _math(nt, name + "_z1", "MINIMUM", z.outputs[0], 1.0, (loc[0] + 100, loc[1]))
    e = _math(nt, name + "_asin", "ARCSINE", z1.outputs[0], None, (loc[0] + 200, loc[1]))
    f = _math(nt, name + "_fac", "MULTIPLY", e.outputs[0], 2.0 / math.pi, (loc[0] + 300, loc[1]))
    return f.outputs[0]


def _solar_weight(nt, d, bearing, power, name):
    """((1 + cos(azimuth difference to the sun)) / 2) ** power."""
    s = common.sun_dir(bearing, 0.0)
    xy = _vmath(nt, name + "_xy", "MULTIPLY", d, (1.0, 1.0, 0.0), (-1200, -1600))
    xn = _vmath(nt, name + "_xyn", "NORMALIZE", xy.outputs[0], loc=(-1050, -1600))
    az = _vmath(nt, name + "_az", "DOT_PRODUCT", xn.outputs[0], (s.x, s.y, 0.0), (-900, -1600))
    a01 = _math(nt, name + "_az01", "MULTIPLY_ADD", az.outputs["Value"], 0.5, (-750, -1600))
    a01.inputs[2].default_value = 0.5
    w = _math(nt, name + "_w", "POWER", a01.outputs[0], power, (-600, -1600))
    return w.outputs[0]


def _cirrus_alpha(nt, sep, opacity, name="c2"):
    """Cirrus coverage (0..1) and its 'edge' term (peaks where the streaks are thin) from
    CIRRUS_LAYERS: ridged noise, domain-warped, on a curved shell; ~10-20 % of the sky."""
    zs = _math(nt, name + "_zs", "MAXIMUM", sep.outputs["Z"], 0.0, (-1300, 1600))
    z = _math(nt, name + "_z", "ADD", zs.outputs[0], CIRRUS_SHELL, (-1200, 1600))
    px = _math(nt, name + "_px", "DIVIDE", sep.outputs["X"], z.outputs[0], (-1050, 1700))
    py = _math(nt, name + "_py", "DIVIDE", sep.outputs["Y"], z.outputs[0], (-1050, 1500))
    # domain warp: low-frequency vector noise bends the streak direction field
    wv = _node(nt, "ShaderNodeCombineXYZ", name + "_warp_uv", (-950, 1300))
    wx_ = _math(nt, name + "_warp_x", "MULTIPLY", px.outputs[0], 0.18, (-1100, 1350))
    wy_ = _math(nt, name + "_warp_y", "MULTIPLY", py.outputs[0], 0.18, (-1100, 1250))
    nt.links.new(wx_.outputs[0], wv.inputs["X"])
    nt.links.new(wy_.outputs[0], wv.inputs["Y"])
    wv.inputs["Z"].default_value = 2.9
    wn = _node(nt, "ShaderNodeTexNoise", name + "_warp", (-800, 1300))
    wn.inputs["Scale"].default_value = 1.0
    wn.inputs["Detail"].default_value = 1.0
    nt.links.new(wv.outputs[0], wn.inputs["Vector"])
    ws_ = _node(nt, "ShaderNodeSeparateColor", name + "_warp_sep", (-650, 1300))
    nt.links.new(wn.outputs["Color"], ws_.inputs[0])
    qx = _math(nt, name + "_qx", "MULTIPLY_ADD", ws_.outputs[0], CIRRUS_WARP * 2, (-500, 1400))
    qx.inputs[2].default_value = -CIRRUS_WARP
    qy = _math(nt, name + "_qy", "MULTIPLY_ADD", ws_.outputs[1], CIRRUS_WARP * 2, (-500, 1250))
    qy.inputs[2].default_value = -CIRRUS_WARP
    ux = _math(nt, name + "_ux", "ADD", px.outputs[0], qx.outputs[0], (-350, 1450))
    uy = _math(nt, name + "_uy", "ADD", py.outputs[0], qy.outputs[0], (-350, 1300))

    def layer(i, heading, su, sv, scale, dist, ridge, weight, seed, y):
        b = math.radians(heading)
        hx, hy = math.sin(b), math.cos(b)
        t = f"{name}_L{i}"
        a1 = _math(nt, t + "_a1", "MULTIPLY", ux.outputs[0], hx * su, (-200, y + 80))
        a2 = _math(nt, t + "_a", "MULTIPLY_ADD", uy.outputs[0], hy * su, (-80, y + 80))
        nt.links.new(a1.outputs[0], a2.inputs[2])
        c1 = _math(nt, t + "_c1", "MULTIPLY", ux.outputs[0], hy * sv, (-200, y - 40))
        c2 = _math(nt, t + "_c", "MULTIPLY_ADD", uy.outputs[0], -hx * sv, (-80, y - 40))
        nt.links.new(c1.outputs[0], c2.inputs[2])
        cmb = _node(nt, "ShaderNodeCombineXYZ", t + "_uv", (40, y))
        nt.links.new(a2.outputs[0], cmb.inputs["X"])
        nt.links.new(c2.outputs[0], cmb.inputs["Y"])
        cmb.inputs["Z"].default_value = seed
        n = _node(nt, "ShaderNodeTexNoise", t + "_noise", (160, y))
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = 6.0
        n.inputs["Roughness"].default_value = 0.55
        n.inputs["Distortion"].default_value = dist
        nt.links.new(cmb.outputs[0], n.inputs["Vector"])
        tt = _math(nt, t + "_t", "MULTIPLY_ADD", n.outputs["Fac"], 2.0, (280, y))
        tt.inputs[2].default_value = -1.0
        ab = _math(nt, t + "_abs", "ABSOLUTE", tt.outputs[0], None, (380, y))
        rr = _math(nt, t + "_ridge", "SUBTRACT", 1.0, ab.outputs[0], (480, y))
        mr = _node(nt, "ShaderNodeMapRange", t + "_thin", (580, y))
        mr.interpolation_type = "SMOOTHSTEP"
        mr.inputs["From Min"].default_value = ridge[0]
        mr.inputs["From Max"].default_value = ridge[1]
        nt.links.new(rr.outputs[0], mr.inputs["Value"])
        # own coverage patches
        cv = _node(nt, "ShaderNodeCombineXYZ", t + "_cov_uv", (40, y - 160))
        sx = _math(nt, t + "_cov_x", "MULTIPLY", px.outputs[0], 0.25, (-80, y - 140))
        sy = _math(nt, t + "_cov_y", "MULTIPLY", py.outputs[0], 0.25, (-80, y - 220))
        nt.links.new(sx.outputs[0], cv.inputs["X"])
        nt.links.new(sy.outputs[0], cv.inputs["Y"])
        cv.inputs["Z"].default_value = 9.1 + seed
        n3 = _node(nt, "ShaderNodeTexNoise", t + "_cov", (160, y - 160))
        n3.inputs["Scale"].default_value = 0.6
        n3.inputs["Detail"].default_value = 2.0
        nt.links.new(cv.outputs[0], n3.inputs["Vector"])
        m3 = _node(nt, "ShaderNodeMapRange", t + "_cov_ramp", (580, y - 160))
        m3.interpolation_type = "SMOOTHSTEP"
        m3.inputs["From Min"].default_value = CIRRUS_COVER[0]
        m3.inputs["From Max"].default_value = CIRRUS_COVER[1]
        nt.links.new(n3.outputs["Fac"], m3.inputs["Value"])
        m = _math(nt, t + "_m", "MULTIPLY", mr.outputs["Result"], m3.outputs["Result"], (700, y))
        w = _math(nt, t + "_w", "MULTIPLY", m.outputs[0], weight, (800, y))
        return w.outputs[0]

    acc = None
    for i, L in enumerate(CIRRUS_LAYERS):
        v = layer(i, *L, y=2000 + 400 * i)
        acc = v if acc is None else _math(nt, f"{name}_max{i}", "MAXIMUM", acc, v, (950, 2000 + 400 * i)).outputs[0]
    hf = _node(nt, "ShaderNodeMapRange", name + "_hfade", (900, 1250))
    hf.interpolation_type = "SMOOTHSTEP"
    hf.inputs["From Min"].default_value = 0.012
    hf.inputs["From Max"].default_value = 0.10
    nt.links.new(sep.outputs["Z"], hf.inputs["Value"])
    m2 = _math(nt, name + "_m2", "MULTIPLY", acc, hf.outputs["Result"], (1100, 1600))
    op = _value(nt, "CIRRUS_OPACITY", opacity, (1000, 1450))
    al = _math(nt, name + "_alpha", "MULTIPLY", m2.outputs[0], op.outputs[0], (1200, 1600))
    al.use_clamp = True
    # edge term: 4 a (1 - a) of the raw coverage (thin, translucent parts of the streaks)
    om = _math(nt, name + "_1ma", "SUBTRACT", 1.0, m2.outputs[0], (1200, 1450))
    om.use_clamp = True
    e1 = _math(nt, name + "_edge0", "MULTIPLY", m2.outputs[0], om.outputs[0], (1300, 1450))
    edge = _math(nt, name + "_edge", "MULTIPLY", e1.outputs[0], 4.0, (1400, 1450))
    return al.outputs[0], edge.outputs[0]


def _painted(nt, d, sep, p, P, sun_vec=None):
    """Painted sky from the PAINTED tables: solar/anti-solar elevation ramps mixed by azimuth,
    plus an elevation 'core' (dusk) or an angular aureole around the sun (golden); dither;
    shaded cirrus (dense cores a little darker, thin edges brighter toward the sun)."""
    g = P["gain"]
    ef = _elev_fac(nt, sep, "tw_e", (-1200, -2000))
    sol = _ramp(nt, "tw_solar", P["solar"], ef, (-700, -1900), scale=g)
    anti = _ramp(nt, "tw_anti", P["anti"], ef, (-700, -2150), scale=g)
    w = _solar_weight(nt, d, p["bearing"], P["mix_pow"], "tw_w")
    mx = _node(nt, "ShaderNodeMix", "tw_mix", (-400, -2000))
    mx.data_type = "RGBA"
    nt.links.new(w, mx.inputs["Factor"])
    nt.links.new(anti, mx.inputs[6])
    nt.links.new(sol, mx.inputs[7])
    sky = mx.outputs[2]
    if P.get("core"):
        core = _ramp(nt, "tw_core", P["core"], ef, (-700, -2400), scale=g)
        wc = _solar_weight(nt, d, p["bearing"], P["core_pow"], "tw_c")
        cs = _vmath(nt, "tw_core_s", "SCALE", core, None, (-400, -2350))
        nt.links.new(wc, cs.inputs["Scale"])
        sky = _vmath(nt, "tw_sky", "ADD", sky, cs.outputs[0], (-250, -2100)).outputs[0]
    if P.get("aureole") and sun_vec is not None:
        ch = _vmath(nt, "tw_aur_chord", "DISTANCE", d, tuple(sun_vec), (-900, -2700))
        # chord = 2 sin(theta/2); ramp positions are given in deg -> use theta ~ 2 asin(chord/2)
        hc = _math(nt, "tw_aur_half", "MULTIPLY", ch.outputs["Value"], 0.5, (-800, -2700))
        hc.use_clamp = True
        th = _math(nt, "tw_aur_asin", "ARCSINE", hc.outputs[0], None, (-700, -2700))
        thf = _math(nt, "tw_aur_fac", "MULTIPLY", th.outputs[0], 2.0 * 2.0 / math.pi, (-600, -2700))  # theta/90deg
        au = _ramp(nt, "tw_aureole", P["aureole"], thf.outputs[0], (-450, -2700), scale=g)
        sky = _vmath(nt, "tw_sky_aur", "ADD", sky, au, (-250, -2500)).outputs[0]
    # dither: +-0.4 % multiplicative white noise against 8-bit banding of the smooth gradients
    wn = _node(nt, "ShaderNodeTexWhiteNoise", "tw_dither", (-400, -2900))
    wn.noise_dimensions = "3D"
    dsc = _vmath(nt, "tw_dither_v", "SCALE", d, None, (-550, -2900))
    dsc.inputs["Scale"].default_value = 4000.0
    nt.links.new(dsc.outputs[0], wn.inputs["Vector"])
    dk = _math(nt, "tw_dither_k", "MULTIPLY_ADD", wn.outputs["Value"], 0.008, (-250, -2900))
    dk.inputs[2].default_value = 0.996
    skyd = _vmath(nt, "tw_sky_d", "SCALE", sky, None, (-100, -2200))
    nt.links.new(dk.outputs[0], skyd.inputs["Scale"])
    # cirrus lighting
    alpha, edge = _cirrus_alpha(nt, sep, P["opacity"])
    wsc = _solar_weight(nt, d, p["bearing"], 2.0, "tw_cw")
    lc = _node(nt, "ShaderNodeMix", "tw_ci_col", (100, -1800))
    lc.data_type = "RGBA"
    nt.links.new(wsc, lc.inputs["Factor"])
    lc.inputs[6].default_value = (*(c * g for c in P["cirrus_else"]), 1)
    lc.inputs[7].default_value = (*(c * g for c in P["cirrus_solar"]), 1)
    ez = _node(nt, "ShaderNodeMapRange", "tw_ci_elev", (100, -1600))
    ez.inputs["To Min"].default_value = 1.0
    ez.inputs["To Max"].default_value = P["cirrus_zenith"]
    nt.links.new(ef, ez.inputs["Value"])
    ez2 = _math(nt, "tw_ci_elev2", "POWER", ez.outputs["Result"], P["cirrus_falloff"], (250, -1600))
    lit = _vmath(nt, "tw_ci_lit", "SCALE", lc.outputs[2], None, (300, -1750))
    nt.links.new(ez2.outputs[0], lit.inputs["Scale"])
    # shading: x (1 + edge_boost * edge * ws) x (1 - core_dark * alpha^2 * (1 - ws))
    eb = _math(nt, "tw_ci_eb", "MULTIPLY", edge, wsc, (300, -1450))
    eb2 = _math(nt, "tw_ci_eb2", "MULTIPLY_ADD", eb.outputs[0], P["edge_boost"], (400, -1450))
    eb2.inputs[2].default_value = 1.0
    a2 = _math(nt, "tw_ci_a2", "MULTIPLY", alpha, alpha, (300, -1350))
    nw = _math(nt, "tw_ci_nw", "SUBTRACT", 1.0, wsc, (300, -1250))
    cd = _math(nt, "tw_ci_cd", "MULTIPLY", a2.outputs[0], nw.outputs[0], (400, -1300))
    cd2 = _math(nt, "tw_ci_cd2", "MULTIPLY_ADD", cd.outputs[0], -P["core_dark"], (500, -1300))
    cd2.inputs[2].default_value = 1.0
    shf = _math(nt, "tw_ci_shade", "MULTIPLY", eb2.outputs[0], cd2.outputs[0], (600, -1400))
    lit_s = _vmath(nt, "tw_ci_lit_s", "SCALE", lit.outputs[0], None, (450, -1700))
    nt.links.new(shf.outputs[0], lit_s.inputs["Scale"])
    # never darker than the sky behind it below floor_elev
    sk = _vmath(nt, "tw_ci_skyk", "SCALE", skyd.outputs[0], None, (300, -1950))
    sk.inputs["Scale"].default_value = P["cirrus_floor"]
    mxl = _vmath(nt, "tw_ci_max", "MAXIMUM", lit_s.outputs[0], sk.outputs[0], (550, -1850))
    fz = _math(nt, "tw_ci_fz", "MULTIPLY_ADD", ef, -1.0 / P["floor_elev"], (300, -2050))
    fz.inputs[2].default_value = 1.0
    fz.use_clamp = True
    lm = _node(nt, "ShaderNodeMix", "tw_ci_lowmix", (650, -1800))
    lm.data_type = "RGBA"
    nt.links.new(fz.outputs[0], lm.inputs["Factor"])
    nt.links.new(lit_s.outputs[0], lm.inputs[6])
    nt.links.new(mxl.outputs[0], lm.inputs[7])
    mc = _node(nt, "ShaderNodeMix", "tw_ci_mix", (800, -2000))
    mc.data_type = "RGBA"
    nt.links.new(alpha, mc.inputs["Factor"])
    nt.links.new(skyd.outputs[0], mc.inputs[6])
    nt.links.new(lm.outputs[2], mc.inputs[7])
    return mc.outputs[2]


def _cirrus(nt, d, sep, sky_col, hor_col, p):
    """Thin high cirrus veil: streaky noise on a plane at altitude, lit by the horizon sky
    of the same azimuth (white at noon, gold at golden hour, pink/orange at dusk)."""
    z = _math(nt, "ci_z", "MAXIMUM", sep.outputs["Z"], 0.03, (-1200, 600))
    px = _math(nt, "ci_px", "DIVIDE", sep.outputs["X"], z.outputs[0], (-1000, 700))
    py = _math(nt, "ci_py", "DIVIDE", sep.outputs["Y"], z.outputs[0], (-1000, 550))
    b = math.radians(CIRRUS_WIND_BEARING)
    wx, wy = math.sin(b), math.cos(b)
    # along-wind / cross-wind coordinates (streaks elongated along the wind)
    a1 = _math(nt, "ci_a1", "MULTIPLY", px.outputs[0], wx, (-850, 750))
    a2 = _math(nt, "ci_a2", "MULTIPLY_ADD", py.outputs[0], wy, (-700, 750))
    nt.links.new(a1.outputs[0], a2.inputs[2])
    c1 = _math(nt, "ci_c1", "MULTIPLY", px.outputs[0], wy, (-850, 550))
    c2 = _math(nt, "ci_c2", "MULTIPLY_ADD", py.outputs[0], -wx, (-700, 550))
    nt.links.new(c1.outputs[0], c2.inputs[2])
    u = _math(nt, "ci_u", "MULTIPLY", a2.outputs[0], 0.18, (-550, 750))
    v = _math(nt, "ci_v", "MULTIPLY", c2.outputs[0], 1.0, (-550, 550))
    uv = _node(nt, "ShaderNodeCombineXYZ", "ci_uv", (-400, 650))
    nt.links.new(u.outputs[0], uv.inputs["X"])
    nt.links.new(v.outputs[0], uv.inputs["Y"])
    uv.inputs["Z"].default_value = 3.7
    n1 = _node(nt, "ShaderNodeTexNoise", "ci_streak", (-200, 750))
    n1.inputs["Scale"].default_value = 2.2
    n1.inputs["Detail"].default_value = 9.0
    n1.inputs["Roughness"].default_value = 0.62
    n1.inputs["Distortion"].default_value = 0.35
    nt.links.new(uv.outputs[0], n1.inputs["Vector"])
    r1 = _node(nt, "ShaderNodeMapRange", "ci_streak_ramp", (0, 750))
    r1.inputs["From Min"].default_value = 0.52
    r1.inputs["From Max"].default_value = 0.78
    nt.links.new(n1.outputs["Fac"], r1.inputs["Value"])
    # coverage patches (large scale) so the veil is broken
    cv = _node(nt, "ShaderNodeCombineXYZ", "ci_cov_uv", (-400, 450))
    nt.links.new(px.outputs[0], cv.inputs["X"])
    nt.links.new(py.outputs[0], cv.inputs["Y"])
    cv.inputs["Z"].default_value = 11.3
    n2 = _node(nt, "ShaderNodeTexNoise", "ci_cover", (-200, 450))
    n2.inputs["Scale"].default_value = 0.35
    n2.inputs["Detail"].default_value = 3.0
    n2.inputs["Roughness"].default_value = 0.5
    nt.links.new(cv.outputs[0], n2.inputs["Vector"])
    r2 = _node(nt, "ShaderNodeMapRange", "ci_cover_ramp", (0, 450))
    r2.inputs["From Min"].default_value = 0.45
    r2.inputs["From Max"].default_value = 0.65
    nt.links.new(n2.outputs["Fac"], r2.inputs["Value"])
    # fade toward the horizon (perspective aliasing) and keep it a veil
    hf = _node(nt, "ShaderNodeMapRange", "ci_hfade", (0, 250))
    hf.inputs["From Min"].default_value = 0.03
    hf.inputs["From Max"].default_value = 0.18
    nt.links.new(sep.outputs["Z"], hf.inputs["Value"])
    m1 = _math(nt, "ci_m1", "MULTIPLY", r1.outputs[0], r2.outputs[0], (200, 650))
    m2 = _math(nt, "ci_m2", "MULTIPLY", m1.outputs[0], hf.outputs[0], (350, 600))
    op = _value(nt, "CIRRUS_OPACITY", p["cirrus_opacity"], (350, 450))
    m3 = _math(nt, "ci_alpha", "MULTIPLY", m2.outputs[0], op.outputs[0], (500, 600))
    gain = _value(nt, "CIRRUS_GAIN", p["cirrus_gain"], (350, 300))
    lit = _vmath(nt, "ci_lit", "SCALE", hor_col, None, (550, 350))
    nt.links.new(gain.outputs[0], lit.inputs["Scale"])
    mix = _node(nt, "ShaderNodeMix", "ci_mix", (750, 400))
    mix.data_type = "RGBA"
    nt.links.new(m3.outputs[0], mix.inputs["Factor"])
    nt.links.new(sky_col, mix.inputs[6])
    nt.links.new(lit.outputs[0], mix.inputs[7])
    return mix.outputs[2]


# --------------------------------------------------------------------------- cloud thinning
CLOUD_STREET_BEARING = 100.0   # = cloud_gen.WIND_BEARING
CLOUD_STREET_SPACING = 1400.0


def _hash01(*v):
    x = math.sin(sum(a * b for a, b in zip(v, (12.9898, 78.233, 37.719)))) * 43758.5453
    return x - math.floor(x)


def _cloud_kept(ob, keep):
    """Deterministic thinning (dusk): whole streets kept or dropped (long rows survive), big
    clouds favoured over small ones so the size spread widens; keep = fraction of streets kept."""
    if keep >= 1.0:
        return True
    x, y = ob.location.x, ob.location.y
    b = math.radians(CLOUD_STREET_BEARING)
    cross = -x * math.cos(b) + y * math.sin(b)          # distance across the wind
    street = math.floor(cross / CLOUD_STREET_SPACING)
    s_on = _hash01(street, 7.0, 0.0) < keep             # this street survives
    big = min(ob.scale.x / 1.6, 1.0)
    r = _hash01(x * 0.01, y * 0.01, 3.0)
    return r < (0.75 if s_on else 0.05) + 0.25 * big     # keep 0.35 -> ~54 % of instances kept


# --------------------------------------------------------------------------- objects
def _sun_obj(name, coll):
    ob = bpy.data.objects.get(name)
    if ob is None or ob.type != "LIGHT":
        ld = bpy.data.lights.new(name, "SUN")
        ob = bpy.data.objects.new(name, ld)
    common.link_obj(ob, coll)
    ob.data.angle = math.radians(SUN_ANGLE_DEG)
    return ob


def _aim(ob, bearing, elev):
    d = common.sun_dir(bearing, elev)
    ob.rotation_mode = "QUATERNION"
    ob.rotation_quaternion = d.to_track_quat("Z", "Y")   # lamp shines along local -Z
    ob.location = d * 100.0


def ensure_haze(parent=None):
    """AST_Haze / Haze_Volume: box 0..HAZE_TOP over +-HAZE_HALF, homogeneous HG scattering."""
    coll = _collection(COLL_HAZE, parent)
    ob = bpy.data.objects.get("Haze_Volume")
    if ob is None:
        h, b, t = HAZE_HALF, HAZE_BOTTOM, HAZE_TOP
        v = [(x, y, z) for z in (b, t) for y in (-h, h) for x in (-h, h)]
        f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
        ob = common.mesh_from_pydata("Haze_Volume", v, f, coll)
        ob.data.materials.append(haze_material())
    common.link_obj(ob, coll)
    if not ob.data.materials or ob.data.materials[0] is None:
        ob.data.materials.append(haze_material())
    # the haze does not shadow the sun or sky: the sky model already contains the atmosphere's
    # extinction of direct light; the haze only adds in-scatter + view extinction (aerial perspective).
    ob.visible_shadow = False
    ob.display_type = "BOUNDS"
    return ob


def set_haze(time, enabled=True, parent="root", scale=1.0, mode=None):
    p = dict(TIMES[time])
    if mode in ("twilight", "procedural") and time in PAINTED:
        p.update(PAINTED_SET[time].get("haze", {}))
    if mode == "hdri":
        p.update({k: HDRI[time][k] for k in ("haze_density", "haze_albedo", "haze_g")})
    ob = ensure_haze(_collection(COLL_ROOT) if parent == "root" else parent)
    nt = ob.data.materials[0].node_tree
    nt.nodes["HAZE_DENSITY"].outputs[0].default_value = p["haze_density"] * scale if enabled else 0.0
    nt.nodes["HAZE_ALBEDO"].outputs[0].default_value = (*p["haze_albedo"], 1)
    nt.nodes["HAZE_G"].outputs[0].default_value = p["haze_g"]
    ob.hide_render = not enabled
    ob.hide_viewport = not enabled
    return ob


def ensure_clouds(parent=None):
    """AST_Clouds appended from assets/sky.blend (once); VDB paths re-pointed to textures/clouds."""
    coll = bpy.data.collections.get(COLL_CLOUDS)
    if coll is None:
        if not SKY_BLEND.exists():
            raise FileNotFoundError(f"{SKY_BLEND} missing: run scripts/build_sky.py first")
        coll = common.append_collection(SKY_BLEND, COLL_CLOUDS)
    if parent is not None and coll.name not in parent.children:
        parent.children.link(coll)
        sc = bpy.context.scene.collection
        if coll.name in sc.children:
            sc.children.unlink(coll)
    for ob in coll.all_objects:
        if ob.type == "VOLUME":
            vol = ob.data
            want = CLOUD_DIR / Path(bpy.path.abspath(vol.filepath)).name
            if Path(bpy.path.abspath(vol.filepath)) != want:
                vol.filepath = str(want)
    return coll


def cloud_materials():
    """The material(s) actually used by the cloud volumes (appending may rename M_Cloud)."""
    mats = []
    coll = bpy.data.collections.get(COLL_CLOUDS)
    if coll is not None:
        for ob in coll.all_objects:
            if ob.type == "VOLUME":
                for m in ob.data.materials:
                    if m is not None and m not in mats:
                        mats.append(m)
    if not mats and bpy.data.materials.get("M_Cloud"):
        mats.append(bpy.data.materials["M_Cloud"])
    return mats


def set_cloud_material(time):
    p = TIMES[time]
    for mat in cloud_materials():
        nt = mat.node_tree
        if "CLOUD_DENSITY" not in nt.nodes:
            continue
        nt.nodes["CLOUD_DENSITY"].outputs[0].default_value = p["cloud_density"]
        nt.nodes["CLOUD_MS"].outputs[0].default_value = (*p["cloud_ms"], 1)
        if "CLOUD_ALBEDO" in nt.nodes:
            nt.nodes["CLOUD_ALBEDO"].outputs[0].default_value = (*p["cloud_albedo"], 1)
        nt.nodes["CLOUD_MS_SCALE"].outputs[0].default_value = p.get("cloud_ms_scale", CLOUD_MS_SCALE)
        nt.nodes["CLOUD_MS_START"].outputs[0].default_value = float(CLOUD_MS_START)
        nt.nodes["CLOUD_MS_G"].outputs[0].default_value = CLOUD_MS_G


def render_settings(scene=None, samples=None):
    """Cycles settings the sky package needs (volume bounces etc.). Leaves samples alone unless given."""
    scene = scene or bpy.context.scene
    common.enable_gpu(scene)
    cy = scene.cycles
    cy.volume_bounces = max(cy.volume_bounces, VOLUME_BOUNCES)
    cy.max_bounces = max(cy.max_bounces, VOLUME_BOUNCES)
    cy.transparent_max_bounces = max(cy.transparent_max_bounces, 16)
    # Biased ray-marched volumes: ~7x faster than the default unbiased null-scattering
    # tracking for these clouds + haze at the same look (measured 9.7 s vs 66.5 s).
    cy.volume_biased = VOLUME_BIASED
    cy.volume_step_rate = VOLUME_STEP_RATE
    if samples:
        cy.samples = samples


VOLUME_BOUNCES = 8
VOLUME_BIASED = True
VOLUME_STEP_RATE = 1.0


def apply_sky(time, mode="baked", haze=True, sun_disc=True, cloud_shadows=False, sun_scale=1.0, sky_scale=1.0,
              cirrus=None):
    """Create/update world, Sun_Key (+ Sun_CloudRim), haze, exposure and AgX look for `time`.
    time: 'day' | 'golden' | 'dusk'; mode: 'baked' | 'volumetric' | 'procedural' | 'hdri'.
    cloud_shadows (baked mode only): keep the cloud volumes as shadow-only casters.
    sun_scale / sky_scale: multipliers on the calibrated Sun_Key energy / world strength (balance
    trims; exposure is NOT changed - it is exposure(time, mode), also in scene['sky_exposure']).
    cirrus (hdri mode): composite the procedural cirrus over the photo; None = HDRI[time]['cirrus'].
    'twilight' is the analytic dusk sky; ('dusk', 'procedural') uses it too (TIMES['dusk']['twilight'])."""
    if time not in TIMES:
        raise ValueError(f"time must be one of {list(TIMES)}")
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    p = TIMES[time]
    if mode == "procedural" and time == "dusk":
        mode = "twilight"          # the painted dusk keeps its historical name
    scene = bpy.context.scene
    root = _collection(COLL_ROOT)
    lgt = _collection(COLL_LGT, root)

    # key light parameters (the hdri mode follows the photo's own sun position)
    if mode == "hdri":
        h = hdri_info(time)
        key = dict(bearing=h["target_bearing_deg"], elev=h["sun_elevation_deg"] if h["sun_energy"] > 0 else p["elev"],
                   energy=h["sun_energy"] * sun_scale, color=h["sun_color"], angle=h["sun_angle"], exposure=h["exposure"])
    else:
        e0 = PAINTED_SET[time].get("sun_energy", p["sun_energy"]) if (mode in ("twilight", "procedural") and time in PAINTED) else p["sun_energy"]
        key = dict(bearing=p["bearing"], elev=p["elev"], energy=(e0 if p["elev"] > 0 else 0.0) * sun_scale,
                   color=p["sun_color"], angle=SUN_ANGLE_DEG, exposure=exposure(time, mode))

    # world
    if mode == "baked" and not (common.TEXTURES / f"sky_{time}.exr").exists():
        print(f"[sky] baked dome sky_{time}.exr missing -> falling back to procedural world")
        build_world(time, "procedural", sun_disc, key, sky_scale)
    else:
        if cirrus is None:
            cirrus = HDRI[time].get("cirrus", False) if mode == "hdri" else False
        build_world(time, mode, sun_disc, key, sky_scale, cirrus)

    # key sun
    sun = _sun_obj("Sun_Key", lgt)
    _aim(sun, key["bearing"], key["elev"])
    sun.data.energy = key["energy"]
    sun.data.color = key["color"]
    sun.data.angle = math.radians(key["angle"])
    sun.hide_render = sun.hide_viewport = sun.data.energy <= 0.0
    try:
        sun.visible_camera = False     # disc comes from the world (camera rays only)
    except Exception:
        pass

    # clouds
    clouds = None
    want_clouds = mode == "volumetric" or (mode == "baked" and cloud_shadows)
    if want_clouds or bpy.data.collections.get(COLL_CLOUDS):
        if want_clouds:
            clouds = ensure_clouds(root)     # brings M_Cloud with it
        else:
            clouds = bpy.data.collections.get(COLL_CLOUDS)
    if clouds is not None:
        clouds.hide_render = not want_clouds
        clouds.hide_viewport = not want_clouds
        shadow_only = mode == "baked"
        keep = p.get("cloud_keep", 1.0)
        for ob in list(clouds.all_objects):      # list(): setting hide_render invalidates all_objects
            ob.hide_render = not _cloud_kept(ob, keep)
            for attr in ("visible_camera", "visible_diffuse", "visible_glossy", "visible_transmission", "visible_volume_scatter"):
                setattr(ob, attr, not shadow_only)
            ob.visible_shadow = True
        set_cloud_material(time)

    # dusk: the sun is below the horizon but still lights the clouds from below
    rim = _sun_obj("Sun_CloudRim", lgt)
    _aim(rim, p["bearing"], p["rim_elev"])
    rim.data.energy = p["rim_energy"]
    rim.data.color = p["rim_color"]
    rim.data.angle = math.radians(1.5)
    rim_on = mode == "volumetric" and p["rim_energy"] > 0 and clouds is not None
    rim.hide_render = rim.hide_viewport = not rim_on
    if clouds is not None:
        rim.light_linking.receiver_collection = clouds
        rim.light_linking.blocker_collection = clouds    # ground/sea must not shadow the sub-horizon rim
    try:
        rim.visible_camera = False
    except Exception:
        pass

    # haze
    set_haze(time, haze, mode=mode)

    # film / colour management
    _set_enum(scene.view_settings, "view_transform", "AgX")
    if not _set_enum(scene.view_settings, "look", p["look"]):
        _set_enum(scene.view_settings, "look", p["look"].replace("AgX - ", ""))
    scene.view_settings.exposure = key["exposure"]
    scene.view_settings.gamma = 1.0
    render_settings(scene)
    scene["sky_preset"] = time
    scene["sky_mode"] = mode
    scene["sky_exposure"] = key["exposure"]
    scene["sky_sun_scale"] = sun_scale
    scene["sky_sky_scale"] = sky_scale
    return dict(world=scene.world, sun=sun, rim=rim, clouds=clouds, exposure=key["exposure"])
