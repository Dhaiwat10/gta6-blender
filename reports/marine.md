# marine: boats and marine props — `assets/marine.blend` (30 MB, 291,930 tris)

**Re-run:** `"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_marine.py"`. The build takes 5 s; with 22 previews the run is about 5.5 min on CPU. Options after `--`: `--only skiff,cc,dinghy,kayak,markers,traps,props` (saves only with `--save`) and `--previews <prefixes>|none`. Modules: `marine_geo` (lofts, sweeps, lathe, text), `marine_mats`, `marine_hull` (`Hull` class: stations with sheer, chine, flare, deadrise, transom rake, strakes, decks, coaming), `marine_fittings` (outboard, cleat, wheel, lettering), `marine_skiff`, `marine_cc`, `marine_small`, `marine_props`, `marine_traps`, `marine_markers`, `marine_previews`. Tunables are the `Hull(...)` args and the colour constants at the top of each module.
**Verified** after a clean full run: the file opens headless with the 16 `AST_*` collections below, no placeholder materials, and no PRV_Marine objects or camera. `PRV_Sun` stays in `PRV_Preview`, per common.py. Append only `AST_*`.

| Collection | Tris | Size (m) | Origin / waterline |
|---|---|---|---|
| AST_Skiff | 49,460 | hull 5.30×1.89; 5.89 long with motor and pole; 1.87 tall | z=0 is the waterline; hull draft 0.19, skeg -0.48 |
| AST_CenterConsole | 101,614 | hull 7.60×2.60; 9.12×3.83 with rods; 5.50 tall | z=0 is the waterline; keel -0.44, skegs -0.68, antenna +4.83 |
| AST_Dinghy | 24,584 | 3.20×1.29×0.80 with oars | z=0 is the waterline; draft 0.20 |
| AST_Kayak | 19,094 | 3.62×0.80 hull (2.21 with paddle across); 0.41 tall | z=0 is the waterline; draft 0.07 |
| AST_ChannelMarker_Green / _Red | 4,610 / 4,336 | 1.0 / 0.9 m boards; pile z -6..+3.5; light to +3.78 | pile axis at z=0 (sea level) |
| AST_LobsterTrap / AST_TrapStack | 1,102 / 34,284 | 0.82×0.61×0.41 / 3.42×0.86×1.41 (12 traps, 4×3) | base centre; stack buoys hang on +Y |
| AST_Buoy_A / _B / AST_BuoyCluster | 2,112 / 2,448 / 23,104 | 0.16 Ø × 0.62 / 0.51; cluster 1.26×0.24×1.37 | base; cluster wall plane at y=0 |
| AST_MooringBall | 6,416 | 0.46 Ø; pennant to z -0.85 | z=0 is the waterline (ball about 1/3 submerged) |
| AST_Cooler / Bucket / FishingRod / Anchor | 2,040 / 2,780 / 5,146 / 8,800 | 1.04×0.48×0.47 / 0.33×0.43 / 2.10 tall / 1.16×1.14 with chain | base centre (rod upright, reel toward +Y) |

**Boats:** bow +X, origin amidships on the centreline at the waterline. All are lofted hulls with rounded rub rails.
- **Skiff:** casting decks, console with wheel, grab rail and throttle, aluminium poling platform, generic outboard (1.5 m), push pole in clips, cooler seat, cleats, non-skid deck, coiled bow line. Registration FL 4471 HK.
- **CC:** 21–50° deep V with flared bow and 2 strakes per side. T-top with navy canvas, windscreen console with electronics box, leaning post with rod holders, bow cushions, twin outboards on a bracket with a swim ladder, bow rail, 4 rods, VHF antenna, 2 fenders. Bottom paint below z 0.06, navy boot stripe 0.06–0.13. "HALCYON RUN / LITTLE HERON KEY FL", FL 2093 RT.
- **Dinghy:** lapstrake, peeling teal over red, thwarts, oars shipped, rainwater, bailer, frayed painter.
- **Kayak:** sun-faded, with seat, foot and tank wells, 2 hatches, bungees and a paddle.

**Expected tints** (`obj.color`, linear): skiff hull (0.60,0.80,0.73), skiff motor (0.045,0.047,0.05); CC motors (0.86,0.86,0.84), CC canvas (0.06,0.13,0.26); dinghy topsides (0.30,0.52,0.52), bottom (0.45,0.16,0.10), interior (0.74,0.71,0.60); kayak (0.88,0.42,0.12), blades (0.95,0.76,0.10); bucket (0.95,0.40,0.07); mooring band (0.04,0.22,0.62); buoys use assorted colours per part.

**Lights:** CC nav lights (red at +Y/port, green at starboard, white mast light) and the marker lanterns use `M_Emis_Marine_*` through `common.emissive_material` (LIGHTS_ON), strength 2.5.

**Materials:** library Fiberglass_White, Plastic_Tint, Metal_Painted, Metal_Galvanized, Chrome, Rubber, Rope, Wood_Pile, Wood_Dock, Wood_Painted, Glass_Window, Concrete_Old; own (`M_Marine_*`): Gelcoat_Tint/_Clean, Bottom_Paint, Boot_Stripe, Deck_NonSkid, Vinyl_Tint, Canvas_Tint, Lettering, Aluminium, Screen, Graphite, Cork, Line, Bilge_Water, Buoy_Paint, Trap_Lath, Netting, Guano, Dayboard_Green/Red, Reflective_White, Solar_Panel.

**Previews (`previews/marine_*`):** skiff_34/bow34/profile/motor/console, cc_34/stern34/profile/console/motors/transom, dinghy_34/profile, kayak_34/profile, props, props_close, trapstack, trap_close, markers, marker_top, dusk_lights.

**Gotchas and deviations:**
- **Collection instances lose tints:** Object Info Color comes from the instancer, so tinted parts render white. Append the objects, use linked duplicates (as the previews do), or set the colour on the instancer.
- **Waterline effects are world-space:** scum and fade stain up to world z of about 0.3, so place boats at z=0. Cockpits use `M_Marine_Gelcoat_Clean`, so decks stay unstained.
- **Trap stack depth:** it is 1 trap deep (0.86 m), not 1.3 m.
- **Skipped:** `AST_Pelican_Perched` still looked toy-like after 3 passes (code is in `marine_pelican.py`, left out of the build). `AST_CrabPot_Round` was not made.

**Still wrong:** outboard cowls are a bit bulbous dead astern; the CC topsides' library salt band reads heavy (grey up to about 0.3 m); the skiff sheer is slightly flat forward; deadrise barely reads from dock height; small mesh lettering aliases beyond about 20 m.
