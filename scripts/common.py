"""Shared helpers for the Little Heron Key build pipeline (Blender 5.3, headless).

Usage from a build script in scripts/:
    import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import common

Interface: SCENE_SPEC.md section 5. Do not fork this file; extend it carefully.

Blender 5.3 API notes (verified headless on this machine, 5.3.0 hash 02f0899d78e3):
- bl_rna enum_items introspection returns EMPTY / ['NONE'] for *dynamic* enums
  (render.engine lists only BLENDER_EEVEE, view_transform lists only NONE,
  cycles.denoiser and cycles prefs compute_device_type list nothing). The values
  still assign fine ('CYCLES', 'AgX', 'OPENIMAGEDENOISE', 'METAL'): assign inside
  try/except and read the valid list from the TypeError message instead.
- Sky Texture: sun_rotation IS the compass bearing (0 = sun toward +Y/north,
  90 = toward +X/east), sun_elevation in radians. There is also a writable
  `sun_direction` vector property that the Cycles renderer IGNORES - set
  sun_rotation/sun_elevation, not sun_direction.
- Sky MULTIPLE_SCATTERING radiometry (strength 1, altitude 100 m, measured):
  horizontal sky irradiance ~18.6 at sun elev 58 deg, ~7.5 at 7 deg, ~0.09 at -5 deg;
  the sun disc itself is ~149 W/m^2 normal irradiance at 58 deg, ~62 at 7 deg.
  The preview Sun lamp strengths below are matched to those numbers.
- Looks for AgX are 'None', 'Very High Contrast', ... 'Very Low Contrast'
  (no 'AgX - Punchy' style names).
- New materials already contain Principled BSDF + Material Output; new worlds
  already contain a node tree (use_nodes is deprecated, trees always exist).
- read_factory_settings() also resets preferences, so Cycles device setup is
  lost: call enable_gpu() AFTER reset_scene() (setup_preview/render_preview do).
- The very first Metal render on a machine compiles kernels (~90 s, once; then
  cached). Subsequent processes start rendering in < 1 s.
- Appending via bpy.data.libraries.load(link=False) leaves an empty entry in
  bpy.data.libraries; append_collection/get_material remove it.
- Blender exits 0 even if a --python script raises: wrap the script body and call
  os._exit(1) on failure (see build_smoketest.py).
- Preview rig (PRV_Sun, PRV_Ground, PRV_World) lives in collection PRV_Preview and is
  saved with the asset file; assembly should append only AST_* collections.
- Byte images (PNG) loaded via bpy.data.images expose display-encoded values in
  .pixels (0..1 of the 8-bit code), rows bottom-to-top.
"""

import math
import os
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

# --------------------------------------------------------------------------- paths
ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSETS = ROOT / "assets"
PREVIEWS = ROOT / "previews"
TEXTURES = ROOT / "textures"
SCENE_DIR = ROOT / "scene"
RENDERS = ROOT / "renders"
REPORTS = ROOT / "reports"
SCRIPTS = ROOT / "scripts"
LIB_MATERIALS = ASSETS / "lib_materials.blend"

for _d in (ASSETS, PREVIEWS, TEXTURES, SCENE_DIR, RENDERS, REPORTS):
    _d.mkdir(parents=True, exist_ok=True)

PREVIEW_COLLECTION = "PRV_Preview"   # preview sun/ground live here, never inside AST_*


# --------------------------------------------------------------------------- machine-wide Blender slots
# Many agents share this 24 GB machine. Each headless Blender + Cycles/Metal process costs
# several GB, and a dozen at once sent the machine into swap thrash. So every *background*
# Blender that imports common waits here for one of KEYS_SLOTS (default 4) slots and holds
# it until the process exits. Nothing to do on your side except: allow for the wait in your
# command timeout (use a long timeout or run in the background), and never launch several
# Blenders at once. A child Blender started by a script that already holds a slot is exempt.
def _acquire_blender_slot():
    import fcntl
    import time
    if not bpy.app.background or os.environ.get("KEYS_SLOT_HELD"):
        return
    n = int(os.environ.get("KEYS_SLOTS", "4"))
    lock_dir = ROOT / ".locks"
    lock_dir.mkdir(exist_ok=True)
    t0 = time.time()
    announced = False
    while True:
        for i in range(n):
            f = open(lock_dir / ("slot%d.lock" % i), "w")
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                f.close()
                continue
            globals()["_SLOT_FILE"] = f          # keep the fd open for the process lifetime
            os.environ["KEYS_SLOT_HELD"] = "1"   # inherited by child Blenders
            if announced:
                print("[common] got Blender slot %d after %.0f s" % (i, time.time() - t0), flush=True)
            return
        if not announced:
            print("[common] shared machine: waiting for a free Blender slot (max %d run at once)..." % n,
                  flush=True)
            announced = True
        time.sleep(1.0)


_acquire_blender_slot()

# --------------------------------------------------------------------------- scene


def _no_backups():
    try:
        bpy.context.preferences.filepaths.save_version = 0
    except Exception as e:  # pragma: no cover
        print("[common] could not set save_version:", e)


def reset_scene():
    """Empty file, metric units (scale 1), no .blend1 backups."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _no_backups()
    us = bpy.context.scene.unit_settings
    us.system = "METRIC"
    us.scale_length = 1.0
    try:
        us.length_unit = "METERS"
    except Exception:
        pass
    return bpy.context.scene


def _acquire_gpu_lock():
    """Exclusive machine-wide lock for the one headless process allowed on the GPU."""
    import fcntl
    import time
    if "_GPU_FILE" in globals():
        return
    lock_dir = ROOT / ".locks"
    lock_dir.mkdir(exist_ok=True)
    f = open(lock_dir / "gpu.lock", "w")
    t0 = time.time()
    announced = False
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            if not announced:
                print("[common] waiting for the single GPU slot...", flush=True)
                announced = True
            time.sleep(1.0)
    globals()["_GPU_FILE"] = f
    if announced:
        print("[common] got the GPU slot after %.0f s" % (time.time() - t0), flush=True)


def enable_gpu(scene=None):
    """Cycles device selection. Returns 'GPU' or 'CPU'.

    HEADLESS DEFAULT IS CPU. On this machine every background Cycles/Metal process
    reserves ~5.5 GB of graphics memory even for a single cube, and a handful of them at
    once pushed the 24 GB machine into swap thrash. CPU previews cost a few hundred MB.
    Set the environment variable KEYS_GPU=1 for a job that really needs the GPU (heavy
    volumetrics, panorama bakes, final frames); such a job waits for an exclusive
    machine-wide GPU lock, so only one runs at a time. The live (GUI) Blender always
    uses the GPU."""
    scene = scene or bpy.context.scene
    try:
        scene.render.engine = "CYCLES"
    except TypeError as e:
        print("[common] cannot set CYCLES:", e)
        return "CPU"
    if bpy.app.background and os.environ.get("KEYS_GPU") != "1":
        scene.cycles.device = "CPU"
        try:
            scene.cycles.denoising_use_gpu = False
        except Exception:
            pass
        return "CPU"
    if bpy.app.background:
        _acquire_gpu_lock()
    try:
        cp = bpy.context.preferences.addons["cycles"].preferences
        cp.compute_device_type = "METAL"
        cp.get_devices()
        any_gpu = False
        for d in cp.devices:
            d.use = d.type == "METAL"
            any_gpu = any_gpu or d.use
        if any_gpu:
            scene.cycles.device = "GPU"
            return "GPU"
    except Exception as e:
        print("[common] GPU setup failed, using CPU:", e)
    scene.cycles.device = "CPU"
    return "CPU"


# --------------------------------------------------------------------------- math


def smoothstep(t):
    """Cubic smoothstep, input clamped to [0,1]. Float or numpy array."""
    t = np.clip(np.asarray(t, dtype=np.float64), 0.0, 1.0)
    r = t * t * (3.0 - 2.0 * t)
    return float(r) if r.ndim == 0 else r


def road_z(x):
    """Road surface height (spec 4.1). Float in -> float out; array in -> array out."""
    xa = np.asarray(x, dtype=np.float64)
    z = (2.0 + 2.5 * (smoothstep((xa + 60.0) / 80.0) - smoothstep((xa - 340.0) / 80.0))
         + 4.5 * np.sin(np.pi * np.clip((xa - 20.0) / 320.0, 0.0, 1.0)) ** 2)
    z = np.asarray(z)
    return float(z) if z.ndim == 0 else z


def sun_dir(bearing_deg, elev_deg):
    """Unit vector toward the sun (spec 4.8): (sin b cos e, cos b cos e, sin e)."""
    b, e = math.radians(bearing_deg), math.radians(elev_deg)
    return Vector((math.sin(b) * math.cos(e), math.cos(b) * math.cos(e), math.sin(e))).normalized()


# --------------------------------------------------------------------------- materials

_lib_names_cache = {}
TINTABLE = {"M_Wood_Painted", "M_Metal_Painted", "M_Plastic_Tint", "M_Stucco_Painted"}


def _lib_material_names():
    if not LIB_MATERIALS.exists():
        return set()
    key = (str(LIB_MATERIALS), LIB_MATERIALS.stat().st_mtime)
    if key not in _lib_names_cache:
        with bpy.data.libraries.load(str(LIB_MATERIALS), link=False) as (src, _dst):
            _lib_names_cache[key] = set(src.materials)
    return _lib_names_cache[key]


def _principled(mat):
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def get_material(name, color=(.5, .5, .5), roughness=.6, metallic=0.0):
    """Return material M_<name> (name may include the M_ prefix).
    Order: existing in bpy.data -> appended from assets/lib_materials.blend ->
    new Principled placeholder with mat['placeholder'] = True."""
    full = name if name.startswith("M_") else "M_" + name
    mat = bpy.data.materials.get(full)
    if mat is not None:
        return mat
    if full in _lib_material_names():
        with bpy.data.libraries.load(str(LIB_MATERIALS), link=False) as (_src, dst):
            dst.materials = [full]
        mat = dst.materials[0] if dst.materials and dst.materials[0] else None
        _drop_empty_library(LIB_MATERIALS)
        if mat is not None:
            return mat
    mat = bpy.data.materials.new(full)
    col = tuple(color)[:3]
    bsdf = _principled(mat)
    if bsdf is None:
        nt = mat.node_tree
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None) or nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    bsdf.inputs["Base Color"].default_value = (*col, 1.0)
    if full in TINTABLE:   # spec 5: colour comes from obj.color via Object Info
        oi = mat.node_tree.nodes.new("ShaderNodeObjectInfo")
        oi.location = (bsdf.location.x - 250, bsdf.location.y)
        mat.node_tree.links.new(oi.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    mat.diffuse_color = (*col, 1.0)
    mat.roughness = roughness
    mat.metallic = metallic
    mat["placeholder"] = True
    return mat


def emissive_material(name, color=(1.0, 0.8, 0.6), strength=10.0):
    """M_Emis_<name>: Emission(color) with strength = strength * LIGHTS_ON (Value node, default 1)."""
    full = name if name.startswith("M_Emis_") else "M_Emis_" + (name[2:] if name.startswith("M_") else name)
    mat = bpy.data.materials.get(full)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(full)
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial"); out.location = (400, 0)
    em = nt.nodes.new("ShaderNodeEmission"); em.location = (200, 0)
    val = nt.nodes.new("ShaderNodeValue"); val.location = (-200, -150)
    val.name = val.label = "LIGHTS_ON"
    val.outputs[0].default_value = 1.0
    mul = nt.nodes.new("ShaderNodeMath"); mul.location = (0, -100)
    mul.operation = "MULTIPLY"; mul.label = "strength x LIGHTS_ON"
    mul.inputs[0].default_value = strength
    nt.links.new(val.outputs[0], mul.inputs[1])
    nt.links.new(mul.outputs[0], em.inputs["Strength"])
    col = tuple(color)[:3]
    em.inputs["Color"].default_value = (*col, 1.0)
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (*col, 1.0)
    return mat


# --------------------------------------------------------------------------- objects


def new_collection(name, parent=None):
    """Get or create collection `name`, linked under `parent` (Collection, name, or scene root)."""
    scene = bpy.context.scene
    if isinstance(parent, str):
        parent = bpy.data.collections.get(parent) or new_collection(parent)
    parent = parent or scene.collection
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
    if coll.name not in parent.children:
        try:
            parent.children.link(coll)
        except RuntimeError:
            pass
    return coll


def link_obj(obj, coll):
    """Link obj to coll exclusively (unlinks it from any other collection)."""
    if coll is None:
        coll = bpy.context.scene.collection
    for c in list(obj.users_collection):
        if c != coll:
            c.objects.unlink(obj)
    if obj.name not in coll.objects:
        coll.objects.link(obj)
    return obj


def apply_scale(obj):
    """Bake object scale into its data (data-level, no operator/UI context needed).
    Children keep their world transform. Shared data is made single-user first."""
    s = Vector(obj.scale)
    if (s - Vector((1, 1, 1))).length < 1e-9:
        return obj
    children = [(c, c.matrix_world.copy()) for c in obj.children]
    S = Matrix.Diagonal((s.x, s.y, s.z, 1.0))
    data = obj.data
    if data is not None and hasattr(data, "transform"):
        if data.users > 1:
            obj.data = data = data.copy()
        data.transform(S)
        if s.x * s.y * s.z < 0 and hasattr(data, "flip_normals"):
            data.flip_normals()
        if hasattr(data, "update"):
            data.update()
    elif obj.type == "EMPTY":
        obj.empty_display_size *= max(abs(s.x), abs(s.y), abs(s.z))
    obj.scale = (1.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    for c, mw in children:
        c.matrix_world = mw
    return obj


def mesh_from_pydata(name, verts, faces, coll=None, smooth=False):
    """New mesh object from vertex/face lists, linked to coll (default: scene root)."""
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.validate(clean_customdata=False)
    me.update()
    if smooth:
        me.shade_smooth()
    obj = bpy.data.objects.new(name, me)
    link_obj(obj, coll or bpy.context.scene.collection)
    return obj


# --------------------------------------------------------------------------- preview lighting

# Calibrated by rendering an albedo-0.18 cube and reading pixels back (see reports/bootstrap.md).
# sun_energy: Sun lamp irradiance matched to the MULTIPLE_SCATTERING sun disc it replaces.
# Sun colour/energy reproduce the sky model's own disc per RGB channel (measured).
# Exposure: albedo-0.18 grey, sunlit face -> ~0.6 display (sRGB ~150/255) for day/golden;
# dusk (sky only) top face -> ~0.25-0.5 display, bluish.
PRESETS = {
    "day":    dict(bearing=215.0, elev=58.0, sun_energy=161.0, sun_color=(1.0, 0.858, 0.675), exposure=-4.6),
    "golden": dict(bearing=285.0, elev=7.0, sun_energy=89.0, sun_color=(1.0, 0.59, 0.198), exposure=-4.0),
    "dusk":   dict(bearing=295.0, elev=-5.0, sun_energy=0.0, sun_color=(1.0, 0.5, 0.3), exposure=4.5),
}


def setup_preview(time="day", ground=True):
    """Cycles/GPU preview lighting for judging an asset in isolation:
    Sky Texture world (MULTIPLE_SCATTERING, no sun disc) + Sun lamp (0.53 deg) per
    spec 4.8, AgX, calibrated exposure, denoising, optional 400 m grey ground at z=0.
    Re-callable: replaces previous preview lights/world. Objects go to PRV_Preview."""
    if time not in PRESETS:
        raise ValueError(f"time must be one of {list(PRESETS)}")
    p = PRESETS[time]
    scene = bpy.context.scene
    enable_gpu(scene)
    cy = scene.cycles
    cy.samples = 48
    cy.use_adaptive_sampling = True
    cy.use_denoising = True
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
        cy.denoising_use_gpu = (cy.device == "GPU")
    except Exception as e:
        print("[common] denoiser:", e)
    cy.max_bounces = 8
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    cy.blur_glossy = 1.0

    # --- color management
    try:
        scene.view_settings.view_transform = "AgX"
    except TypeError as e:
        print("[common] AgX unavailable:", e)
    try:
        scene.view_settings.look = "None"
    except TypeError:
        pass
    scene.view_settings.exposure = p["exposure"]
    scene.view_settings.gamma = 1.0

    # --- world
    world = bpy.data.worlds.get("PRV_World") or bpy.data.worlds.new("PRV_World")
    scene.world = world
    nt = world.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputWorld"); out.location = (400, 0)
    bg = nt.nodes.new("ShaderNodeBackground"); bg.location = (200, 0)
    sky = nt.nodes.new("ShaderNodeTexSky"); sky.location = (0, 0)
    sky.name = sky.label = "PRV_Sky"
    try:
        sky.sky_type = "MULTIPLE_SCATTERING"
    except TypeError as e:
        print("[common] sky_type:", e)
    sky.sun_disc = False
    sky.sun_elevation = math.radians(p["elev"])
    sky.sun_rotation = math.radians(p["bearing"])   # 5.3: rotation == compass bearing
    sky.altitude = 100.0
    bg.inputs["Strength"].default_value = 1.0
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # --- preview collection (sun + ground), outside any AST_ collection
    coll = new_collection(PREVIEW_COLLECTION)
    sun = bpy.data.objects.get("PRV_Sun")
    if sun is None:
        ld = bpy.data.lights.new("PRV_Sun", "SUN")
        sun = bpy.data.objects.new("PRV_Sun", ld)
    link_obj(sun, coll)
    ld = sun.data
    ld.angle = math.radians(0.53)
    ld.energy = p["sun_energy"]
    ld.color = p["sun_color"]
    d = sun_dir(p["bearing"], p["elev"])
    sun.rotation_mode = "QUATERNION"
    sun.rotation_quaternion = d.to_track_quat("Z", "Y")   # lamp shines along local -Z
    sun.location = d * 50.0
    # below the horizon the lamp would light from underneath: switch it off
    sun.hide_render = p["elev"] <= 0.0
    sun.hide_viewport = sun.hide_render

    g = bpy.data.objects.get("PRV_Ground")
    if ground:
        if g is None:
            h = 200.0
            g = mesh_from_pydata("PRV_Ground", [(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [(0, 1, 2, 3)], coll)
            gm = bpy.data.materials.get("M_PRV_Ground") or bpy.data.materials.new("M_PRV_Ground")
            b = _principled(gm)
            b.inputs["Base Color"].default_value = (0.18, 0.18, 0.18, 1.0)
            b.inputs["Roughness"].default_value = 0.85
            g.data.materials.append(gm)
        g.hide_render = g.hide_viewport = False
    elif g is not None:
        g.hide_render = g.hide_viewport = True
    return sun


def add_camera(name, loc, target, lens=35):
    """Camera at loc looking at target, made the scene camera."""
    scene = bpy.context.scene
    obj = bpy.data.objects.get(name)
    if obj is None or obj.type != "CAMERA":
        cd = bpy.data.cameras.new(name)
        obj = bpy.data.objects.new(name, cd)
        scene.collection.objects.link(obj)
    cd = obj.data
    cd.lens = lens
    cd.clip_start = 0.05
    cd.clip_end = 20000.0
    cd.sensor_width = 36.0
    obj.location = Vector(loc)
    direction = Vector(target) - Vector(loc)
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = obj
    return obj


def render_preview(path, res=(960, 540), samples=48):
    """Render the scene camera to an 8-bit sRGB PNG at path (parent dirs created).
    Returns render time in seconds."""
    import time as _time
    scene = bpy.context.scene
    if scene.camera is None:
        raise RuntimeError("render_preview: no scene camera (use add_camera)")
    if scene.render.engine != "CYCLES" or scene.cycles.device != "GPU":
        enable_gpu(scene)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    r = scene.render
    r.resolution_x, r.resolution_y = int(res[0]), int(res[1])
    r.resolution_percentage = 100
    r.film_transparent = False
    scene.cycles.samples = int(samples)
    ims = r.image_settings
    ims.file_format = "PNG"
    ims.color_mode = "RGB"
    ims.color_depth = "8"
    ims.compression = 15
    try:
        scene.display_settings.display_device = "sRGB"
    except TypeError:
        pass
    r.filepath = str(path)
    t = _time.time()
    bpy.ops.render.render(write_still=True)
    dt = _time.time() - t
    print(f"[common] rendered {path.name} {res[0]}x{res[1]} {samples}spp in {dt:.1f}s")
    return dt


def save_blend(path):
    """Save current file to path (packs generated/dirty images, no .blend1)."""
    _no_backups()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    for img in bpy.data.images:
        if img.name in ("Render Result", "Viewer Node") or img.packed_file:
            continue
        if img.source == "GENERATED" or img.is_dirty:
            try:
                img.pack()
            except Exception as e:
                print("[common] could not pack", img.name, e)
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
    print("[common] saved", path)
    return path


def append_collection(blend_path, coll_name):
    """Append (not link) collection coll_name from blend_path, link it into the
    current scene, and return it (name may get a .001 suffix on clash)."""
    blend_path = str(blend_path)
    with bpy.data.libraries.load(blend_path, link=False) as (src, dst):
        if coll_name not in src.collections:
            raise KeyError(f"{coll_name!r} not in {blend_path}: {list(src.collections)}")
        dst.collections = [coll_name]
    coll = dst.collections[0]
    root = bpy.context.scene.collection
    if coll.name not in root.children:
        root.children.link(coll)
    _drop_empty_library(blend_path)
    return coll


def _drop_empty_library(blend_path):
    """5.3 leaves an empty bpy.data.libraries entry after an *append*; remove it if
    nothing is actually linked from that file."""
    target = os.path.normcase(os.path.abspath(bpy.path.abspath(str(blend_path))))
    for lib in list(bpy.data.libraries):
        if os.path.normcase(os.path.abspath(bpy.path.abspath(lib.filepath))) != target:
            continue
        used = False
        for attr in dir(bpy.data):
            coll = getattr(bpy.data, attr, None)
            if not isinstance(coll, bpy.types.bpy_prop_collection) or attr == "libraries":
                continue
            try:
                if any(getattr(i, "library", None) == lib for i in coll):
                    used = True
                    break
            except Exception:
                continue
        if not used:
            try:
                bpy.data.libraries.remove(lib)
            except Exception as e:
                print("[common] could not remove empty library", lib.name, e)
