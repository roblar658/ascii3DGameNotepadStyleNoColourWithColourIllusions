"""Artikulert 3D ASCII-rendering for spiller og 4 NPC-er med eksakt Z-buffer og nattbelysning."""

import math
from .math3d import clamp01, ray_capsule, ray_sphere
from .scene import MOON_DIR


def project_point_to_grid(px, py, pz, cam, rows, cols, img_aspect):
    """Projiserer et 3D-punkt til (col, row, depth_fwd) med eksakt samme kamera som scenen."""
    ox, oy, oz = cam["origin"]
    fx, fy, fz = cam["fwd"]
    rx, ry, rz = cam["right"]
    ux, uy, uz = cam["up"]
    tan_y = cam["tan_y"]

    dx = px - ox
    dy = py - oy
    dz = pz - oz
    vz = dx * fx + dy * fy + dz * fz
    if vz <= 0.25:
        return None
    vx = dx * rx + dy * ry + dz * rz
    vy = dx * ux + dy * uy + dz * uz
    ndc_x = vx / vz
    ndc_y = vy / vz
    c = (ndc_x / (img_aspect * tan_y) + 1.0) * 0.5 * cols - 0.5
    r = (1.0 - ndc_y / tan_y) * 0.5 * rows - 0.5
    return c, r, vz


def build_actor_primitives(actor):
    """Bygger 3D-sfarer og kapsler for enten spilleren eller en vanlig NPC."""
    px, py, pz = actor.x, actor.y, actor.z
    fx, fz = actor.facing_x, actor.facing_z
    rx, rz = fz, -fx

    st = actor.style
    h_scale = st.get("height_scale", 1.0)
    coat_alb = st.get("coat_alb", 0.28)
    pants_alb = st.get("pants_alb", 0.16)
    scarf_alb = st.get("scarf_alb", 0.90)
    hat_alb = st.get("hat_alb", 0.24)
    has_brim = st.get("has_brim", True)
    has_pack = st.get("has_pack", False)
    is_player = st.get("is_player", False)

    speed = math.hypot(actor.vx, actor.vz)
    move_amt = clamp01(speed / 3.8)
    air = not actor.on_ground

    sy = actor.squash * h_scale
    sx = (1.0 / math.sqrt(max(0.55, actor.squash))) * (0.94 + 0.06 * h_scale)

    def pt(lx, ly, lz):
        wx = px + (lx * sx) * rx + (lz * sx) * fx
        wy = py + ly * sy
        wz = pz + (lx * sx) * rz + (lz * sx) * fz
        return wx, wy, wz

    if air:
        rising = actor.vy > -1.0
        leg_l_fwd = 0.28 if rising else 0.14
        leg_l_up = 0.22 if rising else 0.10
        leg_r_fwd = -0.22 if rising else -0.10
        leg_r_up = 0.08
        arm_l_fwd = -0.20
        arm_l_up = 0.05
        arm_r_fwd = 0.26
        arm_r_up = 0.58 if rising else 0.34
        bob = 0.0
        lean = 0.10 if rising else -0.05
    else:
        ph = actor.walk_phase
        sw = math.sin(ph) * move_amt
        leg_l_fwd = 0.34 * sw
        leg_r_fwd = -0.34 * sw
        leg_l_up = max(0.0, math.cos(ph)) * 0.11 * move_amt
        leg_r_up = max(0.0, -math.cos(ph)) * 0.11 * move_amt
        arm_l_fwd = -0.30 * sw
        arm_r_fwd = 0.30 * sw
        arm_l_up = 0.0
        arm_r_up = 0.0
        bob = abs(math.sin(ph)) * 0.055 * move_amt + 0.018 * math.sin(actor.idle_time * 2.4) * (1.0 - move_amt)
        lean = 0.06 * move_amt

    rim_boost = 0.42 if is_player else 0.28

    prims = []

    hip_y = 0.96 + bob
    hip_l = pt(-0.14, hip_y, 0.0)
    hip_r = pt(0.14, hip_y, 0.0)
    foot_l = pt(-0.15, 0.14 + leg_l_up, leg_l_fwd)
    foot_r = pt(0.15, 0.14 + leg_r_up, leg_r_fwd)
    toe_l = pt(-0.15, 0.12 + leg_l_up, leg_l_fwd + 0.15)
    toe_r = pt(0.15, 0.12 + leg_r_up, leg_r_fwd + 0.15)

    prims.append(("c", *hip_l, *foot_l, 0.112 * sx, pants_alb, 0.06, rim_boost))
    prims.append(("c", *hip_r, *foot_r, 0.112 * sx, pants_alb, 0.06, rim_boost))
    prims.append(("c", *foot_l, *toe_l, 0.108 * sx, 0.10, 0.22, rim_boost * 0.8))
    prims.append(("c", *foot_r, *toe_r, 0.108 * sx, 0.10, 0.22, rim_boost * 0.8))

    pelvis = pt(0.0, 0.96 + bob, 0.0)
    chest = pt(0.0, 1.52 + bob, lean)
    prims.append(("c", *pelvis, *chest, 0.232 * sx, coat_alb, 0.08, rim_boost))

    collar = pt(0.0, 1.66 + bob, lean + 0.03)
    prims.append(("s", *collar, 0.172 * sx, scarf_alb, 0.06, rim_boost * 0.6))

    sh_l = pt(-0.27, 1.54 + bob, lean)
    sh_r = pt(0.27, 1.54 + bob, lean)
    hand_l = pt(-0.34, 1.04 + bob + arm_l_up, lean + arm_l_fwd)
    hand_r = pt(0.34, 1.04 + bob + arm_r_up, lean + arm_r_fwd)

    prims.append(("c", *sh_l, *hand_l, 0.086 * sx, clamp01(coat_alb + 0.05), 0.08, rim_boost))
    prims.append(("c", *sh_r, *hand_r, 0.086 * sx, clamp01(coat_alb + 0.05), 0.08, rim_boost))
    prims.append(("s", *hand_l, 0.102 * sx, 0.90, 0.10, rim_boost * 0.5))
    prims.append(("s", *hand_r, 0.102 * sx, 0.90, 0.10, rim_boost * 0.5))

    head = pt(0.0, 1.88 + bob, lean + 0.03)
    cap = pt(0.0, 2.02 + bob, lean + 0.01)
    prims.append(("s", *head, 0.212 * sx, 0.82, 0.08, rim_boost * 0.6))
    prims.append(("s", *cap, 0.222 * sx, hat_alb, 0.16, rim_boost))
    if has_brim:
        brim_a = pt(-0.12, 1.98 + bob, lean + 0.20)
        brim_b = pt(0.12, 1.98 + bob, lean + 0.20)
        prims.append(("c", *brim_a, *brim_b, 0.064 * sx, max(0.10, hat_alb - 0.08), 0.18, rim_boost * 0.8))

    if has_pack:
        pack_a = pt(0.0, 1.24 + bob, lean - 0.22)
        pack_b = pt(0.0, 1.50 + bob, lean - 0.22)
        prims.append(("c", *pack_a, *pack_b, 0.148 * sx, 0.42, 0.06, rim_boost))

    center = (px, py + 1.12 * sy, pz)
    bound_radius = 1.26 * max(1.0, h_scale)
    return center, bound_radius, prims


def composite_actors_into_rows(
    actors,
    cam,
    rows,
    cols,
    img_aspect,
    world_lum,
    world_z,
    base_lines,
    ramp,
    scene=None,
):
    """Tegner spiller + alle synlige NPC-er med eksakt 3D Z-buffer mellom alle figurer og omgivelser."""
    ox, oy, oz = cam["origin"]
    fx, fy, fz = cam["fwd"]
    rx, ry, rz = cam["right"]
    ux, uy, uz = cam["up"]
    tan_y = cam["tan_y"]
    ramp_max = len(ramp) - 1
    moon_x, moon_y, moon_z = MOON_DIR

    inv_rows = 2.0 / rows
    inv_cols = 2.0 / cols
    sx_scale = img_aspect * tan_y
    half_rows = 0.5 * rows
    half_cols = 0.5 * cols
    inv_tan_y = 1.0 / tan_y
    inv_sx = 1.0 / sx_scale

    dirty_rows = {}
    cell_z = {}
    sqrt = math.sqrt
    exp = math.exp
    floor = math.floor
    ceil = math.ceil

    for actor in actors:
        center, bound_r, prims = build_actor_primitives(actor)

        # Rask 2D skjerm-bounding-box for kropp + skygge + stov
        pr_c = project_point_to_grid(center[0], center[1], center[2], cam, rows, cols, img_aspect)
        if pr_c is None:
            continue
        pc_c, pr_yc, vz_c = pr_c

        # Tight horisontal bredde (en staaende menneskefigur er mye smalere enn hoey!)
        body_rad_r = (bound_r / (vz_c * tan_y)) * half_rows + 1.5
        body_rad_c = (0.62 / (vz_c * sx_scale)) * half_cols + 2.0

        r_min = int(floor(pr_yc - body_rad_r))
        r_max = int(ceil(pr_yc + body_rad_r))
        c_min = int(floor(pc_c - body_rad_c))
        c_max = int(ceil(pc_c + body_rad_c))

        # Utvid for bakkeskygge og eventuelt hoppestov
        pr_s = project_point_to_grid(actor.x, actor.ground_y + 0.02, actor.z, cam, rows, cols, img_aspect)
        if pr_s is not None:
            pc_s, pr_ys, vz_s = pr_s
            sr_r = (0.36 / (vz_s * tan_y)) * half_rows + 1.5
            sr_c = (0.85 / (vz_s * sx_scale)) * half_cols + 2.0
            r_min = min(r_min, int(floor(pr_ys - sr_r)))
            r_max = max(r_max, int(ceil(pr_ys + sr_r)))
            c_min = min(c_min, int(floor(pc_s - sr_c)))
            c_max = max(c_max, int(ceil(pc_s + sr_c)))

        dust_list = getattr(actor, "dust", ())
        for p in dust_list:
            pr_d = project_point_to_grid(p.x, p.y, p.z, cam, rows, cols, img_aspect)
            if pr_d is not None:
                pc_d, pr_yd, vz_d = pr_d
                dr_r = ((p.radius + 0.08) / (vz_d * tan_y)) * half_rows + 1.5
                dr_c = ((p.radius + 0.08) / (vz_d * sx_scale)) * half_cols + 1.5
                r_min = min(r_min, int(floor(pr_yd - dr_r)))
                r_max = max(r_max, int(ceil(pr_yd + dr_r)))
                c_min = min(c_min, int(floor(pc_d - dr_c)))
                c_max = max(c_max, int(ceil(pc_d + dr_c)))

        r_min = max(0, r_min)
        r_max = min(rows - 1, r_max)
        c_min = max(0, c_min)
        c_max = min(cols - 1, c_max)
        if r_min > r_max or c_min > c_max:
            continue

        # Tidlig avvisning av skuespillere som er 100% gjemt bak bygningen (f.eks. Henrik paa baksiden)
        cx_b, cy_b, cz_b = center
        dist_center = sqrt((cx_b - ox) ** 2 + (cy_b - oy) ** 2 + (cz_b - oz) ** 2)
        min_possible_t = dist_center - bound_r - 0.4
        any_visible = False
        step_r = max(1, (r_max - r_min) // 4)
        step_c = max(1, (c_max - c_min) // 4)
        for rr in range(r_min, r_max + 1, step_r):
            roff = rr * cols
            for cc in range(c_min, c_max + 1, step_c):
                if world_z[roff + cc] > min_possible_t:
                    any_visible = True
                    break
            if any_visible:
                break
        if not any_visible:
            continue

        # Forhaandsberegn naerliggende gatelykt-bidrag ved aktorens posisjon (raskere enn per piksel)
        if scene is not None:
            near_lamps = [
                (lx, 4.45, lz, 25.0, 7.5)
                for lx, lz in scene.lamps
                if abs(lx - cx_b) < 17.5 and abs(lz - cz_b) < 17.5
            ]
            for sx_l in (-2.58, 2.58):
                if abs(sx_l - cx_b) < 11.0 and abs(-7.74 - cz_b) < 11.0:
                    near_lamps.append((sx_l, 3.25, -7.74, 8.5, 3.0))
        else:
            near_lamps = ()

        jump_h = max(0.0, actor.y - actor.ground_y)
        shadow_r = 0.54 + 0.14 * min(2.2, jump_h)
        shadow_inv_r2 = 1.0 / (shadow_r * shadow_r)
        shadow_strength = 0.62 * exp(-jump_h * 0.42)
        shadow_y = actor.ground_y + 0.015

        b_ocx, b_ocy, b_ocz = ox - cx_b, oy - cy_b, oz - cz_b
        b_c = b_ocx * b_ocx + b_ocy * b_ocy + b_ocz * b_ocz - (bound_r * bound_r)

        for r in range(r_min, r_max + 1):
            row_off = r * cols
            ndc_y = (1.0 - (r + 0.5) * inv_rows) * tan_y
            base_dx = fx + ndc_y * ux
            base_dy = fy + ndc_y * uy
            base_dz = fz + ndc_y * uz
            row_buf = dirty_rows.get(r)

            for c in range(c_min, c_max + 1):
                idx_cell = row_off + c
                bg_z = world_z[idx_cell]
                cur_z = cell_z.get(idx_cell, bg_z)
                if cur_z <= min_possible_t:
                    continue

                ndc_x = ((c + 0.5) * inv_cols - 1.0) * sx_scale
                dx = base_dx + ndc_x * rx
                dy = base_dy + ndc_x * ry
                dz = base_dz + ndc_x * rz
                inv_d = 1.0 / sqrt(dx * dx + dy * dy + dz * dz)
                dx *= inv_d
                dy *= inv_d
                dz *= inv_d

                best_t = cur_z
                hit_lum = -1.0
                wrote_z = False

                # 1. Bounding-sfare med eksakt t_near < best_t-avvisning
                b_b = b_ocx * dx + b_ocy * dy + b_ocz * dz
                b_disc = b_b * b_b - b_c
                if b_disc >= 0.0 and (-b_b - sqrt(b_disc)) < best_t:
                    best_n = None
                    best_mat = None
                    for prim in prims:
                        if prim[0] == "s":
                            res = ray_sphere(ox, oy, oz, dx, dy, dz, prim[1], prim[2], prim[3], prim[4], best_t)
                            if res is not None:
                                best_t = res[0]
                                best_n = (res[1], res[2], res[3])
                                best_mat = (prim[5], prim[6], prim[7])
                        else:
                            res = ray_capsule(
                                ox, oy, oz, dx, dy, dz,
                                prim[1], prim[2], prim[3], prim[4], prim[5], prim[6], prim[7],
                                best_t,
                            )
                            if res is not None:
                                best_t = res[0]
                                best_n = (res[1], res[2], res[3])
                                best_mat = (prim[8], prim[9], prim[10])

                    if best_n is not None:
                        nx, ny, nz = best_n
                        alb, spec_k, rim_k = best_mat
                        ndotl = max(0.0, nx * moon_x + ny * moon_y + nz * moon_z)
                        hx = ox + best_t * dx
                        hy = oy + best_t * dy
                        hz = oz + best_t * dz

                        boost = 0.0
                        for lx, ly, lz, lpow, lsoft in near_lamps:
                            vx = lx - hx
                            vy = ly - hy
                            vz = lz - hz
                            d2 = vx * vx + vy * vy + vz * vz
                            if d2 < 270.0:
                                d_l = sqrt(d2)
                                ndl = (vx * nx + vy * ny + vz * nz) / d_l
                                if ndl > 0.0:
                                    boost += (lpow * ndl) / (d2 + lsoft)

                        lum = alb * (0.20 + 0.38 * ndotl + boost * 1.25)

                        if spec_k > 0.0 and ndotl > 0.0:
                            hxv = moon_x - dx
                            hyv = moon_y - dy
                            hzv = moon_z - dz
                            hl = 1.0 / sqrt(hxv * hxv + hyv * hyv + hzv * hzv)
                            sp = max(0.0, (nx * hxv + ny * hyv + nz * hzv) * hl)
                            lum += spec_k * 0.70 * (sp ** 16)

                        grazing = max(0.0, 1.0 - abs(nx * dx + ny * dy + nz * dz))
                        lum += 0.28 * rim_k * (grazing * grazing)

                        fog_amt = 1.0 - exp(-best_t * 0.0072)
                        hit_lum = clamp01(lum * (1.0 - fog_amt) + 0.11 * fog_amt)
                        wrote_z = True

                # 2. Stovpartikler fra hopp/landing
                if hit_lum < 0.0 and dust_list:
                    for p in dust_list:
                        res = ray_sphere(ox, oy, oz, dx, dy, dz, p.x, p.y, p.z, p.radius, best_t)
                        if res is not None:
                            alpha = clamp01(p.life / p.max_life) * 0.55
                            bg_lum = world_lum[idx_cell] / 255.0
                            hit_lum = bg_lum * (1.0 - alpha) + 0.52 * alpha
                            best_t = res[0]
                            wrote_z = True
                            break

                # 3. Myk bakkeskygge
                if hit_lum < 0.0 and idx_cell not in cell_z and dy < -1e-5:
                    ts = (shadow_y - oy) / dy
                    if 0.0 < ts < bg_z + 0.45 and abs(ts - bg_z) < 0.65:
                        sx_p = ox + ts * dx - actor.x
                        sz_p = oz + ts * dz - actor.z
                        d2 = (sx_p * sx_p + sz_p * sz_p) * shadow_inv_r2
                        if d2 < 1.0:
                            att = 1.0 - shadow_strength * ((1.0 - d2) ** 1.5)
                            bg_lum = world_lum[idx_cell] / 255.0
                            hit_lum = clamp01(bg_lum * att)

                if hit_lum >= 0.0:
                    if row_buf is None:
                        row_buf = list(base_lines[r])
                        dirty_rows[r] = row_buf
                    if wrote_z:
                        cell_z[idx_cell] = best_t
                    ci = int(hit_lum * ramp_max + 0.5)
                    if ci < 0:
                        ci = 0
                    elif ci > ramp_max:
                        ci = ramp_max
                    row_buf[c] = ramp[ci]

    return {r: "".join(buf) for r, buf in dirty_rows.items()}
