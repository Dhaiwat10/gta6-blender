# Pickup (procedural square-body work truck) — report

**What exists.** `assets/pickup.blend` (24 MB) contains collection `AST_Pickup`, which holds 119 meshes and the Empty `Pickup_Root`. Everything is parented to the root at identity, so move or rotate `Pickup_Root`. Lights are in the child collection `LGT_Pickup`. Origin is the centre of the wheelbase on the ground, +X is the front and +Y is the left (driver) side. The design is original and generic: no brand, badge or logo. The tailgate stamping says "H E R O N" and the invented plate reads "HRN 618 / FLORIDA / Little Heron Key". **Total: 141,120 triangles** (budget 300k). The biggest meshes are the tyres (40k for four), wheels (25k), spare (17k), rope coil (5k) and hood (5k).

**Dimensions.**
- Length 5.42 m from bumper to bumper; the tow hooks reach 5.49 m.
- Width 2.00 m over the body and 2.49 m over the west-coast mirrors.
- Height 1.82 m at the roof crown. Beltline 1.27, hood 1.17–1.21, bed rail 1.22.
- Wheelbase 3.35, track 1.67 front / 1.64 rear.
- 31×10.5R15 tyres (0.788 m) with real tread blocks and a flattened 1.6 cm contact patch. Front wheels steered 7°.
- Bed 2.42 m long outside. Overhangs 0.86 front, 1.22 rear.
- Checked in the orthographic side preview against a long-bed square body: stance, arch gap (~11 cm), glass height and overhangs read right.

**What is modelled.**
- Body panels are separate solids with real 4–6 mm gaps: fenders, hood with a centre crease, cab lower shell, doors (shut lines continue up the A/B pillars and roof), bed sides with double walls, stake pockets and a fuel door, tailgate with recessed handle and stamped letters.
- Cab greenhouse: raked windscreen, flat side glass, wide B-pillar, rear window, rubber gaskets, crowned roof, drip rails. Squared arches have flared lips and wheel-well liners.
- Trim: grille of horizontal bars with a chrome surround, stacked rectangular headlamps, separate amber signals, side markers, chrome mouldings at the lower crease, door handles, mirrors on tube arms, wipers, cowl louvre, fender antenna, chrome front bumper with tow hooks, chrome step bumper with tow ball, plate and a faded half-peeled sticker. Taillights are vertical (red/red/clear); the right upper lens is cracked with a missing chip.
- Underside: C-channel frame with kick-up, crossmembers, engine/transmission/sump, front A-arms with coils, shocks and sway bar, rear axle with diff, 5-leaf springs with shackles and U-bolts, driveshaft, exhaust with muffler exiting behind the right rear wheel, fuel tank, mud flaps.
- Interior: pleated tan vinyl bench, dash with gauges and radio, steering wheel and column, mirror, visors, dome lamp, a rod on the dash, tackle box on the seat.
- Bed: white cooler, white and orange 5-gal buckets, wooden lobster-trap slat box with concrete ballast and bridle, rope coil, two rods over the tailgate, spare tyre on a white wheel leaning on the front wall.

**Weathering and materials.**
- My own materials, all object space so they survive moving the asset: `M_Pickup_Paint`, `M_Pickup_Primer` (replacement right front fender), `_Under`, `_Tyre`, `_Vinyl`, `_Glass`, `_Windscreen` (dust film with two wiper-arc clean zones and edge build-up), `_LensClear`, `_LensRed`, `_Plate`, `_PlateInk`, `_Sticker`, `_Black`, `_Gauge`.
- Library materials: `M_Metal_Painted` (white wheels, tow hooks), `M_Chrome`, `M_Rubber`, `M_Metal_Rust`, `M_Plastic_Tint`, `M_Rope`, `M_Wood_Dock`, `M_Concrete_Old`, `M_Metal_Galvanized`.
- Paint masks: rust by height (rockers), by arch-lip distance, at the windscreen base and the tailgate seam, and on convex edges (AO inside); blistered halo round the rust; chalky oxidation on up-facing faces; limestone-dust splash low down, in crevices and on flat tops; the dented left rear quarter is geometry.
- Lens yellowing and haze come from the lens BSDF.

**Tint parameters.**
- `M_Pickup_Paint` takes its colour from `obj.color` (linear). Body is seafoam (0.30, 0.55, 0.45), ±5 % per panel. Roof is cream (0.80, 0.79, 0.74).
- The side band colour and heights are nodes `BAND_COLOR`, `BAND_Z0` = 0.80 and `BAND_Z1` = 1.065.
- Per-object custom properties, read with Attribute (OBJECT): `rust` 0–2, `oxid` 0–1, `dirt` 0–1.5, `band` 0/1, and `wear` (bed floor only).
- Primer colour is (0.085, 0.085, 0.083). Wheels use `M_Metal_Painted` with colour (0.78, 0.77, 0.72).

**Lights.**
- Emissive: `M_Emis_Headlight` (halogen (1, 0.78, 0.52), strength 40), `M_Emis_Taillight` (strength 6), `M_Emis_Pickup_Parking` (amber signals and markers, 4), `M_Emis_Pickup_Dome` (2). Each lens BSDF is added on top so it still reads as a lens when off. All have `LIGHTS_ON` = 1.0 in the file.
- `LGT_Pickup`: spots `Pickup_Lowbeam_L/R` (260 W, 58° cone, blend 0.55, aimed 2.5° down), area lights `Pickup_Taillight_L/R` (1.5 W, red), area light `Pickup_Dome` (0.08 W).

**Re-run.** `"/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_pickup.py"` takes about 1 minute once it has a slot.
- Options after `--`: `views=front34,side` (or `none`), `samples=N`, `nosave`.
- Modules are `pickup_geo`, `_mats`, `_body`, `_trim`, `_chassis` and `_cargo`; all parameters are in the `D` dict at the top of `build_pickup.py`.
- Previews: `previews/pickup_{front34,rear34,side,front_close,bed_high,dusk34}.png`.

**Honest critique / still wrong.**
- The front chrome bumper reads as satin grey on the plain preview ground and needs a real environment to read as chrome.
- The grille and lamps are cleaner than the body; the headlamp lenses have no visible reflector pattern.
- Paint wear is convincing at 6–15 m but generic up close. There are no scratches or decals, and the dent is subtle unless the light rakes across it.
- The primer fender's 21 cm flat front face looks a little slab-like head-on.
- In the dusk preview the interior still reads quite warm and bright for a "weak" dome glow. Lower `M_Emis_Pickup_Dome` if it competes with the shop neon.

**Deviations.**
- The preview sun bearing is re-aimed per view so the photographed side is lit; the elevation is unchanged.
- No change to `common.py`. One thing for other agents: an EXACT boolean whose cutter pieces overlap needs `use_self=True`. Without it the cab roof disappeared. `pickup_geo.boolean` sets it and falls back to another solver if the result fails a check.
- The asset faces +X as the brief asks, not +Y as for spec reusable assets.
