"""Crack-free adaptive (restricted quadtree) grid meshes, numpy only.

build_quadtree(origin, h0, root_level, nroots, spacing_box) -> (verts_xy[N,2], tris[M,3], leaf_info)

Every leaf is a square cell of size h0 * 2**k. A leaf whose edge midpoint is a corner of a
finer neighbour is fan-triangulated around its centre, so the mesh has no T-junctions as long
as neighbouring leaves differ by at most one level (guaranteed when the spacing function grows
slowly; `check_watertight` verifies it).
"""
import numpy as np


def build_quadtree(x0, y0, h0, root_level, nx, ny, spacing_box, keep_box=None):
    """x0, y0: lower-left corner of the root grid (metres); h0: finest spacing;
    root_level: roots are h0 * 2**root_level wide; nx, ny: number of roots.
    spacing_box(bx0, by0, bx1, by1) -> wanted spacing (metres) for each box (vectorised).
    keep_box(bx0, by0, bx1, by1) -> bool, optional: drop leaves where False (holes)."""
    R = 1 << root_level
    ix, iy = np.meshgrid(np.arange(nx, dtype=np.int64) * R, np.arange(ny, dtype=np.int64) * R)
    ix, iy = ix.ravel(), iy.ravel()
    leaves = []
    for k in range(root_level, -1, -1):
        s = 1 << k
        if ix.size == 0:
            break
        bx0, by0 = x0 + ix * h0, y0 + iy * h0
        size = s * h0
        want = spacing_box(bx0, by0, bx0 + size, by0 + size)
        split = (size > want * 1.0001) & (k > 0)
        lx, ly = ix[~split], iy[~split]
        if lx.size:
            leaves.append((lx, ly, np.full(lx.shape, s, np.int64)))
        sx, sy = ix[split], iy[split]
        hs = s >> 1
        ix = np.concatenate([sx, sx + hs, sx, sx + hs])
        iy = np.concatenate([sy, sy, sy + hs, sy + hs])
    LX = np.concatenate([l[0] for l in leaves])
    LY = np.concatenate([l[1] for l in leaves])
    LS = np.concatenate([l[2] for l in leaves])
    if keep_box is not None:
        keep = keep_box(x0 + LX * h0, y0 + LY * h0, x0 + (LX + LS) * h0, y0 + (LY + LS) * h0)
        LX, LY, LS = LX[keep], LY[keep], LS[keep]
    return triangulate(LX, LY, LS, x0, y0, h0)


def triangulate(LX, LY, LS, x0, y0, h0):
    SH = np.int64(1 << 32)

    def key(a, b):
        return (a + (1 << 30)) * SH + (b + (1 << 30))

    # corners (all leaves) + centres (only leaves with at least one midpoint)
    cx = np.stack([LX, LX + LS, LX + LS, LX], 1)
    cy = np.stack([LY, LY, LY + LS, LY + LS], 1)
    ck = key(cx, cy)
    corner_keys = np.unique(ck.ravel())
    hs = LS // 2
    mx = np.stack([LX + hs, LX + LS, LX + hs, LX], 1)     # bottom, right, top, left
    my = np.stack([LY, LY + hs, LY + LS, LY + hs], 1)
    mk = key(mx, my)
    pos = np.searchsorted(corner_keys, mk)
    pos = np.clip(pos, 0, corner_keys.size - 1)
    has_mid = (corner_keys[pos] == mk) & (LS[:, None] > 1)
    fan = has_mid.any(1)
    cen_x, cen_y = LX[fan] + hs[fan], LY[fan] + hs[fan]
    cen_k = key(cen_x, cen_y)
    all_keys = np.concatenate([corner_keys, cen_k])
    uk, inv = np.unique(all_keys, return_inverse=True)
    # vertex coordinates from keys
    vix = uk // SH - (1 << 30)
    viy = uk % SH - (1 << 30)
    verts = np.stack([x0 + vix * h0, y0 + viy * h0], 1)

    def vid(k):
        p = np.searchsorted(uk, k)
        return p

    C = vid(ck)                    # [L,4]
    M = vid(mk)                    # [L,4] (valid where has_mid)
    tris = []
    # plain cells: two triangles, alternating diagonal
    pl = ~fan
    par = ((LX[pl] // LS[pl]) + (LY[pl] // LS[pl])) % 2 == 0
    c = C[pl]
    a = c[par]
    tris.append(np.stack([a[:, 0], a[:, 1], a[:, 2]], 1))
    tris.append(np.stack([a[:, 0], a[:, 2], a[:, 3]], 1))
    b = c[~par]
    tris.append(np.stack([b[:, 0], b[:, 1], b[:, 3]], 1))
    tris.append(np.stack([b[:, 1], b[:, 2], b[:, 3]], 1))
    # fan cells
    cf = C[fan]
    mf = M[fan]
    hm = has_mid[fan]
    ce = vid(cen_k)
    for side in range(4):
        a_ = cf[:, side]
        b_ = cf[:, (side + 1) % 4]
        m_ = mf[:, side]
        h = hm[:, side]
        tris.append(np.stack([ce[~h], a_[~h], b_[~h]], 1))
        tris.append(np.stack([ce[h], a_[h], m_[h]], 1))
        tris.append(np.stack([ce[h], m_[h], b_[h]], 1))
    tris = np.concatenate(tris).astype(np.int64)
    return verts, tris, (LX, LY, LS)


def boundary_edges(tris):
    e = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
    e.sort(1)
    u, cnt = np.unique(e, axis=0, return_counts=True)
    return u[cnt == 1]


def box_dist(bx0, by0, bx1, by1, rect):
    """Distance from boxes to an axis-aligned rect (rx0, rx1, ry0, ry1); 0 if overlapping."""
    rx0, rx1, ry0, ry1 = rect
    dx = np.maximum(np.maximum(rx0 - bx1, bx0 - rx1), 0.0)
    dy = np.maximum(np.maximum(ry0 - by1, by0 - ry1), 0.0)
    return np.hypot(dx, dy)
