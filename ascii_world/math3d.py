"""Raske 3D-matematikk- og raytracing-primitiver uten eksterne avhengigheter."""

import math

# 70 unike 7-bits ASCII-tegn fra morkest/spinklest til lysest/tettest (for mork nattbakgrunn)
RAMP = " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
RAMP_MAX = len(RAMP) - 1


def clamp01(v):
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return v


def smoothstep(e0, e1, x):
    t = clamp01((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def norm3(x, y, z):
    inv = 1.0 / math.sqrt(x * x + y * y + z * z)
    return x * inv, y * inv, z * inv


def hash2(a, b):
    x = math.sin(a * 127.1 + b * 311.7) * 43758.5453123
    return x - math.floor(x)


def dist_to_segment_2d(px, py, ax, ay, bx, by):
    abx, aby = bx - ax, by - ay
    apx, apy = px - ax, py - ay
    denom = abx * abx + aby * aby
    t = clamp01((apx * abx + apy * aby) / denom) if denom > 1e-12 else 0.0
    return math.hypot(px - (ax + abx * t), py - (ay + aby * t))


def ray_aabb_range(ox, oy, oz, idx, idy, idz, x0, y0, z0, x1, y1, z1):
    t1 = (x0 - ox) * idx
    t2 = (x1 - ox) * idx
    tmin = t1 if t1 < t2 else t2
    tmax = t2 if t1 < t2 else t1

    t1 = (y0 - oy) * idy
    t2 = (y1 - oy) * idy
    if t1 > t2:
        t1, t2 = t2, t1
    if t1 > tmin:
        tmin = t1
    if t2 < tmax:
        tmax = t2
    if tmax < tmin or tmax < 0.0:
        return -1.0, -1.0

    t1 = (z0 - oz) * idz
    t2 = (z1 - oz) * idz
    if t1 > t2:
        t1, t2 = t2, t1
    if t1 > tmin:
        tmin = t1
    if t2 < tmax:
        tmax = t2
    if tmax < tmin or tmax < 0.0:
        return -1.0, -1.0
    return tmin, tmax


def ray_box(ox, oy, oz, idx, idy, idz, x0, y0, z0, x1, y1, z1, max_t):
    t1 = (x0 - ox) * idx
    t2 = (x1 - ox) * idx
    if t1 <= t2:
        tx0, tx1, sx = t1, t2, -1.0
    else:
        tx0, tx1, sx = t2, t1, 1.0

    t1 = (y0 - oy) * idy
    t2 = (y1 - oy) * idy
    if t1 <= t2:
        ty0, ty1, sy = t1, t2, -1.0
    else:
        ty0, ty1, sy = t2, t1, 1.0

    if tx0 > ty0:
        tmin, axis, sign = tx0, 0, sx
    else:
        tmin, axis, sign = ty0, 1, sy
    tmax = tx1 if tx1 < ty1 else ty1
    if tmax < tmin or tmax <= 1e-4 or tmin >= max_t:
        return None

    t1 = (z0 - oz) * idz
    t2 = (z1 - oz) * idz
    if t1 <= t2:
        tz0, tz1, sz = t1, t2, -1.0
    else:
        tz0, tz1, sz = t2, t1, 1.0

    if tz0 > tmin:
        tmin, axis, sign = tz0, 2, sz
    if tz1 < tmax:
        tmax = tz1
    if tmax < tmin or tmin <= 1e-4 or tmin >= max_t:
        return None

    if axis == 0:
        return tmin, sign, 0.0, 0.0
    if axis == 1:
        return tmin, 0.0, sign, 0.0
    return tmin, 0.0, 0.0, sign


def ray_cyl_y(ox, oy, oz, dx, dy, dz, cx, cz, r, y0, y1, max_t, cap_top=True):
    px = ox - cx
    pz = oz - cz
    a = dx * dx + dz * dz
    r2 = r * r
    inv_r = 1.0 / r
    best_t = max_t
    best_n = None

    if a > 1e-10:
        b = 2.0 * (px * dx + pz * dz)
        c = px * px + pz * pz - r2
        disc = b * b - 4.0 * a * c
        if disc >= 0.0:
            t = (-b - math.sqrt(disc)) * (0.5 / a)
            if 1e-4 < t < best_t:
                hy = oy + t * dy
                if y0 <= hy <= y1:
                    best_t = t
                    best_n = ((px + t * dx) * inv_r, 0.0, (pz + t * dz) * inv_r)

    if cap_top and abs(dy) > 1e-8:
        t = (y1 - oy) / dy
        if 1e-4 < t < best_t:
            hx = px + t * dx
            hz = pz + t * dz
            if hx * hx + hz * hz <= r2:
                best_t = t
                best_n = (0.0, 1.0, 0.0)

    if best_n is None:
        return None
    return best_t, best_n[0], best_n[1], best_n[2]


def ray_cyl_z_arch(ox, oy, oz, dx, dy, dz, cx, cy, r, z0, z1, y_min, max_t):
    """Halvsylinder langs Z (til buet klokkegavl)."""
    px = ox - cx
    py = oy - cy
    a = dx * dx + dy * dy
    r2 = r * r
    inv_r = 1.0 / r
    best_t = max_t
    best_n = None

    if a > 1e-10:
        b = 2.0 * (px * dx + py * dy)
        c = px * px + py * py - r2
        disc = b * b - 4.0 * a * c
        if disc >= 0.0:
            sq = math.sqrt(disc)
            inv_2a = 0.5 / a
            for t in ((-b - sq) * inv_2a, (-b + sq) * inv_2a):
                if 1e-4 < t < best_t:
                    hz = oz + t * dz
                    hy = oy + t * dy
                    if z0 <= hz <= z1 and hy >= y_min:
                        best_t = t
                        best_n = ((px + t * dx) * inv_r, (py + t * dy) * inv_r, 0.0)
                        break

    if abs(dz) > 1e-8:
        for z_cap, nz_cap in ((z0, -1.0), (z1, 1.0)):
            t = (z_cap - oz) / dz
            if 1e-4 < t < best_t:
                hx = px + t * dx
                hy = oy + t * dy
                if oy + t * dy >= y_min and hx * hx + hy * hy <= r2:
                    best_t = t
                    best_n = (0.0, 0.0, nz_cap)

    if best_n is None:
        return None
    return best_t, best_n[0], best_n[1], best_n[2]


def ray_sphere(ox, oy, oz, dx, dy, dz, cx, cy, cz, r, max_t):
    px = ox - cx
    py = oy - cy
    pz = oz - cz
    b = px * dx + py * dy + pz * dz
    c = px * px + py * py + pz * pz - r * r
    disc = b * b - c
    if disc < 0.0:
        return None
    t = -b - math.sqrt(disc)
    if 1e-4 < t < max_t:
        inv_r = 1.0 / r
        return t, (px + t * dx) * inv_r, (py + t * dy) * inv_r, (pz + t * dz) * inv_r
    return None


def ray_capsule(ox, oy, oz, dx, dy, dz, ax, ay, az, bx, by, bz, r, max_t):
    """Eksakt 3D-straale mot kapsel (sylinder + to halvkule-ender)."""
    bax = bx - ax
    bay = by - ay
    baz = bz - az
    oax = ox - ax
    oay = oy - ay
    oaz = oz - az

    baba = bax * bax + bay * bay + baz * baz
    if baba < 1e-10:
        return ray_sphere(ox, oy, oz, dx, dy, dz, ax, ay, az, r, max_t)

    bard = bax * dx + bay * dy + baz * dz
    baoa = bax * oax + bay * oay + baz * oaz
    rdoa = dx * oax + dy * oay + dz * oaz
    oaoa = oax * oax + oay * oay + oaz * oaz

    a = baba - bard * bard
    b = baba * rdoa - baoa * bard
    c = baba * oaoa - baoa * baoa - r * r * baba
    h = b * b - a * c

    if h >= 0.0 and a > 1e-10:
        t = (-b - math.sqrt(h)) / a
        y = baoa + t * bard
        if 0.0 <= y <= baba:
            if 1e-4 < t < max_t:
                k = y / baba
                nx = (oax + t * dx - bax * k) / r
                ny = (oay + t * dy - bay * k) / r
                nz = (oaz + t * dz - baz * k) / r
                return t, nx, ny, nz

        if y <= 0.0:
            ocx, ocy, ocz = oax, oay, oaz
        else:
            ocx, ocy, ocz = ox - bx, oy - by, oz - bz
        b2 = dx * ocx + dy * ocy + dz * ocz
        c2 = ocx * ocx + ocy * ocy + ocz * ocz - r * r
        h2 = b2 * b2 - c2
        if h2 >= 0.0:
            t2 = -b2 - math.sqrt(h2)
            if 1e-4 < t2 < max_t:
                inv_r = 1.0 / r
                return t2, (ocx + t2 * dx) * inv_r, (ocy + t2 * dy) * inv_r, (ocz + t2 * dz) * inv_r

    return None
