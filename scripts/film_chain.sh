#!/bin/zsh
# Chained film render: wait for the running final render to exit, then render the next shots.
#
#   nohup zsh scripts/film_chain.sh <WAIT_PID> [SHOTS] > /dev/null 2>&1 < /dev/null &
#   echo $! > renders/film/render_next.pid
#
# - waits on WAIT_PID with kill -0 (no pgrep), keeping the Mac from idle sleep meanwhile (caffeinate -w)
# - if that render ended without "[render_film] DONE" in renders/film/render_stdout.log, its error is
#   copied into renders/film/render.log and its own shots are retried once ahead of SHOTS
# - starts only when no other process holds the machine-wide GPU lock (.locks/gpu.lock)
# - resumable: render_film skips frames that already exist (non-empty) in renders/film/exr/, so whole
#   shots delivered there by a rented machine are simply found done
# - writes its own lines, the exit code and any traceback into renders/film/render.log
ROOT="${0:A:h:h}"
cd "$ROOT" || exit 1
WAIT_PID=${1:?usage: film_chain.sh WAIT_PID [SHOTS]}
NEXT=${2:-S05,S08,S11}
FIRST=S10,S06,S01,S09,S04,S03,S02,S07
LOG=renders/film/render.log
OUT=renders/film/exr
PREV_OUT=renders/film/render_stdout.log
NEXT_OUT=renders/film/render_next_stdout.log
B=/Applications/Blender.app/Contents/MacOS/Blender

log() { print -r -- "$(date '+%Y-%m-%d %H:%M:%S') chain: $*" >> "$LOG"; }
log_tail() {   # copy the traceback (or the last lines) of a Blender stdout log into render.log
  local f=$1
  if grep -aq "Traceback" "$f"; then
    grep -a -A40 "Traceback" "$f" | tail -40 | sed 's/^/    | /' >> "$LOG"
  else
    tail -15 "$f" | sed 's/^/    | /' >> "$LOG"
  fi
}
gpu_free() {
  python3 - "$ROOT/.locks/gpu.lock" <<'EOF'
import fcntl, os, sys
os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)
f = open(sys.argv[1], "a")
try:
    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(1)
fcntl.flock(f, fcntl.LOCK_UN)
sys.exit(0)
EOF
}

log "armed (pid $$): waiting for render PID $WAIT_PID to exit, then --shots $NEXT"
if kill -0 "$WAIT_PID" 2>/dev/null; then
  caffeinate -i -w "$WAIT_PID" &
  while kill -0 "$WAIT_PID" 2>/dev/null; do sleep 30; done
fi

SHOTS=$NEXT
if grep -aq "\[render_film\] DONE" "$PREV_OUT" 2>/dev/null; then
  log "render PID $WAIT_PID finished normally ([render_film] DONE)"
else
  log "ERROR: render PID $WAIT_PID ended WITHOUT '[render_film] DONE'; its last output ($PREV_OUT):"
  log_tail "$PREV_OUT"
  SHOTS=$FIRST,$NEXT
  log "retrying its shots once ahead of the next ones (existing frames are skipped): --shots $SHOTS"
fi

announced=0
while ! gpu_free; do
  if [ $announced = 0 ]; then
    holder=$(lsof -t "$ROOT/.locks/gpu.lock" 2>/dev/null | head -1)
    log "GPU lock held by PID ${holder:-?} ($(ps -o command= -p ${holder:-0} 2>/dev/null | cut -c1-120)); waiting"
    announced=1
  fi
  sleep 30
done

log "starting render_film --shots $SHOTS (stdout: $NEXT_OUT)"
KEYS_GPU=1 "$B" -b --factory-startup --python-exit-code 1 --python scripts/render_film.py -- \
  --shots "$SHOTS" --out "$OUT" --log "$LOG" > "$NEXT_OUT" 2>&1 < /dev/null &
bpid=$!
echo $bpid > renders/film/render_next_blender.pid
caffeinate -i -w $bpid &
wait $bpid
rc=$?
if [ $rc = 0 ] && grep -aq "\[render_film\] DONE" "$NEXT_OUT"; then
  log "render PID $bpid finished normally (exit 0, [render_film] DONE)"
else
  log "ERROR: render PID $bpid exited with code $rc without finishing; its last output ($NEXT_OUT):"
  log_tail "$NEXT_OUT"
fi
python3 scripts/film_status.py --brief 2>&1 | sed 's/^/    status: /' >> "$LOG"
log "exit"
