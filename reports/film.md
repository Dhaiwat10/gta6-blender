# film: presentation stage + frame breakdown

**Files.**
- `scripts/film.py`: importable inside Blender, no side effects on import. Provides `enable_passes`, `LOOKS`, `NEUTRAL`, `build_film`, `build_breakdown`.
- `scripts/film_post.py`: the headless tool (EXR → finished PNG, before image, breakdown, contact sheet).
- `scripts/film_exr.py`: no bpy. Rewrites the float32 data passes as half; called automatically after every render, also has a CLI.
- `scripts/film_testscenes.py`: builds the stand-ins in memory and renders them to EXR. No .blend is saved.
- Stand-in EXRs: `renders/film_test/{shopdusk,waterday,watergolden,golddock}.exr` (960x540, compacted, 11–14 MB each).
- Previews:
  - `previews/film_{shopdusk,waterday,watergolden,golddock}_{before,after}.png`
  - `previews/film_breakdown_sheet.png` (golddock: shop + land + water + sun and flare in one frame).

## Usage (art director)
```
B="/Applications/Blender.app/Contents/MacOS/Blender"
# one finished frame (+ the untreated "before" and a JPG)
$B -b --factory-startup --python scripts/film_post.py -- --exr renders/CAM_C_golden.exr --out renders/final --before --jpg
# whole folder of EXRs (time/exposure read from each EXR header)
$B -b --factory-startup --python scripts/film_post.py -- --exr renders/ --out renders/final
# stage breakdown of one frame (numbered stages + iso passes + contact sheet)
$B -b --factory-startup --python scripts/film_post.py -- --exr renders/CAM_C_golden.exr --out renders/breakdown --breakdown
# try a number without editing code / isolate one effect
... --set bloom_strength=0.06 --set flare=off          ... --neutral --set halation_strength=0.1
# self-test (CA px, vignette stops, bloom energy on synthetic 2560 images)
$B -b --factory-startup --python scripts/film_post.py -- --selftest
# shrink an EXR that was rendered without film.enable_passes (137 -> 68 MB at 2560)
/Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13 scripts/film_exr.py renders/*.exr
```

**Time and exposure.**
- `--time` is optional. `enable_passes()` stamps `film:time=..;exposure=..;look=..` into the EXR header (the `Note` field), so the tool grades with the exposure and AgX look the scene had.
- `--time` / `--exposure` override the header. An EXR with no header needs `--time`, and its exposure then comes from `sky.TIMES`.

**Other flags.**
- `--name <stem>` renames the output.
- `--nodenoise` skips the per-stage Denoise in the breakdown.
- An unknown `--set` key is an error. Tuples are comma separated (`--set white_balance=1.02,1,0.96`).

**Outputs.** Under `--out`:
- `<stem>.png`
- `<stem>_before.png` (with `--before`)
- `<stem>.jpg` (with `--jpg`)
- `<stem>_breakdown/{01..08,iso_*}.png` and `<stem>_breakdown_sheet.png` (with `--breakdown`)

**In the master scene** (assembly agent):
- Call `film.enable_passes(scene, time="golden")` after `sky.apply_sky(...)`, so the stamped exposure is right. Also call it before every scripted render, because that is what installs the auto-compaction handler.
- Optional: `film.build_film(scene, "golden")` puts the same film in the scene's own compositor.
  - The source is Render Layers.
  - The scene exposure feeds the group through a driver.
  - Tested: tree `CMP_Film` = Source → Film → Group Output + Viewer; the driver followed `view_settings.exposure = 4.0`; calling `enable_passes` twice did not duplicate anything.
- The recommended flow is still: render a raw multilayer EXR (`use_compositing` off), then `film_post.py`. That way the grade can be changed later without re-rendering.

## How the film works
- Everything runs on scene-linear data **before** AgX.
- The film group first multiplies by 2^(scene exposure + trim). From there on, thresholds are in "norm" units: 0.18 = mid grey, 1.0 = sunlit diffuse white, ~16 = where AgX reaches display white.
- At the end it divides the scene exposure back out, so the view transform's own exposure still applies. The net brightness change is `exposure_trim`.

Order:
1. Exposure trim
2. Chromatic aberration
3. Bloom (Fog Glow) + wide halo (Bloom kernel)
4. Sun flare
5. Halation
6. Vignette
7. White balance
8. Contrast
9. Saturation
10. Selective cyan-teal saturation
11. Split tone
12. Lift / haze
13. Unsharp mask
14. Grain
15. Undo normalisation

**Base: the AgX "Medium High Contrast" look plus my own luminance contrast around a per-time pivot.**
- MHC matches the sky presets and puts back the saturation that AgX washes out.
- My curve only adds a small per-time contrast on top.
- I tested AgX "None" with my own curve doing all the work. It was very close, but the dusk frame came out duller (saturation 0.365 vs 0.413), so I kept MHC.

### The LOOKS table (`scripts/film.py`, top of file)
Sizes in px are at 2560 wide and scale with resolution.

| parameter | day | golden | dusk | meaning |
|---|---|---|---|---|
| exposure_trim | -0.15 | -0.7 | 0.0 | stops on top of the scene exposure |
| agx_look | MHC | MHC | MHC | AgX look on the view transform |
| bloom thr / str / size / max | 6 / 0.03 / 0.5 / 300 | 5 / 0.04 / 0.55 / 400 | 2.5 / 0.14 / 0.55 / 150 | Fog Glow fed only by norm > thr (soft knee 0.5); energy conserving: adds glow, removes the same energy from the source |
| halo str / thr / size | off | 0.06 / 8 / 0.97 | off | wide Bloom-kernel halo (sun, glitter path) |
| glint_max | off | 30 | off | non-sky highlights (sun glints on water) are clamped to this luminance before they feed bloom/halo; the sky/sun (Environment pass) keeps bloom_max/halo_max. Without it a few twinkling glints at 1000s of norm made the halo pulse in the film (S06: local glow jitter p99 9.2 -> 2.2 codes). Day/dusk have no non-sky highlights that high, so it is off there |
| flare | off | on: streak 0.012 (2 streaks, fade 0.88), ghost 0.014 | off | fed by the **Environment pass > 400 norm**, so only the sun disc (never glitter or bulbs); off when the sun is out of frame. Switch off: `flare=False` / `--set flare=off` |
| halation str / thr / size / tint | off | 0.05 / 14 / 0.25 / (1, .33, .1) | 0.07 / 6 / 0.2 / (1, .3, .08) | red-orange fringe around the hottest highlights |
| ca_px | 0.4 | 0.45 | 0.5 | radial R/B split in the far corner (no distortion: R and B are scaled by 1±e around the centre, bilinear) |
| vignette stops / power | 0.32 / 2.2 | 0.38 / 2.2 | 0.45 / 2.0 | stops lost in the far corners |
| white_balance | 1.015, 1, 0.975 | 1.03, 1, 0.95 | neutral | RGB gain |
| pivot / contrast | 0.45 / 1.12 | 0.35 / 1.08 | 0.18 / 1.0 | luminance power curve around the pivot (hue preserving) |
| teal_sat / hue / width | 1.45 / 0.48 / 0.07 | 1.15 / 0.5 / 0.09 | off | Hue Correct saturation bump on cyan-teal (the water) |
| shadow tint × amt | off | (0.78, 1, 1.25) × 0.7 | (0.88, 0.85, 1.25) × 0.8 | split tone, shadows (EV −2.5…+0.5 relative to the pivot) |
| highlight tint × amt | (1, .97, .92) × 0.25 | (1.2, .97, .72) × 0.5 | (1.15, .97, .78) × 0.4 | split tone, highlights (EV 0…+3 relative to the pivot) |
| lift / haze | 0 | haze (.006, .0045, .003) | lift (.0015, .0015, .0025) | norm-linear offset: dusk blacks never crush, golden gets a warm veil |
| sharpen / radius | 0.25 / 1 | 0.2 / 1 | 0.2 / 1 | unsharp mask done in AgX Log space, so it does not ring around bright edges |
| grain / shadow / chroma | 0.022 / 0.6 / 0.25 | 0.028 / 0.6 / 0.25 | 0.04 / 0.7 / 0.3 | std in stops at 2560, scaled by min(1, w/2560); fades to 0 from 2 to 5.5 EV over mid grey, so clipped highlights get none; extra in shadows; mostly luminance |

`NEUTRAL` turns every effect off. Use it as `--neutral` together with `--set` to judge one effect at a time.

## Passes (`enable_passes`, idempotent)
- **Passes:**
  - Combined, Z, Normal, AO, Emission, Environment
  - Diffuse / Glossy / Transmission Direct + Indirect + Color
  - Volume Direct + Indirect
  - Denoising data: Albedo, Normal, Depth, Roughness, Specular Albedo, Noisy Image
  - I did not enable Mist, because Denoising Depth is the clean depth.
- **Output:**
  - Multilayer EXR, half float, DWAA, RGBA.
  - The film metadata goes in the header `Note`.
  - A `render_write` handler then runs `film_exr.compact_exr` on the file.

## EXR size (the 80 MB target)
- **Raw size: 136.7 MB** at 2560x1440 for the dusk shop at 64 spp on CPU (a noisy frame, so an upper bound).
  - About 92 MB of that is **Blender writing the data passes (Depth, Normal, Denoising Normal / Depth / Roughness) as float32 ZIP, whatever "Half" is set to.**
- **Compacted: 67.9 MB**, 1.5 s per frame.
  - The compaction rewrites those data passes as half ZIP (depth clamped at 65000 m) and keeps the colour passes, metadata and names unchanged.
  - It works automatically whenever `film.enable_passes` ran in the rendering session. Otherwise run `film_exr.py` on the files.
- A converged final render compresses better than this noisy test frame.
- 960x540 stand-ins: 20 MB raw → 11–14 MB.

## Timings (M-series CPU)
| job | time | peak RAM |
|---|---|---|
| film_post 960x540, no breakdown | 0.3 s compositor / 0.5 s total | ~1.6 GB |
| film_post 960x540, `--breakdown` (8 denoised stages + 6 iso + sheet) | 1.9 s / 2.6 s | 1.6 GB |
| film_post 2560x1440, no breakdown | 1.5 s / 1.9 s (2.6 s wall incl. Blender start) | 2.5 GB |
| film_post 2560x1440, `--breakdown` | 16.2 s / 18.6 s | 6.2 GB RSS (8.3 GB footprint) |
| compact one 2560 EXR | 1.5 s | small |
| stand-in render 2560x1440 64 spp (shop, CPU) | 277 s | |

## Verification
- **Self-test** (synthetic 2560x1440):
  - CA: 0.385 px at the corner dot (target 0.4 × 0.963 at that radius).
  - Vignette in the far corner: −0.318 / −0.377 / −0.447 stops (day / golden / dusk).
  - Fog Glow energy out/in: 0.992 (the measured kernel gains are divided out, `GLARE_GAIN`).
- **Breakdown 07 (sum of all light passes) vs Noisy Image (the un-denoised Combined):**
  - Mean |err| 0.65 / 2.0 / 0.71 / 0.77 % (golddock / shopdusk / waterday / watergolden), signed −0.00 … −0.08 %.
  - Those figures exclude the hottest 0.1 % of pixels, i.e. the sun disc and glitter. The sun sits at ~63k, near the half-float maximum, so those pixels dominate an energy-weighted error (all pixels: 1.5–4.5 %).
  - So the stages add up to the beauty. The remainder is half precision and DWAA.
- **07 vs the denoised Combined:**
  - About 4–9 % for the shop and day frames. Golden frames are higher (median per-pixel difference 0.1 stop), because OIDN reshapes the sun glitter at 32 spp.
  - That is denoiser difference, not a missing pass.
- Every stage in the breakdown is also denoised (Denoise node + Denoising Albedo / Normal).

## Judging the stand-ins (luma median / mean saturation, before → after)
- **shopdusk:**
  - Luma 0.238 → 0.235, saturation 0.474 → 0.515.
  - 1st-percentile black 0.016 → 0.026, so the blacks are lifted, not crushed.
  - Bulbs and neon get a tight glow with no milky veil. The sky goes a little more blue-violet and the practicals stay warm.
- **waterday:**
  - Luma 0.727 → 0.683, saturation 0.135 → 0.246.
  - The washed-out turquoise becomes clear Keys water with whites still neutral-warm. Barely any visible bloom.
- **watergolden:**
  - Luma 0.803 → 0.720, saturation 0.153 → 0.215.
  - Warmer amber light, a soft halo around the sun and along the glitter path, a faint 2-arm streak, and teal kept in the wave troughs.
- **golddock:**
  - Luma 0.712 → 0.595, saturation 0.193 → 0.248.
  - Same as watergolden, plus one faint ghost below the sun.
- At 100 % (2560 dusk crop) there are no sharpening halos, CA is invisible except as a faint fringe on bulbs in the far corners, and the grain is fine and only visible in flat sky.

**Film frames.** `film.set_grain_seed(frame)` re-seeds the grain per film frame (film_post does it when the EXR note carries `frame=`); `scripts/film_cut.py` grades, cuts and encodes the 60 s film with this same look (see its docstring).

**Note (glint_max, added for the film):** the golden stills in renders/final were graded before glint_max existed. Regraded, CAM_C_Sunset_golden changes by mean luma -0.017, almost all of it around the glitter column and the post (less milky veil there); rerun film_post on renders/exr to make the stills match the film.

## What still looks wrong / caveats
- **Golden sky is pale and creamy** near the horizon. This mostly comes from the sky / haze itself. The film darkens it 0.7 stop and warms it, but does not re-colour the sky. If the AD wants more amber, raise `highlight_amount` or the `white_balance` red, not the trim.
- **Dusk was tuned on the shop stand-in only.** In the full town with many more practicals, the bloom (threshold 2.5, strength 0.14) may add up. Re-check `bloom_strength` on the first real dusk frame.
- **The ghost** (golden) is visible as a soft disc mirrored through the centre. Set `ghost_strength=0` if it reads as a lens artefact rather than photography.
- **Grain is barely visible at the 960 preview size** by design (it scales with width). Judge it at 2560.
- **Breakdown in water frames:**
  - Stages 02–04 are black on the water, because the camera ray hits the glass-like water surface. The seabed only appears in 06 via transmission. That is correct, but surprising.
  - The single-sample Z pass has 1e10 speckles, so iso_depth uses Denoising Depth.
  - Every stage is denoised with the first-hit Denoising Albedo, so stages 03–05 look slightly soft on reflective surfaces.
- **Data passes are stored as half after compaction.** Depth is clamped at 65 km, with ~3 significant digits at range. That is fine for the breakdown and compositing, but not for precise depth-of-field work.
- **The auto-compaction handler is session-only.** A render started without `film.enable_passes()` in the same session writes the 137 MB file; run `film_exr.py` afterwards.
- **RAM:** a 2560 `--breakdown` peaks at 6–8 GB. Run it once per frame, not while a 4K Cycles render is running.
- The 08 stage inside the breakdown is copied from the final image, so it always matches `<stem>.png` exactly.
