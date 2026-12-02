# Material library and HDRIs

## Deliverables
- `assets/lib_materials.blend` is 142 MB. It holds 26 materials (the 22 names in the spec plus 4 orientation variants) and 6 node groups (`NG_*`). Every material has a fake user. The 61 images are all packed, all 2048 px, and the file has no objects. It was written with `bpy.data.libraries.write(..., fake_user=True)` and checked headless.
- Build scripts: `scripts/lib_nodes.py` (node builder and shared groups) and `scripts/build_lib_materials.py` (materials and `write_library()`). `scripts/contact_sheet.py` builds the preview scene.
- Previews in `previews/`, all 960x540, 64 samples, denoised:
  - grid sheets: `lib_materials_{ground_a,ground_b,wood,organic,metal_a,metal_b,misc,tint_a,tint_b,tint_c}.png`
  - waterline walls standing in water: `walls_a`, `walls_b`
  - top-down orientation check: `orientation_top` (image up = +Y)
- HDRIs: `textures/*.hdr` at 4k, `textures/hdri_info.json`, and the checks `previews/hdri_check_*`.
- The live Blender is left with one empty `Scene` (no objects; World is empty) and an unsaved file. Blender is still running.

## How to use
- Link or append from `lib_materials.blend` > Material. Use **Append** for any material whose node values you want to change per scene.
- **No UVs are needed.** Every material projects triplanar in **object space, in metres**, so textures keep real-world scale. Avoid non-uniform object scale (apply it): object space includes the scale, so a scaled object stretches the texture.
- **How this differs from Image Texture BOX mode, and why:** BOX projection cannot carry tangent-space normal maps (there are no UV tangents) and cannot rotate the top projection for the variants. So I sample 3 FLAT projections per map, blend them with |N|^8 weights, and combine the normals with a UDN blend that is then transformed object→world (`NG_TriCoords`, `NG_TriMix`, `NG_TriNormal`). Height goes to a Bump node; the material Displacement setting is Bump only.
- Each material shifts its texture by a fixed offset (`offset` in `triplanar()`), so texture borders such as formwork seams and corrugation laps do not land exactly on object origins.
- **These effects are evaluated in world space** (`Geometry > Position`), so they assume a **static scene**:
  - large-scale noise breakup (`NG_Macro`)
  - waterline bands (`NG_Waterline`)
  - paint fade, chips and dirt (`NG_Paint`)

  Moving an object makes its pattern swim. Identical copies get different chips and dirt for free, which is why I chose world space.
- **Waterline** uses world z, with sea level at 0:
  - wet dark algae band from -0.5 to +0.5 with a sharp, wavy top edge
  - salt crust and barnacles up to +1.2
  - drip streaks below that

  The group inputs are exposed as `Water Z`, `Wet Top`, `Salt Top`, `Salt Amount`, `Drip Amount` and `Barnacles`.
- **Tintables** (Wood_Painted, Metal_Painted, Plastic_Tint, Stucco_Painted) take **Object Info > Color** (`obj.color`, which is linear):
  - `(1,1,1,1)` renders as clean white paint.
  - Paint gets UV/salt fade toward chalky, world-space dirt, and chips that show the substrate (grey wood, rusty steel, grey plaster).
  - Set pastels as **linear** values, e.g. seafoam (0.40, 0.72, 0.74) or coral-peach (0.92, 0.55, 0.42). sRGB hex values entered directly come out washed out.
  - AgX desaturates very pale pastels, so push the saturation a little.
- No material is emissive.

## Orientation (verified in the top-down render)
| Material | Top faces (+Z) | Side faces |
|---|---|---|
| `M_Wood_Dock` (= `M_Wood_Dock_X`) | planks run along **object X** | planks horizontal |
| `M_Wood_Dock_Y` | planks run along **object Y** | planks horizontal |
| `M_Metal_Corrugated` (= `M_Metal_Corrugated_Y`) | ridges run along **object Y** | ridges **vertical** |
| `M_Metal_Corrugated_X` | ridges run along **object X** | ridges vertical |
| `M_Wood_Painted` (siding) | n/a | boards horizontal (constant Z) on X- and Y-facing walls |
| `M_Wood_Pile` | end grain | grain vertical (good for vertical piles) |
| `M_Bark_Palm` | n/a | rings horizontal (good for vertical trunks; tilted trunks tilt the rings with the object) |

For a roof sloping toward ±Y, use `_Y` so the ridges run down the slope; for a roof sloping toward ±X, use `_X`. Object rotation carries the pattern with it, because the projection is in object space.

## Per material
| Material | Source (Poly Haven id) | Tile (m) | Tint | Notes / known issues |
|---|---|---|---|---|
| M_Sand_Beach | sand_03 | 2.0 | no | Pale warm coral sand, albedo about 0.58 linear (just under the 0.6 target; raise the gain in `mat_sand` if needed). Has voronoi grain speckle and mottling. |
| M_Limestone_Gravel | rocks_ground_09 | 1.8 | no | Near-white crushed limestone (about 0.56). Individual stones are visible up close. |
| M_Coral_Rock | coral_ground_02 | 2.0 | no | Pitted keystone. Has waterline weathering. |
| M_Asphalt | asphalt_02 | 3.0 | no | Sun-faded mid grey. |
| M_Concrete_New | concrete_wall_009 | 1.805 | no | Light warm grey; formwork lines run horizontally on walls. Has waterline weathering. |
| M_Concrete_Old | concrete_wall_007 | 2.16 | no | Darker, stained and mildewed, with efflorescence, rust bleed and spalls. Has waterline weathering. |
| M_Wood_Dock / _X / _Y | wood_planks_grey | 0.70 | no | Silvered grey deck planks with per-plank value variation. The texture planks are 14 cm wide, so modelled planks that don't line up with them show fake seams; a single plank-sized object hides this best. |
| M_Wood_Pile | rough_wood | 0.65 | no | Vertical grain with heavy algae and barnacles at the waterline. The texture repeats every 0.65 m vertically; macro noise softens this, but it is visible on long piles at close range. |
| M_Bark_Palm | palm_tree_bark | 1.3 | no | Grey-brown ringed trunk. |
| M_Thatch | reed_roof_04 | 3.2 | no | Warm dry palm/reed thatch. There is a faint horizontal course band and a slight greenish moss tint. |
| M_Rope | procedural | ~2 cm twist | no | Diagonal twist bands at scale 45 in object space; the pattern only reads on thin rope meshes (r ≤ 3 cm). |
| M_Metal_Corrugated / _Y / _X | corrugated_iron | 1.12 (7.5 cm pitch) | no | Galvanised roofing with zinc bloom and patchy rust. Lap lines every 0.76 m and end laps every 3.6 m are procedural, so they look like simple lines. |
| M_Metal_Galvanized | procedural | n/a | no | Spangled hot-dip zinc: 1–3 cm voronoi spangle, roughness 0.26–0.42, with dull patina and white-rust patches. |
| M_Metal_Rust | rusty_metal_05 | 1.25 | no | Brown rust that is not too orange. Has waterline weathering. |
| M_Metal_Painted | green_metal_rust (substrate) | 1.0 | yes | Gloss paint with rust streaks and chips. White object colour gives white paint. |
| M_Wood_Painted | weathered_plank_siding | 1.68 (11.2 cm boards) | yes | Lap siding with fade and chips down to grey wood. |
| M_Stucco_Painted | painted_plaster_wall | 2.0 | yes | Has a fade toward chalky and drip streaks from the waterline group (wet band disabled), plus small chips. |
| M_Plastic_Tint | procedural | n/a | yes | Semi-gloss plastic with mild sun fade and dust. |
| M_Rubber | procedural | n/a | no | Near-black with dusty roughness (fenders, tyres). |
| M_Glass_Window | procedural | n/a | no | Cheap glass: dark glossy Principled mixed with Transparent by Fresnel, plus dirt. It casts a light shadow and does not refract, so it suits windows, not lenses. |
| M_Fiberglass_White | procedural | n/a | no (white) | Gelcoat with clear coat 1.0 at roughness 0.035, orange-peel bump on the coat, and a thin waterline scum line (Wet Top 0.18). The yellowing is very faint. |
| M_Chrome | procedural | n/a | no | Metallic 1.0, roughness 0.03 with smudges up to 0.14, and sparse pitting. |

The procedural materials also use Object coordinates, so their pattern scale follows object scale.

Albedo is graded in the shader: desaturate, then contrast, then gain. The gain comes from each texture's numpy mean linear luminance. Targets: sand about 0.6, gravel about 0.55 (near white), asphalt about 0.12–0.15, new concrete about 0.45.

## HDRIs (`textures/hdri_info.json`)
Setup: Texture Coordinate (Generated) → Mapping (POINT, Z rotation) → Environment Texture → Background.

| Preset | File (Poly Haven id) | Sun in image (u, elevation) | Mapping Z rotation | Sun bearing | Strength |
|---|---|---|---|---|---|
| day | kloofendal_48d_partly_cloudy_puresky_4k.hdr | u 0.595, 47.9° | **+90.74°** | 215° | 1.0 |
| golden | qwantani_sunset_puresky_4k.hdr | u 0.600, 6.1° | **+158.99°** | 285° | 1.0 |
| dusk | qwantani_dusk_2_puresky_4k.hdr | u 0.590, glow 12° (sun below horizon) | **+172.63°** | 295° | 0.2 |

- Convention: at rotation 0, Blender puts image column u at bearing (u·360 − 90) mod 360. The rotation is therefore θ = target − bearing0.
- Verification: in top-down renders of a pole and a chrome ball, shadows point to about 33° for day (35° expected) and about 104° for golden (105° expected). The dusk light is too soft to cast a measurable shadow; the glow sits in the view toward 295°.
- Day sun elevation is **48°**, slightly below the requested 50–65°. kloofendal_48d had the best fair-weather cumulus; the candidates with the right elevation were veiled or overcast.
- Dusk strength 0.2 leaves room for practical lights. Poly Haven exposures are relative, not absolute.
- The dusk horizon band reads peach-pink rather than deep orange under AgX at strength 1. A lower strength and/or the `AgX - Punchy` look makes it more saturated.

## Known issues summary
- The day HDRI sun is at 48°, not 50–65°.
- Sand is at 0.58 linear, just under the 0.6 target.
- AgX mutes pale pastels.
- Paint, macro noise and waterline are in world space, so animated objects will show swimming patterns.
- The procedural rope twist only reads on thin meshes.
- The thatch course band and moss tint are faint but present.
- Corrugated lap rust is drawn as procedural lines.
- Dock plank seams don't line up with modelled planks.
- The pile texture repeats every 0.65 m.
- The fiberglass yellowing is barely visible.
