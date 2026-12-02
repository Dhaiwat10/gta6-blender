# Little Heron Key

<a href="video/keylento.mp4?raw=true"><img src="media/keylento_splash.webp" width="100%" alt="Opening of the film: a drone shot over a turquoise channel in the Florida Keys, with a road bridge, a dock and a bait shop"></a>

<p align="center">The opening ten seconds, on a loop. <a href="video/keylento.mp4?raw=true"><b>Download the full cut with sound</b></a> (51 s, 64 MB).</p>

An original Florida-Keys-style location, built in Blender 5.3 and rendered with Cycles: a low limestone key, a two-lane overseas highway on a concrete bridge across a turquoise channel, a derelict arched railway viaduct beside it, a bait shop with a dock, palms, mangrove islets, shallow flats and deep water.

It started from [ben3d's article on GTA VI's graphics rendering](https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far). The scene is a study of how a modern open-world frame is put together (geometry, direct light, bounce light, reflections, water, sky and haze, film treatment), set in the kind of place the game's Keys region is modelled on.

> Fan project. Not affiliated with or endorsed by Rockstar Games or Take-Two Interactive. "Grand Theft Auto" and the GTA VI logo are their trademarks; the logo appears only as the title card of the cut above. The place and its names are fictional, and nothing here is taken from any game.

## Videos

| File | What it is |
|---|---|
| [`video/keylento.mp4`](video/keylento.mp4) | The cut. 51 s, 1080p, 64 MB, with a title card and music. |
| [`video/little_heron_key_buildup.mp4`](video/little_heron_key_buildup.mp4) | The build-up film. Same shots and camera moves, but each scene is built from flat land while it is on screen. 60 s, 1080p, 75 MB, silent. |

[![Build-up film: a frame with the stage label on screen](gallery/img/video/buildup_poster.jpg)](video/little_heron_key_buildup.mp4?raw=true)

GitHub does not play video files in the browser, so the links download them. The build-up film takes every shot through eight stages:

1. Geometry
2. Base colour
3. Direct light and shadows
4. Bounce light
5. Reflections
6. Water
7. Sky and haze
8. Final film

The full-quality masters of the 60 s film and the build-up film are attached to the [latest release](../../releases/latest).

## Stills

<p>
<img src="gallery/img/final/CAM_A_Aerial_day-1280.jpg" width="49%" alt="Aerial view of the key by day">
<img src="gallery/img/final/CAM_E_UnderBridge_day-1280.jpg" width="49%" alt="Under the road bridge, lit by light bouncing off the water">
<img src="gallery/img/final/CAM_F_Beach_day-1280.jpg" width="49%" alt="The beach by day with the bridge behind">
<img src="gallery/img/final/CAM_C_Sunset_golden-1280.jpg" width="49%" alt="The dock at golden hour">
<img src="gallery/img/final/CAM_G_ShopDusk_dusk-1280.jpg" width="49%" alt="The bait shop at dusk with its lights on">
<img src="gallery/img/final/CAM_K_DockDrone_dusk-1280.jpg" width="49%" alt="The dock from above at dusk">
</p>

All twenty stills, before-and-after comparisons and the stage breakdowns are in [`gallery/`](gallery/).

## How it is built

The scene is code. Apart from the Poly Haven props, nothing was modelled by hand.

- Each asset comes from one generator script: `scripts/build_<name>.py` writes `assets/<name>.blend` (terrain and water, highway, viaduct, shop, dock, houses, boats, pickup, palms, vegetation, roadside, sky).
- `scripts/assemble.py` builds the master scene `scene/keys_scene.blend` from those libraries: it places the structures, scatters the vegetation, and sets the cameras and the time of day (day, golden hour, dusk).
- `scripts/film_shots.py` holds the shot table of the 60 s film (11 shots, 1,440 frames at 24 fps). `scripts/render_film.py` renders it and `scripts/film_cut_grade.py` and the other `film_*.py` scripts grade and cut it.
- `scripts/film_buildup_*.py` plan and composite the build-up film from construction frames and light passes.
- `scripts/remote/` is the kit that sent the render to a rented GPU machine.

The film is 1,464 frames at 1920×1080 and 128 samples per pixel. It rendered in 1 h 56 min on two rented RTX 4090s. The whole rental, including the build-up film's extra frames and the tests, cost US$ 5.72.

The work was done by Claude Code agents driving Blender through Python. [`SCENE_SPEC.md`](SCENE_SPEC.md) is the contract they worked from and [`reports/`](reports/) holds their build notes for each asset.

## What is where

| Path | Contents |
|---|---|
| `SCENE_SPEC.md` | The scene specification: layout, conventions, quality bar |
| `scripts/` | Generator, assembly, film and render scripts |
| `reports/` | Build notes for each asset, with known issues |
| `gallery/` | The project's gallery page with stills, comparisons and web-size videos. Serve the folder with any static web server and open `index.html` |
| `video/` | The two videos above |
| `media/` | The preview and poster used at the top of this page |

The Blender files and textures are too large for git, so they are attached to the [latest release](../../releases/latest):

| Release file | Goes in |
|---|---|
| `keys_scene.blend` (398 MB) | `scene/` |
| `textures.zip` (183 MB) | unzip at the repository root, giving `textures/` |
| `assets.zip` (938 MB) | unzip at the repository root, giving `assets/`. Only needed to rebuild the scene |

To look around, put `keys_scene.blend` and `textures/` in place and open the scene in Blender 5.3 or newer. To rebuild it, run the `build_*.py` scripts and then `assemble.py` with headless Blender; `SCENE_SPEC.md` has the commands. `assets/lib_props.blend` (the Poly Haven models, resized and cleaned up) has no generator script, so take that one from `assets.zip`.

## Credits

- The idea and the list of frame stages come from [ben3d's article](https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far).
- Surface textures, the small props and the three sky HDRIs are from [Poly Haven](https://polyhaven.com) (CC0). The models and their authors are listed in [`reports/props.md`](reports/props.md), the textures and skies in [`reports/materials.md`](reports/materials.md).
- The music in `keylento.mp4` belongs to its rights holders.
