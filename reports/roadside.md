# Roadside furniture and utility line: `assets/roadside.blend` (49 MB)

**Re-run** (about 3.5 min including 16 previews): `"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_roadside.py"`, with options `-- --views a,b`, `--noprev`, `--nosave`, `--parts poles,signs,props`. A partial `--parts` build does not save. Modules: `rs_geo` (mesh builder, primitives, text), `rs_mats`, `rs_lum`, `rs_poles`, `rs_signs`, `rs_props`, `wires.py`. Seed `SEED=6161`; the parameters are constants at the top of each module. Fully procedural; the sign text is real geometry from the macOS DIN Alternate/Condensed fonts (hand-painted "61": Bradley Hand), converted to mesh, so the file has no font dependency.

**Contents:** 26 `AST_*` collections, 75.5 k tris in total. Every origin is the base centre at ground level (z = 0), long axis +X, front +Y, scale 1. Previews are `previews/roadside_*.png`.

| Collection | Tris | Size (m) | Notes |
|---|---|---|---|
| `AST_UtilityPole_A` | 11.0 k | 12.2 tall, arm 3.05 | transformer (25 kVA), 2 fused cutouts, arrester, riser with U-guard and terminator, jumpers |
| `AST_UtilityPole_B` | 7.7 k | 12.2 | galvanised steel crossarm, 1.75 m street-light arm, cobra head, `LGT_UtilityPole_B` spot; leans 0.7° |
| `AST_UtilityPole_C` | 7.6 k | 12.2 (guy reaches 6.6 m to -Y) | guy with fiberglass strain insulator, anchor eye and yellow guard; comm terminal box; leans 1.1° |
| `AST_UtilityPole_Water` | 8.0 k | z -8.0 .. +13.7 | 4 square 14 in piles to z = -8, 1.76 m pile cap with top at z = +1.5, grout collar, pole on the cap, origin at the waterline |
| 7 signs + `AST_Delineator` | 0.6–1.8 k each | MUTCD sizes | mile marker 12x24 in "MILE"/"61"; speed limit 24x30 in; no-passing pennant 36x48x48 in; narrow bridge and wildlife 30 in diamonds; "NEXT 3 MILES" plaque 24x18 in; fishing pier 48x24 in; "HERON CUT" 72x24 in on two posts |
| `AST_StreetLight` | 2.2 k | lens at 9.2 m, arm reaches 2.3 m toward +Y | `LGT_StreetLight` spot 1000 W, 128° |
| `AST_ParkingLight` | 2.1 k | 5 m timber pole | barn-style yard light, `LGT_ParkingLight` spot 320 W |
| `AST_PicnicTable` | 2.4 k | 1.83 x 1.61 x 0.76 | |
| `AST_TrashBarrel` | 3.4 k | Ø 0.59 x 0.88 | |
| `AST_Bollard_Timber_A/B/C` | 94–258 | 0.75 / 0.60 / 0.90 tall | leans 2° / 6° / 1°; C is square |
| `AST_ParkingStop` | 0.6 k | 1.83 x 0.23 x 0.13 | chipped |
| `AST_Mailbox` | 1.7 k | box top 1.34 | hand-painted "61" on both sides |
| `AST_NewspaperBox` | 1.0 k | 1.09 tall | |
| `AST_IceMachine` | 1.4 k | 1.52 x 0.80 x 1.95 | lit "ICE" header: `M_Emis_IceSign` / `M_Emis_IceLetters` |
| `AST_KayakRack` | 1.8 k | 2.05 x 1.10 x 1.74 | three padded tiers |
| `AST_Fence_Rope` | 2.6 k | 6.0 m run, 4 posts | |
| `AST_BoatTrailer` | 10.5 k | 6.6 x 2.0 | |

Not built: the optional `AST_VendingCooler` and `AST_Dumpster`.

**Lights:** every emissive (`M_Emis_PoleLED`, `M_Emis_StreetLED`, `M_Emis_YardLight`, `M_Emis_IceSign`, `M_Emis_IceLetters`) comes from `common.emissive_material` and keeps its `LIGHTS_ON` switch. I added a diffuse base to each so the lenses read as frosted diffusers in daylight.

**Attachment points (identical on every pole):**
- **Line direction:** conductors run along the pole's local ±X, so a pole placed with zero rotation suits a W–E line. The crossarm spans local Y and the road side is +Y.
- **Empties:** `WIRE_phaseA` (y = -1.30) and `WIRE_phaseC` (y = +1.30) are on the crossarm insulators, about 11.5 m. `WIRE_phaseB` is on the pole-top pin, about 12.2 m. `WIRE_neutral` is on the -Y spool at 9.0 m and `WIRE_comm` on the -Y bracket at 6.4 m. All heights are above the pole base; the water pole adds 1.5 m.
- **Names:** object names must be unique in one file, so each empty carries a variant suffix: `WIRE_phaseA.A`, `.B`, `.C`, `.W`. The base name before the first `.` is identical on every variant, and each empty also has the custom property `wire_point = 'phaseA'` etc.

**`wires.make_wires`:**
```python
import sys; sys.path.insert(0, str(common.SCRIPTS)); import wires
objs = wires.make_wires(pole_objects, coll, sag=0.018, seed=1, segments=36, keys=wires.KEYS, lashing=True, name='Wire')
```
- `pole_objects` is the poles in order along the line. Each item can be a collection-instance Empty, a Collection, or an object hierarchy. Attachment positions are read through the instance's `matrix_world` and the collection's `instance_offset`, and the function updates the view layer first, so it works on freshly placed instances.
- `sag` is the midspan sag as a fraction of the horizontal span (0.018 gives 0.8 m at 45 m), or a dict `{'phase', 'neutral', 'comm'}`. The neutral sags 15 % and the comm cable 30 % more than the phases. Each span varies by ±10 % and each wire by a further ±8 %, plus a few cm of sideways sway.
- Each span is a true catenary.
- It returns 7 bevelled-curve objects, one per wire key with one spline per span: phases 18 mm, neutral 14 mm, comm = 9 mm messenger + 30 mm black cable + a 2 mm lashing helix at 0.4 m pitch.
- It creates `M_Wire_*` materials if they are missing. I verified it on appended, rotated instances of A, B and Water.
- For the spec layout, use 45 m spacing at y = -11 on land and 64 m at y = -14 over water with sag of about 0.02.

**Materials:**
- Library: `Concrete_New` (base of my `M_Pole_Concrete`, which adds rust bleed under every hardware height, weathering streaks and a base splash), `Concrete_Old`, `Metal_Galvanized`, `Metal_Rust`, `Metal_Painted`, `Wood_Pile`, `Wood_Dock(_Y)`, `Plastic_Tint`, `Rubber`, `Rope`, `Glass_Window`, `Chrome`, `Limestone_Gravel`.
- My own: `M_Sign_*_Face/_Legend` (faded retro-reflective sheeting with sun crazing, grime streaks below the bolts, bump dents, micro-prism sparkle), `M_Sign_Back`, sticker remnants, insulators, wires, carpet, liner, lenses.

**Important for assembly: tinting through `obj.color` does not survive collection instancing.** I tested it: inside a collection instance, Cycles reads Object Info > Color from the instancing Empty (white), not from the object. An instanced red-tinted cube rendered white. This will affect every agent's tintable assets. For my assets, `rs_mats.bake_collection_tints()` gives each tinted object its own copy of the material (and of the nested node group) with the colour baked in. These copies are named `M_Metal_Painted_t<hex>` etc. and cover 15 slots; `obj.color` is still set.

**Deviations and known issues:**
- Previews put the ground at z = 1.5, because the library waterline bands are in world space. The dusk preview reads bright under the preset's +4.5 exposure, so the light pools are visible but modest.
- Sign dents are bump only, not geometry.
- The cobra head housing is somewhat boxy.
- No osprey nest on the water pole.
- The guy on pole C points to local -Y (away from the road); rotate the instance if it would hit something.
- `M_Wood_Pile` texture repeat shows on the crossarm close up.
- The scratchpad turned out to be shared with other agents. My scratch `verify.py` and `probe.py` collided with files of the same names; the `verify.py` write replaced another agent's existing scratch file, and someone later overwrote my `probe.py`. My later files are in `roadside_agent/`.
