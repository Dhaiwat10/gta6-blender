"""Stand-in scenes for the film/post toolchain (built in memory, never saved as .blend).

    Blender -b --factory-startup --python scripts/film_testscenes.py -- --scene shopdusk|waterday|watergolden|golddock
            [--res 960x540] [--samples 64] [--out renders/film_test]

Renders one multilayer EXR with every breakdown pass (film.enable_passes) to
renders/film_test/<scene>.exr. Everything else (before/after PNGs, breakdown) is done
from that EXR by film_post.py, without re-rendering.
"""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402  (first: machine-wide Blender slot)
import bpy  # noqa: E402
import math  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def arg(name, default=None):
    if name in ARGS:
        return ARGS[ARGS.index(name) + 1]
    return default


def ground_plane(z=0.0, half=400.0, mat="Limestone_Gravel"):
    g = common.mesh_from_pydata("FT_Ground", [(-half, -half, z), (half, -half, z), (half, half, z), (-half, half, z)],
                                [(0, 1, 2, 3)])
    g.data.materials.append(common.get_material(mat, color=(0.55, 0.53, 0.48), roughness=0.9))
    return g


def load_with_retry(blend, coll, tries=6):
    for i in range(tries):
        try:
            return common.append_collection(blend, coll)
        except Exception as e:  # terrain agent may be rewriting the file
            print(f"[film_test] load {coll} from {blend} failed ({e}); retry in 60 s", flush=True)
            time.sleep(60)
    raise RuntimeError(f"could not append {coll}")


def scene_shopdusk():
    import sky
    load_with_retry(common.ASSETS / "shop.blend", "AST_Shop")
    ground_plane(0.0)
    sky.apply_sky("dusk", mode="procedural", haze=True)
    for m in bpy.data.materials:           # practical-light switch on
        if m.name.startswith("M_Emis_") and m.node_tree and "LIGHTS_ON" in m.node_tree.nodes:
            m.node_tree.nodes["LIGHTS_ON"].outputs[0].default_value = 1.0
    cam = common.add_camera("CAM_FilmTest", (7.6, 16.6, 1.8), (-0.6, 4.0, 2.4), 28)
    return "dusk"


def scene_water(time_):
    import sky
    load_with_retry(common.ASSETS / "terrain.blend", "AST_Terrain")
    load_with_retry(common.ASSETS / "terrain.blend", "AST_Water")
    sky.apply_sky(time_, mode="procedural", haze=True)
    if time_ == "golden":
        b = math.radians(285.0)
        loc = (-30.0, 90.0, 2.8)
        tgt = (loc[0] + 200 * math.sin(b), loc[1] + 200 * math.cos(b), 0.5)
        cam = common.add_camera("CAM_FilmTest", loc, tgt, 35)
    else:
        # day: low over the ocean-side shallows looking SSW toward the (high) sun, glitter low in frame
        b = math.radians(215.0)
        loc = (95.0, -20.0, 3.5)
        d = 60.0
        tgt = (loc[0] + d * math.sin(b), loc[1] + d * math.cos(b), loc[2] - d * math.tan(math.radians(15)))
        cam = common.add_camera("CAM_FilmTest", loc, tgt, 20)
    cam.data.clip_end = 100000.0
    return time_


def scene_golddock():
    """Breakdown frame: shop at its world spot + terrain + water, golden sun in frame over the bay."""
    import sky
    load_with_retry(common.ASSETS / "terrain.blend", "AST_Terrain")
    load_with_retry(common.ASSETS / "terrain.blend", "AST_Water")
    shop = load_with_retry(common.ASSETS / "shop.blend", "AST_Shop")
    for ob in shop.all_objects:            # shop-local -> world (-35, 44), pad z 1.40
        if ob.parent is None:
            ob.location = (ob.location.x - 35.0, ob.location.y + 44.0, ob.location.z + 1.40)
    sky.apply_sky("golden", mode="procedural", haze=True)
    b = math.radians(282.0)
    loc = (12.0, 62.0, 2.2)
    tgt = (loc[0] + 200 * math.sin(b), loc[1] + 200 * math.cos(b), 1.2)
    cam = common.add_camera("CAM_FilmTest", loc, tgt, 24)
    cam.data.clip_end = 100000.0
    return "golden"


def main():
    import film
    name = arg("--scene", "shopdusk")
    res = [int(v) for v in arg("--res", "960x540").split("x")]
    samples = int(arg("--samples", "64"))
    out_dir = arg("--out", str(common.RENDERS / "film_test"))
    os.makedirs(out_dir, exist_ok=True)
    common.reset_scene()
    if name == "shopdusk":
        t = scene_shopdusk()
    elif name == "waterday":
        t = scene_water("day")
    elif name == "watergolden":
        t = scene_water("golden")
    elif name == "golddock":
        t = scene_golddock()
    else:
        raise ValueError(name)
    scene = bpy.context.scene
    common.enable_gpu(scene)          # CPU unless KEYS_GPU=1
    cy = scene.cycles
    cy.samples = samples
    cy.use_adaptive_sampling = True
    cy.use_denoising = True
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
    except TypeError as e:
        print(e)
    r = scene.render
    r.resolution_x, r.resolution_y = res
    r.resolution_percentage = 100
    r.use_compositing = False          # raw passes only; the film is applied afterwards
    film.enable_passes(scene, time=t)
    path = os.path.join(out_dir, name + ".exr")
    r.filepath = path
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    dt = time.time() - t0
    sz = os.path.getsize(path) / 1e6
    print(f"[film_test] {name}: {res[0]}x{res[1]} {samples}spp in {dt:.1f}s -> {path} ({sz:.2f} MB)", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
    sys.stdout.flush()
    os._exit(0)
