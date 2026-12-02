# Vegetation (non-palm): assets/vegetation.blend, 44 AST_ collections, 1,653,757 tris (round 3 + fixes + leaf tone pass)
Each collection holds 1 mesh object. Origin is at the base centre, z=0 is the ground or waterline, scale is applied. The file is saved atomically (written to vegetation.tmp.blend, then renamed).
Verified headless: transforms are clean and an append test works. Existing names, origins and roots are unchanged. Format: height m / spread m / tris.
- Mangrove_A 5.7/7.5x8.2/218k and Mangrove_D 6.7/8.5x8.3/218k: heroes, roots open. Mangrove_B 4.9/6.4x7.7/148k and Mangrove_C 4.4/6.8x6.2/148k: fillers, the skirt now hangs to 0.6-0.7 m over a dark curtain.
- Mangrove_Seedling_A/B 0.8/1.2 m, 550/374 tris. MangroveIslet_Far_A 21k, Far_B 29k, Far_C 36k (31/77/120 m across). MangroveIslet_Mid_A 97k (29 m), Mid_B 100k (50 m).
- NEW HammockTree_A (gumbo-limbo, coppery trunks) 6.9/6.0/110k. NEW HammockTree_B (buttonwood form, 6 leaning stems) 5.1/4.5/100k. NEW HammockTree_C (sea-grape form, round leaves) 4.5/5.8/90k.
- NEW Scrub_A bay cedar 1.3/2.6/24k. Scrub_B saltbush 1.6/1.9/24k. Scrub_C young sea grape 1.0/3.3/24k.
- NEW GroundCover_A purslane 0.15/4.2/9.8k. GroundCover_B railroad vine with flowers 0.23/5.2/9.8k. GroundCover_C dune-grass mat 0.24/4.2/9.8k (desaturated, ragged edges, leaves spill onto sand). NEW GrassClump_A 0.9/1.2/3.7k and GrassClump_B 1.0/1.4/3.4k (heights include the seed stalks).
- Unchanged: SeaGrape_A/B 34k/24k, Buttonwood_A/B 40k/19k, Bougainvillea_A 47k, Shrub_Deck_A/B, SeaOats_A-C, GrassTuft_A-D, BeachVine_A, Wrack_A/B, Driftwood_A/B, RockScatter_A-C.
## Re-run
`blender -b --factory-startup --python scripts/build_vegetation.py -- [--only mangrove,islet,shrub,ground,land] [--prev ...,land] [--nosave]`
- About 45 s to build. The full run with 17 previews takes about 4 min on CPU. Tunables are the constants at the top of each module: veg_mangrove (CLUMPS incl. skirt, CORE_LEVEL, YOUNG_FRAC, ISLETS) and veg_land (TREES, SCRUB, GROUNDMATS, GRASSCLUMPS).
- Materials: INST_VAR and MANGROVE_STOPS/YOUNG are in veg_materials.
## Materials (procedural, no images)
- M_Leaf_Mangrove:
  - Graded via TONE in veg_materials (cooler, about 15% less saturated, about 25% darker): the sunlit average is about linear (0.045, 0.10, 0.03).
  - Roughness 0.25-0.35. Translucency 0.45 with a warm-green tint (less yellow). The outer 15% of leaves (`young`) are +15% value, same hue.
  - Hammock, scrub, sea grape and buttonwood leaves use the same grade spread around it: gumbo-limbo lighter and warmer, buttonwood greyer, sea grape deeper.
  - M_Leaf_MangroveCore is lightened to about 0.02-0.03.
- Per-instance variation from Object Info > Random (hue ±4%, value ±15%) on:
  - mangrove leaves and core, sea grape, buttonwood, all new leaf materials (GumboLimbo, ButtonwoodTree, BayCedar, Saltbush, Purslane) and the M_Mat_* ground mats.
- New: M_Leaf_LandCore (dark, coarse leafy bump), M_Bark_GumboLimbo, M_Mat_Purslane/BeachVine/DuneGrass.
  - Mats are desaturated: purslane about (0.07, 0.10, 0.05), vine mid olive, dune grass about (0.16, 0.15, 0.08). They use MAT_VAR (hue ±6%, value ±25%). Grass greens are toned toward olive.
## Still wrong / deviations
- Backlit mangroves still read mostly dark: only rim leaves glow, because the core blocks the sun.
- Land cores are now shrunk 14% with knobbly displacement and an inner leaf layer (CORE_SHRINK, INNER_FRAC in veg_land), so no smooth patch shows in the eye-level test. Mats are still flat-topped up close.
- HammockTree_B crown is 4.5 m (spec 4-7). Grass clumps are 1.2-1.4 m across including droop.
- Leftovers from earlier rounds: Far_C uses coarse domes (keep it beyond 250 m). The file contains an empty PRV_Preview collection; append only AST_*.
## Placement advice (land; acceptance patch = 40x40 m with 636 instances, see previews/vegetation_land_patch_*.png)
- Per 1000 m² of interior:
  - 15 hammock trees (min spacing 5 m, scale 0.85-1.2); 70 scrub (min 1.9 m, scale 0.8-1.3)
  - 75 ground mats, min 2.2 m, scale 0.9-1.5, allowed to overlap scrub and trees
  - 190 grass clumps (min 0.8 m, scale 0.8-1.25) plus 50 GrassTuft/SeaOats; always random Z rotation. This leaves only small sand gaps.
- Clustering: put trees in groves of 3-6 with Scrub_A/B packed around their edges.
  - Scrub_C and HammockTree_C (sea grape) near the beach and berm.
  - GroundCover_B/C and grass clumps toward the dunes and open sand. GroundCover_A (purslane) on bare low ground and roadside edges.
- Mangroves: water at z=0. Use B/C for continuous belts (their skirts close the strip); A/D at belt ends and the dock for visible roots. Overlap 20-30%.
