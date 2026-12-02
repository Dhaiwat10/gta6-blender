# Sky / atmosphere (Little Heron Key): final skies (review 3)
**Calls:**
| time | call | Sun_Key | exposure | white card lit:shade |
|---|---|---|---|---|
| day | `sky.apply_sky("day", "hdri")` | 9.3 | **-0.35** | 5.4:1 (card shows 0.87) |
| golden A | `sky.apply_sky("golden", "hdri")` | 50 | **-1.0** | 2.5:1 |
| golden B | `sky.apply_sky("golden", "procedural")` | 32 | **-1.0** | **2.83:1** (sunlit 1.01, shade 0.36) |
| dusk | `sky.apply_sky("dusk", "procedural")` (= `"twilight"`) | off | **+1.2** | n/a |

Exposure comes from `sky.exposure(time, mode)` and is written to `scene["sky_exposure"]`; switching A and B needs nothing else.
**Signature (unchanged):** `apply_sky(time, mode="baked", haze=True, sun_disc=True, cloud_shadows=False, sun_scale=1.0, sky_scale=1.0, cirrus=None)`.
**Re-run:** `KEYS_GPU=1 blender -b --python scripts/build_sky.py -- --calibrate golden:procedural --previews golden --modes procedural --views sun,anti,up`.
## Golden B: painted golden hour (world shader only, about 2 s per preview)
- **Setup:** same sun as before (285°/7°) and same Sun_Key colour, plus cool fill from the upper dome.
- **Solar side:** apricot-peach band at 0-3°, then pale gold-cream around the sun. Wide soft aureole (about 20°, angular ramp `GOLDEN_AUREOLE`), cream, a thin warm-grey transition at about 14°, soft blue by 20-30°, clean mid blue at the zenith. The sky away from the aureole keeps its blue at -1.0.
- **Anti side:** lavender-pink haze band 2-6°, powder blue, mid blue overhead.
- **Sun disc:** 0.62° with limb darkening, warm, camera rays only.
- **Cirrus:** gold-cream with brighter edges toward the sun, cream to pale pink away; opacity 0.55.
- **Haze:** the thinner values kept (1.5e-5, g 0.30); backlit boxes read dark.
- **Calibration:** with this sky, 0.87 card display would need +0.65. At -1.0 the sunlit card shows 0.70, the low-key golden look. Raise exposure toward -0.5 if it reads too dark in the scene.
- **Tables:** `GOLDEN_SOLAR`, `GOLDEN_ANTI`, `GOLDEN_AUREOLE`, `PAINTED["golden"]`, `PAINTED_SET["golden"]`.
## Cirrus polish (shared by dusk and golden B)
- **No convergence:** three layers with different headings (250°, 218°, 283°), scales and ridge widths, plus a domain warp. Projected on a curved shell (X/(z+0.12)), so strands no longer meet at one vanishing point.
- **Cover:** measured on an equirect alpha render above 3° elevation. 15.9% of the sky has alpha > 0.2·opacity (23% at > 0.1).
- **Shading:** thin edges brighten toward the sun (`edge_boost`), and thick cores away from the sun are slightly denser (`core_dark`).
- **Dusk floor:** cirrus never renders darker than the sky behind it anywhere (this removed the dark zenith veins). Dusk gradient colours unchanged.
## Previews (previews/)
sky_golden_proc_{sun,anti,up}.png, sky_dusk_twilight_{sun,anti,up}.png (re-rendered), sky_golden_hdricirrus_{sun,anti}.png (from review 2, before the cirrus polish), day hdri views.
## Still short
- **Golden B near the sun:** cream and fairly bright (by design, the aureole), so the lower sun frame is lower in contrast than the anti view.
- **Cirrus:** 2D, in the world shader. No parallax, and it casts no shadows.
- **Dusk ambient:** very blue and dim; practical lights will dominate.
- **Golden A:** the photo still has its brown dust bank at bearing 50-90°.
## Deviations
hdri day sun elevation is 48°. Dusk has no sun lamp (twilight is world-only). Haze casts no shadows. The baked domes and VDB cumulus are kept but no longer used for any final shot.
