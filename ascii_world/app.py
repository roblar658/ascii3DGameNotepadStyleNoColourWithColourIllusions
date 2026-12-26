"""Interaktivt Tkinter-vindu i mork natt-modus med 4 NPC-er, snakkebobler og automatisk kamerabytte."""

import math
import os
import textwrap
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

from .character import composite_actors_into_rows, project_point_to_grid
from .npcs import CitizenNPC, create_default_npcs
from .physics import PlayerPhysics
from .renderer import bake_world
from .scene import CAMERA_ZONES, NightCityScene, pick_camera_zone


def _merge_row_indices(indices):
    """Slår sammen nærliggende radindekser til få sammenhengende intervaller for rask tk.Text-oppdatering."""
    if not indices:
        return []
    s = sorted(indices)
    spans = []
    a = b = s[0]
    for idx in s[1:]:
        if idx <= b + 2:
            b = idx
        else:
            spans.append((a, b))
            a = b = idx
    spans.append((a, b))
    return spans


class AsciiNightWorldApp:
    """Kun mork natt-modus: realistisk mikroskopisk ASCII, 4 NPC-er, snakkebobler og auto-kamera."""

    BG_DARK = "#070a10"
    FG_LIGHT = "#e6edf7"
    BAR_BG = "#111621"
    ACCENT = "#ffd97d"

    def __init__(
        self,
        rows=152,
        font_px=3,
        use_cache=True,
        use_multiprocessing=True,
        img_aspect=1.68,
    ):
        self.rows = rows
        self.default_font_px = font_px
        self.font_px = font_px
        self.use_multiprocessing = use_multiprocessing
        self.img_aspect = img_aspect

        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.cache_dir = os.path.join(project_root, ".cache") if use_cache else None

        self.scene = NightCityScene()
        self.colliders = self.scene.get_walkable_boxes()
        self.player = PlayerPhysics(self.colliders)
        self.npcs = create_default_npcs()

        # Kamera- og sone-tilstand (4 tilknyttede kameraomrader)
        self.zone_idx = 0
        self.zone_worlds = {}   # zone_idx -> WorldBuffer
        self.world = None
        self.grid_cols = 0

        # Asynkron baking (aktiv sone + bakgrunns-forhandsbaking av nabo-soner)
        self.loading = False
        self.load_token = 0
        self.load_progress = (0, rows, False)
        self.load_error = None
        self.pending_world = None
        self.load_t0 = 0.0
        self.prebake_started = False
        self.zone_banner_timer = 0.0
        self.zone_banner_text = ""

        # Bevegelsesbasis-laas ved automatisk kamerabytte (unngaar retningsrykk over kanten)
        self.latched_cam_basis = None   # (cam_right, cam_fwd)
        self.latched_move_vec = None    # (move_right, move_fwd)

        # Interaksjon og snakkebobler
        self.nearest_npc = None
        self.active_speaker = None

        # Tastatur- og render-tilstand
        self.prev_dirty_rows = set()
        self.keys_down = set()
        self.release_timers = {}
        self.last_frame_t = time.perf_counter()
        self.fps_ema = 30.0
        self.closed = False

        self._build_ui()
        self._bind_events()

    def _build_ui(self):
        self.root = tk.Tk()
        self.root.title("3D Natt-ASCII: Bygard, 4 innbyggere, snakkebobler og auto-kamera")
        self.root.configure(bg=self.BG_DARK)

        families = set(tkfont.families(self.root))
        chosen_family = "Courier"
        for cand in ("Consolas", "DejaVu Sans Mono", "Liberation Mono", "Menlo", "Courier New"):
            if cand in families:
                chosen_family = cand
                break

        self.mono_font = tkfont.Font(root=self.root, family=chosen_family, size=-self.font_px)
        self.ui_font = tkfont.Font(root=self.root, family=chosen_family, size=9)
        self.bubble_font = tkfont.Font(root=self.root, family=chosen_family, size=9, weight="bold")
        self.prompt_font = tkfont.Font(root=self.root, family=chosen_family, size=9, weight="bold")

        # Topplinje (HUD)
        self.top_bar = tk.Frame(self.root, bg=self.BAR_BG, padx=8, pady=4)
        self.top_bar.pack(fill="x")

        self.status_var = tk.StringVar(value="Starter mork 3D ASCII-nattverden...")
        self.status_lbl = tk.Label(
            self.top_bar,
            textvariable=self.status_var,
            font=self.ui_font,
            bg=self.BAR_BG,
            fg=self.FG_LIGHT,
            anchor="w",
        )
        self.status_lbl.pack(side="left", fill="x", expand=True)

        # Hovedlerret i ren ASCII
        self.frame = tk.Frame(self.root, bg=self.BG_DARK)
        self.frame.pack(fill="both", expand=True)

        self.text = tk.Text(
            self.frame,
            font=self.mono_font,
            bg=self.BG_DARK,
            fg=self.FG_LIGHT,
            insertbackground=self.FG_LIGHT,
            wrap="none",
            padx=4,
            pady=4,
            spacing1=0,
            spacing2=0,
            spacing3=0,
            borderwidth=0,
            highlightthickness=0,
            cursor="arrow",
        )
        self.vscroll = tk.Scrollbar(self.frame, orient="vertical", command=self.text.yview)
        self.hscroll = tk.Scrollbar(self.frame, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=self.vscroll.set, xscrollcommand=self.hscroll.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        self.frame.grid_rowconfigure(0, weight=1)
        self.frame.grid_columnconfigure(0, weight=1)

        # Flytende interaksjonsmelding ([E] Snakk med <Navn>) rett over naermeste person
        self.prompt_lbl = tk.Label(
            self.text,
            text="",
            font=self.prompt_font,
            bg="#152033",
            fg=self.ACCENT,
            padx=8,
            pady=3,
            relief="solid",
            bd=1,
        )

        # Flytende snakkeboble i lesbar skrift over personen som snakker
        self.bubble_lbl = tk.Label(
            self.text,
            text="",
            font=self.bubble_font,
            bg="#f7f9fc",
            fg="#0b101a",
            padx=10,
            pady=6,
            justify="left",
            relief="solid",
            bd=2,
        )

        # Diskret sone-varsel oppe til hoyre ved automatisk kamerabytte
        self.zone_lbl = tk.Label(
            self.text,
            text="",
            font=self.prompt_font,
            bg="#141c2b",
            fg="#b9d4ff",
            padx=10,
            pady=4,
            relief="solid",
            bd=1,
        )

        # Bunntekst med kontroller
        self.bottom_bar = tk.Frame(self.root, bg=self.BAR_BG, padx=8, pady=3)
        self.bottom_bar.pack(fill="x")
        self.help_var = tk.StringVar(
            value=(
                "Styr: [WASD / Piler] gaa  |  [Mellomrom] hopp  |  [Shift] lop  |  "
                "[E] snakk med folk  |  Gaa ut over kanten for auto-kamerabytte  |  [+/-] skrift  |  [R] nullstill  |  [Esc] avslutt"
            )
        )
        self.help_lbl = tk.Label(
            self.bottom_bar,
            textvariable=self.help_var,
            font=self.ui_font,
            bg=self.BAR_BG,
            fg="#b8c4d9",
            anchor="w",
        )
        self.help_lbl.pack(side="left", fill="x", expand=True)

    def _measure_grid(self):
        char_w = max(1.0, self.mono_font.measure("M" * 120) / 120.0)
        line_h = max(1.0, float(self.mono_font.metrics("linespace")))
        char_aspect = max(1.3, min(2.6, line_h / char_w))
        cols = max(120, round(self.rows * self.img_aspect * char_aspect))
        return cols, char_w, line_h

    def _resize_window(self, cols, char_w, line_h):
        req_w = int(cols * char_w) + 20
        req_h = int(self.rows * line_h) + 66
        max_w = int(self.root.winfo_screenwidth() * 0.95)
        max_h = int(self.root.winfo_screenheight() * 0.91)
        if req_h > max_h:
            self.vscroll.grid(row=0, column=1, sticky="ns")
        else:
            self.vscroll.grid_forget()
        if req_w > max_w:
            self.hscroll.grid(row=1, column=0, sticky="ew")
        else:
            self.hscroll.grid_forget()
        self.root.geometry(f"{min(req_w, max_w)}x{min(req_h, max_h)}")

    def _bind_events(self):
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<KeyPress>", self._on_key_press)
        self.root.bind("<KeyRelease>", self._on_key_release)
        self.root.bind("<FocusOut>", self._on_focus_out)

    @staticmethod
    def _norm_key(keysym):
        k = keysym.lower()
        if k in ("shift_l", "shift_r"):
            return "shift"
        if k in ("return", "kp_enter"):
            return "return"
        return k

    def _on_key_press(self, event):
        k = self._norm_key(event.keysym)

        pending = self.release_timers.pop(k, None)
        if pending is not None:
            try:
                self.root.after_cancel(pending)
            except Exception:
                pass

        is_fresh = k not in self.keys_down
        self.keys_down.add(k)

        if k == "space" and is_fresh:
            self.player.request_jump()
        elif k in ("e", "return") and is_fresh:
            self._interact_with_nearest_npc()
        elif k == "escape":
            self._on_close()
        elif is_fresh:
            if k == "r":
                self.player.reset()
                self.latched_cam_basis = None
                self.latched_move_vec = None
                self._switch_to_zone(0, announce=True)
            elif k in ("plus", "equal", "kp_add"):
                self._set_zoom(1)
            elif k in ("minus", "kp_subtract"):
                self._set_zoom(-1)
            elif k == "0":
                self._set_zoom(0)

    def _on_key_release(self, event):
        k = self._norm_key(event.keysym)
        old = self.release_timers.pop(k, None)
        if old is not None:
            try:
                self.root.after_cancel(old)
            except Exception:
                pass

        def _finish_release(key=k):
            self.release_timers.pop(key, None)
            self.keys_down.discard(key)

        self.release_timers[k] = self.root.after(28, _finish_release)

    def _on_focus_out(self, _event):
        for tid in list(self.release_timers.values()):
            try:
                self.root.after_cancel(tid)
            except Exception:
                pass
        self.release_timers.clear()
        self.keys_down.clear()

    def _set_zoom(self, delta):
        if delta == 0:
            self.font_px = self.default_font_px
        else:
            self.font_px = max(2, min(12, self.font_px + delta))
        self.mono_font.configure(size=-self.font_px)
        if self.world is not None:
            char_w = max(1.0, self.mono_font.measure("M" * 120) / 120.0)
            line_h = max(1.0, float(self.mono_font.metrics("linespace")))
            self._resize_window(self.world.cols, char_w, line_h)

    def _interact_with_nearest_npc(self):
        if self.nearest_npc is None:
            return
        npc = self.nearest_npc
        # Lukk gammel boble paa andre NPC-er saa bare aktiv samtale staar fremme
        for other in self.npcs:
            if other is not npc:
                other.speech_timer = 0.0
                other.speech_text = ""
        npc.stopped_for_player = True
        npc.speak_random()
        self.active_speaker = npc

    def _start_background_prebake(self, cols):
        """Forhaandsbaker de ovrige 3 kameraomradene i bakgrunnen for 0 ms automatisk kamerabytte."""
        if self.prebake_started:
            return
        self.prebake_started = True
        rows = self.rows
        img_aspect = self.img_aspect
        cache_dir = self.cache_dir
        use_mp = self.use_multiprocessing
        cpu_cnt = os.cpu_count() or 1
        bg_workers = max(1, min(4, cpu_cnt - 1))

        def prebake_worker():
            for z in range(len(CAMERA_ZONES)):
                if self.closed:
                    return
                if z in self.zone_worlds:
                    continue
                try:
                    w = bake_world(
                        rows=rows,
                        cols=cols,
                        img_aspect=img_aspect,
                        zone_idx=z,
                        cache_dir=cache_dir,
                        use_multiprocessing=use_mp,
                        max_workers=bg_workers,
                    )
                    if not self.closed:
                        self.zone_worlds[z] = w
                except Exception:
                    pass

        threading.Thread(target=prebake_worker, daemon=True).start()

    def _switch_to_zone(self, new_zone, announce=True):
        if new_zone == self.zone_idx and self.world is not None and not self.loading:
            return

        # Laas forrige kameras retning hvis brukeren holder inne en bevegelsestast over kanten
        if self.world is not None:
            self.latched_cam_basis = (self.world.cam["right"], self.world.cam["fwd"])

        self.zone_idx = new_zone
        zone_name = CAMERA_ZONES[new_zone][0]
        if announce:
            self.zone_banner_text = f"Kameraomrade: {zone_name}"
            self.zone_banner_timer = 2.6

        # Sjekk om kameraomradet allerede ligger ferdigbakt i minnet (0 ms bytte!)
        cached_mem = self.zone_worlds.get(new_zone)
        if cached_mem is not None:
            self.loading = False
            self.world = cached_mem
            self._write_full_world()
            return

        self._start_world_bake(new_zone)

    def _start_world_bake(self, zone_idx):
        self.load_token += 1
        token = self.load_token
        self.loading = True
        self.pending_world = None
        self.load_error = None
        self.load_t0 = time.perf_counter()

        if self.grid_cols <= 0:
            cols, char_w, line_h = self._measure_grid()
            self.grid_cols = cols
            self._resize_window(cols, char_w, line_h)
        else:
            cols = self.grid_cols

        self.load_progress = (0, self.rows, False)
        self.prompt_lbl.place_forget()
        self.bubble_lbl.place_forget()
        self.text.configure(state="normal", width=cols, height=self.rows)
        self.text.delete("1.0", "end")
        zone_name = CAMERA_ZONES[zone_idx][0]
        self.status_var.set(f"Bygger nattscene ({zone_name}, {cols}x{self.rows} tegn)... 0%")
        self.text.configure(state="disabled")

        rows = self.rows
        img_aspect = self.img_aspect
        cache_dir = self.cache_dir
        use_mp = self.use_multiprocessing

        def progress_cb(done, total, from_cache=False):
            if token == self.load_token:
                self.load_progress = (done, total, from_cache)

        def worker():
            try:
                w = bake_world(
                    rows=rows,
                    cols=cols,
                    img_aspect=img_aspect,
                    zone_idx=zone_idx,
                    cache_dir=cache_dir,
                    use_multiprocessing=use_mp,
                    progress_cb=progress_cb,
                )
                if token == self.load_token:
                    self.pending_world = w
            except Exception as exc:
                if token == self.load_token:
                    self.load_error = str(exc)

        threading.Thread(target=worker, daemon=True).start()

    def _write_full_world(self):
        if self.world is None:
            return
        self.text.configure(state="normal", width=self.world.cols, height=self.world.rows)
        self.text.delete("1.0", "end")
        self.text.insert("1.0", "\n".join(self.world.base_lines))
        self.text.configure(state="disabled")
        self.prev_dirty_rows = set()

    def _actor_head_pixel(self, actor, y_offset=2.32):
        """Returnerer (px_x, px_y) inne i Text-widgeten rett over hodet til aktoren, eller None."""
        if self.world is None:
            return None
        pr = project_point_to_grid(
            actor.x,
            actor.y + y_offset,
            actor.z,
            self.world.cam,
            self.world.rows,
            self.world.cols,
            self.world.img_aspect,
        )
        if pr is None:
            return None
        col_f, row_f, _ = pr
        if not (0.0 <= col_f < self.world.cols and 0.0 <= row_f < self.world.rows):
            return None
        c_i = max(0, min(self.world.cols - 1, int(round(col_f))))
        r_i = max(0, min(self.world.rows - 1, int(round(row_f))))
        bbox = self.text.bbox(f"{r_i + 1}.{c_i}")
        if bbox is None:
            return None
        bx, by, bw, _ = bbox
        return bx + bw * 0.5, by

    def _place_above(self, widget, anchor_x, anchor_y, margin_y=8):
        widget.update_idletasks()
        w = widget.winfo_reqwidth()
        h = widget.winfo_reqheight()
        tw = max(w + 16, self.text.winfo_width())
        th = max(h + 16, self.text.winfo_height())
        px = int(anchor_x - w * 0.5)
        py = int(anchor_y - h - margin_y)
        px = max(8, min(tw - w - 8, px))
        py = max(8, min(th - h - 8, py))
        widget.place(x=px, y=py)

    def _update_overlays(self, dt):
        # 1. Finn naermeste NPC innen samtalerekkevidde
        best_npc = None
        best_d = CitizenNPC.TALK_DIST
        for npc in self.npcs:
            d = math.hypot(npc.x - self.player.x, npc.z - self.player.z)
            if d < best_d:
                best_d = d
                best_npc = npc
        self.nearest_npc = best_npc

        # 2. Snakkeboble over personen som snakker
        speaker = None
        if self.active_speaker is not None and self.active_speaker.speech_timer > 0.0 and self.active_speaker.speech_text:
            speaker = self.active_speaker
        else:
            self.active_speaker = None
            for npc in self.npcs:
                if npc.speech_timer > 0.0 and npc.speech_text:
                    speaker = npc
                    self.active_speaker = npc
                    break

        if speaker is not None:
            pos = self._actor_head_pixel(speaker, y_offset=2.38)
            if pos is not None:
                wrapped = textwrap.fill(f'"{speaker.speech_text}"', width=36)
                hint = "\n  [E] Ny setning" if (speaker is best_npc) else ""
                bubble_str = f"{speaker.name}:\n{wrapped}{hint}\n        v"
                if self.bubble_lbl.cget("text") != bubble_str:
                    self.bubble_lbl.configure(text=bubble_str)
                self._place_above(self.bubble_lbl, pos[0], pos[1], margin_y=6)
            else:
                self.bubble_lbl.place_forget()
        else:
            self.bubble_lbl.place_forget()

        # 3. Interaksjonsmelding ([E] Snakk med <Navn>) naar en staar naer og boblen ikke allerede er over samme person
        if best_npc is not None and best_npc is not speaker:
            pos = self._actor_head_pixel(best_npc, y_offset=2.32)
            if pos is not None:
                prompt_str = f"[E] Snakk med {best_npc.name}"
                if self.prompt_lbl.cget("text") != prompt_str:
                    self.prompt_lbl.configure(text=prompt_str)
                self._place_above(self.prompt_lbl, pos[0], pos[1], margin_y=6)
            else:
                self.prompt_lbl.place_forget()
        else:
            self.prompt_lbl.place_forget()

        # 4. Sone-varsel oppe til hoyre ved automatisk kamerabytte
        if self.zone_banner_timer > 0.0:
            self.zone_banner_timer = max(0.0, self.zone_banner_timer - dt)
            if self.zone_lbl.cget("text") != self.zone_banner_text:
                self.zone_lbl.configure(text=self.zone_banner_text)
            self.zone_lbl.update_idletasks()
            tw = max(200, self.text.winfo_width())
            zw = self.zone_lbl.winfo_reqwidth()
            self.zone_lbl.place(x=max(8, tw - zw - 12), y=10)
        else:
            self.zone_lbl.place_forget()

    def _tick(self):
        if self.closed or not self.root.winfo_exists():
            return

        now = time.perf_counter()
        dt = now - self.last_frame_t
        self.last_frame_t = now
        if dt > 1e-4:
            inst_fps = min(60.0, 1.0 / dt)
            self.fps_ema = self.fps_ema * 0.85 + inst_fps * 0.15

        if self.loading:
            if self.load_error is not None:
                self.loading = False
                self.status_var.set(f"Feil ved rendring: {self.load_error}")
            elif self.pending_world is not None:
                w = self.pending_world
                self.pending_world = None
                self.zone_worlds[w.zone_idx] = w
                self.world = w
                self._write_full_world()
                self.loading = False
                elapsed = now - self.load_t0
                _, _, from_cache = self.load_progress
                src = "cache" if from_cache else f"{elapsed:.1f}s"
                self.status_var.set(f"Nattverden klar ({src}) — bruk WASD/Piler, Mellomrom og [E]!")
                # Start bakgrunns-forhaandsbaking av de andre 3 kameraomradene
                self._start_background_prebake(w.cols)
            else:
                done, total, _ = self.load_progress
                pct = int(100 * done / max(1, total))
                elapsed = now - self.load_t0
                zone_name = CAMERA_ZONES[self.zone_idx][0]
                self.status_var.set(
                    f"Raytracer mork nattscene ({zone_name}): {pct}% ({elapsed:.1f}s) — lagres i cache"
                )
            self.root.after(28, self._tick)
            return

        if self.world is not None:
            move_right = (1.0 if ("d" in self.keys_down or "right" in self.keys_down) else 0.0) - (
                1.0 if ("a" in self.keys_down or "left" in self.keys_down) else 0.0
            )
            move_fwd = (1.0 if ("w" in self.keys_down or "up" in self.keys_down) else 0.0) - (
                1.0 if ("s" in self.keys_down or "down" in self.keys_down) else 0.0
            )
            sprint = "shift" in self.keys_down
            jump_held = "space" in self.keys_down

            # Haandter bevegelses-laas ved automatisk kamerabytte
            cur_vec = (move_right, move_fwd)
            if self.latched_cam_basis is not None:
                if cur_vec == (0.0, 0.0) or (self.latched_move_vec is not None and cur_vec != self.latched_move_vec):
                    self.latched_cam_basis = None
                    self.latched_move_vec = None
                else:
                    if self.latched_move_vec is None:
                        self.latched_move_vec = cur_vec

            if self.latched_cam_basis is not None:
                cam_right, cam_fwd = self.latched_cam_basis
            else:
                cam_right, cam_fwd = self.world.cam["right"], self.world.cam["fwd"]

            # 1. Oppdater spillerfysikk (gange, lop, hopp, kollisjon)
            self.player.step(
                dt=dt,
                move_right=move_right,
                move_fwd=move_fwd,
                sprint=sprint,
                jump_held=jump_held,
                cam_right=cam_right,
                cam_fwd=cam_fwd,
                npcs=self.npcs,
            )

            # 2. Oppdater de 4 vanlige innbyggerne (gaar rundt, stopper ved naerhet)
            for npc in self.npcs:
                npc.step(dt, self.player, self.npcs, self.colliders)

            # 3. Automatisk kamerabytte naar spilleren gaar utenfor kanten til nytt kameraomrade
            pr_player = project_point_to_grid(
                self.player.x,
                self.player.y + 1.1,
                self.player.z,
                self.world.cam,
                self.world.rows,
                self.world.cols,
                self.world.img_aspect,
            )
            proj_col = pr_player[0] if pr_player is not None else None
            next_zone = pick_camera_zone(self.zone_idx, self.player.x, self.player.z, proj_col, self.world.cols)
            if next_zone != self.zone_idx:
                self._switch_to_zone(next_zone, announce=True)
                if self.loading:
                    self.root.after(24, self._tick)
                    return

            # 4. Tegn spiller + alle 4 NPC-er med eksakt 3D Z-buffer
            actors = [self.player] + self.npcs
            dirty_map = composite_actors_into_rows(
                actors=actors,
                cam=self.world.cam,
                rows=self.world.rows,
                cols=self.world.cols,
                img_aspect=self.world.img_aspect,
                world_lum=self.world.lum,
                world_z=self.world.zbuf,
                base_lines=self.world.base_lines,
                ramp=self.world.ramp,
                scene=self.scene,
            )

            cur_dirty = set(dirty_map.keys())
            to_update = cur_dirty | self.prev_dirty_rows
            if to_update:
                self.text.configure(state="normal")
                for u0, u1 in _merge_row_indices(to_update):
                    lines_block = [
                        dirty_map[r] if r in dirty_map else self.world.base_lines[r]
                        for r in range(u0, u1 + 1)
                    ]
                    self.text.delete(f"{u0 + 1}.0", f"{u1 + 1}.end")
                    self.text.insert(f"{u0 + 1}.0", "\n".join(lines_block))
                self.text.configure(state="disabled")
            self.prev_dirty_rows = cur_dirty

            # 5. Oppdater flytende interaksjonsmelding og snakkebobler
            self._update_overlays(dt)

            # 6. Oppdater statuslinje
            zone_name = CAMERA_ZONES[self.zone_idx][0]
            air_txt = f"I LUFTA (+{self.player.y - self.player.ground_y:.2f}m)" if not self.player.on_ground else "Bakken"
            baked_cnt = len(self.zone_worlds)
            interact_hint = (
                f" | Trykk [E] for aa snakke med {self.nearest_npc.name}"
                if self.nearest_npc is not None
                else ""
            )
            self.status_var.set(
                f"NATT | {zone_name} ({baked_cnt}/4 soner klar) | {self.world.cols}x{self.world.rows} ({self.font_px}px) | "
                f"Pos ({self.player.x:+.1f}, {self.player.z:+.1f}) H={self.player.y:.2f}m [{air_txt}] | "
                f"{self.fps_ema:.0f} FPS{interact_hint}"
            )

        self.root.after(24, self._tick)

    def _on_close(self):
        self.closed = True
        for tid in list(self.release_timers.values()):
            try:
                self.root.after_cancel(tid)
            except Exception:
                pass
        self.release_timers.clear()
        self.root.destroy()

    def run(self):
        self.root.after(15, lambda: self._start_world_bake(0))
        self.root.after(40, self._tick)
        self.root.mainloop()
