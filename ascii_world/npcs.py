"""4 vanlige innbyggere (NPC-er) som spaserer i nattgaten, stopper opp og snakker."""

import math
import random
from .scene import WORLD_MAX_X, WORLD_MAX_Z, WORLD_MIN_X, WORLD_MIN_Z, Y_SW

# Eksakt 20 predefinerte setninger som velges tilfeldig i snakkeboblene
NPC_SENTENCES = (
    "Fin og stille natt ute i gatene, ikke sant?",
    "Har du lagt merke til hvor tydelig klokken paa taket lyser i moerket?",
    "Jeg gaar alltid en kveldstur rundt kvartalet for aa klarne hodet.",
    "Pass paa benkene langs fortauet, noen av dem er litt glatte i natt.",
    "Det brenner fortsatt lys i nesten halve fjerde etasje der oppe.",
    "Gatelyktene kaster lange skygger over brosteinen paa denne tiden.",
    "Har du proevd aa gaa rundt hjoernet til sidegaten? Helt rolig der borte.",
    "Bussen min gikk for ti minutter siden, saa naa tar jeg beina fatt.",
    "Jeg synes natteluften er mye friskere enn midt paa dagen.",
    "Huset her maa vaere godt over hundre aar gammelt, bare se paa balkongene.",
    "Hei! Du skremte meg nesten litt der du kom hoppende forbi.",
    "Paa baksiden av bygget er det stille som i en liten landsby.",
    "Lurer paa hvem som fortsatt er oppe og leser bak gardinene der inne.",
    "Noen har satt igjen trekasser ved muren igjen, sikkert flyttefolk.",
    "Det er noe eget med lyden av skritt mot fortausheller sent paa kvelden.",
    "Hvis du gaar forbi hjoernet kommer du rett ut i den andre gaten.",
    "Stjernene glimter faktisk litt gjennom skydekket i kveld.",
    "Jeg skulle bare ut og hente frisk luft i fem minutter, men ble gaaende.",
    "Husk aa nyte utsikten opp mot mansardtaket foer du gaar videre.",
    "God natt! Haaper du faar en fin runde rundt hele kvartalet.",
)

assert len(NPC_SENTENCES) == 20


class CitizenNPC:
    """En vanlig person i 3D-verdenen som spaserer langs rute, stopper naer spilleren og snakker."""

    RADIUS = 0.34
    HEIGHT = 2.08
    STOP_DIST = 2.95         # Avstand hvor personen stopper opp og snur seg mot spilleren
    RESUME_DIST = 3.75       # Avstand hvor personen gjenopptar spaserturen
    TALK_DIST = 3.25         # Maks avstand for aa starte samtale med [E]

    def __init__(self, name, waypoints, speed, style, rng=None):
        self.name = name
        self.waypoints = list(waypoints)
        self.speed = speed
        self.style = dict(style)
        self.rng = rng or random.Random()

        self.wp_idx = 1 % len(self.waypoints)
        self.x, self.z = self.waypoints[0]
        self.y = Y_SW
        self.ground_y = Y_SW
        self.vx = 0.0
        self.vz = 0.0
        self.vy = 0.0
        self.facing_x = 0.0
        self.facing_z = -1.0
        self.on_ground = True
        self.squash = 1.0
        self.walk_phase = self.rng.uniform(0.0, 6.28)
        self.idle_time = self.rng.uniform(0.0, 10.0)
        self.pause_timer = 0.0
        self.stopped_for_player = False
        self.dust = []

        # Snakkeboble-tilstand
        self.speech_text = ""
        self.speech_timer = 0.0
        self.last_sentence_idx = -1

    def speak_random(self):
        """Velger en tilfeldig av de 20 predefinerte setningene og aapner snakkeboble."""
        choices = [i for i in range(len(NPC_SENTENCES)) if i != self.last_sentence_idx]
        idx = self.rng.choice(choices)
        self.last_sentence_idx = idx
        self.speech_text = NPC_SENTENCES[idx]
        self.speech_timer = 6.5
        return self.speech_text

    def _support_y(self, colliders):
        best_y = 0.0
        r = self.RADIUS * 0.9
        for x0, y0, z0, x1, y1, z1 in colliders:
            if y1 <= self.y + 0.30 and (self.x + r > x0) and (self.x - r < x1) and (self.z + r > z0) and (self.z - r < z1):
                if y1 > best_y:
                    best_y = y1
        return best_y

    def _resolve_xy(self, nx, nz, colliders):
        r = self.RADIUS
        nx = max(WORLD_MIN_X + 0.6, min(WORLD_MAX_X - 0.6, nx))
        nz = max(WORLD_MIN_Z + 0.6, min(WORLD_MAX_Z - 0.6, nz))
        for x0, y0, z0, x1, y1, z1 in colliders:
            if self.y >= y1 - 0.28 or (self.y + self.HEIGHT) <= y0 + 0.02:
                continue
            if (nx + r > x0) and (nx - r < x1) and (nz + r > z0) and (nz - r < z1):
                pl = (nx + r) - x0
                pr = x1 - (nx - r)
                pf = (nz + r) - z0
                pb = z1 - (nz - r)
                m = min(pl, pr, pf, pb)
                if m == pl:
                    nx = x0 - r
                elif m == pr:
                    nx = x1 + r
                elif m == pf:
                    nz = z0 - r
                else:
                    nz = z1 + r
        return nx, nz

    def step(self, dt, player, other_npcs, colliders):
        dt = min(0.05, max(0.001, dt))
        self.idle_time += dt

        if self.speech_timer > 0.0:
            self.speech_timer = max(0.0, self.speech_timer - dt)
            if self.speech_timer <= 0.0:
                self.speech_text = ""

        dx_p = player.x - self.x
        dz_p = player.z - self.z
        dist_p = math.hypot(dx_p, dz_p)

        # Hysterese for aa stoppe opp naar spilleren er i naerheten
        if self.stopped_for_player:
            if dist_p > self.RESUME_DIST and self.speech_timer <= 0.0:
                self.stopped_for_player = False
        else:
            if dist_p <= self.STOP_DIST:
                self.stopped_for_player = True

        # Lukk snakkeboble hvis spilleren gaar langt unna
        if dist_p > 5.8 and self.speech_timer > 0.0:
            self.speech_timer = 0.0
            self.speech_text = ""

        if self.stopped_for_player:
            # Stopp helt og snu seg vennlig mot spilleren
            drag = math.exp(-14.0 * dt)
            self.vx *= drag
            self.vz *= drag
            if dist_p > 1e-4:
                tx = dx_p / dist_p
                tz = dz_p / dist_p
                blend = min(1.0, dt * 10.0)
                self.facing_x += (tx - self.facing_x) * blend
                self.facing_z += (tz - self.facing_z) * blend
                fl = math.hypot(self.facing_x, self.facing_z) or 1.0
                self.facing_x /= fl
                self.facing_z /= fl
            self.walk_phase *= math.exp(-9.0 * dt)
        else:
            if self.pause_timer > 0.0:
                self.pause_timer = max(0.0, self.pause_timer - dt)
                drag = math.exp(-12.0 * dt)
                self.vx *= drag
                self.vz *= drag
                self.walk_phase *= math.exp(-8.0 * dt)
            else:
                wx, wz = self.waypoints[self.wp_idx]
                to_x = wx - self.x
                to_z = wz - self.z
                d_wp = math.hypot(to_x, to_z)
                if d_wp < 0.55:
                    self.wp_idx = (self.wp_idx + 1) % len(self.waypoints)
                    # En liten naturlig kikkepause ved enkelte veipunkter
                    if self.rng.random() < 0.25:
                        self.pause_timer = self.rng.uniform(0.7, 1.8)
                else:
                    dir_x = to_x / d_wp
                    dir_z = to_z / d_wp

                    # Myk unnviking av andre fotgjengere
                    for other in other_npcs:
                        if other is self:
                            continue
                        ox = self.x - other.x
                        oz = self.z - other.z
                        od = math.hypot(ox, oz)
                        if 1e-4 < od < 1.35:
                            push = (1.35 - od) * 1.1
                            dir_x += (ox / od) * push
                            dir_z += (oz / od) * push
                    dl = math.hypot(dir_x, dir_z) or 1.0
                    dir_x /= dl
                    dir_z /= dl

                    target_vx = dir_x * self.speed
                    target_vz = dir_z * self.speed
                    accel = min(1.0, dt * 8.0)
                    self.vx += (target_vx - self.vx) * accel
                    self.vz += (target_vz - self.vz) * accel

                    blend = min(1.0, dt * 10.0)
                    self.facing_x += (dir_x - self.facing_x) * blend
                    self.facing_z += (dir_z - self.facing_z) * blend
                    fl = math.hypot(self.facing_x, self.facing_z) or 1.0
                    self.facing_x /= fl
                    self.facing_z /= fl

        nx, nz = self._resolve_xy(self.x + self.vx * dt, self.z + self.vz * dt, colliders)
        self.x = nx
        self.z = nz
        self.y = self._support_y(colliders)
        self.ground_y = self.y

        spd = math.hypot(self.vx, self.vz)
        if spd > 0.12:
            self.walk_phase += spd * dt * 2.7
        else:
            self.walk_phase *= math.exp(-8.0 * dt)


def create_default_npcs(seed=42):
    """Oppretter 4 vanlige folk som spaserer rundt hovedgaten og sidegatene."""
    rng = random.Random(seed)
    return [
        # 1. Ingrid: spaserer langs hovedgaten (Sor) i lys frakk og lue
        CitizenNPC(
            name="Ingrid",
            waypoints=[
                (-5.6, -13.6),
                (6.8, -13.6),
                (13.2, -13.8),
                (13.2, -15.6),
                (-10.5, -15.6),
                (-10.5, -13.6),
            ],
            speed=1.85,
            style={
                "coat_alb": 0.68,
                "pants_alb": 0.24,
                "scarf_alb": 0.90,
                "hat_alb": 0.34,
                "has_brim": False,
                "has_pack": False,
                "height_scale": 0.94,
            },
            rng=random.Random(rng.randint(1, 99999)),
        ),
        # 2. Ola: gaar en stor kveldstur fra hovedgaten og rundt vestsiden/baksiden
        CitizenNPC(
            name="Ola",
            waypoints=[
                (4.2, -10.1),
                (-2.5, -10.1),
                (-9.6, -9.9),
                (-15.2, -10.8),
                (-18.2, -4.5),
                (-18.2, 6.5),
                (-14.5, 13.6),
                (-18.2, 5.0),
                (-18.2, -9.0),
                (-11.8, -13.8),
                (4.2, -13.8),
            ],
            speed=2.05,
            style={
                "coat_alb": 0.30,
                "pants_alb": 0.18,
                "scarf_alb": 0.82,
                "hat_alb": 0.22,
                "has_brim": True,
                "has_pack": True,
                "height_scale": 1.04,
            },
            rng=random.Random(rng.randint(1, 99999)),
        ),
        # 3. Maja: spaserer mellom sorost-hjornet, ostgaten og bakgaten
        CitizenNPC(
            name="Maja",
            waypoints=[
                (11.6, -13.4),
                (18.2, -12.6),
                (18.2, -3.5),
                (18.2, 7.2),
                (15.2, 13.6),
                (3.5, 13.8),
                (14.8, 13.8),
                (18.2, 6.0),
                (18.2, -11.5),
                (8.5, -13.4),
            ],
            speed=1.95,
            style={
                "coat_alb": 0.56,
                "pants_alb": 0.20,
                "scarf_alb": 0.94,
                "hat_alb": 0.46,
                "has_brim": False,
                "has_pack": True,
                "height_scale": 0.96,
            },
            rng=random.Random(rng.randint(1, 99999)),
        ),
        # 4. Henrik: patruljerer bakgaten (Nord) og vestgaten
        CitizenNPC(
            name="Henrik",
            waypoints=[
                (-8.5, 13.8),
                (7.5, 13.8),
                (13.5, 13.8),
                (13.5, 15.6),
                (-12.5, 15.6),
                (-18.0, 12.2),
                (-18.0, -1.5),
                (-18.0, 12.2),
            ],
            speed=1.90,
            style={
                "coat_alb": 0.42,
                "pants_alb": 0.16,
                "scarf_alb": 0.78,
                "hat_alb": 0.16,
                "has_brim": True,
                "has_pack": False,
                "height_scale": 1.02,
            },
            rng=random.Random(rng.randint(1, 99999)),
        ),
    ]
