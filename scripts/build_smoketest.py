"""Smoke test for common.py.

Phase 1 (default): build AST_smoketest, render day/golden/dusk previews, save assets/smoketest.blend,
then launch phase 2 in a second headless Blender.
Phase 2 (`-- --append`): fresh file, append AST_smoketest via common.append_collection, verify.

Run: "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_smoketest.py"
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import subprocess
import bpy
import numpy as np
import common

BLEND = common.ASSETS / "smoketest.blend"
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def build():
    common.reset_scene()
    ast = common.new_collection("AST_smoketest")
    lgt = common.new_collection("LGT_smoketest", ast)  # convention check (empty is fine)

    # 2 m cube, built at half size and scaled x2 to exercise apply_scale
    h = 0.5
    v = [(x, y, z) for z in (0, 2 * h) for y in (-h, h) for x in (-h, h)]
    f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    cube = common.mesh_from_pydata("Smoke_Cube", v, f, ast)
    cube.scale = (2, 2, 2)
    common.apply_scale(cube)
    cube.data.materials.append(common.get_material("Concrete_New", color=(.55, .54, .5), roughness=.8))
    dims = tuple(round(d, 3) for d in cube.dimensions)
    assert dims == (2.0, 2.0, 2.0) and tuple(cube.scale) == (1, 1, 1), (dims, tuple(cube.scale))

    # emissive sphere (UV sphere from pydata)
    import math
    R, nu, nv = 0.6, 32, 16
    verts = [(0, 0, R)] + [(R * math.sin(math.pi * i / nv) * math.cos(2 * math.pi * j / nu),
                            R * math.sin(math.pi * i / nv) * math.sin(2 * math.pi * j / nu),
                            R * math.cos(math.pi * i / nv)) for i in range(1, nv) for j in range(nu)] + [(0, 0, -R)]
    faces = [(0, 1 + (j + 1) % nu, 1 + j) for j in range(nu)]
    for i in range(nv - 2):
        a, b = 1 + i * nu, 1 + (i + 1) * nu
        faces += [(a + j, a + (j + 1) % nu, b + (j + 1) % nu, b + j) for j in range(nu)]
    last = len(verts) - 1
    a = 1 + (nv - 2) * nu
    faces += [(a + j, a + (j + 1) % nu, last) for j in range(nu)]
    sph = common.mesh_from_pydata("Smoke_Lamp", verts, faces, ast, smooth=True)
    sph.location = (2.2, 0.0, R)
    em = common.emissive_material("Smoke_Neon", color=(1.0, 0.25, 0.6), strength=8.0)
    sph.data.materials.append(em)

    # tintable-style object: placeholder M_Metal_Painted, colour via obj.color
    tv = [(x, y, z) for z in (0, 1.2) for y in (-0.3, 0.3) for x in (-0.3, 0.3)]
    post = common.mesh_from_pydata("Smoke_Tint_Post", tv, f, ast)
    post.location = (-0.6, -2.6, 0)
    post.color = (0.1, 0.45, 0.8, 1.0)
    post.data.materials.append(common.get_material("Metal_Painted", color=(.6, .6, .6), roughness=.4))

    # sanity checks on the material helpers
    assert common.get_material("M_Concrete_New") is cube.data.materials[0]
    assert cube.data.materials[0].get("placeholder") is True or common.LIB_MATERIALS.exists()
    assert em.name == "M_Emis_Smoke_Neon" and em.node_tree.nodes["LIGHTS_ON"].label == "LIGHTS_ON"
    assert abs(common.road_z(180.0) - 9.0) < 1e-9 and abs(common.road_z(20.0) - 4.5) < 1e-6
    assert np.allclose(common.road_z(np.array([-200.0, 20.0, 180.0, 340.0, 600.0])), [2, 4.5, 9, 4.5, 2])

    # camera in the south-east so day shadows (toward NNE) and golden shadows (toward ESE) are both visible
    cam = common.add_camera("CAM_Smoke", (9.0, -9.0, 4.5), (0.0, 0.8, 0.6), lens=35)
    times = {}
    for t in ("day", "golden", "dusk"):
        common.setup_preview(t, ground=True)
        times[t] = common.render_preview(common.PREVIEWS / f"smoketest_{t}.png", res=(960, 540), samples=48)
    print("RENDER_TIMES", {k: round(v, 2) for k, v in times.items()})

    # previews: report display-space mean of each image
    for t in times:
        im = bpy.data.images.load(str(common.PREVIEWS / f"smoketest_{t}.png"))
        px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px)
        print("PREVIEW_MEAN", t, np.round(px.reshape(-1, 4)[:, :3].mean(0), 3))
        bpy.data.images.remove(im)

    common.save_blend(BLEND)
    assert BLEND.exists()
    # phase 2 in a second, fresh headless process
    r = subprocess.run([bpy.app.binary_path, "-b", "--factory-startup", "--python", os.path.abspath(__file__),
                        "--", "--append"], capture_output=True, text=True)
    out = [l for l in r.stdout.splitlines() if "APPEND" in l]
    print("\n".join(out))
    if r.returncode != 0 or not any("APPEND_OK" in l for l in out):
        print(r.stdout[-3000:], r.stderr[-3000:])
        raise SystemExit("append round-trip failed")
    print("SMOKETEST_OK")


def append_check():
    common.reset_scene()
    coll = common.append_collection(BLEND, "AST_smoketest")
    names = sorted(o.name for o in coll.all_objects)
    assert coll.name in bpy.context.scene.collection.children, "not linked to scene"
    assert {"Smoke_Cube", "Smoke_Lamp", "Smoke_Tint_Post"} <= set(names), names
    assert "PRV_Sun" not in bpy.data.objects, "preview rig leaked into asset collection"
    assert bpy.data.materials["M_Emis_Smoke_Neon"].node_tree.nodes["LIGHTS_ON"]
    assert not coll.library and not bpy.data.libraries, "collection was linked, not appended"
    post = bpy.data.objects["Smoke_Tint_Post"]
    print("APPEND_OK", coll.name, names, "child colls:", [c.name for c in coll.children],
          "post.color", tuple(round(c, 2) for c in post.color))


try:
    append_check() if "--append" in ARGS else build()
except BaseException as e:
    import traceback
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)   # make Blender exit non-zero on failure (it otherwise exits 0)
