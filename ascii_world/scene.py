"""Nattlig 3D raytracet klassisk bygard og gatemiljo med 4 tilknyttede kameraomrader."""

import math
from .math3d import (
    clamp01,
    dist_to_segment_2d,
    hash2,
    norm3,
    ray_aabb_range,
    ray_box,
    ray_cyl_y,
    ray_cyl_z_arch,
    ray_sphere,
    smoothstep,
)

# Bygningens hoveddimensjoner (meter)
BX = 11.5       # Halvbredde langs X (total bredde 23 m)
BZ = 7.5        # Halvdybde langs Z (total dybde 15 m)
Y_SW = 0.22     # Fortauhoyde over gatenivaa (y = 0)
Y_WALL = 16.58  # Topp av murfasade under hovedgesims
Y_ROOF0 = 17.05
Y_ROOF1 = 20.65

# Spillbare grenser rundt hele bygningen (360-graders gatekvartal)
WORLD_MIN_X = -22.2
WORLD_MAX_X = 22.2
WORLD_MIN_Z = -18.2
WORLD_MAX_Z = 18.2

# Vindusrekker: (y0, y1, half_w, is_arched, floor_idx)
FLOOR_SPECS = (
    (1.48, 4.58, 0.78, True, 0),    # 1. etasje: hoye buede vinduer
    (5.78, 8.65, 0.78, False, 1),   # 2. etasje: balkongvinduer
    (9.95, 12.18, 0.75, False, 2),  # 3. etasje: klassiske sprossevinduer
    (13.45, 15.38, 0.73, False, 3), # 4. etasje: ovre sprossevinduer
)

FRONT_BAYS = (-9.0, -6.0, -3.0, 0.0, 3.0, 6.0, 9.0)
SIDE_BAYS = (-5.2, -2.6, 0.0, 2.6, 5.2)

# Lavt maanelys oppe fra sor-ost for skarpe nattkonturer og skygger
MOON_DIR = norm3(0.55, 0.42, -0.72)

# 4 faste, tilknyttede kameraomrader rundt bygningen:
# (navn, origin_xyz, target_xyz, fov_half_deg)
# Hvert kamera ser rett inn mot sin fasade og gaten foran, slik at naar man gaar
# ut mot venstre eller hoyre bildekant, bytter spillet automatisk til neste kameraomrade.
CAMERA_ZONES = (
    (
        "Hovedgate (Sor)",
        (0.0, 7.6, -40.5),
        (0.0, 8.2, -4.0),
        20.5,
    ),
    (
        "Vestgate (Vest)",
        (-42.5, 7.6, 0.0),
        (-7.5, 8.2, 0.0),
        20.5,
    ),
    (
        "Ostgate (Ost)",
        (42.5, 7.6, 0.0),
        (7.5, 8.2, 0.0),
        20.5,
    ),
    (
        "Bakgate (Nord)",
        (0.0, 7.6, 40.5),
        (0.0, 8.2, 4.0),
        20.5,
    ),
)


def pick_camera_zone(current_zone, px, pz, proj_col=None, cols=None):
    """Bestemmer neste kameraomrade med hysterese + skjermkant-sjekk (null flimring).

    Omradene danner en sammenhengende 360-graders sloyfe rundt bygningen:
      Zone 0 (Sor) <-> Zone 1 (Vest) <-> Zone 3 (Nord) <-> Zone 2 (Ost) <-> Zone 0 (Sor)
    """
    near_left = proj_col is not None and cols is not None and proj_col < cols * 0.045
    near_right = proj_col is not None and cols is not None and proj_col > cols * 0.955

    if current_zone == 0:  # Sor / Hovedgate (ser +Z: venstre = -X, hoyre = +X)
        if px < -14.8 or (near_left and px < -11.2):
            return 1
        if px > 14.8 or (near_right and px > 11.2):
            return 2
        if pz > 8.0:
            return 3
        return 0

    if current_zone == 1:  # Vestgate (ser +X: venstre = +Z, hoyre = -Z)
        if (pz < -13.2 and px > -15.5) or (px > -12.6 and pz < -7.5) or (near_right and pz < -8.0):
            return 0
        if (pz > 13.2 and px > -15.5) or (px > -12.6 and pz > 7.5) or (near_left and pz > 8.0):
            return 3
        if px > 12.0:
            return 2
        return 1

    if current_zone == 2:  # Ostgate (ser -X: venstre = -Z, hoyre = +Z)
        if (pz < -13.2 and px < 15.5) or (px < 12.6 and pz < -7.5) or (near_left and pz < -8.0):
            return 0
        if (pz > 13.2 and px < 15.5) or (px < 12.6 and pz > 7.5) or (near_right and pz > 8.0):
            return 3
        if px < -12.0:
            return 1
        return 2

    # Zone 3: Nord / Bakgate (ser -Z: venstre = +X, hoyre = -X)
    if px < -14.8 or (near_right and px < -11.2):
        return 1
    if px > 14.8 or (near_left and px > 11.2):
        return 2
    if pz < -8.0:
        return 0
    return 3


def build_camera(zone_idx=0):
    """Bygger perspektivkamera-matrise (origin, fwd, right, up, tan_y) for valgt sone."""
    name, origin, target, fov_half_deg = CAMERA_ZONES[zone_idx % len(CAMERA_ZONES)]
    ox, oy, oz = origin
    tx, ty, tz = target

    fx, fy, fz = tx - ox, ty - oy, tz - oz
    fl = 1.0 / math.sqrt(fx * fx + fy * fy + fz * fz)
    fx, fy, fz = fx * fl, fy * fl, fz * fl

    # Right = world_up x fwd = (fz, 0, -fx)
    rx, rz = fz, -fx
    rl = 1.0 / math.sqrt(rx * rx + rz * rz)
    rx, ry, rz = rx * rl, 0.0, rz * rl

    # Up = fwd x right
    ux = fy * rz - fz * ry
    uy = fz * rx - fx * rz
    uz = fx * ry - fy * rx
    tan_y = math.tan(math.radians(fov_half_deg))
    return {
        "zone_idx": zone_idx % len(CAMERA_ZONES),
        "name": name,
        "origin": (ox, oy, oz),
        "fwd": (fx, fy, fz),
        "right": (rx, ry, rz),
        "up": (ux, uy, uz),
        "tan_y": tan_y,
    }


def map_face_normal(face, nu, nv, nn):
    if face == "front":
        return nu, nv, nn
    if face == "back":
        return -nu, nv, -nn
    if face == "left":
        return nn, nv, -nu
    return -nn, nv, nu


def face_moon_local(face):
    sx, sy, sz = MOON_DIR
    if face == "front":
        return sx, sy, sz
    if face == "back":
        return -sx, sy, -sz
    if face == "left":
        return -sz, sy, sx
    return sz, sy, -sx


def recess_light_visible(u, v, n, u0, u1, v0, v1, su, sv, sn, arched=False):
    if sn >= -1e-6:
        return False
    t_exit = -n / sn
    ue = u + t_exit * su
    ve = v + t_exit * sv
    if not (u0 <= ue <= u1 and v0 <= ve <= v1):
        return False
    if arched:
        rad = 0.5 * (u1 - u0)
        v_sp = v1 - rad
        if ve > v_sp:
            du = ue - 0.5 * (u0 + u1)
            dv = ve - v_sp
            if du * du + dv * dv > rad * rad:
                return False
    return True


def eval_window_recess(
    face, u, v, du, dv, dn, u0, u1, v0, v1, depth,
    arched, seed, sky_fn,
):
    """Raytracer 3D-smyg, sprosser, gardiner/persienner og varmt nattlys i leilighetsvinduer."""
    if dn <= 1e-6:
        return 0.0, (0.0, 0.0, -1.0), 0.50, 0.04, 0.0, 1.0, False

    su, sv, sn = face_moon_local(face)
    um = 0.5 * (u0 + u1)
    rad = 0.5 * (u1 - u0)
    v_sp = v1 - rad

    t_jamb = 1e9
    jamb_n = (0.0, 0.0, -1.0)

    if du < -1e-9:
        t = (u0 - u) / du
        if 0.0 <= t < t_jamb:
            t_jamb = t
            jamb_n = (1.0, 0.0, 0.0)
    elif du > 1e-9:
        t = (u1 - u) / du
        if 0.0 <= t < t_jamb:
            t_jamb = t
            jamb_n = (-1.0, 0.0, 0.0)

    if dv < -1e-9:
        t = (v0 - v) / dv
        if 0.0 <= t < t_jamb:
            t_jamb = t
            jamb_n = (0.0, 1.0, 0.0)
    elif not arched and dv > 1e-9:
        t = (v1 - v) / dv
        if 0.0 <= t < t_jamb:
            t_jamb = t
            jamb_n = (0.0, -1.0, 0.0)

    if arched:
        a = du * du + dv * dv
        if a > 1e-10:
            au = u - um
            av = v - v_sp
            b = 2.0 * (au * du + av * dv)
            c = au * au + av * av - rad * rad
            disc = b * b - 4.0 * a * c
            if disc >= 0.0:
                t_a = (-b + math.sqrt(disc)) * (0.5 / a)
                if 0.0 <= t_a < t_jamb and (v + t_a * dv) >= v_sp:
                    t_jamb = t_a
                    jamb_n = (-(au + t_a * du) / rad, -(av + t_a * dv) / rad, 0.0)

    frame_n = depth * 0.78
    t_frame = frame_n / dn
    t_glass = depth / dn

    r_lit = hash2(seed, 1.3)
    lit = r_lit < 0.62

    # Smyg / sidekarm (faar svakt varmt spilllys hvis vinduet er opplyst)
    if t_jamb < t_frame:
        hu = u + t_jamb * du
        hv = v + t_jamb * dv
        hn = t_jamb * dn
        vis = 1.0 if recess_light_visible(hu, hv, hn, u0, u1, v0, v1, su, sv, sn, arched) else 0.16
        wn = map_face_normal(face, jamb_n[0], jamb_n[1], jamb_n[2])
        stone_a = 0.58 if jamb_n[1] > 0.5 else 0.50
        spill = 0.16 * (hn / max(0.01, depth)) if lit else 0.0
        return t_jamb, wn, stone_a, 0.02, spill, vis, False

    uf = u + t_frame * du
    vf = v + t_frame * dv
    fu = (uf - u0) / (u1 - u0)
    fv = (vf - v0) / (v1 - v0)

    on_frame = fu < 0.095 or fu > 0.905 or fv < 0.065 or fv > 0.935
    if arched and vf > v_sp:
        dr = math.hypot(uf - um, vf - v_sp)
        if dr >= rad - 0.12:
            on_frame = True

    if not on_frame:
        if abs(fu - 0.5) < 0.042 and (not arched or vf < v_sp + 0.04):
            on_frame = True
        elif arched and abs(vf - v_sp) < 0.065:
            on_frame = True
        elif not arched and abs(fv - 0.68) < 0.042:
            on_frame = True
        elif abs(fv - 0.34) < 0.024:
            on_frame = True
        elif arched and vf > v_sp:
            ang = math.atan2(vf - v_sp, uf - um)
            if abs(math.sin(ang * 3.0)) < 0.09:
                on_frame = True

    if on_frame:
        vis = 1.0 if recess_light_visible(uf, vf, frame_n, u0, u1, v0, v1, su, sv, sn, arched) else 0.22
        wn = map_face_normal(face, 0.0, 0.0, -1.0)
        # Mork silhuett av sprosser mot opplyst vindu gir sylskarp natt-realisme
        alb = 0.32 if lit else 0.68
        return t_frame, wn, alb, 0.06, 0.0, vis, False

    if t_jamb < t_glass:
        hu = u + t_jamb * du
        hv = v + t_jamb * dv
        hn = t_jamb * dn
        vis = 1.0 if recess_light_visible(hu, hv, hn, u0, u1, v0, v1, su, sv, sn, arched) else 0.16
        wn = map_face_normal(face, jamb_n[0], jamb_n[1], jamb_n[2])
        spill = 0.20 if lit else 0.0
        return t_jamb, wn, 0.58, 0.04, spill, vis, False

    ug = u + t_glass * du
    vg = v + t_glass * dv
    gu = clamp01((ug - u0) / (u1 - u0))
    gv = clamp01((vg - v0) / (v1 - v0))

    wob_u = 0.035 * math.sin(gu * 6.2 + seed * 11.0) * math.cos(gv * 4.7)
    wob_v = 0.030 * math.cos(gv * 5.8 - seed * 7.0)
    wn = norm3(*map_face_normal(face, wob_u, wob_v, -1.0))

    r_style = hash2(seed, 2.7)
    r_blind = hash2(seed, 4.1)

    if lit:
        lamp_d = math.hypot((gu - 0.5) * 1.05, (gv - 0.70) * 1.35)
        interior = 0.90 - 0.32 * clamp01(lamp_d)
        if r_style < 0.42:
            b_lvl = 0.42 + 0.36 * r_blind
            if gv > b_lvl:
                slat = 0.5 + 0.5 * math.sin(gv * 68.0)
                interior *= 0.34 + 0.34 * slat
        elif r_style < 0.78:
            edge = min(gu, 1.0 - gu)
            curt_w = 0.16 + 0.10 * (1.0 - gv)
            if edge < curt_w:
                fold = 0.5 + 0.5 * math.sin(edge * 58.0)
                interior *= 0.26 + 0.24 * fold
    else:
        interior = 0.035 + 0.03 * gv
        if r_style < 0.42:
            b_lvl = 0.46 + 0.34 * r_blind
            if gv > b_lvl:
                slat = 0.5 + 0.5 * math.sin(gv * 68.0)
                interior = 0.10 + 0.07 * slat

    wdx, wdy, wdz = map_face_normal(face, du, dv, dn)
    dot_vn = wdx * wn[0] + wdy * wn[1] + wdz * wn[2]
    rdx = wdx - 2.0 * dot_vn * wn[0]
    rdy = wdy - 2.0 * dot_vn * wn[1]
    rdz = wdz - 2.0 * dot_vn * wn[2]
    rl = 1.0 / math.sqrt(rdx * rdx + rdy * rdy + rdz * rdz)
    rdx *= rl
    rdy *= rl
    rdz *= rl

    refl_sky = sky_fn(rdx, rdy, rdz)
    vis = 1.0 if recess_light_visible(ug, vg, depth, u0, u1, v0, v1, su, sv, sn, arched) else 0.15
    m_glint = max(0.0, rdx * MOON_DIR[0] + rdy * MOON_DIR[1] + rdz * MOON_DIR[2])
    glint = 0.22 * (m_glint ** 22) * vis

    cos_th = clamp01(-dot_vn)
    fresnel = (0.14 + 0.45 * ((1.0 - cos_th) ** 3.2))
    if lit:
        glass_lum = clamp01(interior * (1.0 - fresnel * 0.25) + refl_sky * fresnel * 0.25 + glint)
    else:
        glass_lum = clamp01(interior * (1.0 - fresnel) + refl_sky * fresnel + glint)

    return t_glass, wn, 0.0, 0.0, glass_lum, vis, True


def eval_portal_recess(u, v, du, dv, dn, sky_fn):
    """Dyp buet hovedinngang med doble paneldorer og varmt opplyst overlys."""
    u0, u1 = -1.72, 1.72
    v0, v1 = 0.76, 4.92
    depth = 0.96
    rad = 1.72
    v_sp = v1 - rad

    if dn <= 1e-6:
        return 0.0, (0.0, 0.0, -1.0), 0.50, 0.04, 0.0, 1.0, False

    su, sv, sn = MOON_DIR[0], MOON_DIR[1], MOON_DIR[2]

    t_jamb = 1e9
    jamb_n = (0.0, 0.0, -1.0)
    if du < -1e-9:
        t = (u0 - u) / du
        if 0.0 <= t < t_jamb:
            t_jamb = t
            jamb_n = (1.0, 0.0, 0.0)
    elif du > 1e-9:
        t = (u1 - u) / du
        if 0.0 <= t < t_jamb:
            t_jamb = t
            jamb_n = (-1.0, 0.0, 0.0)

    if dv < -1e-9:
        t = (v0 - v) / dv
        if 0.0 <= t < t_jamb:
            t_jamb = t
            jamb_n = (0.0, 1.0, 0.0)

    a = du * du + dv * dv
    if a > 1e-10:
        av = v - v_sp
        b = 2.0 * (u * du + av * dv)
        c = u * u + av * av - rad * rad
        disc = b * b - 4.0 * a * c
        if disc >= 0.0:
            t_a = (-b + math.sqrt(disc)) * (0.5 / a)
            if 0.0 <= t_a < t_jamb and (v + t_a * dv) >= v_sp:
                t_jamb = t_a
                jamb_n = (-(u + t_a * du) / rad, -(av + t_a * dv) / rad, 0.0)

    t_door = depth / dn
    if t_jamb < t_door:
        hu = u + t_jamb * du
        hv = v + t_jamb * dv
        hn = t_jamb * dn
        vis = 1.0 if recess_light_visible(hu, hv, hn, u0, u1, v0, v1, su, sv, sn, True) else 0.14
        joint = -0.06 if abs((hn * 3.2) - round(hn * 3.2)) < 0.06 else 0.0
        return t_jamb, jamb_n, clamp01(0.56 + joint), 0.02, 0.12, vis, False

    ud = u + t_door * du
    vd = v + t_door * dv
    vis = 1.0 if recess_light_visible(ud, vd, depth, u0, u1, v0, v1, su, sv, sn, True) else 0.18

    if vd >= v_sp - 0.08:
        if vd <= v_sp + 0.09:
            return t_door, (0.0, 0.0, -1.0), 0.56, 0.06, 0.08, vis, False
        rr = math.hypot(ud, vd - v_sp)
        ang = math.atan2(vd - v_sp, ud)
        if rr > rad - 0.11 or abs(rr - rad * 0.45) < 0.06 or abs(math.sin(ang * 5.0)) < 0.075:
            return t_door, (0.0, 0.0, -1.0), 0.25, 0.08, 0.0, vis, False
        refl = sky_fn(du, dv, -dn)
        lum = clamp01(0.92 * 0.82 + refl * 0.18)
        return t_door, (0.0, 0.0, -1.0), 0.0, 0.0, lum, vis, True

    au = abs(ud)
    if au < 0.055 or au > 1.56 or vd < 0.82:
        return t_door, (0.0, 0.0, -1.0), 0.26, 0.06, 0.0, vis, False

    if 0.13 < au < 0.23 and 1.70 < vd < 2.06:
        return t_door, (0.0, 0.0, -1.0), 0.90, 0.42, 0.08, vis, False

    px = (au - 0.18) / 1.24
    in_pan_x = 0.08 < px < 0.92
    in_pan_y = (0.94 < vd < 1.52) or (1.72 < vd < 2.38) or (2.52 < vd < 3.00)
    if in_pan_x and in_pan_y:
        edge_x = min(px - 0.08, 0.92 - px)
        bevel = 0.10 if edge_x < 0.08 else 0.0
        return t_door, (0.0, 0.0, -1.0), 0.22 + bevel, 0.16, 0.0, vis, False
    return t_door, (0.0, 0.0, -1.0), 0.16, 0.12, 0.0, vis, False


class NightCityScene:
    """Komplett nattlig 3D-scene rundt hele bygarden med 4 gateomrader og gatelykter."""

    def __init__(self):
        self.bldg_bbox = (-13.1, 0.15, -9.5, 13.1, 23.2, 9.5)
        self.roof_bbox = (-11.9, 16.9, -8.1, 11.9, 23.1, 8.1)
        self.balc_bbox = (-12.7, 5.15, -8.8, 12.7, 6.9, 8.8)
        self.port_bbox = (-2.95, 0.18, -9.5, 2.95, 5.65, -7.4)

        self.sidewalk_box = (-16.8, 0.0, -12.8, 16.8, Y_SW, 12.8)

        # Porttrapp paa sorfasaden (hovedinngang)
        self.portico_steps = (
            (-2.65, Y_SW, -9.35, 2.65, 0.40, -7.48),
            (-2.42, 0.40, -8.78, 2.42, 0.58, -7.48),
            (-2.18, 0.58, -8.22, 2.18, 0.76, -7.48),
        )

        # Hoppbare gateobjekter paa alle 4 sider av bygningen
        self.props = [
            # --- Sor / Hovedgate ---
            (-8.8, Y_SW, -11.45, -5.8, 0.62, -10.55, "bench_seat"),
            (-8.8, 0.62, -10.72, -5.8, 1.12, -10.52, "bench_back"),
            (5.8, Y_SW, -11.45, 8.8, 0.62, -10.55, "bench_seat"),
            (5.8, 0.62, -10.72, 8.8, 1.12, -10.52, "bench_back"),
            (-4.55, Y_SW, -9.35, -3.25, 0.96, -8.10, "planter"),
            (3.25, Y_SW, -9.35, 4.55, 0.96, -8.10, "planter"),
            (-11.4, Y_SW, -11.65, -10.2, 1.02, -10.55, "stone_block"),
            (10.2, Y_SW, -11.65, 11.4, 1.02, -10.55, "stone_block"),
            (-14.6, Y_SW, -10.20, -12.8, 0.92, -8.50, "crate"),
            (-13.4, Y_SW, -9.85, -11.8, 1.56, -8.35, "crate"),
            (12.2, Y_SW, -10.10, 14.3, 1.18, -8.60, "stone_block"),
            # --- Vest / Vestgate ---
            (-15.5, Y_SW, -1.6, -14.6, 0.62, 1.6, "bench_seat"),
            (-14.8, 0.62, -1.6, -14.6, 1.12, 1.6, "bench_back"),
            (-13.9, Y_SW, 3.8, -12.2, 0.94, 5.4, "crate"),
            (-13.6, Y_SW, 4.9, -12.0, 1.52, 6.4, "crate"),
            # --- Ost / Ostgate ---
            (14.6, Y_SW, -1.6, 15.5, 0.62, 1.6, "bench_seat"),
            (14.6, 0.62, -1.6, 14.8, 1.12, 1.6, "bench_back"),
            (12.2, Y_SW, 3.5, 13.8, 0.98, 5.1, "planter"),
            # --- Nord / Bakgate ---
            (-7.8, Y_SW, 10.55, -4.8, 0.62, 11.45, "bench_seat"),
            (-7.8, 0.62, 10.52, -4.8, 1.12, 10.72, "bench_back"),
            (4.8, Y_SW, 10.55, 7.8, 0.62, 11.45, "bench_seat"),
            (4.8, 0.62, 10.52, 7.8, 1.12, 10.72, "bench_back"),
            (-2.0, Y_SW, 7.52, 2.0, 0.44, 8.85, "stone_block"),
            (-1.6, 0.44, 7.52, 1.6, 0.78, 8.20, "stone_block"),
            (9.8, Y_SW, 8.4, 11.4, 0.96, 10.0, "crate"),
            (10.8, Y_SW, 8.8, 12.2, 1.54, 10.3, "crate"),
        ]
        self.props_bbox = (-16.0, 0.2, -12.0, 16.0, 2.2, 12.0)

        self.shrubs = (
            (-3.90, 1.38, -8.72, 0.50),
            (3.90, 1.38, -8.72, 0.50),
            (13.0, 1.40, 4.30, 0.48),
        )

        self.courses = [
            (-BX - 0.14, 1.04, -BZ - 0.14, BX + 0.14, 1.20, BZ + 0.14, 0.56),
            (-BX - 0.30, 5.18, -BZ - 0.30, BX + 0.30, 5.52, BZ + 0.30, 0.72),
            (-BX - 0.16, 9.22, -BZ - 0.16, BX + 0.16, 9.42, BZ + 0.16, 0.70),
            (-BX - 0.36, 16.36, -BZ - 0.36, BX + 0.36, 16.66, BZ + 0.36, 0.64),
            (-BX - 0.68, 16.66, -BZ - 0.68, BX + 0.68, 17.06, BZ + 0.68, 0.74),
        ]

        self.pilasters = [
            (-4.65, 5.52, -BZ - 0.22, -4.15, 16.36, -BZ + 0.02),
            (4.15, 5.52, -BZ - 0.22, 4.65, 16.36, -BZ + 0.02),
            (-10.85, 5.52, -BZ - 0.18, -10.35, 16.36, -BZ + 0.02),
            (10.35, 5.52, -BZ - 0.18, 10.85, 16.36, -BZ + 0.02),
            (-BX - 0.18, 5.52, -6.95, -BX + 0.02, 16.36, -6.45),
            (-BX - 0.18, 5.52, 6.45, -BX + 0.02, 16.36, 6.95),
            (BX - 0.02, 5.52, -6.95, BX + 0.18, 16.36, -6.45),
            (BX - 0.02, 5.52, 6.45, BX + 0.18, 16.36, 6.95),
        ]

        self.balconies = [
            ("front", -4.25, 4.25, 1.08),
            ("front", -9.98, -8.02, 0.72),
            ("front", 8.02, 9.98, 0.72),
            ("left", -3.65, 3.65, 0.92),
            ("right", -3.65, 3.65, 0.92),
            ("back", -4.25, 4.25, 0.95),
        ]

        self.dormers = []
        for x_c in FRONT_BAYS:
            if abs(x_c) > 0.5:
                self.dormers.append(("front", x_c))
            self.dormers.append(("back", x_c))
        for z_c in SIDE_BAYS:
            self.dormers.append(("left", z_c))
            self.dormers.append(("right", z_c))

        self.chimneys = [
            (-6.8, -3.2),
            (6.8, -3.2),
            (-6.8, 3.2),
            (6.8, 3.2),
        ]

        # 12 klassiske gatelykter langs alle 4 fortauskarmer (gir varmt nattlys overalt!)
        self.lamps = [
            # Sor
            (-14.8, -12.05),
            (-4.6, -12.05),
            (4.8, -12.05),
            (14.8, -12.05),
            # Vest
            (-16.05, -4.6),
            (-16.05, 4.6),
            # Ost
            (16.05, -4.6),
            (16.05, 4.6),
            # Nord
            (-14.8, 12.05),
            (-4.6, 12.05),
            (4.8, 12.05),
            (14.8, 12.05),
        ]

        # 4 diagonale nabokvartaler (blokkerer ALDRI noen av de 4 aksiale kameraene!)
        self.neighbors = [
            (-52.0, 0.0, -48.0, -26.5, 16.5, -24.0, 0.46),
            (26.5, 0.0, -48.0, 52.0, 15.2, -24.0, 0.48),
            (-52.0, 0.0, 24.0, -26.5, 15.8, 48.0, 0.46),
            (26.5, 0.0, 24.0, 52.0, 17.0, 48.0, 0.48),
        ]

    def get_walkable_boxes(self):
        """Returnerer alle solide bokser for fysikkmotoren (eksakt match med 3D-grafikken)."""
        boxes = [
            self.sidewalk_box,
            (-BX - 0.12, 0.0, -BZ - 0.12, BX + 0.12, Y_WALL, BZ + 0.12),
        ]
        for step in self.portico_steps:
            boxes.append(step)
        for sx in (-2.22, 2.22):
            boxes.append((sx - 0.38, 0.0, -8.62, sx + 0.38, 5.2, -7.82))
        for p in self.props:
            boxes.append(p[:6])
        for lx, lz in self.lamps:
            boxes.append((lx - 0.24, 0.0, lz - 0.24, lx + 0.24, 5.0, lz + 0.24))
        return boxes

    def sky_luminance(self, dx, dy, dz):
        """Dyp stjerneklar nattehimmel med dempet maaneglod og svake skyer."""
        elev = max(0.0, dy)
        base = 0.20 - 0.16 * math.pow(elev, 0.55)

        # Maaneskive og myk halo
        mdot = max(0.0, dx * MOON_DIR[0] + dy * MOON_DIR[1] + dz * MOON_DIR[2])
        glow = 0.22 * (mdot ** 7)
        if mdot > 0.9986:
            glow += 0.72

        # Dempede nattskyer
        if dy > 0.03:
            t_c = 1.0 / (dy + 0.08)
            cu = dx * t_c * 1.05
            cv = dz * t_c * 1.05
            w = (
                math.sin(cu * 1.1 + math.sin(cv * 0.7)) * 0.5
                + math.sin(cv * 1.85 - cu * 0.45) * 0.35
                + math.cos((cu + cv) * 0.6) * 0.25
            )
            cloud = smoothstep(0.18, 0.85, w) * smoothstep(0.03, 0.20, dy)
            base += 0.065 * cloud

        # Diskrete stjerner hoyt paa nattehimmelen
        if dy > 0.14:
            az = math.atan2(dz, dx)
            el = math.asin(clamp01(dy))
            gx = math.floor(az * 42.0)
            gy = math.floor(el * 42.0)
            if hash2(gx, gy) > 0.992:
                fx = (az * 42.0) - gx - 0.5
                fy = (el * 42.0) - gy - 0.5
                if fx * fx + fy * fy < 0.055:
                    base += 0.58 * smoothstep(0.14, 0.32, dy)

        return clamp01(base + glow)

    def _masonry_albedo(self, face, u, v):
        half_span = BX if face in ("front", "back") else BZ
        dist_corner = half_span - abs(u)

        if v < 1.08:
            row = math.floor(v * 2.4)
            ry = v * 2.4 - row
            col = math.floor(u * 0.85 + (0.5 if int(row) % 2 else 0.0))
            rx = (u * 0.85 + (0.5 if int(row) % 2 else 0.0)) - col
            seam = -0.09 if (ry < 0.11 or rx < 0.07) else 0.0
            return clamp01(0.38 + seam + 0.035 * math.sin(row * 13.0 + col * 37.0))

        if v < 5.20:
            row = math.floor((v - 1.08) * 1.95)
            ry = (v - 1.08) * 1.95 - row
            shift = 0.5 if int(row) % 2 else 0.0
            col = math.floor(u * 0.78 + shift)
            rx = (u * 0.78 + shift) - col
            groove = -0.14 if ry < 0.13 else (-0.08 if rx < 0.06 else 0.0)
            bvar = 0.04 * math.sin(row * 17.3 + col * 43.1)
            return clamp01(0.62 + groove + bvar)

        if v >= 16.00:
            panel = 0.06 if abs((u * 0.9) - round(u * 0.9)) < 0.35 else -0.05
            return clamp01(0.60 + panel)

        q_row = math.floor(v * 1.75)
        q_ry = v * 1.75 - q_row
        q_len = 0.92 if int(q_row) % 2 == 0 else 0.56
        if dist_corner < q_len:
            edge = -0.10 if (q_ry < 0.11 or abs(dist_corner - q_len) < 0.06) else 0.04
            return clamp01(0.70 + edge)

        row = math.floor(v * 2.1)
        ry = v * 2.1 - row
        shift = 0.5 if int(row) % 2 else 0.0
        col = math.floor(u * 0.95 + shift)
        rx = (u * 0.95 + shift) - col
        mortar = -0.055 if (ry < 0.08 or rx < 0.05) else 0.0
        bvar = 0.03 * math.sin(row * 19.7 + col * 61.3)
        return clamp01(0.71 + mortar + bvar)

    def _eval_facade_surface(self, face, t_wall, u, v, du, dv, dn, max_t):
        bays = FRONT_BAYS if face in ("front", "back") else SIDE_BAYS
        face_seed = {"front": 1.0, "left": 2.0, "right": 3.0, "back": 4.0}[face]

        if face == "front" and abs(u) <= 2.10 and 0.72 <= v <= 5.15:
            rad_p = 1.72
            v_sp_p = 3.20
            in_door = abs(u) <= rad_p and 0.76 <= v <= 4.92
            if in_door and v > v_sp_p:
                if u * u + (v - v_sp_p) ** 2 > rad_p * rad_p:
                    in_door = False
            if in_door:
                dt, wn, alb, sp, em, vis, direct = eval_portal_recess(
                    u, v, du, dv, dn, self.sky_luminance,
                )
                if t_wall + dt < max_t:
                    return t_wall + dt, wn, alb, sp, em, vis, direct
            if v >= v_sp_p:
                rr = math.hypot(u, v - v_sp_p)
                if rad_p < rr <= rad_p + 0.34:
                    ang = math.atan2(v - v_sp_p, u)
                    joint = -0.10 if abs((ang * 4.5) - round(ang * 4.5)) < 0.07 else 0.05
                    wn = map_face_normal(face, 0.0, 0.0, -1.0)
                    return t_wall, wn, clamp01(0.68 + joint), 0.04, 0.0, 1.0, False

        if 0.34 <= v <= 0.90:
            step = 3.0 if face in ("front", "back") else 2.6
            u0_b = bays[0]
            bi = int(round((u - u0_b) / step))
            if 0 <= bi < len(bays):
                bc = bays[bi]
                if not (face == "front" and bi == 3) and abs(u - bc) <= 0.52:
                    bar_x = abs(((u - bc) * 5.0) - round((u - bc) * 5.0)) < 0.14
                    bar_y = abs(v - 0.62) < 0.04
                    wn = map_face_normal(face, 0.0, 0.0, -1.0)
                    alb = 0.24 if (bar_x or bar_y) else 0.04
                    return t_wall, wn, alb, 0.04, 0.0, 0.5, False

        step = 3.0 if face in ("front", "back") else 2.6
        u0_b = bays[0]
        bi = int(round((u - u0_b) / step))
        if 0 <= bi < len(bays):
            bc = bays[bi]
            for wy0, wy1, hw, arched, fl in FLOOR_SPECS:
                if face == "front" and fl == 0 and bi == 3:
                    continue
                if wy0 - 0.08 <= v <= wy1 + 0.30 and abs(u - bc) <= hw + 0.24:
                    u0_w, u1_w = bc - hw, bc + hw
                    inside = (u0_w <= u <= u1_w) and (wy0 <= v <= wy1)
                    if inside and arched:
                        v_sp = wy1 - hw
                        if v > v_sp and (u - bc) ** 2 + (v - v_sp) ** 2 > hw * hw:
                            inside = False
                    if inside:
                        seed = face_seed * 100.0 + fl * 17.0 + bi * 3.1
                        dt, wn, alb, sp, em, vis, direct = eval_window_recess(
                            face, u, v, du, dv, dn, u0_w, u1_w, wy0, wy1, 0.44,
                            arched, seed, self.sky_luminance,
                        )
                        if t_wall + dt < max_t:
                            return t_wall + dt, wn, alb, sp, em, vis, direct
                    wn = map_face_normal(face, 0.0, 0.0, -1.0)
                    if arched and v >= wy1 - hw:
                        rr = math.hypot(u - bc, v - (wy1 - hw))
                        if hw < rr <= hw + 0.24:
                            ang = math.atan2(v - (wy1 - hw), u - bc)
                            joint = -0.09 if abs((ang * 4.0) - round(ang * 4.0)) < 0.08 else 0.05
                            return t_wall, wn, clamp01(0.69 + joint), 0.04, 0.0, 1.0, False
                    elif wy0 <= v <= wy1 and abs(u - bc) <= hw + 0.14:
                        return t_wall, wn, 0.77, 0.04, 0.0, 1.0, False

        wn = map_face_normal(face, 0.0, 0.0, -1.0)
        alb = self._masonry_albedo(face, u, v)
        return t_wall, wn, alb, 0.03, 0.0, 1.0, False

    def _intersect_facade_trims(self, ox, oy, oz, idx, idy, idz, dx, dy, dz, best_t, shadow_only):
        best_info = None
        configs = (
            ("front", -BZ - 0.30, -BZ + 0.02, FRONT_BAYS, 3.0),
            ("left", -BX - 0.30, -BX + 0.02, SIDE_BAYS, 2.6),
            ("right", BX - 0.02, BX + 0.30, SIDE_BAYS, 2.6),
            ("back", BZ - 0.02, BZ + 0.30, FRONT_BAYS, 3.0),
        )
        for face, c_lo, c_hi, bays, step in configs:
            if face in ("front", "back"):
                t0, t1 = ray_aabb_range(ox, oy, oz, idx, idy, idz, -BX, 1.2, c_lo, BX, 16.0, c_hi)
            else:
                t0, t1 = ray_aabb_range(ox, oy, oz, idx, idy, idz, c_lo, 1.2, -BZ, c_hi, 16.0, BZ)
            if t1 < 0.0 or t0 >= best_t:
                continue
            ta = t0 if t0 > 0.0 else 0.0
            tb = t1 if t1 < best_t else best_t

            ya = oy + ta * dy
            yb = oy + tb * dy
            ymin_s = (ya if ya < yb else yb) - 0.35
            ymax_s = (ya if ya > yb else yb) + 0.35

            if face in ("front", "back"):
                ua = ox + ta * dx
                ub = ox + tb * dx
            else:
                ua = oz + ta * dz
                ub = oz + tb * dz
            umin_s = (ua if ua < ub else ub) - 1.05
            umax_s = (ua if ua > ub else ub) + 1.05

            bi0 = max(0, int(math.floor((umin_s - bays[0]) / step)))
            bi1 = min(len(bays) - 1, int(math.ceil((umax_s - bays[0]) / step)))

            for bi in range(bi0, bi1 + 1):
                bc = bays[bi]
                for wy0, wy1, hw, arched, fl in FLOOR_SPECS:
                    if face == "front" and fl == 0 and bi == 3:
                        continue
                    if ymax_s < wy0 - 0.25 or ymin_s > wy1 + 0.38:
                        continue

                    trims = [(wy0 - 0.18, wy0 + 0.02, hw + 0.14, 0.22)]
                    if not arched:
                        trims.append((wy1 + 0.02, wy1 + 0.22, hw + 0.20, 0.26))
                        if fl == 1:
                            trims.append((wy1 + 0.22, wy1 + 0.36, hw + 0.04, 0.22))

                    for ty0, ty1, thw, depth in trims:
                        if face == "front":
                            res = ray_box(ox, oy, oz, idx, idy, idz, bc - thw, ty0, -BZ - depth, bc + thw, ty1, -BZ + 0.02, best_t)
                        elif face == "back":
                            res = ray_box(ox, oy, oz, idx, idy, idz, bc - thw, ty0, BZ - 0.02, bc + thw, ty1, BZ + depth, best_t)
                        elif face == "left":
                            res = ray_box(ox, oy, oz, idx, idy, idz, -BX - depth, ty0, bc - thw, -BX + 0.02, ty1, bc + thw, best_t)
                        else:
                            res = ray_box(ox, oy, oz, idx, idy, idz, BX - 0.02, ty0, bc - thw, BX + depth, ty1, bc + thw, best_t)
                        if res is not None:
                            best_t = res[0]
                            if shadow_only:
                                return best_t
                            best_info = (best_t, (res[1], res[2], res[3]), 0.76, 0.05, 0.0, 1.0, False)

        return best_info

    def _intersect_balconies(self, ox, oy, oz, idx, idy, idz, dx, dy, dz, best_t, shadow_only):
        b = self.balc_bbox
        t0, t1 = ray_aabb_range(ox, oy, oz, idx, idy, idz, b[0], b[1], b[2], b[3], b[4], b[5])
        if t1 < 0.0 or t0 >= best_t:
            return None

        best_info = None
        for face, u0, u1, depth in self.balconies:
            if face == "front":
                x0, x1, z0, z1 = u0, u1, -BZ - depth, -BZ + 0.02
            elif face == "back":
                x0, x1, z0, z1 = u0, u1, BZ - 0.02, BZ + depth
            elif face == "left":
                x0, x1, z0, z1 = -BX - depth, -BX + 0.02, u0, u1
            else:
                x0, x1, z0, z1 = BX - 0.02, BX + depth, u0, u1

            res = ray_box(ox, oy, oz, idx, idy, idz, x0, 5.46, z0, x1, 5.76, z1, best_t)
            if res is not None:
                best_t = res[0]
                if shadow_only:
                    return best_t
                best_info = (best_t, (res[1], res[2], res[3]), 0.72, 0.04, 0.0, 1.0, False)

            n_corb = max(2, int((u1 - u0) / 1.8) + 1)
            for ci in range(n_corb):
                cu = u0 + 0.25 + ci * ((u1 - u0 - 0.50) / max(1, n_corb - 1))
                if face == "front":
                    rc = ray_box(ox, oy, oz, idx, idy, idz, cu - 0.14, 5.18, -BZ - depth * 0.78, cu + 0.14, 5.46, -BZ + 0.02, best_t)
                elif face == "back":
                    rc = ray_box(ox, oy, oz, idx, idy, idz, cu - 0.14, 5.18, BZ - 0.02, cu + 0.14, 5.46, BZ + depth * 0.78, best_t)
                elif face == "left":
                    rc = ray_box(ox, oy, oz, idx, idy, idz, -BX - depth * 0.78, 5.18, cu - 0.14, -BX + 0.02, 5.46, cu + 0.14, best_t)
                else:
                    rc = ray_box(ox, oy, oz, idx, idy, idz, BX - 0.02, 5.18, cu - 0.14, BX + depth * 0.78, 5.46, cu + 0.14, best_t)
                if rc is not None:
                    best_t = rc[0]
                    if shadow_only:
                        return best_t
                    best_info = (best_t, (rc[1], rc[2], rc[3]), 0.64, 0.03, 0.0, 1.0, False)

            if not shadow_only:
                ry0, ry1 = 5.76, 6.78
                if face == "front":
                    planes = (
                        ("z", -BZ - depth + 0.05, u0 + 0.04, u1 - 0.04, 0.0, -1.0),
                        ("x", u0 + 0.05, -BZ - depth + 0.04, -BZ, -1.0, 0.0),
                        ("x", u1 - 0.05, -BZ - depth + 0.04, -BZ, 1.0, 0.0),
                    )
                elif face == "back":
                    planes = (
                        ("z", BZ + depth - 0.05, u0 + 0.04, u1 - 0.04, 0.0, 1.0),
                        ("x", u0 + 0.05, BZ, BZ + depth - 0.04, -1.0, 0.0),
                        ("x", u1 - 0.05, BZ, BZ + depth - 0.04, 1.0, 0.0),
                    )
                elif face == "left":
                    planes = (
                        ("x", -BX - depth + 0.05, u0 + 0.04, u1 - 0.04, -1.0, 0.0),
                        ("z", u0 + 0.05, -BX - depth + 0.04, -BX, 0.0, -1.0),
                        ("z", u1 - 0.05, -BX - depth + 0.04, -BX, 0.0, 1.0),
                    )
                else:
                    planes = (
                        ("x", BX + depth - 0.05, u0 + 0.04, u1 - 0.04, 1.0, 0.0),
                        ("z", u0 + 0.05, BX, BX + depth - 0.04, 0.0, -1.0),
                        ("z", u1 - 0.05, BX, BX + depth - 0.04, 0.0, 1.0),
                    )
                for axis, pval, alo, ahi, pnx, pnz in planes:
                    denom = dz if axis == "z" else dx
                    if abs(denom) < 1e-7:
                        continue
                    t = (pval - (oz if axis == "z" else ox)) / denom
                    if not (1e-4 < t < best_t):
                        continue
                    hy = oy + t * dy
                    if hy < ry0 or hy > ry1:
                        continue
                    hu = (ox + t * dx) if axis == "z" else (oz + t * dz)
                    if hu < alo or hu > ahi:
                        continue
                    hit_iron = (
                        hy >= ry1 - 0.075
                        or hy <= ry0 + 0.065
                        or (hu - alo) < 0.07
                        or (ahi - hu) < 0.07
                        or abs(((hu * 5.2) - math.floor(hu * 5.2)) - 0.5) < 0.14
                        or (6.46 <= hy <= 6.66 and abs(math.hypot(((hu * 3.0) - math.floor(hu * 3.0)) - 0.5, (hy - 6.56) * 4.5) - 0.34) < 0.10)
                    )
                    if hit_iron:
                        best_t = t
                        if pnx * dx + pnz * dz > 0.0:
                            pnx, pnz = -pnx, -pnz
                        best_info = (best_t, (pnx, 0.12, pnz), 0.14, 0.32, 0.0, 1.0, False)

        return best_info

    def _intersect_portico(self, ox, oy, oz, idx, idy, idz, dx, dy, dz, best_t, shadow_only):
        b = self.port_bbox
        t0, t1 = ray_aabb_range(ox, oy, oz, idx, idy, idz, b[0], b[1], b[2], b[3], b[4], b[5])
        if t1 < 0.0 or t0 >= best_t:
            return None

        best_info = None
        all_boxes = list(self.portico_steps) + [
            (-2.68, 4.92, -8.68, 2.68, 5.20, -7.45),
            (-2.84, 5.20, -8.84, 2.84, 5.42, -7.45),
        ]
        for x0, y0, z0, x1, y1, z1 in all_boxes:
            res = ray_box(ox, oy, oz, idx, idy, idz, x0, y0, z0, x1, y1, z1, best_t)
            if res is not None:
                best_t = res[0]
                if shadow_only:
                    return best_t
                alb = 0.68 if res[2] > 0.5 else 0.58
                best_info = (best_t, (res[1], res[2], res[3]), alb, 0.04, 0.0, 1.0, False)

        for sx in (-2.22, 2.22):
            for bx0, by0, bz0, bx1, by1, bz1 in (
                (sx - 0.36, 0.50, -8.58, sx + 0.36, 1.02, -7.86),
                (sx - 0.38, 4.64, -8.60, sx + 0.38, 4.92, -7.84),
            ):
                res = ray_box(ox, oy, oz, idx, idy, idz, bx0, by0, bz0, bx1, by1, bz1, best_t)
                if res is not None:
                    best_t = res[0]
                    if shadow_only:
                        return best_t
                    best_info = (best_t, (res[1], res[2], res[3]), 0.72, 0.05, 0.0, 1.0, False)

            rc = ray_cyl_y(ox, oy, oz, dx, dy, dz, sx, -8.22, 0.25, 1.02, 4.64, best_t, False)
            if rc is not None:
                best_t = rc[0]
                if shadow_only:
                    return best_t
                ang = math.atan2(rc[3], rc[1])
                flute = 0.05 * math.cos(ang * 12.0)
                best_info = (best_t, (rc[1], rc[2], rc[3]), clamp01(0.75 + flute), 0.08, 0.0, 1.0, False)

            if not shadow_only:
                lx, ly, lz = sx * 1.16, 3.25, -7.74
                rl = ray_box(ox, oy, oz, idx, idy, idz, lx - 0.14, ly - 0.24, lz - 0.14, lx + 0.14, ly + 0.24, lz + 0.14, best_t)
                if rl is not None:
                    best_t = rl[0]
                    hy = oy + best_t * dy
                    if hy > ly + 0.16 or hy < ly - 0.18:
                        best_info = (best_t, (rl[1], rl[2], rl[3]), 0.14, 0.30, 0.0, 1.0, False)
                    else:
                        best_info = (best_t, (rl[1], rl[2], rl[3]), 0.0, 0.0, 0.98, 1.0, True)

        return best_info

    def _intersect_mansard(self, ox, oy, oz, dx, dy, dz, max_t):
        s = 2.10 / (Y_ROOF1 - Y_ROOF0)
        inv_s = 1.0 / math.sqrt(1.0 + s * s)
        planes = (
            (0.0, -1.0, 0.0, -Y_ROOF0, (0.0, -1.0, 0.0)),
            (0.0, 1.0, 0.0, Y_ROOF1, (0.0, 1.0, 0.0)),
            (1.0, s, 0.0, 11.55 + s * Y_ROOF0, (inv_s, s * inv_s, 0.0)),
            (-1.0, s, 0.0, 11.55 + s * Y_ROOF0, (-inv_s, s * inv_s, 0.0)),
            (0.0, s, 1.0, 7.55 + s * Y_ROOF0, (0.0, s * inv_s, inv_s)),
            (0.0, s, -1.0, 7.55 + s * Y_ROOF0, (0.0, s * inv_s, -inv_s)),
        )
        tmin = 0.0
        tmax = max_t
        hit_n = None
        for a, b, c, rhs, norm in planes:
            num = rhs - (a * ox + b * oy + c * oz)
            den = a * dx + b * dy + c * dz
            if abs(den) < 1e-12:
                if num < 0.0:
                    return None
                continue
            t = num / den
            if den < 0.0:
                if t > tmin:
                    tmin = t
                    hit_n = norm
            else:
                if t < tmax:
                    tmax = t
            if tmax < tmin:
                return None

        if hit_n is None or tmin <= 1e-4 or tmin >= max_t:
            return None
        return tmin, hit_n

    def _intersect_roof_zone(self, ox, oy, oz, idx, idy, idz, dx, dy, dz, best_t, shadow_only):
        b = self.roof_bbox
        t0, t1 = ray_aabb_range(ox, oy, oz, idx, idy, idz, b[0], b[1], b[2], b[3], b[4], b[5])
        if t1 < 0.0 or t0 >= best_t:
            return None

        best_info = None

        m_hit = self._intersect_mansard(ox, oy, oz, dx, dy, dz, best_t)
        if m_hit is not None:
            best_t = m_hit[0]
            if shadow_only:
                return best_t
            wn = m_hit[1]
            hx = ox + best_t * dx
            hy = oy + best_t * dy
            hz = oz + best_t * dz
            if wn[1] > 0.95:
                alb = 0.24
            else:
                u_r = hx if abs(wn[2]) > abs(wn[0]) else hz
                seam = 0.07 if abs(((u_r * 1.65) - math.floor(u_r * 1.65)) - 0.5) < 0.07 else 0.0
                slate = 0.025 * math.sin(hy * 11.0)
                alb = clamp01(0.22 + seam + slate)
            best_info = (best_t, wn, alb, 0.22, 0.0, 1.0, False)

        # Opplyst klokkegavl (frontispis)
        g_box = ray_box(ox, oy, oz, idx, idy, idz, -2.35, 16.95, -7.82, 2.35, 19.65, -5.65, best_t)
        if g_box is not None:
            best_t = g_box[0]
            if shadow_only:
                return best_t
            wn = (g_box[1], g_box[2], g_box[3])
            hx = ox + best_t * dx
            hy = oy + best_t * dy
            alb, sp, em, direct = 0.70, 0.06, 0.0, False
            if wn[2] < -0.5:
                rr = math.hypot(hx, hy - 18.85)
                if rr <= 1.15:
                    if rr >= 0.94:
                        alb = 0.34
                    else:
                        dial = 0.96 - 0.12 * smoothstep(0.75, 0.94, rr)
                        ang = math.atan2(hy - 18.85, hx)
                        if 0.68 <= rr <= 0.86 and abs(math.sin(ang * 6.0)) < 0.14:
                            dial = 0.08
                        # Klokken viser nattid (23:10)
                        dh = dist_to_segment_2d(hx, hy - 18.85, 0.0, 0.0, -0.24, 0.44)
                        dm = dist_to_segment_2d(hx, hy - 18.85, 0.0, 0.0, 0.60, 0.35)
                        if dh < 0.065 or dm < 0.050 or rr < 0.09:
                            dial = 0.04
                        em = dial * 0.95
                        direct = True
            best_info = (best_t, wn, alb, sp, em, 1.0, direct)

        g_arch = ray_cyl_z_arch(ox, oy, oz, dx, dy, dz, 0.0, 19.35, 2.35, -7.90, -5.65, 19.55, best_t)
        if g_arch is not None:
            best_t = g_arch[0]
            if shadow_only:
                return best_t
            wn = (g_arch[1], g_arch[2], g_arch[3])
            hx = ox + best_t * dx
            hy = oy + best_t * dy
            alb, em, direct = 0.70, 0.0, False
            if wn[2] < -0.5:
                rr = math.hypot(hx, hy - 18.85)
                if rr <= 1.15:
                    if rr >= 0.94:
                        alb = 0.34
                    else:
                        dial = 0.96 - 0.12 * smoothstep(0.75, 0.94, rr)
                        ang = math.atan2(hy - 18.85, hx)
                        if 0.68 <= rr <= 0.86 and abs(math.sin(ang * 6.0)) < 0.14:
                            dial = 0.08
                        dh = dist_to_segment_2d(hx, hy - 18.85, 0.0, 0.0, -0.24, 0.44)
                        dm = dist_to_segment_2d(hx, hy - 18.85, 0.0, 0.0, 0.60, 0.35)
                        if dh < 0.065 or dm < 0.050 or rr < 0.09:
                            dial = 0.04
                        em = dial * 0.95
                        direct = True
                elif math.hypot(hx, hy - 19.35) >= 2.08:
                    alb = 0.60
            best_info = (best_t, wn, alb, 0.06, em, 1.0, direct)

        for d_idx, (face, cu) in enumerate(self.dormers):
            dw = 0.76
            dy0, dy1 = 17.35, 19.65
            if face == "front":
                x0, x1, z0, z1 = cu - dw, cu + dw, -7.32, -5.50
            elif face == "back":
                x0, x1, z0, z1 = cu - dw, cu + dw, 5.50, 7.32
            elif face == "left":
                x0, x1, z0, z1 = -11.32, -9.50, cu - dw, cu + dw
            else:
                x0, x1, z0, z1 = 9.50, 11.32, cu - dw, cu + dw

            rd = ray_box(ox, oy, oz, idx, idy, idz, x0, dy0, z0, x1, dy1, z1, best_t)
            if rd is not None:
                if shadow_only:
                    return rd[0]
                t_d, dnx, dny, dnz = rd
                front_hit = (
                    (face == "front" and dnz < -0.5)
                    or (face == "back" and dnz > 0.5)
                    or (face == "left" and dnx < -0.5)
                    or (face == "right" and dnx > 0.5)
                )
                if front_hit:
                    hx = ox + t_d * dx
                    hy = oy + t_d * dy
                    hz = oz + t_d * dz
                    if face == "front":
                        u_l, du_l, dn_l = hx, dx, dz
                    elif face == "back":
                        u_l, du_l, dn_l = -hx, -dx, -dz
                    elif face == "left":
                        u_l, du_l, dn_l = -hz, -dz, dx
                    else:
                        u_l, du_l, dn_l = hz, dz, -dx
                    cu_l = cu if face in ("front", "right") else -cu
                    if abs(u_l - cu_l) <= 0.52 and 17.68 <= hy <= 19.32:
                        dt, wn, alb, sp, em, vis, direct = eval_window_recess(
                            face, u_l, hy, du_l, dy, dn_l,
                            cu_l - 0.52, cu_l + 0.52, 17.68, 19.32, 0.28,
                            False, 500.0 + d_idx * 7.3, self.sky_luminance,
                        )
                        if t_d + dt < best_t:
                            best_t = t_d + dt
                            best_info = (best_t, wn, alb, sp, em, vis, direct)
                    else:
                        best_t = t_d
                        best_info = (best_t, (dnx, dny, dnz), 0.72, 0.05, 0.0, 1.0, False)
                else:
                    best_t = t_d
                    best_info = (best_t, (dnx, dny, dnz), 0.44, 0.08, 0.0, 1.0, False)

            rc = ray_box(ox, oy, oz, idx, idy, idz, x0 - 0.10, dy1, z0 - 0.10, x1 + 0.10, dy1 + 0.22, z1 + 0.10, best_t)
            if rc is not None:
                best_t = rc[0]
                if shadow_only:
                    return best_t
                best_info = (best_t, (rc[1], rc[2], rc[3]), 0.28, 0.16, 0.0, 1.0, False)
            rc2 = ray_box(ox, oy, oz, idx, idy, idz, x0 + 0.18, dy1 + 0.22, z0 + 0.18, x1 - 0.18, dy1 + 0.42, z1 - 0.18, best_t)
            if rc2 is not None:
                best_t = rc2[0]
                if shadow_only:
                    return best_t
                best_info = (best_t, (rc2[1], rc2[2], rc2[3]), 0.26, 0.18, 0.0, 1.0, False)

        for ch_x, ch_z in self.chimneys:
            r1 = ray_box(ox, oy, oz, idx, idy, idz, ch_x - 0.75, 19.6, ch_z - 0.55, ch_x + 0.75, 22.15, ch_z + 0.55, best_t)
            if r1 is not None:
                best_t = r1[0]
                if shadow_only:
                    return best_t
                hy = oy + best_t * dy
                brick = 0.04 * math.sin(hy * 14.0)
                best_info = (best_t, (r1[1], r1[2], r1[3]), clamp01(0.46 + brick), 0.04, 0.0, 1.0, False)

            r2 = ray_box(ox, oy, oz, idx, idy, idz, ch_x - 0.88, 22.15, ch_z - 0.68, ch_x + 0.88, 22.42, ch_z + 0.68, best_t)
            if r2 is not None:
                best_t = r2[0]
                if shadow_only:
                    return best_t
                best_info = (best_t, (r2[1], r2[2], r2[3]), 0.66, 0.04, 0.0, 1.0, False)

            for px_off in (-0.34, 0.34):
                rp = ray_cyl_y(ox, oy, oz, dx, dy, dz, ch_x + px_off, ch_z, 0.16, 22.42, 22.92, best_t, True)
                if rp is not None:
                    best_t = rp[0]
                    if shadow_only:
                        return best_t
                    best_info = (best_t, (rp[1], rp[2], rp[3]), 0.36, 0.06, 0.0, 1.0, False)

        if not shadow_only:
            ry0, ry1 = Y_ROOF1, Y_ROOF1 + 0.48
            crest_planes = (
                ("z", -5.42, -9.42, 9.42, 0.0, -1.0),
                ("z", 5.42, -9.42, 9.42, 0.0, 1.0),
                ("x", -9.42, -5.42, 5.42, -1.0, 0.0),
                ("x", 9.42, -5.42, 5.42, 1.0, 0.0),
            )
            for axis, pval, alo, ahi, pnx, pnz in crest_planes:
                denom = dz if axis == "z" else dx
                if abs(denom) < 1e-7:
                    continue
                t = (pval - (oz if axis == "z" else ox)) / denom
                if not (1e-4 < t < best_t):
                    continue
                hy = oy + t * dy
                if hy < ry0 or hy > ry1:
                    continue
                hu = (ox + t * dx) if axis == "z" else (oz + t * dz)
                if hu < alo or hu > ahi:
                    continue
                if hy >= ry1 - 0.06 or hy <= ry0 + 0.05 or abs(((hu * 3.8) - math.floor(hu * 3.8)) - 0.5) < 0.14:
                    best_t = t
                    if pnx * dx + pnz * dz > 0.0:
                        pnx, pnz = -pnx, -pnz
                    best_info = (best_t, (pnx, 0.15, pnz), 0.14, 0.25, 0.0, 1.0, False)

        return best_info

    def intersect_props(self, ox, oy, oz, dx, dy, dz, idx, idy, idz, best_t, shadow_only):
        b = self.props_bbox
        t0, t1 = ray_aabb_range(ox, oy, oz, idx, idy, idz, b[0], b[1], b[2], b[3], b[4], b[5])
        if t1 < 0.0 or t0 >= best_t:
            return None

        best_info = None
        for x0, y0, z0, x1, y1, z1, kind in self.props:
            res = ray_box(ox, oy, oz, idx, idy, idz, x0, y0, z0, x1, y1, z1, best_t)
            if res is not None:
                best_t = res[0]
                if shadow_only:
                    return best_t
                hx = ox + best_t * dx
                hy = oy + best_t * dy
                hz = oz + best_t * dz
                nx, ny, nz = res[1], res[2], res[3]
                if kind in ("bench_seat", "bench_back"):
                    span_x = x1 - x0
                    span_z = z1 - z0
                    if span_x >= span_z:
                        end_cap = abs(hx - x0) < 0.18 or abs(hx - x1) < 0.18
                        plank_coord = hz if kind == "bench_seat" else hy
                    else:
                        end_cap = abs(hz - z0) < 0.18 or abs(hz - z1) < 0.18
                        plank_coord = hx if kind == "bench_seat" else hy
                    if end_cap:
                        alb, sp = 0.14, 0.30
                    else:
                        plank = -0.07 if abs((plank_coord * 7.5) - round(plank_coord * 7.5)) < 0.12 else 0.0
                        alb, sp = clamp01(0.36 + plank), 0.10
                elif kind == "crate":
                    u_c = (hx - x0) / max(0.01, x1 - x0) if abs(nz) > 0.5 else (hz - z0) / max(0.01, z1 - z0)
                    v_c = (hy - y0) / max(0.01, y1 - y0)
                    border = u_c < 0.10 or u_c > 0.90 or v_c < 0.10 or v_c > 0.90
                    diag = abs(u_c - v_c) < 0.08
                    plank = -0.06 if abs((v_c * 5.0) - round(v_c * 5.0)) < 0.08 else 0.0
                    alb = 0.44 if (border or diag) else clamp01(0.56 + plank)
                    sp = 0.04
                elif kind == "planter":
                    if ny > 0.5 and (x0 + 0.16 < hx < x1 - 0.16) and (z0 + 0.16 < hz < z1 - 0.16):
                        alb, sp = 0.14, 0.02
                    else:
                        band = 0.06 if (hy > y1 - 0.14 or hy < y0 + 0.14) else 0.0
                        alb, sp = clamp01(0.64 + band), 0.05
                else:
                    joint = -0.06 if abs((hy * 3.0) - round(hy * 3.0)) < 0.08 else 0.0
                    alb, sp = clamp01(0.60 + joint), 0.05
                best_info = (best_t, (nx, ny, nz), alb, sp, 0.0, 1.0, False)

        if not shadow_only:
            for sx, sy, sz, sr in self.shrubs:
                rs = ray_sphere(ox, oy, oz, dx, dy, dz, sx, sy, sz, sr, best_t)
                if rs is not None:
                    best_t = rs[0]
                    hx = ox + best_t * dx
                    hy = oy + best_t * dy
                    hz = oz + best_t * dz
                    leaf = 0.07 * math.sin(hx * 22.0 + hy * 19.0) * math.cos(hz * 21.0)
                    best_info = (best_t, (rs[1], rs[2], rs[3]), clamp01(0.24 + leaf), 0.02, 0.0, 1.0, False)

        return best_info

    def intersect_building(self, ox, oy, oz, dx, dy, dz, max_t, shadow_only):
        idx = 1.0 / dx if abs(dx) > 1e-12 else 1e30
        idy = 1.0 / dy if abs(dy) > 1e-12 else 1e30
        idz = 1.0 / dz if abs(dz) > 1e-12 else 1e30

        b = self.bldg_bbox
        t0, t1 = ray_aabb_range(ox, oy, oz, idx, idy, idz, b[0], b[1], b[2], b[3], b[4], b[5])
        if t1 < 0.0 or t0 >= max_t:
            return None

        best_t = max_t
        best_info = None

        main_hit = ray_box(ox, oy, oz, idx, idy, idz, -BX, Y_SW, -BZ, BX, Y_WALL, BZ, best_t)
        if main_hit is not None:
            if shadow_only:
                return main_hit[0]
            t_w, mnx, mny, mnz = main_hit
            hx = ox + t_w * dx
            hy = oy + t_w * dy
            hz = oz + t_w * dz
            if mnz < -0.5:
                info = self._eval_facade_surface("front", t_w, hx, hy, dx, dy, dz, best_t)
            elif mnz > 0.5:
                info = self._eval_facade_surface("back", t_w, -hx, hy, -dx, dy, -dz, best_t)
            elif mnx < -0.5:
                info = self._eval_facade_surface("left", t_w, -hz, hy, -dz, dy, dx, best_t)
            elif mnx > 0.5:
                info = self._eval_facade_surface("right", t_w, hz, hy, dz, dy, -dx, best_t)
            else:
                info = (t_w, (mnx, mny, mnz), 0.45, 0.02, 0.0, 1.0, False)
            if info[0] < best_t:
                best_t = info[0]
                best_info = info

        for x0, y0, z0, x1, y1, z1, alb in self.courses:
            rc = ray_box(ox, oy, oz, idx, idy, idz, x0, y0, z0, x1, y1, z1, best_t)
            if rc is not None:
                best_t = rc[0]
                if shadow_only:
                    return best_t
                a_out = alb
                if 16.35 <= y0 <= 16.40:
                    hx = ox + best_t * dx
                    hz = oz + best_t * dz
                    u_c = hx if abs(rc[3]) > abs(rc[1]) else hz
                    dentil = 0.14 if abs(((u_c * 2.5) - math.floor(u_c * 2.5)) - 0.5) < 0.24 else -0.18
                    a_out = clamp01(alb + dentil)
                best_info = (best_t, (rc[1], rc[2], rc[3]), a_out, 0.06, 0.0, 1.0, False)

        for x0, y0, z0, x1, y1, z1 in self.pilasters:
            rp = ray_box(ox, oy, oz, idx, idy, idz, x0, y0, z0, x1, y1, z1, best_t)
            if rp is not None:
                best_t = rp[0]
                if shadow_only:
                    return best_t
                best_info = (best_t, (rp[1], rp[2], rp[3]), 0.75, 0.05, 0.0, 1.0, False)

        trim_hit = self._intersect_facade_trims(ox, oy, oz, idx, idy, idz, dx, dy, dz, best_t, shadow_only)
        if trim_hit is not None:
            if shadow_only:
                return trim_hit
            best_t = trim_hit[0]
            best_info = trim_hit

        balc_hit = self._intersect_balconies(ox, oy, oz, idx, idy, idz, dx, dy, dz, best_t, shadow_only)
        if balc_hit is not None:
            if shadow_only:
                return balc_hit
            best_t = balc_hit[0]
            best_info = balc_hit

        port_hit = self._intersect_portico(ox, oy, oz, idx, idy, idz, dx, dy, dz, best_t, shadow_only)
        if port_hit is not None:
            if shadow_only:
                return port_hit
            best_t = port_hit[0]
            best_info = port_hit

        roof_hit = self._intersect_roof_zone(ox, oy, oz, idx, idy, idz, dx, dy, dz, best_t, shadow_only)
        if roof_hit is not None:
            if shadow_only:
                return roof_hit
            best_t = roof_hit[0]
            best_info = roof_hit

        return best_info

    def intersect_lamps(self, ox, oy, oz, dx, dy, dz, max_t, shadow_only):
        idx = 1.0 / dx if abs(dx) > 1e-12 else 1e30
        idy = 1.0 / dy if abs(dy) > 1e-12 else 1e30
        idz = 1.0 / dz if abs(dz) > 1e-12 else 1e30

        best_t = max_t
        best_info = None
        for lx, lz in self.lamps:
            t0, t1 = ray_aabb_range(ox, oy, oz, idx, idy, idz, lx - 0.55, 0.15, lz - 0.55, lx + 0.55, 5.2, lz + 0.55)
            if t1 < 0.0 or t0 >= best_t:
                continue

            r_base = ray_cyl_y(ox, oy, oz, dx, dy, dz, lx, lz, 0.22, Y_SW, 1.15, best_t, True)
            if r_base is not None:
                best_t = r_base[0]
                if shadow_only:
                    return best_t
                best_info = (best_t, (r_base[1], r_base[2], r_base[3]), 0.18, 0.30, 0.0, 1.0, False)

            r_pole = ray_cyl_y(ox, oy, oz, dx, dy, dz, lx, lz, 0.085, 1.15, 4.15, best_t, True)
            if r_pole is not None:
                best_t = r_pole[0]
                if shadow_only:
                    return best_t
                best_info = (best_t, (r_pole[1], r_pole[2], r_pole[3]), 0.16, 0.32, 0.0, 1.0, False)

            r_gl = ray_box(ox, oy, oz, idx, idy, idz, lx - 0.24, 4.15, lz - 0.24, lx + 0.24, 4.78, lz + 0.24, best_t)
            if r_gl is not None:
                best_t = r_gl[0]
                if shadow_only:
                    return best_t
                best_info = (best_t, (r_gl[1], r_gl[2], r_gl[3]), 0.0, 0.0, 1.0, 1.0, True)

            r_cap = ray_box(ox, oy, oz, idx, idy, idz, lx - 0.32, 4.78, lz - 0.32, lx + 0.32, 5.02, lz + 0.32, best_t)
            if r_cap is not None:
                best_t = r_cap[0]
                if shadow_only:
                    return best_t
                best_info = (best_t, (r_cap[1], r_cap[2], r_cap[3]), 0.14, 0.30, 0.0, 1.0, False)

        return best_info

    def shadow_factor(self, hx, hy, hz, nx, ny, nz):
        ox = hx + nx * 0.04
        oy = hy + ny * 0.04
        oz = hz + nz * 0.04
        if self.intersect_building(ox, oy, oz, MOON_DIR[0], MOON_DIR[1], MOON_DIR[2], 90.0, True) is not None:
            return 0.26
        idx = 1.0 / MOON_DIR[0] if abs(MOON_DIR[0]) > 1e-12 else 1e30
        idy = 1.0 / MOON_DIR[1] if abs(MOON_DIR[1]) > 1e-12 else 1e30
        idz = 1.0 / MOON_DIR[2] if abs(MOON_DIR[2]) > 1e-12 else 1e30
        if self.intersect_props(ox, oy, oz, MOON_DIR[0], MOON_DIR[1], MOON_DIR[2], idx, idy, idz, 45.0, True) is not None:
            return 0.32
        if self.intersect_lamps(ox, oy, oz, MOON_DIR[0], MOON_DIR[1], MOON_DIR[2], 40.0, True) is not None:
            return 0.38
        return 1.0

    def lamp_light_boost(self, hx, hy, hz, nx, ny, nz):
        """Varmt punktlys fra alle 12 gatelykter og portlyktene i nattmodus."""
        boost = 0.0
        for lx, lz in self.lamps:
            vx = lx - hx
            vz = lz - hz
            if abs(vx) > 16.5 or abs(vz) > 16.5:
                continue
            vy = 4.45 - hy
            d2 = vx * vx + vy * vy + vz * vz
            if d2 < 270.0:
                d = math.sqrt(d2)
                ndotl = max(0.0, (vx * nx + vy * ny + vz * nz) / d)
                boost += (25.0 * ndotl) / (d2 + 7.5)
        for sx in (-2.58, 2.58):
            vx = sx - hx
            vz = -7.74 - hz
            if abs(vx) < 10.0 and abs(vz) < 10.0:
                vy = 3.25 - hy
                d2 = vx * vx + vy * vy + vz * vz
                if d2 < 95.0:
                    d = math.sqrt(d2)
                    ndotl = max(0.0, (vx * nx + vy * ny + vz * nz) / d)
                    boost += (8.5 * ndotl) / (d2 + 3.0)
        return boost

    def trace_ray_with_depth(self, ox, oy, oz, dx, dy, dz):
        """Returnerer (lysstyrke [0..1], ray_t) for nattscenen."""
        max_t = 190.0
        best_t = max_t
        hit_info = None

        b_hit = self.intersect_building(ox, oy, oz, dx, dy, dz, best_t, False)
        if b_hit is not None:
            best_t = b_hit[0]
            hit_info = b_hit

        idx = 1.0 / dx if abs(dx) > 1e-12 else 1e30
        idy = 1.0 / dy if abs(dy) > 1e-12 else 1e30
        idz = 1.0 / dz if abs(dz) > 1e-12 else 1e30

        p_hit = self.intersect_props(ox, oy, oz, dx, dy, dz, idx, idy, idz, best_t, False)
        if p_hit is not None:
            best_t = p_hit[0]
            hit_info = p_hit

        l_hit = self.intersect_lamps(ox, oy, oz, dx, dy, dz, best_t, False)
        if l_hit is not None:
            best_t = l_hit[0]
            hit_info = l_hit

        sw = self.sidewalk_box
        sw_hit = ray_box(ox, oy, oz, idx, idy, idz, sw[0], sw[1], sw[2], sw[3], sw[4], sw[5], best_t)
        if sw_hit is not None:
            best_t = sw_hit[0]
            hx = ox + best_t * dx
            hz = oz + best_t * dz
            if sw_hit[2] > 0.5:
                gx = abs((hx * 0.78) - round(hx * 0.78))
                gz = abs((hz * 0.78) - round(hz * 0.78))
                joint = -0.10 if (gx < 0.04 or gz < 0.04) else 0.0
                tile_v = 0.03 * math.sin(math.floor(hx * 0.78) * 19.0 + math.floor(hz * 0.78) * 37.0)
                alb = clamp01(0.62 + joint + tile_v)
            else:
                alb = 0.44
            hit_info = (best_t, (sw_hit[1], sw_hit[2], sw_hit[3]), alb, 0.05, 0.0, 1.0, False)

        for x0, y0, z0, x1, y1, z1, nalb in self.neighbors:
            nh = ray_box(ox, oy, oz, idx, idy, idz, x0, y0, z0, x1, y1, z1, best_t)
            if nh is not None:
                best_t = nh[0]
                hx = ox + best_t * dx
                hy = oy + best_t * dy
                hz = oz + best_t * dz
                u_n = hx if abs(nh[3]) > 0.5 else hz
                in_win = (
                    hy > 1.8 and hy < y1 - 1.2
                    and abs(((u_n * 0.34) - math.floor(u_n * 0.34)) - 0.5) < 0.22
                    and abs(((hy * 0.30) - math.floor(hy * 0.30)) - 0.5) < 0.28
                )
                if in_win:
                    lit_n = hash2(math.floor(u_n * 0.34), math.floor(hy * 0.30)) < 0.44
                    em = 0.62 if lit_n else 0.0
                    hit_info = (best_t, (nh[1], nh[2], nh[3]), 0.14, 0.10, em, 1.0, lit_n)
                else:
                    hit_info = (best_t, (nh[1], nh[2], nh[3]), nalb, 0.02, 0.0, 1.0, False)

        if dy < -1e-6 and oy > 0.0:
            tg = -oy / dy
            if 0.0 < tg < best_t:
                best_t = tg
                gx = ox + tg * dx
                gz = oz + tg * dz
                cobble = 0.03 * math.sin(gx * 2.4) * math.cos(gz * 2.4)
                alb = 0.26 + cobble
                # Stiplede veimerker langs alle fire gater
                on_dash_z = (abs(gz + 16.5) < 0.16 or abs(gz - 16.5) < 0.16) and abs(((gx * 0.18) - math.floor(gx * 0.18)) - 0.5) < 0.24
                on_dash_x = (abs(gx + 20.5) < 0.16 or abs(gx - 20.5) < 0.16) and abs(((gz * 0.18) - math.floor(gz * 0.18)) - 0.5) < 0.24
                if on_dash_z or on_dash_x:
                    alb = 0.70
                hit_info = (best_t, (0.0, 1.0, 0.0), clamp01(alb), 0.10, 0.0, 1.0, False)

        if hit_info is None:
            return self.sky_luminance(dx, dy, dz), max_t

        t_hit, wn, albedo, spec_k, emissive, vis_local, direct = hit_info
        hx = ox + t_hit * dx
        hy = oy + t_hit * dy
        hz = oz + t_hit * dz

        if direct:
            lum = emissive
        else:
            nx, ny, nz = wn
            ndotl = max(0.0, nx * MOON_DIR[0] + ny * MOON_DIR[1] + nz * MOON_DIR[2])
            if ndotl > 0.0 and vis_local > 0.5 and t_hit < 115.0:
                sh = self.shadow_factor(hx, hy, hz, nx, ny, nz)
            else:
                sh = vis_local if ndotl > 0.0 else 0.0

            # Dyp nattbelysning: maanelys + varmt spill fra gatelykter
            amb = 0.12 + 0.06 * max(0.0, ny)
            lamp_glow = self.lamp_light_boost(hx, hy, hz, nx, ny, nz)
            lum = albedo * (amb + 0.30 * ndotl * sh + lamp_glow)

            if spec_k > 0.0 and ndotl > 0.0 and sh > 0.4:
                hxv = MOON_DIR[0] - dx
                hyv = MOON_DIR[1] - dy
                hzv = MOON_DIR[2] - dz
                hl = 1.0 / math.sqrt(hxv * hxv + hyv * hyv + hzv * hzv)
                sp = max(0.0, (nx * hxv + ny * hyv + nz * hzv) * hl)
                lum += spec_k * 0.65 * (sp ** 18)

            lum += emissive

        # Mork, atmosfaerisk nattdis mot horisonten
        fog_amt = 1.0 - math.exp(-t_hit * 0.0072)
        haze = 0.11
        return clamp01(lum * (1.0 - fog_amt) + haze * fog_amt), t_hit
