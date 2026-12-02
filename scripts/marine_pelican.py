"""AST_Pelican_Perched: brown pelican at rest on a pile top, wings folded, head sunk on the
shoulders, long bill angled down across the breast. Built for reading at 15 m+: silhouette and
colour blocking, no feathers. Origin at the feet (pile-top contact), bill toward +X."""
import math
from mathutils import Vector

import common
import marine_geo as G
import marine_mats as MM
from marine_geo import MB, T, R, S

SCALE = 1.12


def ell_stations(x0, x1, zc0, zc1, hw, hh, n=14, p=0.55, tail=0.0, e=2.0, yc=0.0):
    st = []
    for k in range(n + 1):
        t = k / n
        f = max(math.sin(math.pi * t), 0.0) ** p
        if tail:
            f *= (1 - tail * (1 - t) ** 3)
        st.append((x0 + (x1 - x0) * t, yc, zc0 + (zc1 - zc0) * t * t, max(hw * f, 0.004), max(hh * f, 0.004), e))
    return st


def build(seed):
    coll = common.new_collection('AST_Pelican_Perched')
    body, neck, head, bill = MM.pelican('Body'), MM.pelican('Neck'), MM.pelican('Head'), MM.pelican('Bill')
    pouch, dark, feet, eye = MM.pelican('Pouch'), MM.pelican('Dark'), MM.pelican('Feet'), MM.pelican('Eye')
    mb = MB()
    # body: dark-bellied, deep, sitting low over the feet, chest slightly raised
    mb.add(G.loft_x(ell_stations(-0.34, 0.29, 0.20, 0.27, 0.15, 0.13, 18, 0.5, e=2.3), 28), dark)
    # folded wings: silvery grey-brown coverts high on the sides, dark primaries crossing past the tail
    for s in (-1, 1):
        w = ell_stations(-0.40, 0.22, 0.27, 0.31, 0.06, 0.12, 14, 0.45, e=2.2, yc=s * 0.095)
        w = [(x, yc - s * 0.05 * ((0.22 - x) / 0.62) ** 2, zc, hw, hh, e) for (x, yc, zc, hw, hh, e) in w]
        mb.add(G.loft_x(w, 18), body)
        pr = [(-0.10, s * 0.10, 0.26, 0.03, 0.06, 2.2), (-0.26, s * 0.06, 0.255, 0.028, 0.05, 2.2),
              (-0.40, s * 0.02, 0.24, 0.016, 0.03, 2.2), (-0.50, s * 0.005, 0.225, 0.006, 0.012, 2.2)]
        mb.add(G.loft_x(pr, 12), dark)
    mb.add(G.loft_x([(-0.26, 0, 0.17, 0.05, 0.025), (-0.36, 0, 0.16, 0.065, 0.016), (-0.43, 0, 0.155, 0.05, 0.008)], 12), dark)
    # neck: retracted, thick; chestnut hind-neck with a white fore-neck stripe
    npath = G.catmull([(0.16, 0, 0.27), (0.25, 0, 0.33), (0.25, 0, 0.40), (0.19, 0, 0.44)], 6)
    mb.add(G.tube(npath, 1.0, 16, rl=[0.085 - 0.03 * i / (len(npath) - 1) for i in range(len(npath))]), neck)
    sp = [tuple(Vector(p) + Vector((0.035, 0, 0.0))) for p in npath[2:-2]]
    mb.add(G.tube(sp, 1.0, 12, rl=[0.05] * len(sp)), head)
    # head: straw-white crown, pitched down onto the shoulders
    Mh = T(0.18, 0, 0.465) @ R('Y', 28)
    mb.add(G.loft_x(ell_stations(-0.075, 0.07, 0.0, -0.005, 0.048, 0.052, 10, 0.5), 18), head, M=Mh)
    for s in (-1, 1):
        mb.add(G.loft_x(ell_stations(-0.008, 0.008, 0, 0, 0.007, 0.007, 4, 0.5), 8), eye,
               M=Mh @ T(0.02, s * 0.044, 0.012))
    # bill: long, angled ~45 deg down across the breast; hooked tip; dark pouch beneath
    Mb = T(0.235, 0, 0.455) @ R('Y', 47)
    mb.add(G.loft_x([(0.0, 0, 0.0, 0.026, 0.017), (0.06, 0, 0.003, 0.022, 0.013), (0.18, 0, 0.003, 0.018, 0.011),
                     (0.30, 0, 0.0, 0.016, 0.011), (0.335, 0, -0.008, 0.009, 0.013), (0.345, 0, -0.018, 0.003, 0.006)], 14),
           bill, M=Mb)
    mb.add(G.loft_x([(0.01, 0, -0.03, 0.024, 0.032), (0.10, 0, -0.038, 0.023, 0.036), (0.21, 0, -0.026, 0.018, 0.022),
                     (0.30, 0, -0.012, 0.012, 0.008)], 14), pouch, M=Mb)
    # short legs + webbed feet gripping the pile top
    for s in (-1, 1):
        mb.add(G.cyl((0.03, s * 0.06, 0.012), (0.01, s * 0.065, 0.09), 0.016, 8), feet)
        web = G.loft_x([(-0.03, s * 0.06, 0.007, 0.022, 0.006), (0.04, s * 0.066, 0.007, 0.05, 0.005),
                        (0.11, s * 0.075, 0.005, 0.065, 0.004), (0.135, s * 0.075, 0.004, 0.03, 0.003)], 10)
        mb.add(web, feet)
    o = mb.build('Pelican', coll, smooth_angle=70)
    o.data.transform(S(SCALE))
    o.data.update()
    return [o]
