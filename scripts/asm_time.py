"""Time-of-day switch shared by assemble.py and render_shot.py.

    import asm_time; asm_time.set_time('golden')      # 'day' | 'golden' | 'dusk'
    asm_time.render_setup(res=(1280,720), samples=128)

set_time does: sky (sky.apply_sky with asm_config.SKY_MODE), sun, haze, exposure, the LIGHTS_ON
value in every M_Emis_* material, LGT_* collections on/off (+ golden energy scale), Cycles
settings the sky/water need.
"""
import bpy

import asm_config as C
import common
import sky


def _lights_value(mat_name, time):
    v = C.LIGHTS_ON[time]
    if time == "day" and any(k in mat_name for k in C.NEON_KEYS):
        v = C.NEON_DAY
    for key, val in C.LIGHTS_ON_OVERRIDE.get(time, {}).items():
        if key in mat_name:
            v = val
    return v


def set_lights_on(time):
    n = 0
    for m in bpy.data.materials:
        if not m.name.startswith("M_Emis_") or m.node_tree is None:
            continue
        v = _lights_value(m.name, time)
        for node in m.node_tree.nodes:
            if node.type == "VALUE" and (node.name.startswith("LIGHTS_ON") or node.label == "LIGHTS_ON"):
                node.outputs[0].default_value = v
                n += 1
    return n


def set_light_collections(time):
    on = C.LGT_ON[time]
    scale = C.LGT_SCALE[time]
    off_keys = C.LIGHT_OFF.get(time, ())
    ncol = nl = 0
    for coll in bpy.data.collections:
        if coll.name.startswith("LGT_") and coll.name != sky.COLL_LGT:
            coll.hide_render = not on
            ncol += 1
    sky_lights = set(bpy.data.collections[sky.COLL_LGT].all_objects) if sky.COLL_LGT in bpy.data.collections else set()
    done = set()
    for ob in bpy.data.objects:
        if ob.type != "LIGHT" or ob in sky_lights:
            continue
        ld = ob.data
        if ld.name not in done:
            if "e0" not in ld:
                ld["e0"] = float(ld.energy)
            ld.energy = ld["e0"] * scale
            done.add(ld.name)
        ob.hide_render = any(k in ob.name for k in off_keys)
        nl += 1
    return ncol, nl


def set_time(time):
    if time not in C.SKY_MODE:
        raise ValueError("time must be one of %s" % list(C.SKY_MODE))
    scene = bpy.context.scene
    mode = C.SKY_MODE[time]
    try:
        kw = dict(getattr(C, "SKY_KW", {}).get((time, mode), {}))
        sky.apply_sky(time, mode=mode, haze=C.HAZE_ON[time], **kw)
    except Exception as e:     # e.g. a missing HDRI: fall back so the scene still renders
        print("[asm_time] sky mode %s failed (%s) -> procedural" % (mode, e))
        sky.apply_sky(time, mode="procedural", haze=C.HAZE_ON[time])
        mode = "procedural"
    # the haze box / sky collection lives under SKY
    skyc = bpy.data.collections.get("SKY")
    astsky = bpy.data.collections.get(sky.COLL_ROOT)
    if skyc and astsky:
        for p in list(bpy.data.collections) + [scene.collection]:
            if p != skyc and astsky.name in p.children:
                p.children.unlink(astsky)
        if astsky.name not in skyc.children:
            skyc.children.link(astsky)
    off = C.EXPOSURE_OFFSET[time]
    if isinstance(off, dict):
        off = off.get(mode, 0.0)
    base = scene.get("sky_exposure", scene.view_settings.exposure)     # sky.exposure(time, mode)
    scene.view_settings.exposure = float(base) + off
    nm = set_lights_on(time)
    ncol, nl = set_light_collections(time)
    scene["keys_time"] = time
    render_setup(scene=scene)
    print("[asm_time] %s: sky=%s exposure=%.2f emissive LIGHTS_ON nodes=%d, LGT collections=%d (%d lights) %s"
          % (time, mode, scene.view_settings.exposure, nm, ncol, nl, "on" if C.LGT_ON[time] else "off"))


def render_setup(scene=None, res=None, samples=None):
    scene = scene or bpy.context.scene
    R = C.RENDER
    common.enable_gpu(scene)
    scene.render.engine = "CYCLES"
    cy = scene.cycles
    cy.samples = int(samples or cy.get("asm_samples", R["samples"]))
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = R["adaptive_threshold"]
    cy.use_denoising = True
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
    except TypeError as e:
        print("[asm_time] denoiser:", e)
    try:
        cy.denoising_use_gpu = cy.device == "GPU"
    except Exception:
        pass
    cy.max_bounces = R["max_bounces"]
    cy.diffuse_bounces = R["diffuse"]
    cy.glossy_bounces = R["glossy"]
    cy.transmission_bounces = R["transmission"]
    cy.volume_bounces = R["volume"]
    cy.transparent_max_bounces = R["transparent"]
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    cy.sample_clamp_indirect = R["clamp_indirect"]
    cy.sample_clamp_direct = R["clamp_direct"]
    cy.blur_glossy = R["blur_glossy"]
    cy.light_sampling_threshold = R["light_threshold"]
    try:
        scene.view_settings.view_transform = "AgX"
    except TypeError as e:
        print("[asm_time] AgX:", e)
    r = scene.render
    if res:
        r.resolution_x, r.resolution_y = int(res[0]), int(res[1])
    elif r.resolution_x < 100:
        r.resolution_x, r.resolution_y = R["res"]
    r.resolution_percentage = 100
    r.film_transparent = False
    r.use_persistent_data = True
    ims = r.image_settings
    try:
        ims.media_type = "IMAGE"         # undo a previous film.enable_passes (multilayer EXR)
    except Exception:
        pass
    ims.file_format = "PNG"
    ims.color_mode = "RGB"
    ims.color_depth = "8"
    ims.compression = 15
