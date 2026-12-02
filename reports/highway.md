# highway: overseas highway + Heron Cut Bridge (spec 4.1 / 4.2)

**Status:** done. `assets/highway.blend` (41 MB) holds `AST_Highway` with the children `AST_Road` (9 objects) and `AST_Bridge` (24 objects). Everything is in world coordinates, origin at 0 and scale 1. **372,778 tris** in total, riprap instances included (budget 500k). A fresh headless reopen passes (`-- --verify` prints VERIFY_OK).
**Re-run:** `Blender -b --factory-startup --python "<ROOT>/scripts/build_highway.py"` takes ~6 min on CPU with 8 previews; add `-- --norender` to build only, or `-- --views road,joint` to render a subset. The modules are `highway_geo.py` (mesh helpers), `highway_mats.py` (materials) and `highway_parts.py` (furniture, riprap, fenders, lights, gauges, preview rig). The parameters are constants at the top of `build_highway.py`, seed 61.

## What exists
- **Road:** `Road_Asphalt_West` (x -700..8) and `Road_Asphalt_East` (352..1300) are 11 m wide with a 2 % crown, 6 mm wheel ruts, edge droop, and a ragged jittered edge with a 7 cm asphalt-lip skirt. Stations are 0.5 m for x -230..480 and 2 m elsewhere. `Road_Deck_Surface` runs barrier to barrier (|y| ≤ 5.6) over x 8..352, which includes 12 m approach slabs, with 5 cm gaps at every joint. `Road_Pavement_Markers` places two-way amber markers every 12 m, 8 % of them knocked off (butyl pad left). `Road_Guardrail_*` is a W-beam (solidify) on I-posts with timber blockouts, button and splice bolts, half post spacing plus an inward transition onto the barrier faces near the bridge, and extruder end terminals with yellow/black sheeting at x = -90 and 450.
- **Girder:** `Bridge_Girder` is a trapezoidal box (5 m soffit, inclined webs, haunches, wings out to ±6 m, 2.1 m deep). It has a fascia with a drip notch and is split into 9 spans with 12 match-cast segments each. Each segment joint is a real 16 mm groove, and each segment and span has its own tint.
- **Barriers:** `Bridge_Barriers` are F-shape (0.85 m tall, 0.40 m base, real 75 mm / 55° / 84° traffic face), with V-groove construction joints every ~5.9 m, open joints and chamfered ends at every expansion joint, and continuation on the wing walls.
- **Expansion joints:** `Bridge_Expansion_Joints` sit at all 10 joint lines (8 piers + 2 abutments): strip-seal steel armour plates with bolt heads, a neoprene V gland, and sliding galvanized cover plates over the barrier gaps. `Bridge_Scuppers` are 36 deck grates with a downspout and collar under the wing.
- **Piers:** `Bridge_Pier_01..08` are hammerheads (chamfered 1.8 × 3.0 m column, 6.6 m tapered cap, 4 bearing pedestals) on chamfered 7.0 × 4.5 m footings (top +1.0, bottom -8.5), with a bevel modifier. Heights from footing top to cap top run 1.62 / 2.95 / 4.46 / 5.47 m, mirrored. Tint, joint-leak strength and guano differ per pier. `Bridge_Bearings` holds elastomer pads with steel plates (40).
- **Abutments:** `Bridge_Abutment_W/E` each have a seat block, backwall, cheek walls and U wing walls x 7.5..20 (332.5..352.5 for the east one) at |y| 5.6..6.1.
- **Riprap:** `Bridge_Riprap_W/E` are Geometry-Nodes instancers: 1031 + 581 rocks taken from 7 unique angular hull rocks (0.42–1.0 m, scale 0.85–1.15, random tilt), with larger rocks toward the toe and down to z ≈ -1.7. `Bridge_Riprap_Bed_W/E` is a thin rock bed. The source rocks live in `SRC_Highway_Rocks`, which is not linked to the scene (fake user) and comes along automatically on append.
- **Navigation span:** `Bridge_Fender_W/E` are timber fender walls (piles at ≤2.3 m, 3 walers, cap timber, rubbing strips, angled ends) plus 7-pile dolphins with wire-rope wraps. `Bridge_NavLights_Green` has 2 lanterns hung under the wings at x = 180, and `Bridge_NavLights_Red` has 4, one on each dolphin. `Bridge_Clearance_Gauges` are 2 boards with foot ticks and numerals 12–22 ft, reading against 6.90 m clearance at z = 0. There are no light objects, so there is no `LGT_` collection.

## Materials
- **Authored:**
  - `M_Road_Asphalt`: everything is procedural from object x/y:
    - aggregate chips and bleached binder
    - polished dark wheel paths
    - oil-drip lane centres
    - transverse and longitudinal cracks, mostly tar-snake sealed
    - map cracking
    - rectangular patches with sealed outlines
    - sand drifts at the edges and edge ravel
    - thermoplastic lines per spec 4.1: raised, ragged-edged, worn and cracked
  - `M_Road_BridgeDeck`: tined concrete, the same markings, rubber in the wheel paths, and dark/rust staining at every joint and around the scuppers.
  - `M_HW_JointSteel`, `M_HW_Marker_Body/Lens`, `M_HW_GaugeBoard/Numerals`, `M_HW_DrainHole`, `M_HW_TerminalSheeting`, and `M_Emis_NavGreen/NavRed` (strength 4 × LIGHTS_ON).
- **Library** (all came from the real `lib_materials.blend` on the final run): `M_Metal_Galvanized`, `M_Metal_Rust`, `M_Rubber`, `M_Coral_Rock`, `M_Wood_Pile`, `M_Metal_Painted` (lantern housings, `obj.color` dark).
- **Deviation:** the structure uses **`M_HW_Concrete`**, a copy of the library `M_Concrete_New` made at build time. Its waterline, drips and texture are untouched; I added attribute-driven segment/pier tint, joint-leak streaks, scupper weeps on the fascia, tyre scuffs on the barriers and guano. If `M_Concrete_New` changes, re-run this script, because a name swap at assembly would not pick up the change. `reports/materials.md` has no orientation notes that apply to these objects.

## Cross-agent issues (please route)
- **Terrain clash:** `terrain_fn.py` starts the end-of-fill slope at road level at x = 20 / 340 and drops it at 1:2. That puts ground at about 4.1 m right under the first girder segment (soffit about 2.4 m) and buries my abutment seats. The fill should instead follow the spill-through slope my riprap is built on: z = 1.9 − 0.5·t, where t is the distance in front of the seat face at x = 21.4 / 338.6, never below the natural ground, for |y| < 12. That rule is `highway_parts.design_cap()`. Between x 7.5..20 and 340..352.5 the fill sits inside my wing walls at road − 0.12.
- The riprap samples `terrain_fn.height()` capped by that slope, so if the terrain changes much, re-run `build_highway.py`.

## Still weak
- The girder soffit is fairly uniform at a distance.
- The preview water is an opaque mirror, so underwater riprap and footings are not judged.
- The road markings stop at the land ends with no intersections.
- West riprap mostly covers the land tip, because the shoreline in terrain_fn is about 16 m from the seat. The east riprap does run into the water.
- Previews are `previews/highway_{road,under,aerial,side,joint,footing,abutment,dusk}.png`.
