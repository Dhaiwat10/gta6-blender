"""Atmosphere package builder: cloud VDBs -> assets/sky.blend (AST_Clouds, AST_Haze), previews, bakes.

Run (headless, one Blender at a time):
  B="/Applications/Blender.app/Contents/MacOS/Blender"
  "$B" -b --factory-startup --python "<ROOT>/scripts/build_sky.py"                  # build + save + check
  "$B" -b --factory-startup --python "<ROOT>/scripts/build_sky.py" -- --regen       # also regenerate VDBs
  ... -- --previews [day,golden,dusk] [--modes volumetric,baked,procedural] [--views sun,anti,up] [--res 960x540] [--spp 48]
  Flags combine (e.g. -- --build --check --previews golden --res 480x270); order is fixed.
  ... -- --bake day[,golden,dusk] [--bake-res 4096] [--bake-spp 128]  # sequential -> textures/sky_<time>.exr
  ... -- --thumbs                                  # tonemapped JPEG thumbnails of the bakes
Exits non-zero on failure. Cloud shapes: scripts/cloud_gen.py. Runtime switching: scripts/sky.py.
"""
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Euler, Matrix, Vector  # noqa: E402

import common  # noqa: E402
import cloud_gen  # noqa: E402
import sky  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
BLEND = common.ASSETS / "sky.blend"
SEED = 2026
CLOUD_BASE = 1000.0   # condensation level (m)

# Cloud instances come from cloud_gen.make_layout() (trade-wind streets, ~2000 instances):
# (cloud, x, y, z_base, rot_deg, scale_xy, scale_z). Instances whose bounding sphere comes within
# SUN_MARGIN_DEG of the sun ray (day / golden, from the key scene positions) are dropped.
SUN_MARGIN_DEG = 1.5
SUN_ORIGINS = ((0, 0, 10), (0.0, 50.0, 1.7), (-185, 165, 46), (180, 0, 9), (-150, -1.8, 3.4), (60, -3, 0.9))
CLOUD_BASE = cloud_gen.CLOUD_BASE


def _bound(c):
    nm, x, y, z, rot, sx, sz = c
    sp = cloud_gen.CLOUDS[nm]
    hz = sp["h"] * sz
    return Vector((x, y, z + 0.5 * hz)), 1.15 * max(sp["a"] * sx, sp["b"] * sx, 0.5 * hz) + 60.0


def layout():
    L = cloud_gen.make_layout()
    keep = []
    dropped = 0
    for c in L:
        ctr, rad = _bound(c)
        bad = False
        for tm in ("day", "golden"):
            p = sky.TIMES[tm]
            d = common.sun_dir(p["bearing"], p["elev"])
            for o in SUN_ORIGINS:
                v = ctr - Vector(o)
                t = v.dot(d)
                if t <= 0:
                    continue
                miss = (v - d * t).length
                if miss < rad + t * math.tan(math.radians(SUN_MARGIN_DEG)):
                    bad = True
                    break
            if bad:
                break
        if bad:
            dropped += 1
        else:
            keep.append(c)
    print(f"[build_sky] layout: {len(keep)} cloud instances ({dropped} dropped from the sun cones), stats {cloud_gen.layout_stats(keep)}")
    return keep


PREVIEW_POS = (0.0, 50.0, 1.7)
PREVIEW_LENS = 18.0
PREVIEW_PITCH = 9.0
PREVIEW_SPP = 48
ISLANDS = [(500, 120, 30, 12.0), (2000, 450, 110, 40.0), (5000, 1300, 320, 90.0)]  # dist, length, depth, height (stand-ins, exaggerated)
BAKE_POS = (0.0, 0.0, 10.0)


# --------------------------------------------------------------------------- build
def cloud_objects(coll, mat, L):
    vols = {}
    for nm in sorted({c[0] for c in L}):
        p = sky.CLOUD_DIR / f"{nm}.vdb"
        vol = bpy.data.volumes.get(nm) or bpy.data.volumes.new(nm)
        vol.filepath = bpy.path.relpath(str(p), start=str(common.ASSETS))   # //../textures/clouds/x.vdb
        vol.materials.clear()
        vol.materials.append(mat)
        vol.render.precision = "HALF"
        vol.render.space = "OBJECT"
        vol.display.density = 0.2
        vols[nm] = vol
    objs = []
    for i, (nm, x, y, z, rot, sx, sz) in enumerate(L):
        name = "Cloud_" + "_".join(w.capitalize() for w in nm.split("_")[1:]) + f"_{i + 1:04d}"
        ob = bpy.data.objects.new(name, vols[nm])
        common.link_obj(ob, coll)
        ob.location = (x, y, z)
        ob.rotation_euler = (0.0, 0.0, math.radians(rot))
        ob.scale = (sx, sx, sz)    # volumes: scale is intended (density stays per metre)
        ob["cloud_type"] = nm
        ob.display_type = "BOUNDS"
        objs.append(ob)
    return objs


def build(regen=False):
    t = time.time()
    missing = [n for n in cloud_gen.CLOUDS if not (sky.CLOUD_DIR / f"{n}.vdb").exists()]
    if regen or missing:
        cloud_gen.build(None if regen else missing)
    common.reset_scene()
    scene = bpy.context.scene
    mat = sky.cloud_material()
    clouds = common.new_collection(sky.COLL_CLOUDS)
    cloud_objects(clouds, mat, layout())
    sky.set_haze("day", parent=None)          # AST_Haze at the root of sky.blend
    sky.set_cloud_material("day")
    sky.build_world("day", "procedural")
    common.save_blend(BLEND)
    print(f"[build_sky] built {BLEND.name} in {time.time() - t:.1f}s")


# --------------------------------------------------------------------------- sun clearance
def _load_grids():
    import openvdb as vdb
    out = {}
    for nm in cloud_gen.CLOUDS:
        g = vdb.read(str(sky.CLOUD_DIR / f"{nm}.vdb"), "density")
        lo, hi = g.evalActiveVoxelBoundingBox()
        vs = g.transform.voxelSize()[0]
        out[nm] = (g.getConstAccessor(), np.array(lo), np.array(hi), vs)
    return out


def sun_clearance(times=("day", "golden"), origins=SUN_ORIGINS, L=None):
    """Max cloud density met along rays toward the sun (and a 1 deg ring around it)."""
    grids = _load_grids()
    L = L if L is not None else layout()
    report = {}
    for tm in times:
        p = sky.TIMES[tm]
        worst = 0.0
        for o in origins:
            for ring in [(0, 0)] + [(1.0 * math.cos(a), 1.0 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 8, endpoint=False)]:
                d = common.sun_dir(p["bearing"] + ring[0] / max(math.cos(math.radians(p["elev"])), 0.2), p["elev"] + ring[1])
                for c in L:
                    nm, x, y, z, rot, sx, sz = c
                    ctr, rad = _bound(c)
                    v = ctr - Vector(o)
                    t = v.dot(d)
                    if t <= 0 or (v - d * t).length > rad:
                        continue
                    acc, lo, hi, vs = grids[nm]
                    M = (Matrix.Translation((x, y, z)) @ Euler((0, 0, math.radians(rot))).to_matrix().to_4x4()
                         @ Matrix.Diagonal((sx, sx, sz, 1.0))).inverted()
                    oi = np.array(M @ Vector(o)) / vs
                    di = np.array(M.to_3x3() @ d) / vs
                    with np.errstate(divide="ignore", invalid="ignore"):
                        t1, t2 = (lo - oi) / di, (hi + 1 - oi) / di
                    tmin = np.nanmax(np.minimum(t1, t2)); tmax = np.nanmin(np.maximum(t1, t2))
                    if not (tmax > max(tmin, 0)):
                        continue
                    for tt in np.arange(max(tmin, 0), tmax, 0.5 / np.linalg.norm(di)):
                        q = oi + di * tt
                        worst = max(worst, acc.getValue(tuple(int(round(cc)) for cc in q)))
        report[tm] = worst
        print(f"[build_sky] sun clearance {tm}: max density on sun rays (+-1 deg) = {worst:.4f}")
    return report


# --------------------------------------------------------------------------- previews
def preview_props(view_bearings):
    coll = common.new_collection(common.PREVIEW_COLLECTION)
    sea = bpy.data.objects.get("PRV_Sea")
    if sea is None:
        n, R = 64, 40000.0
        verts = [(0, 0, 0)] + [(R * math.cos(2 * math.pi * i / n), R * math.sin(2 * math.pi * i / n), 0) for i in range(n)]
        faces = [(0, 1 + i, 1 + (i + 1) % n) for i in range(n)]
        sea = common.mesh_from_pydata("PRV_Sea", verts, faces, coll)
        m = bpy.data.materials.new("M_PRV_Sea")
        nt = m.node_tree
        bsdf = next(nd for nd in nt.nodes if nd.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (0.01, 0.035, 0.045, 1)
        bsdf.inputs["Roughness"].default_value = 0.04
        bsdf.inputs["IOR"].default_value = 1.33
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (0.35, 0.6, 1.0)
        nz = nt.nodes.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 1.0
        nz.inputs["Detail"].default_value = 6.0
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.12
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
        nt.links.new(nz.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        sea.data.materials.append(m)
    im = bpy.data.materials.get("M_PRV_Island") or bpy.data.materials.new("M_PRV_Island")
    b = next(nd for nd in im.node_tree.nodes if nd.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (0.025, 0.035, 0.022, 1)
    b.inputs["Roughness"].default_value = 0.9
    f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    cm = bpy.data.materials.get("M_PRV_Card") or bpy.data.materials.new("M_PRV_Card")
    bc = next(nd for nd in cm.node_tree.nodes if nd.type == "BSDF_PRINCIPLED")
    bc.inputs["Base Color"].default_value = (0.8, 0.8, 0.8, 1)
    bc.inputs["Roughness"].default_value = 0.9
    for vb in view_bearings:
        # white 1.2 m cube 14 m ahead, 4 m right: lit / shadow ratio check
        name = f"PRV_Card_{int(vb)}"
        if not bpy.data.objects.get(name):
            b0 = math.radians(vb)
            fwd = Vector((math.sin(b0), math.cos(b0), 0)); side = Vector((fwd.y, -fwd.x, 0))
            c = Vector(PREVIEW_POS) * Vector((1, 1, 0)) + fwd * 14 + side * 4
            v = [tuple(c + Vector((sx * 0.6, sy * 0.6, z))) for z in (0, 1.2) for sy in (-1, 1) for sx in (-1, 1)]
            ob = common.mesh_from_pydata(name, v, f, coll)
            ob.data.materials.append(cm)
        for k, (dist, L, D, H) in enumerate(ISLANDS):
            name = f"PRV_Island_{int(vb)}_{dist}"
            if bpy.data.objects.get(name):
                continue
            brg = math.radians(vb + (-16, 2, 14)[k])
            c = Vector((math.sin(brg) * dist, PREVIEW_POS[1] + math.cos(brg) * dist, 0))
            fwd = Vector((math.sin(brg), math.cos(brg), 0))
            side = Vector((fwd.y, -fwd.x, 0))
            v = [tuple(c + side * sx * L / 2 + fwd * sy * D / 2 + Vector((0, 0, z))) for z in (-1, H) for sy in (-1, 1) for sx in (-1, 1)]
            ob = common.mesh_from_pydata(name, v, f, coll)
            ob.data.materials.append(im)
    return coll


def _look_cam(name, bearing, pitch):
    b, e = math.radians(bearing), math.radians(pitch)
    tgt = Vector(PREVIEW_POS) + Vector((math.sin(b) * math.cos(e), math.cos(b) * math.cos(e), math.sin(e))) * 1000
    cam = common.add_camera(name, PREVIEW_POS, tgt, lens=PREVIEW_LENS)
    cam.data.type = "PERSP"
    cam.data.clip_end = 100000.0
    return cam


def _up_cam():
    cam = common.add_camera("CAM_SkyUp", PREVIEW_POS, (0, 50, 100), lens=10)
    cam.data.type = "PANO"
    sky._set_enum(cam.data, "panorama_type", "FISHEYE_EQUISOLID")
    cam.data.fisheye_fov = math.radians(180)
    cam.data.fisheye_lens = 7.0
    cam.data.sensor_width = 36.0
    cam.data.sensor_fit = "VERTICAL"
    cam.data.clip_end = 100000.0
    cam.rotation_euler = (math.pi, 0.0, math.pi)   # image up = north, east on the left (seen from below)
    return cam


def previews(times, modes, views, res=(960, 540), spp=PREVIEW_SPP, suffix=""):
    common.reset_scene()
    times_used = {}
    for tm in times:
        p = sky.TIMES[tm]
        preview_props([p["bearing"], p["bearing"] + 180])
        for mode in modes:
            sky.apply_sky(tm, mode)
            for v in views:
                if v == "up":
                    _up_cam()
                else:
                    brg = p["bearing"] + (0 if v == "sun" else 180)
                    _look_cam(f"CAM_Sky_{v}", brg, PREVIEW_PITCH)
                path = common.PREVIEWS / f"sky_{tm}_{mode}_{v}{suffix}.png"
                dt = common.render_preview(path, res=res, samples=spp)
                times_used[(tm, mode, v)] = dt
                print(f"[build_sky] PREVIEW {tm} {mode} {v}: {dt:.1f}s")
    return times_used


# --------------------------------------------------------------------------- bake
BAKE_STEP_RATE = 2.0    # coarser ray-march steps for the dome bake (~1.6x faster, no visible change at 4K)


def bake(tm, res=4096, spp=24):
    """Equirect 360 panorama of sky + clouds (+ cirrus), no haze/ground/sun disc, from BAKE_POS.
    Camera looks along +X so the image matches Blender's Environment Texture convention."""
    common.reset_scene()
    scene = bpy.context.scene
    sky.apply_sky(tm, "volumetric", haze=False, sun_disc=False)
    cd = bpy.data.cameras.new("CAM_Bake")
    cam = bpy.data.objects.new("CAM_Bake", cd)
    scene.collection.objects.link(cam)
    cd.type = "PANO"
    sky._set_enum(cd, "panorama_type", "EQUIRECTANGULAR")
    cd.clip_end = 200000.0
    cam.location = BAKE_POS
    cam.rotation_euler = Vector((1, 0, 0)).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = res, res // 2, 100
    r.film_transparent = False
    cy = scene.cycles
    cy.samples = spp
    cy.volume_step_rate = BAKE_STEP_RATE
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.01
    cy.use_denoising = True
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
        cy.denoising_use_gpu = True
    except Exception as e:
        print("[build_sky] denoiser", e)
    cy.use_auto_tile = True
    cy.tile_size = 2048
    ims = r.image_settings
    ims.file_format = "OPEN_EXR"
    ims.color_mode = "RGB"
    ims.color_depth = "16"
    ims.exr_codec = "ZIP"
    path = common.TEXTURES / f"sky_{tm}.exr"
    r.filepath = str(path)
    t = time.time()
    bpy.ops.render.render(write_still=True)
    dt = time.time() - t
    print(f"[build_sky] BAKE {tm} {res}x{res // 2} {spp}spp in {dt:.1f}s -> {path}")
    return dt


def thumbs(times=("day", "golden", "dusk"), w=1024):
    """Tonemapped (AgX + preset exposure) JPEG thumbnails of the baked domes."""
    common.reset_scene()
    scene = bpy.context.scene
    for tm in times:
        path = common.TEXTURES / f"sky_{tm}.exr"
        if not path.exists():
            continue
        img = bpy.data.images.load(str(path))
        W, H = img.size
        px = np.array(img.pixels[:], np.float32).reshape(H, W, 4)
        # orientation check: brightest sky column just above the horizon vs. the sun bearing
        p = sky.TIMES[tm]
        row = int(H * (0.5 + max(p["elev"], 2.0) / 180.0))
        lum = px[row - 2:row + 3, :, :3].mean((0, 2))
        u = (np.argmax(lum) + 0.5) / W
        brg = ((u - 0.25) * 360.0) % 360.0
        print(f"[build_sky] {tm}: glow peak at bearing {brg:.1f} (sun {p['bearing']})")
        img.scale(w, w // 2)
        scene.view_settings.view_transform = "AgX"
        sky._set_enum(scene.view_settings, "look", p["look"])
        scene.view_settings.exposure = p["exposure"]
        scene.render.image_settings.file_format = "JPEG"
        scene.render.image_settings.quality = 90
        out = common.PREVIEWS / f"sky_{tm}_pano_thumb.jpg"
        img.save_render(str(out), scene=scene)
        print("[build_sky] thumb", out)



# --------------------------------------------------------------------------- HDRI calibration
def measure_hdri(times=("day", "golden", "dusk")):
    """Measure each Poly Haven sky (textures/hdri_info.json): split it into a clamped sky and the
    sun peak above the clamp, integrate both (RGB, W/m^2 in HDRI units x suggested strength), and
    print the numbers that go into sky.HDRI. Lit/shadow ratio is for a white card facing the sun."""
    import json
    info = json.load(open(common.TEXTURES / "hdri_info.json"))
    out = {}
    for tm in times:
        h = info[tm]
        img = bpy.data.images.load(str(common.ROOT / h["file"]))
        W, H = img.size
        px = np.array(img.pixels[:], np.float32).reshape(H, W, 4)[..., :3]
        # downsample 2x for speed (keeps the sun region resolved at 4k -> 2k)
        px = px.reshape(H // 2, 2, W // 2, 2, 3).mean((1, 3))
        H2, W2 = px.shape[:2]
        v = (np.arange(H2) + 0.5) / H2
        u = (np.arange(W2) + 0.5) / W2
        el = (v - 0.5) * math.pi
        az = u * 2 * math.pi          # image azimuth, rotation does not matter for integrals
        dOm = (2 * math.pi / W2) * (math.pi / H2) * np.cos(el)[:, None]
        dx = np.cos(el)[:, None] * np.cos(az)[None, :]
        dy = np.cos(el)[:, None] * np.sin(az)[None, :]
        dz = np.sin(el)[:, None] * np.ones((1, W2))
        se = math.radians(h["sun_elevation_deg"]); sa = h["sun_u"] * 2 * math.pi
        s = np.array([math.cos(se) * math.cos(sa), math.cos(se) * math.sin(sa), math.sin(se)])
        cosang = dx * s[0] + dy * s[1] + dz * s[2]
        lum = px @ np.array([0.2126, 0.7152, 0.0722], np.float32)
        near = cosang > math.cos(math.radians(4.0))
        up = dz > 0
        clamp = float(np.percentile(lum[up & ~near], 99.95)) * 1.5
        clamp = max(clamp, float(lum[up & ~near].max()))
        k = np.minimum(1.0, clamp / np.maximum(lum, 1e-9))[..., None]
        sky = px * k
        sun = px - sky
        st = h["suggested_strength"]
        E_sun_n = (sun * (np.maximum(cosang, 0) * dOm)[..., None]).sum((0, 1)) * st
        E_sky_h = (sky * (np.maximum(dz, 0) * up * dOm)[..., None]).sum((0, 1)) * st
        E_card_sky = (sky * (np.maximum(cosang, 0) * up * dOm)[..., None]).sum((0, 1)) * st
        Ls = float(E_sun_n @ np.array([0.2126, 0.7152, 0.0722]))
        Lc = float(E_card_sky @ np.array([0.2126, 0.7152, 0.0722]))
        Lh = float(E_sky_h @ np.array([0.2126, 0.7152, 0.0722]))
        stops = math.log2((Ls + Lc) / max(Lc, 1e-9))
        col = E_sun_n / max(E_sun_n.max(), 1e-9)
        out[tm] = dict(clamp=clamp, sun_irr=Ls, sun_color=tuple(round(float(c), 3) for c in col), sky_irr_h=Lh, card_sky=Lc, stops=stops)
        print(f"[build_sky] HDRI {tm}: clamp {clamp:.1f}  sun normal irradiance {Ls:.2f} colour {out[tm]['sun_color']}  "
              f"sky horiz {Lh:.3f}  card-in-shadow {Lc:.3f}  lit/shadow {stops:.2f} stops  peak {lum.max():.0f}")
        bpy.data.images.remove(img)
    return out

def _agx_curve():
    """Display value (sRGB-encoded 0..1) of emission patches through the current view transform/look, EV 0."""
    common.reset_scene()
    scene = bpy.context.scene
    sky.apply_sky("day", "hdri", haze=False, sun_disc=False)
    scene.view_settings.exposure = 0.0
    w = bpy.data.worlds.new("W_Black")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.0
    scene.world = w
    for ob in list(bpy.data.objects):
        if ob.type == "LIGHT":
            ob.hide_render = True
    vals = [2.0 ** (k / 2.0) for k in range(-12, 9)]
    for i, v in enumerate(vals):
        bpy.ops.mesh.primitive_plane_add(size=0.9, location=(i, 0, 0))
        ob = bpy.context.object
        m = bpy.data.materials.new(f"E{i}")
        m.use_nodes = True
        nt = m.node_tree
        for n in list(nt.nodes):
            if n.type != "OUTPUT_MATERIAL":
                nt.nodes.remove(n)
        e = nt.nodes.new("ShaderNodeEmission")
        e.inputs["Strength"].default_value = v
        nt.links.new(e.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
        ob.data.materials.append(m)
    cd = bpy.data.cameras.new("CAM_Cal")
    cd.type = "ORTHO"
    cd.ortho_scale = len(vals)
    cam = bpy.data.objects.new("CAM_Cal", cd)
    scene.collection.objects.link(cam)
    cam.location = ((len(vals) - 1) / 2, 0, 10)
    scene.camera = cam
    r = scene.render
    r.resolution_x, r.resolution_y = len(vals) * 20, 20
    scene.cycles.samples = 4
    r.image_settings.file_format = "PNG"
    r.image_settings.color_depth = "16"
    path = str(common.PREVIEWS / "_calib_agx.png")
    r.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path)
    W, H = img.size
    px = np.array(img.pixels[:], np.float32).reshape(H, W, 4)
    lin = np.array([float(px[H // 2, i * 20 + 10, 1]) for i in range(len(vals))])   # 16-bit PNG loads linearised
    disp = np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * np.power(np.maximum(lin, 0), 1 / 2.4) - 0.055)
    bpy.data.images.remove(img)
    os.remove(path)
    return np.array(vals), np.array(disp)


def calibrate(pairs=(("day", "hdri"), ("golden", "hdri"), ("golden", "procedural")), target_display=0.87, card_albedo=0.8):
    """Horizontal 0.8 cards in sun / in a far sun-only shadow under the hdri world + Sun_Key; prints
    lit/shadow ratio, sunlit card luminance and the exposure that puts it at target_display."""
    lv, dv = _agx_curve()
    print("[build_sky] AgX curve (linear -> display): " + ", ".join(f"{a:.3g}->{b:.3f}" for a, b in zip(lv, dv)))
    lt = float(np.exp(np.interp(target_display, dv, np.log(lv))))
    res = {}
    for tm, mode in pairs:
        common.reset_scene()
        scene = bpy.context.scene
        r0 = sky.apply_sky(tm, mode, haze=False, sun_disc=False)
        if mode == "hdri":
            h = sky.hdri_info(tm)
            d = common.sun_dir(h["target_bearing_deg"], h["sun_elevation_deg"])
        else:
            d = common.sun_dir(sky.TIMES[tm]["bearing"], sky.TIMES[tm]["elev"])
        print(f"[build_sky] CALIB {tm}/{mode}: Sun_Key energy {r0['sun'].data.energy:.1f} hidden {r0['sun'].hide_render}")
        mat = bpy.data.materials.new("M_Card")
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (card_albedo, card_albedo, card_albedo, 1)
        bsdf.inputs["Roughness"].default_value = 1.0
        for x in (0.0, 10.0):
            bpy.ops.mesh.primitive_plane_add(size=1.0, location=(x, 0, 0))
            bpy.context.object.data.materials.append(mat)
        bpy.ops.mesh.primitive_plane_add(size=3.0, location=Vector((10, 0, 0)) + d * 30.0)
        blk = bpy.context.object
        blk.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
        for a in ("visible_camera", "visible_diffuse", "visible_glossy", "visible_transmission"):
            setattr(blk, a, False)
        cd = bpy.data.cameras.new("CAM_Cal")
        cd.type = "ORTHO"
        cd.ortho_scale = 24.0
        cam = bpy.data.objects.new("CAM_Cal", cd)
        scene.collection.objects.link(cam)
        cam.location = (5, 0, 50)
        scene.camera = cam
        r = scene.render
        r.resolution_x, r.resolution_y = 480, 120
        scene.cycles.samples = 256
        scene.cycles.use_denoising = False
        r.image_settings.file_format = "OPEN_EXR"
        path = str(common.PREVIEWS / f"_calib_{tm}.exr")
        r.filepath = path
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(path)
        W, H = img.size
        px = np.array(img.pixels[:], np.float32).reshape(H, W, 4)[..., :3]
        lum = px @ np.array([0.2126, 0.7152, 0.0722], np.float32)
        lit = float(lum[H // 2 - 5:H // 2 + 5, 135:145].mean())
        sh = float(lum[H // 2 - 5:H // 2 + 5, 335:345].mean())
        bpy.data.images.remove(img)
        os.remove(path)
        ev = math.log2(lt / lit)
        cur = sky.exposure(tm, mode)
        disp = float(np.interp(math.log(lit * 2 ** cur), np.log(lv), dv))
        res[(tm, mode)] = dict(lit=lit, shadow=sh, ratio=lit / sh, exposure=ev, display=disp)
        print(f"[build_sky] CALIB {tm}/{mode}: sunlit card {lit:.3f}  shadow card {sh:.3f}  lit/shadow {lit / sh:.2f}:1  "
              f"exposure for {target_display} display = {ev:+.2f}; at current {cur:+.2f} the sunlit card shows {disp:.3f}")
    return res


# --------------------------------------------------------------------------- main
def _arg(name, default=None):
    if name in ARGS:
        i = ARGS.index(name)
        if i + 1 < len(ARGS) and not ARGS[i + 1].startswith("--"):
            return ARGS[i + 1]
        return True
    return default


def main():
    """Steps run in this order, each only if requested; with no step flags: build + check."""
    ovr = os.environ.get("SKY_OVR")       # tuning only: JSON {time: {key: value}} merged into sky.TIMES
    if ovr:
        import json
        for tm, d in json.loads(ovr).items():
            sky.TIMES[tm].update({k: tuple(v) if isinstance(v, list) else v for k, v in d.items()})
        print(f"[build_sky] SKY_OVR {ovr}")
    actions = [f for f in ("--measure-hdri", "--calibrate", "--build", "--check", "--previews", "--bake", "--thumbs") if f in ARGS]
    if not actions:
        actions = ["--build", "--check"]
    if "--measure-hdri" in actions:
        measure_hdri()
    if "--calibrate" in actions:
        v = _arg("--calibrate")
        calibrate(tuple(tuple(x.split(":")) for x in v.split(",")) if isinstance(v, str) else
                  (("day", "hdri"), ("golden", "hdri"), ("golden", "procedural")))
    if "--build" in actions:
        build(regen=bool(_arg("--regen")))
    if "--check" in actions:
        sun_clearance()
    if "--previews" in actions:
        v = _arg("--previews")
        times = v.split(",") if isinstance(v, str) else list(sky.TIMES)
        modes = _arg("--modes", "volumetric,baked").split(",")
        views = _arg("--views", "sun,anti,up").split(",")
        res = tuple(int(x) for x in _arg("--res", "960x540").split("x"))
        previews(times, modes, views, res, int(_arg("--spp", PREVIEW_SPP)), _arg("--suffix", ""))
    if "--bake" in actions:
        for tm in _arg("--bake").split(","):      # strictly one after another
            bake(tm, int(_arg("--bake-res", 4096)), int(_arg("--bake-spp", 24)))
    if "--thumbs" in actions:
        thumbs()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
