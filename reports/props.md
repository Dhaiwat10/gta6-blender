# lib_props — third-party props library

**File:** `assets/lib_props.blend` (259 MB, zstd-compressed, written with `bpy.data.libraries.write(..., fake_user=True, compress=True)`). I opened it headless to check it: 34 `AST_Prop_*` collections, 150 images (all packed, none missing), 40 materials, 1.66 M triangles in total.
**Previews:** `previews/props_a_workbench.png` (large items), `props_b_workbench.png` (containers), `props_c_workbench.png` (marine, rocks, driftwood), `props_d_workbench.png` (vegetation). Each sheet has a 1.8 m reference post (orange cylinder at the left).

**Normalisation:** sizes are Poly Haven's measured real-world sizes; every object was checked against that size. Rotation, scale and location are baked into the mesh, so every object has identity transforms and its origin at the prop's footprint centre, z = 0 at the ground. A prop made of several objects shares one origin, so the collection can be instanced as it is. Exceptions:
- **Floating buoys** (BuoyBell, ChannelMarker): z = 0 is the authored waterline, so the hull goes below zero.
- **Photoscans** (rocks, driftwood, vegetation): keep their authored ground plane; the embedded base goes 1–11 cm below z = 0.

Materials are renamed `M_PH_<polyhaven name>` (PBR, UV-mapped, not box-projected). CoveredCar is rotated so its long axis runs along +X. Textures are 1k, except CoveredCar at 2k.

Scale checks passed: chair 0.88 m tall with the seat at about 0.45 m; oil drums 0.88–0.93 m; car 4.38 × 1.79 × 1.41 m; picnic table 0.75 m.

| Collection | What it is | Size X×Y×Z m | Tris | Source id | Author | Licence |
|---|---|---|---|---|---|---|
| AST_Prop_CarCovered | car under a dusty fabric cover, wheels visible (only vehicle found) | 4.38×1.79×1.41 | 12.6k | polyhaven `covered_car` | MP | CC0 |
| AST_Prop_PicnicTable | weathered wooden picnic table with benches | 2.24×3.02×0.75 | 10.2k | `wooden_picnic_table` | Ulan Cabanilla | CC0 |
| AST_Prop_ChairMonobloc | dirty white plastic patio chair | 0.64×0.63×0.88 | 3.4k | `plastic_monobloc_chair_01` | Kuutti Siitonen | CC0 |
| AST_Prop_DrumRed | rusty red 55-gal oil drum (hazard mark) | 0.56×0.56×0.88 | 2.7k | `Barrel_01` | Jorge Camacho | CC0 |
| AST_Prop_DrumBlueSteel | weathered blue steel drum | 0.63×0.64×0.93 | 1.5k | `barrel_03` | Serhii Khromov | CC0 |
| AST_Prop_DrumPlasticBlue | blue plastic water drum | 0.49×0.48×0.88 | 2.7k | `Barrel_02` | Jorge Camacho | CC0 |
| AST_Prop_TrashCanMetal | rusted galvanised bin, lid leaning beside it | 1.78×0.56×0.91 | 14.0k | `metal_trash_can` | GurJas Studios | CC0 |
| AST_Prop_JerrycanRed | rusty red metal jerrycan | 0.35×0.17×0.46 | 20.0k | `metal_jerrycan` | Sean Buckley | CC0 |
| AST_Prop_CrateWooden | old wooden crate with rope handles (lid separate) | 1.17×0.53×0.46 | 5.2k | `wooden_crate_02` | James Ray Cock, Jurita Burger | CC0 |
| AST_Prop_CratePlasticRed | sun-faded red lattice crate | 0.48×0.26×0.27 | 21.7k | `plastic_crate_03` | Pacific Penguin | CC0 |
| AST_Prop_CratePlastic | grey stackable vented crate | 0.51×0.41×0.25 | 5.8k | `plastic_crate_02` | Fabi_G | CC0 |
| AST_Prop_StorageBin | black bin with red lid (stands in for a cooler) | 0.90×0.63×0.43 | 4.1k | `plastic_container` | PierreB3D | CC0 |
| AST_Prop_TrashBag | black garbage bag | 0.53×0.46×0.57 | 4.5k | `trashbag` | Benny Weimer | CC0 |
| AST_Prop_JugGallon | dirty plastic gallon jug (litter) | 0.17×0.13×0.27 | 13.7k | `plastic_bottle_gallon` | Rahul Chaudhary | CC0 |
| AST_Prop_Tyre | old worn tyre, standing on its tread | 0.60×0.16×0.60 | 2.9k | `old_tyre` | MP | CC0 |
| AST_Prop_HandTruck | red sack truck / dolly | 0.59×0.69×1.40 | 13.2k | `hand_truck` | Mutanzom3D | CC0 |
| AST_Prop_BarrierConcrete | weathered concrete road barrier | 1.57×0.44×1.11 | 23.8k | `concrete_road_barrier_02` (LOD0) | Amal Kumar | CC0 |
| AST_Prop_UtilityBox | roadside electrical cabinet | 0.52×0.43×1.12 | 4.4k | `utility_box_01` | James Ray Cock | CC0 |
| AST_Prop_LadderAluminium | folding sectioned metal ladder | 0.66×0.18×2.13 | 29.1k | `ladder_sectioned_01` | MP | CC0 |
| AST_Prop_Lifebuoy | weathered red life ring | 0.78×0.16×0.84 | 10.7k | `lifebuoy` | Hank Kaamura | CC0 |
| AST_Prop_LifeJacket | orange horse-collar life jacket | 0.70×0.18×0.99 | 9.0k | `life_jacket` | PierreB3D | CC0 |
| AST_Prop_BuoyBell | red bell buoy with cage light, marine growth (waterline z=0) | 1.07×0.95×2.66 | 12.2k | `ocean_buoy` | Mateusz Sadek | CC0 |
| AST_Prop_ChannelMarker | red lateral channel marker with daymark (waterline z=0) | 3.00×3.00×6.84 | 13.0k | `lateral_sea_marker` | James Ray Cock, Kuutti Siitonen | CC0 |
| AST_Prop_GardenHose | coiled green hose on wall bracket | 0.47×0.25×0.56 | 11.7k | `garden_hose_wall_mounted_01` | Kuutti Siitonen | CC0 |
| AST_Prop_Lantern | worn wooden hurricane lantern (no emissive) | 0.22×0.23×0.53 | 8.3k | `wooden_lantern_01` | James Ray Cock | CC0 |
| AST_Prop_ConchShell | spider-conch shell for beach dressing | 0.14×0.07×0.05 | 12.5k | `lambis_shell` | Kuutti Siitonen | CC0 |
| AST_Prop_Boulder | weathered boulder (riprap / beach) | 1.27×1.83×1.00 | 66.1k | `boulder_01` (LOD0) | Rico Cilliers | CC0 |
| AST_Prop_RocksSandPatch | sand patch with coastal rocks and pebbles (cut from 739k to 111k tris) | 4.63×3.88×0.54 | 110.9k | `sand_rocks_small_01` (LOD0) | Rico Cilliers, Rob Tuytel | CC0 |
| AST_Prop_Driftwood_Log | long weathered dead trunk, used as driftwood (cut from 102k to 36k tris) | 3.05×0.28×0.29 | 35.6k | `dead_tree_trunk` | Rob Tuytel | CC0 |
| AST_Prop_Driftwood_Branches | 3 gnarled dry branches | 1.06×1.30×0.34 | 16.8k | `dry_branches_medium_01` | Rico Cilliers | CC0 |
| AST_Prop_Veg_CoastalTree02 | windswept twisted coastal tree, reads like buttonwood / sea grape | 4.21×4.07×3.41 | 1.07M | `island_tree_02` (LOD0) | Rico Cilliers, Rob Tuytel | CC0 |
| AST_Prop_Veg_Pachira | 4 tropical shrubs with braided trunks (variant set) | 6.87×1.00×1.90 | 76.9k | `pachira_aquatica_01` | Rico Cilliers, Rob Tuytel | CC0 |
| AST_Prop_Veg_Ferns | 4 fern clumps (variant set) | 1.97×1.72×0.43 | 6.2k (base) | `fern_02` | Rico Cilliers, Rob Tuytel | CC0 |
| AST_Prop_Veg_Anthurium | 6 broad-leaf tropical ground plants (variant set) | 2.81×1.80×0.50 | 4.1k base / 67k with subsurf | `anthurium_botany_01` | Rico Cilliers, Rob Tuytel | CC0 |

**Not found or not delivered**
- **Pickup truck, older car, boat trailer: none delivered.** The Sketchfab source could not be used: the Blender MCP add-on reports protocol 16 against the expected 17, and no Sketchfab API key is set. Updating the add-on needs a Blender restart, which the brief ruled out, and an API key is not mine to enter. Poly Haven has no road vehicles except `covered_car`, so the headlight work was not done: no `M_Emis_Headlight` / `M_Emis_Taillight`, no `LGT_Prop_Pickup`.
- **Re-running Priority 1:** a user or later agent can update the add-on (`uvx mcp-for-blender install-addon`, then restart Blender) and add a Sketchfab key, then re-run the vehicle search.
- **Not on Poly Haven:** palm trees, wooden pallets, traffic cones, wheelbarrow, bicycle, dinghy/rowing boat, anchor, rope coil, a real cooler/ice chest, tackle or fishing gear.
- **Found but not imported:** `island_tree_03` (2.1 M tris). `island_tree_01` was imported and then dropped after the memory warning (1.6 M tris).

**Deviations and notes**
- **Poly Haven toggle:** Poly Haven search was switched off in the add-on. I turned on the scene's `blendermcp_use_polyhaven` checkbox; that scene has since been deleted.
- **Previews:** the coordinator flagged machine memory, so the contact sheets are Workbench renders (960×540, studio light, texture colour), not Cycles 64-spp. Workbench shows each material's diffuse texture only.
- **Anthurium:** its displacement texture was lost from the temporary download folder, so I removed its DISPLACE modifiers.
- **Modifiers kept:** auto-smooth, weighted-normal and subsurf modifiers are not applied.
- **Variant sets:** Pachira, Ferns, Anthurium and Driftwood_Branches are sets laid side by side in one collection; split them out if single plants are needed.
- **Live Blender:** left with one new empty scene and orphan data purged.
