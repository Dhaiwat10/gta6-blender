# Old railway viaduct (spec 4.3): report

**Output:** `assets/viaduct.blend` (34 MB, because the library textures are packed in). It has collection `AST_Viaduct` (133 objects) with child `LGT_Viaduct` (6 area lights). Everything is built in world coordinates and every mesh has scale 1. The preview rig (`PRV_*`) and cameras (`CAM_Viaduct_*`) sit outside `AST_*`.

**Re-run:** `"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_viaduct.py"`. Add `-- --noprev` to skip renders, or `-- --views=three,arch,...` to pick views. A full run takes 7 min on CPU with 10 previews; the build alone takes about 15 s. After saving, the script reopens the file and checks the collections, the VEG empties and the lights.

**Code:** `build_viaduct.py` (constants, assembly, previews), plus my helper modules `viaduct_parts.py` (structure), `viaduct_props.py` (furniture) and `viaduct_lib.py` (mesh, boolean and material helpers). Fixed seed `SEED = 1916`.

## What exists
- **Arches:** piers every 16 m (x = -10 + 16k). Each arch is a segmental ring with R 7.91 m, 13 m clear span, springline 0.6, crown intrados 4.0 and a 0.55 m thick ring standing 13 cm proud of the spandrel. Solid spandrels, a projecting coping (top z 4.65), and pilaster piers 3 m thick with pointed cutwaters (nose 1.35 m) and a sloped cap. Below the cutwaters is a two-step base down to z -8.6, with batter, offset pour-lift lines and wave-eroded necking at the waterline.
  - Instancing: 3 pier meshes and 4 span meshes, each placed rotated 0 or 180°, in an order where neighbouring spans never share a mesh (piers, by rule, never use the same mesh-and-rotation twice in a row).
  - Damage: each variant has its own exact-boolean spalls on the soffit arrises, coping and noses, delaminated soffit patches with a rebar grid, and rusty rebar inside some spalls. Every boolean is checked by volume and retried if it fails (35 of 35 passed).
- **Abutments:** a blunt west abutment (x -12.65 .. -8.5) and an east abutment (x 375.5 .. 378.6). The removed pier at 166 is left as a submerged stump (top z -2.4) with rubble on it.
- **Road deck:** 6.0 m wide, 0.25 m slab, top at z 5.2, on rusty I-beams (0.315 m deep) every 1.6 m that cantilever 0.67 m past the arch faces.
  - West: intact slabs, one per span, with expansion joints, a wobbly edge, edge spalls and rebar.
  - East: broken into tilted pieces with gaps. 11 cantilever edge pieces have fallen away, leaving bent or rusted-off beam ends and rebar hanging from the broken edge.
  - Kerbs come in segments, with 2 missing pieces on the west and about 25 % missing on the east.
- **Railing:** concrete posts every 2.667 m (16/6) with two rails made from real rail-profile sections, bolted on.
  - West: complete, with small jitter and a cross railing at the west end that leaves an opening for the stair.
  - East: posts lean (up to about 19°), some are broken stumps with rebar sticking out, some are gone. Rails are present, missing, or hang bent onto the deck or over the edge.
- **Missing section (x 150 .. 182):** jagged fracture faces on the arch and deck at x ≈ 152.6 and 179.4, with dozens of bent bars sticking out, a rail hanging into the gap, and rubble, a slab chunk with bars and a beam fragment poking out of the water at both pier bases. On the west stub there is a chain-link barricade (x 147.3, with a torn corner) and a hand-lettered "END OF PIER" plywood sign.
- **Fishing pier:** 6 gooseneck lamps (emissive `M_Emis_Viaduct_Lamp` plus an AREA disc light of 110 W each), 4 timber benches, 26 rod holders, a fish-cleaning table with sink and tap, and 3 rusty 55-gal drums. At the west end: a timber stair (21 risers with a landing, down to z 1.35 toward -X) and a painted sign arch reading "HERON CUT" / "FISHING PIER" (text converted to mesh, letters jittered, Bradley Hand Bold).
- **Vegetation markers:** `VEG_Viaduct_01..16` are Empties on the east deck with custom property `veg`: 11 "shrub" (at fallen edges and cracks) and 5 "grass" (in cracks).
- **Triangles:** 290,537 unique and **474,951 rendered** counting instances, which is under the 500k budget.

## Materials
- **From the library (`get_material`):** `M_Metal_Galvanized`, `M_Wood_Dock`, `M_Wood_Painted` (tinted with `obj.color`), `M_Metal_Painted` (lamp shades).
- **Derived from the library:**
  - `M_Viaduct_Concrete` is a copy of `M_Concrete_Old`, which keeps its waterline band, with these added on top in world space:
    - darker soffits with lime runs along cracks
    - rust bleeding below each beam and rail fixing
    - guano on ledges, plus streaks below the coping, pier caps and post tops
    - board-form and lift-line bump
    - deck stains, hairline cracks, tar patches and a foot-worn paler middle
  - `M_Viaduct_Rust` is `M_Metal_Rust` with guano added.
  - Both carry `base_material` / `built_on_placeholder` custom properties. Either way they will not be swapped by name, so **if the library changes, re-run this script.**
- **My own:** `M_Viaduct_SignPaint_Cream` / `_Red`, and `M_Viaduct_ChainLink` (procedural alpha diamond mesh, which needs the UVs on the fence plane).
- **Previews:** the final previews use the real `lib_materials.blend`.

## Previews (`previews/viaduct_*.png`)
- The six requested: `three`, `arch` (water level under the north edge looking along), `walk`, `gap`, `aerial`, `dusk`.
- Extra close-ups: `detail`, `west` (stair and sign arch), `barricade`, `east` (abandoned deck).

## Deviations / still weak
- The stubs reach about 2.6 m into the missing section (x ≈ 152.6 and 179.4), so the fracture breaks through the arch springing rather than exactly at the pier centre.
- From the spec's three-quarter camera the north faces are backlit (the day sun is at 215°), so that view reads flat. The `detail` and `arch` views show the relief.
- Deck crack lines are procedural and look slightly web-like up close.
- Rebar is real-size (r ≈ 1–1.6 cm), so it is subpixel beyond about 25 m.
- The lamp-light pools are modest against the bright early-dusk sky.
- The stair foot is at z 1.35. Terrain under it (around x -19.5, near the parking pad) should be about 1.2–1.5.
