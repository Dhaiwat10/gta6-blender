#!/usr/bin/env bash
# Remote film render launcher: one headless Blender per GPU, resumable, detached (nohup + setsid).
# Runs ON THE RENTED LINUX MACHINE, from anywhere (paths are resolved from this file).
#
#   bash scripts/remote/launch.sh start  --shots S11,S08,S05   (REQUIRED: explicit whole shots, or 'all')
#                                        [--frames A-B] [--res WxH] [--samples N] [--out renders/film/exr]
#                                        [--gpus auto|0,1,..] [--device optix|cuda|cpu] [--retries 3]
#                                        [--plan "S01=1-144,S02=145-264"] [--plan-cmd "python3 scripts/x.py --ranges y"]
#                                        [--extra "--more render_film args"] [--chunk i/n --gpus G] [--dry-run]
#   bash scripts/remote/launch.sh status [--out DIR] [--shots S11,S08]   frames done/total per shot, s/frame, ETA, errors
#   bash scripts/remote/launch.sh stop   [--out DIR]      SIGTERM every worker (resume later with start)
#   bash scripts/remote/launch.sh logs   [--out DIR]      tail -f all GPU logs
#
# Each GPU i (k-th of n) runs, in a retry loop (render_film.py skips finished frames, so a crash or a
# stop/start just resumes):
#   CUDA_VISIBLE_DEVICES=i KEYS_DEVICE=optix KEYS_SLOT_HELD=1 (KEYS_GPU unset) \
#   blender -b --factory-startup --python scripts/render_film.py -- --shots S --out DIR --chunk <k+CHUNK_BASE>/n
#           [--frames A-B] [--res WxH] [--samples N]
# --res / --samples are passed ONLY when given here, so render_film.py's FINAL defaults apply (1920x1080,
# 128 spp, adaptive 0.02, OIDN, motion blur 0.5, persistent data, scene reopened per shot and every 48 frames).
# Splitting with the Mac's render: give each machine WHOLE shots (--shots), never a shot the other started.
# KEYS_SLOT_HELD=1 makes scripts/common.py skip its machine-wide slot semaphore (a Mac-only rule);
# leaving KEYS_GPU unset keeps common.enable_gpu() away from .locks/gpu.lock (which would serialise
# all GPUs); scripts/render_device.py then picks the device. CHUNK_BASE (env, default 1) = number
# of the first chunk as render_film.py expects it ("1/4" .. "4/4"; set CHUNK_BASE=0 for "0/4".."3/4").
#
# State lives in <out>/_remote/: launch.env, plan.tsv (shot first last, incl. dissolve handles; from
# film_shots.PLAN via make_plan.py, else the copy pushed in remote_bundle/plan.tsv), gpu<i>.log, gpu<i>.pid,
# gpu<i>.exit. Frames are <out>/S01_0001.exr etc. Blender: $BLENDER, else ~/blender/blender-5.3.0-linux-x64/blender,
# else `blender` on PATH.
#
# Named jobs (e.g. the build-up film's light-pass frames) are just another --out folder: each output folder has
# its own _remote/ state (launch.env, plan.tsv, gpu<i>.env/.log/.pid/.exit), so jobs never touch each other.
#   --extra "ARGS"   extra render_film.py arguments (e.g. "--passes breakdown")
#   --plan-cmd CMD   expected frames: CMD (run in the project root) prints "SHOT FIRST LAST" lines -> plan.tsv,
#                    used by status (done/total per shot) and by the pull loop (expected count)
#   --chunk i/n      start ONE worker for chunk i of n on the single GPU given by --gpus G (a later start adds
#                    another chunk on another GPU; workers of this job already running elsewhere are left alone).
#                    Refused if any process is using GPU G (nvidia-smi compute apps), unless FORCE_GPU=1.
#   bash scripts/remote/launch.sh start --out renders/film/passes_exr --shots all --frames buildup-passes \
#        --extra "--passes breakdown" --plan-cmd "python3 scripts/film_buildup_plan.py --ranges passes" --gpus 0 --chunk 1/2
#   --tag T          with --chunk: name this worker's state files T.env/.log/.pid/.exit instead of gpu<G>.* (e.g. c3),
#                    so one GPU can run several chunks one after another (scripts/remote/chain.sh --queue)
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
CHUNK_BASE="${CHUNK_BASE:-1}"

die() { echo "launch.sh: $*" >&2; exit 1; }

find_blender() {
  local c
  for c in "${BLENDER:-}" "$HOME/blender/blender-5.3.0-linux-x64/blender" "$(command -v blender 2>/dev/null || true)"; do
    if [ -n "$c" ] && [ -x "$c" ]; then echo "$c"; return 0; fi
  done
  return 1
}

# ---------------------------------------------------------------- arguments
CMD="${1:-}"; [ $# -gt 0 ] && shift
WARGS=()
if [ "$CMD" = "_worker" ]; then
  [ $# -ge 3 ] || die "_worker needs <k> <n> <gpu>"
  WARGS=("$1" "$2" "$3"); shift 3
fi
SHOTS=""; FRAMES=""; RES=""; SAMPLES=""; OUT=renders/film/exr; GPUS=auto
DEVICE="${KEYS_DEVICE:-optix}"; RETRIES=3; PLAN=""; PLAN_CMD=""; EXTRA=""; DRY=0; ONECHUNK=""; TAG=""
while [ $# -gt 0 ]; do
  case "$1" in
    --shots) SHOTS="$2"; shift 2;;
    --frames) FRAMES="$2"; shift 2;;
    --res) RES="$2"; shift 2;;
    --samples) SAMPLES="$2"; shift 2;;
    --out) OUT="$2"; shift 2;;
    --gpus) GPUS="$2"; shift 2;;
    --device) DEVICE="$2"; shift 2;;
    --retries) RETRIES="$2"; shift 2;;
    --plan) PLAN="$2"; shift 2;;
    --extra) EXTRA="$2"; shift 2;;
    --plan-cmd) PLAN_CMD="$2"; shift 2;;
    --chunk) ONECHUNK="$2"; shift 2;;
    --tag) TAG="$2"; shift 2;;
    --dry-run) DRY=1; shift;;
    -h|--help) sed -n '2,30p' "$0"; exit 0;;
    *) die "unknown argument: $1";;
  esac
done
case "$OUT" in /*) ;; *) OUT="$ROOT/$OUT";; esac
STATE="$OUT/_remote"
[[ "$TAG" =~ ^[A-Za-z0-9_-]*$ ]] || die "--tag: letters, digits, _ and - only"

alive() { [ -n "${1:-}" ] && kill -0 "$1" 2>/dev/null; }

running_pids() {
  local f p
  for f in "$STATE"/*.pid; do
    [ -f "$f" ] || continue
    case "$(basename "$f")" in chain_*) continue;; esac
    p="$(cat "$f" 2>/dev/null)"
    if alive "$p"; then echo "$p"; fi
  done
}

write_plan() {   # "S01=1-120,S02=121-250" or "S01=120,S02=130" -> plan.tsv (shot first last)
  local spec="$1" item shot rng first last
  : > "$STATE/plan.tsv.tmp"
  IFS=',' read -r -a items <<< "$spec"
  for item in "${items[@]}"; do
    shot="${item%%=*}"; rng="${item#*=}"
    case "$rng" in
      *-*) first="${rng%-*}"; last="${rng#*-}";;
      *) first=1; last="$rng";;
    esac
    printf '%s\t%s\t%s\n' "$shot" "$first" "$last" >> "$STATE/plan.tsv.tmp"
  done
  mv "$STATE/plan.tsv.tmp" "$STATE/plan.tsv"
}

# ---------------------------------------------------------------- worker (internal)
worker() {   # worker <k> <n> <gpu>
  local k="$1" n="$2" gpu="$3" try rc=1 chunk t="${TAG:-gpu$3}"
  # shellcheck disable=SC1091
  if [ -f "$STATE/$t.env" ]; then . "$STATE/$t.env"; else . "$STATE/launch.env"; fi
  echo $$ > "$STATE/$t.pid"
  rm -f "$STATE/$t.exit"
  chunk="$((k + CHUNK_BASE))/$n"
  unset KEYS_GPU
  export KEYS_SLOT_HELD=1 KEYS_DEVICE="$DEVICE"
  if [ "$DEVICE" != "cpu" ]; then export CUDA_VISIBLE_DEVICES="$gpu"; fi
  local args=(--shots "$SHOTS" --out "$OUT" --chunk "$chunk")
  if [ -n "$FRAMES" ]; then args+=(--frames "$FRAMES"); fi
  if [ -n "$RES" ]; then args+=(--res "$RES"); fi            # else render_film.py FINAL defaults
  if [ -n "$SAMPLES" ]; then args+=(--samples "$SAMPLES"); fi
  # shellcheck disable=SC2206
  if [ -n "$EXTRA" ]; then args+=($EXTRA); fi
  try=1
  while [ "$try" -le "$RETRIES" ]; do
    echo "=== $(date '+%F %T') gpu $gpu chunk $chunk attempt $try/$RETRIES: $BLENDER_BIN -b --factory-startup --python $ROOT/scripts/render_film.py -- ${args[*]}"
    "$BLENDER_BIN" -b --factory-startup --python "$ROOT/scripts/render_film.py" -- "${args[@]}"
    rc=$?
    echo "=== $(date '+%F %T') gpu $gpu exit code $rc"
    [ "$rc" -eq 0 ] && break
    try=$((try + 1))
    sleep 15
  done
  echo "$rc" > "$STATE/$t.exit"
}

# ---------------------------------------------------------------- start
start() {
  local blender gpu_list k n g pids
  blender="$(find_blender)" || die "Blender not found (run setup_remote.sh --download, or set BLENDER)"
  [ -f "$ROOT/scripts/render_film.py" ] || die "scripts/render_film.py missing (push the bundle first)"
  [ -n "$SHOTS" ] || die "--shots is required: an explicit list of WHOLE shots (e.g. --shots S11,S08,S05) or 'all'"
  case ",$SHOTS," in *,all,*) [ "$SHOTS" = all ] || die "--shots: 'all' cannot be mixed with shot names";; esac
  mkdir -p "$STATE" || die "cannot create $STATE"
  # one start at a time per job (two GPUs may claim chunks of the same job at the same moment)
  local waited=0
  until mkdir "$STATE/.start.lock" 2>/dev/null; do
    sleep 1; waited=$((waited + 1))
    if [ "$waited" -ge 120 ]; then echo "launch.sh: breaking stale $STATE/.start.lock" >&2; rmdir "$STATE/.start.lock" 2>/dev/null; waited=0; fi
  done
  trap 'rmdir "$STATE/.start.lock" 2>/dev/null' EXIT
  pids="$(running_pids)"
  if [ -z "$ONECHUNK" ]; then
    [ -z "$pids" ] || die "workers still running (pids: $(echo $pids)); use 'status' or 'stop' first"
  fi

  if [ "$DEVICE" = "cpu" ]; then
    gpu_list="cpu"
  elif [ "$GPUS" = "auto" ]; then
    command -v nvidia-smi >/dev/null || die "nvidia-smi not found; pass --gpus or --device cpu"
    gpu_list="$(nvidia-smi --query-gpu=index --format=csv,noheader | tr -d ' ' | paste -sd, -)"
    [ -n "$gpu_list" ] || die "nvidia-smi lists no GPU"
  else
    gpu_list="$GPUS"
  fi
  IFS=',' read -r -a gpus <<< "$gpu_list"
  n="${#gpus[@]}"
  local ci=""
  if [ -n "$ONECHUNK" ]; then
    [[ "$ONECHUNK" =~ ^([0-9]+)/([0-9]+)$ ]] || die "--chunk needs i/n"
    ci="${BASH_REMATCH[1]}"; n="${BASH_REMATCH[2]}"
    [ "$ci" -ge 1 ] && [ "$ci" -le "$n" ] || die "--chunk i/n needs 1 <= i <= n"
    [ "${#gpus[@]}" = 1 ] || die "--chunk needs exactly one GPU (--gpus G)"
    g="${gpus[0]}"
    if alive "$(cat "$STATE/${TAG:-gpu$g}.pid" 2>/dev/null)"; then die "worker ${TAG:-gpu$g} of this job is already running"; fi
    if [ "$DEVICE" != cpu ] && [ "${FORCE_GPU:-0}" != 1 ] && command -v nvidia-smi >/dev/null; then
      local uuid busy
      uuid="$(nvidia-smi --query-gpu=index,uuid --format=csv,noheader | awk -F', ' -v g="$g" '$1==g {print $2}')"
      [ -n "$uuid" ] || die "no GPU with index $g"
      busy="$(nvidia-smi --query-compute-apps=gpu_uuid,pid --format=csv,noheader 2>/dev/null | grep -F "$uuid" | awk -F', ' '{print $2}' | paste -sd, -)"
      [ -z "$busy" ] || die "gpu $g is busy (pids $busy); FORCE_GPU=1 to start anyway"
    fi
  fi


  if [ -n "$PLAN_CMD" ]; then
    (cd "$ROOT" && eval "$PLAN_CMD") > "$STATE/plan.tsv.tmp$$" || die "--plan-cmd failed: $PLAN_CMD"
    awk 'NF>=3 && $2 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ {print $1"\t"$2"\t"$3}' "$STATE/plan.tsv.tmp$$" > "$STATE/plan.tsv.new$$"
    mv "$STATE/plan.tsv.new$$" "$STATE/plan.tsv"; rm -f "$STATE/plan.tsv.tmp$$"
    [ -s "$STATE/plan.tsv" ] || die "--plan-cmd printed no 'SHOT FIRST LAST' lines"
    echo "plan: $(wc -l < "$STATE/plan.tsv" | tr -d ' ') ranges, $(awk '{s+=$3-$2+1} END {print s}' "$STATE/plan.tsv") frames (from: $PLAN_CMD)"
  elif [ -n "$PLAN" ]; then
    write_plan "$PLAN"
  elif [ ! -s "$STATE/plan.tsv" ] && [ -f "$HERE/make_plan.py" ]; then
    KEYS_SLOT_HELD=1 "$blender" -b --factory-startup --python "$HERE/make_plan.py" -- "$STATE/plan.tsv" \
      2>&1 | grep '\[make_plan\]' || true
  fi
  if [ ! -s "$STATE/plan.tsv" ] && [ -s "$ROOT/remote_bundle/plan.tsv" ]; then
    cp "$ROOT/remote_bundle/plan.tsv" "$STATE/plan.tsv" && echo "plan: using remote_bundle/plan.tsv"
  fi
  if [ -s "$STATE/plan.tsv" ] && [ "$SHOTS" != all ]; then      # every requested shot must exist
    for x in $(echo "$SHOTS" | tr ',' ' '); do
      grep -q "^$x[[:space:]]" "$STATE/plan.tsv" || die "shot $x is not in the plan ($(cut -f1 "$STATE/plan.tsv" | paste -sd, -))"
    done
  fi

  if [ "$DRY" != 1 ]; then
    local start_epoch
    start_epoch="$(date +%s)"
    if [ -f "$STATE/launch.env" ] && { [ -n "$pids" ] || { [ -n "$ONECHUNK" ] && [ -n "$PLAN_CMD" ] && \
         grep -qxF "PLAN_CMD=$(printf '%q' "$PLAN_CMD")" "$STATE/launch.env"; }; }; then   # adding a chunk to this job: keep its start
      start_epoch="$(sed -n 's/^START_EPOCH=//p' "$STATE/launch.env")"
    fi
    {
      echo "START_EPOCH=$start_epoch"
      printf 'SHOTS=%q\nFRAMES=%q\nRES=%q\nSAMPLES=%q\nOUT=%q\nDEVICE=%q\nRETRIES=%q\nEXTRA=%q\n' \
        "$SHOTS" "$FRAMES" "$RES" "$SAMPLES" "$OUT" "$DEVICE" "$RETRIES" "$EXTRA"
      printf 'GPU_LIST=%q\nNPROC=%q\nBLENDER_BIN=%q\nCHUNK_BASE=%q\nPLAN_CMD=%q\n' "$gpu_list" "$n" "$blender" "$CHUNK_BASE" "$PLAN_CMD"
    } > "$STATE/launch.env.tmp$$"
    mv "$STATE/launch.env.tmp$$" "$STATE/launch.env"
  fi

  echo "launch: $n process(es) on [${gpu_list}] device=$DEVICE shots=$SHOTS frames=${FRAMES:-all} res=${RES:-FINAL} spp=${SAMPLES:-FINAL}"
  echo "        out=$OUT"
  local ks
  if [ -n "$ci" ]; then ks=$((ci - CHUNK_BASE)); else ks="$(seq 0 $((n - 1)))"; fi
  for k in $ks; do
    if [ -n "$ci" ]; then g="${gpus[0]}"; else g="${gpus[$k]}"; fi
    local t="gpu$g"; [ -n "$ci" ] && [ -n "$TAG" ] && t="$TAG"
    if [ "$DRY" = 1 ]; then
      echo "  [dry-run] gpu $g chunk $((k + CHUNK_BASE))/$n -> $STATE/$t.log"
      continue
    fi
    cp "$STATE/launch.env" "$STATE/$t.env"
    printf 'CHUNK=%s\nGPU=%s\n' "$((k + CHUNK_BASE))/$n" "$g" >> "$STATE/$t.env"
    echo "=== $(date '+%F %T') launch gpu $g chunk $((k + CHUNK_BASE))/$n" >> "$STATE/$t.log"
    local wt=(); [ "$t" != "gpu$g" ] && wt=(--tag "$t")
    if command -v setsid >/dev/null; then
      setsid nohup bash "$HERE/launch.sh" _worker "$k" "$n" "$g" --out "$OUT" ${wt[@]+"${wt[@]}"} >> "$STATE/$t.log" 2>&1 < /dev/null &
    else
      nohup bash "$HERE/launch.sh" _worker "$k" "$n" "$g" --out "$OUT" ${wt[@]+"${wt[@]}"} >> "$STATE/$t.log" 2>&1 < /dev/null &
    fi
    echo "  gpu $g chunk $((k + CHUNK_BASE))/$n started -> $STATE/$t.log"
  done
  [ "$DRY" = 1 ] || { sleep 2; echo "check progress: bash scripts/remote/launch.sh status --out \"$OUT\""; }
}

# ---------------------------------------------------------------- stop / logs
stop() {
  local f p
  for f in "$STATE"/*.pid; do
    [ -f "$f" ] || continue
    p="$(cat "$f")"
    if alive "$p"; then
      kill -TERM -- "-$p" 2>/dev/null || { pkill -TERM -P "$p" 2>/dev/null; kill -TERM "$p" 2>/dev/null; }
      echo "stopped $(basename "$f" .pid) (pid $p)"
    fi
  done
  echo "note: render_film.py writes .tmp_<frame> and renames when complete, so an interrupted frame is just re-rendered on start"
}

logs() { tail -n 20 -F "$STATE"/*.log; }

# ---------------------------------------------------------------- status
status() {
  command -v python3 >/dev/null || die "python3 needed for status"
  python3 - "$OUT" "$STATE" "$ROOT" "$SHOTS" <<'PY'
import os, re, sys, time, glob, shutil, subprocess
out, state, root, shots_cli = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
now = time.time()
env = {}
try:
    for line in open(os.path.join(state, "launch.env")):
        if "=" in line:
            k, v = line.rstrip("\n").split("=", 1)
            v = v[1:-1] if len(v) > 1 and v[0] == v[-1] == "'" else re.sub(r"\\(.)", r"\1", v)   # undo printf %q
            env[k] = "" if v in ("''", '""') else v
except OSError:
    pass
FR = re.compile(r"^(S\d+)_(\d+)\.exr$")
files = []
try:
    with os.scandir(out) as it:
        for e in it:
            m = FR.match(e.name)
            if m and e.is_file():
                st = e.stat()
                if st.st_size == 0:
                    continue
                files.append((m.group(1), int(m.group(2)), st.st_mtime, st.st_size))
except FileNotFoundError:
    print("no output folder yet:", out); sys.exit(0)
plan, plan_src = [], None
for cand in (os.path.join(state, "plan.tsv"), os.path.join(root, "remote_bundle", "plan.tsv")):
    try:
        rows = [l.split() for l in open(cand)]
        plan = [(p[0], int(p[1]), int(p[2])) for p in rows if len(p) >= 3]
        if plan:
            plan_src = cand
            break
    except (OSError, ValueError):
        plan = []
def in_plan(shot, f):
    return not plan or any(s == shot and a <= f <= b for s, a, b in plan)
done, mt, sizes, outside = {}, [], [], 0
for shot, f, m_t, size in files:
    if not in_plan(shot, f):
        outside += 1; continue
    done[shot] = done.get(shot, 0) + 1
    mt.append(m_t); sizes.append(size)
shots_sel = shots_cli or env.get("SHOTS", "all") or "all"
sel = None if shots_sel in ("all", "") else set(shots_sel.split(","))
def fmt_t(s):
    s = int(max(0, s)); return "%dh%02dm" % (s // 3600, s % 3600 // 60) if s >= 3600 else "%dm%02ds" % (s // 60, s % 60)
start = float(env.get("START_EPOCH", 0) or 0)
nproc = int(env.get("NPROC", 1) or 1)
if env.get("PLAN_CMD"):          # single-chunk starts: count the workers that exist
    nproc = max(1, len([e for e in glob.glob(os.path.join(state, "*.env")) if not os.path.basename(e).startswith("launch")]))
print("output   %s" % out)
if start:
    print("launched %s (%s ago)  procs %d [%s]  device %s  shots %s  frames %s  res %s  spp %s" % (
        time.strftime("%Y-%m-%d %H:%M", time.localtime(start)), fmt_t(now - start), nproc, env.get("GPU_LIST", "?"),
        env.get("DEVICE", "?"), shots_sel, env.get("FRAMES") or "all", env.get("RES") or "FINAL", env.get("SAMPLES") or "FINAL"))
# workers
alive_n = 0
logs = sorted(l for l in glob.glob(os.path.join(state, "*.log")) if not os.path.basename(l).startswith("chain_"))
ERR = re.compile(r"Traceback|Error|ERROR|error:|exception|Exception|out of memory|OUT_OF_MEMORY|CUDA_ERROR|OPTIX_ERROR|"
                 r"Segmentation fault|Killed|failed|FAILED|exit code [1-9]")
TIM = re.compile(r"(S\d+_\d+)\.exr\D.*?(\d+(?:\.\d+)?)\s*s(?:ec)?\b")
log_times = []
print()
for lg in logs:
    tag = os.path.basename(lg)[:-4]
    pid = exitc = None
    try: pid = int(open(os.path.join(state, tag + ".pid")).read().strip())
    except (OSError, ValueError): pass
    try: exitc = open(os.path.join(state, tag + ".exit")).read().strip()
    except OSError: pass
    run = False
    if pid:
        try: os.kill(pid, 0); run = True
        except (ProcessLookupError, PermissionError): run = False
    alive_n += run
    lines = open(lg, errors="replace").read().splitlines()
    attempts = sum(1 for l in lines if " attempt " in l and l.startswith("==="))
    last = next((l for l in reversed(lines) if l.strip()), "")
    for l in lines:
        m = TIM.search(l)
        if m and "attempt" not in l:
            log_times.append(float(m.group(2)))
    stat = "RUNNING" if run else ("DONE" if exitc == "0" else ("EXITED rc=%s" % exitc if exitc else "STOPPED/CRASHED"))
    print("%-5s pid %-7s %-16s attempts %d | %s" % (tag, pid or "-", stat, attempts, last[-110:]))
# per shot
print()
tot_done = tot_all = 0
names = list(dict.fromkeys(p[0] for p in plan)) or sorted(done)
known = bool(plan)
print("%-6s %13s" % ("shot", "done/total"))
for nm in names:
    if sel and nm not in sel:
        continue
    d = done.get(nm, 0)
    t = sum(b - a + 1 for s, a, b in plan if s == nm) or None
    tot_done += d
    tot_all += t or 0
    print("%-6s %6d/%-6s%s" % (nm, d, t if t is not None else "?", "  complete" if t and d >= t else ""))
for nm in sorted(set(done) - set(names)):
    print("%-6s %6d/?      (not in plan)" % (nm, done[nm])); tot_done += done[nm]
if outside:
    print("(%d frame file(s) in the folder lie outside the plan and are not counted)" % outside)
if not known:
    print("(no plan.tsv in %s or remote_bundle/: per-shot totals unknown)" % state)
if env.get("FRAMES"):
    print("(note: launched with --frames %s; totals come from the full plan)" % env["FRAMES"])
pct = (100.0 * tot_done / tot_all) if tot_all else 0
print("%-6s %6d/%-6s %s" % ("TOTAL", tot_done, tot_all or "?", ("(%.1f%%)" % pct) if tot_all else ""))
# speed / ETA
print()
sess = sorted(t for t in mt if start and t >= start)
if sess:
    end = now if alive_n else sess[-1]
    el = end - start
    wall = el / len(sess)
    print("speed    %d frames this session in %s -> %.1f s/frame per GPU process, %.1f s/frame wall (%d procs)"
          % (len(sess), fmt_t(el), wall * nproc, wall, nproc))
    if log_times:
        lt = sorted(log_times)
        print("         render times in logs: median %.1f s, mean %.1f s over %d frames" % (lt[len(lt)//2], sum(lt)/len(lt), len(lt)))
    if tot_all and alive_n:
        rem = max(0, tot_all - tot_done)
        print("ETA      %d frames left -> %s (about %s)" % (rem, fmt_t(rem * wall), time.strftime("%Y-%m-%d %H:%M", time.localtime(now + rem * wall))))
    elif not alive_n:
        print("ETA      no worker running")
else:
    print("speed    no frame finished in this session yet")
if sizes:
    avg = sum(sizes) / len(sizes)
    du = shutil.disk_usage(out)
    rem = max(0, tot_all - tot_done) if tot_all else 0
    print("disk     %.1f MB/frame avg, %.1f GB written, %.1f GB free%s" % (avg / 1e6, sum(sizes) / 1e9, du.free / 1e9,
          ("; remaining frames need ~%.1f GB%s" % (rem * avg / 1e9, "  <-- PULL AND FREE SPACE" if rem * avg > du.free * 0.9 else "")) if rem else ""))
# GPUs
if shutil.which("nvidia-smi"):
    try:
        q = subprocess.run(["nvidia-smi", "--query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                            "--format=csv,noheader"], capture_output=True, text=True, timeout=10).stdout.strip()
        print("gpus     " + q.replace("\n", "\n         "))
    except Exception as e:
        print("gpus     nvidia-smi failed:", e)
# errors
print()
any_err = False
for lg in logs:
    hits = [l for l in open(lg, errors="replace").read().splitlines() if ERR.search(l)]
    if hits:
        any_err = True
        print("last error lines in %s:" % os.path.basename(lg))
        for l in hits[-5:]:
            print("   " + l[-160:])
if not any_err:
    print("no error lines in the logs")
PY
}

main() {
  case "$CMD" in
    start) start;;
    status) status;;
    stop) stop;;
    logs) logs;;
    _worker) worker "${WARGS[@]}";;
    *) sed -n '2,24p' "$0"; return 1;;
  esac
}
# one line, parsed before it runs: bash never reads this file again after a worker finishes, so
# replacing launch.sh while workers run (e.g. a re-push) cannot break them
main; exit $?
