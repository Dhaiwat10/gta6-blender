# Little Heron Key — scene spec (single source of truth)

An original Florida-Keys-style location built in Blender 5.3 and rendered with Cycles:
a low limestone key, a two-lane overseas highway that climbs onto a concrete bridge across a
turquoise channel, a derelict arched railway viaduct beside it, a bait shop with a dock on the
bay side, palms, mangrove islets, shallow flats and deep water. Fictional place, fictional
names ("Little Heron Key", "Heron Cut", "Heron's Bait & Tackle", mile marker 61). No real
brands, no logos, nothing copied from any game.

This file is the contract between every agent working on the scene. If you need to deviate,
say so in your final report; do not silently change shared numbers.

## 1. Why the scene looks the way it does

The scene is a study of a modern open-world frame, stage by stage. Every stage must have
something in the scene that shows it off:

| Frame stage | What must be visible in this scene |
|---|---|
| Geometry / LOD / tessellation | dense detail near cameras, cheap silhouettes far away, real displacement on sand, rock, waves |
| Direct light + shadows | one sun, contact-hard / distance-soft shadows (sun angular size ~0.53 deg), palm-frond shadow lace on road and sand |
| Textured area lights | at dusk: neon tubes, lit sign boxes, string lights, windows, headlights — emissive meshes and area lights, not point lights |
| Diffuse bounce (GI) | shaded places lit only by bounce: bridge underside lit by water, shop porch, under the tiki hut, coloured walls bleeding onto the ground |
| Glossy reflections | water, wet sand, glass, boat gelcoat, wet asphalt; reflections of things outside the frame |
| Sky, clouds, lit fog | time-of-day sky, big Florida cumulus, humid haze with aerial perspective, light shafts; local lights visible in haze at dusk |
| Water | depth-driven absorption (white sand -> aqua -> turquoise -> deep blue), Fresnel, wave-bent refraction, shoreline foam, wet sand, caustic dapple on the seabed, sun glitter, cloud reflections, boat wake |
| Film treatment | exposure, bloom, mild lens flare, depth of field, vignette, grain, colour grade on a filmic tone map |

Characters (skin, hair) are out of scope.

## 2. Files and conventions

`ROOT` = the directory containing this file. **The path contains spaces — always quote it.**
Never hardcode ROOT in scripts; derive it (`common.ROOT`).

```
ROOT/SCENE_SPEC.md            this file
ROOT/scripts/common.py        shared helpers (see section 5) — import it, do not fork it
ROOT/scripts/build_<name>.py  one generator script per asset; re-running it rebuilds the asset from nothing
ROOT/assets/<name>.blend      output of build_<name>.py
ROOT/assets/lib_materials.blend   shared PBR material library (section 6)
ROOT/assets/lib_props.blend       imported third-party models, normalised
ROOT/previews/<name>_*.png    preview renders of each asset
ROOT/textures/                generated maps (heightmap, masks, baked skies)
ROOT/scene/keys_scene.blend   the assembled master scene
ROOT/renders/                 final stills
ROOT/reports/<name>.md        each agent's short final report
```

Headless Blender (use this for asset work; several agents share this machine):

```
"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_x.py"
```

Machine: MacBook Pro M4 Pro, 24 GB unified memory, Metal GPU, ~40 GB free disk, shared by
several agents at once. So: preview renders at most 960x540 and 64 samples with denoising,
never leave a Blender process running, never render in a loop, no textures above 2k unless
told, keep each asset .blend under ~150 MB, do not write `.blend1` backups
(`bpy.context.preferences.filepaths.save_version = 0`).

Units: metres, Blender default (unit scale 1). **+X = east, +Y = north, +Z = up, sea level
z = 0.** Angles in this file are compass bearings (0 = north = +Y, 90 = east = +X).

Naming: objects `PascalCase_With_Underscores`, materials `M_*`, node groups `NG_*`,
collections `AST_<asset>` for an asset's root collection, lights in a child collection
`LGT_<asset>`, cameras `CAM_*`. Apply scale on every mesh (scale 1,1,1) — shared materials
use object-space box projection in metres and break on scaled objects.

Reusable assets (shop, palm, boat, pole, prop): origin at the centre of the ground contact,
z = 0 at ground/waterline, long axis along +X, "front" facing +Y, one root Empty or a single
collection so it can be instanced. Layout-bound structures (terrain, water, road, bridges)
are built directly in world coordinates.

## 3. Blender 5.3 notes

Your API memory is probably from 3.x/4.x. Blender 5.3 differs. When something raises, do not
guess twice — introspect: `dir(x)`, `x.bl_rna.properties.keys()`,
`[i.identifier for i in T.bl_rna.properties['p'].enum_items]`, `node.inputs.keys()`.
Never drop a feature because of an API error; find the 5.3 way.

Known so far (verified headless on this machine):
- Cycles device: `prefs.compute_device_type = 'METAL'`, device `Apple M4 Pro (GPU - 16 cores)`. `common.enable_gpu()` does it.
- Sky Texture `sky_type` enum: `SINGLE_SCATTERING`, `MULTIPLE_SCATTERING`, `PREETHAM`, `HOSEK_WILKIE` (no `NISHITA`).
- `scene.node_tree` does not exist. `scene.compositing_node_group` exists but warns it is deprecated for 6.0 — introspect `bpy.types.Scene` for the current compositor API before building compositor nodes.
- `World.use_nodes` / `Material.use_nodes` are deprecated (node trees always exist).
- Principled BSDF socket names: `Base Color`, `Metallic`, `Roughness`, `IOR`, `Alpha`, `Normal`, `Subsurface Weight`, `Specular IOR Level`, `Transmission Weight`, `Coat Weight`, `Sheen Weight`, `Emission Color`, `Emission Strength` — verify with `bsdf.inputs.keys()`.
- EEVEE engine id is `BLENDER_EEVEE`; Cycles is `CYCLES`.
- `import openvdb` and `numpy` (2.x) work inside Blender's Python. PIL is not installed anywhere; use `bpy.data.images` + numpy for image I/O. `ffmpeg` is at `/opt/homebrew/bin/ffmpeg`.
- View transform enum is dynamic; set `scene.view_settings.view_transform = 'AgX'` inside try/except and print the valid values on failure.
- Find shader nodes by `node.type`, never by display name, except nodes you named yourself.
- Dynamic enums introspect as empty or `['NONE']` (`render.engine` lists only `BLENDER_EEVEE`; `view_transform`, `cycles.denoiser`, Cycles `compute_device_type` list nothing), yet `'CYCLES'`, `'AgX'`, `'OPENIMAGEDENOISE'`, `'METAL'` assign fine. Assign inside try/except and read valid values from the TypeError message.
- Sky Texture `sun_rotation` equals the compass bearing (0 = sun toward +Y, 90 = toward +X). The writable `sun_direction` property is ignored by Cycles; set `sun_rotation`/`sun_elevation`.
- Sky MULTIPLE_SCATTERING at strength 1 is physically scaled: horizontal sky irradiance ~18.6 (sun 58 deg), ~7.5 (7 deg), ~0.09 (-5 deg); the sun disc is ~149 normal irradiance at 58 deg. Exposure is about -4.6 for day, +4.5 for dusk (see `common.PRESETS`).
- AgX looks are `'None'`, `'Very High Contrast'` ... `'Very Low Contrast'` (no `'AgX - Punchy'`).
- `read_factory_settings()` resets preferences too, so call `enable_gpu()` after `reset_scene()`.
- First Metal render on the machine compiles kernels (~90 s, once). After that a 960x540, 48 spp preview takes ~2 s.
- Appending (`libraries.load(link=False)`) leaves an empty entry in `bpy.data.libraries`. `common` removes it.
- Blender exits 0 even when a `--python` script raises. Wrap the script and call `os._exit(1)` on failure (see `build_smoketest.py`).
- New materials already contain Principled BSDF + Material Output.

## 4. World layout (metres)

Highway centreline is the line y = 0, running west -> east. North (+Y) is the calm **bay
side** (shallow flats, mangrove islets, sunset side). South (-Y) is the **ocean side** (beach,
sandbar, deeper blue).

### 4.1 Road profile — `common.road_z(x)`

```
S(t) = smoothstep, clamped to [0,1]
road_z(x) = 2.0 + 2.5*( S((x+60)/80) - S((x-340)/80) ) + 4.5*sin(pi*clamp((x-20)/320,0,1))**2
```
2.0 m on land, 4.5 m at both abutments (x = 20 and x = 340), 9.0 m crest at x = 180.

Road section: asphalt 11.0 m wide on land (|y| <= 5.5): two 3.6 m lanes, double yellow centre
line (two 0.10 m lines, 0.10 m gap), white 0.15 m edge lines at |y| = 3.65, paved shoulders.
Then 2.5 m of crushed-limestone shoulder falling to natural grade. Traffic drives on the
right: eastbound lane is y in [-3.6, 0].

### 4.2 Heron Cut Bridge (new highway bridge)

Deck x = 20 .. 340, 12.0 m wide (|y| <= 6), top surface follows `road_z`. Concrete barriers
0.4 m wide, 0.85 m tall along both edges. Precast segmental box girder ~2.1 m deep. Nine equal
spans of 35.56 m, so 8 piers at x = 20 + 320*k/9 for k = 1..8 (55.6, 91.1, 126.7, 162.2,
197.8, 233.3, 268.9, 304.4); the centre span 162.2 .. 197.8 is the navigation span over the
channel. Each pier: column(s) + cap beam + a large waterline footing
(about 7 x 4.5 m, top at z = +1.0, bottom below the seabed). Abutments with wing walls and
coral-rock riprap at both ends.

### 4.3 Old railway viaduct (derelict, now a fishing pier)

Centreline y = +30, deck top z = 5.2 (flat), 6.0 m wide. Concrete arches every 16 m (clear
span ~13 m, piers ~3 m thick), springline z ~ 0.6, arch crown intrados z ~ 4.0. Runs
x = -10 .. 150 (10 spans), then a **missing section** (x = 150 .. 182, removed so boats can
pass — broken ends, exposed rebar), then x = 182 .. 374 (12 spans, landing on the far key).
The first spans (x = -10 .. ~33) stand on land. The west end at x = -10 is a blunt abutment
with a timber stair down to the ground (z ~ 1.2) toward -X; there is no approach embankment.
West section is the fishing pier (railing, a few lamp posts, benches). East section is
abandoned (shrubs growing on the deck).

### 4.4 Home key (Little Heron Key) shoreline, approximate polygon (x, y)

```
(-700,95) (-420,100) (-260,88) (-150,74) (-70,62) (-20,58) (10,50) (30,36) (40,14)
(36,-8) (18,-26) (-20,-40) (-80,-52) (-180,-62) (-320,-66) (-700,-70)
```
Flat: natural ground z = 0.9 .. 1.5, gentle noise. Ocean-side shore from (-80,-52) to (36,-8)
is a sand beach, slope about 1:12. Bay-side shore west of x = -70 is mangrove fringe on mud.
Bay-side shore x = -62 .. -6 is a vertical bulkhead (seawall) along the straight line
y = 56, top z = 1.1, water in front 1.7 m deep (the boat basin). The dock agent builds the
wall face and cap; the terrain just drops steeply there.

Features:
- **Parking pad** (limestone gravel): x in [-62,-16], y in [9,37], z = 1.5, with an apron to the road.
- **Bait shop**: footprint 14 x 9 m centred (-35, 44), long axis along X, floor z = 1.6, covered porch/deck on the north side reaching the bulkhead.
- **Dock**: main pier from (-30, 56) north to (-30, 92), 2.4 m wide, deck z = 1.2, T-head 14 x 3 m at the end, two finger piers on the east side. Tiki hut on shore at (-52, 51).
- **Boat basin** (dredged): x in [-52,-6], y in [58,102], seabed z = -1.7. **Dredged channel** 9 m wide, z = -2.3, from the basin north-east to (125, 150) then east into the main channel. Dredged cuts read dark blue against the pale flats.
- **Sandbar spit**: from the tip (36,-8) trending east-south-east to (110,-50), 14 m wide, crest z = +0.15 at the root falling to -0.25 at the far end.
- **Stilt houses** (background): around (-165,-34) and (-235,-36), pastel, on the ocean side.

### 4.5 Water depths (seabed z)

- Bay flats (north): -0.4 .. -1.1, pale sand with dark seagrass patches and bright sand holes.
- Main channel (Heron Cut): centred x = 180, runs north-south with a slight curve, ~90 m wide, z = -6.5 at the centre, soft banks.
- Ocean side: -0.8 near shore, -3 by y = -200, -9 by y = -600.
- Beyond the modelled seabed the water is simply deep.

### 4.6 Far key and islets

Far key (road continues at z = 2.0 for x >= 420): tip (332,5); north shore (360,40) (480,75)
(700,90) (1300,100); south shore (350,-25) (450,-55) (700,-65) (1300,-70).
Mangrove islets in the bay, centre and radius: (150,210,32) (285,330,55) (-120,290,28)
(470,240,40) (40,420,60) (-350,380,80) (700,420,120). Mud at z = 0.3, canopy 4 .. 7 m.
Beyond 1.5 km: low silhouette keys to the east and north out to 6 km. Water plane reaches
the horizon (radius >= 40 km).

### 4.7 Utilities

Pole line on the south side: y = -11 on land, poles every 45 m; it crosses the water at
y = -14 on concrete piles every 64 m. Three phase wires on a crossarm, a neutral and a
comms cable below, visible catenary sag.

### 4.8 Sun and time-of-day presets

| preset | sun bearing | elevation | mood |
|---|---|---|---|
| `day` | 215 (SSW) | 58 | hard tropical light, turquoise water at its best |
| `golden` | 285 (WNW) | 7 | sun low over the bay, long shadows, warm haze |
| `dusk` | 295 | -5 | blue hour, orange horizon band, every practical light on |

Sun direction vector for bearing b, elevation e: `(sin b * cos e, cos b * cos e, sin e)`.

### 4.9 Cameras (starting points; refine by eye)

| name | location | look at | lens | intent |
|---|---|---|---|---|
| CAM_A_Aerial | (-185,165,46) | (120,5,2) | 28 | establishing: shop, dock, both bridges receding, flats |
| CAM_C_Sunset | (0,50,1.6) | (-200,105,3) | 50 | golden: palms, dock, tiki silhouettes, sun glitter on the bay |
| CAM_D_Road | (-150,-1.8,3.4) | (150,0,8) | 60 | driver's view climbing toward the bridge crest |
| CAM_E_UnderBridge | (60,-3,0.9) | (300,8,3) | 24 | bounce-lit underside, piers, water |
| CAM_F_Beach | (-10,-38,0.5) | (120,-20,3) | 35 | wet sand, sandbar, piers, leaning palm |
| CAM_G_ShopDusk | (-18,22,1.6) | (-38,44,3) | 35 | dusk: neon, headlights in haze, porch |
| CAM_H_Top | (40,40,230) | straight down | 35 | drone top-down: water colour map, bridge shadows |

## 5. `scripts/common.py` interface

```python
ROOT, ASSETS, PREVIEWS, TEXTURES, SCENE_DIR, RENDERS, REPORTS      # pathlib.Path
reset_scene()                       # empty file, metres, no backups
enable_gpu()                        # Cycles on Metal
road_z(x)                           # float or numpy array
smoothstep(t)
sun_dir(bearing_deg, elev_deg)      # unit vector toward the sun
get_material(name, color=(.5,.5,.5), roughness=.6, metallic=0.0)
    # appends M_<name> from assets/lib_materials.blend if present, otherwise
    # returns/creates a plain placeholder with that name. Always go through this.
emissive_material(name, color, strength)
    # M_Emis_<name>: emission strength = strength * value of a Value node named "LIGHTS_ON"
new_collection(name, parent=None)
link_obj(obj, coll)
apply_scale(obj)
mesh_from_pydata(name, verts, faces, coll=None, smooth=False)
setup_preview(time='day', ground=True)   # sky + sun for that preset, AgX, Cycles preview settings, optional ground plane
add_camera(name, loc, target, lens=35)   # creates camera aimed at target, makes it active
render_preview(path, res=(960,540), samples=48)
save_blend(path)                    # saves, packing generated images
append_collection(blend_path, coll_name)   # returns the appended collection
```

`setup_preview` is only for judging an asset in isolation. The master scene has its own
lighting.

Practical-light convention (lets one switch turn the whole scene's lights on at dusk):
- every emissive material is named `M_Emis_*` and multiplies its strength by a Value node
  named `LIGHTS_ON` (default 1.0 in asset files);
- every light object lives in a collection named `LGT_*`.

Tintable materials (`M_Wood_Painted`, `M_Metal_Painted`, `M_Plastic_Tint`, `M_Stucco_Painted`)
take their colour from the object's `color` (Object Info node). Set `obj.color = (r,g,b,1)`.

## 6. Shared material library (`assets/lib_materials.blend`)

All use object-space box projection at real-world scale (no UVs needed), built from Poly
Haven CC0 PBR sets where a good one exists:

`M_Sand_Beach` `M_Limestone_Gravel` `M_Coral_Rock` `M_Asphalt` `M_Concrete_New`
`M_Concrete_Old` `M_Wood_Dock` `M_Wood_Painted` `M_Wood_Pile` `M_Metal_Corrugated`
`M_Metal_Galvanized` `M_Metal_Rust` `M_Metal_Painted` `M_Plastic_Tint` `M_Rubber`
`M_Glass_Window` `M_Thatch` `M_Rope` `M_Bark_Palm` `M_Fiberglass_White` `M_Chrome`
`M_Stucco_Painted`

Use these names through `common.get_material`. If the library is not there yet you get a
flat placeholder of the same name; assembly swaps in the real one by name. Asset-specific
materials (leaves, water, signage, decals) are yours to author; prefix them `M_`.

## 7. Quality bar

Target is photoreal, shot like a film still — not low-poly, not stylised.
- Real-world dimensions. A door is 2.0 x 0.9 m, a porch post 0.14 m, a dock plank 0.14 m wide with gaps, a barrier 0.85 m tall.
- Nothing perfectly straight, clean or uniform: bevel hard edges, sag roofs slightly, weather the paint, stain the concrete at drips and at the waterline, rust the metal, jitter repeated things.
- Silhouette first, then mid-scale detail (trim, fascia, hardware, joints), then surface.
- Look at your own previews critically, at least three build -> render -> critique rounds. Read the PNG with the Read tool; say what looks fake and fix it.
- Polygon budgets are per brief. Prefer instancing for repeats.

## 7b. Work protocol for headless asset agents

1. Read this whole file, then `scripts/common.py` (read it, do not edit it; if it has a bug,
   work around it locally and say so in your report).
2. **Do not touch the live Blender / Blender MCP tools** unless your brief says you own it.
   Work only through the headless command in section 2. Do not download anything.
3. Write `scripts/build_<name>.py`. It must run from nothing: `common.reset_scene()`, build,
   render previews, `common.save_blend(ASSETS/'<name>.blend')`. Keep generator parameters
   (sizes, counts, seeds, colours) as constants at the top. Use a fixed random seed.
   Split into several modules if it grows past ~800 lines.
4. Previews: `common.setup_preview(...)`, a few `common.add_camera` angles (one overall, the
   rest close enough to judge detail and materials), `common.render_preview` to
   `previews/<name>_<view>.png`. Read them with the Read tool and critique like a supervisor
   who will reject anything that looks like a toy. At least three rounds. Also render one
   `golden` or `dusk` preview if your asset has lights.
5. A run should take well under two minutes; while iterating on one part, add a switch to
   skip the rest. Kill any Blender process you started that hangs. One Blender at a time.
   **Blender slots and devices:** `import common` in a background Blender blocks until one
   of 4 machine-wide slots is free (it prints a "waiting for a free Blender slot" line).
   Every script that runs Blender must import common first. Headless renders run on the
   **CPU** by default: each headless Cycles/Metal process reserves ~5.5 GB of graphics
   memory even for one cube, and a few at once thrashed this 24 GB machine. Never enable
   Metal yourself; go through `common.enable_gpu()`. For a job that truly needs the GPU
   (heavy volumetrics, bakes, finals) prefix the command with `KEYS_GPU=1`; it then waits
   for one exclusive machine-wide GPU lock. Give Blender commands a 600000 ms timeout or
   run them in the background; queueing is not a hang. Never start several Blenders at once.
6. Only write inside `scripts/`, `assets/`, `previews/`, `textures/`, `reports/`, and only
   files that belong to your asset. Never delete or overwrite another agent's files.
7. Before finishing: re-run the full script once from clean, confirm the `.blend` opens
   headless and contains the collections you promise, print total triangle count, write the
   report.

## 8. Final report (write to `reports/<name>.md` and return the same text)

Keep it under 40 lines: what exists (objects, collections, dimensions, tri counts), how to
re-run it, tunable parameters, material names used, what still looks wrong or unfinished,
and any deviation from this spec.
