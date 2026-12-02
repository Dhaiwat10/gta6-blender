# Assembly: Little Heron Key master scene (`scene/keys_scene.blend`), rounds 2-3 and finals

## Re-run
- **Build** (about 190 s, CPU):
  `"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/assemble.py" -- --time day --norender`
  - It writes `reports/assembly_audit.json` (audit, stats, per-scatter counts, missing list).
- **Render** (GPU only with the `KEYS_GPU=1` prefix):
  `KEYS_GPU=1 "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/render_shot.py" -- --res 1280x720 --samples 128 --out renders/test --jobs "day:all;golden:CAM_C_Sunset,CAM_F_Beach,CAM_I_Houses,CAM_D_Road;dusk:CAM_A_Aerial,CAM_G_ShopDusk,CAM_L_ShopWater,CAM_K_DockDrone"`
  - **Job syntax** `time[@sky][!exr]:cams`:
    - `@hdri` / `@baked` overrides SKY_MODE for that job and adds the suffix `_<sky>`;
    - `!exr` writes a multilayer EXR instead of a PNG.
  - `--final`: 2560x1440, 256 spp, adaptive threshold 0.015 (`RENDER_FINAL`).
  - `--exr`: `film.enable_passes`, compositing off, multilayer EXR to `renders/exr/` (auto-compacted).
  - `--sky hdri|baked` and `--suffix` apply to plain `--cams` runs.
  - `--tempcam "NAME:x,y,z:tx,ty,tz:lens;..."` adds throwaway check cameras; they are not saved.
  - Every run appends file, seconds, peak memory, sky and `exr_mb` to `renders/test/render_log.json`.
- **Grade an EXR**:
  `"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/film_post.py" -- --exr renders/exr/CAM_F_Beach_day.exr --out renders/test --name CAM_F_Beach_day_graded --before`
  - `--before` also writes the ungraded `_before.png`.
- **Code**:
  - `asm_config.py` holds every tunable.
  - `asm_time.py` provides `set_time()`.
  - `asm_lib.py` covers append, instance, GN scatter, dedupe, `halve_images` and the registry.
  - `asm_dress.py` covers structures, props, boats, street lights, utilities and cameras.
  - `asm_scatter.py` covers mangroves, dunes, beach dressing and the phase-2 carpet.
  - `asm_audit.py` runs the audit and stats.

## Round 2 changes
- **Cameras**:
  - **CAM_G** is now the dusk hero, shot from the pier at (-28.9,66,2.9) looking at the porch, 28 mm.
  - **New CAM_L_ShopWater** sits 1 m above the water at (-21,66.6). It just clears finger pier 1.
  - **CAM_E**:
    - Position: under the bridge at (74,-8,1.0), 22 mm, with the piers receding.
    - Diffuse bounces raised to 6.
    - The soffit now reads mid-grey concrete, so it is no longer dead.
  - **CAM_I**:
    - Position: SW at (-250,-95,1.4), 40 mm.
    - A 25 m landing gap (home_south_w shore gaps) with a kayak landing at (-201,-62.7).
    - Both houses are in frame.
  - **CAM_A** is raised and tilted. The horizon sits 38 % from the top, and StiltHouse_C is in frame.
- **Dusk lighting**:
  - **Street lights**: 18 `AST_StreetLight` placements.
    - Placed every 55 m from x=-360 to 10, on the bridge barrier from x=47.5 to 330, and on the far approach from x=365 to 600.
    - Warm 2200 K-ish (1,0.56,0.22); every 4th is cool 4000 K-ish.
    - Variants use copied lights and emissive materials `M_Emis_StreetWarm` / `M_Emis_StreetCool`.
  - Dusk LIGHTS_ON is boosted for marine, nav, festoon, pedestal, house, tiki and street lights.
  - **Exposure**: `scene["sky_exposure"]` plus offsets. Dusk is -0.85 stop, so baked dusk is 1.55 and hdri dusk 0.15. The day offset is removed.
- **Sky**:
  - Per the sky agent's recommendation, SKY_MODE is day hdri, golden baked, dusk baked.
  - `apply_sky` scales are left at 1.0.
- **Mangroves**:
  - **Canopy height**: noise from 0.75 to 1.45, plus a back boost of 0.25 and a rim factor of 0.85.
  - 2-3 wandering creeks per belt, 2.4-4.2 m wide.
  - **Rim gaps**: noise-driven.
  - **Species**: A/D (open roots) at belt ends, creek mouths, gap edges, the dock zone and within 45 m of ground cameras. B/C (skirts) fill the belts.
  - **Seedlings**: down by about 70 %, kept within 6 m of the belt.
  - **Counts**: home north 461, home south-west 333, far north 515, islets 5,706.
- **Second centre-console** (`PLC_CenterConsole.001`):
  - Linked copy at (78,132), rotated 21°, pitched 3.5°, raised 0.06.
  - Faded red canvas (object colour) and a red boot stripe (material copy `M_Marine_Boot_Stripe_Underway` on an OBJECT slot link).
  - Nav lights are on at dusk.
- **Beach**:
  - Wrack laid along 2 tide bands with break-noise.
  - 12 shell groups (53 shells) and 9 driftwood pieces plus dune driftwood.
  - 6 coconuts and 5 fronds on the upper wrack line.
  - CAM_F detail is found by ray-cast: a conch at (-7.15,-34.74) and a driftwood branch at (-6.55,-33.84), lower right of frame.
  - No driftwood log within 12 m of any ground camera.
- **House piles**: `<mat>_DryLand` copies with the waterline at -20 m (see the answer below).
- **Shop**:
  - The prune is removed.
  - The east end has its corner boards (`Shop_Trim_Vertical` at x=-28, z 1.5-4.5) and trim to z 6.97. The ridge is at 7.13, and nothing sits above it.
  - The new lot-side props (jelly-jar lamp, ICE chest with gooseneck, blue DOCK neon) are in. My ice machine collides with them at every offset, so it is dropped automatically.
- **Phase-2 carpet**:
  - **Instances** (`VEG_Carpet`): 603 hammock trees in groves of 3-6, 6,386 scrub, 5,666 ground-cover mats and 6,630 grass clumps.
  - **Coverage** of eligible interior land: 71 %.
  - **Density**: full within 150 m of the hub and the ground cameras. Beyond that there is no grass and half the mats.
  - **Masks**:
    - Keyed on the terrain's `green` / `groundcover` masks.
    - Excludes yard, path, gravel, road, fill, shoulders (8.5 m), beach, spit, house yards (10 m) and the CAM_D/I/J/K sight lines.
- **Memory**: the covered car's 4 maps are halved (2048 to 1024), saving about 156 MB.

## Round 3 changes (polish, sky modes)
- **Organic variation**: `ORGANIC` in asm_config gives mangroves, hammock trees, scrub, sea grape and buttonwood per-axis scale (xy 0.8-1.3, z 0.7-1.4) and up to 6 deg tilt, deterministic per spec. Front-row fringe and islet rims stay upright. The GN scatter now reads `sx/sy/sz`.
- **Carpet**: groves are larger (4-8 trees, 2.5-6.5 m radius) with emergents (x1.35-1.6). There are four glades: (-141,29) 21 m, (-194,46) 24 m, (-110,-24) 16 m and (436,34) 18 m. There are 60 grove palms (55 % sabal), so 120 palms in total. Coverage is 70 %.
- **Mangrove belts**: outer step 3.0-4.2 m, belt row 3.8 m, scale 1.05-1.4. Counts are 632/450/720, with 5706 on the islets.
- **Lights**:
  - Far-key street lights now span x 365-610 every 34 m (21 in total). The spot is 2600 W, 105 deg, blend 0.85.
  - LGT_Cottage_Extra adds 4 point lights to AST_Cottage_A (room 60 W, porch 120 W).
  - Dusk dock practicals: festoon 6, pedestal globe 9, cool tube 3, street 9.
- **Sky modes** (`SKY_MODE`): day hdri, golden procedural (sky.exposure -1.0), dusk procedural (offset 0). `SKY_KW` passes extra apply_sky kwargs per (time, mode).
- **Cameras**:
  - CAM_I is now (-120,-88,1.4)->(-180,-36,4.2), 62 mm f/8; the shore gap was widened to x -128.
  - CAM_L is now (-45,70,0.5)->(-33,51,3.0), 26 mm f/7.1.
  - `CAMERA_TIME_OVERRIDE` re-aims CAM_C at dusk to (-215.2,145,-7.6).
- **Dune driftwood**: no pieces within 12 m of ground cameras.

## Finals (2560x1440, 256 spp, adaptive 0.015, GPU, multilayer EXR, then film_post)
Build: ASSEMBLE_OK in 202 s, audit all 0. Render time and peak memory come from each EXR header.

| Frame | Time | Peak | EXR |
|---|---|---|---|
| CAM_A_Aerial_day | 2:37 | 10.9 GB | 69.9 MB |
| CAM_D_Road_day | 2:32 | 10.9 GB | 77.2 MB |
| CAM_E_UnderBridge_day | 3:57 | 10.9 GB | 69.7 MB |
| CAM_F_Beach_day | 2:43 | 10.9 GB | 76.0 MB |
| CAM_J_Viaduct_day | 2:36 | 10.9 GB | 92.6 MB |
| CAM_K_DockDrone_day | 3:55 | 10.9 GB | 93.8 MB |
| CAM_H_Top_day | 4:26 | 10.9 GB | 89.0 MB |
| CAM_C_Sunset_golden | 3:07 | 10.87 GB | 80.7 MB |
| CAM_F_Beach_golden | 4:10 | 10.87 GB | 80.5 MB |
| CAM_I_Houses_golden | 4:08 | 10.87 GB | 81.0 MB |
| CAM_D_Road_golden | 3:05 | 10.87 GB | 85.2 MB |
| CAM_A_Aerial_golden | 3:56 | 10.87 GB | 75.2 MB |
| CAM_K_DockDrone_golden | 5:10 | 10.87 GB | 96.7 MB |
| CAM_E_UnderBridge_golden | 3:40 | 10.87 GB | 72.6 MB |
| CAM_J_Viaduct_golden | 3:17 | 10.87 GB | 98.0 MB |
| CAM_G_ShopDusk_dusk | 2:51 | 10.87 GB | 75.8 MB |
| CAM_L_ShopWater_dusk | 2:59 | 10.87 GB | 69.9 MB |
| CAM_A_Aerial_dusk | 1:24 | 10.87 GB | 57.1 MB |
| CAM_K_DockDrone_dusk | 2:19 | 10.87 GB | 78.5 MB |
| CAM_C_Sunset_dusk | 2:01 | 10.87 GB | 63.1 MB |

- **Totals**: EXR 1583 MB (renders/exr). renders/ holds 2.0 GB: final 246 MB, breakdown 166 MB, test 61 MB.
- **Layout map**: `renders/test/layout_map_day.png`, 2560x1440, 262 s, peak 10.2 GB.
- **film_post**: `renders/final/<frame>.png`, `.jpg` and `_before.png`. The only `--set` override is CAM_A_Aerial_dusk with `exposure_trim=0.3`, because the land read too dark.
- **Breakdowns** (`renders/breakdown/`): CAM_F_Beach_day, CAM_E_UnderBridge_day and CAM_G_ShopDusk_dusk. Each has a folder of stages and iso passes plus a `_breakdown_sheet.png`.

## Wet band on the house piles (answer)
- **Yes, there was a band.** The library node group `NG_Waterline` adds a wet/salt band in world Z (Water Z 0, Wet Top 0.5, Salt Top 1.2, plus noise). It is used in:
  - `M_Concrete_Old`: piles of StiltHouse A and C, and the slabs of the shed, the cottage and B's parking slab.
  - `M_Stucco_Painted`: StiltHouse B's piles.
- Because the piles start at ground level (z of about 0.9-1.0), the band sat on dry land.
- **Workaround**: copies `M_Concrete_Old_DryLand` / `M_Stucco_Painted_DryLand` with Water Z -20, assigned per house (`HOUSE_DRY_PILES`).
- The check renders `TC_PilesA/B/C` show clean piles.
- **Asset fix to route**: the house materials should not carry a waterline when placed on land.

## Wake check
- `TC_Wake` is a top-down view at 30 m. The hull's bow points along the heading, and the transom sits at the head of the baked foam strip, which trails behind.
- The heading is not mirrored, and the boat is not moved.

## Audit and stats (build b9)
- Floating 0, buried 0, corridor 0, vegetation in structures 0, placeholder 0, missing images 0. MISSING: none.
- About 1.42 billion rendered tris, 69.3k mesh instances, 66.9k GN points and 2,097 objects.
- 140 images, about 2.0 GB uncompressed.
- **Dedupe**: 545 images, 739 node groups and 490 materials.

## Render cost (GPU, 1280x720, 128 spp, adaptive, OIDN)
- 13.7-35 s per frame. The longest are the top-down/map views (31-35 s); most are about 18-23 s.
- Cycles peak is 9.82 GB; the Blender process max RSS is 7.84 GB.
- **EXR proof** (CAM_F day): 24.1 s render, against 21.2 s for the plain PNG. The EXR was 38.9 MB raw and 21.5 MB after compaction. film_post took 0.5 s (compositor 0.3 s).

## Time presets
- **Exposure**: day hdri -0.35, golden baked -4.00 (golden hdri -1.00), dusk baked 1.55 (dusk hdri 0.15).
- **LIGHTS_ON**: day 0 (neon 0.12), golden 0.4, dusk 1.0 with per-material boosts (`LIGHTS_ON_OVERRIDE`).
- **LGT_ collections**: off by day, 0.3× at golden, full at dusk.

## Deliverables (`renders/test/`)
- **Day**: A, C, D, E, F, G, H, I, J, K, L and the map.
- **Golden**: C, F, I, D.
- **Dusk**: A, G, L, K.
- **Sky A/B** (ungraded):
  - `CAM_C_Sunset_golden_{hdri,baked}`
  - `CAM_A_Aerial_dusk_{hdri,baked}`
  - `CAM_G_ShopDusk_dusk_{hdri,baked}`
- **Film**: `CAM_F_Beach_day_graded.png` next to `CAM_F_Beach_day_graded_before.png`, from `renders/exr/CAM_F_Beach_day.exr`.
- **Checks**: `TC_*` check frames (piles, shop east and back, wake).

## Workarounds for asset problems (route to the asset agents)
1. **House materials**: the `NG_Waterline` band sits on dry land (see above).
2. **Shop back wall**: the shop's new back-wall props fill the spot where the assembler's ice machine went, so that ice machine is dropped. This is intentional; the shop now has its own ICE chest.

## Remaining problems after the finals (ranked by visual impact)
1. **CAM_K golden**: a bright, saturated teal wedge of sunlit shallows at the lower left, in the gap between long shadows. It pulls the eye. Fix with a small re-aim (about 3 deg right) or by dropping the golden shallow-water saturation.
2. **CAM_A dusk**: needs +0.3 stop in post. Light pools are small and the far key (upper left) is still dark. A few brighter practicals on the far key would help.
3. **CAM_K dusk**: the underwater green dock light makes a bright blob. Lower `Dock_` underwater energy at dusk by about half.
4. **CAM_I golden**: house B stays hidden behind the grove; only house A and the shed read.
5. **CAM_J golden**: the foreground is fairly dark (the viaduct shadow).
6. **CAM_C dusk**: no dock practicals in frame, so it reads as a sky plate. That is acceptable as a sunset frame.
7. **Close-up mangrove crowns** are still dome-shaped (asset); ORGANIC hides this at medium range.

## Round 2 top five problems (historical; 1, 4 and 5 were addressed in round 3)
1. **Interior reads busy but uniform from the aerial and drone views.** The carpet groves are all similar round hammock canopies. There is little height or colour variety, and no open sandy glades large enough to read at 200 m+.
2. **CAM_F composition.**
   - The leaning palm and the kayak dominate the frame.
   - The conch and branch read small at the lower centre-right rather than in the corner.
   - The lower-left foreground is now empty sand (the big log was removed), so the frame lacks depth. A small, dark foreground element would help.
3. **CAM_E colour.** The water under the bridge is bright cyan, and the frame reads flat. The soffit is fine now, but the shot lacks a warm accent. It needs a golden variant, or the dark channel water framed in.
4. **Dusk street lights from the aerial view (CAM_A dusk).**
   - The hub lot pool and the dock festoon read well.
   - The bridge and home-road lamps read only as faint points with little ground pool.
   - The far key (upper left) is dark.
   - Raise the street-light energy and cone at dusk, or add a few bright practicals on the far key.
5. **Baked sky clouds (sky asset).**
   - The puffy cloud layer is uniform: same size, flat bases, evenly spaced. It reads as CG in wide dusk frames (CAM_A, K) and in golden CAM_I and CAM_F.
   - Golden CAM_C baked looks good, since the sun glow hides it.
   - The hdri dusk A/B frame has a more natural sky but is darker on the scene.
   - Route to the sky agent: more varied cloud scale and density, or thin the layer.

## Film (60 s, 24 fps, 11 shots): render setup and status

- Shots and paths: `scripts/film_shots.py` (constant speed, ease 0 on all shots; dissolve handles S05 +6, S06 -6, S08 +6, S09 -6; `PLAN` = 1464 frames). Renderer: `scripts/render_film.py` (final defaults 1920x1080, 128 spp, adaptive 0.02, OIDN, motion blur 0.5, persistent data; resumable; reopens the scene per shot and every 48 frames).
- Measured at final settings (`renders/film/test_exr/`): 46-58 s per frame, peak 10.0 GB, EXR 5.8-7.4 MB. Total for 1464 frames is about 19-22 h on the M4 Pro.
- S09 pop (animatic 1159 to 1161): caused by state built up in one long multi-shot persistent-data session. It is fixed by the per-shot and every-48-frame scene reload. No other pops were found in the animatic.
- Flicker (S06, 16 frames, `renders/film/review/flicker_S06.mp4`): not clearly visible at 128 spp.
- Final render started 2026-12-02 19:35 into `renders/film/exr/` (log in `renders/film/render.log`) in the order S10, S06, S01, S09, S04, S03, S02, S07. S05, S08 and S11 wait for approval of their new sheets in `renders/film/storyboard/`. To resume, re-run the same command; finished frames are skipped.
- Remote kit (another agent's files): `scripts/remote/launch.sh` line 49 defaults should be 1920x1080 / 128 / `renders/film/exr`, and its status fallback at lines 290-291 should be 1464. The figures in `scripts/remote/README.md` are out of date.
- All 11 shots locked 2026-12-02 (S05, S08 and S11 approved). `scripts/film_chain.sh` (detached, PID in `renders/film/render_next.pid`) waits for the first render to exit, then renders S05, S08 and S11. If the first render ended without finishing, it copies the error into `renders/film/render.log` and retries the first render's shots once. It runs only when the GPU lock is free and skips frames already in `renders/film/exr/`.
- Status at any time, read-only: `python3 scripts/film_status.py` (or `--brief`).
