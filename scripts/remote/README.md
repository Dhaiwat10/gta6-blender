# Remote render kit: rendering part of the film on a rented Linux GPU machine

The steps run from "I have `user@host` and a port" to "the remote shots are back in `renders/film/exr/` and verified". The remote machine takes **whole shots** that this Mac has not started. The Mac keeps rendering its own queue.

**Final settings** live in `scripts/render_film.py` as its `FINAL` defaults, and the kit passes nothing that overrides them:
- 1920x1080, 24 fps, 128 spp, adaptive threshold 0.02, OpenImageDenoise, persistent data.
- Motion blur on (shutter 0.5).
- Compact multilayer EXR to `renders/film/exr/`, about 6-7.5 MB per frame.
- The scene is reopened per shot and every 48 frames (this is intentional; nothing works around it).
- **1464 frames**, from `film_shots.PLAN`: 1440 film frames plus 24 dissolve handles (S05_0625-0630, S06_0619-0624, S08_1033-1038, S09_1027-1032).

| file | where it runs | what it does |
|---|---|---|
| `scripts/render_device.py` | Blender, both sides | `configure(scene, device="auto", gpu_index=None)`: picks Metal / OptiX / CUDA / HIP / oneAPI / CPU, enables exactly those devices, CPU off, OIDN, prints one line. render_film.py calls it per shot. |
| `scripts/remote/bundle.py` | Mac, plain Python 3 | Scans the scene (Blender, CPU, about 3 s) and writes `remote_bundle/`: files.txt, manifest.json, SHA256SUMS, plan.tsv, summary.txt. Contains no frames. |
| `scripts/remote/local_shots.py` | Mac, plain Python 3 | Which shots this Mac has started or is about to start, which are free, which went to the remote. Also the guard behind `sync.sh launch` and `pull`. |
| `scripts/remote/sync.sh` | Mac | `push`, `setup`, `launch`, `status`, `pull`, `verify`; `--shots` filters. Uses only ssh and rsync, never deletes. |
| `scripts/remote/setup_remote.sh` | host | Idempotent checks and setup: nvidia-smi, libraries, Blender download (only with `--download`), version hash, OptiX probe. |
| `scripts/remote/launch.sh` | host | `start --shots ...` (required; one process per GPU, `--chunk i/n`, nohup + setsid, retries), `status [--shots]`, `stop`, `logs`. |
| `scripts/remote/make_plan.py` | Blender | `film_shots.PLAN` to plan.tsv (shot, first, last, handles included). bundle.py runs it, and plan.tsv is pushed. |
| `scripts/remote/scan_deps.py`, `make_relative.py` | Blender | Dependency scan; relocatable copy if absolute paths ever appear (none today). |
| `scripts/remote/compare_frames.py` | Blender's Python | Numeric parity of two renders, plus an integrity check of a folder. |

## 0. Machine requirements (what to rent)

Measured on this Mac (M4 Pro, Metal) with the final settings:
- **55.5 s per frame.**
- **Peak render memory 10.0 GB.**
- 1464 frames would take **22.6 h** here alone.
- 6-7.5 MB per EXR, about **9.5 GB** for the whole film.

| resource | minimum | preferred | why |
|---|---|---|---|
| GPU | NVIDIA with OptiX support (RTX class) | 2-8 identical GPUs | One process per GPU. OptiX is the fastest Cycles backend on NVIDIA; CUDA is the fallback. Motion blur needs nothing special on OptiX or CUDA. |
| VRAM per GPU | **16 GB** | **24 GB** | The final frame peaked at 10.0 GB. 16 GB leaves headroom; `setup_remote.sh` warns below 16 GB. |
| system RAM | **32 GB** | 12-16 GB per GPU process | Each Blender process also holds the scene on the host (about 7.7 GB RSS measured). |
| disk | **40 GB** (comfortable) | | Blender plus bundle is under 2 GB, and all 1464 frames are about 9.5 GB. |
| OS | Ubuntu 22.04 / 24.04, x86_64, NVIDIA driver preinstalled | | `setup_remote.sh` targets these. |
| network | SSH with key login; outbound HTTPS to download.blender.org and Ubuntu mirrors | | Upload about 0.41 GB once. Download about 7 MB per frame. |

## 1. Before the host exists (on the Mac)

```bash
cd "<project root>"
python3 scripts/remote/bundle.py
```
Expected:
```
shot plan: 11 shots, 1464 frames (S01=1-144 S02=145-264 S03=265-384 S04=385-504 S05=505-630 S06=619-768 ...)
UPLOAD: 111 files, 410.6 MB
    scene/keys_scene.blend          398.5 MB  scene
    textures/hdri_day_clean.exr      10.0 MB  image:hdri_day_clean.exr; sky day/hdri
    textures/hdri_info.json           3.3 KB  sky day/hdri
PROBLEMS: none (no absolute paths, nothing missing)
ready to push: YES
```
- Re-run it after any scene or script change. The manifest holds sha256 sums of the files as they are at that moment.
- The bundle never includes `renders/`. Pushing needs no local frames.
- If it ever reports absolute paths, run `make_relative.py`. It writes `scene/keys_scene_remote.blend` and never touches the original. render_film.py always opens `scene/keys_scene.blend`, so rename the copy on the host.

## 2. Splitting with the local render (whole shots only)

The Mac renders shots in this order and keeps going:

`S10 S06 S01 S09 S04 S03 S02 S07 S05 S08 S11`

The remote takes **whole shots from the other end**: S11, S08, S05, S07, ... It must **never** take a shot the Mac has started, because two GPUs' noise inside one shot would be visible.

**Which shots has the Mac not started?**
```bash
python3 scripts/remote/local_shots.py              # table: STARTED / NEXT / free / assigned to remote
python3 scripts/remote/local_shots.py --suggest 4  # e.g. S11,S08,S05,S07
```
It reads three things:
- the Mac's text log `renders/film/render.log` (lines like `... S10_1177.exr  55.5 s ...`);
- render_film's own `renders/film/exr/render_log.jsonl`;
- any `.tmp_Sxx_*` frame being written in `renders/film/exr/`.

The shot after the last started one is reported as **NEXT** and counts as taken, because it may be loading.

To check by hand:
```bash
ls renders/film/exr | grep -o '^S[0-9][0-9]' | sort | uniq -c
grep -o 'S[0-9][0-9]_' renders/film/render.log | sort | uniq -c
```

**Launch the remote on those shots.** The guard refuses any started or next shot (`FORCE=1` overrides) and records the shots in `renders/film/remote_shots.txt`:
```bash
bash scripts/remote/sync.sh launch USER@HOST PORT -- start --shots S11,S08,S05,S07
```

**The Mac must not reach the remote shots.** Its queue ends with S05, S08, S11:
- Before it gets there, stop the local job and restart it with only its own shots, for example `--shots S10,S06,S01,S09,S04,S03,S02`. render_film.py resumes and skips finished frames.
- Otherwise the Mac would start a remote shot, and `pull` would then refuse to bring that shot's remote frames into `renders/film/exr/`.

**Balancing:**
- The Mac does about 65 frames/h (3600 / 55.5).
- If the remote does R frames/h (GPUs x 3600 / its s/frame), give it about R / (R + 65) of the remaining frames, as whole shots, so both finish around the same time.
- Shot sizes come from plan.tsv: 120-150 frames each.
- You can add more shots later: run `start` again with the full remote list, for example `--shots S11,S08,S05,S07,S02`. Finished frames are skipped.

**Shot-filtered monitoring and checks:**
```bash
bash scripts/remote/sync.sh status USER@HOST PORT --shots S11,S08,S05,S07
bash scripts/remote/sync.sh pull   USER@HOST PORT                         # all settled remote frames
bash scripts/remote/sync.sh verify USER@HOST PORT --shots S11,S08 --sha
```
- `pull` never fetches frames of a shot the Mac has started.
- `verify` without `--shots` compares only the shots present on the host, so the Mac's own shots are never reported.

## 3. Runbook (host available)

Replace `USER@HOST` and `PORT` (default 22). Run everything on the Mac, from the project root.

**1. First contact (accept the host key).** Compare the fingerprint with the provider's console.
```bash
ssh -p PORT USER@HOST 'uname -a; nvidia-smi -L'
```
Expected: `Linux ... x86_64` and one `GPU n: NVIDIA ...` line per GPU.

**2. Upload.** It resumes if interrupted and verifies sha256 on the host.
```bash
python3 scripts/remote/bundle.py
bash scripts/remote/sync.sh push USER@HOST PORT
```
Expected:
```
push: 115 files (410.6 MB) -> USER@HOST:keys/ (port PORT)
push: verifying sha256 on the host ...
push: OK, all files verified on the host
```
If it says `rsync missing on the host`, run the `apt-get install rsync` line it prints, then push again.

**3. Setup.** Run it once to check, then a second time with the user's approval for downloads.
```bash
bash scripts/remote/sync.sh setup USER@HOST PORT              # checks; prints the URL it would fetch
bash scripts/remote/sync.sh setup USER@HOST PORT --download   # apt libs + Blender 5.3.0 tarball
```
- The URL follows download.blender.org's standard layout, `https://download.blender.org/release/Blender5.3/blender-5.3.0-linux-x64.tar.xz`, and is **unverified until it runs**. If it 404s, run on the host: `BLENDER_URL=<link from blender.org> bash keys/scripts/remote/setup_remote.sh --download`.
- Libraries it installs: `libx11-6 libxi6 libxxf86vm1 libxfixes3 libxrender1 libxkbcommon0 libsm6 libice6 libgl1 libegl1 libglu1-mesa xz-utils curl ca-certificates rsync python3`. It also checks `ldd` for anything still missing.

Expected at the end:
```
  [ok]   build hash 02f0899d78e3 matches the Mac build
  [render_device] OPTIX x1 (NVIDIA ...) | CPU off | denoiser OIDN on GPU | argument=optix, requested
  [render_device] render test OK: 160x90 16 spp on OPTIX in 0.xx s
  [ok]   OptiX render test passed
```

**4. Parity test** (section 4). Do it before production.

**5. Pick shots and launch** (section 2).
```bash
python3 scripts/remote/local_shots.py --suggest 4
bash scripts/remote/sync.sh launch USER@HOST PORT -- start --shots S11,S08,S05,S07
```
Expected:
```
ok: S11,S08,S05,S07 not started on this Mac
plan: ... 11 shots, 1464 frames
launch: 4 process(es) on [0,1,2,3] device=optix shots=S11,S08,S05,S07 frames=all res=FINAL spp=FINAL
  gpu 0 chunk 1/4 started -> .../renders/film/exr/_remote/gpu0.log
```
- `res=FINAL spp=FINAL` means nothing is overridden.
- Within those shots the frames are split round-robin across the host's GPUs (`--chunk i/n`). All GPUs on one host are the same model, so noise does not mix across machines.
- The processes are detached, so you can close ssh.
- After a crash, reboot or `stop`, the same `start` resumes. render_film writes `.tmp_` files and renames them when complete, and each worker retries 3 times.

**6. Monitor.**
```bash
bash scripts/remote/sync.sh status USER@HOST PORT --shots S11,S08,S05,S07
```
Example (from the local test with a fake renderer):
```
launched 2026-12-03 09:00 (2h00m ago)  procs 4 [0,1,2,3]  device optix  shots S11,S08,S05,S07  frames all  res FINAL  spp FINAL
gpu0  pid 4242    RUNNING          attempts 1 | [render_film] S08_0950.exr 14.1 s peak 10000 MB 6.80 MB
shot      done/total
S05        60/126
S07         0/120
S08       150/150     complete
S11       144/144     complete
TOTAL     354/540    (65.6%)
speed    ... s/frame per GPU process ...
ETA      186 frames left -> ...
disk     6.8 MB/frame avg, 2.4 GB written, 380 GB free
```

**7. Pull while rendering.** Repeat as often as you like.
```bash
bash scripts/remote/sync.sh pull USER@HOST PORT
while true; do bash scripts/remote/sync.sh pull USER@HOST PORT; sleep 600; done   # optional loop
```
- Frames go into `renders/film/exr/`, next to the Mac's frames, so `film_post.py --exr renders/film/exr` grades everything.
- Only frames untouched for 2 minutes are fetched. `.tmp_*` files never are.
- Existing local files are never overwritten.
- Frames of Mac-started shots are skipped, with a warning.

**8. Verify.**
```bash
bash scripts/remote/sync.sh verify USER@HOST PORT --shots S11,S08,S05,S07 --sha
PY=/Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13
$PY scripts/remote/compare_frames.py --check renders/film/exr --quick   # every EXR opens
```
Expected:
```
verify: host 540 frames, local 540, identical 540, missing locally 0, differ 0, local-only 0
```
- The pass has to cover the plan totals: S05 126, S07 120, S08 150, S11 144 (plan.tsv).
- If verify reports `DIFFERS`, move the local file aside and pull again.

**9. Done.** Stop and delete the rented machine in the provider's console. `launch.sh stop` only stops the renders.

## 4. Three-frame parity test (Metal here vs OptiX there)

Three frames from shots **in the Mac's queue**, so the Mac's own final frames in `renders/film/exr/` are the reference and no extra local render is needed:

| frame | why | when the Mac has it |
|---|---|---|
| `S03_0324` | fast: driver's eye at 12 m/s, mid-shot. Compares **motion blur** parity. | S03 is 6th in the Mac queue, after about 684 frames (about 10.5 h) |
| `S06_0696` | golden, mid-shot | 2nd shot, early |
| `S10_1236` | dusk, mid-shot | 1st shot, early |

On the host, one GPU, into a separate folder so nothing mixes with production. FINAL defaults apply, the seed is per frame, and the frames are deterministic:
```bash
ssh -p PORT USER@HOST 'cd keys && for j in S03:324 S06:696 S10:1236; do
  CUDA_VISIBLE_DEVICES=0 KEYS_DEVICE=optix KEYS_SLOT_HELD=1 ~/blender/blender-5.3.0-linux-x64/blender -b --factory-startup \
    --python scripts/render_film.py -- --shots ${j%%:*} --frames ${j##*:}-${j##*:} --out renders/parity/optix; done'
REMOTE_OUT=renders/parity/optix LOCAL_FRAMES="$PWD/renders/parity/optix" SETTLE_MIN=0 \
  bash scripts/remote/sync.sh pull USER@HOST PORT
$PY scripts/remote/compare_frames.py renders/film/exr renders/parity/optix --heatmap renders/parity/diff --json renders/parity/parity.json
```
- `compare_frames` pairs files by name, so only the three parity frames are compared.
- If `S03_0324` is not rendered on the Mac yet, judge the golden and dusk frames now and the blur frame later.
- A one-off local render of S03_0324 would wait for the Mac's GPU lock, which the running film job holds.

Output, one line per frame:
```
frame          size       mean%   p99%  meanStop  p99Stop  bias R/G/B %         verdict
S03_0324.exr   1920x1080  1.2     4.0    0.03      0.11     +0.04/-0.03/+0.02    MATCH
```
How to read it:
- **bias:** must be within ±1 % per channel. A missing texture, wrong sky, exposure, denoiser or blur shutter shows up here.
- **p99Stop:** at most 0.5 stop. Device noise is small and unbiased.
- **For the blur frame,** also open `renders/parity/diff/S03_0324_diff.png`. Streaks along edges mean a different shutter or motion path; even speckle is just noise.
- **On stand-ins this check measured:** identical gives 0, 2 % noise gives MATCH, +5 % gain gives DIFFERENT.

## 5. Cost estimate

```
hours = remote_frames x seconds_per_frame_per_GPU / GPUs / 3600        cost = hours x machine_price_per_hour
```
Measure s/frame from the parity frames or from `status`. remote_frames is the sum of the remote shots in plan.tsv, for example S11+S08+S05+S07 = 144+150+126+120 = 540.

| machine (fill in) | GPUs | s/frame per GPU (measured) | remote frames | hours | $/hour | cost (+ ~0.5 h setup, +10 % retries) |
|---|---|---|---|---|---|---|
| A: ______ | __ | ___ | ___ | ___ x ___ / __ / 3600 = ___ | ___ | ___ |
| B: ______ | __ | ___ | ___ | ___ x ___ / __ / 3600 = ___ | ___ | ___ |

- **Reference, this Mac:** 55.5 s/frame, so 1464 frames is 22.6 h and 540 frames is 8.3 h.
- **Worked example (hypothetical numbers):** a 4-GPU host at 20 s/frame per GPU renders the 540 remote frames in 540 x 20 / 4 / 3600 = **0.75 h**. Over the same time the Mac renders about 49 frames. That host could take far more than 4 shots: use the balancing rule in section 2.

## 6. Environment variables

| variable | default | effect |
|---|---|---|
| `KEYS_DEVICE` | `auto` (launch.sh sets `optix`) | auto, gpu, cpu, metal, optix, cuda, hip, oneapi. An explicit device or `gpu` is strict: it raises an error instead of rendering on the CPU. |
| `KEYS_GPU_INDEX` | unset | Use only this index of the chosen backend's devices. launch.sh uses `CUDA_VISIBLE_DEVICES` instead. |
| `KEYS_DENOISER` | `oidn` | OIDN everywhere, to match the Mac's look. `optix` opts in to the OptiX denoiser on OPTIX only; `keep` leaves the scene's choice alone. |
| `KEYS_SLOT_HELD` | 1 (set by launch.sh) | `scripts/common.py` skips its Mac-only Blender slot semaphore. |
| `KEYS_GPU` | **unset on the host** | If set to 1, `common.enable_gpu()` would take `.locks/gpu.lock`, which would serialise all GPUs, and would try Metal. On the Mac it stays as before. |
| `KEYS_MAC_ORDER` | `S10,S06,S01,S09,S04,S03,S02,S07,S05,S08,S11` | Mac queue order for local_shots.py. |
| `CHUNK_BASE` | 1 | render_film.py's `--chunk` is 1-based. |
| `REMOTE_DIR` (keys), `REMOTE_OUT` (renders/film/exr), `LOCAL_FRAMES` (renders/film/exr), `SETTLE_MIN` (2), `FORCE`, `SSH_EXTRA`, `SSH_BIN` | | Used by sync.sh; see its header. |

## 7. Troubleshooting

- **`OPTIX requested ... but not available`:** the driver is too old or the GPU is not OptiX-capable. Check with `setup_remote.sh`, then try `--device cuda`.
- **Out of GPU memory:** the peak is 10.0 GB, so rent 16-24 GB cards.
- **Out of host RAM** (a log ends with `Killed`): use fewer processes, for example `--gpus 0,1`, or more RAM.
- **`pull: WARNING skipped N frame(s) of shots this Mac has started`:** the host rendered a shot the Mac owns. Those remote frames stay on the host and are not used.
- **Re-pushing scripts while rendering is safe:** rsync replaces files by rename, and launch.sh never re-reads itself after a worker finishes. A changed scene mid-run gives mixed frames, so don't.
- **Blender exits 0 when a script raises,** unless the script calls `os._exit(1)`. render_film.py does.

## 8. Tested here vs untested until a host exists

**Tested on this Mac (no GPU rendering, no network):**
- render_device: CPU, auto (inspection only), strict errors, `gpu` alias, env overrides, CPU render test.
- bundle and scan on the real scene, including plan.tsv: 1464 frames.
- launch.sh with a fake renderer:
  - refuses a start without `--shots`, an unknown shot, and `all` mixed with names;
  - passes no `--res/--samples`;
  - counts handles (S08 = 150) and filters `status --shots`.
- Earlier tests still apply: retry, resume, stop, refusal while running, in-place overwrite.
- local_shots.py: log, jsonl and `.tmp_` detection, NEXT rule, `--suggest`, `--check`, assigned shots.
- sync.sh through a fake ssh with openrsync on both ends:
  - real 410.6 MB push with sha256 verification on the host;
  - launch guard refuses and records shots;
  - shot-filtered status, pull and verify;
  - pull skips frames of Mac-started shots.
- compare_frames and setup_remote.sh (mocked) as before. `bash -n` on all scripts. shellcheck is not installed here.

**Untested until a host exists:**
- the download URL;
- apt names on the real image;
- OptiX and CUDA device enabling and OIDN-GPU on NVIDIA;
- GNU rsync on the far end;
- `setsid` surviving logout;
- real nvidia-smi output;
- real s/frame and memory on NVIDIA;
- a real render_film.py run on Linux.

## Named jobs (build-up film: light-pass and construction frames)

Extra jobs run from an isolated host copy, `~/keys_b` (`rsync -a --exclude /renders ~/keys/ ~/keys_b/` on the host, then
`sync.sh push HOST PORT --job passes`), so `~/keys` never changes while a main-film worker is alive. Each job is its own
output folder with its own `_remote/` state, so jobs never touch each other.

| job | host folder | output | to the Mac |
|---|---|---|---|
| main | keys | renders/film/exr | renders/film/exr |
| passes | keys_b | renders/film/passes_exr | never (35-40 MB/frame; reduced on the host) |
| assemble | keys_b | renders/film/assemble_exr | never |
| buildup | keys_b | renders/film/buildup_exr | renders/film/buildup_exr |

- `launch.sh start` options: `--extra "--passes breakdown"`, `--plan-cmd "python3 scripts/film_buildup_plan.py --ranges passes"`
  (expected frames for status and the watch loop), and `--gpus G --chunk i/n` (one worker, one GPU; refused while any
  process uses that GPU unless FORCE_GPU=1).
- `chain.sh --after ~/keys/renders/film/exr --gpu G -- <start args>` (on the host) waits with kill -0 for the
  previous job's worker on GPU G, requires exit 0, and then starts the next job's chunk on that GPU. Its state goes in
  `_remote/chain_gpuG.status`.
- `sync.sh status|verify|pull|launch|push HOST PORT --job NAME`.
- `JOB=passes DISK_PCT=70 nohup bash scripts/remote/pull_loop.sh HOST PORT &` watches only, with no pull. It writes renders/film/remote_passes.log
  and remote_events_passes.log, and stops when every planned frame is on the host. `JOB=buildup` pulls the reduced frames.
