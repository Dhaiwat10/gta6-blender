# Houses of the key (`assets/houses.blend`, 76 MB)

The five buildings are fully procedural and nothing was downloaded. Each one is its own `AST_*` collection with a child `LGT_*` collection and a root Empty `<name>_Root` that parents every object. The origin is at the centre of the footprint (body plus porch) at ground level, z = 0. The long axis runs along X and the front faces +Y. Scale is applied on every object (verified 1,1,1).

**All five sit at the world origin in the file, overlapping each other.** Append or instance one collection at a time and move its root.

| Collection | Footprint (m) | Floor / eave / ridge / top (m) | Tris (budget) | Siding tint (linear `obj.color`) |
|---|---|---|---|---|
| AST_StiltHouse_A | 12.0 x 9.4 (house 10 x 7, wrap porch 2.4 front + 2.0 east) | 2.70 / 5.65 / 7.38 / 7.36 | 23,268 (90k) | conch pink (0.88,0.42,0.37), teal Bahama shutters |
| AST_StiltHouse_B | 9.5 x 9.4 (+1.2 m stair landing east) | 2.88 / 5.28 (porch) / 7.60 / 8.84 (tank) | 31,700 (90k) | key-lime (0.80,0.78,0.30), white shutters, roof (0.16,0.30,0.22) |
| AST_StiltHouse_C | 11.0 x 11.0 (house 11 x 8, porch 3.0) | 2.52 / 4.95 (porch) / 8.71 / 8.72 | 30,448 (90k) | sky blue (0.30,0.55,0.82), white louvred shutters |
| AST_Cottage_A | 10.3 x 6.0 (house 7 x 6 + 3.3 m carport) | 0.36 / 3.19 / 4.07 | 10,160 (50k) | seafoam stucco (0.46,0.72,0.60) |
| AST_Shed_A | 8.8 x 4.0 (shed 6 x 4 + 2.75 m lean-to) | 0.10 / 2.60 / 3.35 | 15,344 (25k) | rust |

All trim is white (0.84,0.84,0.80). The total is 110,920 tris.

**Stilt houses**
- **A:** hip roof over the house and its wrap-around porch, round concrete piles, sash windows, satellite dish, window AC, a storm panel on one back window, two kayaks on sawhorses, crab traps, washing line.
- **B:** broken-pitch gable (6:12 over the house, 2.5:12 over the porch) in a faded green painted roof with modelled corrugation. White CBS columns, jalousie windows, Bahama shutters, a CBS storage room underneath with a bare-bulb light, concrete parking slab, lattice skirt, water tank on a stand on the roof, and a TV-glow window.
- **C:** conch style with 3.4 m walls, a steep 8:12 gable and a 3 m porch with exposed rafter tails. Tall 6-over-6 sashes, attic gable windows, window AC, a skiff on a trailer underneath, washing line, lattice, kayak.
- **Shared details:** fascia, soffits/beadboard ceilings, gutters and downspouts, ridge caps, frieze and skirt bands, corner boards, rim band, joists and girders, porch posts with railings and balusters, ceiling fans, chairs, meter box with conduit, trash cans, hose reel, buoys.
- **Stairs:** 0.18 m rise and 0.28 m going (A 15 risers, B 16, C 14), with stringers, open treads, handrails and balusters.

**Cottage and shed**
- **Cottage:** low 3:12 hip roof, aluminium awning/jalousie windows, Bahama shutters on the west side, door canopy, concrete stoop with one 0.18 m step, carport on galvanised posts.
- **Shed:** the rusty sheets are modelled with real corrugation, with a few flat galvanised replacement sheets carrying rust-streak decals. Sliding doors, a four-pane window, an interior bench, shelves and an old outboard. The lean-to holds drums, lumber and traps.

**Weathering:** slight lean (2–12 mm/m) and roof sag (3–9 cm), applied to the walls, trim and roof. Rust-streak alpha decals sit 6 mm above the galvanised roofs. Each pile has a ground-stain decal at its base, and the AC units have drip stains below them.

**Lights:** windows use `M_Emis_House_Warm` (1.1), `_Soft` (0.7) and `_TV` (0.6). These are `common.emissive_material` with LIGHTS_ON, plus a diffuse room surface so they read by day. About half the windows on each house are lit. Every window has a room box with curtains or a blind behind it, so no window shows a void. Bulbs use `M_Emis_House_Bulb` (12). There is one area light per porch lamp (2–2.5 W), one under B's house (2.5 W), and the shed door (2 W) and interior (6 W).

**Library materials used:** Wood_Painted, Stucco_Painted, Metal_Corrugated (_X/_Y for slope direction), Metal_Galvanized, Metal_Rust, Metal_Painted, Concrete_Old/New, Wood_Dock (_Y), Glass_Window, Plastic_Tint, Rubber, Fiberglass_White, Rope. No placeholders.

**Asset-specific materials:** M_House_Interior_*, M_House_Curtain_*, M_House_Screen, M_House_RustStreak_X/Y/Z, M_House_GroundStain, M_House_Drip.

**Re-run:** `"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_houses.py"` takes about 75 s plus any wait for a slot. Options after `--`: `--only A,B,C,Cottage,Shed`, `--views lineup,a34,aerial,far,dusk|none`, `--nosave`. The modules are `houses_lib.py` (parts, materials), `houses_parts.py` (walls, windows, roofs, porch, stairs, clutter), `houses_defs.py` (the five buildings; tints, lean, sag and roof colour are constants at the top) and `houses_shed.py`.

**Previews:** `previews/houses_lineup.png` (from 25 m with a 15 mm lens and a 1.8 m post), `houses_{a,b,c}_34.png` (15 m, eye level), `houses_{cottage,shed}_34.png`, `houses_aerial.png`, `houses_120m.png` (70 mm lens), `houses_dusk.png`.

**Still weak or deviating**
- **Waterline bands in previews:** Concrete_Old, Metal_Rust and Stucco_Painted draw waterline bands in world space. With the preview ground at z = 0 the slab and pile bases look wet and the shed has a pale salt band. At the scene's real ground height (about 1.2–1.5) this shifts, so check it after placement.
- **Roof corrugation:** galvanised roofs are flat slabs with texture corrugation, so the eave edges read thin up close. Only B's painted roof and the shed have modelled corrugation.
- **B's roof material:** it uses Metal_Painted with modelled ridges instead of Metal_Corrugated. This is a deliberate deviation for colour variety.
- **Line-up preview:** the 15 mm lens is needed to fit all five from 25 m, so the frame edges are stretched.
- **Paint chips:** the library paint chips are heavy on the siding.
- **Window positions:** side-wall windows sit at the wall thickness from the corner. The side walls were inset to remove a black shadow band at the corners caused by coplanar overlaps.
