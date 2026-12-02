"""EXR helpers for the film toolchain (OpenImageIO + numpy only, no bpy: runs in Blender or in
Blender's bundled python).

compact_exr(path): Blender always writes data passes (Normal, Depth, Denoising Normal/Depth/
Roughness) as 32-bit float ZIP even with "Half" + DWAA selected; at 2560x1440 they are ~90 of
~135 MB. This rewrites those parts as half float ZIP (lossless codec, half precision; depths are
clamped to 65000 m) and leaves the colour passes exactly as Blender wrote them (half DWAA).
Header metadata (incl. the film Note) and part / channel names are kept, so Blender's Image node
and film_post read the result like the original.
"""
import os

import numpy as np

HALF_MAX_DEPTH = 65000.0


def _oiio():
    import OpenImageIO as oiio
    return oiio


def parts(path):
    oiio = _oiio()
    inp = oiio.ImageInput.open(str(path))
    if inp is None:
        raise RuntimeError(f"cannot open {path}: {oiio.geterror()}")
    specs = []
    i = 0
    while inp.seek_subimage(i, 0):
        specs.append(oiio.ImageSpec(inp.spec()))
        i += 1
    inp.close()
    return specs


def _is_float(spec):
    oiio = _oiio()
    fmts = list(spec.channelformats) if spec.channelformats else [spec.format]
    return any(f == oiio.FLOAT for f in fmts)


def compact_exr(path, out=None, data_codec="zip"):
    """Rewrite float data parts of a multilayer EXR as half. In place unless out is given.
    Returns (bytes_before, bytes_after)."""
    oiio = _oiio()
    path = str(path)
    out = str(out or path)
    specs = parts(path)
    if not any(_is_float(s) for s in specs):
        sz = os.path.getsize(path)
        return sz, sz
    tmp = out + ".compact_tmp.exr"
    new = []
    for s in specs:
        ns = oiio.ImageSpec(s)
        if _is_float(s):
            ns.set_format(oiio.HALF)
            ns.channelformats = ()
            ns.attribute("compression", data_codec)
        new.append(ns)
    o = oiio.ImageOutput.create(tmp)
    if o is None or not o.open(tmp, new):
        raise RuntimeError(f"cannot write {tmp}: {oiio.geterror()}")
    for k, s in enumerate(specs):
        if k:
            o.open(tmp, new[k], "AppendSubimage")
        if _is_float(s):
            px = oiio.ImageBuf(path, k, 0).get_pixels(oiio.FLOAT)
            if "Depth" in (s.getattribute("name") or ""):
                px = np.minimum(px, HALF_MAX_DEPTH)
            o.write_image(px.astype(np.float16))
        else:
            px = oiio.ImageBuf(path, k, 0).get_pixels(oiio.HALF)
            o.write_image(px)
    o.close()
    before = os.path.getsize(path)
    os.replace(tmp, out)
    return before, os.path.getsize(out)


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        b, a = compact_exr(p)
        print(f"{p}: {b / 1e6:.1f} MB -> {a / 1e6:.1f} MB")
