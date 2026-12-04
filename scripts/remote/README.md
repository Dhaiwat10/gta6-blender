# Remote GPU Render Kit

Tooling for offloading full shots of the Little Heron Key animation (`scripts/render_film.py`) to a rented Linux NVIDIA GPU machine, verifying numeric parity against local Apple Metal frames, and syncing finished multilayer EXRs back into `renders/film/exr/`.

The remote machine only takes **complete shots** that the local Mac has not started, preventing mixed device noise within a single shot.

## Production Render Settings

Defaults live in `scripts/render_film.py` (`FINAL`) and are never overridden by the remote kit:

- **Resolution & sampling:** `1920×1080`, `24 fps`, `128 spp`, adaptive threshold `0.02`, OpenImageDenoise (OIDN), persistent data enabled.
- **Motion blur:** Enabled (`shutter = 0.5`).
- **Output:** Compact half-float multilayer EXRs (`~6–7.5 MB/frame`) in `renders/film/exr/`.
- **Memory stability:** Scene reloads per shot and every 48 frames.
- **Frame total:** **1,464 frames** from `film_shots.PLAN` (1,440 edit frames + 24 dissolve handles: `S05_0625–0630`, `S06_0619–0624`, `S08_1033–1038`, `S09_1027–1032`).

## Scripts Overview

| File | Runs on | Purpose |
|---|---|---|
| `scripts/render_device.py` | Both (Blender) | Configures `Metal` / `OptiX` / `CUDA` / `HIP` / `oneAPI` / `CPU`, disables CPU when using GPU, enables OIDN |
| `scripts/remote/bundle.py` | Mac (Python 3) | Scans scene dependencies and writes `remote_bundle/` (`files.txt`, `manifest.json`, `SHA256SUMS`, `plan.tsv`, `summary.txt`) |
| `scripts/remote/local_shots.py` | Mac (Python 3) | Tracks local Mac progress (`STARTED` / `NEXT` / free / remote) and guards `launch` and `pull` |
| `scripts/remote/sync.sh` | Mac | Wraps `push`, `setup`, `launch`, `status`, `pull`, and `verify` over `ssh`/`rsync` (never deletes) |
| `scripts/remote/setup_remote.sh` | Remote host | Checks NVIDIA drivers, installs X11/GL runtime libs, optionally downloads Blender 5.3, verifies OptiX |
| `scripts/remote/launch.sh` | Remote host | Starts detached per-GPU workers (`--chunk i/n`, automatic retries), checks status, stops jobs, tails logs |
| `scripts/remote/chain.sh` | Remote host | Queues a follow-up job on a GPU once the current worker exits `0` |
| `scripts/remote/make_plan.py` | Mac (Blender) | Exports `film_shots.PLAN` to `plan.tsv` (called by `bundle.py`) |
| `scripts/remote/scan_deps.py`, `make_relative.py` | Mac (Blender) | Dependency audit and optional relocatable scene export if absolute paths exist |
| `scripts/remote/compare_frames.py` | Mac (Blender Python) | Numeric parity check between Metal and OptiX frames, plus EXR folder integrity checks |

## Machine Requirements

Baseline measured locally on Apple M4 Pro (Metal) at final settings: `55.5 s/frame`, `10.0 GB` peak render memory (`22.6 h` for all 1,464 frames; `~9.5 GB` total EXRs).

| Resource | Minimum | Recommended | Notes |
|---|---|---|---|
| GPU | NVIDIA RTX (OptiX-capable) | 2–8 identical GPUs | One Blender worker per GPU; CUDA fallback if OptiX is unavailable |
| VRAM / GPU | 16 GB | 24 GB | Peak measured render footprint is 10.0 GB |
| System RAM | 32 GB | 12–16 GB per GPU worker | Each headless Blender process uses ~7.7 GB RSS |
| Disk | 40 GB | 60+ GB | Blender + bundle < 2 GB; full main film ~9.5 GB (pass jobs need more) |
| OS | Ubuntu 22.04 / 24.04 (`x86_64`) | Preinstalled NVIDIA driver | Targeted by `setup_remote.sh` |
| Network | SSH key auth + outbound HTTPS | Fast upload/download | One-time upload ~411 MB; ~7 MB per downloaded frame |

## Splitting Shots With Local Renders

Local renders process shots in the default Mac queue order:

```text
S10  S06  S01  S09  S04  S03  S02  S07  S05  S08  S11
```

Assign **whole shots from the opposite end** (`S11, S08, S05, S07, ...`) to the remote host. `local_shots.py` inspects `renders/film/render.log`, `renders/film/exr/render_log.jsonl`, and `.tmp_Sxx_*` files to mark started shots and the immediately following `NEXT` shot as reserved:

```bash
python3 scripts/remote/local_shots.py              # Show shot allocation table
python3 scripts/remote/local_shots.py --suggest 4  # Suggest 4 unstarted shots from the tail
```

- `sync.sh launch` refuses any shot marked `STARTED` or `NEXT` (`FORCE=1` overrides) and logs assigned remote shots to `renders/film/remote_shots.txt`.
- Restart the local Mac render with only its remaining shots (for example, `--shots S10,S06,S01,S09,S04,S03,S02`) before it reaches the remote tail; finished frames are skipped automatically.
- `sync.sh pull` never overwrites existing local frames and skips any shot started on the Mac.

**Throughput balancing:** The Mac renders ~65 frames/h (`3600 / 55.5`). Given a remote throughput of `R` frames/h (`GPUs × 3600 / sec_per_frame`), allocate roughly `R / (R + 65)` of remaining frames as whole shots. Additional shots can be appended later by re-running `start` with the expanded `--shots` list.

## Workflow

Run all commands below from the repository root on the Mac, substituting `USER@HOST` and `PORT` (default `22`).

### 1. Build Bundle & Verify Host Access

```bash
python3 scripts/remote/bundle.py
ssh -p PORT USER@HOST 'uname -a; nvidia-smi -L'
```

Re-run `bundle.py` after any scene or script edit so `SHA256SUMS` stays current. The bundle excludes `renders/`.

### 2. Push Files & Provision Blender

```bash
bash scripts/remote/sync.sh push USER@HOST PORT
bash scripts/remote/sync.sh setup USER@HOST PORT            # Dry check + print Blender URL
bash scripts/remote/sync.sh setup USER@HOST PORT --download # Install apt runtime libs + Blender 5.3.0
```

If `download.blender.org` changes its tarball URL, override it on the host with `BLENDER_URL=<url> bash keys/scripts/remote/setup_remote.sh --download`. Confirm that setup reports matching Blender build hash and passes the `160×90` OptiX smoke render.

### 3. Three-Frame Parity Check (Metal vs. OptiX)

Compare three deterministic reference frames from the Mac's queue (`S03_0324` for fast highway motion blur, `S06_0696` for golden hour, `S10_1236` for dusk) into an isolated directory before starting production:

```bash
ssh -p PORT USER@HOST 'cd keys && for j in S03:324 S06:696 S10:1236; do
  CUDA_VISIBLE_DEVICES=0 KEYS_DEVICE=optix KEYS_SLOT_HELD=1 ~/blender/blender-5.3.0-linux-x64/blender -b --factory-startup \
    --python scripts/render_film.py -- --shots ${j%%:*} --frames ${j##*:}-${j##*:} --out renders/parity/optix; done'

REMOTE_OUT=renders/parity/optix LOCAL_FRAMES="$PWD/renders/parity/optix" SETTLE_MIN=0 \
  bash scripts/remote/sync.sh pull USER@HOST PORT

PY=/Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13
$PY scripts/remote/compare_frames.py renders/film/exr renders/parity/optix \
  --heatmap renders/parity/diff --json renders/parity/parity.json
```

Acceptance criteria:
- **Per-channel bias:** within `±1%` (catches missing textures, wrong exposure, sky mismatch, or denoiser differences).
- **`p99Stop`:** `<= 0.5` stop.
- **Motion blur (`S03_0324_diff.png`):** uniform noise speckle is expected; directional edge streaks indicate shutter or motion mismatch.

### 4. Launch, Monitor, Pull & Verify

```bash
# Launch detached workers (round-robin across all GPUs on the host)
bash scripts/remote/sync.sh launch USER@HOST PORT -- start --shots S11,S08,S05,S07

# Check progress, speed, ETA, and disk usage
bash scripts/remote/sync.sh status USER@HOST PORT --shots S11,S08,S05,S07

# Pull settled frames (untouched for >= 2 min; .tmp_* files are ignored)
bash scripts/remote/sync.sh pull USER@HOST PORT

# Verify SHA256 parity and confirm every EXR opens cleanly
bash scripts/remote/sync.sh verify USER@HOST PORT --shots S11,S08,S05,S07 --sha
/Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13 \
  scripts/remote/compare_frames.py --check renders/film/exr --quick
```

Workers write `.tmp_*` files and atomically rename on completion, retrying up to 3 times on failure. Re-running `start` safely resumes interrupted jobs. When finished and verified, terminate the instance in your cloud provider console (`launch.sh stop` only halts local processes).

## Cost Formula

```text
hours = remote_frames * seconds_per_frame_per_GPU / GPUs / 3600
cost  = hours * machine_hourly_rate
```

In production, two rented RTX 4090 GPUs rendered at ~8–10 s/frame per card, completing all 1,464 main-film frames in 1 h 56 m (~6 h total rental including build-up passes and tests, $5.72 total).

## Named Jobs (Build-Up Film Passes)

Secondary render jobs run from an isolated remote copy (`~/keys_b`) with separate output and `_remote/` state folders so main-film workers remain untouched:

| Job | Host folder | Output path | Synced to Mac |
|---|---|---|---|
| `main` | `keys` | `renders/film/exr` | `renders/film/exr` |
| `passes` | `keys_b` | `renders/film/passes_exr` | No (35–40 MB/frame; reduced remotely) |
| `assemble` | `keys_b` | `renders/film/assemble_exr` | No |
| `buildup` | `keys_b` | `renders/film/buildup_exr` | `renders/film/buildup_exr` |

Key options:
- `sync.sh push|launch|status|pull|verify HOST PORT --job NAME` targets a named job.
- `launch.sh start` accepts `--extra "--passes breakdown"`, `--plan-cmd "python3 scripts/film_buildup_plan.py --ranges passes"`, and `--gpus G --chunk i/n` (refuses busy GPUs unless `FORCE_GPU=1`).
- `chain.sh --after ~/keys/renders/film/exr --gpu G -- <start args>` waits for a running GPU worker to exit `0` before launching the next job on that GPU.
- `JOB=passes DISK_PCT=70 nohup bash scripts/remote/pull_loop.sh HOST PORT &` monitors remote completion without pulling bulky raw passes; `JOB=buildup` pulls reduced frames.

## Environment Variables

| Variable | Default | Effect |
|---|---|---|
| `KEYS_DEVICE` | `auto` (`optix` via `launch.sh`) | `auto`, `gpu`, `cpu`, `metal`, `optix`, `cuda`, `hip`, `oneapi`. Explicit GPU devices fail instead of falling back to CPU |
| `KEYS_GPU_INDEX` | unset | Select specific backend device index (`launch.sh` uses `CUDA_VISIBLE_DEVICES` instead) |
| `KEYS_DENOISER` | `oidn` | `oidn` (matches Mac look), `optix` (OptiX-only), or `keep` |
| `KEYS_SLOT_HELD` | `1` (in `launch.sh`) | Skips Mac-only local Blender slot semaphore in `scripts/common.py` |
| `KEYS_GPU` | unset on host | Local Mac Metal GPU lock toggle; leave unset on Linux hosts |
| `KEYS_MAC_ORDER` | `S10,S06,S01,...` | Local shot order read by `local_shots.py` |
| `CHUNK_BASE` | `1` | Base index for `render_film.py --chunk` |
| `REMOTE_DIR`, `REMOTE_OUT`, `LOCAL_FRAMES`, `SETTLE_MIN`, `FORCE`, `SSH_EXTRA`, `SSH_BIN` | See `sync.sh` | Path, settle-time, and SSH overrides for `sync.sh` |

## Troubleshooting

- **`OPTIX requested ... but not available`:** Verify driver/GPU compatibility with `setup_remote.sh`, or fall back to `--device cuda`.
- **GPU OOM:** Scene peaks at ~10.0 GB VRAM; use 16 GB+ GPUs.
- **Host RAM OOM (`Killed` in worker log):** Reduce concurrent GPU workers (`--gpus 0,1`) or use a host with more system RAM.
- **`pull: WARNING skipped N frame(s)`:** The remote host rendered a shot already started on the Mac; those frames are intentionally ignored.
- **Script updates mid-run:** Pushing Python script updates via `rsync` is atomic; avoid modifying `keys_scene.blend` mid-render to prevent visual discontinuity across frames.
