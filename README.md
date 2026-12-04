# Little Heron Key — GTA VI Key Lento Study

**[View the interactive showcase → key-lento.pages.dev](https://key-lento.pages.dev)**

<a href="video/keylento.mp4?raw=true"><img src="media/keylento_splash.webp" width="100%" alt="Opening aerial shot of Little Heron Key: a GTA VI Key Lento inspired highway bridge, old railway viaduct, bait shop, timber pier, and turquoise channel in midday sun"></a>

<p align="center">Opening ten-second preview loop · <a href="video/keylento.mp4?raw=true"><b>Download full cut with audio</b></a> (51 s · 1080p · 64 MB)</p>

A partial procedural recreation of **Key Lento** from **GTA VI** (named *Little Heron Key* in the scene files), built from scratch in Blender 5.3 and rendered with Cycles. The location spans two limestone keys linked by a two-lane concrete highway bridge and a derelict arched railway viaduct, alongside a waterfront bait shop, timber pier, pastel stilt houses, palms, mangrove islets, shallow seagrass flats, and a deep tidal channel.

The build combines GTA VI's Leonida Keys aesthetic with [ben3d's breakdown of GTA VI's graphics rendering pipeline](https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far), reconstructing an open-world frame across eight render stages: geometry, albedo, direct lighting, diffuse global illumination, glossy reflections, volumetric water, sky and atmospheric haze, and final film grading.

> **Fan project:** Unaffiliated with Rockstar Games or Take-Two Interactive. "Grand Theft Auto" and the GTA VI logo are trademarks of Take-Two Interactive (the logo appears only as the title card in `video/keylento.mp4`). All geometry, shaders, and scripts here were authored from scratch or sourced from CC0 libraries.

## Films

| File | Details |
|---|---|
| [`video/keylento.mp4`](video/keylento.mp4) | Main edit — 51 s, 1920×1080, 24 fps, 64 MB, with title card and audio. |
| [`video/little_heron_key_buildup.mp4`](video/little_heron_key_buildup.mp4) | Stage build-up — 60 s, 1920×1080, 24 fps, 75 MB, silent. Same eleven shots, assembling the geometry and layering all eight render passes on screen. |

[![Stage build-up film preview](gallery/img/video/buildup_poster.jpg)](video/little_heron_key_buildup.mp4?raw=true)

*GitHub does not play `.mp4` files inline; both links download the video directly. Higher-bitrate master encodes are attached to the [latest release](../../releases/latest).*

Each shot in the build-up film steps through eight render stages:

1. **Geometry** — clay shading with ambient occlusion
2. **Base color** — unlit diffuse albedo
3. **Direct light & shadows** — sun lamp and practical fixtures
4. **Bounce light** — multi-bounce diffuse GI
5. **Reflections** — ray-traced glossy reflections and wave glitter
6. **Water** — refractive surface and depth-based volume absorption
7. **Sky & haze** — sky dome and volumetric aerial perspective
8. **Final film** — scene-linear bloom, halation, color grade, grain, and AgX tone mapping

## Stills

<p>
<img src="gallery/img/final/CAM_A_Aerial_day-1280.jpg" width="49%" alt="Midday aerial view across Little Heron Key, both bridges, and the bay flats">
<img src="gallery/img/final/CAM_E_UnderBridge_day-1280.jpg" width="49%" alt="Beneath Heron Cut Bridge, with turquoise water bouncing light onto the concrete soffit">
<img src="gallery/img/final/CAM_F_Beach_day-1280.jpg" width="49%" alt="Ocean-side beach with kayak, leaning palm, and highway bridge in midday sun">
<img src="gallery/img/final/CAM_C_Sunset_golden-1280.jpg" width="49%" alt="Looking west from the timber pier into a low golden-hour sun">
<img src="gallery/img/final/CAM_G_ShopDusk_dusk-1280.jpg" width="49%" alt="Heron's Bait & Tackle at dusk with neon signs and string lights glowing">
<img src="gallery/img/final/CAM_K_DockDrone_dusk-1280.jpg" width="49%" alt="Elevated dusk view of the bait shop, timber dock, and boat basin">
</p>

All 20 full-resolution stills, interactive before/after film-grade sliders, 8-stage pass breakdowns, and web-sized video encodes are live at **[key-lento.pages.dev](https://key-lento.pages.dev)** and stored locally in [`gallery/`](gallery/) (serve via `python3 -m http.server -d gallery`).

## How It Works

Every structure, landscape feature, and scatter system in the scene is generated from Python scripts—only small decorative props and PBR texture maps are sourced from Poly Haven. The codebase was written by Claude Code agents working against [`SCENE_SPEC.md`](SCENE_SPEC.md), with per-asset build logs archived in [`reports/`](reports/).

- **Asset generators (`scripts/build_<name>.py`):** Each script builds one self-contained `.blend` library from scratch (`terrain`, `highway`, `viaduct`, `shop`, `dock`, `houses`, `marine`, `pickup`, `palms`, `vegetation`, `roadside`, `sky`, and `lib_materials`).
- **Master assembly (`scripts/assemble.py`):** Links and appends all asset libraries into `scene/keys_scene.blend`, scatters ~67,000 vegetation instances using heightfield land-cover masks, places cameras and practical lighting, switches time-of-day presets (`day`, `golden`, `dusk`), and audits placement.
- **Animation & grading (`scripts/film_*.py`, `scripts/render_film.py`):** Defines the 11-shot camera table (1,440 frames at 24 fps, plus 24 dissolve-handle frames), renders multilayer EXRs, and composites the final film grade and pass breakdowns.
- **Remote GPU render kit (`scripts/remote/`):** Bundles dependencies, distributes shots across rented Linux NVIDIA GPUs, verifies frame parity against local Metal renders, and syncs finished EXRs back.

### Render Figures

| Metric | Value |
|---|---|
| Scene complexity | 2,104 objects · 69,985 mesh instances · ~1.50B rendered triangles |
| Stills (local) | 20 frames @ 2560×1440, 256 spp · Apple M4 Pro (Metal) · 87–313 s/frame |
| Film (remote) | 1,464 frames @ 1920×1080, 128 spp · 2× rented RTX 4090 · 1 h 56 m |
| Total GPU rental | $5.72 (including main film, build-up passes, and test frames) |

## Repository Layout

| Path | Description |
|---|---|
| [`SCENE_SPEC.md`](SCENE_SPEC.md) | Master scene specification: coordinates, road profile, lighting presets, cameras, and conventions |
| [`scripts/`](scripts/) | Procedural asset generators, assembly, rendering, compositing, and gallery build scripts |
| [`scripts/remote/`](scripts/remote/) | Remote Linux GPU rendering and synchronization tooling |
| [`reports/`](reports/) | Per-asset build logs, triangle budgets, and known caveats |
| [`gallery/`](gallery/) | Standalone HTML presentation page with stills, pass stepper, grade comparisons, and web videos |
| [`video/`](video/) | Full-resolution 1080p cuts (`keylento.mp4` and `little_heron_key_buildup.mp4`) |
| [`media/`](media/) | Animated WebP splash and poster image used in this README |

## Opening or Rebuilding the Scene

Binary `.blend` libraries and texture packs are hosted on the [latest release](../../releases/latest) rather than committed to Git:

| Release asset | Destination | Notes |
|---|---|---|
| `keys_scene.blend` (398 MB) | `scene/` | Assembled master scene |
| `textures.zip` (183 MB) | Repo root (`textures/`) | Heightmaps, wave slopes, HDRIs, and baked skies |
| `assets.zip` (938 MB) | Repo root (`assets/`) | Individual asset libraries; only required for rebuilding |

**To inspect the finished scene:** place `keys_scene.blend` in `scene/`, extract `textures.zip` into the repo root, and open `scene/keys_scene.blend` in Blender 5.3 or newer.

**To rebuild from Python:** extract `assets/lib_props.blend` from `assets.zip` (the normalized Poly Haven prop library has no generator script), run the `scripts/build_*.py` generators with headless Blender, and finish with `scripts/assemble.py`. See [`SCENE_SPEC.md`](SCENE_SPEC.md) for the exact command flags.

## Credits

- **Author:** [Dhaiwat](https://github.com/Dhaiwat10)
- **Concept & frame stages:** [GTA 6 Graphics & Rendering: What We Know So Far](https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far) by ben3d.
- **Textures, props, and sky HDRIs:** [Poly Haven](https://polyhaven.com) (CC0). Individual asset credits are listed in [`reports/props.md`](reports/props.md) and [`reports/materials.md`](reports/materials.md).
- **Audio:** The music track in `video/keylento.mp4` remains the property of its respective rights holders.
