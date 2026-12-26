"""3D-fysikk, kollisjon mot bygning/objekter/NPC-er, gange, lop og hopping."""

import math
from .scene import WORLD_MAX_X, WORLD_MAX_Z, WORLD_MIN_X, WORLD_MIN_Z, Y_SW


class DustPuff:
    """Liten 3D-stovsky ved avsats og landing etter hopp."""

    __slots__ = ("x", "y", "z", "vx", "vy", "vz", "life", "max_life", "radius")

    def __init__(self, x, y, z, vx, vy, vz, life=0.38, radius=0.16):
        self.x = x
        self.y = y
        self.z = z
        self.vx = vx
        self.vy = vy
        self.vz = vz
        self.life = life
        self.max_life = life
        self.radius = radius


class PlayerPhysics:
    """Styrer figurens 3D-posisjon, kollisjon, plattform-landing og hoppfysikk."""

    RADIUS = 0.34
    HEIGHT = 2.15
    STEP_HEIGHT = 0.26
    GRAVITY = -23.5
    JUMP_SPEED = 9.2
    WALK_SPEED = 5.6
    SPRINT_SPEED = 8.6
    ACCEL_GROUND = 42.0
    ACCEL_AIR = 18.0
    FRICTION_GROUND = 16.0
    COYOTE_TIME = 0.11
    JUMP_BUFFER_TIME = 0.12

    def __init__(self, colliders):
        self.colliders = colliders
        self.style = {
            "coat_alb": 0.24,
            "pants_alb": 0.15,
            "scarf_alb": 0.96,
            "hat_alb": 0.28,
            "has_brim": True,
            "has_pack": True,
            "height_scale": 1.0,
            "is_player": True,
        }
        self.reset()

    def reset(self):
        self.x = 0.0
        self.y = Y_SW
        self.z = -10.8
        self.vx = 0.0
        self.vy = 0.0
        self.vz = 0.0
        self.facing_x = 0.35
        self.facing_z = -0.94
        self.on_ground = True
        self.ground_y = Y_SW
        self.coyote_timer = 0.0
        self.jump_buffer = 0.0
        self.walk_phase = 0.0
        self.idle_time = 0.0
        self.squash = 1.0
        self.jump_count = 0
        self.dust = []

    def request_jump(self):
        self.jump_buffer = self.JUMP_BUFFER_TIME

    def _spawn_dust(self, count=5, strength=1.0):
        for i in range(count):
            ang = (i / max(1, count)) * (2.0 * math.pi) + self.idle_time * 3.1
            spd = (0.7 + 0.5 * ((i * 37) % 5) / 4.0) * strength
            self.dust.append(
                DustPuff(
                    self.x + math.cos(ang) * 0.22,
                    self.y + 0.08,
                    self.z + math.sin(ang) * 0.22,
                    math.cos(ang) * spd,
                    0.55 * strength,
                    math.sin(ang) * spd,
                    life=0.34,
                    radius=0.14 + 0.04 * (i % 2),
                )
            )

    def support_height_under(self, x, z, max_y):
        best_y = 0.0
        r = self.RADIUS * 0.92
        for x0, y0, z0, x1, y1, z1 in self.colliders:
            if y1 <= max_y + 1e-4 and (x + r > x0) and (x - r < x1) and (z + r > z0) and (z - r < z1):
                if y1 > best_y:
                    best_y = y1
        return best_y

    def _resolve_horizontal(self, nx, nz, npcs=()):
        r = self.RADIUS
        nx = max(WORLD_MIN_X, min(WORLD_MAX_X, nx))
        nz = max(WORLD_MIN_Z, min(WORLD_MAX_Z, nz))

        foot_y = self.y
        step_up_y = foot_y

        for _ in range(2):
            for x0, y0, z0, x1, y1, z1 in self.colliders:
                if foot_y >= y1 - 1e-3 or (foot_y + self.HEIGHT) <= y0 + 1e-3:
                    continue
                if (nx + r > x0) and (nx - r < x1) and (nz + r > z0) and (nz - r < z1):
                    if self.on_ground and (y1 - foot_y) <= self.STEP_HEIGHT:
                        if y1 > step_up_y:
                            step_up_y = y1
                        continue

                    pen_left = (nx + r) - x0
                    pen_right = x1 - (nx - r)
                    pen_front = (nz + r) - z0
                    pen_back = z1 - (nz - r)
                    m = min(pen_left, pen_right, pen_front, pen_back)
                    if m == pen_left:
                        nx = x0 - r
                        if self.vx > 0.0:
                            self.vx = 0.0
                    elif m == pen_right:
                        nx = x1 + r
                        if self.vx < 0.0:
                            self.vx = 0.0
                    elif m == pen_front:
                        nz = z0 - r
                        if self.vz > 0.0:
                            self.vz = 0.0
                    else:
                        nz = z1 + r
                        if self.vz < 0.0:
                            self.vz = 0.0

            # Myk kollisjon mot folk som gaar rundt (hvis man ikke hopper over dem)
            for npc in npcs:
                if foot_y < npc.y + npc.HEIGHT - 0.15 and (foot_y + self.HEIGHT) > npc.y + 0.15:
                    dx = nx - npc.x
                    dz = nz - npc.z
                    d = math.hypot(dx, dz)
                    min_d = r + npc.RADIUS + 0.04
                    if 1e-5 < d < min_d:
                        push = min_d - d
                        nx += (dx / d) * push
                        nz += (dz / d) * push

        nx = max(WORLD_MIN_X, min(WORLD_MAX_X, nx))
        nz = max(WORLD_MIN_Z, min(WORLD_MAX_Z, nz))
        return nx, nz, step_up_y

    def step(self, dt, move_right, move_fwd, sprint, jump_held, cam_right, cam_fwd, npcs=()):
        dt = min(0.05, max(0.001, dt))
        self.idle_time += dt

        if self.dust:
            alive = []
            for p in self.dust:
                p.life -= dt
                if p.life > 0.0:
                    p.x += p.vx * dt
                    p.y += p.vy * dt
                    p.z += p.vz * dt
                    p.vy -= 1.8 * dt
                    p.radius += 0.25 * dt
                    alive.append(p)
            self.dust = alive

        self.squash += (1.0 - self.squash) * min(1.0, dt * 11.0)

        rx, rz = cam_right[0], cam_right[2]
        rl = math.hypot(rx, rz) or 1.0
        rx, rz = rx / rl, rz / rl

        fx, fz = cam_fwd[0], cam_fwd[2]
        fl = math.hypot(fx, fz) or 1.0
        fx, fz = fx / fl, fz / fl

        dir_x = rx * move_right + fx * move_fwd
        dir_z = rz * move_right + fz * move_fwd
        dlen = math.hypot(dir_x, dir_z)
        if dlen > 1e-5:
            dir_x /= dlen
            dir_z /= dlen
            blend = min(1.0, dt * 14.0)
            self.facing_x += (dir_x - self.facing_x) * blend
            self.facing_z += (dir_z - self.facing_z) * blend
            fl2 = math.hypot(self.facing_x, self.facing_z) or 1.0
            self.facing_x /= fl2
            self.facing_z /= fl2

        max_spd = self.SPRINT_SPEED if sprint else self.WALK_SPEED
        target_vx = dir_x * max_spd
        target_vz = dir_z * max_spd

        if self.on_ground:
            if dlen > 1e-5:
                accel = self.ACCEL_GROUND * dt
                self.vx += max(-accel, min(accel, target_vx - self.vx))
                self.vz += max(-accel, min(accel, target_vz - self.vz))
            else:
                drag = math.exp(-self.FRICTION_GROUND * dt)
                self.vx *= drag
                self.vz *= drag
                if abs(self.vx) < 0.02:
                    self.vx = 0.0
                if abs(self.vz) < 0.02:
                    self.vz = 0.0
        else:
            if dlen > 1e-5:
                accel = self.ACCEL_AIR * dt
                self.vx += max(-accel, min(accel, target_vx - self.vx))
                self.vz += max(-accel, min(accel, target_vz - self.vz))
            else:
                air_drag = math.exp(-3.2 * dt)
                self.vx *= air_drag
                self.vz *= air_drag

        if self.on_ground:
            self.coyote_timer = self.COYOTE_TIME
        else:
            self.coyote_timer = max(0.0, self.coyote_timer - dt)

        if self.jump_buffer > 0.0:
            self.jump_buffer = max(0.0, self.jump_buffer - dt)
            if self.coyote_timer > 0.0:
                self.vy = self.JUMP_SPEED + (0.65 if sprint else 0.0)
                self.on_ground = False
                self.coyote_timer = 0.0
                self.jump_buffer = 0.0
                self.squash = 1.24
                self.jump_count += 1
                self._spawn_dust(count=5, strength=1.1)

        if not jump_held and self.vy > 3.2:
            self.vy *= math.exp(-9.5 * dt)

        new_x, new_z, stepped_y = self._resolve_horizontal(
            self.x + self.vx * dt,
            self.z + self.vz * dt,
            npcs=npcs,
        )
        self.x = new_x
        self.z = new_z
        if stepped_y > self.y and self.on_ground:
            self.y = stepped_y

        prev_y = self.y
        self.vy += self.GRAVITY * dt
        new_y = prev_y + self.vy * dt

        if self.vy > 0.0:
            r = self.RADIUS * 0.9
            for x0, y0, z0, x1, y1, z1 in self.colliders:
                if (self.x + r > x0) and (self.x - r < x1) and (self.z + r > z0) and (self.z - r < z1):
                    if prev_y + self.HEIGHT <= y0 + 0.05 and new_y + self.HEIGHT > y0:
                        new_y = y0 - self.HEIGHT
                        self.vy = 0.0

        support_y = self.support_height_under(self.x, self.z, prev_y + 0.06)
        was_airborne = not self.on_ground

        if new_y <= support_y:
            impact = -self.vy
            self.y = support_y
            self.vy = 0.0
            self.on_ground = True
            if was_airborne and impact > 4.2:
                self.squash = max(0.76, 1.0 - min(0.24, impact * 0.022))
                self._spawn_dust(count=6, strength=min(1.4, impact * 0.13))
        else:
            self.y = new_y
            self.on_ground = False

        self.ground_y = self.support_height_under(self.x, self.z, self.y + 0.05)

        horiz_spd = math.hypot(self.vx, self.vz)
        if self.on_ground and horiz_spd > 0.12:
            self.walk_phase += horiz_spd * dt * 2.5
        elif not self.on_ground:
            self.walk_phase += dt * 3.0
        else:
            self.walk_phase *= math.exp(-8.0 * dt)
