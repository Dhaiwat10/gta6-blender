# bootstrap: scripts/common.py

**Status:** working. The smoketest exits 0, renders all three previews and passes the append round-trip.

**Re-run the check:**
`"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_smoketest.py"`
It does both runs: phase 1 builds, renders and saves, then it starts phase 2 itself (a second headless Blender with `-- --append`). It prints `SMOKETEST_OK` and exits non-zero on failure.

## Functions (spec section 5)
- **Paths:** `ROOT ASSETS PREVIEWS TEXTURES SCENE_DIR RENDERS REPORTS` (pathlib, created on import), plus `SCRIPTS` and `LIB_MATERIALS`.
- **Scene:** `reset_scene()` gives an empty file in metres, scale 1, with `save_version=0`. `enable_gpu(scene=None)` returns 'GPU' or 'CPU' and never raises.
- **Maths:** `road_z(x)` takes a float or a numpy array and checks out: 2 / 4.5 / 9 / 4.5 / 2. `smoothstep(t)` is clamped to [0,1]. `sun_dir(b, e)` returns a mathutils Vector.
- **`get_material(name, color, roughness, metallic)`** accepts names with or without `M_`. It looks in this order:
  1. a material already in bpy.data;
  2. an append from `assets/lib_materials.blend`;
  3. a new Principled placeholder with `mat["placeholder"]=True`. The 4 tintable names (`M_Wood_Painted`, `M_Metal_Painted`, `M_Plastic_Tint`, `M_Stucco_Painted`) get Object Info Color wired to Base Color, so `obj.color` works on them now.
- **`emissive_material(name, color, strength)`** makes `M_Emis_<name>`: Value node `LIGHTS_ON` (default 1) x strength, fed to Emission Strength.
- **Objects:** `new_collection(name, parent=None)` gets the collection or creates it. `link_obj(obj, coll)` links exclusively. `apply_scale(obj)` works at data level with no operator: children keep their world transform, shared mesh data is copied first, and negative scale flips normals. `mesh_from_pydata(name, verts, faces, coll=None, smooth=False)`.
- **`setup_preview(time, ground=True)`** can be called again to switch preset. It sets up:
  - Cycles on GPU, 48 spp, adaptive sampling, OIDN running on the GPU;
  - AgX with look None;
  - a Sky world (MULTIPLE_SCATTERING, sun disc off);
  - a 0.53 deg Sun lamp whose colour and energy match the sky model's own sun disc per RGB channel;
  - exposure taken from the calibrated `common.PRESETS`;
  - a 400 m ground plane with albedo 0.18 at z=0.

  Everything goes in collection `PRV_Preview`. For dusk the Sun lamp is hidden, because a sun below the horizon would light objects from underneath, and the scene is lit by the sky only at exposure +4.5.
- **Output:** `add_camera(name, loc, target, lens=35)` creates the camera and makes it active. `render_preview(path, res=(960,540), samples=48)` writes an 8-bit sRGB RGB PNG and returns the render time in seconds. `save_blend(path)` packs generated images, compresses and writes no .blend1. `append_collection(blend_path, coll_name)` appends, links the collection into the scene and returns it.

## Calibration (measured, not guessed)
I rendered an albedo-0.18 grey cube and read the pixels back with numpy.
- **day:** sunlit top face displays at 0.60 sRGB (code ~153), with exposure -4.6.
- **golden:** sun-facing face displays at about (0.62, 0.51, 0.36), with exposure -4.0.
- **dusk:** top face displays at about (0.25, 0.34, 0.52), bluish, with exposure +4.5.

## Render time
- A 960x540, 48 spp preview with denoising takes **about 2.0 s** (day 1.95 s, golden 1.7 s, dusk 1.8 s on an M4 Pro over Metal).
- The very first Metal render on the machine adds a one-off kernel compile of about 90 s.

## Smoketest results (previews/smoketest_{day,golden,dusk}.png, assets/smoketest.blend)
- **day:** shadows fall toward NNE (+X/+Y), and the cube/post/sphere read correctly. The tint post comes out blue from `obj.color`.
- **golden:** long shadow toward ESE, with a warm, low sun.
- **dusk:** blue-hour ambient, and the emissive sphere glows onto the ground.
- **Append:** `AST_smoketest` (with child `LGT_smoketest`) appends into a fresh file. All 3 objects, the materials and `obj.color` survive, and no preview rig or library link leaks in.

## 5.3 gotchas (also added to SCENE_SPEC section 3)
- Dynamic enums introspect as empty or `['NONE']` (engine, view_transform, denoiser, compute_device_type), but valid values assign fine.
- Sky `sun_rotation` is the compass bearing. The `sun_direction` property is ignored by Cycles.
- The MULTIPLE_SCATTERING sky is physically scaled: sun disc ~149 W/m² at 58 deg, and you need exposure around -4.6.
- AgX looks are named 'None' / 'Medium High Contrast' and so on.
- `read_factory_settings` resets preferences, so call `enable_gpu` after reset.
- Append leaves an empty Library datablock (common removes it).
- Blender exits 0 when a `--python` script raises: use `os._exit(1)` in an except block.

## What doesn't work / caveats
- Nothing known to be broken.
- The preview rig (`PRV_*`) is saved inside asset .blend files. Assembly should append only `AST_*` collections.
- At dusk exposure (+4.5), emissive strengths of about 8 or more clip to white. Practical lights should use a strength of about 1-5 for previews.
- Emissive colour is a material parameter, so one material is needed per colour.
- `lib_materials.blend` does not exist yet, so the library-append path was not exercised. It uses the same `libraries.load` code path as `append_collection`, which is tested.
