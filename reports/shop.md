# Heron's Bait & Tackle (hero shop + road sign)
**What exists:** `assets/shop.blend`, built by `scripts/build_shop.py` with helpers `shop_lib/shop_body/shop_props/shop_roadsign.py`. `verify_shop.py` re-opens the .blend as a check.
- 10 previews in `previews/shop_*.png`: front34, front_elev, porch, back34, aerial, dusk_front, dusk_porch, dusk_lot, roadsign_day, roadsign_dusk. 960x540; 48 spp by day, 64 at dusk. Only back34 and dusk_lot show the latest fixes.
**Collections:**
- `AST_Shop`: 224 objects; 21 lights in `LGT_Shop`. Origin is the footprint centre at z=0; long axis X; porch faces +Y (water). Place at world (-35,44,~1.1).
- `AST_ShopRoadSign`: 20 objects; 4 lights in `LGT_ShopRoadSign`. Origin is the pole base. Its layer collection is excluded in the saved view layer, so link it in the scene yourself. No camera is saved.
**Dimensions:**
- Body 14x9 m on 0.5 m piers with lattice skirt. Walls to z 3.6, ridge about z 5.85 (6:12), 0.6 m overhang.
- Porch y 4.5–8.0, open deck to y≈11.5; front steps reach dock level (z 0.1) by y 12.
- Clear 4x2 m lobster-trap patch behind the back wall: x -6.4..-2.4, y -4.6..-6.6.
- Road sign: 6 m pole; cabinet 2.6x1.5 m at z 4.45; arrow at z 3.75; letter board at z 2.35.
**Tris:** shop 281,854 (budget 500k); road sign 13,676 (budget 40k).
**Re-run:** `"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python scripts/build_shop.py`, about 9 min on CPU with previews.
- Options after `--`: `--norender`, `--fast` (front34 + dusk porch only), `--views a,b`. The .blend is written atomically (temp file, then rename). Verify: same command with `scripts/verify_shop.py`.
**Parameters** (top of build_shop.py):
- SEED=61. Layout: HW/HD, FLOOR_Z, WALL_TOP, PITCH, OVERHANG, PORCH/DECK_DEPTH, POST_X, DECK_OPENING_X/W.
- Weathering and colour: RIDGE_SAG, PEEL_*, REPLACED_P/BLEACHED_P, SIDING/TRIM/SHUTTER.
- Lights: NEON_*, FESTOON_*, PORCH_FIX_*, INTERIOR_*, GOOSE_*, LOT_* (back-wall practicals); road sign: the RS dict.
- Texture phase locks (SIDING_Z0, DECK_SEAM_Y, PORCH_SEAM_X, CORR_*) keep geometry seams on the library textures.
**Materials:**
- Library, via `get_material`: Wood_Painted (siding and trim, tinted with obj.color), Wood_Dock, Wood_Dock_Y, Metal_Corrugated/Galvanized/Painted/Rust, Glass_Window, Plastic_Tint, Rope, Rubber, Concrete_New, Stucco_Painted.
- Also: tinted wood variants (bleached, replaced, bare); M_Shop_Wood_Painted_VGrain (library 'Rot Side' flipped, so vertical trim and posts get vertical grain with an identity transform; all objects except buoy instances are unrotated); own `M_Shop_*` (screen, rust streak, dirt splash, chalky sign paint, chalkboard, terracotta, leaf, netting, water, acrylic); emissives via `emissive_material`.
**Lights:**
- Neon is 12 mm tube geometry: OPEN red/blue, BAIT green, COLD BEER amber/red, pink border on the road sign. Each has a coloured spill light.
- Also: festoon strands, 3 porch globes, 3 gooseneck spots, interior and cooler glow. Area and spot lights are hidden from the camera.
- Lot side (back wall): caged jelly-jar beside the service door, gooseneck over a second ICE chest under the back window, small blue DOCK neon with an amber arrow pointing east toward the dock.
**Still wrong / recent fixes:**
- Fixed: the "floating" Shop_Trim_Vertical islands were real east-end corner boards and casings; the object used to be rotated 90° about Y, so local z was world x. It now has an identity transform (local z max 3.42), so the assembler's island prune can be removed.
- Fixed: the porch globes were built at x=y=0 inside the shop (the white blobs in dusk_porch were festoon bulbs 0.5 m from the camera). Globes are now in their cages at strength 0.15, festoon 4→2. The front and porch previews predate this.
- From front34 the front festoon strand crosses the bottom of the roof sign (perspective).
- The lot gooseneck sits tucked under the eave and reads small from the lot; LOT_GOOSE_V/LOT_GOOSE_W adjust it.
- The road-sign dusk sky reads bright. The interior shows only as shapes through the glass. The OPEN neon is faint by day.
**Deviations from spec:**
- Deck opening at x=+5, lined up with the dock at world x≈-30, not centred.
- Porch is a 0.12-pitch shed roof under a 0.3 m front eave; its boards are Wood_Dock_Y.
- Road sign is double-faced; the arrow points +X.
- Water cistern on the east side; no outdoor shower.
