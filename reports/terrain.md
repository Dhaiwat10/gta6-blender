# Terrain / seabed / water: report

Built headless only (Blender 5.3, Cycles, `Blender -b --factory-startup --python scripts/build_terrain.py`).
No MCP and no live Blender. `save_version=0`. `terrain.blend` is always written to `assets/terrain_tmp_build.blend` first and then `os.replace`d, so it stays loadable.

## Files
| file | what |
|---|---|
| `assets/terrain.blend` | collections `AST_Terrain`, `AST_Water` (names fixed, will not change) |
| `scripts/terrain_fn.py` | numpy-only height and land-cover function. Single source of truth; import it, don't copy it |
| `scripts/terrain_mesh.py` | restricted quadtree to crack-free triangle mesh (numpy) |
| `scripts/terrain_shaders.py` | `LOOK` dict (all look knobs), materials `M_Terrain`, `M_Water`, `M_Water_Floor`, node group `NG_WaterVolume` |
| `scripts/build_terrain.py` | builds everything and renders previews. Flags: `--views=top,aerial,beach,dock,under,golden,golden2`, `--samples=N`, `--norender`, `--nosave`, `--quick`, `--hide=name` |
| `textures/terrain_height.npy` + `.json` | float32 [1301, 1601], 0.5 m, extent x −330..470, y −270..380, row0 = ymin, col0 = xmin, z = `terrain_fn.height` |
| `textures/water_slopes.exr` (+ `.npy`) | 512² FFT Phillips-spectrum slope tile (packed into the blend as `T_WaterSlopes`) |

## Contents of `assets/terrain.blend`
- **AST_Terrain**
  - `Terrain_Near`: 1,703,301 tris. 0.3125 m edges in the hero box x −130..140, y −90..130, growing 3 %/m outward. Covers x −330..470, y −270..380.
  - `Terrain_Far`: 369,401 tris. Out to x −6330..+6470, y about ±6 km. Far keys, islets and silhouettes, with tree canopy built into the height (`canopy_height`). Cells on far land are at most 10 m, so tree lines are resolved.
  - Total terrain: 2,072,702 tris (budget 2.5M). Near and far share the same quadtree, so the seam is crack-free. Material `M_Terrain` on both.
  - Point attributes (FLOAT_COLOR, RGBA):
    - `cov_a`: gravel, soil, mud, seagrass
    - `cov_b`: silt, scar, beach, canopy
    - `cov_c`: path, shore, fill, (unused)
    - `cov_d`: groundcover, green, yard, (unused)
- **AST_Water**
  - `Water`: one closed mesh, 1,228,778 tris. Top surface at z=0 with baked waves, 0.4 m spacing near the hero zone, radius 45.9 km (14 × 6553.6 m roots). Holes are cut where land is above +0.7 m, and the shoreline itself is under the water mesh. Outer walls and a floor at z=−60 close the volume.
  - Materials: slot 0 `M_Water` (top: glass IOR 1.33 + foam + Principled Volume via `NG_WaterVolume`; shadow rays see a Transparent BSDF), slot 1 `M_Water_Floor` (walls and floor: transparent surface with the same volume).
  - Point attributes:
    - `wdepth`: water depth at the vertex
    - `wocean`: 0 bay → 1 ocean side
    - `wbeach`: ocean beach weight
    - `wfoam`: boat-wake foam potential
    - `waer`: boat-wake aeration
  - There is **no separate volume object**: surface and volume are the same object. Do not add another water plane.
- Preview cameras (`CAM_*`) are linked in the scene root, not in the AST collections. Appending the collections leaves them behind.
- The image `T_WaterSlopes` is packed.

### Assembly requirements
- Camera `clip_end` must be at least 60,000 m to see the water edge and far keys (previews use 100 km). A shorter clip shows the sky through the horizon.
- `scene.cycles.transparent_max_bounces` must be at least 16 for the golden and low views. Water shadow rays pass through Transparent BSDF.
- `volume_bounces = 0` is fine (absorption dominates). Raising it costs time and changes little.
- Link or append the two collections as-is. Water and terrain must stay in world coordinates (no offsets: the shaders read world-space positions and attributes).

## Using `terrain_fn` from another script
```python
import sys, os
sys.path.insert(0, os.path.join(ROOT, "scripts"))   # or os.path.dirname(__file__) if you live in scripts/
import numpy as np
import terrain_fn as TF

z   = TF.height(x, y)            # x, y: float or numpy arrays (any shape), world metres. Returns same shape
d   = TF.water_depth(x, y)       # = max(0, -height)
cov = TF.land_cover(x, y)        # dict of float32 masks in [0,1], same shape as x
ch  = TF.canopy_height(x, y)     # tree canopy height above ground (only far keys / silhouettes)
zg, xs, ys = TF.height_grid()    # regular 0.5 m grid on HMAP_EXTENT (same as terrain_height.npy)
TF.road_z(x)                     # highway deck/road elevation profile along x
```
- Fully vectorised and chunked (400k points per chunk). The 2.1M-point height map takes about 14 s, and `height` plus `land_cover` on the 0.9M terrain vertices about 13 s. For scattering many objects, evaluate once on all candidate points.
- For a cheap lookup, bilinear-sample `textures/terrain_height.npy` using the json. It is identical to `height` at 0.5 m.

**Scatter example:**
```python
P = np.random.default_rng(1).uniform([-120, -80], [130, 120], (200000, 2))
c = TF.land_cover(P[:, 0], P[:, 1])
ok = (c["soil"] > 0.6) & (c["road"] < 0.05) & (c["path"] < 0.2) & (c["fill"] < 0.1) & (c["z"] > 0.4)
pts = np.c_[P[ok], c["z"][ok]]   # place at z
```

**`land_cover` keys** (soft masks 0..1 unless noted):
| key | meaning / use |
|---|---|
| `groundcover` | **new.** Density (0..1) of the weed/grass/creeper mats over the soil, also thin straw on the road embankment faces. Ground-level scatter (grass tufts, creepers) goes where it is high; bare-soil scatter (litter, rocks) where it is low |
| `green` | **new.** 0 = dry straw, 1 = lush green (mangrove edge, low spots). Pick dry vs green grass variants with it |
| `yard` | **new.** House yards (packed sandy soil, light). Keep scrub out |
| `sand` | bare sand, both above and below water (beach, spits, flats floor). Shells, wrack, seagrape on dry sand |
| `beach` | the ocean-beach weight (south shore strip). Beach props, wrack line |
| `shore` | natural shoreline band at the tide line (bay and mangrove side). Wrack, driftwood, mangrove seedlings |
| `soil` | sandy soil and scrub. **Round 3: now covers nearly the whole key interior** (sand only on the ocean beach, a strand on ocean-facing shores, a thin bay rim). Main mask for grass, shrubs, palms, buttonwood |
| `gravel` | limerock pad (parking lot / shop yard) and road shoulders. Keep vegetation out; gravel props OK |
| `path` | compacted foot tracks (lot → tiki hut, lot → beach). Keep clear |
| `road` | under the highway road / approach. Keep clear |
| `fill` | limerock/riprap embankment faces and abutment spill slopes. Keep clear (riprap rocks optional) |
| `mud` | mangrove mud (low wet margins, z about 0.0..0.5). **Mask for mangroves / pneumatophores** |
| `silt` | dredged basin, dredged channel and deep channel bed. Nothing grows |
| `seagrass` | seagrass density on the flats (0 bare → 1 dense). Underwater scatter (urchins, sponges) where low; seagrass blades where high |
| `scar` | prop scars cut through the seagrass |
| `canopy` | far-key tree canopy (Terrain_Far only, already modelled by height and shader) |
| `shore_d` | signed distance (m) to the key shoreline, + inland / − seaward (not a mask) |
| `z` | the terrain height (same as `height`) |

The masks overlap softly. Use thresholds (> 0.5) or products, and always combine with `z` (for example, land plants need z > 0.3 m).

## World-space parameters (`terrain_fn` constants)
- Sea level is z=0. The water surface is z=0 plus waves (rms 4.5 cm on the ocean side, 0.6 cm in the bay; lapping amplitude 1.2 cm).
- `LAND_Z=1.15` natural ground, `PARK_Z=1.5` parking pad, `SHOP_PAD_Z=1.40` (shop floor 1.6).
- Bulkhead: y=56, x −62..−6, top z=1.10. The basin north of it has floor `BASIN_Z=−1.7`, corner radius 4 m and side slope 2.2 m.
- The dredged channel follows `DREDGE_PATH` (−12,98) → (215,152), floor −2.3, half-width 4.5 m.
- Main tidal channel: centre `TF.channel_center(y)` (about x=180), core 22 m, floor −6.5, banks 60 m.
- Bay flats: about −0.75. Ocean beach slope 1:12.
- `road_z(x)` is the highway. The ground sits `ROAD_UNDER=0.12` below the road and the embankment slopes 1:2.5.
- Abutments (matched to `highway_parts.design_cap()`): joint x=20 / 340, seat face x=21.4 / 338.6.
  - For |y|<12 (`SPILL_HALF`), ground = max(natural, 1.9 − 0.5·t), clamped by max(1.9 − 0.5·max(t,0), 1.25).
  - Between the wing walls (|y| < `WING_Y`=6.1, x 7.5..20 / 340..352.5): road_z − 0.12.
  - Outside the wing walls: the embankment slope.
  - Check values: x=21.4 → 1.90, x=22 → 1.60, x≥23 → natural.
- `HMAP_EXTENT` = (−330, 470, −270, 380). `SEED=61`.

## Look knobs
Water and terrain shading are set in `terrain_shaders.LOOK`. Geometry knobs live in `terrain_fn` and `build_terrain`.

**Water volume and surface**
| knob | value | note |
|---|---|---|
| `ABSORPTION` | (1.10, 0.130, 0.045) 1/m | started at 0.40/0.065/0.025. Raised because AgX washed it out. Gives turquoise flats, cyan basin, blue channel |
| `ABSORPTION_SCALE` | 1.0 | global multiplier |
| `SCATTER` | (0.022, 0.026, 0.030) 1/m | fine particulates |
| `SCATTER_ANISO` | 0.75 | HG forward scattering |
| `WATER_IOR` | 1.33 | |
| `ROUGH_GLASSY` / `ROUGH_RIPPLED` | 0.004 / 0.035 | inside and outside cat's-paw patches |
| `WAVE_TILE_M` | (8.0, 2.9, 41.0) m | 3 samples of the FFT slope tile |
| `WAVE_TILE_ROT` | (0, 61, 23)° | |
| `SLOPE_NEAR` | 0.05 | extra fine ripple octave (0.85 m tile) within about 25 m of the camera |
| `SLOPE_BAY` / `SLOPE_OCEAN` / `SLOPE_SWELL` | 0.07 / 0.11 / 0.05 | normal-map slope amplitudes |
| `SLOPE_FADE` / `ROUGH_FAR` | (30, 120) m / 0.025 | small slope octaves fade into roughness with distance (kills the aerial moiré) |
| `CATPAW_SCALE` / `CATPAW_MIN` | 55 m / 0.22 | wind-slick patches |
| `SHALLOW_CALM_DEPTH` | 0.35 m | ripples die toward the waterline |

**Foam**
| knob | value | note |
|---|---|---|
| `FOAM_DEPTH` | 0.045 m | foam line width: water depth below this, driven by the `wdepth` attribute |
| `FOAM_BAY` / `FOAM_OCEAN` | 0.35 / 1.0 | |
| `FOAM_LACE` | 0.06 | faint lace a few metres offshore |

**Baked waves (`build_terrain.py`)**
| knob | value |
|---|---|
| `OCEAN_RMS` | 0.045 m (λ 1.2–11 m, 36 components) |
| `BAY_RMS` | 0.006 m (λ 0.6–3.5 m, 40 components, spread 95°) |
| `LAP_AMP` / `LAP_LAMBDA` | 0.012 m / 1.9 m |
| `WIND_TO` | 290° |

**Seabed and land colours**
| knob | value |
|---|---|
| `SAND_A` / `SAND_B` | sand tones |
| `WET_DARK` | 0.60 |
| `WET_TOP` | 0.16 m (glossy wet band above the waterline) |
| `UNDERWATER_DARK` | 0.92 |
| `SEAGRASS_DARK` / `MID` / `LIGHT` | 3 tones |
| `SEAGRASS_COVER` | 0.88 |
| `SILT`, `MUD`, `GRAVEL_A/B`, `SOIL`, `GRASS_DRY/GREEN`, `RUBBLE`, `PATH`, `FILL` (limerock riprap, 0.40/0.38/0.33), `LITTER`, `WRACK`, `CANOPY` | colours |

**Seagrass amount**
- `terrain_fn.SEAGRASS_AMOUNT` = 0.12. A higher value gives more cover.

**Caustics**
| knob | value | note |
|---|---|---|
| `CAUSTIC_STRENGTH` | 1.2 | albedo modulation |
| `CAUSTIC_CELL` | 0.6 m | two scales (×1 and ×0.52), domain-warped and wave-distorted |
| `CAUSTIC_DEPTH` | (0.03, 0.3, 1.5, 4.0) m | in from 3 cm, full 0.3–1.5 m, gone by 4 m |
| `CAUSTIC_FADE` | (18, 55) m | camera-distance fade (anti-moiré) |

**Bump**
- `RIPPLE_BUMP` = 0.010 (beach sand relief)
- `SEABED_RIPPLE_BUMP` = 0.02 (underwater sand ripples, faded 20–70 m)
- `terrain_fn.RIPPLE_GEOM` = 0 (geometric ripples off: they moiréd)

`VOLUME_MODE = "principled"`. The `"separate"` mode (Absorption + Scatter nodes) overflows Cycles' 64-closure limit together with the glass surface. Do not use it.

## Previews (`previews/terrain_*.png`, 960×540, 64 spp, GPU via `KEYS_GPU=1`)
| view | camera | s/frame |
|---|---|---|
| top | CAM_H_Top (40,40,230) | 7.0 |
| aerial | CAM_A_Aerial | 4.3 |
| beach | CAM_F_Beach (eye 0.5 m) | 3.6 |
| dock | CAM_T_DockEnd | 3.8 |
| under | CAM_E_UnderBridge | 3.8 |
| golden | CAM_C_Sunset (0,50,1.6) bearing 285 | 3.0 |
| golden2 | CAM_C2_SunsetDock (−30,90,2.8) bearing 285 | 3.6 |

- A full build is about 60 s of compute, plus queueing for the GPU slot.
- A 2560×1440 / 256 spp final should take roughly 2–5 min per frame for terrain plus water alone.

## Changes from the review
1. **Seagrass:** feathered, ragged edges; 3 tones; blow-outs at 2 scales; satellite patches and speckle; thinning toward the shore, the channel and the spit; lower contrast. Prop scars are 3, thin (0.4–0.8 m), curved and soft.
2. **Basin:** rounded corners (4 m), 2.2 m sloped sides, silt darkening along the bulkhead and in the corners, large-scale tone variation. The dredged channel has noisy spoil margins.
3. **Beach:** near ripples fading with distance, a swash foam line plus lace, a glossy wet band, sand relief, shell hash, and seabed visible through the shallows.
4. **Caustics:** two scales, wave distortion, depth window 0.3–1.5 m, gone by 4 m.
5. **Land:** limerock pad and shoulders, soil with grass, rubble and leaf litter, compacted paths, tide-line wrack, mangrove mud.
6. **Abutment fill:** limerock/riprap tone (0.40/0.38/0.33) with rock voronoi bump. Not white.
7. **Aerial moiré stripes in the seagrass:** gone. The cause was the slope-map tiling through refraction; fixed with `SLOPE_FADE`.

## Still wrong / caveats
- **Beach view (0.5 m eye height):** the water reads milky and mirror-like in the foreground. It is mostly physically correct Fresnel at grazing angles, but it is less "see-through" than reference photos. A higher eye (1.5 m) or a slight drop in `SCATTER` would help.
- **CAM_C at (0,50,1.6):** blocked. It sits 0.95 m above the shop yard and berm, so the bay is hidden. Suggest z ≈ 3 or moving it to the dock end; golden2 at (−30,90,2.8) shows the intended glitter path.
- **Glitter:** golden2's glitter path is a little narrower than before the far-roughness change. Raise `ROUGH_FAR` (0.025 → 0.04) for a wider glitter path.
- **Land surface:** still flat-looking from the top view. The pad and lot read close to white in top-down sun. Real texture detail must come from scatter (grass, litter, rocks) and from the shop/lot assets. `lib_materials.blend` is **not** used by M_Terrain (procedural only).
- **Bulkhead step:** the step at y=56 is terrain geometry (a vertical-ish face). The dock asset's bulkhead/seawall should cover it.
- **Near/far seam:** normals may differ slightly at the `Terrain_Near` / `Terrain_Far` seam (shared vertices, separate objects, so no normal smoothing across them). It is invisible in the previews.
- **Wave spectrum:** waves are baked into the mesh. There is no animation (static frame). Re-running the build with a different seed changes the waves.
- **Underwater caustics** are faked in the albedo, so they do not respond to the actual sun direction or the wave mesh.

## Changelog: round 3

**1. Land albedo rebalanced** (scene-linear, sunlit)
- Dry beach sand is now `DRY_SAND_A/B`, about 0.50–0.55. Underwater and wet sand are unchanged, so the water colour is unchanged.
- Limerock pad and shoulders: `GRAVEL_A/B`, about 0.40–0.48. They now have tyre tracks (`TYRE_TRACKS`) and dried puddle stains with darker rims (`PUDDLE_STAINS`).
- Soil: `SOIL/SOIL_B`, about 0.16–0.22, with leaf litter, rubble and sparse grass.
- New ground-cover mats over most of the soil:
  - Colours: `GC_OLIVE` / `GC_GREEN` / `GC_GREY`, albedo 0.08–0.13, with straw `GC_STRAW` (0.28) where dry.
  - Patch pattern comes from `land_cover['groundcover']` (3–20 m noise), plus shader breakup at about 1.5 m and 0.3 m.
  - Greener and denser toward the mangroves and in low spots. Drier and thinner near paths, the parking pad and the road embankment.
  - Bump (`GC_BUMP` plus tufts) so the mats don't read as paint up close. Specular is lowered on the mats.
- `terrain_fn` changes:
  - `soil` now fills the key interiors.
  - New keys `groundcover`, `green`, `yard`.
  - Knob `GROUNDCOVER_AMOUNT` (0.28).
  - House yards (`YARDS`) are a light packed-sand tone (`YARD`).
- Both keys now read green-brown from the air. The beach, spit, lot, paths and yards stay light.

**2. Far keys / silhouettes**
- Canopy is a dark matte green: `CANOPY` / `CANOPY_B`, albedo about 0.04–0.06, varied per ~6 m crown, with crown bump and low specular. It reaches almost to the waterline.
- `canopy_height` now has a bumpy tree line (12–60 m noise).
- The background islets beyond the 7 spec islets (`N_SPEC_ISLETS`) get a terrain canopy dome. The (−1300, 420) islet on the CAM_C horizon now silhouettes dark at golden hour.
- Fixed a bug: `sil_d` defaulted to 0 outside silhouettes. It is now −1e9.

**3. Boat wakes:** `build_terrain.WAKES = [dict(x, y, heading_deg, speed, length, beam, hull_len, amp)]`
- First wake: (78, 132), heading 21°, 9 m/s, 75 m long, beam 2.6 m, hull 7.6 m, amp 0.19 m. Max displacement is 0.23 m.
- Kelvin pattern, built into the Water mesh:
  - Computed by stationary phase, with transverse and divergent systems inside a 19.47° wedge and a cusp envelope on the V arms.
  - A short "feather" system (`WAKE_FEATHER`) adds detail along the arms.
  - Crests are slightly peaked. Amplitude decays as sqrt(6/(6+r)) and fades out over the last 30 % of the length.
  - Dominant cusp wavelength = `WAKE_LAMBDA_HULL` × hull length (1.1 × 7.6 m = 8.4 m), which approximates the planing regime. At 9 m/s the true deep-water Kelvin cusp waves would be about 35 m long and nearly invisible.
- Prop wash:
  - A churned strip 1.6–2.1 × beam wide directly astern, with ambient waves damped 75 % and small turbulent relief.
  - `waer` aeration renders as lighter turquoise diffuse (`AER_COLOR`, `AER_MIX`) with extra roughness (`WAKE_ROUGH`).
  - `wfoam` foam is solid for the first metres, breaks into voronoi lace toward the tail, and fades by about 60 % of the length.
- Breaking-crest lace and light aeration run along the V arms for the first ~45 m.
- Hull: water is flattened 95 % under the 7.6 × 2.6 m footprint (origin amidships), with a small bow bulge and side/bow spray foam.
- Water mesh spacing is 0.2 m inside the wake footprint (wedge plus margin), growing 0.25 m per metre outside it. Hero spacing stays 0.4 m.
- Foam material: white, rough diffuse, `FOAM_COLOR` 0.80.
- Previews: `previews/terrain_wake.png` (oblique aerial) and `terrain_waketop.png` (top down), with a white box standing in for the boat. The stand-in is not saved.
- **To add wakes:** append to `WAKES` and rebuild. The boat must sit at exactly (x, y, heading).

**4. Beach waterline**
- Foam band widened: `FOAM_DEPTH` 0.045 → 0.07 m.
- Thresholds lowered so a thin broken foam line shows.
- `FOAM_LACE` 0.06 → 0.10.
- New `FOAM_PATCHES` (0.45): sparse drifting lace patches 0.15–1.5 m deep just off the ocean beach.

**5. Caustics:** a third, larger-celled network (`CAUSTIC_CELL_VAR`) is blended in by an ~9 m noise, so the cell size is no longer regular.

**Totals:** terrain 2,072,702 tris (Near 1,703,301 + Far 369,401); water 1,228,778 tris. Build about 57 s plus GPU queueing. Previews 3.5–9 s each (960×540, 64 spp).

**Still open after round 3**
- At eye level the bare-soil and straw areas still read as a fairly uniform tan plain until vegetation is scattered. The mats rely on that scatter for real 3D detail.
- The wake V arms are subtle from straight above (mostly foam lace and aeration). They read best from oblique views.
- The parking pad is within the 0.40–0.48 target but still looks bright in AgX in full sun.

## Water animation (flythrough): `scripts/water_anim.py`
- **Call:** `import water_anim; water_anim.install(bpy.context.scene, fps=24, speed=1.0)`. It runs at runtime on the open scene and edits `M_Water` / `M_Terrain` in memory. Never save afterwards.
- **No-op cases:** `speed=0`, or not calling it, leaves everything unchanged.
- **Mechanism:** drivers with simple `frame` expressions. They are deterministic per frame and need no Python auto-execution.
- **Speeds:**
  - Slope octaves move at deep-water phase speed (λ = 0.72 × tile): 8 m tile at 3.0 m/s, 2.9 m at 1.8, 0.85 m at 1.0, and the 41 m ocean swell at 6.8.
  - Rotated copies of the 8 / 2.9 / 0.85 m octaves run at headings +25 / −30 / +35° (3.2 / 1.95 / 1.06 m/s).
  - Cat's-paw patches drift at 3 m/s.
  - A 14 m swell-scale normal perturbation (slope 0.012) moves at 4 m/s.
  - Caustic networks drift at 0.8 / 0.6 / 0.5 m/s, and their warp evolves (4D noise, W at 0.25 / 0.5 per second).
- **Unchanged:** foam, lace and the baked wake.
- **Test previews:** `previews/water_anim_{low,high}_f000..f024.png`, `_strip.png`, and `water_anim_caustic_f*.png`.
