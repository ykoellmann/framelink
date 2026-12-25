"""
Framelink display service — runs as a systemd service on the Pi Zero 2W.

Reads queue.json, shows photos with fade/cut transitions, draws metadata
overlay, and polls /tmp/frame-cmd for IPC commands from the sync service
and web UI.

IPC commands (written to /tmp/frame-cmd):
  reload-queue   — re-read queue.json and restart from the beginning
  reload-config  — re-read config.yaml (interval, schedule, overlay, …)
  next           — skip to next slot immediately
  pause          — toggle pause
  exclude:<guid> — add guid to excluded list in config and skip current slot
"""
from __future__ import annotations

import json
import logging
import os
import re
import random
import signal
import sys
import threading
import time
from pathlib import Path

from .. import i18n, ipc
from ..config import WEEKDAYS
from ..presence import Presence

log = logging.getLogger(__name__)

_CMD_FILE = ipc.cmd_file()


def _run_cmd(args: list[str]) -> bool:
    """Run a command, return True on success, False if not found or failed."""
    import subprocess
    try:
        subprocess.run(args, check=True, timeout=3, capture_output=True)
        return True
    except (FileNotFoundError, subprocess.CalledProcessError):
        return False
    except Exception as e:
        log.warning("Command %s failed: %s", args[0], e)
        return False


_CEC_DEV = "/dev/cec0"


def _cec_ctl(*args: str) -> str:
    import subprocess
    return subprocess.run(["cec-ctl", "-d", _CEC_DEV, *args], check=True, timeout=10,
                          capture_output=True, text=True).stdout


def _cec_power(on: bool) -> bool:
    """Switch the TV over HDMI-CEC. False if there is no CEC adapter or TV, so other methods can be tried."""
    if not os.path.exists(_CEC_DEV):
        return False
    try:
        # Claims a logical address (lost on every reboot) and reports which HDMI port we are on
        match = re.search(r"Physical Address\s*:\s*([0-9a-f](?:\.[0-9a-f]){3})", _cec_ctl("--playback", "--osd-name", "Frame"))
        if not match or match.group(1) == "f.f.f.f":
            return False
        source = ("--skip-info", "--to", "15", "--active-source", f"phys-addr={match.group(1)}")
        global _our_input, _tv_input
        _our_input, _tv_input = match.group(1), None
        if on:
            _cec_ctl("--skip-info", "--to", "0", "--image-view-on")
            _cec_ctl(*source)   # make the TV switch to our input
            threading.Thread(target=_claim_once_awake, args=(source,), daemon=True).start()
        else:
            _cec_ctl(*source)   # some TVs ignore standby from a device that is not the active source
            time.sleep(3)
            _cec_ctl("--skip-info", "--to", "0", "--standby")
        return True
    except Exception as e:
        log.warning("CEC %s failed: %s", "on" if on else "off", e)
        return False


_our_input: str | None = None   # our HDMI address, from the last time we took the input
_tv_input: str | None = None    # the last input switch heard on the bus since then


def _note_input(line: str) -> None:
    """Remember where the TV says it switched to (Active Source, Set Stream Path, Routing Change)."""
    global _tv_input
    match = re.match(r"\s*(?:new-)?phys-addr: ([0-9a-f](?:\.[0-9a-f]){3})", line)
    if match:
        _tv_input = match.group(1)


def _frame_on_tv() -> bool:
    # shortcut: relies on the TV announcing input switches; verify per TV model
    return _tv_power() == "on" and _tv_input in (None, _our_input)


def _claim_once_awake(source: tuple[str, ...]) -> None:
    """A TV that is still starting up drops the input request: repeat it once the TV says it is on."""
    try:
        for _ in range(15):
            time.sleep(2)
            if _tv_power() == "on":
                for delay in (2, 5):
                    time.sleep(delay)
                    _cec_ctl(*source)
                return
    except Exception as e:
        log.warning("CEC input switch failed: %s", e)


def _tv_power() -> str | None:
    """"on" or "standby" as the TV reports it over CEC, None if it does not say."""
    try:
        out = _cec_ctl("--skip-info", "--to", "0", "--give-device-power-status")
    except Exception:
        return None
    match = re.search(r"pwr-state:\s*(on|standby|to-standby)\b", out)
    return match and ("on" if match.group(1) == "on" else "standby")


class OffButton:
    """The remote's off button brings the frame back; pressed again right after that, the TV stays off."""

    def __init__(self) -> None:
        self.last: str | None = None
        self.pressed_at = float("-inf")
        self.woke_at = float("-inf")

    def standby(self, now: float) -> bool:
        """The TV announced standby: True when it should be woken."""
        if now - self.pressed_at < 15:   # one press, seen twice (power state and broadcast)
            return False
        self.pressed_at = now
        if now - self.woke_at < 60:
            return False
        self.woke_at = now
        return True

    def wake(self, state: str | None, now: float) -> bool:
        """Feed the TV's power state; True when the TV should be woken."""
        if state is None or state == self.last:
            return False
        log.info("TV reports power: %s", state)
        switched_off, self.last = self.last == "on" and state == "standby", state
        return switched_off and self.standby(now)


def _listen_for_standby(seen: threading.Event) -> None:
    """A Samsung Frame goes to art mode and keeps reporting "on", but it broadcasts STANDBY when its off button is pressed."""
    import subprocess
    while True:
        try:
            # stdbuf: cec-ctl would hold back its output when it is not a terminal
            proc = subprocess.Popen(["stdbuf", "-oL", "cec-ctl", "-d", _CEC_DEV, "--skip-info", "--wait-for-msgs"],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            for line in proc.stdout:
                _note_input(line)
                if "Received" in line and "STANDBY (0x36)" in line:
                    log.info("TV announced standby")
                    seen.set()
        except Exception as e:
            log.warning("CEC listener failed: %s", e)
        time.sleep(10)


def _kscreen_outputs() -> list[tuple[str, int, int]]:
    """Return list of (output_name, width, height) from kscreen-doctor."""
    import subprocess, re
    try:
        out = subprocess.run(["kscreen-doctor", "-o"], capture_output=True,
                             text=True, timeout=3).stdout
    except Exception:
        return []
    results = []
    current_name = None
    for line in out.splitlines():
        # Strip ANSI escape codes
        clean = re.sub(r'\x1b\[[0-9;]*m', '', line)
        m = re.match(r'Output:\s+\d+\s+(\S+)', clean)
        if m:
            current_name = m.group(1)
        if current_name:
            g = re.search(r'Geometry:\s+\S+\s+(\d+)x(\d+)', clean)
            if g:
                results.append((current_name, int(g.group(1)), int(g.group(2))))
    return results


def _kscreen_dpms(state: str, screen_w: int, screen_h: int) -> bool:
    """Turn on/off only the output matching screen_w x screen_h via kscreen-doctor."""
    outputs = _kscreen_outputs()
    if not outputs:
        return False
    target = next((name for name, w, h in outputs if w == screen_w and h == screen_h), None)
    if target is None:
        # Fallback: turn all off/on
        return _run_cmd(["kscreen-doctor", "--dpms", state])
    excluded = [name for name, _, _ in outputs if name != target]
    args = ["kscreen-doctor", "--dpms", state]
    for name in excluded:
        args += ["--dpms-excluded", name]
    return _run_cmd(args)
_CMD_POLL_INTERVAL = 1.0  # seconds between IPC polls


def calendar_update(prev_stamp, tz_name: str):
    """
    Check whether the sidebar needs a redraw: calendar.json changed (mtime) or the date
    changed in the configured time zone (the Pi itself usually runs on UTC).
    Returns (new_stamp, entries, weather) if so, otherwise None. Cheap enough for the 1 s poll.
    """
    from ..sync.cache import calendar_path, load_calendar
    from ..sync.calendar_sync import today_in
    try:
        mtime = calendar_path().stat().st_mtime_ns
    except OSError:
        mtime = None
    stamp = (mtime, today_in(tz_name))
    if stamp == prev_stamp:
        return None
    data = load_calendar()
    return stamp, (data.get("entries", []) if data else []), (data or {}).get("weather")


def render_due(force_render: bool, paused: bool, now: float, last_advance: float, interval_s: float) -> bool:
    """Draw now? A forced redraw (start, command, new calendar data, midnight) never waits, also while paused.

    It must not depend on the interval: monotonic() counts from boot, so right after a reboot
    `now` is smaller than the interval and the screen would stay black for that long.
    """
    return force_render or (not paused and now - last_advance >= interval_s)


def is_active(periods, now) -> bool:
    """Does any period cover the datetime `now`? A period belongs to the day it starts on."""
    minute = now.hour * 60 + now.minute
    today, yesterday = WEEKDAYS[now.weekday()], WEEKDAYS[now.weekday() - 1]
    for p in periods:
        start, end = (int(h) * 60 + int(m) for h, m in (t.split(":") for t in (p.start, p.end)))
        if start <= end:
            if today in p.days and start <= minute < end:
                return True
        elif (today in p.days and minute >= start) or (yesterday in p.days and minute < end):
            return True
    return False


class DisplayService:
    def __init__(self) -> None:
        import pygame
        from ..config import config
        from ..sync.cache import load_queue, load_metadata, image_path
        from ..sync.icloud import PhotoMeta
        from . import background, effects, renderer, overlay, transition
        from .screen import Screen

        from ..sync import db as _db
        _db.init_db()
        self._record_view = _db.record_view

        self.config = config
        i18n.set_language(config.calendar.language)
        self.load_queue = load_queue
        self.load_metadata = load_metadata
        self.image_path = image_path
        self.renderer = renderer
        self.overlay = overlay
        self.transition = transition
        self.background = background
        self.effects = effects
        self.effect_name: str | None = None
        self.scene = None            # (photos, rects, corner radius) on screen, for the effect
        self.next_scene = None       # … of the slot rendered last
        self.pg = pygame

        # State
        self.queue: list[dict] = []
        self.metadata: dict = {}
        self.slot_index = 0
        self.paused = False
        self.running = True
        self.screen_is_on = None       # unknown: switch the TV to whatever the schedule says
        self.presence = Presence()
        self.off_for_absence = False
        self.standby_seen = threading.Event()   # set by the CEC listener when the TV announces standby
        self.current_surface = None    # what is on screen (base + clock pill)
        self.base_surface = None       # the rendered slot without the clock, redrawn once a minute
        self.base_pane = None          # width of its photo area next to the calendar (None = whole screen)
        self.clock_shown = None        # the HH:MM currently drawn
        self.clock_rect = None         # where it is, if in the sidebar
        self.clock_spot = None         # … and the layout position behind it
        self.cal_stamp = None          # (calendar.json mtime, date) the sidebar was last drawn for
        self.cal_entries: list = []
        self.cal_weather: dict | None = None

        # Screen
        # Not pygame.init(): it also opens audio, whose underruns flood the log and cost CPU while animating
        pygame.display.init()
        pygame.font.init()
        # Hide mouse cursor on framebuffer
        try:
            pygame.mouse.set_visible(False)
        except Exception:
            pass

        # Dev/test mode: resizable window at 1280×720, otherwise the native resolution of the display
        self._windowed = bool(os.environ.get("FRAMELINK_WINDOWED"))
        self.screen = Screen(self._windowed)
        self.screen_w, self.screen_h = self.screen.size
        log.info("Screen: %dx%d", self.screen_w, self.screen_h)

        # Register signal handler for clean shutdown
        signal.signal(signal.SIGTERM, self._on_sigterm)
        signal.signal(signal.SIGINT, self._on_sigterm)

    def _on_sigterm(self, *_) -> None:
        log.info("Signal received — shutting down")
        self.running = False

    # ------------------------------------------------------------------
    # Queue management
    # ------------------------------------------------------------------

    def reload_queue(self) -> None:
        self.queue = self.load_queue()
        self.metadata = self.load_metadata()
        self.slot_index = random.randint(0, len(self.queue) - 1) if self.queue else 0
        log.info("Queue reloaded: %d slot(s), starting at slot %d", len(self.queue), self.slot_index)

    def refresh_calendar(self) -> bool:
        """Reload the sidebar data if calendar.json or the date changed. True = the current slot must be redrawn."""
        if not self.config.calendar.enabled:
            return False
        update = calendar_update(self.cal_stamp, self.config.calendar.timezone)
        if update is None:
            return False
        self.cal_stamp, self.cal_entries, self.cal_weather = update
        return True

    def advance_slot(self) -> None:
        if self.queue:
            self.slot_index = (self.slot_index + 1) % len(self.queue)

    def current_slot(self) -> dict | None:
        if not self.queue:
            return None
        return self.queue[self.slot_index % len(self.queue)]

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def render_slot(self, slot: dict) -> tuple | None:
        """
        Render a slot to a pygame Surface.
        Returns (surface, primary_guid) or None if images are missing.
        """
        fill = self.config.layout.fill_mode
        w, h = self.screen_w, self.screen_h
        key = tuple([slot["guid"]] if slot["type"] == "single" else slot["guids"])
        self.next_scene = (key, [], 0)   # full screen photos have no free edge to lie on

        try:
            if self.config.calendar.enabled:
                # Calendar layout: photo area + sidebar (see compose.py); pairs and singles alike
                from ..sync.calendar_sync import today_in
                from . import compose
                guids = [slot["guid"]] if slot["type"] == "single" else slot["guids"]
                paths = [self.image_path(g) for g in guids]
                if not all(p.exists() for p in paths):
                    log.warning("Image(s) missing for %s — skipping slot", guids)
                    return None
                cal = self.config.calendar
                info = self.overlay.slot_info(guids[0], self.metadata)
                pil_img = compose.compose_slot(paths, (w, h), cal, self.cal_entries, today_in(cal.timezone),
                                              self.cal_weather, self.config.overlay.clock, info,
                                              self.config.overlay.position == "top", self._note(cal))
                surf = self.renderer.pil_to_pygame_surface(pil_img)
                self.next_scene = (key, *compose.photo_rects(paths, (w, h), cal, info is not None,
                                                             self.config.overlay.position == "top"))
                pane_w = compose.pane_width([compose._aspect(p) for p in paths], (w, h), cal, info is not None)
                return surf, guids[0], pane_w

            if slot["type"] == "single":
                guid = slot["guid"]
                path = self.image_path(guid)
                if not path.exists():
                    log.warning("Image missing for guid=%s — skipping slot", guid)
                    return None
                pil_img = self.renderer.render_single(path, w, h, fill)
                surf = self.renderer.pil_to_pygame_surface(pil_img)
                self.overlay.draw_overlay(surf, guid, w, h, self.metadata)
                return surf, guid, None

            elif slot["type"] == "pair":
                guids = slot["guids"]
                paths = [self.image_path(g) for g in guids]
                if not all(p.exists() for p in paths):
                    log.warning("Image(s) missing for pair %s — skipping", guids)
                    return None
                pil_img = self.renderer.render_pair(paths[0], paths[1], w, h, fill)
                surf = self.renderer.pil_to_pygame_surface(pil_img)
                # Overlay uses the first photo's metadata
                self.overlay.draw_overlay(surf, guids[0], w, h, self.metadata)
                return surf, guids[0], None

        except Exception:
            log.exception("Error rendering slot %s", slot)
            return None

    # ------------------------------------------------------------------
    # Effects
    # ------------------------------------------------------------------

    def _sync_effect(self) -> None:
        """Start or stop the effect according to config and date."""
        from ..sync.calendar_sync import now_in
        name = self.effects.active(self.config.effects, now_in(self.config.calendar.timezone))[0]
        if name == self.effect_name:
            return
        log.info("Effect: %s", name or "none")
        self.effect_name = name
        self.screen.effect = self.effects.EFFECTS[name](self.screen) if name else None
        if self.screen.effect and self.scene:
            self.screen.effect.set_scene(*self.scene)
        if not name:
            self.screen.refresh()   # the last frame still has the effect on it

    def _note(self, cal) -> str | None:
        """"30 years married" on a wedding day, for the info line."""
        from ..sync.calendar_sync import now_in
        years = self.effects.active(self.config.effects, now_in(cal.timezone))[1]
        if years is None:
            return None
        return i18n.word("married_one" if years == 1 else "married", n=years)

    def _show_scene(self) -> None:
        self.scene = self.next_scene
        if self.screen.effect and self.scene:
            self.screen.effect.set_scene(*self.scene)

    def _idle(self, seconds: float) -> None:
        """Wait; with an effect, keep it moving."""
        if not self.screen.effect or self.screen.base is None:
            time.sleep(seconds)
            return
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.screen.refresh()

    def _prepare(self, slot: dict) -> tuple | None:
        """Everything slow about showing a slot: (base, with clock, pane width, scene, clock text, rect and spot)."""
        rendered = self.render_slot(slot)
        if rendered is None:
            return None
        base, _, pane_w = rendered
        try:
            for guid in ([slot["guid"]] if slot["type"] == "single" else slot["guids"]):
                self._record_view(guid)
        except Exception:
            log.debug("Could not record view for slot %s", slot)
        shown = self._with_clock(base, pane_w)
        return base, shown, pane_w, self.next_scene, self.clock_shown, self.clock_rect, self.clock_spot

    def _prepared(self, slot: dict) -> tuple | None:
        """_prepare; while an effect is moving, in a separate process so that it does not stall."""
        if not self.screen.effect or self.screen.base is None:
            return self._prepare(slot)
        image = self.pg.image

        def pack(surface):
            return bytearray(image.tobytes(surface, "RGB")), surface.get_size()

        def unpack(packed):
            return image.frombuffer(packed[0], packed[1], "RGB")

        def work():
            got = self._prepare(slot)
            if got is None:
                return None
            base, shown, *rest = got
            return pack(base), None if shown is base else pack(shown), rest

        def frame():
            self.pg.event.pump()
            self.screen.refresh()

        got = self.background.run(work, frame)
        if got is None:
            return None
        base = unpack(got[0])
        return (base, base if got[1] is None else unpack(got[1]), *got[2])

    def _tick_clock(self) -> None:
        """A new minute: in the sidebar only the clock's own spot changes, the pill needs the whole picture."""
        if self.clock_rect and self.current_surface is not self.base_surface:
            old = self.clock_rect
            self.current_surface.blit(self.base_surface, old[:2], old)
            self._draw_time(self.current_surface, self.base_pane)
            new = self.clock_rect
            left, top = min(old[0], new[0]), min(old[1], new[1])
            right, bottom = max(old[0] + old[2], new[0] + new[2]), max(old[1] + old[3], new[1] + new[3])
            self.screen.update(self.current_surface, (left, top, right - left, bottom - top))
            return
        self.current_surface = self._with_clock(self.base_surface, self.base_pane)
        self.transition.cut(self.screen, self.current_surface)

    def _with_clock(self, base, pane_w: int | None):
        """The slot with the clock pill drawn on a copy (the base stays clean for the next minute); the base itself if the clock is off."""
        self.clock_shown = self.clock_rect = None
        if not self.config.overlay.clock:
            return base
        surf = base.copy()
        if not self._draw_time_in_sidebar(surf, pane_w):
            self.clock_shown = self.overlay.draw_clock(surf, self.screen_w, self.screen_h, pane_w)
        return surf

    def _draw_time_in_sidebar(self, surf, pane_w: int | None) -> bool:
        """Put the time into the reserved spot of the sidebar's today line (weather on); False = there is none, use the pill.
        `pane_w` is the width of the photo area next to the sidebar (None = the photo has the whole screen)."""
        if pane_w is None or not self.config.calendar.enabled:
            return False
        from . import compose
        from ..sidebar.render import time_spot
        from ..sync.calendar_sync import today_in
        cal = self.config.calendar
        spot = time_spot(self.cal_entries, today_in(cal.timezone), (self.screen_w - pane_w, self.screen_h),
                         style=cal.style, horizon=cal.horizon_weeks, multi_line=cal.multi_line, weather=self.cal_weather, countdown=cal.countdown,
                         pad=compose.sidebar_pad((self.screen_w, self.screen_h), cal),
                         base=compose.sidebar_base((self.screen_w, self.screen_h), cal))
        if spot is None:
            return False
        self.clock_spot = spot
        self._draw_time(surf, pane_w)
        return True

    def _draw_time(self, surf, pane_w: int) -> None:
        """The time at the known spot (`clock_spot`); cheap, unlike finding the spot."""
        from ..sidebar.render import time_image
        cal = self.config.calendar
        text = self.overlay.clock_text(cal.timezone)
        tile, (x, y) = time_image(text, self.clock_spot, cal.style)
        surf.blit(self.pg.image.frombytes(tile.tobytes(), tile.size, "RGBA"), (pane_w + x, y))
        self.clock_shown = text
        self.clock_rect = (pane_w + x, y, *tile.size)

    # ------------------------------------------------------------------
    # IPC
    # ------------------------------------------------------------------

    def poll_cmd(self) -> str | None:
        if not _CMD_FILE.exists():
            return None
        try:
            cmd = _CMD_FILE.read_text().strip()
            _CMD_FILE.unlink()
            return cmd if cmd else None
        except OSError:
            return None

    def reload_config(self) -> None:
        import framelink_frame.config as _cfg_mod
        from ..config import load_config as _load_config
        import os
        from pathlib import Path as _Path
        cfg_path = os.environ.get("FRAMELINK_CONFIG")
        new_cfg = _load_config(_Path(cfg_path) if cfg_path else None)
        if new_cfg.schedule != self.config.schedule:
            # Send on/off again even if nothing changes for us: the TV may have been switched by hand
            self.screen_is_on = None
        self.config = new_cfg
        i18n.set_language(new_cfg.calendar.language)
        # Update the module-level singleton so overlay.py, renderer etc. see the change
        _cfg_mod.config = new_cfg
        log.info("Config reloaded (interval=%.1fmin, overlay=%s, schedule=%s)",
                 new_cfg.rotation.interval_minutes,
                 new_cfg.overlay.enabled,
                 [(p.start, p.end, ",".join(p.days)) for p in new_cfg.schedule.active_periods])

    def handle_cmd(self, cmd: str) -> bool:
        """Handle an IPC command. Returns True if the display should advance immediately."""
        if cmd == "reload-queue":
            self.reload_queue()
            return True
        if cmd == "reload-config":
            self.reload_config()
            return True  # re-render current slot with new settings
        if cmd == "reload-calendar":
            self.cal_stamp = None   # forces refresh_calendar() to reload and redraw on the next poll
            return False
        if cmd == "next":
            self.advance_slot()
            return True
        if cmd == "show":   # e.g. after watching TV: take the input back (only while the frame should be on)
            if not self._windowed and self.is_active_now():
                self.screen_on()
            return False
        if cmd == "pause":
            self.paused = not self.paused
            log.info("Paused: %s", self.paused)
            return False
        if cmd.startswith("exclude:"):
            guid = cmd.removeprefix("exclude:")
            excluded = set(self.config.filters.excluded_photos)
            excluded.add(guid)
            self.config.filters.excluded_photos = list(excluded)
            # Skip current slot if it's the excluded photo
            slot = self.current_slot()
            if slot and (
                (slot["type"] == "single" and slot["guid"] == guid)
                or (slot["type"] == "pair" and guid in slot["guids"])
            ):
                self.advance_slot()
                return True
        return False

    # ------------------------------------------------------------------
    # Show a black screen (e.g. outside active hours)
    # ------------------------------------------------------------------

    def show_black(self) -> None:
        self.screen.black()

    def screen_off(self, only_if_showing: bool = False) -> None:
        # Always blank the window first: it is also the fallback when nothing can power the screen off (containers)
        self.show_black()
        if self._windowed:
            return
        # Standby takes the input first: that would end the programme of someone watching TV
        if only_if_showing and not _frame_on_tv():
            log.info("TV shows something else or is off — leaving it alone")
            return
        # CEC first: under KMS vcgencmd reports success without doing anything
        if _cec_power(False):
            log.info("TV off (HDMI-CEC)")
        elif _run_cmd(["vcgencmd", "display_power", "0"]):
            log.info("HDMI off (vcgencmd)")
        elif _kscreen_dpms("off", self.screen_w, self.screen_h):
            log.info("Display off (kscreen-doctor %dx%d)", self.screen_w, self.screen_h)
        elif _run_cmd(["xset", "dpms", "force", "off"]):
            log.info("Display off (xset dpms)")
        else:
            log.info("Screen blanked (no power-off command available)")

    def screen_on(self) -> None:
        if self._windowed:
            return
        if _cec_power(True):
            log.info("TV on (HDMI-CEC)")
        elif _run_cmd(["vcgencmd", "display_power", "1"]):
            log.info("HDMI on (vcgencmd)")
        elif _kscreen_dpms("on", self.screen_w, self.screen_h):
            log.info("Display on (kscreen-doctor %dx%d)", self.screen_w, self.screen_h)
        elif _run_cmd(["xset", "dpms", "force", "on"]):
            log.info("Display on (xset dpms)")

    def watch_off_button(self) -> None:
        """Own thread: a CEC question takes a moment, the picture must not stutter for it."""
        button = OffButton()
        while self.running:
            heard = self.standby_seen.wait(3)   # returns early when the TV announces standby
            self.standby_seen.clear()
            if not (self.config.schedule.return_after_tv_off and self.is_active_now()):
                button.last = None   # our own standby at the end of a period is not the remote
                continue
            state = _tv_power()
            now = time.monotonic()
            # asked again: the period may have ended while the TV answered
            if self.is_active_now() and (button.wake(state, now) or (heard and button.standby(now))):
                log.info("TV switched off by hand, bringing the frame back")
                time.sleep(3)   # some TVs ignore a wake-up right after standby
                if self.is_active_now():
                    _cec_power(True)

    def is_active_now(self) -> bool:
        return self.in_schedule() and not self.presence.away

    def in_schedule(self) -> bool:
        from datetime import datetime
        return is_active(self.config.schedule.active_periods, datetime.now())

    def watch_presence(self) -> None:
        """Own thread: a router that does not answer takes seconds."""
        while self.running:
            try:
                self.presence.update(self.config.presence, time.monotonic())
            except Exception:
                log.exception("Presence check failed")
                self.presence.away = False
            time.sleep(30)

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def run(self) -> None:
        self.reload_queue()
        self.refresh_calendar()   # entries for the first render

        if not self.queue:
            log.warning("Queue is empty — waiting for sync")
            self.show_black()

        last_advance = 0.0
        last_cmd_poll = 0.0
        force_render = True

        threading.Thread(target=self.watch_presence, daemon=True).start()

        if not self._windowed and os.path.exists(_CEC_DEV):
            threading.Thread(target=self.watch_off_button, daemon=True).start()
            threading.Thread(target=_listen_for_standby, args=(self.standby_seen,), daemon=True).start()

        while self.running:
            now = time.monotonic()
            interval_s = self.config.rotation.interval_minutes * 60

            # Poll pygame events (keeps the event queue from overflowing)
            for event in self.pg.event.get():
                if event.type == self.pg.QUIT:
                    self.running = False
                elif event.type == self.pg.KEYDOWN:
                    if event.key in (self.pg.K_ESCAPE, self.pg.K_q):
                        self.running = False
                    elif event.key in (self.pg.K_SPACE, self.pg.K_RIGHT, self.pg.K_n):
                        force_render = self.handle_cmd("next")
                    elif event.key == self.pg.K_p:
                        self.handle_cmd("pause")
                elif event.type == self.pg.WINDOWRESIZED and self._windowed:
                    self.screen_w, self.screen_h = event.x, event.y
                    # Re-render current slot at new size immediately
                    slot = self.current_slot()
                    if slot:
                        rendered = self.render_slot(slot)
                        if rendered:
                            self._show_scene()
                            self.base_surface, _, self.base_pane = rendered
                            self.current_surface = self._with_clock(self.base_surface, self.base_pane)
                            self.transition.cut(self.screen, self.current_surface)

            # IPC poll
            if now - last_cmd_poll >= _CMD_POLL_INTERVAL:
                cmd = self.poll_cmd()
                if cmd:
                    if self.handle_cmd(cmd):
                        # Trigger immediate re-render without advancing slot
                        last_advance = 0.0
                        force_render = True
                if self.refresh_calendar():
                    # New calendar data or a new day: redraw the current photo, do not advance
                    last_advance = 0.0
                    force_render = True
                last_cmd_poll = now

            # Outside active hours → turn screen off, poll events so window stays responsive
            if not self.is_active_now():
                if self.screen_is_on is not False:
                    away = self.in_schedule()   # inactive only because nobody is at home
                    log.info("Nobody at home — screen off" if away else "Outside active hours — screen off")
                    self.screen_off(only_if_showing=away)
                    self.off_for_absence = away
                    self.screen_is_on = False
                # Sleep in short bursts to keep event loop alive
                for _ in range(50):  # ~5 s, so the TV comes on close to the scheduled time
                    time.sleep(0.1)
                    for event in self.pg.event.get():
                        if event.type == self.pg.QUIT:
                            self.running = False
                        elif event.type == self.pg.KEYDOWN:
                            if event.key in (self.pg.K_ESCAPE, self.pg.K_q):
                                self.running = False
                    if not self.in_schedule():
                        self.off_for_absence = False   # the next period starts as usual
                    if not self.running or _CMD_FILE.exists():   # e.g. a new schedule from the web UI
                        break
                continue

            self._sync_effect()

            # Entering active hours — turn screen back on
            if not self.screen_is_on:
                log.info("Entering active hours — screen on")
                # Back home to a TV that is in use: do not take it over
                if not (self.off_for_absence and not self._windowed and _tv_power() == "on"):
                    self.screen_on()
                self.off_for_absence = False
                self.screen_is_on = True
                force_render = True
                last_advance = 0.0

            # Time to advance to next slot?
            if render_due(force_render, self.paused, now, last_advance, interval_s):
                if not force_render:  # avoid double-advance on reload
                    self.advance_slot()
                force_render = False
                last_advance = now

                # Find next renderable slot (skip missing images)
                rendered = None
                attempts = 0
                while rendered is None and attempts < len(self.queue):
                    slot = self.current_slot()
                    if slot:
                        rendered = self._prepared(slot)
                    if rendered is None:
                        self.advance_slot()
                        attempts += 1

                if rendered is None:
                    log.warning("No renderable slots in queue")
                    self.show_black()
                    time.sleep(5)
                    continue

                # Publish current slot for web UI
                displayed_slot = self.current_slot()
                if displayed_slot:
                    try:
                        import json as _json
                        ipc.current_file().write_text(_json.dumps(displayed_slot))
                    except OSError:
                        pass

                base_surface, new_surface, base_pane, self.next_scene, self.clock_shown, self.clock_rect, self.clock_spot = rendered

                # Transition
                self._show_scene()
                if self.current_surface is not None:
                    style = self.config.transition.style
                    dur = self.config.transition.duration_ms
                    if style == "fade":
                        # only the photo area both slots share is blended; the sidebar switches at once
                        panes = [p for p in (base_pane, self.base_pane) if p]
                        self.transition.fade(self.screen, self.current_surface, new_surface, dur, min(panes) if panes else None)
                    else:
                        self.transition.cut(self.screen, new_surface)
                else:
                    self.transition.cut(self.screen, new_surface)

                self.current_surface = new_surface
                self.base_surface, self.base_pane = base_surface, base_pane

            # Clock: redraw once a minute from the clean base, without re-rendering photo or sidebar
            if (self.config.overlay.clock and self.base_surface is not None
                    and self.overlay.clock_text(self.config.calendar.timezone) != self.clock_shown):
                self._tick_clock()

            self._idle(0.1)

        self.screen.close()
        self.pg.quit()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    svc = DisplayService()
    svc.run()


if __name__ == "__main__":
    main()
