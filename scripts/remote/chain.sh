#!/usr/bin/env bash
# Runs ON THE HOST. Hand one GPU from a finished job to the next job(s). One worker per GPU at a time.
#   1. wait until the previous worker on GPU G has exited: its exit file exists and its pid (kill -0) is gone
#      (a worker that has not started yet, or is retrying, counts as not finished); require exit code 0, else ABORT;
#   2. then one of:
#      fixed:  launch.sh start <args after --> --gpus G                        (args carry --chunk i/n)
#      queue:  --queue 1/4,2/4,..  claim the next unclaimed chunk of that job (atomic mkdir <out>/_remote/claim_<i>),
#              run it as worker c<i> (--chunk i/n --tag c<i>), wait (kill -0), require exit 0, claim the next ...
#      seq:    --seq assemble,passes   the same, job after job, each job defined in scripts/remote/jobs/<name>.job:
#                  QUEUE 1/4,2/4,3/4,4/4
#                  LINK renders/film/assemble_c%s.log        (optional symlink to c<i>.log, relative to the root)
#                  ARG --out
#                  ARG renders/film/assemble_exr             (one launch.sh start argument per ARG line)
#              A GPU that frees early simply claims more chunks; chunks another GPU claimed are skipped.
#   A chunk that exits non-zero stops this GPU (ABORT): it claims nothing further.
#   Pre-claiming (mkdir <out>/_remote/claim_<i>; echo HOLD > .../by) keeps chunks from being started at all.
# Status: chain_gpu<G>.status / .log in the _remote/ of every job this chain serves (and of the fixed/queue job).
#
#   setsid nohup bash scripts/remote/chain.sh --after ~/keys/renders/film/exr --gpu 0 --seq assemble,passes \
#       > /dev/null 2>&1 < /dev/null &
# --after-tag T: the previous worker is T (default gpu<G>).
# --after-chain PID --after-status FILE: instead of a worker, wait (kill -0) until another chain process has exited,
#   then require its status FILE to start with QUEUE-DONE (an ABORTed chain stops this one too).
# --claim-prefix P: claims/tags are claim_P<i> / P<i> (e.g. e3 for chunk 3/8) so a finer split of chunks that were
#   pre-claimed (claim_<i>, by SPLIT) never collides with them.  --name N: this chain's own files are N.status/.pid/.log
#   (default chain_gpu<G>; must start with chain_ so status displays skip it).
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
AFTER=""; GPU=""; ATAG=""; QUEUE=""; LINK=""; SEQ=""; POLL="${POLL:-15}"; ACHAIN=""; ASTATUS=""; CP=""; NAME=""
while [ $# -gt 0 ]; do
  case "$1" in
    --after) AFTER="$2"; shift 2;;
    --gpu) GPU="$2"; shift 2;;
    --after-tag) ATAG="$2"; shift 2;;
    --queue) QUEUE="$2"; shift 2;;
    --link) LINK="$2"; shift 2;;
    --seq) SEQ="$2"; shift 2;;
    --after-chain) ACHAIN="$2"; shift 2;;
    --after-status) ASTATUS="$2"; shift 2;;
    --claim-prefix) CP="$2"; shift 2;;
    --name) NAME="$2"; shift 2;;
    --) shift; break;;
    *) echo "chain.sh: unknown argument $1" >&2; exit 1;;
  esac
done
{ [ -n "$AFTER" ] || { [ -n "$ACHAIN" ] && [ -n "$ASTATUS" ]; }; } && [ -n "$GPU" ] || { echo "usage: chain.sh --after <prev job out dir> | --after-chain PID --after-status F  --gpu G [--seq a,b | --queue i/n,.. -- args | -- args]" >&2; exit 1; }
[ -z "$AFTER" ] || case "$AFTER" in /*) ;; *) AFTER="$ROOT/$AFTER";; esac
NAME="${NAME:-chain_gpu$GPU}"
case "$NAME" in chain_*) ;; *) echo "chain.sh: --name must start with chain_" >&2; exit 1;; esac
[[ "$CP" =~ ^[A-Za-z]*$ ]] || { echo "chain.sh: --claim-prefix: letters only" >&2; exit 1; }
ATAG="${ATAG:-gpu$GPU}"

abs() { case "$1" in /*) echo "$1";; *) echo "$ROOT/$1";; esac; }
outdir_of() { local o="" p=""; for x in "$@"; do [ "$p" = "--out" ] && o="$x"; p="$x"; done; [ -n "$o" ] && abs "$o"; }

# job table: names, and per job its out dir / queue / link / args file
JOBS=(); STDIRS=()
if [ -n "$SEQ" ]; then
  IFS=',' read -r -a JOBS <<< "$SEQ"
  for j in "${JOBS[@]}"; do
    f="$HERE/jobs/$j.job"; [ -f "$f" ] || { echo "chain.sh: no job file $f" >&2; exit 1; }
    a=(); while IFS= read -r ln; do case "$ln" in "ARG "*) a+=("${ln#ARG }");; esac; done < "$f"
    o="$(outdir_of "${a[@]}")"; [ -n "$o" ] || { echo "chain.sh: $f has no ARG --out" >&2; exit 1; }
    grep -q '^QUEUE ' "$f" || { echo "chain.sh: $f has no QUEUE line" >&2; exit 1; }
    STDIRS+=("$o/_remote")
  done
else
  o="$(outdir_of "$@")"; [ -n "$o" ] || { echo "chain.sh: the launch args need --out" >&2; exit 1; }
  STDIRS+=("$o/_remote")
fi
for d in "${STDIRS[@]}"; do mkdir -p "$d"; echo $$ > "$d/$NAME.pid"; done
say() { local d; for d in "${STDIRS[@]}"; do echo "$(date '+%F %T') $*" >> "$d/$NAME.log"; echo "$*" > "$d/$NAME.status"; done; }
LOG1="${STDIRS[0]}/$NAME.log"

wait_worker() {   # state_dir tag -> waits; echoes the exit code ('' if none)
  local d="$1" t="$2" p
  while :; do
    p="$(cat "$d/$t.pid" 2>/dev/null)"
    if [ -f "$d/$t.exit" ] && ! { [ -n "$p" ] && kill -0 "$p" 2>/dev/null; }; then break; fi
    sleep "$POLL"
  done
  cat "$d/$t.exit" 2>/dev/null
}

DONE_HERE=""
run_queue() {   # name queue link stdir args...   -> 0 ok / 1 abort
  local name="$1" q="$2" lnk="$3" st="$4"; shift 4
  local c i lk rc chunks
  IFS=',' read -r -a chunks <<< "$q"
  for c in "${chunks[@]}"; do
    i="${c%/*}"
    local tg="${CP:-c}$i"
    mkdir "$st/claim_$CP$i" 2>/dev/null || continue          # another GPU has it (or it is held)
    echo "gpu $GPU $(date '+%F %T')" > "$st/claim_$CP$i/by"
    if ! bash "$HERE/launch.sh" start "$@" --gpus "$GPU" --chunk "$c" --tag "$tg" >> "$st/$NAME.log" 2>&1; then
      say "ABORT: launch.sh start failed for $name chunk $c on gpu $GPU (see $st/$NAME.log)"; return 1
    fi
    if [ -n "$lnk" ]; then lk="$(abs "$(printf "$lnk" "$i")")"; ln -sfn "$st/$tg.log" "$lk"; fi
    say "STARTED $name chunk $c on gpu $GPU at $(date '+%F %T')"
    rc="$(wait_worker "$st" "$tg")"
    if [ "$rc" != "0" ]; then
      say "ABORT: $name chunk $c on gpu $GPU exited with '${rc:-?}'; gpu $GPU takes no more chunks"; return 1
    fi
    DONE_HERE="$DONE_HERE $name:$c"
    say "DONE $name chunk $c on gpu $GPU (exit 0) at $(date '+%F %T')"
  done
  return 0
}

if [ -n "$ACHAIN" ]; then
  say "WAITING for chain pid $ACHAIN on gpu $GPU to finish${SEQ:+; then $SEQ}"
  while kill -0 "$ACHAIN" 2>/dev/null; do sleep "$POLL"; done
  sleep 2
  ST_PREV="$(cat "$ASTATUS" 2>/dev/null)"
  case "$ST_PREV" in
    QUEUE-DONE*) say "previous chain $ACHAIN finished: ${ST_PREV:0:120}; gpu $GPU is free";;
    *) say "ABORT: previous chain $ACHAIN ended with status '${ST_PREV:0:160}'; nothing started on gpu $GPU"; exit 1;;
  esac
else
  say "WAITING for worker $ATAG of $AFTER (pid $(cat "$AFTER/_remote/$ATAG.pid" 2>/dev/null || echo 'not started yet'))${SEQ:+; then $SEQ}"
  RC="$(wait_worker "$AFTER/_remote" "$ATAG")"
  if [ "$RC" != "0" ]; then
    say "ABORT: worker $ATAG of $AFTER exited with '${RC:-?}'; nothing started on gpu $GPU"
    exit 1
  fi
  say "previous worker $ATAG exited 0; gpu $GPU is free"
fi

if [ -n "$SEQ" ]; then
  for j in "${JOBS[@]}"; do
    f="$HERE/jobs/$j.job"
    a=(); while IFS= read -r ln; do case "$ln" in "ARG "*) a+=("${ln#ARG }");; esac; done < "$f"
    q="$(sed -n 's/^QUEUE //p' "$f" | head -1)"; lnk="$(sed -n 's/^LINK //p' "$f" | head -1)"
    run_queue "$j" "$q" "$lnk" "$(outdir_of "${a[@]}")/_remote" "${a[@]}" || exit 1
  done
elif [ -n "$QUEUE" ]; then
  run_queue "$(basename "$(outdir_of "$@")")" "$QUEUE" "$LINK" "${STDIRS[0]}" "$@" || exit 1
else
  if bash "$HERE/launch.sh" start "$@" --gpus "$GPU" >> "$LOG1" 2>&1; then
    say "STARTED gpu $GPU at $(date '+%F %T')"; exit 0
  fi
  say "ABORT: launch.sh start failed on gpu $GPU (see $LOG1)"; exit 1
fi
say "QUEUE-DONE gpu $GPU ran:${DONE_HERE:- nothing} at $(date '+%F %T')"
