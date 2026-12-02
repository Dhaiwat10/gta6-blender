"""Film / presentation stage for Little Heron Key (Blender 5.3 compositor).

Importable inside Blender, no side effects on import:

    import sys; sys.path.insert(0, str(SCRIPTS)); import film
    film.enable_passes(scene)                 # before rendering: passes + multilayer EXR (half, DWAA)
    film.build_film(scene, "golden")          # compositor: Render Layers -> NG_Film_golden -> output
    film.build_film(scene, "dusk", source="/path/frame.exr")   # same film on a saved EXR (no render)

Everything happens on scene-linear data BEFORE the view transform (AgX). Inside the film group
the image is first "normalised" by the scene exposure (+ the per-time trim), so all thresholds
below are in display-referred linear units: 0.18 = mid grey, 1.0 = sunlit diffuse white,
~16 = where AgX reaches display white. At the end the scene exposure is divided back out, so
the view transform's own exposure gives the final brightness (net change = exposure_trim).

Order (lens -> film -> grade): exposure trim, chromatic aberration, bloom (fog glow, energy
conserving) + wide halo, sun flare (streaks + ghosts from the sun disc only), halation,
vignette, white balance, contrast (luminance, pivot 0.18), saturation, selective cyan-teal
saturation, split tone, lift / haze, unsharp mask (in AgX Log), grain (luminance weighted).

The breakdown (stage images from one multilayer EXR) is built by build_breakdown(); the
headless tool scripts/film_post.py drives both.
"""
import math
import os

import bpy

# =============================================================================== LOOKS
# One row per time preset. Units: see module doc ("norm" = 0.18 mid grey, ~16 = AgX white).
# Sizes in px are at the 2560 px reference width and scale with resolution.
LOOKS = {
    "day": dict(
        exposure_trim=-0.15,        # stops on top of the scene exposure (main exposure lives in the scene)
        agx_look="Medium High Contrast",   # AgX look of the view transform (base contrast + saturation)
        # bloom: fog glow driven only by pixels above bloom_threshold (norm), energy conserving
        bloom_threshold=6.0, bloom_knee=0.5, bloom_strength=0.03, bloom_size=0.5, bloom_max=300.0,
        # wide halo (Bloom kernel): sun / glitter path; 0 = off
        halo_strength=0.0, halo_threshold=16.0, halo_size=0.95, halo_max=2000.0,
        # glint clamp (norm, luminance): non-sky highlights (sun glints on water, bulbs) are clamped to this
        # before they feed bloom/halo, the sky (Environment pass: sun disc) keeps bloom_max/halo_max.
        # A few tiny glints at 1000s of norm otherwise dominate the glow and make it pulse frame to frame
        # as they twinkle (film); clamped, the glow follows how MANY glints there are. 0/None = off.
        glint_max=0.0,
        # sun flare (streak + ghosts), source = environment pass above flare_threshold (the sun disc only)
        flare=False, flare_threshold=400.0, flare_max=4000.0, streak_strength=0.0, ghost_strength=0.0,
        streak_count=2, streak_angle=0.0, streak_fade=0.9,
        # halation: red-orange fringe around the very brightest highlights
        halation_strength=0.0, halation_threshold=24.0, halation_size=0.22, halation_tint=(1.0, 0.30, 0.08),
        # lens
        ca_px=0.4,                  # lateral CA, px of R/B split in the far corner at 2560 wide
        vignette_stops=0.32, vignette_power=2.2,   # stops lost in the far corners, falloff exponent
        # grade
        white_balance=(1.015, 1.0, 0.975),         # RGB multipliers (neutral-warm whites)
        pivot=0.45,                 # norm value that contrast leaves alone; split-tone zones are relative to it
        contrast=1.12, saturation=1.0,             # luminance contrast (power around pivot), global saturation
        teal_sat=1.45, teal_hue=0.48, teal_width=0.07,     # selective saturation (HSV hue 0.5 = cyan)
        shadow_tint=(1.0, 1.0, 1.0), shadow_amount=0.0,
        highlight_tint=(1.0, 0.97, 0.92), highlight_amount=0.25,
        lift=(0.0, 0.0, 0.0),       # norm-linear offset added to every pixel (blacks)
        haze=(0.0, 0.0, 0.0),       # warm veil (golden); same as lift, separate knob
        sharpen=0.25, sharpen_radius=1.0,
        # film grain: std in stops at 2560 wide, extra in shadows, colour share; none in clipped highlights
        grain=0.022, grain_shadow=0.6, grain_chroma=0.25,
    ),
    "golden": dict(
        exposure_trim=-0.7, agx_look="Medium High Contrast",
        bloom_threshold=5.0, bloom_knee=0.5, bloom_strength=0.04, bloom_size=0.55, bloom_max=400.0,
        halo_strength=0.06, halo_threshold=8.0, halo_size=0.97, halo_max=3000.0,
        glint_max=30.0,             # sun glitter: stable glow in the film (see day row); sun halo unchanged
        flare=True, flare_threshold=400.0, flare_max=3000.0, streak_strength=0.012, ghost_strength=0.014,
        streak_count=2, streak_angle=0.0, streak_fade=0.88,
        halation_strength=0.05, halation_threshold=14.0, halation_size=0.25, halation_tint=(1.0, 0.33, 0.10),
        ca_px=0.45,
        vignette_stops=0.38, vignette_power=2.2,
        white_balance=(1.03, 1.0, 0.95),
        pivot=0.35, contrast=1.08, saturation=1.0,
        teal_sat=1.15, teal_hue=0.5, teal_width=0.09,
        shadow_tint=(0.78, 1.0, 1.25), shadow_amount=0.7,
        highlight_tint=(1.2, 0.97, 0.72), highlight_amount=0.5,
        lift=(0.0, 0.0, 0.0), haze=(0.006, 0.0045, 0.003),
        sharpen=0.2, sharpen_radius=1.0,
        grain=0.028, grain_shadow=0.6, grain_chroma=0.25,
    ),
    "dusk": dict(
        exposure_trim=0.0, agx_look="Medium High Contrast",
        bloom_threshold=2.5, bloom_knee=0.5, bloom_strength=0.14, bloom_size=0.55, bloom_max=150.0,
        halo_strength=0.0, halo_threshold=16.0, halo_size=0.95, halo_max=2000.0,
        glint_max=0.0,
        flare=False, flare_threshold=400.0, flare_max=3000.0, streak_strength=0.0, ghost_strength=0.0,
        streak_count=2, streak_angle=0.0, streak_fade=0.88,
        halation_strength=0.07, halation_threshold=6.0, halation_size=0.2, halation_tint=(1.0, 0.30, 0.08),
        ca_px=0.5,
        vignette_stops=0.45, vignette_power=2.0,
        white_balance=(1.0, 1.0, 1.0),
        pivot=0.18, contrast=1.0, saturation=1.0,
        teal_sat=1.0, teal_hue=0.5, teal_width=0.1,
        shadow_tint=(0.88, 0.85, 1.25), shadow_amount=0.8,
        highlight_tint=(1.15, 0.97, 0.78), highlight_amount=0.4,
        lift=(0.0015, 0.0015, 0.0025), haze=(0.0, 0.0, 0.0),
        sharpen=0.2, sharpen_radius=1.0,
        grain=0.04, grain_shadow=0.7, grain_chroma=0.3,
    ),
}

# everything off: used by the self-test and as the base for "before"-style comparisons
NEUTRAL = dict(exposure_trim=0.0, bloom_strength=0.0, halo_strength=0.0, flare=False, halation_strength=0.0,
               ca_px=0.0, vignette_stops=0.0, white_balance=(1.0, 1.0, 1.0), contrast=1.0, saturation=1.0,
               teal_sat=1.0, shadow_amount=0.0, highlight_amount=0.0, lift=(0.0, 0.0, 0.0),
               haze=(0.0, 0.0, 0.0), sharpen=0.0, grain=0.0)

REF_WIDTH = 2560.0
# split-tone zones, in stops relative to the contrast pivot: shadow weight falls 1 -> 0 from
# SPLIT_SHADOW_EV[1] to [0]; highlight weight rises 0 -> 1 from SPLIT_HIGHLIGHT_EV[0] to [1]
SPLIT_SHADOW_EV = (0.5, -2.5)
SPLIT_HIGHLIGHT_EV = (0.0, 3.0)
# shadow lift (look key shadow_lift = stops in the deep shadows, default 0 = off; set per shot): norm units
SHADOW_LIFT_PIVOT = 0.06       # lift halves here (dusk median ~0.067, mid grey 0.18 gets ~10 %)
SHADOW_LIFT_FLOOR = 0.0015     # below this the gain fades back to 1: true black stays black
GRAIN_SEED = 61.0
# Glare "Fog Glow"/"Bloom" output energy relative to its Highlights input at Strength 1
# (measured by film_post.py --selftest; used to make the bloom energy-conserving).
GLARE_GAIN = {"Fog Glow": 0.983, "Bloom": 0.713}

# ------------------------------------------------------------------------------ passes
PASSES_VL = ["use_pass_combined", "use_pass_z", "use_pass_normal", "use_pass_ambient_occlusion",
             "use_pass_emit", "use_pass_environment",
             "use_pass_diffuse_direct", "use_pass_diffuse_indirect", "use_pass_diffuse_color",
             "use_pass_glossy_direct", "use_pass_glossy_indirect", "use_pass_glossy_color",
             "use_pass_transmission_direct", "use_pass_transmission_indirect", "use_pass_transmission_color"]
PASSES_CYCLES = ["use_pass_volume_direct", "use_pass_volume_indirect", "denoising_store_passes"]

# EXR pass names as they appear on a Render Layers / Image node (first match wins)
PASS = {
    "combined": ("Image", "Combined"), "noisy": ("Noisy Image",),
    "diff_dir": ("DiffDir", "Diffuse Direct"), "diff_ind": ("DiffInd", "Diffuse Indirect"),
    "diff_col": ("DiffCol", "Diffuse Color"),
    "gloss_dir": ("GlossDir", "Glossy Direct"), "gloss_ind": ("GlossInd", "Glossy Indirect"),
    "gloss_col": ("GlossCol", "Glossy Color"),
    "trans_dir": ("TransDir", "Transmission Direct"), "trans_ind": ("TransInd", "Transmission Indirect"),
    "trans_col": ("TransCol", "Transmission Color"),
    "vol_dir": ("VolumeDir", "Volume Direct"), "vol_ind": ("VolumeInd", "Volume Indirect"),
    "emit": ("Emit", "Emission"), "env": ("Env", "Environment"), "ao": ("AO", "Ambient Occlusion"),
    "depth": ("Depth", "Z"), "normal": ("Normal",),
    "dn_albedo": ("Denoising Albedo",), "dn_normal": ("Denoising Normal",), "dn_depth": ("Denoising Depth",),
}


def _set_enum(obj, prop, value):
    try:
        setattr(obj, prop, value)
        return True
    except TypeError as e:
        print(f"[film] cannot set {prop}={value!r}: {e}")
        return False


def set_look(scene, look):
    """AgX look by short name ('None', 'Medium High Contrast', ...) or full ('AgX - ...')."""
    vs = scene.view_settings
    _set_enum(vs, "view_transform", "AgX")
    if look in (None, "", "None"):
        return _set_enum(vs, "look", "None")
    for cand in (look, "AgX - " + look, look.replace("AgX - ", "")):
        try:
            vs.look = cand
            return True
        except TypeError:
            continue
    print(f"[film] unknown AgX look {look!r}; keeping {vs.look!r}")
    return False


def enable_passes(scene, view_layer=None, time=None, codec="DWAA", compact=True):
    """Idempotent. Turns on every pass the breakdown needs on the active view layer and sets the
    render output to multilayer EXR, half float, lossy DWAA. Also writes the film metadata note
    (time preset, scene exposure, AgX look) into the EXR header so film_post.py can grade the
    file exactly as the scene would have displayed it.
    compact: register a render_write handler (this session only) that rewrites Blender's 32-bit
    data passes as half (film_exr.compact_exr): 2560x1440 frame ~137 MB -> ~68 MB."""
    vl = view_layer or bpy.context.view_layer
    for p in PASSES_VL:
        setattr(vl, p, True)
    for p in PASSES_CYCLES:
        setattr(vl.cycles, p, True)
    ims = scene.render.image_settings
    ims.media_type = "MULTI_LAYER_IMAGE"
    ims.file_format = "OPEN_EXR_MULTILAYER"
    ims.color_depth = "16"
    _set_enum(ims, "exr_codec", codec)
    ims.color_mode = "RGBA"
    stamp_metadata(scene, time)
    scene["film_compact"] = bool(compact)
    install_compact_handler()
    return vl


def _compact_after_write(scene, *_args):
    """render_write handler: compact the multilayer EXR that was just written."""
    import time as _t
    try:
        if not scene.get("film_compact") or scene.render.image_settings.file_format != "OPEN_EXR_MULTILAYER":
            return
        import film_exr
        cands = {bpy.path.abspath(scene.render.frame_path(frame=scene.frame_current)),
                 bpy.path.abspath(scene.render.filepath)}
        for p in cands:
            if p.lower().endswith(".exr") and os.path.isfile(p) and _t.time() - os.path.getmtime(p) < 600:
                b, a = film_exr.compact_exr(p)
                print(f"[film] compacted {os.path.basename(p)}: {b / 1e6:.1f} -> {a / 1e6:.1f} MB", flush=True)
    except Exception as e:  # never break a render over this
        print("[film] compact failed:", e, flush=True)


def install_compact_handler():
    hs = bpy.app.handlers.render_write
    for h in list(hs):
        if getattr(h, "__name__", "") == "_compact_after_write":
            hs.remove(h)
    hs.append(_compact_after_write)


def stamp_metadata(scene, time=None):
    r = scene.render
    r.use_stamp = False                 # metadata only, nothing burnt into the image
    r.use_stamp_note = True
    t = time or scene.get("film_time") or scene.get("sky_preset", "")
    r.stamp_note_text = "film:time=%s;exposure=%.4f;look=%s" % (t, scene.view_settings.exposure,
                                                                 scene.view_settings.look)
    if t:
        scene["film_time"] = t


GRAIN_FRAME_STEP = 1.618       # W advance per film frame (same formula as render_film --png drivers)


def set_grain_seed(frame):
    """Re-seed the grain of every NG_Film_* group for film frame `frame` (deterministic: the same
    frame always gets the same grain, consecutive frames get unrelated grain). frame None = stills seed."""
    n = 0
    for ng in bpy.data.node_groups:
        if not ng.name.startswith("NG_Film_"):
            continue
        for nd, base in (("GRAIN_n1", GRAIN_SEED), ("GRAIN_n2", GRAIN_SEED + 17.0)):
            node = ng.nodes.get(nd)
            if node is not None and "W" in node.inputs and not node.inputs["W"].is_linked:
                node.inputs["W"].default_value = base + (0.0 if frame is None else float(frame) * GRAIN_FRAME_STEP)
                n += 1
    return n


def parse_note(text):
    """Inverse of stamp_metadata -> dict(time, exposure, look) (missing keys absent)."""
    out = {}
    if not text or "film:" not in text:
        return out
    for kv in text.split("film:", 1)[1].split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            out[k.strip()] = v.strip()
    if "exposure" in out:
        out["exposure"] = float(out["exposure"])
    return out


# ------------------------------------------------------------------------------ node helpers
class _B:
    """Tiny node-builder for one compositor node tree."""

    def __init__(self, nt):
        self.nt = nt
        self.x = 0

    def node(self, idname, label=None, loc=None, **inputs):
        n = self.nt.nodes.new(idname)
        if label:
            n.name = n.label = label
        if loc is None:
            self.x += 200
            loc = (self.x, 0)
        n.location = loc
        for k, v in inputs.items():
            self.set(n, k.replace("__", " "), v)
        return n

    @staticmethod
    def set(n, name, v):
        sock = n.inputs.get(name) if isinstance(name, str) else n.inputs[name]
        if sock is None:
            raise KeyError(f"{n.bl_idname} has no input {name!r}: {[s.name for s in n.inputs]}")
        sock.default_value = v

    def link(self, a, b):
        if a is None or b is None:
            raise ValueError("link: missing socket")
        self.nt.links.new(a, b)
        return b

    def feed(self, sock, v):
        """Socket input: link if v is a socket, else set the default value."""
        if isinstance(v, bpy.types.NodeSocket):
            self.nt.links.new(v, sock)
        else:
            sock.default_value = v

    def math(self, op, a, b=None, c=None, label=None):
        n = self.node("ShaderNodeMath", label)
        n.operation = op
        for i, v in enumerate((a, b, c)):
            if v is not None:
                self.feed(n.inputs[i], v)
        return n.outputs[0]

    def vmath(self, op, a, b=None, scale=None, label=None):
        n = self.node("ShaderNodeVectorMath", label)
        n.operation = op
        if a is not None:
            self.feed(n.inputs[0], a)
        if b is not None:
            self.feed(n.inputs[1], b)
        if scale is not None:
            self.feed(n.inputs[3], scale)
        return n.outputs[0] if op not in ("LENGTH", "DOT_PRODUCT", "DISTANCE") else n.outputs[1]

    def mix(self, blend, a, b, fac=1.0, label=None):
        n = self.node("ShaderNodeMix", label)
        n.data_type = "RGBA"
        n.blend_type = blend
        n.clamp_factor = False
        n.clamp_result = False
        self.feed(n.inputs[0], fac)
        self.feed(n.inputs[6], a)
        self.feed(n.inputs[7], b)
        return n.outputs[2]

    def smooth(self, v, lo, hi, label=None):
        """smoothstep(v; lo -> 0, hi -> 1); lo > hi gives the falling version."""
        n = self.node("ShaderNodeMapRange", label)
        n.data_type = "FLOAT"
        n.interpolation_type = "SMOOTHSTEP"
        n.clamp = True
        self.feed(n.inputs[0], v)
        n.inputs[1].default_value = lo
        n.inputs[2].default_value = hi
        n.inputs[3].default_value = 0.0
        n.inputs[4].default_value = 1.0
        return n.outputs[0]

    def exposure(self, img, stops, label=None):
        n = self.node("CompositorNodeExposure", label)
        self.feed(n.inputs["Image"], img)
        self.feed(n.inputs["Exposure"], stops)
        return n.outputs[0]

    def lum(self, img, label=None):
        n = self.node("CompositorNodeRGBToBW", label)
        self.feed(n.inputs[0], img)
        return n.outputs[0]

    def glare(self, img, kind, label=None, **kw):
        n = self.node("CompositorNodeGlare", label)
        self.feed(n.inputs["Image"], img)
        n.inputs["Type"].default_value = kind
        n.inputs["Quality"].default_value = "High"
        for k, v in kw.items():
            self.set(n, k.replace("_", " ").title().replace("Streaks Angle", "Streaks Angle"), v)
        return n

    def colorspace(self, img, src, dst, label=None):
        n = self.node("CompositorNodeConvertColorSpace", label)
        _set_enum(n, "from_color_space", src)
        _set_enum(n, "to_color_space", dst)
        self.feed(n.inputs[0], img)
        return n.outputs[0]


def _lum_norm(c):
    y = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    return tuple(v / max(y, 1e-6) for v in c[:3]) + (1.0,)


def _rgba(c):
    return tuple(c[:3]) + (1.0,)


def find_output(node, key):
    names = PASS.get(key, (key,))
    for nm in names:
        s = node.outputs.get(nm)
        if s is not None and getattr(s, "enabled", True):
            return s
    return None


# ------------------------------------------------------------------------------ film group
def film_group(time, width, height, overrides=None):
    """(Re)build node group NG_Film_<time>: inputs Image, Environment (Color), Scene Exposure
    (float); output Image. Built only from the LOOKS row (+ overrides); stages with zero strength
    are left out entirely."""
    L = dict(LOOKS[time])
    if overrides:
        L.update(overrides)
    name = f"NG_Film_{time}"
    old = bpy.data.node_groups.get(name)
    if old is not None:
        bpy.data.node_groups.remove(old)
    ng = bpy.data.node_groups.new(name, "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out="INPUT", socket_type="NodeSocketColor")
    ng.interface.new_socket("Environment", in_out="INPUT", socket_type="NodeSocketColor")
    se = ng.interface.new_socket("Scene Exposure", in_out="INPUT", socket_type="NodeSocketFloat")
    se.default_value = 0.0
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    b = _B(ng)
    gi = b.node("NodeGroupInput", "In", loc=(-400, 0))
    rs = width / REF_WIDTH              # resolution scale vs the 2560 reference

    # --- normalise: scene exposure + trim (all thresholds below are in norm units)
    k = b.math("ADD", gi.outputs["Scene Exposure"], float(L["exposure_trim"]), label="E_scene+trim")
    x = b.exposure(gi.outputs["Image"], k, label="Normalise")
    env = b.exposure(gi.outputs["Environment"], k, label="Normalise_Env")

    # --- chromatic aberration: R scaled up, B scaled down about the centre (lateral CA, linear in r)
    if L["ca_px"] > 0:
        half_diag = 0.5 * math.hypot(REF_WIDTH, REF_WIDTH * height / width)
        e = 0.5 * L["ca_px"] / half_diag          # R and B each move half of the split
        up = b.node("CompositorNodeTransform", "CA_R", Scale=1.0 + e)
        dn = b.node("CompositorNodeTransform", "CA_B", Scale=1.0 - e)
        for t in (up, dn):
            t.inputs["Interpolation"].default_value = "Bilinear"   # Bicubic is a smoothing B-spline: magenta halos
            b.link(x, t.inputs["Image"])
        s0 = b.node("CompositorNodeSeparateColor", "CA_sepG")
        b.link(x, s0.inputs[0])
        s1 = b.node("CompositorNodeSeparateColor", "CA_sepR")
        b.link(up.outputs[0], s1.inputs[0])
        s2 = b.node("CompositorNodeSeparateColor", "CA_sepB")
        b.link(dn.outputs[0], s2.inputs[0])
        cc = b.node("CompositorNodeCombineColor", "CA_combine")
        b.link(s1.outputs["Red"], cc.inputs["Red"])
        b.link(s0.outputs["Green"], cc.inputs["Green"])
        b.link(s2.outputs["Blue"], cc.inputs["Blue"])
        b.link(s0.outputs["Alpha"], cc.inputs["Alpha"])
        x = cc.outputs[0]

    lens_in = x
    gm = L.get("glint_max") or 0.0
    if gm > 0 and (L["bloom_strength"] > 0 or L["halo_strength"] > 0):
        # glare source: non-sky part clamped to glint_max (luminance scale, hue kept) + the sky as is
        ns = b.vmath("MAXIMUM", b.vmath("SUBTRACT", x, env, label="GLINT_nonsky"), (0.0, 0.0, 0.0))
        sc = b.math("MINIMUM", b.math("DIVIDE", float(gm), b.math("MAXIMUM", b.lum(ns), 1e-6)), 1.0,
                    label="GLINT_scale")
        lens_in = b.vmath("ADD", b.vmath("SCALE", ns, scale=sc), env, label="GLINT_src")
    # --- bloom (fog glow) + halo (bloom kernel), energy conserving: + glare - strength * highlights
    for key, kind in (("bloom", "Fog Glow"), ("halo", "Bloom")):
        s = L[f"{key}_strength"]
        if s <= 0:
            continue
        g = b.glare(lens_in, kind, label=key.upper(), Threshold=L[f"{key}_threshold"],
                    Smoothness=L.get(f"{key}_knee", 0.5), Clamp=True, Maximum=L[f"{key}_max"],
                    Strength=1.0, Size=L[f"{key}_size"])
        glow = b.vmath("SCALE", g.outputs["Glare"], scale=s / GLARE_GAIN[kind], label=f"{key}_gain")
        x = b.vmath("ADD", x, glow, label=f"{key}_add")
        x = b.vmath("SUBTRACT", x, b.vmath("SCALE", g.outputs["Highlights"], scale=s), label=f"{key}_conserve")

    # --- sun flare: only from the sun disc in the environment pass (off when the sun is not in frame)
    if L["flare"] and (L["streak_strength"] > 0 or L["ghost_strength"] > 0):
        if L["streak_strength"] > 0:
            g = b.glare(env, "Streaks", label="FLARE_STREAK", Threshold=L["flare_threshold"], Smoothness=0.1,
                        Clamp=True, Maximum=L["flare_max"], Strength=L["streak_strength"],
                        Streaks=int(L["streak_count"]), Streaks_Angle=math.radians(L["streak_angle"]),
                        Iterations=5, Fade=L["streak_fade"], Color_Modulation=0.3)
            x = b.vmath("ADD", x, g.outputs["Glare"], label="flare_streak_add")
        if L["ghost_strength"] > 0:
            g = b.glare(env, "Ghosts", label="FLARE_GHOST", Threshold=L["flare_threshold"], Smoothness=0.1,
                        Clamp=True, Maximum=L["flare_max"], Strength=L["ghost_strength"],
                        Iterations=4, Color_Modulation=0.5)
            x = b.vmath("ADD", x, g.outputs["Glare"], label="flare_ghost_add")

    # --- halation: tinted small glow around the very brightest highlights
    if L["halation_strength"] > 0:
        g = b.glare(x, "Fog Glow", label="HALATION", Threshold=L["halation_threshold"], Smoothness=0.5,
                    Clamp=True, Maximum=L["halation_threshold"] * 8, Strength=1.0, Size=L["halation_size"])
        tint = _lum_norm(L["halation_tint"])
        h = b.mix("MULTIPLY", g.outputs["Glare"], _rgba(tint), 1.0, label="halation_tint")
        x = b.vmath("ADD", x, b.vmath("SCALE", h, scale=L["halation_strength"] / GLARE_GAIN["Fog Glow"]),
                    label="halation_add")

    # --- vignette: gain = 2^(-stops * r^p), r = 1 in the far corners
    if L["vignette_stops"] > 0:
        ic = b.node("CompositorNodeImageCoordinates", "VIG_coords")
        b.link(gi.outputs["Image"], ic.inputs[0])
        sx = b.node("ShaderNodeSeparateXYZ", "VIG_sep")
        b.link(ic.outputs["Normalized"], sx.inputs[0])
        diag = math.hypot(width, height)
        dx = b.math("MULTIPLY", b.math("SUBTRACT", sx.outputs["X"], 0.5), 2.0 * width / diag)
        dy = b.math("MULTIPLY", b.math("SUBTRACT", sx.outputs["Y"], 0.5), 2.0 * height / diag)
        r2 = b.math("ADD", b.math("MULTIPLY", dx, dx), b.math("MULTIPLY", dy, dy))
        rp = b.math("POWER", r2, 0.5 * L["vignette_power"])
        gain = b.math("POWER", 2.0, b.math("MULTIPLY", rp, -L["vignette_stops"]), label="vignette_gain")
        x = b.vmath("SCALE", x, scale=gain, label="vignette")

    # --- grade (norm scene-linear)
    wb = L["white_balance"]
    if any(abs(c - 1.0) > 1e-6 for c in wb):
        x = b.mix("MULTIPLY", x, _rgba(wb), 1.0, label="white_balance")
    # shadow lift (per shot, 'post' override): luminance gain 2^(stops * w), hue kept,
    # w = band from the floor (true black stays black) to the pivot (falls to 1/2 there, ~0.1 at mid grey,
    # ~0 for lit signs, bulbs, sky): w = y^2/(y^2+floor^2) * 1/(1+(y/pivot)^2)
    sl = float(L.get("shadow_lift", 0.0) or 0.0)
    if abs(sl) > 1e-6:
        slp = float(L.get("shadow_lift_pivot", SHADOW_LIFT_PIVOT))
        slf = float(L.get("shadow_lift_floor", SHADOW_LIFT_FLOOR))
        y = b.math("MAXIMUM", b.lum(x), 1e-7)
        y2 = b.math("MULTIPLY", y, y)
        w_lo = b.math("DIVIDE", y2, b.math("ADD", y2, slf * slf))
        w_hi = b.math("DIVIDE", 1.0, b.math("ADD", 1.0, b.math("DIVIDE", y2, slp * slp)))
        g = b.math("POWER", 2.0, b.math("MULTIPLY", b.math("MULTIPLY", w_lo, w_hi), sl), label="shadow_lift_gain")
        x = b.vmath("SCALE", x, scale=g, label="shadow_lift")
    pv = float(L.get("pivot", 0.18))
    if abs(L["contrast"] - 1.0) > 1e-6:
        y = b.math("MAXIMUM", b.lum(x), 1e-6)
        yc = b.math("MULTIPLY", b.math("POWER", b.math("DIVIDE", y, pv), L["contrast"]), pv)
        x = b.vmath("SCALE", x, scale=b.math("DIVIDE", yc, y), label="contrast")
    if abs(L["saturation"] - 1.0) > 1e-6:
        y = b.lum(x)
        x = b.mix("MIX", y, x, L["saturation"], label="saturation")
    if abs(L["teal_sat"] - 1.0) > 1e-6:
        hc = b.node("CompositorNodeHueCorrect", "TEAL_SAT")
        b.link(x, hc.inputs["Image"])
        curve = hc.mapping.curves[1]           # saturation-by-hue; 0.5 = unchanged, y*2 = factor
        xs = [i / 48.0 for i in range(48)]
        pts = list(curve.points)
        while len(curve.points) < len(xs):
            curve.points.new(0.99, 0.5)
        for p, hx in zip(curve.points, xs):
            d = min(abs(hx - L["teal_hue"]), 1 - abs(hx - L["teal_hue"]))
            w = math.exp(-0.5 * (d / L["teal_width"]) ** 2)
            p.location = (hx, 0.5 * (1.0 + (L["teal_sat"] - 1.0) * w))
        hc.mapping.update()
        x = hc.outputs[0]
    if L["shadow_amount"] > 0 or L["highlight_amount"] > 0:
        y = b.math("MAXIMUM", b.lum(x), 1e-6)
        ev = b.math("LOGARITHM", b.math("DIVIDE", y, pv), 2.0, label="ev_vs_pivot")
        if L["shadow_amount"] > 0:
            ws = b.smooth(ev, SPLIT_SHADOW_EV[0], SPLIT_SHADOW_EV[1], label="w_shadow")
            x = b.mix("MULTIPLY", x, _rgba(_lum_norm(L["shadow_tint"])),
                      b.math("MULTIPLY", ws, L["shadow_amount"]), label="split_shadow")
        if L["highlight_amount"] > 0:
            wh = b.smooth(ev, SPLIT_HIGHLIGHT_EV[0], SPLIT_HIGHLIGHT_EV[1], label="w_highlight")
            x = b.mix("MULTIPLY", x, _rgba(_lum_norm(L["highlight_tint"])),
                      b.math("MULTIPLY", wh, L["highlight_amount"]), label="split_highlight")
    off = tuple(a + c for a, c in zip(L["lift"], L["haze"]))
    if any(v != 0 for v in off):
        x = b.vmath("ADD", x, tuple(off), label="lift_haze")

    # --- unsharp mask in AgX Log (perceptual) so bright edges do not ring
    if L["sharpen"] > 0:
        lg = b.colorspace(x, "Linear Rec.709", "AgX Log", label="to_log")
        bl = b.node("CompositorNodeBlur", "SHARPEN_blur")
        bl.inputs["Type"].default_value = "Gaussian"
        r = max(1.0, L["sharpen_radius"] * rs * 2.0)
        bl.inputs["Size"].default_value = (r, r)
        b.link(lg, bl.inputs["Image"])
        det = b.vmath("SUBTRACT", lg, bl.outputs[0])
        lg2 = b.vmath("ADD", lg, b.vmath("SCALE", det, scale=L["sharpen"]), label="sharpened")
        x = b.colorspace(lg2, "AgX Log", "Linear Rec.709", label="from_log")

    # --- grain: multiplicative in linear (= additive in log), weighted by exposure value:
    # full in shadows/mids (+grain_shadow below mid grey), fading to 0 toward AgX white.
    if L["grain"] > 0:
        ic = b.node("CompositorNodeImageCoordinates", "GRAIN_coords")
        b.link(gi.outputs["Image"], ic.inputs[0])
        n1 = b.node("ShaderNodeTexWhiteNoise", "GRAIN_n1")
        n1.noise_dimensions = "4D"
        b.link(ic.outputs["Pixel"], n1.inputs["Vector"])
        n1.inputs["W"].default_value = GRAIN_SEED
        n2 = b.node("ShaderNodeTexWhiteNoise", "GRAIN_n2")
        n2.noise_dimensions = "4D"
        b.link(ic.outputs["Pixel"], n2.inputs["Vector"])
        n2.inputs["W"].default_value = GRAIN_SEED + 17.0
        tri = b.math("SUBTRACT", b.math("ADD", n1.outputs["Value"], n2.outputs["Value"]), 1.0)  # std 0.408
        mono = b.math("DIVIDE", tri, 0.408, label="grain_unit")
        chroma = b.vmath("SCALE", b.vmath("SUBTRACT", n1.outputs["Color"], (0.5, 0.5, 0.5)),
                         scale=L["grain_chroma"] / 0.2887)
        nvec = b.vmath("ADD", chroma, b.vmath("SCALE", (1.0, 1.0, 1.0), scale=mono))
        y = b.math("MAXIMUM", b.lum(x), 1e-6)
        ev = b.math("LOGARITHM", b.math("DIVIDE", y, 0.18), 2.0)
        w_hi = b.smooth(ev, 2.0, 5.5)                         # 0 at mid grey, 1 near AgX white
        w_sh = b.smooth(ev, 0.0, -3.0)                        # 1 in shadows
        w = b.math("MULTIPLY", b.math("SUBTRACT", 1.0, w_hi),
                   b.math("ADD", 1.0, b.math("MULTIPLY", w_sh, L["grain_shadow"])))
        amp = L["grain"] * min(1.0, rs)                       # finer relative grain at lower res averages out
        ex = b.vmath("SCALE", nvec, scale=b.math("MULTIPLY", w, amp), label="grain_stops")
        gmul = b.vmath("POWER", (2.0, 2.0, 2.0), ex)
        x = b.vmath("MULTIPLY", x, gmul, label="grain")

    # --- back to scene units (the view transform applies the scene exposure again)
    x = b.exposure(x, b.math("MULTIPLY", gi.outputs["Scene Exposure"], -1.0), label="Denormalise")
    go = b.node("NodeGroupOutput", "Out")
    b.link(x, go.inputs[0])
    return ng


# ------------------------------------------------------------------------------ scene tree
def _scene_tree(scene, name="CMP_Film"):
    nt = bpy.data.node_groups.get(name)
    if nt is None:
        nt = bpy.data.node_groups.new(name, "CompositorNodeTree")
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    if not any(i.item_type == "SOCKET" and i.in_out == "OUTPUT" for i in nt.interface.items_tree):
        nt.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    scene.compositing_node_group = nt
    scene.render.use_compositing = True
    return nt


def load_exr(path):
    img = bpy.data.images.load(str(path), check_existing=True)
    if os.path.abspath(bpy.path.abspath(img.filepath)) != os.path.abspath(str(path)):
        img.filepath = str(path)
    img.reload()
    return img


def source_node(nt, scene, source):
    if source == "render":
        n = nt.nodes.new("CompositorNodeRLayers")
        n.scene = scene
        try:
            n.layer = bpy.context.view_layer.name
        except Exception:
            pass
    else:
        n = nt.nodes.new("CompositorNodeImage")
        n.image = load_exr(source)
    n.name = n.label = "Source"
    n.location = (-600, 0)
    return n


def image_size(scene, source):
    if source != "render":
        img = load_exr(source)
        if img.size[0] > 0:
            return img.size[0], img.size[1]
    r = scene.render
    p = r.resolution_percentage / 100.0
    return int(r.resolution_x * p), int(r.resolution_y * p)


def _exposure_driver(sock, scene):
    try:
        fc = sock.driver_add("default_value")
        drv = fc.driver
        drv.type = "AVERAGE"
        v = drv.variables.new()
        v.name = "exposure"
        v.targets[0].id_type = "SCENE"
        v.targets[0].id = scene
        v.targets[0].data_path = "view_settings.exposure"
    except Exception as e:  # pragma: no cover
        print("[film] exposure driver not added:", e)


def build_film(scene, time, source="render", overrides=None, exposure=None):
    """Build the scene compositor (node group on scene.compositing_node_group) for the presentation
    stage and return it. source = "render" (Render Layers) or a multilayer EXR path.
    exposure: scene exposure the EXR was graded for (default: scene.view_settings.exposure).
    Sets the view transform to AgX + LOOKS[time]['agx_look']."""
    if time not in LOOKS:
        raise ValueError(f"time must be one of {list(LOOKS)}")
    L = dict(LOOKS[time])
    if overrides:
        L.update(overrides)
    w, h = image_size(scene, source)
    nt = _scene_tree(scene)
    src = source_node(nt, scene, source)
    fg = film_group(time, w, h, overrides)
    grp = nt.nodes.new("CompositorNodeGroup")
    grp.node_tree = fg
    grp.name = grp.label = "Film"
    grp.location = (0, 0)
    nt.links.new(find_output(src, "combined"), grp.inputs["Image"])
    envs = find_output(src, "env")
    if envs is not None:
        nt.links.new(envs, grp.inputs["Environment"])
    else:
        grp.inputs["Environment"].default_value = (0, 0, 0, 1)
    if exposure is None:
        grp.inputs["Scene Exposure"].default_value = scene.view_settings.exposure
        if source == "render":
            _exposure_driver(grp.inputs["Scene Exposure"], scene)
    else:
        grp.inputs["Scene Exposure"].default_value = float(exposure)
        scene.view_settings.exposure = float(exposure)
    out = nt.nodes.new("NodeGroupOutput")
    out.location = (300, 0)
    nt.links.new(grp.outputs[0], out.inputs[0])
    view = nt.nodes.new("CompositorNodeViewer")
    view.location = (300, -200)
    nt.links.new(grp.outputs[0], view.inputs[0])
    set_look(scene, L["agx_look"])
    scene["film_time"] = time
    return nt


# ------------------------------------------------------------------------------ breakdown
STAGES = ["01_geometry", "02_gbuffer_albedo", "03_direct_light_shadows", "04_plus_diffuse_bounce",
          "05_plus_reflections", "06_plus_water", "07_plus_sky_fog", "08_final_film"]
ISOS = ["iso_gi", "iso_reflections", "iso_water", "iso_volume_sky", "iso_depth", "iso_normals"]
ISO_GAIN = {"iso_gi": 2.0, "iso_reflections": 1.0, "iso_water": 0.5, "iso_volume_sky": 1.0}  # stops
DEPTH_RANGE = (1.0, 5000.0)     # m, log-mapped to white..black in iso_depth
CLAY = 0.55                     # clay albedo for 01_geometry


CLAY_SKY = 0.75                 # norm value of the clay backdrop (where there is no geometry): pale neutral


def clay_stage(b, P, exposure, depth=None, sky=CLAY_SKY):
    """01 clay (scene units): AO x simple sky light from the world normal; background flat CLAY_SKY.
    depth given (stills breakdown, unchanged): background = depth > 2e4.
    depth None (build-up film): background weight from the Normal pass length (0 where no geometry,
    ~1 on surfaces, fractional on anti-aliased / motion-blurred silhouettes), independent of the sample
    count (the Denoising Depth pass is an un-normalised per-sample sum, so its 2e4 test drifts with spp)."""
    inv = 2.0 ** (-exposure)
    nsep = b.node("ShaderNodeSeparateXYZ", "N_sep")
    b.link(P["normal"], nsep.inputs[0])
    nz = nsep.outputs["Z"]
    aos = b.lum(P["ao"])
    if depth is None:
        # The Normal and AO passes are pixel-filtered: on an anti-aliased / motion-blurred silhouette both
        # are already scaled by the true coverage c (= Normal length; AO / c stays ~1.0 there). Unscaled
        # they darkened every edge pixel by ~c twice before the coverage weight below (a 1-2 px dark line
        # along the horizon, review G12). Divide c out so an edge pixel gets the surface's own clay value
        # and only the coverage weight decides how much of it shows. (Stills path, depth given: unchanged.)
        nl = b.math("MAXIMUM", b.vmath("LENGTH", P["normal"]), 1e-4, label="clay_nlen")
        nz = b.math("DIVIDE", nz, nl, label="clay_nz_unit")
        aos = b.math("MINIMUM", b.math("DIVIDE", aos, nl), 1.0, label="clay_ao_unit")
    up = b.math("MULTIPLY", b.math("ADD", nz, 1.0), 0.5)
    skyl = b.math("ADD", 0.30, b.math("MULTIPLY", b.math("POWER", up, 1.5), 0.70))
    clay = b.math("MULTIPLY", b.math("MULTIPLY", skyl, aos), CLAY * 1.6)
    if depth is not None:
        is_sky = b.math("GREATER_THAN", depth, 2e4)
    else:
        nlen = b.vmath("LENGTH", P["normal"])
        is_sky = b.math("SUBTRACT", 1.0, b.smooth(nlen, 0.02, 0.4, label="clay_coverage"))
    clay = b.math("MULTIPLY", clay, b.math("SUBTRACT", 1.0, is_sky))
    if sky:                              # sky=0: premultiplied by the coverage, background black (alpha mode)
        clay = b.math("ADD", clay, b.math("MULTIPLY", is_sky, sky))
    clay = b.math("MULTIPLY", clay, inv)
    return b.vmath("SCALE", (1.0, 1.0, 1.0), scale=clay)


BUILDUP_NEEDS = {   # passes each build-up stage reads (film_buildup_reduce.py checks them per input file;
    1: ("normal", "ao"),                                     # 2-4 also use normal/ao/trans_col when present)
    2: ("diff_col",),
    3: ("diff_dir", "diff_col", "emit"),
    4: ("diff_dir", "diff_ind", "diff_col", "emit"),
    5: ("diff_dir", "diff_ind", "diff_col", "emit", "gloss_dir", "gloss_ind", "gloss_col"),
    6: ("diff_dir", "diff_ind", "diff_col", "emit", "gloss_dir", "gloss_ind", "gloss_col",
        "trans_dir", "trans_ind", "trans_col"),
}


def buildup_stages(nt, src, exposure, stages, denoise=True, prefilter="Accurate", denoise_clay=True, backdrop=True,
                   alpha=False, water_gain=1.0):
    """Scene-linear stage sockets {k: socket} for build-up stages k in 1..6 from the Image node `src`
    (a construction frame for 1, a light-pass frame for 2-6). Same formulas as build_breakdown (the
    stills breakdown): 2 diffuse colour, 3 direct diffuse + emission, 4 + bounce, 5 + reflections,
    6 + water, 3-6 OIDN-denoised cumulative sums (albedo + normal guides). Stage 1 clay uses the
    Normal-length background (clay_stage depth=None) and, with denoise_clay, OIDN with the normal guide
    (white albedo) because the construction frames are rendered at low samples.
    backdrop: stages 2-6 show the clay's pale canvas (CLAY_SKY) where there is no geometry, instead of
    black, so the build-up keeps one neutral canvas until the real sky is painted in at stage 7.
    Stages 2-4: water / glass (transmission colour, no diffuse colour) keep their clay shading instead of
    black (weight from TransCol vs DiffCol, smooth at mixed pixels); from stage 5 they show as rendered.
    alpha (build-up film reducer): no backdrop baked in. Every stage 1-6 socket is RGBA, colour
    PREMULTIPLIED by the geometry coverage (Normal length, smooth 0.02..0.4) and alpha = that coverage;
    the backdrop is added at cut time: rgb + backdrop * (1 - alpha) (film_cut_grade plain_group)."""
    b = _B(nt)
    P = {k: find_output(src, k) for k in PASS}
    missing = sorted({p for k in stages for p in BUILDUP_NEEDS[k] if P[p] is None})
    if missing:
        raise RuntimeError(f"EXR lacks passes {missing} for stages {stages}; has {[s.name for s in src.outputs]}")

    def add(a, c):
        return b.vmath("ADD", a, c)

    def mul(a, c):
        return b.vmath("MULTIPLY", a, c)

    def dn(img, label, albedo=True):
        if not denoise:
            return img
        n = b.node("CompositorNodeDenoise", "DN_" + label)
        b.link(img, n.inputs["Image"])
        if albedo and P["dn_albedo"] is not None:
            b.link(P["dn_albedo"], n.inputs["Albedo"])
        elif not albedo:
            n.inputs["Albedo"].default_value = (1.0, 1.0, 1.0, 1.0)
        nrm = P["dn_normal"] if P["dn_normal"] is not None else P["normal"]
        if nrm is not None:
            b.link(nrm, n.inputs["Normal"])
        n.inputs["HDR"].default_value = True
        n.inputs["Prefilter"].default_value = prefilter
        n.inputs["Quality"].default_value = "High"
        return n.outputs[0]

    out = {}
    inv = 2.0 ** (-exposure)
    if alpha and P["normal"] is None:
        raise RuntimeError("alpha output needs the Normal pass (coverage)")
    if 1 in stages:
        # the clay is denoised with its pale background in place (OIDN against black would smear the
        # silhouettes); alpha mode then takes that background out again: premultiplied clay =
        # dn(clay over CLAY_SKY) - CLAY_SKY * (1 - coverage), so a cut-time CLAY_SKY backdrop gives back
        # exactly the approved look
        s1 = clay_stage(b, P, exposure, depth=None)
        out[1] = dn(s1, "s1", albedo=False) if denoise_clay else s1
        if alpha:
            cov1 = b.smooth(b.vmath("LENGTH", P["normal"]), 0.02, 0.4, label="clay_cov_premul")
            bg1 = b.math("MULTIPLY", b.math("SUBTRACT", 1.0, cov1), -CLAY_SKY * inv)
            out[1] = b.vmath("ADD", out[1], b.vmath("SCALE", (1.0, 1.0, 1.0), scale=bg1), label="clay_premul")
    # stages 2-4: surfaces with no diffuse colour (water, glass) would be black until reflections /
    # water arrive; they keep their clay shading instead. Weight nd = TransCol / (DiffCol + TransCol),
    # smooth at the shoreline (mixed pixels blend), 0 for dark diffuse paint (no transmission).
    clay_mix = [k for k in stages if 2 <= k <= 4 and P["normal"] is not None and P["ao"] is not None
                and P["trans_col"] is not None]
    if clay_mix:
        clay_raw = clay_stage(b, P, exposure, depth=None)
        td = b.lum(P["trans_col"])
        nd = b.math("DIVIDE", td, b.math("ADD", b.math("ADD", b.lum(P["diff_col"]), td), 1e-3), label="nondiffuse_w")
        nd = b.smooth(nd, 0.15, 0.85, label="nondiffuse_s")

        def with_clay(img, clay):
            return add(b.vmath("SCALE", img, scale=b.math("SUBTRACT", 1.0, nd)), b.vmath("SCALE", clay, scale=nd))
    if 2 in stages:
        s2 = b.vmath("SCALE", P["diff_col"], scale=inv * 0.9)
        out[2] = with_clay(s2, dn(clay_raw, "clay2", albedo=False)) if 2 in clay_mix else s2
    top = max([k for k in stages if k >= 3], default=0)
    if top:
        s = add(mul(P["diff_dir"], P["diff_col"]), P["emit"])
        sums = {3: s}
        if top >= 4:
            s = add(s, mul(P["diff_ind"], P["diff_col"]))
            sums[4] = s
        if top >= 5:
            s = add(s, mul(add(P["gloss_dir"], P["gloss_ind"]), P["gloss_col"]))
            sums[5] = s
        if top >= 6:
            s = add(s, mul(add(P["trans_dir"], P["trans_ind"]), P["trans_col"]))
            sums[6] = s
        # water_gain: stages 3-4 sit on the shot's lit backdrop (film_buildup_plan.water_clay_gain), so the
        # water clay is scaled to it there (stage 2 keeps the pale canvas and the full clay)
        clay_lit = clay_raw if (not clay_mix or water_gain == 1.0) else \
            b.vmath("SCALE", clay_raw, scale=float(water_gain), label="clay_water_gain")
        for k in stages:
            if k >= 3:
                src_k = with_clay(sums[k], clay_lit) if k in clay_mix else sums[k]   # one OIDN pass for both
                out[k] = dn(src_k, "s%d" % k)
    if alpha:
        cov = b.smooth(b.vmath("LENGTH", P["normal"]), 0.02, 0.4, label="alpha_coverage")
        for k in stages:
            col = out[k] if k == 1 else b.vmath("SCALE", out[k], scale=cov, label="premul_s%d" % k)
            sa = b.node("CompositorNodeSetAlpha", "alpha_s%d" % k)
            if "Type" in sa.inputs:                      # 5.x: mode is a menu socket
                sa.inputs["Type"].default_value = "Replace Alpha"
            else:
                _set_enum(sa, "mode", "REPLACE_ALPHA")
            b.link(col, sa.inputs["Image"])
            b.link(cov, sa.inputs["Alpha"])
            out[k] = sa.outputs[0]
        return out
    if backdrop and P["normal"] is not None:
        # stages 2-6 keep the clay's pale canvas where there is no geometry (the real sky arrives at 7):
        # stage * coverage + CLAY_SKY * (1 - coverage), coverage from the Normal length as in clay_stage
        cov = b.smooth(b.vmath("LENGTH", P["normal"]), 0.02, 0.4, label="canvas_coverage")
        bg = b.vmath("SCALE", (1.0, 1.0, 1.0), scale=b.math("MULTIPLY", b.math("SUBTRACT", 1.0, cov), CLAY_SKY * inv))
        for k in [k for k in stages if k >= 2]:
            out[k] = b.vmath("ADD", b.vmath("SCALE", out[k], scale=cov), bg, label="canvas_s%d" % k)
    return out


def build_breakdown(scene, exr, out_dir, time, exposure, denoise=True, prefilter="Accurate"):
    """Add the breakdown branch to the current film compositor (call after build_film(source=exr)).
    One File Output node writes every stage PNG (tone-mapped with the scene view transform, the
    same as the finished frame); depth and normals bypass the view transform. Returns the File
    Output node; PNGs land in out_dir as <item><frame>.png (film_post renames them)."""
    nt = scene.compositing_node_group
    src = nt.nodes["Source"]
    b = _B(nt)
    b.x = 0
    P = {k: find_output(src, k) for k in PASS}
    missing = [k for k in ("diff_dir", "diff_ind", "diff_col", "gloss_dir", "gloss_ind", "gloss_col",
                           "trans_dir", "trans_ind", "trans_col", "emit", "ao", "normal")
               if P[k] is None]
    if P["depth"] is None and P["dn_depth"] is None:
        missing.append("depth")
    if missing:
        raise RuntimeError(f"EXR lacks passes {missing}; outputs: {[s.name for s in src.outputs]}")
    zero = (0.0, 0.0, 0.0, 1.0)
    if P["env"] is None:            # build-up pass frames may drop it (only stage 07 / iso_volume_sky use it)
        P["env"] = zero
    # the Z pass is single-sample (speckles of 1e10 where one sample missed); the denoising depth
    # is the sample average, smooth and anti-aliased, so prefer it
    depth = P["dn_depth"] if P["dn_depth"] is not None else P["depth"]

    def add(a, c):
        return b.vmath("ADD", a, c)

    def mul(a, c):
        return b.vmath("MULTIPLY", a, c)

    def dn(img, label):
        if not denoise:
            return img
        n = b.node("CompositorNodeDenoise", "DN_" + label)
        b.link(img, n.inputs["Image"])
        if P["dn_albedo"] is not None:
            b.link(P["dn_albedo"], n.inputs["Albedo"])
        if P["dn_normal"] is not None:
            b.link(P["dn_normal"], n.inputs["Normal"])
        n.inputs["HDR"].default_value = True
        n.inputs["Prefilter"].default_value = prefilter
        n.inputs["Quality"].default_value = "High"
        return n.outputs[0]

    vol_dir = P["vol_dir"] if P["vol_dir"] is not None else zero
    vol_ind = P["vol_ind"] if P["vol_ind"] is not None else zero
    diff_direct = mul(P["diff_dir"], P["diff_col"])
    diff_indirect = mul(P["diff_ind"], P["diff_col"])
    gloss = mul(add(P["gloss_dir"], P["gloss_ind"]), P["gloss_col"])
    trans = mul(add(P["trans_dir"], P["trans_ind"]), P["trans_col"])
    volsky = add(add(P["env"], vol_dir), vol_ind)

    s3 = add(diff_direct, P["emit"])
    s4 = add(s3, diff_indirect)
    s5 = add(s4, gloss)
    s6 = add(s5, trans)
    s7 = add(s6, volsky)

    inv = 2.0 ** (-exposure)      # norm -> scene units, so the view exposure brings it back
    s1 = clay_stage(b, P, exposure, depth=depth)
    s2 = b.vmath("SCALE", P["diff_col"], scale=inv * 0.9)

    def gain(img, stops):
        return b.vmath("SCALE", img, scale=2.0 ** stops)

    outs = {
        "01_geometry": s1, "02_gbuffer_albedo": s2,
        "03_direct_light_shadows": dn(s3, "s3"), "04_plus_diffuse_bounce": dn(s4, "s4"),
        "05_plus_reflections": dn(s5, "s5"), "06_plus_water": dn(s6, "s6"), "07_plus_sky_fog": dn(s7, "s7"),
        "iso_gi": gain(dn(diff_indirect, "gi"), ISO_GAIN["iso_gi"]),
        "iso_reflections": gain(dn(gloss, "refl"), ISO_GAIN["iso_reflections"]),
        "iso_water": gain(dn(trans, "water"), ISO_GAIN["iso_water"]),
        "iso_volume_sky": gain(dn(volsky, "volsky"), ISO_GAIN["iso_volume_sky"]),
    }
    # depth: log distance, near white -> far black; values pre-linearised for a 'Standard' view
    zl = b.math("LOGARITHM", b.math("MAXIMUM", depth, DEPTH_RANGE[0]), math.e)
    t = b.math("DIVIDE", b.math("SUBTRACT", zl, math.log(DEPTH_RANGE[0])),
               math.log(DEPTH_RANGE[1]) - math.log(DEPTH_RANGE[0]))
    dval = b.math("SUBTRACT", 1.0, b.math("MINIMUM", b.math("MAXIMUM", t, 0.0), 1.0))
    dval = b.math("POWER", dval, 2.2)
    outs["iso_depth"] = b.vmath("SCALE", (1.0, 1.0, 1.0), scale=dval)
    nrm = b.vmath("ADD", b.vmath("SCALE", P["normal"], scale=0.5), (0.5, 0.5, 0.5))
    outs["iso_normals"] = b.vmath("POWER", b.vmath("MAXIMUM", nrm, (0.0, 0.0, 0.0)), (2.2, 2.2, 2.2))

    fo = nt.nodes.new("CompositorNodeOutputFile")
    fo.name = fo.label = "Breakdown_Out"
    fo.location = (b.x + 300, -600)
    fo.directory = str(out_dir).rstrip("/") + "/"
    fo.file_name = ""
    fo.format.media_type = "IMAGE"
    fo.format.file_format = "PNG"
    fo.format.color_mode = "RGB"
    fo.format.color_depth = "8"
    for key in STAGES[:-1] + ISOS:
        it = fo.file_output_items.new("RGBA", key)
        it.save_as_render = True
        if key in ("iso_depth", "iso_normals"):
            it.override_node_format = True
            f = it.format
            f.media_type = "IMAGE"
            f.file_format = "PNG"
            f.color_mode = "RGB"
            f.color_depth = "8"
            f.color_management = "OVERRIDE"
            _set_enum(f.view_settings, "view_transform", "Standard")
            _set_enum(f.view_settings, "look", "None")
            f.view_settings.exposure = 0.0
            f.view_settings.gamma = 1.0
        nt.links.new(outs[key], fo.inputs[key])
    return fo
