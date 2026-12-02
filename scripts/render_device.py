"""Cycles render-device selection that works the same on this Mac and on a rented Linux GPU box.

    import render_device
    info = render_device.configure(scene)                    # device="auto"
    info = render_device.configure(scene, "optix", gpu_index=1)

CALL IT LAST, right before bpy.ops.render.render(): common.enable_gpu() (called by
asm_time.set_time / asm_time.render_setup / sky.render_settings) resets scene.cycles.device to CPU
whenever KEYS_GPU != "1". configure() is idempotent and cheap, so calling it once per shot after
set_time() is fine.

Choice for device="auto":
  macOS            METAL (only if KEYS_GPU=1 when headless, the local shared-GPU rule; else CPU)
  Linux / Windows  OPTIX if an NVIDIA RTX-capable device is listed, else CUDA, else HIP, else ONEAPI,
                   else CPU (with a loud warning: a CPU fallback is ~50x slower)
  An explicit device ("optix", "cuda", "hip", "oneapi", "metal") is STRICT: if it is not available
  configure() raises RuntimeError instead of silently rendering on the CPU.
Enables exactly the devices of the chosen type (all of them, or only `gpu_index` = index in that
type's device list), disables every other entry including the CPU, sets scene.cycles.device.
For one process per GPU, prefer CUDA_VISIBLE_DEVICES=<i> (each process then sees one GPU and
gpu_index stays None); gpu_index is the in-Blender alternative.

Denoiser: OpenImageDenoise everywhere, on the GPU when the chosen device supports OIDN-GPU
(NVIDIA Turing or newer, recent AMD/Intel, Apple Silicon), else OIDN on the CPU, same result.
Reason: the look was approved with OIDN (asm_time.render_setup, render_shot.py); the OptiX
denoiser is a different network (smoother, different detail in foliage/water glitter), so frames
from Linux would not match the Mac stills or the parity test. KEYS_DENOISER=optix opts in anyway
(only when the backend is OPTIX). Denoise on/off, prefilter and quality stay as the scene has them.

Environment overrides (win over the arguments):
  KEYS_DEVICE     auto | gpu | cpu | metal | optix | cuda | hip | oneapi   (gpu = auto, strict)
  KEYS_GPU_INDEX  integer index into the chosen backend's device list
  KEYS_DENOISER   oidn (default) | optix | keep  (keep = do not touch the denoiser)

No dependency on scripts/common.py (no slot semaphore, no gpu.lock) and nothing macOS-specific.

CLI (probe / smoke test, does not open the project scene):
  blender -b --factory-startup --python scripts/render_device.py -- --probe [--device auto|optix|...]
  blender -b --factory-startup --python scripts/render_device.py -- --device optix --render-test
    --probe        list every backend's devices and print what configure() would choose (dry run)
    --render-test  configure() for real on the factory cube scene and render 160x90 at 16 spp
    --json         print the result dict as JSON as the last line
"""
import os
import sys
import time

import bpy

GPU_TYPES = ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL")
AUTO_ORDER_OTHER = ("OPTIX", "CUDA", "HIP", "ONEAPI")
VALID = ("auto", "gpu", "cpu", "metal", "optix", "cuda", "hip", "oneapi")   # gpu = auto, but a GPU is required
TAG = "[render_device]"


def _prefs():
    return bpy.context.preferences.addons["cycles"].preferences


def list_devices(types=GPU_TYPES):
    """{backend: [dict(name, id, oidn_gpu, optix_denoiser, meets_driver)]} - inspection only.
    Device tuple layout (Cycles 5.3): name, type, id, peer_mem, hw_rt, oidn_gpu, optix_denoiser,
    is_optimized, meets_driver_requirement, ..."""
    cp = _prefs()
    out = {}
    for t in types:
        try:
            raw = cp.get_device_list(t)
        except Exception:
            raw = ()
        rows = []
        for d in raw:
            if d[1] != t:
                continue
            rows.append(dict(name=d[0], id=d[2],
                             oidn_gpu=bool(d[5]) if len(d) > 5 else None,
                             optix_denoiser=bool(d[6]) if len(d) > 6 else None,
                             meets_driver=bool(d[8]) if len(d) > 8 else True))
        out[t] = rows
    return out


def _usable(rows):
    return [r for r in rows if r.get("meets_driver", True)]


def configure(scene=None, device="auto", gpu_index=None, verbose=True, dry_run=False):
    """Select the Cycles device for `scene`; returns a dict describing the choice.
    dry_run=True only inspects (no preference or scene change)."""
    scene = scene or bpy.context.scene
    requested = (device or "auto").lower()
    source = "argument"
    env_dev = os.environ.get("KEYS_DEVICE", "").strip().lower()
    if env_dev:
        requested, source = env_dev, "env KEYS_DEVICE"
    if requested not in VALID:
        raise ValueError("%s unknown device %r (valid: %s)" % (TAG, requested, ", ".join(VALID)))
    env_idx = os.environ.get("KEYS_GPU_INDEX", "").strip()
    if env_idx:
        gpu_index = int(env_idx)
    den_req = os.environ.get("KEYS_DENOISER", "oidn").strip().lower() or "oidn"

    plat = sys.platform
    avail = list_devices()
    notes = []
    for t, rows in avail.items():
        bad = [r["name"] for r in rows if not r.get("meets_driver", True)]
        if bad:
            notes.append("%s device(s) skipped, driver too old: %s" % (t, ", ".join(bad)))

    backend, reason = "CPU", ""
    if requested == "cpu":
        reason = "requested"
    elif requested in ("auto", "gpu"):
        if plat == "darwin":
            if not _usable(avail.get("METAL", [])):
                reason = "auto: no Metal device"
            elif requested == "auto" and bpy.app.background and os.environ.get("KEYS_GPU") != "1":
                reason = "auto: macOS headless without KEYS_GPU=1 (local shared-GPU rule) -> CPU"
                notes.append("would use METAL with KEYS_GPU=1")
            else:
                backend, reason = "METAL", "auto: macOS"
        else:
            for t in AUTO_ORDER_OTHER:
                if _usable(avail.get(t, [])):
                    backend = t
                    reason = "auto: first available of %s" % "/".join(AUTO_ORDER_OTHER)
                    break
            else:
                reason = "auto: NO GPU BACKEND AVAILABLE -> CPU (very slow)"
        if requested == "gpu" and backend == "CPU":
            raise RuntimeError("%s a GPU was requested (%s) but none is available: %s" % (TAG, source, reason))
    else:
        backend = requested.upper()
        if not _usable(avail.get(backend, [])):
            listed = {t: len(r) for t, r in avail.items() if r}
            raise RuntimeError("%s %s requested (%s) but not available here; devices found: %s"
                               % (TAG, backend, source, listed or "none (CPU only)"))
        reason = "requested"

    chosen = []
    if backend != "CPU":
        rows = _usable(avail[backend])
        if gpu_index is not None:
            if not 0 <= int(gpu_index) < len(rows):
                raise RuntimeError("%s gpu_index %s out of range: %d %s device(s): %s"
                                   % (TAG, gpu_index, len(rows), backend, [r["name"] for r in rows]))
            rows = [rows[int(gpu_index)]]
        chosen = rows

    # denoiser
    is_gpu = backend != "CPU"
    if den_req == "keep":
        denoiser, den_gpu = None, None
    elif den_req == "optix" and backend == "OPTIX" and all(r.get("optix_denoiser") for r in chosen):
        denoiser, den_gpu = "OPTIX", True
    else:
        if den_req == "optix":
            notes.append("KEYS_DENOISER=optix ignored (backend %s): using OIDN" % backend)
        denoiser = "OPENIMAGEDENOISE"
        den_gpu = bool(is_gpu and chosen and all(r.get("oidn_gpu") for r in chosen))
        if is_gpu and not den_gpu:
            notes.append("device has no OIDN-GPU support: OIDN runs on the CPU (same result, slower)")

    if not dry_run:
        try:
            scene.render.engine = "CYCLES"
        except TypeError as e:
            raise RuntimeError("%s cannot select Cycles: %s" % (TAG, e))
        cp = _prefs()
        if is_gpu:
            cp.compute_device_type = backend
            cp.get_devices_for_type(backend)        # refresh entries for this backend
            ids = {r["id"] for r in chosen}
            for d in cp.devices:
                d.use = d.type == backend and d.id in ids
            if not any(d.use for d in cp.devices):
                raise RuntimeError("%s no %s device could be enabled" % (TAG, backend))
            scene.cycles.device = "GPU"
        else:
            for d in cp.devices:
                d.use = d.type == "CPU"
            try:
                cp.compute_device_type = "NONE"
            except TypeError:
                pass
            scene.cycles.device = "CPU"
        if denoiser:
            try:
                scene.cycles.denoiser = denoiser
            except TypeError as e:
                notes.append("denoiser %s rejected (%s), kept %s" % (denoiser, e, scene.cycles.denoiser))
                denoiser = scene.cycles.denoiser
            try:
                scene.cycles.denoising_use_gpu = bool(den_gpu)
            except Exception:
                pass

    info = dict(requested=requested, source=source, platform=plat, backend=backend,
                device="GPU" if is_gpu else "CPU", devices=[r["name"] for r in chosen],
                gpu_index=gpu_index, cpu_rendering=not is_gpu, denoiser=denoiser,
                denoise_on_gpu=den_gpu, use_denoising=bool(scene.cycles.use_denoising),
                reason=reason, notes=notes, dry_run=bool(dry_run),
                cuda_visible_devices=os.environ.get("CUDA_VISIBLE_DEVICES"),
                blender=bpy.app.version_string, build_hash=_build_hash())
    if verbose:
        dev = ("%s x%d (%s)" % (backend, len(chosen), ", ".join(info["devices"]))) if is_gpu else "CPU"
        den = "keep" if denoiser is None else "%s on %s" % ("OIDN" if denoiser == "OPENIMAGEDENOISE" else denoiser,
                                                           "GPU" if den_gpu else "CPU")
        print("%s %s%s | CPU %s | denoiser %s | %s=%s, %s%s%s" % (
            TAG, "DRY RUN " if dry_run else "", dev, "off" if is_gpu else "renders", den, source, requested,
            reason, ("" if gpu_index is None else " | gpu_index %s" % gpu_index),
            ("" if not notes else " | " + "; ".join(notes))), flush=True)
    return info


def _build_hash():
    h = bpy.app.build_hash
    return h.decode() if isinstance(h, bytes) else str(h)


# ------------------------------------------------------------------ CLI
def _cli():
    import json
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

    def get(n, d=None):
        return a[a.index(n) + 1] if n in a and a.index(n) + 1 < len(a) else d
    device = get("--device", "auto")
    gi = get("--gpu-index", None)
    gi = int(gi) if gi is not None else None
    print("%s Blender %s, build hash %s, platform %s, background %s" % (
        TAG, bpy.app.version_string, _build_hash(), sys.platform, bpy.app.background))
    if "--probe" in a or "--render-test" not in a:
        for t, rows in list_devices().items():
            print("%s   %-7s %s" % (TAG, t, "; ".join(
                "%s [oidn_gpu=%s optix_denoiser=%s driver_ok=%s]" % (r["name"], r["oidn_gpu"], r["optix_denoiser"],
                                                                     r["meets_driver"]) for r in rows) or "-"))
        info = configure(bpy.context.scene, device, gi, dry_run=True)
    if "--render-test" in a:
        import tempfile
        scene = bpy.context.scene
        if scene.camera is None:
            raise RuntimeError("factory scene has no camera (run with --factory-startup)")
        info = configure(scene, device, gi)
        r = scene.render
        r.resolution_x, r.resolution_y, r.resolution_percentage = 160, 90, 100
        scene.cycles.samples = 16
        scene.cycles.use_denoising = True
        r.image_settings.file_format = "PNG"
        out = os.path.join(tempfile.gettempdir(), "render_device_test_%d.png" % os.getpid())
        r.filepath = out
        t = time.time()
        bpy.ops.render.render(write_still=True)
        dt = time.time() - t
        ok = os.path.isfile(out) and os.path.getsize(out) > 0
        info.update(render_test_seconds=round(dt, 2), render_test_ok=ok)
        print("%s render test %s: 160x90 16 spp on %s in %.2f s -> %s" % (
            TAG, "OK" if ok else "FAILED", info["backend"], dt, out), flush=True)
        if ok:
            os.remove(out)
        if not ok:
            raise RuntimeError("render test wrote no image")
    if "--json" in a:
        print(json.dumps(info))


if __name__ == "__main__":
    import traceback
    try:
        _cli()
        sys.stdout.flush()
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
