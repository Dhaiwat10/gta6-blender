# Little Heron Key (Key Lento Study) — Scene Specification

Master technical specification for **Little Heron Key**, a partial procedural recreation of **Key Lento** from **GTA VI**, built in Blender 5.3 and rendered with Cycles. The location comprises two low limestone keys linked by a concrete highway bridge and a derelict arched railway viaduct, with a bait shop and timber pier on the bay side, stilt houses, palms, mangrove islets, shallow seagrass flats, and a deep tidal channel.

In-scene signage uses original fictional names (`Little Heron Key`, `Heron Cut`, `Heron's Bait & Tackle`, Mile Marker 61). Shared dimensions, coordinates, naming rules, and material keys in this document act as the contract across every generator and assembly script.

## 1. Frame Breakdown Targets

Each stage of the rendering study maps to concrete scene features designed to exercise it:

| Stage | Target scene elements |
|---|---|
| Geometry & LOD | High-density detail near cameras, simplified horizon silhouettes, displaced sand, rock, and water meshes |
| Direct light & shadows | Single analytical sun lamp (~0.53°–0.55° angular diameter), crisp contact shadows softening over distance, palm-frond shadow patterns on asphalt and sand |
| Practical area lights | Emissive neon tubes, sign boxes, string bulbs, lit windows, and area fixtures active at dusk |
| Diffuse GI | Shaded areas lit purely by bounce: concrete bridge soffit lit by turquoise channel water, bait-shop porch ceiling, under-tiki shade, painted-wall color bleed |
| Glossy reflections | Water surface, wet sand, window glass, fiberglass gelcoat, damp asphalt, and off-screen reflections |
| Sky, clouds & haze | Time-of-day sky domes/gradients, thin volumetric coastal haze for aerial perspective, dusk light scatter |
| Water | Depth-based volume absorption (white sand → aqua → turquoise → deep blue), Fresnel, IOR 1.33 refraction, shoreline foam, wet sand, seabed caustics, sun glitter, boat wake |
| Film treatment | Scene-linear exposure trim, bloom, subtle flare, depth of field, halation, vignette, grain, and color grade before AgX tone mapping |

Characters (skin, hair, crowds) are out of scope.

## 2. Directory Layout & Conventions

`ROOT` is the repository root containing this file. Scripts derive it via `common.ROOT` rather than hardcoding paths.

```text
ROOT/SCENE_SPEC.md                Master scene specification
ROOT/scripts/common.py            Shared Blender utilities (see Section 5)
ROOT/scripts/build_<name>.py      Standalone generator script per asset
ROOT/assets/<name>.blend          Generated asset library
ROOT/assets/lib_materials.blend   Shared box-projected PBR material library (Section 6)
ROOT/assets/lib_props.blend       Normalized CC0 Poly Haven prop library
ROOT/previews/<name>_*.png        Isolated asset preview renders
ROOT/textures/                    Heightmaps, land-cover masks, wave slopes, skies
ROOT/scene/keys_scene.blend       Assembled master scene
ROOT/renders/                     Rendered EXRs, final stills, and film frames
ROOT/reports/<name>.md            Per-asset build notes and caveats
```

### Headless Blender Invocation

```bash
"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_<name>.py"
```

### Coordinates, Units & Naming

- **Units:** Meters, Blender default unit scale (`1.0`).
- **Axes:** `+X` = east, `+Y` = north, `+Z` = up, sea level `z = 0`.
- **Bearings:** Compass degrees (`0°` = north `+Y`, `90°` = east `+X`).
- **Naming:**
  - Objects: `PascalCase_With_Underscores`
  - Materials: `M_*` (emissives: `M_Emis_*`)
  - Node groups: `NG_*`
  - Asset root collections: `AST_<asset>`
  - Light child collections: `LGT_<asset>`
  - Cameras: `CAM_*`
- **Transforms:** Apply scale `(1, 1, 1)` on every mesh so object-space box-projected materials maintain real-world scale.
- **Asset origins:** Reusable assets (shop, palms, boats, poles, props) place origin at ground/waterline center (`z = 0`), long axis along `+X`, front facing `+Y`, grouped under one root Empty or collection for instancing. Site-specific structures (terrain, water, highway, bridges) are authored directly in world coordinates.
- **File hygiene:** Disable `.blend1` backups (`save_version = 0`), cap textures at 2K unless required, and keep individual asset `.blend` files under ~150 MB.

### Execution & Hardware Limits

Reference workstation: MacBook Pro (Apple M4 Pro, 16-core Metal GPU, 24 GB unified memory).

- Importing `common` in headless Blender acquires one of four machine-wide slot locks.
- Headless renders default to CPU because each Metal context reserves ~5.5 GB of graphics memory. For heavy GPU renders, bakes, or finals, prefix commands with `KEYS_GPU=1` to acquire the exclusive GPU lock via `common.enable_gpu()`.
- Keep isolated asset previews at `960×540`, `48–64` samples with denoising.

## 3. Blender 5.3 API Notes

Verified behavior on Blender 5.3 (macOS Metal / Linux OptiX):

- **Cycles backend:** `prefs.compute_device_type = 'METAL'` (`Apple M4 Pro (GPU - 16 cores)`) via `common.enable_gpu()`. First Metal kernel compile takes ~90 s once; subsequent `960×540` 48 spp previews finish in ~2 s.
- **Sky Texture:** `sky_type` supports `SINGLE_SCATTERING`, `MULTIPLE_SCATTERING`, `PREETHAM`, `HOSEK_WILKIE` (no `NISHITA`). `sun_rotation` follows compass bearing (`0` = `+Y`, `90` = `+X`); `sun_direction` is ignored by Cycles.
- **Sky irradiance:** `MULTIPLE_SCATTERING` at strength `1.0` produces ~18.6 horizontal irradiance at 58° elevation (~149 normal sun disc), ~7.5 at 7°, and ~0.09 at −5°. Calibrated exposures are roughly `−4.6` (day) and `+4.5` (dusk); see `common.PRESETS`.
- **Compositor:** `scene.node_tree` has been removed. Check `bpy.types.Scene` / `scene.compositing_node_group` when scripting compositor graphs.
- **Deprecated flags:** `World.use_nodes` and `Material.use_nodes` are deprecated; node trees always exist, and new materials initialize with `Principled BSDF` + `Material Output`.
- **Principled BSDF sockets:** `Base Color`, `Metallic`, `Roughness`, `IOR`, `Alpha`, `Normal`, `Subsurface Weight`, `Specular IOR Level`, `Transmission Weight`, `Coat Weight`, `Sheen Weight`, `Emission Color`, `Emission Strength`.
- **Engine IDs & dynamic enums:** EEVEE is `BLENDER_EEVEE`; Cycles is `CYCLES`. Several dynamic enums (`render.engine`, `view_transform`, `cycles.denoiser`, `compute_device_type`) introspect as empty or `['NONE']` even though `'CYCLES'`, `'AgX'`, `'OPENIMAGEDENOISE'`, and `'METAL'` assign cleanly. Look up shader nodes by `node.type` rather than localized display name.
- **AgX looks:** `'None'`, `'Very High Contrast'` through `'Very Low Contrast'` (no `'AgX - Punchy'`).
- **Python environment:** `openvdb` and `numpy` 2.x are bundled in Blender's Python; `PIL` is not installed (use `bpy.data.images` + `numpy`). `ffmpeg` is expected at `/opt/homebrew/bin/ffmpeg`.
- **Factory reset & exit codes:** `read_factory_settings()` resets preferences, so call `common.enable_gpu()` after `reset_scene()`. Appending with `libraries.load(link=False)` leaves an empty library datablock that `common` strips. Because headless Blender exits `0` on unhandled Python exceptions, scripts should trap errors and call `os._exit(1)`.

## 4. World Layout (Meters)

The highway centerline runs west to east along `y = 0`. North (`+Y`) is the calm **bay side** (seagrass flats, mangrove islets, sunset view). South (`-Y`) is the **ocean side** (sand beach, sandbar spit, open water).

### 4.1 Road Profile — `common.road_z(x)`

```text
S(t)      = smoothstep(clamp(t, 0, 1))
road_z(x) = 2.0 + 2.5 * (S((x + 60) / 80) - S((x - 340) / 80)) + 4.5 * sin(pi * clamp((x - 20) / 320, 0, 1))**2
```

- Elevation: `2.0 m` on land, `4.5 m` at both bridge abutments (`x = 20` and `x = 340`), `9.0 m` crest at `x = 180`.
- Cross-section on land: `11.0 m` asphalt (`|y| <= 5.5`) with two `3.6 m` lanes, double yellow centerline (two `0.10 m` lines, `0.10 m` gap), `0.15 m` white edge lines at `|y| = 3.65`, paved shoulders, and `2.5 m` crushed-limestone shoulders sloping to grade. Right-hand traffic (eastbound `y ∈ [-3.6, 0]`).

### 4.2 Heron Cut Bridge

- Deck: `x = 20..340`, `12.0 m` wide (`|y| <= 6`), following `road_z(x)`.
- Barriers: `0.4 m` wide, `0.85 m` tall concrete parapets on both edges.
- Structure: precast segmental box girder (~`2.1 m` deep), nine equal spans of `35.56 m`, eight piers at `x = 20 + 320*k/9` (`k = 1..8`; center navigation span `162.2..197.8`).
- Piers: column(s), cap beam, and waterline footing (~`7 × 4.5 m`, top `z = +1.0`, extending below seabed). Wing-wall abutments with coral-rock riprap at both ends.

### 4.3 Derelict Railway Viaduct (Fishing Pier)

- Centerline `y = +30`, flat deck top `z = 5.2`, width `6.0 m`.
- Concrete arches every `16 m` (`~13 m` clear span, `~3 m` pier thickness, springline `z ≈ 0.6`, crown intrados `z ≈ 4.0`).
- West span: `x = -10..150` (10 spans), intact fishing pier with railings, gooseneck lamps, benches, and a timber access stair at the west abutment (`x = -10`, descending toward `-X` to `z ≈ 1.2`).
- Removed channel gap: `x = 150..182` (broken concrete ends, exposed rebar, barricade).
- East span: `x = 182..374` (12 spans onto the far key), derelict deck with broken kerbs and encroaching scrub.

### 4.4 Home Key (Little Heron Key)

Approximate shoreline polygon `(x, y)`:

```text
(-700, 95) (-420, 100) (-260, 88) (-150, 74) (-70, 62) (-20, 58) (10, 50) (30, 36) (40, 14)
(36, -8) (18, -26) (-20, -40) (-80, -52) (-180, -62) (-320, -66) (-700, -70)
```

- Interior ground: flat `z = 0.9..1.5` with subtle noise.
- Ocean beach (`(-80, -52)` to `(36, -8)`): pale sand sloping ~`1:12`.
- Bay shoreline: mangrove mud fringe west of `x = -70`; vertical seawall bulkhead along `y = 56` for `x = -62..-6` (cap `z = 1.1`, `1.7 m` basin depth in front).
- **Parking pad:** crushed limestone, `x ∈ [-62, -16]`, `y ∈ [9, 37]`, `z = 1.5`, with highway apron.
- **Bait shop (`Heron's Bait & Tackle`):** `14 × 9 m` footprint centered at `(-35, 44)`, long axis along `+X`, floor `z = 1.6`, north porch meeting the bulkhead.
- **Timber dock & tiki hut:** main pier from `(-30, 56)` north to `(-30, 92)`, `2.4 m` wide, deck `z = 1.2`, `14 × 3 m` T-head, two east finger piers; thatched tiki hut onshore at `(-52, 51)`.
- **Boat basin & dredged channel:** basin `x ∈ [-52, -6]`, `y ∈ [58, 102]` (`z = -1.7`); `9 m` wide dredged cut (`z = -2.3`) running northeast to `(125, 150)` and east into the main channel.
- **Sandbar spit:** root at `(36, -8)` trending ESE to `(110, -50)`, `14 m` wide, crest falling from `z = +0.15` to `-0.25`.
- **Stilt houses:** pastel raised cottages along the ocean side near `(-165, -34)` and `(-235, -36)`.

### 4.5 Bathymetry (Seabed `z`)

- **Bay flats (north):** `-0.4..-1.1 m`, pale carbonate sand with dark seagrass patches and bright sand holes.
- **Main tidal channel (Heron Cut):** centered near `x = 180`, running roughly north–south, `~90 m` wide, `-6.5 m` center depth with sloped banks.
- **Ocean side (south):** `-0.8 m` nearshore, `-3 m` at `y = -200`, `-9 m` at `y = -600`, dropping to deep water beyond.

### 4.6 Far Key, Islets & Horizon

- **Far key:** highway returns to `z = 2.0` for `x >= 420`. Tip `(332, 5)`; north shore `(360, 40) (480, 75) (700, 90) (1300, 100)`; south shore `(350, -25) (450, -55) (700, -65) (1300, -70)`.
- **Bay mangrove islets `(x, y, radius)`:** `(150, 210, 32)`, `(285, 330, 55)`, `(-120, 290, 28)`, `(470, 240, 40)`, `(40, 420, 60)`, `(-350, 380, 80)`, `(700, 420, 120)`. Mud base `z = 0.3`, canopy `4..7 m`.
- **Horizon:** low silhouette keys `1.5..6 km` east and north; water plane extends to `>= 40 km` radius.

### 4.7 Utilities

Power pole line runs along the south side (`y = -11` on land, `45 m` spacing; crosses the channel at `y = -14` on concrete piles every `64 m`). Three phase conductors on a crossarm, plus neutral and communications cables below with catenary sag.

### 4.8 Lighting Presets

| Preset | Sun bearing | Elevation | Character |
|---|---|---|---|
| `day` | `215°` (SSW) | `58°` | High tropical sun, crisp shadows, maximum water clarity |
| `golden` | `285°` (WNW) | `7°` | Low sun over the bay, long shadows, warm coastal haze |
| `dusk` | `295°` | `-5°` | Blue hour, western afterglow, all practical lights enabled |

Unit vector toward the sun: `(sin(b) * cos(e), cos(b) * cos(e), sin(e))`.

### 4.9 Primary Camera Rig

| Camera | Location | Target | Lens | Framing |
|---|---|---|---|---|
| `CAM_A_Aerial` | `(-185, 165, 46)` | `(120, 5, 2)` | `28 mm` | Establishing aerial over shop, pier, both bridges, and flats |
| `CAM_C_Sunset` | `(0, 50, 1.6)` | `(-200, 105, 3)` | `50 mm` | Golden hour / dusk from pier end into the sun glitter |
| `CAM_D_Road` | `(-150, -1.8, 3.4)` | `(150, 0, 8)` | `60 mm` | Driver's view climbing toward Heron Cut Bridge |
| `CAM_E_UnderBridge` | `(60, -3, 0.9)` | `(300, 8, 3)` | `24 mm` | Bounce-lit bridge underside, piers, viaduct, and water |
| `CAM_F_Beach` | `(-10, -38, 0.5)` | `(120, -20, 3)` | `35 mm` | Wet sand, kayak, leaning palm, sandbar, and bridge |
| `CAM_G_ShopDusk` | `(-18, 22, 1.6)` | `(-38, 44, 3)` | `35 mm` | Dusk bait shop with neon signage and string lights |
| `CAM_H_Top` | `(40, 40, 230)` | Straight down | `35 mm` | Top-down water absorption map and bridge shadows |

*(Additional cameras `CAM_I_Houses`, `CAM_J_Viaduct`, `CAM_K_DockDrone`, and `CAM_L_ShopWater` are placed by `scripts/asm_dress.py`.)*

## 5. `scripts/common.py` Interface

```python
ROOT, ASSETS, PREVIEWS, TEXTURES, SCENE_DIR, RENDERS, REPORTS  # pathlib.Path
reset_scene()                                # Empty scene, meters, save_version=0
enable_gpu()                                 # Configure Cycles Metal/GPU backend
road_z(x)                                    # Float or NumPy array elevation profile
smoothstep(t)                                # Clamped cubic Hermite interpolation
sun_dir(bearing_deg, elev_deg)               # Unit vector toward sun
get_material(name, color=(.5,.5,.5), roughness=.6, metallic=0.0)
                                             # Appends M_<name> from lib_materials.blend or creates placeholder
emissive_material(name, color, strength)     # M_Emis_<name> multiplied by Value node "LIGHTS_ON"
new_collection(name, parent=None)
link_obj(obj, coll)
apply_scale(obj)                             # Data-level scale bake preserving children
mesh_from_pydata(name, verts, faces, coll=None, smooth=False)
setup_preview(time="day", ground=True)       # Isolated asset preview rig (Cycles + AgX)
add_camera(name, loc, target, lens=35)
render_preview(path, res=(960, 540), samples=48)
save_blend(path)                             # Saves .blend with packed generated textures
append_collection(blend_path, coll_name)
```

### Practical Lighting & Per-Object Tinting

- **Master dusk switch:** Every emissive shader is prefixed `M_Emis_*` and scales emission by a Value node named `LIGHTS_ON` (`1.0` in asset libraries); every light object resides in a `LGT_*` collection. `asm_time.set_time()` toggles both cleanly.
- **Tintable materials:** `M_Wood_Painted`, `M_Metal_Painted`, `M_Plastic_Tint`, and `M_Stucco_Painted` read base color from `Object Info → Color`, allowing per-object variation via `obj.color = (r, g, b, 1.0)`.

## 6. Shared Material Library (`assets/lib_materials.blend`)

All shared materials use object-space box projection in meters (no UVs required), sourced from Poly Haven CC0 PBR sets where available:

- **Terrain & stone:** `M_Sand_Beach`, `M_Limestone_Gravel`, `M_Coral_Rock`, `M_Asphalt`, `M_Concrete_New`, `M_Concrete_Old`
- **Wood & thatch:** `M_Wood_Dock`, `M_Wood_Painted`, `M_Wood_Pile`, `M_Thatch`, `M_Rope`, `M_Bark_Palm`
- **Metals & finishes:** `M_Metal_Corrugated`, `M_Metal_Galvanized`, `M_Metal_Rust`, `M_Metal_Painted`, `M_Chrome`
- **Synthetics & glass:** `M_Plastic_Tint`, `M_Rubber`, `M_Glass_Window`, `M_Fiberglass_White`, `M_Stucco_Painted`

Asset-specific shaders (foliage, water, decals, signage) are authored per asset with the `M_` prefix.

## 7. Modeling & Authoring Standards

- **Real-world scale:** Doors `2.0 × 0.9 m`, porch posts `0.14 m`, dock planks `0.14 m` with drainage gaps, bridge barriers `0.85 m` tall.
- **Surface weathering:** Bevel hard edges, introduce slight roof sag and post jitter, weather painted wood, stain concrete along drip lines and waterlines, and corrode exposed marine steel.
- **Determinism:** Every generator (`scripts/build_<name>.py`) uses a fixed random seed, keeps tunable constants at the top of the file, and rebuilds its target `.blend` from an empty scene cleanly.
- **Build reports:** Each asset documents its collections, object/triangle counts, rerun command, tunables, and known caveats in `reports/<name>.md`.
