#!/usr/bin/env bash
# One-time, idempotent setup of a rented Linux GPU machine for the Little Heron Key film render.
# Target: Ubuntu 22.04 / 24.04 with the NVIDIA driver already installed. Run ON THE HOST:
#
#   bash ~/keys/scripts/remote/setup_remote.sh              # checks only; prints what it WOULD fetch
#   bash ~/keys/scripts/remote/setup_remote.sh --download   # also apt-installs libs + downloads Blender
#
# Steps (each skipped when already done):
#   1. OS check                       (warns on anything but Ubuntu 22.04/24.04)
#   2. nvidia-smi                     GPU names, VRAM, driver; warns under 16 GB VRAM
#   3. runtime libraries              the X11/GL client libs Blender links even headless (+ tools)
#   4. *** DOWNLOAD ***               Blender 5.3.0 Linux x64 tarball -> ~/blender   (only with --download)
#   5. blender --version              build hash compared with the Mac build 02f0899d78e3 (warn only)
#   6. OptiX probe                    scripts/render_device.py --probe + a 160x90 OptiX render test
# Without --download NOTHING is fetched from the network (apt or Blender): the script prints the
# apt command and the URL and stops before step 5 if Blender is not installed yet.
#
# The URL follows download.blender.org's standard release layout
#   https://download.blender.org/release/Blender<major.minor>/blender-<version>-linux-x64.tar.xz
# (the layout used by every release since 3.0). It is UNVERIFIED until this script runs on the host:
# if it 404s, take the exact link from https://www.blender.org/download/releases/ and pass it with
# BLENDER_URL=... . The checksum file blender-<version>.sha256 in the same folder is checked when it
# exists (warning if it cannot be fetched).
set -uo pipefail

BLENDER_VERSION="${BLENDER_VERSION:-5.3.0}"
SERIES="${BLENDER_VERSION%.*}"
EXPECTED_HASH="${EXPECTED_HASH:-02f0899d78e3}"
NAME="blender-${BLENDER_VERSION}-linux-x64"
BLENDER_URL="${BLENDER_URL:-https://download.blender.org/release/Blender${SERIES}/${NAME}.tar.xz}"
SHA_URL="${SHA_URL:-https://download.blender.org/release/Blender${SERIES}/blender-${BLENDER_VERSION}.sha256}"
DEST="${DEST:-$HOME/blender}"
BIN="$DEST/$NAME/blender"
MIN_VRAM_MIB=15900          # a "16 GB" card reports ~16376 MiB; 15 GB cards (T4: 15360) get the warning
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"

DOWNLOAD=0
for a in "$@"; do
  case "$a" in
    --download) DOWNLOAD=1;;
    -h|--help) sed -n '2,24p' "$0"; exit 0;;
    *) echo "unknown argument $a" >&2; exit 1;;
  esac
done

ok()   { echo "  [ok]   $*"; }
warn() { echo "  [WARN] $*"; WARNINGS=$((WARNINGS + 1)); }
fail() { echo "  [FAIL] $*"; exit 1; }
WARNINGS=0
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"

echo "== 1. system"
if [ -r /etc/os-release ]; then
  # read in a subshell: os-release defines NAME/VERSION, which would clobber ours
  OS_ID=$( . /etc/os-release; echo "${ID:-}:${VERSION_ID:-}")
  OS_PRETTY=$( . /etc/os-release; echo "${PRETTY_NAME:-unknown}")
  case "$OS_ID" in
    ubuntu:22.04|ubuntu:24.04) ok "$OS_PRETTY";;
    *) warn "untested OS: $OS_PRETTY (written for Ubuntu 22.04/24.04)";;
  esac
else
  warn "no /etc/os-release"
fi
[ "$(uname -m)" = "x86_64" ] || fail "CPU architecture $(uname -m): the Blender Linux build is x86_64 only"
echo "  CPU: $(nproc) threads   RAM: $(awk '/MemTotal/ {printf "%.1f GB", $2/1048576}' /proc/meminfo)   disk free in \$HOME: $(df -h "$HOME" | awk 'NR==2 {print $4}')"
ram_gb=$(awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo)
[ "${ram_gb:-0}" -ge 30 ] || warn "system RAM ${ram_gb} GB: plan on ~12-16 GB per Blender process (one per GPU)"
free_gb=$(df -Pk "$HOME" | awk 'NR==2 {printf "%d", $4/1048576}')
[ "${free_gb:-0}" -ge 20 ] || warn "only ${free_gb} GB free: the final EXRs are ~6-7.5 MB/frame, ~9.5 GB for the film"

echo "== 2. NVIDIA GPU"
if ! command -v nvidia-smi >/dev/null; then
  fail "nvidia-smi not found: this image has no NVIDIA driver (choose an image with the driver preinstalled)"
fi
nvidia-smi --query-gpu=index,name,memory.total,driver_version --format=csv,noheader || fail "nvidia-smi failed"
NGPU=0
while IFS=',' read -r idx gname mem drv; do
  NGPU=$((NGPU + 1))
  mib=$(echo "$mem" | tr -dc '0-9')
  if [ "${mib:-0}" -lt "$MIN_VRAM_MIB" ]; then
    warn "GPU$idx$gname has ${mem# } VRAM (< 16 GB): the final 1920x1080 film frame peaked at 10.0 GB render memory on the Mac; little headroom, risk of out-of-memory"
  else
    ok "GPU$idx$gname ${mem# }, driver${drv}"
  fi
done < <(nvidia-smi --query-gpu=index,name,memory.total,driver_version --format=csv,noheader)
echo "  $NGPU GPU(s). OptiX needs a recent driver; if step 6 reports a driver/OptiX error, use an image with a newer driver."

echo "== 3. runtime libraries"
# Blender links these X11 / GL client libraries even with -b (no display is needed or opened).
PKGS="libx11-6 libxi6 libxxf86vm1 libxfixes3 libxrender1 libxkbcommon0 libsm6 libice6 libgl1 libegl1 libglu1-mesa xz-utils curl ca-certificates rsync python3"
MISSING=""
for p in $PKGS; do dpkg -s "$p" >/dev/null 2>&1 || MISSING="$MISSING $p"; done
if [ -z "$MISSING" ]; then
  ok "all present: $PKGS"
elif [ "$DOWNLOAD" = 1 ]; then
  echo "  installing:$MISSING"
  $SUDO apt-get update -qq && $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends $MISSING \
    || fail "apt-get install failed"
  ok "installed:$MISSING"
else
  warn "missing:$MISSING"
  echo "         would run: $SUDO apt-get update && $SUDO apt-get install -y --no-install-recommends$MISSING"
fi

echo "== 4. Blender $BLENDER_VERSION  (*** DOWNLOAD STEP ***)"
if [ -x "$BIN" ]; then
  ok "already installed: $BIN"
elif [ "$DOWNLOAD" != 1 ]; then
  echo "  not installed. With --download this step would fetch (a few hundred MB; URL unverified until run):"
  echo "     $BLENDER_URL"
  echo "     $SHA_URL   (checksum, required)"
  echo "  and unpack it to $DEST/$NAME/. Nothing was downloaded. Re-run with --download to proceed."
  echo "== stopped before the Blender checks ($WARNINGS warning(s))"
  exit 0
else
  mkdir -p "$DEST" || fail "cannot create $DEST"
  TARBALL="$DEST/$NAME.tar.xz"
  if [ ! -s "$TARBALL" ]; then
    echo "  downloading $BLENDER_URL"
    curl -fL --retry 3 --retry-delay 5 -o "$TARBALL.part" "$BLENDER_URL" || fail "download failed (URL wrong? set BLENDER_URL)"
    mv "$TARBALL.part" "$TARBALL"
  fi
  if curl -fsSL --retry 2 -o "$DEST/blender-$BLENDER_VERSION.sha256" "$SHA_URL"; then
    want=$(grep "$NAME.tar.xz" "$DEST/blender-$BLENDER_VERSION.sha256" | awk '{print $1}')
    have=$(sha256sum "$TARBALL" | awk '{print $1}')
    if [ -n "$want" ] && [ "$want" = "$have" ]; then ok "sha256 matches the published checksum"
    elif [ -n "$want" ]; then rm -f "$TARBALL"; fail "sha256 MISMATCH (tarball deleted; re-run)"
    else rm -f "$TARBALL"; fail "checksum file has no entry for $NAME.tar.xz (tarball deleted, not unpacked)"; fi
  else
    rm -f "$TARBALL"; fail "could not fetch the checksum file $SHA_URL (tarball deleted, not unpacked)"
  fi
  tar -xf "$TARBALL" -C "$DEST" || fail "unpack failed"
  [ -x "$BIN" ] || fail "unpacked, but $BIN is missing (archive layout changed?)"
  ok "installed $BIN"
fi

echo "== 5. Blender version"
if ldd "$BIN" 2>/dev/null | grep -q "not found"; then
  warn "missing shared libraries:"; ldd "$BIN" | grep "not found" | sed 's/^/         /'
fi
VER_OUT="$("$BIN" --version 2>&1)" || fail "blender --version failed: $VER_OUT"
echo "$VER_OUT" | grep -E "^Blender|build hash|build branch" | sed 's/^/  /'
HASH=$(echo "$VER_OUT" | awk '/build hash/ {print $3}')
case "$HASH" in
  "$EXPECTED_HASH"*) ok "build hash $HASH matches the Mac build";;
  *) warn "build hash '$HASH' differs from the Mac build $EXPECTED_HASH (renders may differ slightly; run the parity test)";;
esac
mkdir -p "$DEST"
echo "export BLENDER=\"$BIN\"" > "$DEST/env.sh"
ok "wrote $DEST/env.sh (source it, or launch.sh finds Blender there anyway)"

echo "== 6. OptiX device probe"
PROBE="$ROOT/scripts/render_device.py"
if [ -f "$PROBE" ]; then
  KEYS_SLOT_HELD=1 "$BIN" -b --factory-startup --python "$PROBE" -- --probe --device optix 2>&1 | grep -E "render_device|Error|rror" | sed 's/^/  /'
  if KEYS_SLOT_HELD=1 "$BIN" -b --factory-startup --python "$PROBE" -- --device optix --render-test 2>&1 \
      | tee "$DEST/optix_probe.log" | grep -E "render_device|rror" | sed 's/^/  /' && grep -q "render test OK" "$DEST/optix_probe.log"; then
    ok "OptiX render test passed (first run also compiled/cached the kernels)"
  else
    warn "OptiX render test FAILED: see $DEST/optix_probe.log (try --device cuda: KEYS_DEVICE=cuda)"
  fi
else
  # bundle not pushed yet: minimal inline probe
  "$BIN" -b --factory-startup --python-expr "
import bpy
cp = bpy.context.preferences.addons['cycles'].preferences
for t in ('OPTIX', 'CUDA'):
    print('[probe]', t, [d[0] for d in cp.get_device_list(t) if d[1] == t])
" 2>&1 | grep "\[probe\]" | sed 's/^/  /'
  warn "scripts/render_device.py not found (push the bundle, then re-run for the full OptiX render test)"
fi

echo "== done: $WARNINGS warning(s). Next (from the Mac): bash scripts/remote/sync.sh launch USER@HOST PORT -- start --shots <whole shots, see local_shots.py>"
