# dock: seawall, timber dock, tiki hut — `assets/dock.blend` (67 MB)

**Re-run:** `"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_dock.py"`. It builds from nothing, renders 9 previews and saves. It takes ~6.5 min on CPU (the build itself takes 2 s; the rest is renders). Options after `--`: `--views a,b`, `--noprev`, `--skip props,tiki,wall`. Modules: `dock_geo.py` (mesh builder, text, rocks, lights), `dock_mats.py`, `dock_structure.py`, `dock_props.py`, `dock_tiki.py`. Parameters are constants at the top of each module, seed 6107.

**Verified headless after the final clean run.** The file opens and contains the collections below. No object has unapplied scale, and no material is a placeholder (the library was present).
- **`AST_Dock`**: 255 objects, **200,876 tris** (budget 600k), world coordinates. Its child **`LGT_Dock`** holds 57 lights: 51 festoon bulbs at 16 W (r 2.4 cm), 2 pedestal globes at 45 W, a cool-white area light over the fish station (70 W, 0.62 x 0.06 m), and 2 green underwater spots (90 W, 70°) aimed down and out from the T-head piles at z -0.45.
- **`AST_TikiHut`**: 100 objects, **111,492 tris** (budget 250k). Its origin is the footprint centre at ground level, front toward +Y. Its child **`LGT_TikiHut`** holds 18 lights: 2 lanterns at 35 W and 16 rope-light points at 5 W. In the saved file this collection is excluded from the view layer. Previews show it through `PRV_TikiHut_Instance` at (-52, 51, 1.1).
- `PRV_Preview` and `PRV_Dock_Standins` (water, ground slab, shop box, shop-deck slab, tiki instance) are preview-only. Append only the `AST_*` collections.

**Seawall**
- 94+ individually jittered 0.6 m sheet-pile panels running from z -2.4, under a swept 0.4 x 0.6 m cap with an overhang, a chamfer and expansion joints every 7–9.5 m.
- Rounded returns (r 1.5 m) at both ends turn **landward (south)** with 1.6 m legs.
- Rusty tie-rod plates with nuts every 2.4 m. PVC weep holes with algae and rust streak decals. Run-off drips under the cap.
- A cracked section at x -45.6..-42.9: a mortar patch with embedded coral rocks, and crack ribbons running into the cap.
- Also: 2 strapped timber fender piles, a rusty gooseneck ladder at x -40.6, 2 mooring rings, 4 cleats on the cap, and 68 riprap rocks (6 unique meshes, instanced) around both returns.

**Dock**
- About 70 round piles (r 0.14 ± 10%, out of plumb 0.3–1.6°, bowed, noisy) down to z -4.0. Tops vary: about 25% stand 1–1.9 m above the deck. Some carry grey-white cone caps, others rope whipping.
- Framing: double headers bolted through the piles, X-bracing in every bent, longitudinal braces, 4 stringers, fascia boards, timber rub rails with a rubber D-strip on the T-head and fingers, and galvanised through-bolts with washers and nuts.
- Decking: about 560 boards, 0.133 m with 7 mm gaps. Board ends are uneven; about 8% are warped (bow, cup, twist) and about 5% are replaced boards (`M_Dock_Wood_Replaced`, slightly proud).
  - The boards are phase-aligned to the `M_Wood_Dock` texture's 14 cm planks, including the library offset.
  - They are split over 6 objects per section, each with a different texture shift, so the texture's butt joints are staggered.
- Layout: main pier (-30, 58.45→92), T-head 14 x 3, two 6 x 1 fingers at y 68.95 and 77.95 (east side).
- Fittings: 33 cleats (instanced), festoon posts with sagging wire on the west side, 2 power/water pedestals, the fish station (fibreglass top, sink, faucet, corrugated roof, tube light, green hose on a hook), the life ring post, and a NO WAKE sign facing east.
- More fittings: the hand-lettered BAIT - ICE - FUEL board facing the water, a generic fuel pump on the T-head with "MARINE FUEL" lettering, hose and nozzle, 7 tyres and 3 vinyl fenders on ropes, a galvanised dock ladder, 2 dock boxes, 4 buckets, a cooler, 2 rods in holders, and 3 Flemish coils with tails to cleats.

**Tiki hut** (roof 6 x 6 m, posts at ±2.35, eave about 2.1 m, apex 5.6 m)
- Peeled-log posts with knee braces and rope-lashed plates, tie beams and a king post.
- Underneath: hip and jack pole rafters with lashings and battens.
- Roof: a thatch shell, then about 11 courses of overlapping blade strips, 3 shaggy eave layers with long stragglers, bent hip caps and a bound apex crown.
- Bar: U counter, 6 stools, a back shelf with about 50 glass bottles, ceiling fan, 2 lanterns, rope lights, glass floats, and a hand-painted sign on the counter front.

**Materials used:** `Wood_Dock`, `Wood_Pile`, `Concrete_Old`, `Concrete_New`, `Coral_Rock`, `Metal_Galvanized`, `Metal_Rust`, `Metal_Painted`, `Plastic_Tint`, `Rubber`, `Rope`, `Thatch`, `Wood_Painted`, `Fiberglass_White`. Asset materials are `M_Dock_*` and `M_Tiki_*`. Emissive materials are `M_Emis_Dock_*` and `M_Emis_Tiki_*`.

**Previews (`previews/dock_*.png`):** aerial, thead, boat, seawall, deck, tiki_ext, tiki_int, dusk_dock, dusk_tiki.

**Deviations from the spec**
- **Landing between the shop and the pier.** The shop-deck opening is at x ≈ -35 but the pier is at x = -30. A 7.8 x 2.67 m landing deck (x -36.6..-28.8, y 55.78..58.45, z 1.2, resting on the cap and on a pile bent) bridges them. The main-pier deck therefore starts at y 58.45. Steps 1.8 m wide at x -35.9..-34.1 have one tread at z 1.4 and handrails, and meet the shop deck at y 55.5, z 1.6.
- **Returns turn south.** The terrain agent should run the shore into the return legs: x -63.5 / -4.5, y 52.9..54.5.

**Gotcha for assembly**
- Inside an *instanced* collection, Object Info > Color returns the **instancer's** colour, so tintable library paints render white.
- The tiki asset therefore uses fixed-colour copies made by `dock_mats.fixed_tint()`.
- `AST_Dock` still uses `obj.color` (it is appended in world coordinates, so this is fine).

**Still weak / unfinished**
- Festoon pools on the deck are subtle at dusk.
- The rust and algae streak decals are faint next to the library's own drips.
- The texture's plank end joints still show inside 2.4–3 m boards.
- There are no nail heads.
- The green underwater lights cannot be judged against the opaque stand-in water.
- The library band on `Wood_Pile` is world-height and also reaches the tiki posts' feet; it is barely visible at z 1.1.
- CPU previews are slow: tiki_int takes about 100 s.
