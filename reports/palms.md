# palms — procedural palm trees (`assets/palms.blend`)

**Re-run:** `"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_palms.py"`. Geometry takes about 3 s. The 11 previews take 15-30 s each on CPU, which `common` now forces for headless runs. Options go after `--`: `--only Coco_C,Young_A` (builds only those and does not save), `--views lineup,crown,trunk,props,leaflets,fans,backlit,shadow|none`, `--nosave`.
Code is in three files: `scripts/build_palms.py` (palm recipes and previews), `scripts/palm_geo.py` (numpy geometry) and `scripts/palm_mats.py` (materials). Seed is fixed (`SEED=6161`).

## Collections
Each palm is one collection. The origin is the trunk base at ground level, +Z is up, scale is 1, and every object sits at (0,0,0), so they instance cleanly. Each has 3 objects: `<Name>_Trunk`, `_Crown`, `_Detail`. Crown radius is the maximum horizontal reach measured from the crown centre.

| collection | overall height | trunk top (crown centre) | crown radius | tris |
|---|---|---|---|---|
| AST_Palm_Coco_A | 7.3 m | (0.26, 0, 4.2) | 4.6 m | 61 k |
| AST_Palm_Coco_B | 9.0 m | (0.44, 0, 5.8) | 5.3 m | 67 k |
| AST_Palm_Coco_C | 11.5 m | (0.43, 0.06, 7.6) | 5.4 m | 68 k |
| AST_Palm_Coco_D | 12.7 m | (0.42, -0.07, 9.6) | 5.1 m | 67 k |
| AST_Palm_Coco_E (leaning, 33 deg at base, toward +X) | 9.6 m | (2.33, -0.1, 5.8) | 5.2 m | 65 k |
| AST_Palm_Young_A (sprouted nut at base) | 3.1 m | (0, 0, 0.45) | 3.5 m | 23 k |
| AST_Palm_Young_B | 2.6 m | (0, 0, 0.45) | 2.8 m | 17 k |
| AST_Palm_Sabal_A (light boots near top, 3 dead hanging leaves) | 6.7 m | (0.16, -0.06, 4.9) | 2.5 m | 58 k |
| AST_Palm_Sabal_B (criss-cross boots on upper 2 m) | 5.4 m | (0.14, -0.04, 3.9) | 2.5 m | 53 k |
| AST_Palm_Thatch_A | 4.2 m | (0.14, 0, 2.75) | 1.6 m | 26 k |
| AST_Frond_Fallen (4.4 m dry frond lying flat; long axis along X, centred) | 0.4 m | - | 2.3 m | 2 k |
| AST_Coconuts_Ground (2 dry husks, 1 ripe, 1 green) | 0.22 m | - | 0.5 m | 0.6 k |

Every palm is within its budget. Total is 507 k tris. The file is 12 MB with no linked libraries. I re-opened it headless and checked it: all 12 `AST_*` collections are present with the counts above, every object has scale 1 and sits at (0,0,0).

## What is modelled
- **Coconut palms:**
  - Trunk: 0.28 m diameter with a swollen bole (about 0.6 m), a gentle S-curve and lean, plus about 150 exposed roots and a root mound.
  - Crown head: swollen, with burlap fibre patches and clasping leaf-base sheaths overlapping in a spiral.
  - Fronds: 26-28 per palm on a golden-angle spiral, with a spear leaf and a half-opened youngest frond. Arcs run from near-vertical through spreading to hanging below horizontal. The last three fronds are yellowing, brown and dead (the dead one hangs against the trunk).
  - Leaflets: 90 per side on a 1 m petiole and an arcing, twisting rachis with wind bias toward +X. Leaflets are V-folded and droop under gravity in 3-5 segments. Length and width follow the real profile (1.1 m mid-frond, 0.3 m at the tip, shorter at the base). Jittered or broken, kinked and missing leaflets are included, plus torn gaps on older fronds.
  - Fruit and flowers: 1-2 bunches of 7-11 nuts each, and a flower spike with a woody spathe on the larger palms.
- **Sabal:** straight grey trunk and 38-40 costapalmate leaves. Each leaf has a folded, pleated plate (flat-shaded so the pleats read) and 44 free segments whose tips droop under gravity. There is a spear leaf, and the boots are split V leaf bases.
- **Thatch:** slender 0.13 m trunk and 20 near-circular, flat, cupped fans on thin petioles.

## Materials
All materials are procedural, with no image textures.
- **Leaves:**
  - `M_Palm_Leaf` (coconut) and `M_Palm_Fan` (sabal and thatch) share one graph.
  - Colour comes from the `palm_frond` attribute (age, per-frond random, part): fresh yellow-green in the centre, deeper green outside, then yellow, brown and dry on the old fronds.
  - The `palm_uv` attribute (u along the leaflet, v across it, per-leaflet random) gives a pale midrib, streaks, browned tips that grow with age, and a paler underside on backfaces.
  - Roughness is 0.34 (waxy) for fresh leaves and goes matte when dry.
  - Translucency is a 0.4 mix with a yellow-green Translucent BSDF. There is no alpha, so they render cheaply.
- **Trunks:**
  - `M_Palm_Trunk` and `M_Palm_Trunk_Sabal` are driven by the `trunk_coord` attribute.
  - They have warped, fading leaf-scar rings as bump, vertical fissures, weathering streaks, algae and lichen patches, and a dark foot.
- **Other:** `M_Palm_Fiber`, `M_Palm_Root`, `M_Coconut` (from the `nut` attribute), `M_Palm_Spathe`, `M_Palm_Flower`, `M_Palm_Boot`.

**Previews:** `previews/palms_*.png`. Views are lineup (with a 1.8 m post), crown_below, lower_fronds, leaflets_close, trunk_base, fans, fan_close, props, backlit_golden and shadow_top.

## Deviations and known weak points
- I did not use `M_Bark_Palm`, because box-projected rings would not follow a curved trunk. The trunks use my own `M_Palm_Trunk`; assembly can swap it by name if wanted.
- The trunk still reads a little smooth and clean up close. The scar rings are bump only, with no real relief.
- Leaflets show slight polyline facets at 2 m on the mature palms (4 segments). The young palms use 5.
- The coconut crown head is a bit small and neat at 5 m: the sheath bases read as smooth green petals, without much burlap between them.
- Sabal crowns are slightly sparser and greener than real ones. Segment tips have no fibre threads.
- No LODs are provided. Beyond about 150 m a decimated proxy would save memory if many are instanced.
- Coco heights come out 7.3, 9.0, 11.5, 12.7 and 9.6 m against the brief's 7, 9, 11, 13 and 9 m (within about 0.6 m).
- Three previews come from the last run, after the fan-underside tweak: crown_below, fans and fan_close. The other eight come from the run before it; the geometry is identical, but the lineup's sabal crowns still show the earlier, paler fan undersides.
- The file also contains `PRV_Preview` (sun, ground, human post) and `CAM_PRV_*` cameras. Append only `AST_*`.
