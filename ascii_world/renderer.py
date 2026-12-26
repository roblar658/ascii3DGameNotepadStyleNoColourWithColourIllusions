"""Raytracing-motor for nattlig 3D-verden med multikjerne-stotte og zlib disk-cache."""

from array import array
from concurrent.futures import ProcessPoolExecutor
import math
import os
import struct
import zlib

from .math3d import RAMP, RAMP_MAX
from .scene import NightCityScene, build_camera

CACHE_MAGIC = b"AWNT"
CACHE_VERSION = 3

_WORKER_SCENE = None


def _get_worker_scene():
    global _WORKER_SCENE
    if _WORKER_SCENE is None:
        _WORKER_SCENE = NightCityScene()
    return _WORKER_SCENE


def render_row_band(args):
    """Ren toppnivaa-funksjon for parallell raytracing paa alle OS."""
    r0, r1, rows, cols, img_aspect, cam = args
    scene = _get_worker_scene()

    ox, oy, oz = cam["origin"]
    fx, fy, fz = cam["fwd"]
    rx, ry, rz = cam["right"]
    ux, uy, uz = cam["up"]
    tan_y = cam["tan_y"]

    inv_rows = 2.0 / rows
    inv_cols = 2.0 / cols
    sx_scale = img_aspect * tan_y

    count = (r1 - r0) * cols
    lum_bytes = bytearray(count)
    z_vals = array("f", [0.0]) * count

    pos = 0
    for r in range(r0, r1):
        ndc_y = (1.0 - (r + 0.5) * inv_rows) * tan_y
        for c in range(cols):
            ndc_x = ((c + 0.5) * inv_cols - 1.0) * sx_scale
            dx = fx + ndc_x * rx + ndc_y * ux
            dy = fy + ndc_x * ry + ndc_y * uy
            dz = fz + ndc_x * rz + ndc_y * uz
            inv = 1.0 / math.sqrt(dx * dx + dy * dy + dz * dz)
            lum, depth = scene.trace_ray_with_depth(ox, oy, oz, dx * inv, dy * inv, dz * inv)
            li = int(lum * 255.0 + 0.5)
            if li < 0:
                li = 0
            elif li > 255:
                li = 255
            lum_bytes[pos] = li
            z_vals[pos] = depth
            pos += 1

    return r0, r1, bytes(lum_bytes), z_vals.tobytes()


def lum_bytes_to_lines(lum_bytes, rows, cols):
    """Konverterer lysstyrke (0..255) til ren 7-bits ASCII for mork nattbakgrunn."""
    lut = [RAMP[int((i / 255.0) * RAMP_MAX + 0.5)] for i in range(256)]
    lines = []
    for r in range(rows):
        off = r * cols
        lines.append("".join(lut[lum_bytes[off + c]] for c in range(cols)))
    return lines, RAMP


class WorldBuffer:
    """Lagrer ferdig raytracet natt-lysstyrke, 3D Z-buffer og ASCII-bakgrunnslinjer."""

    def __init__(self, rows, cols, img_aspect, zone_idx, cam, lum_bytes, z_array):
        self.rows = rows
        self.cols = cols
        self.img_aspect = img_aspect
        self.zone_idx = zone_idx
        self.cam = cam
        self.lum = lum_bytes
        self.zbuf = z_array
        self.base_lines, self.ramp = lum_bytes_to_lines(self.lum, self.rows, self.cols)


def _cache_path(cache_dir, rows, cols, img_aspect, zone_idx):
    aspect_key = int(round(img_aspect * 1000))
    fname = f"night_v{CACHE_VERSION}_z{zone_idx}_{cols}x{rows}_a{aspect_key}.bin"
    return os.path.join(cache_dir, fname)


def load_cached_world(cache_dir, rows, cols, img_aspect, zone_idx):
    if not cache_dir:
        return None
    path = _cache_path(cache_dir, rows, cols, img_aspect, zone_idx)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as f:
            raw = f.read()
        if len(raw) < 16 or raw[:4] != CACHE_MAGIC:
            return None
        ver, c_rows, c_cols = struct.unpack("<III", raw[4:16])
        if ver != CACHE_VERSION or c_rows != rows or c_cols != cols:
            return None
        payload = zlib.decompress(raw[16:])
        n = rows * cols
        if len(payload) != n + 4 * n:
            return None
        lum = bytearray(payload[:n])
        zbuf = array("f")
        zbuf.frombytes(payload[n:])
        cam = build_camera(zone_idx)
        return WorldBuffer(rows, cols, img_aspect, zone_idx, cam, lum, zbuf)
    except Exception:
        return None


def save_cached_world(cache_dir, world):
    if not cache_dir:
        return
    try:
        os.makedirs(cache_dir, exist_ok=True)
        path = _cache_path(cache_dir, world.rows, world.cols, world.img_aspect, world.zone_idx)
        header = CACHE_MAGIC + struct.pack("<III", CACHE_VERSION, world.rows, world.cols)
        payload = zlib.compress(bytes(world.lum) + world.zbuf.tobytes(), level=5)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(header)
            f.write(payload)
        os.replace(tmp, path)
    except Exception:
        pass


def bake_world(
    rows,
    cols,
    img_aspect,
    zone_idx=0,
    cache_dir=None,
    use_multiprocessing=True,
    max_workers=None,
    progress_cb=None,
):
    """Bygger (eller laster fra cache) ett kameraomrade i mork natt-modus."""
    cached = load_cached_world(cache_dir, rows, cols, img_aspect, zone_idx)
    if cached is not None:
        if progress_cb is not None:
            progress_cb(rows, rows, from_cache=True)
        return cached

    cam = build_camera(zone_idx)
    n = rows * cols
    lum = bytearray(n)
    zbuf = array("f", [0.0]) * n

    band_h = max(4, min(12, rows // 16))
    tasks = []
    for r0 in range(0, rows, band_h):
        r1 = min(rows, r0 + band_h)
        tasks.append((r0, r1, rows, cols, img_aspect, cam))

    done_rows = 0
    cpu_cnt = os.cpu_count() or 1
    ran_parallel = False

    if use_multiprocessing and cpu_cnt >= 2 and len(tasks) >= 4:
        workers = min(cpu_cnt, len(tasks), max_workers or 10)
        if workers >= 2:
            try:
                with ProcessPoolExecutor(max_workers=workers) as pool:
                    for r0, r1, lum_chunk, z_chunk in pool.map(render_row_band, tasks):
                        start = r0 * cols
                        end = r1 * cols
                        lum[start:end] = lum_chunk
                        z_part = array("f")
                        z_part.frombytes(z_chunk)
                        zbuf[start:end] = z_part
                        done_rows += (r1 - r0)
                        if progress_cb is not None:
                            progress_cb(done_rows, rows, from_cache=False)
                ran_parallel = True
            except Exception:
                ran_parallel = False

    if not ran_parallel:
        done_rows = 0
        for task in tasks:
            r0, r1, lum_chunk, z_chunk = render_row_band(task)
            start = r0 * cols
            end = r1 * cols
            lum[start:end] = lum_chunk
            z_part = array("f")
            z_part.frombytes(z_chunk)
            zbuf[start:end] = z_part
            done_rows += (r1 - r0)
            if progress_cb is not None:
                progress_cb(done_rows, rows, from_cache=False)

    world = WorldBuffer(rows, cols, img_aspect, zone_idx, cam, lum, zbuf)
    save_cached_world(cache_dir, world)
    return world
