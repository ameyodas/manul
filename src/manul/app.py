"""A small, fat pixel Pallas cat (a manul) that lives on top of your windows.

It walks along the top edges of the windows on its workspace (5 unless you change it), hops between
them (crouch, jump, land), and falls when its window closes or moves away; a long fall leaves it
dizzy. It sits up and washes its face, yawns, mews, loafs, naps with its tail round its front like
a scarf, and wakes with a big stretch. hypridle tells it when you're away, so it sleeps until you're
back. It looks at the pointer when it comes close (and wonders "?" if it stays), perks up with its
tail high at notifications, bobs while music plays, and gets drowsy when the battery is low.
Two moods drive it: sleepiness (grows while it's awake, naps reset it) and happiness (pets, treats
and play raise it), so a sleepy cat loafs more and a happy one walks and hops more.

Hover it and it squints happily, and a little card shows its name, mood and what it's up to; click
to pet it (three quick pets and it rolls belly up); drag it to carry it by the scruff, and it sulks
when you put it down; fling it and it flies, bonks off the screen edges and lands dizzy; right-click
opens its settings (manul settings). Clicking it while it sleeps gives it a fright. Clicks
anywhere else pass straight through. Its eyes follow the pointer around the screen.

It rides the window it's standing on when you move it (bracing itself), and falls with a "!" when
that window closes. Now and then a moth flutters in and lands on a window: it stalks it, wiggles,
pounces, and usually misses (then washes its face as if nothing happened). With weather on
(Open-Meteo, every 30 min, for the place in settings or your timezone's city) it puffs up when it's cold, heads under a window when it rains or snows, and
flops flat with its tongue out when it's hot.

Hidden in fullscreen apps (it sits on the "top" layer, under fullscreen windows), and optionally
in quiet hours, during calls or while the screen is shared or recorded. Runs as manul.service (see the README).

Files: settings ~/.config/manul/settings.json (written by the settings window, read live),
stats and diary ~/.local/state/manul/stats.json. The art is in art.py.

  manul                        run it
  manul settings [--page P]    the settings window
  manul sleep|wake             from your idle daemon: you went idle / came back
  manul pet|come|treat|play|nap|wakeup|show|reload|moth|weather
  manul hide SECONDS
  manul trick groom|stretch|roll|sit
"""
import os
import socket
import sys

from .cli import RUNTIME, SOCK, relaunch, relaunch_env

os.environ.setdefault("GSK_RENDERER", "cairo")      # a tiny surface: software drawing halves the memory

import datetime  # noqa: E402
import glob  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import signal  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402
import urllib.parse  # noqa: E402

import cairo  # noqa: E402
import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
gi.require_foreign("cairo")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

from . import art  # noqa: E402

# ───────────────────────── settings, stats ─────────────────────────
CONFIG, STATS, DEFAULTS = art.CONFIG, art.STATS, art.DEFAULTS


def load_settings():
    cfg = art.load_settings()
    if os.environ.get("MANUL_WORKSPACE"):              # for testing on another workspace
        cfg["workspaces"] = [int(os.environ["MANUL_WORKSPACE"])]
    return cfg


def in_hours(h, start, end):
    return start <= h < end if start <= end else h >= start or h < end


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


class Stats:
    """Counters, time per window, moods and a short diary, kept across restarts."""
    def __init__(self):
        today = datetime.date.today().isoformat()
        self.d = {"first_seen": today, "pets_total": 0, "pets_day": [today, 0], "naps": 0, "distance": 0.0,
                  "falls": 0, "dizzy": 0, "treats": 0, "plays": 0, "rolls": 0, "carried": 0,
                  "window_time": {}, "diary": [], "sleepiness": 0.2, "happiness": 0.6}
        try:
            self.d.update(json.load(open(STATS)))
        except (OSError, ValueError):
            pass
        self.dirty = False

    def add(self, key, n=1):
        self.d[key] = self.d.get(key, 0) + n
        self.dirty = True

    def pet(self):
        today = datetime.date.today().isoformat()
        if self.d["pets_day"][0] != today:
            self.d["pets_day"] = [today, 0]
        self.d["pets_day"][1] += 1
        self.add("pets_total")

    def log(self, text, merge=None):
        """A diary line; `merge` folds repeats within a minute into one ("Petted ×3")."""
        now = time.time()
        diary = self.d["diary"]
        if merge and diary and diary[-1][2:3] == [merge] and now - diary[-1][0] < 60:
            n = diary[-1][3] + 1
            diary[-1] = [now, f"{text} ×{n}", merge, n]
        else:
            diary.append([now, text, merge, 1] if merge else [now, text])
        del diary[:-120]
        self.dirty = True

    def save(self):
        if self.dirty:
            write_json(STATS, self.d)
            self.dirty = False
        return True


# ───────────────────────── Hyprland ─────────────────────────
HIS = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
HYPR_DIR = os.path.join(RUNTIME, "hypr", HIS)
BORDER = 2                  # general.border_size: the cat stands on the border
ROUND = 12                  # keep off the rounded window corners
IGNORE = re.compile(r"^(dev\.ameyo\..*|hyprland-share-picker|xdg-desktop-portal.*|.*polkit.*)$")


def hypr(cmd):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            s.connect(os.path.join(HYPR_DIR, ".socket.sock"))
            s.sendall(("j/" + cmd).encode())
            out = b""
            while chunk := s.recv(65536):
                out += chunk
        return json.loads(out or b"null")
    except (OSError, ValueError):
        return None


def nice_class(cls):
    """'app.zen_browser.zen' -> 'Zen', 'kitty' -> 'Kitty'."""
    name = (cls or "a window").split(".")[-1].replace("-", " ").replace("_", " ")
    return name[:1].upper() + name[1:]


class Plat:
    """A stretch the cat can stand on: x1..x2 is where its centre may be, y is the ground line."""
    def __init__(self, x1, x2, y, addr=None, wx=0, cls=None):
        self.x1, self.x2, self.y, self.addr, self.wx, self.cls = x1, x2, y, addr, wx, cls

    def has(self, x):
        return self.x1 <= x <= self.x2


def subtract(segs, a, b):
    out = []
    for x1, x2 in segs:
        if b <= x1 or a >= x2:
            out.append((x1, x2))
        else:
            if a > x1:
                out.append((x1, a))
            if b < x2:
                out.append((b, x2))
    return out


def platforms(clients, mon, cfg, cat_w, cat_h):
    """Visible top edges of the windows on the monitor's workspace (+ its open special
    workspace), with room above for the cat, plus the bottom of the screen as the floor (last)."""
    mx, my = mon["x"], mon["y"]
    mw, mh = round(mon["width"] / mon["scale"]), round(mon["height"] / mon["scale"])
    ws = {mon["activeWorkspace"]["id"], mon.get("specialWorkspace", {}).get("id", 0)} - {0}
    ignored = set(cfg["ignored"])
    wins = [c for c in clients if c.get("mapped") and not c.get("hidden")
            and (c.get("workspace") or {}).get("id") in ws   # a closing window can lack its workspace id
            and not IGNORE.match(c.get("class") or "")
            and c["size"][0] >= 80]
    if any(c.get("fullscreen") == 2 for c in wins):
        return None                                    # a real fullscreen window: hide
    order = sorted((c for c in wins if c["floating"] or c["workspace"]["id"] < 0),
                   key=lambda c: c.get("focusHistoryID", 99), reverse=True)

    def z(c):                                          # tiled 0, then floating by focus, special on top
        if c["workspace"]["id"] < 0:
            return 1000 + order.index(c)
        return 100 + order.index(c) if c["floating"] else 0

    half = cat_w // 2
    bar = my + (mon.get("reserved") or [0, 0])[1]
    plats = []
    for w in wins:
        if w.get("class") in ignored:
            continue
        (x, y), (ww, _) = w["at"], w["size"]
        top = y - BORDER
        if cfg["stay_off_bar"] and top - bar < cat_h:  # right under the bar: its head would cover it
            continue
        segs = [(max(x + ROUND, mx + half), min(x + ww - ROUND, mx + mw - half))]
        for o in wins:
            if o is w or z(o) <= z(w):                 # only windows stacked above hide an edge
                continue
            (ox, oy), (ow, oh) = o["at"], o["size"]
            if oy - BORDER <= top and oy + oh + BORDER > top - cat_h:   # in the band the cat stands in
                segs = subtract(segs, ox - BORDER - half + 6, ox + ow + BORDER + half - 6)
        plats += [Plat(a, b, top, w["address"], x, w.get("class")) for a, b in segs if b - a >= 4]
    plats.append(Plat(mx + half, mx + mw - half, my + mh))       # the floor
    return plats


def card_css():
    bg, fg = "#1e1e24", "#e8e6e3"
    try:
        sp = json.load(open(os.path.expanduser("~/.cache/wal/colors.json")))["special"]
        bg, fg = sp["background"], sp["foreground"]
    except (OSError, ValueError, KeyError):
        pass
    return f"""
window.manul, window.manul > *, window.manul-card {{ background: transparent; }}
window.manul-card .card {{ background: alpha({bg}, 0.94); color: {fg}; border-radius: 12px;
    border: 1px solid alpha({fg}, 0.14); padding: 7px 12px 8px 12px; margin: 6px; }}
window.manul-card .t {{ font-weight: 700; font-size: 13px; }}
window.manul-card .b {{ font-size: 11px; color: alpha({fg}, 0.72); }}
"""


# ───────────────────────── the cat ─────────────────────────
GRAVITY = 2000              # px/s²
THROW = 380                 # px/s: let go faster than this and it flies
COLD, HOT = 8, 30           # °C, feels-like
WMO = [((0,), "clear"), ((1,), "mostly clear"), ((2,), "partly cloudy"), ((3,), "overcast"), ((45, 48), "foggy"),
       (range(51, 58), "drizzly"), (range(61, 68), "raining"), (range(71, 78), "snowing"),
       (range(80, 83), "showery"), ((85, 86), "snowing"), (range(95, 100), "stormy"), (range(0, 1000), "")]
WET = {"rain", "snow"}
TIMED = {"land", "puff", "roll", "stretch", "peek", "crouch", "eat"}   # play out, then move on
CALL_APPS = re.compile(r"hex|cava|easyeffects|pavucontrol|peak|speech", re.I)   # mic users that aren't calls


class Manul(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.ameyo.Manul")
        self.cfg = load_settings()
        self.px = min(3, max(1, int(self.cfg["size"])))
        px = self.px
        self.win_w, self.win_h = art.CROP_W * px, art.CROP_H * px
        self.feet = (art.GROUND_ROW - art.TOP) * px      # surface y of the ground line
        self.cat_w, self.cat_h = 32 * px, 15 * px         # roughly, for keeping clear of other windows
        self.head_dx = (art.HEAD_AT["stand"][0] - art.AX) * px
        self.k = px / 2                                   # distances were tuned at 2x
        self.stats = Stats()
        self.look = {}
        self.pal = {}
        self.cache = {}
        self.set_look()
        self.x = self.y = 0.0            # feet centre, global logical px
        self.facing = 1
        self.state, self.until, self.since = "idle", 0.0, 0.0
        self.act, self.act_until, self.next_act = None, 0.0, 0.0   # while sitting: groom / yawn / mew
        self.goal = None                 # walking somewhere: (x, what to do there)
        self.next_action = None          # what to do after the next landing
        self.play_until = 0.0
        self.plat = None
        self.plats = []
        self.mon = None
        self.mon_name = None
        self.ws_id = None
        self.hidden_by = set()           # fullscreen, screencast, away, moving, snooze, quiet, call
        self.casting = False             # the screen is being shared or recorded (Hyprland's screencast event)
        self.snooze_until = 0.0
        self.expr, self.expr_until = None, 0.0
        self.blink_at = time.monotonic() + 3
        self.swish_until = 0.0
        self.particles = []              # [glyph, dx, born, life]
        self.last_particle = 0.0
        self.cursor = None
        self.near_since = None
        self.asked = False
        self.hover = False
        self.held = False
        self.loose, self.still_since = False, 0.0           # carried after the drag gesture ended
        self.pressing = False                               # button down on it, not yet a drag
        self.pets = []
        self.music = False
        self.low_battery = False
        self.sleepy = False              # hypridle says nobody is around
        self.sleep_at = 0.0
        self.slept_at = 0.0
        self.jump = None
        self.after_land = None
        self.vy = 0.0
        self.walk_t = 0.0
        self.shown = None
        self.key = ("stand",)
        self.region_key = None
        self.last_tick = time.monotonic()
        self.tick_id = None
        self.margins = None
        self.arrived = False
        self.treat = None
        self.floor_ok = True
        self.trail = []                  # recent pointer samples while carried, for throwing
        self.vx = 0.0
        self.bonks = 0
        self.ride_until, self.riding_since = 0.0, None     # its window is being moved
        self.hover_since = 0.0
        self.card = None                 # the little hover card
        self.weather = None              # {"temp", "desc", "kind"} from Open-Meteo
        self.moth = None
        self.next_drop, self.drops = 0.0, 0

    # ── look
    def set_look(self):
        self.look = {"coat": art.coat_now(self.cfg["coat"]), "collar": bool(self.cfg["collar"]),
                     "hat": self.cfg["hat"], "fluff": self.cold()}
        self.pal = art.palette(self.look)
        self.cache = {}

    def sprite(self, key):
        """(surface, its bounding box in surface px before mirroring) for a pose key."""
        if key not in self.cache:
            rows = art.crop(key, self.look)
            xs = [x for r in rows for x, ch in enumerate(r) if ch != "."]
            ys = [y for y, r in enumerate(rows) if r.strip(".")]
            px = self.px
            box = (min(xs) * px, min(ys) * px, (max(xs) + 1) * px, (max(ys) + 1) * px)
            self.cache[key] = (art.to_surface(rows, self.pal), box)
        return self.cache[key]

    def glyph(self, name):
        key = ("glyph", name)
        if key not in self.cache:
            self.cache[key] = (art.to_surface(art.glyph_rows(name), self.pal), None)
        return self.cache[key][0]

    # ── setup
    def do_activate(self):
        self.hold()
        prov = Gtk.CssProvider()
        prov.load_from_string(card_css())
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self.win, self.area = self.layer("manul", self.win_w, self.win_h, self.draw)
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda *_: self.set_hover(True))
        motion.connect("leave", lambda *_: self.set_hover(False))
        self.area.add_controller(motion)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self.on_press)
        drag.connect("drag-update", self.on_drag)
        drag.connect("drag-end", self.on_release)
        self.area.add_controller(drag)
        menu = Gtk.GestureClick(button=3)                 # right-click: its settings
        menu.connect("pressed", lambda *_: self.open_settings())
        self.area.add_controller(menu)
        self.win.connect("map", lambda *_: self.update_region(force=True))

        self.refresh()
        self.win.present()
        if self.hidden_by:
            self.win.set_visible(False)
        self.listen_hyprland()
        self.listen_socket()
        self.listen_music()
        self.listen_notifications()
        self.check_battery()
        GLib.timeout_add_seconds(60, self.check_battery)
        GLib.timeout_add_seconds(30, self.stats.save)
        GLib.timeout_add_seconds(5, self.check_hours)
        GLib.timeout_add(200, self.poll)
        GLib.timeout_add_seconds(60, self.maybe_moth)
        GLib.timeout_add_seconds(4, lambda: self.check_weather() and False)
        GLib.timeout_add_seconds(1800, self.check_weather)
        try:                                              # save the stats on the way out
            gi.require_version("GLibUnix", "2.0")
            from gi.repository import GLibUnix
            add_signal = GLibUnix.signal_add
        except (ValueError, ImportError):
            add_signal = GLib.unix_signal_add
        add_signal(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.on_term)
        add_signal(GLib.PRIORITY_DEFAULT, signal.SIGINT, self.on_term)
        self.check_hours()
        self.schedule(30)

    def layer(self, namespace, w, h, draw):
        win = Gtk.ApplicationWindow(application=self)
        win.add_css_class("manul")
        win.set_default_size(w, h)
        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, namespace)
        LayerShell.set_layer(win, LayerShell.Layer.TOP)        # under fullscreen windows
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(win, -1)
        LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
        LayerShell.set_anchor(win, LayerShell.Edge.LEFT, True)
        area = Gtk.DrawingArea(content_width=w, content_height=h)
        area.set_draw_func(draw)
        win.set_child(area)
        return win, area

    def on_term(self):
        self.stats.save()
        self.quit()
        return False

    def open_settings(self):
        env = relaunch_env()
        env.pop("LD_PRELOAD", None)                    # a plain window: no layer-shell needed
        subprocess.Popen(relaunch("settings", argv_only=True), env=env, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def update_region(self, force=False):
        """Only the cat itself catches the pointer; the room around it is click-through.
        While it's carried the whole surface does: the surface moves under a held button, and if
        the pointer slips outside the region Hyprland sends a leave and GTK ends the drag."""
        rk = (self.key, self.facing, self.held or self.pressing)
        if rk == self.region_key and not force:
            return
        surf = self.win.get_surface()
        if not surf:
            return
        self.region_key = rk
        if self.held or self.pressing:
            surf.set_input_region(cairo.Region(cairo.RectangleInt(0, 0, self.win_w, self.win_h)))
            return
        x0, y0, x1, y1 = self.sprite(self.key)[1]
        if self.facing < 0:
            x0, x1 = self.win_w - x1, self.win_w - x0
        surf.set_input_region(cairo.Region(cairo.RectangleInt(x0 + 2, y0 + 2, max(1, x1 - x0 - 4),
                                                              max(1, y1 - y0 - 4))))

    # ── world
    def pick_monitor(self, mons):
        cands = [m for m in mons if not self.cfg["monitor"] or m["name"] == self.cfg["monitor"]]
        cands.sort(key=lambda m: not m.get("focused"))
        if self.cfg["follow"]:
            return cands[0] if cands else None
        return next((m for m in cands if m["activeWorkspace"]["id"] in self.cfg["workspaces"]), None)

    def refresh(self):
        mons = hypr("monitors") or []
        clients = hypr("clients")
        if clients is None:
            return False
        mon = self.pick_monitor(mons)
        self.set_hidden("away", mon is None)
        if mon is None:
            return False
        if mon["name"] != self.mon_name:
            self.mon_name = mon["name"]
            dmons = Gdk.Display.get_default().get_monitors()
            for i in range(dmons.get_n_items()):
                if dmons.get_item(i).get_connector() == mon["name"]:
                    LayerShell.set_monitor(self.win, dmons.get_item(i))
                    if self.treat:
                        LayerShell.set_monitor(self.treat["win"], dmons.get_item(i))
            self.margins = None
        self.mon = mon
        plats = platforms(clients, mon, self.cfg, self.cat_w, self.cat_h)
        self.set_hidden("fullscreen", plats is None)
        self.plats = plats or []
        self.floor_ok = self.cfg["floor"] or len(self.plats) == 1
        if plats is None:
            return False
        ws = mon["activeWorkspace"]["id"]
        if self.ws_id is not None and ws != self.ws_id and self.arrived:
            old, self.ws_id = self.ws_id, ws           # one of its other workspaces, or following you
            self.drop_treat_now()
            self.drop_moth()
            self.move_in(1 if ws > old else -1)
            return False
        self.ws_id = ws
        if self.treat and self.treat["plat"] is not None:
            self.check_treat_plat()
        if self.moth and self.moth["plat"] is not None and self.moth["phase"] == "land":
            m = self.moth
            if not any(p.addr == m["plat"].addr and p.has(m["x"]) and abs(p.y - m["plat"].y) < 3 for p in self.plats):
                self.moth_flee()                       # its window went away
        if self.state in ("jump", "fall", "held", "crouch", "fly"):
            return False
        if not self.arrived:
            self.arrived = True
            self.arrive()
            return False
        # keep standing on the same window: ride along when it moves, fall when it's gone
        if self.plat is not None:
            if self.plat.addr is None:
                floor = self.plats[-1]
                self.plat, self.y = floor, floor.y
                self.x = min(max(self.x, floor.x1), floor.x2)
                return False
            rel = self.x - self.plat.wx
            for p in self.plats:
                if p.addr == self.plat.addr and p.has(p.wx + rel):
                    if (p.wx, p.y) != (self.plat.wx, self.plat.y):    # its window is moving: ride it
                        now = time.monotonic()
                        self.ride_until = now + 0.45
                        self.riding_since = self.riding_since or now
                    self.x, self.y, self.plat = p.wx + rel, p.y, p
                    return False
            for p in self.plats:                       # moved a little: nearest point on its window
                if p.addr == self.plat.addr and abs(p.y - self.y) < 2 and min(abs(p.x1 - self.x), abs(p.x2 - self.x)) < 6:
                    self.x, self.plat = min(max(self.x, p.x1), p.x2), p
                    return False
            gone = self.plat
            self.fall()
            self.add_particle("!")                     # whoa
            if not any(p.addr == gone.addr for p in self.plats):
                self.stats.add("falls")
                self.stats.log(f"Fell off {nice_class(gone.cls)} when it went away")
        return False

    def poll(self):
        self.refresh()
        if not self.hidden_by:
            c = hypr("cursorpos")
            self.cursor = (c["x"], c["y"]) if c else None
        # while its window is being dragged around, look much more often so the ride is smooth
        GLib.timeout_add(33 if time.monotonic() < self.ride_until else 200, self.poll)
        return False

    def set_hidden(self, why, on):
        before = bool(self.hidden_by)
        (self.hidden_by.add if on else self.hidden_by.discard)(why)
        if bool(self.hidden_by) != before and hasattr(self, "win"):
            self.win.set_visible(not self.hidden_by)
            if self.treat:
                self.treat["win"].set_visible(not self.hidden_by)
            if self.moth:                              # (a screenshot hides it for a moment too)
                self.moth["win"].set_visible(not self.hidden_by)
            if self.hidden_by:
                self.hide_card()
            if not self.hidden_by:
                self.shown = self.margins = self.region_key = None
                self.last_tick = time.monotonic()
                self.schedule(30)

    def check_hours(self):
        """Quiet hours, the snooze, and (if asked) calls."""
        h = time.localtime().tm_hour
        self.set_hidden("quiet", bool(self.cfg["quiet"]) and in_hours(h, self.cfg["quiet_from"], self.cfg["quiet_to"]))
        if self.snooze_until and time.time() >= self.snooze_until:
            self.snooze_until = 0.0
            self.set_hidden("snooze", False)
        if self.cfg["hide_in_calls"]:
            try:
                p = Gio.Subprocess.new(["pactl", "-f", "json", "list", "source-outputs"],
                                       Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
                p.communicate_utf8_async(None, None, self.on_mic)
            except GLib.Error:
                pass
        else:
            self.set_hidden("call", False)
        return True

    def on_mic(self, proc, res):
        try:
            _, out, _ = proc.communicate_utf8_finish(res)
            users = [o.get("properties", {}) for o in json.loads(out or "[]")]
            call = any(not CALL_APPS.search(u.get("application.name", "") + " " + u.get("application.process.binary", ""))
                       for u in users)
        except (GLib.Error, ValueError):
            call = False
        self.set_hidden("call", call)

    def arrive(self):
        """First time on screen: peeks over the top edge of a window, then climbs up."""
        top = [p for p in self.plats[:-1] if p.x2 - p.x1 > 40] or self.plats
        p = random.choice(top)
        self.plat, self.x, self.y = p, random.uniform(p.x1, p.x2), p.y
        self.facing = random.choice((-1, 1))
        self.set_state("peek", 1.8)
        self.stats.log(f"Arrived on workspace {self.ws_id}")

    def move_in(self, side):
        """Another of its workspaces came up: duck out, then hop in from the side you came from."""
        if self.held:
            return
        self.set_hidden("moving", True)
        self.state, self.plat, self.jump, self.goal = "away", None, None, None

        def go():
            self.refresh()
            if not self.plats:
                self.set_hidden("moving", False)
                return False
            mx, mw = self.mon["x"], round(self.mon["width"] / self.mon["scale"])
            edge = mx + self.cat_w // 2 if side > 0 else mx + mw - self.cat_w // 2
            tx = edge + side * random.uniform(80, 160) * self.k
            ok = [p for p in self.plats if p.has(tx) and (self.floor_ok or p.addr)] or [self.plats[-1]]
            target = min(ok, key=lambda p: p.y)
            self.x, self.y, self.facing = edge, target.y - 50 * self.k, side
            self.start_jump(target, tx, lift=30 * self.k, crouch=False)
            self.set_hidden("moving", False)
            return False
        GLib.timeout_add(320, go)

    # ── states
    def set_state(self, state, secs=0.0):
        now = time.monotonic()
        if self.state in ("sleep", "nap") and state not in ("sleep", "nap"):
            mins = (now - self.slept_at) / 60
            self.stats.add("naps")
            self.stats.log(f"Napped for {mins:.0f} min" if mins >= 1 else "Had a little doze")
        if state in ("sleep", "nap") and self.state not in ("sleep", "nap"):
            self.slept_at = now
        self.state, self.until, self.since = state, now + secs, now
        if state == "sit":
            self.act, self.next_act = None, now + random.uniform(2, 5)
        self.schedule(30)

    def fall(self):
        self.state, self.vy, self.plat, self.jump = "fall", 0.0, None, None
        self.since = time.monotonic()

    def start_jump(self, target, tx, lift=None, crouch=True):
        tx = min(max(tx, target.x1), target.x2)
        dist = abs(tx - self.x) + abs(target.y - self.y)
        if abs(tx - self.x) > 1:
            self.facing = 1 if tx > self.x else -1
        if lift is None:
            lift = 28 * self.k + max(0, self.y - target.y) * 0.55
        self.jump = dict(x0=self.x, y0=self.y, x1=tx, y1=target.y, lift=lift, t=0.0,
                         T=0.38 + dist / 1400, target=target, hop=not crouch)
        if crouch:
            self.set_state("crouch", 0.18)             # gathers itself first
        else:
            self.state, self.plat = "jump", None
        self.schedule(30)

    def land(self, p, hard=False):
        self.plat, self.y = p, p.y
        if hard:                                       # a long fall: dizzy for a moment
            self.set_state("land", 1.1)
            self.expr, self.expr_until = "dizzy", time.monotonic() + 1.1
            self.add_particle("star", -6)
            self.add_particle("star", 8)
            self.stats.add("dizzy")
            self.stats.log("Dizzy landing")
        else:
            self.set_state("land", 0.2)
        if self.after_land in ("grumpy", "thrown"):
            if not hard:
                self.expr, self.expr_until = "grumpy", time.monotonic() + 2.5
            self.add_particle("anger")
            self.stats.add("carried")
            if self.after_land == "thrown":
                self.stats.add("throws")
                self.stats.log("Got thrown across the screen" + (", bonked the edge" if self.bonks else ""))
            else:
                self.stats.log("Carried around, then sulked")
        self.after_land = None

    def energy(self):
        """0..1: the setting, less when sleepy, more when happy."""
        d = self.stats.d
        e = self.cfg["energy"] * 2 * (1 - 0.6 * d["sleepiness"]) * (0.75 + 0.5 * d["happiness"]) / 1.5 + 0.1
        return max(0.05, min(1.0, e * (0.55 if self.hot() else 1.0)))

    def night(self):
        return in_hours(time.localtime().tm_hour, self.cfg["night_from"], self.cfg["night_to"])

    def choose(self):
        """What next, from standing still."""
        now = time.monotonic()
        if self.play_until > now:
            self.set_state("play", self.play_until - now)
            return
        if self.treat and self.treat["plat"] is not None:   # a fish is waiting
            self.chase_treat()
            if self.state in ("goto", "crouch", "eat"):
                return
        if self.sleepy:
            self.set_state("loaf", 3600)
            return
        if self.plat and self.plat.addr is None and not self.floor_ok:     # the floor is off-limits
            ups = [p for p in self.plats if p.addr]
            if ups:
                p = min(ups, key=lambda p: min(abs(p.x1 - self.x), abs(p.x2 - self.x)))
                self.start_jump(p, self.x)
                return
        if self.wet() and not self.sheltered() and random.random() < 0.6 and self.go_shelter():
            return
        sleepy = self.stats.d["sleepiness"]
        if self.state == "loaf" and random.random() < (0.5 if self.night() else 0.15) + sleepy * 0.5:
            self.set_state("nap", random.uniform(30, 90))       # dozes off for a bit
            return
        e = self.energy()
        weights = [("walk", 0.15 + 0.4 * e), ("sit", 0.22), ("loaf", 0.1 + 0.3 * (1 - e) + (0.12 if self.night() else 0)),
                   ("jump", 0.04 + 0.2 * e), ("idle", 0.15)]
        r = random.uniform(0, sum(w for _, w in weights))
        pick = "idle"
        for name, w in weights:
            r -= w
            if r <= 0:
                pick = name
                break
        if pick == "walk":
            self.set_state("walk", random.uniform(2, 7))
            self.facing = random.choice((-1, 1))
        elif pick == "sit":
            self.set_state("sit", random.uniform(6, 20))
        elif pick == "loaf":
            self.set_state("loaf", random.uniform(8, 25))
        elif pick == "jump":
            target = self.jump_target(random.choice((-1, 1)))
            if target:
                self.start_jump(*target)
            else:
                self.set_state("idle", random.uniform(2, 5))
        else:
            self.set_state("idle", random.uniform(2, 6))
        if self.state == "idle" and now - self.swish_until > 6 and random.random() < 0.5:
            self.swish_until = now + 1.0

    def jump_target(self, d):
        best = []
        k = self.k
        for p in self.plats:
            if p is self.plat or (self.plat and p.addr == self.plat.addr and p.y == self.plat.y):
                continue
            if p.addr is None and not self.floor_ok:
                continue
            tx = min(max(self.x + d * random.uniform(40, 150) * k, p.x1), p.x2)
            dx, dy = tx - self.x, p.y - self.y
            if d * dx < 0 or abs(dx) > 280 * k or dy < -220 * k or dy > 380 * k or (abs(dx) < 16 and abs(dy) < 16):
                continue
            best.append((abs(dx) + abs(dy), p, tx))
        if not best:
            return None
        best.sort(key=lambda b: b[0])
        _, p, tx = random.choice(best[:2])
        return p, tx

    def plat_under(self, x, y):
        """The edge at x that's at or below y (what the cat would land on), floor last."""
        under = [p for p in self.plats if p.has(x) and p.y >= y - 10 and (p.addr or self.floor_ok)]
        return min(under, key=lambda p: p.y) if under else self.plats[-1] if self.plats else None

    def go_to(self, p, x, then=None):
        """Walk (same edge) or jump (another one) to x on p, then call `then`."""
        x = min(max(x, p.x1), p.x2)
        if self.plat is not None and p.addr == self.plat.addr and abs(p.y - self.plat.y) < 3:
            self.goal = (x, then)
            self.set_state("goto", 30)
            self.facing = 1 if x > self.x else -1
        else:
            self.next_action = then
            self.start_jump(p, x)

    def react(self, eyes, secs, particle=None):
        self.expr, self.expr_until = eyes, time.monotonic() + secs
        if particle:
            self.add_particle(particle)
        self.schedule(30)

    def add_particle(self, name, dx=None, life=1.4):
        self.particles.append([name, random.uniform(-4, 4) if dx is None else dx, time.monotonic(), life])
        self.last_particle = time.monotonic()

    def cheer(self, amount):
        d = self.stats.d
        d["happiness"] = min(1.0, d["happiness"] + amount)

    # ── the loop
    def schedule(self, ms):
        if self.tick_id is not None:
            GLib.source_remove(self.tick_id)
        self.tick_id = GLib.timeout_add(ms, self.tick)

    def tick(self):
        self.tick_id = None
        now = time.monotonic()
        dt = min(now - self.last_tick, 0.1)
        self.last_tick = now
        if self.hidden_by:
            return False
        self.moods(dt)
        moving = self.step(now, dt)
        self.step_treat(dt)
        self.particles = [p for p in self.particles if now - p[2] < p[3]]
        self.place()
        self.redraw(now)
        self.step_moth(now, dt)
        self.card_tick(now)
        busy = (moving or self.particles or self.held or self.expr or self.state in TIMED or self.treat
                or self.act == "groom" or now < self.swish_until or now < self.ride_until or self.moth
                or self.state in ("goto", "play", "fly", "stalk", "wiggle"))
        self.schedule(33 if busy else 150)
        return False

    def moods(self, dt):
        d = self.stats.d
        if self.state in ("sleep", "nap"):
            d["sleepiness"] = max(0.0, d["sleepiness"] - dt / 600)
        else:
            d["sleepiness"] = min(1.0, d["sleepiness"] + dt / 2700)
        d["happiness"] += (0.45 - d["happiness"]) * min(1.0, dt / 14400)
        if self.plat is not None and self.plat.addr and self.state not in ("jump", "fall", "held", "fly"):
            wt = d["window_time"]
            name = nice_class(self.plat.cls)
            wt[name] = wt.get(name, 0) + dt

    def step(self, now, dt):
        """Advance the cat; True while it's moving (the loop then runs at 30 fps)."""
        k = self.k
        if self.held:
            self.follow_pointer()
            if self.loose and now - self.still_since > 0.35:
                self.put_down()                        # lost the button: put it down once you stop
            return True
        if self.state == "fly":
            return self.step_fly(now, dt)
        if self.state == "fall":
            y0 = self.y
            self.vy = min(self.vy + GRAVITY * dt, 1600)
            self.y += self.vy * dt
            for p in sorted(self.plats, key=lambda p: p.y):
                if p.has(self.x) and y0 <= p.y <= self.y and (p.addr or self.floor_ok or p is self.plats[-1]):
                    self.land(p, hard=self.vy > 900)
                    break
            else:
                if self.plats and self.y > self.plats[-1].y:      # below the floor somehow
                    self.land(self.plats[-1], hard=True)
            return True
        if self.state == "crouch":
            if now > self.until and self.jump:
                self.state, self.plat = "jump", None
            return True
        if self.state == "jump":
            j = self.jump
            j["t"] += dt
            t = min(j["t"] / j["T"], 1.0)
            self.x = j["x0"] + (j["x1"] - j["x0"]) * t
            self.y = j["y0"] + (j["y1"] - j["y0"]) * t - j["lift"] * 4 * t * (1 - t)
            if t >= 1.0:
                p = j["target"]
                live = [q for q in self.plats if q.addr == p.addr and q.has(self.x) and abs(q.y - p.y) < 3]
                if live or p.addr is None:
                    spot = live[0] if live else self.plats[-1]
                    if j["hop"]:
                        self.plat, self.y = spot, spot.y
                        self.set_state("play" if self.play_until > now else "idle", random.uniform(1, 2))
                    else:
                        self.land(spot)
                    if j.get("then"):
                        j["then"]()
                else:
                    self.fall()                        # the edge left while it was in the air
            return True
        if self.plat is None:
            self.fall()
            return True
        if now < self.ride_until and self.state in ("idle", "walk", "sit", "loaf", "goto"):
            return True                                # holds on while its window moves
        if self.riding_since:
            if now - self.riding_since > 1.0:          # that was fun
                self.react("sparkle", 1.0, "sparkle")
                self.stats.log(f"Rode {nice_class(self.plat.cls)} around", merge="ride")
            self.riding_since = None
        if self.state in ("stalk", "wiggle"):
            return self.step_hunt(now, dt)

        if self.state in ("land", "puff", "roll", "stretch", "peek", "eat"):
            if now > self.until:
                if self.state == "peek":               # climbs up onto the edge
                    self.start_jump(self.plat, self.x, lift=14 * k, crouch=False)
                    self.jump["T"] = 0.3
                elif self.state == "stretch":
                    self.set_state("idle", random.uniform(1.5, 3))
                    self.react("sparkle", 1.2, "sparkle")
                elif self.state == "puff":
                    self.set_state("loaf", random.uniform(5, 10))
                    self.react("grumpy", 2.0, "anger")
                elif self.state == "eat":
                    self.finish_treat()
                elif self.next_action:
                    action, self.next_action = self.next_action, None
                    self.set_state("idle", 1)
                    action()
                elif self.play_until > now:
                    self.set_state("play", self.play_until - now)
                else:
                    self.set_state("idle", random.uniform(1, 2.5))
            return self.state in ("jump", "goto", "play")

        if self.state in ("sleep", "nap"):
            if (self.state == "sleep" and not self.sleepy) or (self.state == "nap" and now > self.until):
                self.set_state("stretch", 1.3)        # wakes with a big stretch
            elif now - self.last_particle > 1.3:
                self.add_particle("z" if random.random() < 0.6 else "Z", life=2.2)
            return False
        if self.sleepy and self.state in ("idle", "loaf", "walk", "sit", "goto"):
            if self.state != "loaf":
                self.set_state("loaf", 3600)          # lies down first, then dozes off
            if now > self.sleep_at:
                self.set_state("sleep", 3600)
                self.stats.log("Fell asleep while you were away")
            return False

        if self.state == "goto":
            gx, then = self.goal or (self.x, None)
            self.walk_t += dt * 2
            step = 2.4 * self.cfg["walk_speed"] * k * dt
            if abs(gx - self.x) <= step:
                self.x, self.goal = gx, None
                self.set_state("idle", random.uniform(1, 2))
                if then:
                    then()
            else:
                self.facing = 1 if gx > self.x else -1
                self.x += self.facing * step
                self.stats.add("distance", step)
            return True
        if self.state == "play":
            return self.step_play(now, dt)

        near = self.cursor_near()
        if near:
            self.near_since = self.near_since or now
            if now - self.near_since > 3 and not self.asked and self.state in ("idle", "sit", "loaf"):
                self.asked = True
                self.react("up", 1.5, "?")            # what are you doing?
        else:
            self.near_since, self.asked = None, False
        if near and self.state == "walk" and random.random() < 0.02:
            self.set_state("idle", random.uniform(2, 4))          # stops to look at you
        if self.music and self.cfg["react_music"] and self.state in ("idle", "loaf", "sit") and now - self.last_particle > 3.5:
            self.add_particle("note", life=1.8)
        if self.battery_low() and self.state in ("idle", "loaf", "sit") and now - self.last_particle > 20:
            self.add_particle("sweat")
        if self.hot() and self.state in ("idle", "loaf", "sit") and now - self.last_particle > 14:
            self.add_particle("sweat")
        self.step_weather(now)
        self.notice_moth(now)
        if self.state not in ("idle", "loaf", "sit", "walk"):
            return self.state in ("walk", "jump", "fall", "crouch", "goto", "stalk")

        if self.state == "sit":
            if self.act and now > self.act_until:
                self.act, self.next_act = None, now + random.uniform(3, 9)
            elif not self.act and now > self.next_act:
                r = random.random()
                self.act = "groom" if r < 0.6 else "yawn" if r < 0.85 else "mew"
                self.act_until = now + {"groom": random.uniform(2.5, 4.5), "yawn": 1.3, "mew": 0.8}[self.act]
        if self.state == "walk":
            self.walk_t += dt
            step = self.cfg["walk_speed"] * k * dt
            nx = self.x + self.facing * step
            if self.plat.has(nx):
                self.x = nx
                self.stats.add("distance", step)
            else:                                      # reached the end of the edge
                self.x = min(max(nx, self.plat.x1), self.plat.x2)
                target = self.jump_target(self.facing) if random.random() < 0.6 else None
                if target:
                    self.start_jump(*target)
                elif random.random() < 0.25 and self.plat.addr is not None and self.can_drop():
                    self.x += self.facing * 6          # steps off the edge
                    self.fall()
                else:
                    self.facing = -self.facing
            if now > self.until and self.state == "walk":
                self.choose()
            return self.state in ("walk", "jump", "fall", "crouch")
        if now > self.until and not (near and self.state != "loaf"):
            self.choose()
        return self.state in ("walk", "jump", "fall", "crouch")

    def step_play(self, now, dt):
        """Chasing the pointer like a laser dot: runs along an edge, jumps to the one under it, pounces."""
        if now > self.play_until:
            self.play_until = 0.0
            self.set_state("loaf", random.uniform(8, 14))
            self.react("sleepy", 6)
            d = self.stats.d
            d["sleepiness"] = min(1.0, d["sleepiness"] + 0.1)
            self.cheer(0.2)
            self.stats.add("plays")
            self.stats.log("Played chase for 30 s, then flopped down")
            return False
        if not self.cursor:
            return False
        cx, cy = self.cursor
        target = self.plat_under(cx, cy)
        if target is None:
            return False
        if target.addr == self.plat.addr and abs(target.y - self.plat.y) < 3:
            gx = min(max(cx, self.plat.x1), self.plat.x2)
            if abs(gx - self.x) < 10 * self.k:
                if now - self.since > 0.8:             # pounce!
                    self.add_particle("sparkle")
                    self.since = now
                    self.start_jump(self.plat, self.x, lift=20 * self.k, crouch=False)
                    self.jump["T"] = 0.32
                    self.expr, self.expr_until = "happy", now + 0.5
                return True
            self.facing = 1 if gx > self.x else -1
            step = 3 * self.cfg["walk_speed"] * self.k * dt
            self.x += self.facing * min(step, abs(gx - self.x))
            self.walk_t += dt * 2.5
            self.stats.add("distance", step)
        elif now - self.since > 0.5:
            self.since = now
            self.start_jump(target, cx)
        return True

    def can_drop(self):
        x = self.x + self.facing * 6
        return any(p.has(x) and p.y > self.y + 40 and (p.addr or self.floor_ok) for p in self.plats)

    def cursor_near(self):
        if not self.cursor or not self.cfg["react_pointer"]:
            return False
        dx, dy = self.cursor[0] - (self.x + self.facing * self.head_dx), self.cursor[1] - (self.y - 15 * self.px)
        return abs(dx) < 160 and abs(dy) < 120

    def battery_low(self):
        return self.low_battery and self.cfg["react_battery"]

    # ── the treat (a fish that drops from the top of the screen)
    def drop_treat(self):
        if not self.mon or self.hidden_by or self.treat:
            return
        mx, mw = self.mon["x"], round(self.mon["width"] / self.mon["scale"])
        cx = self.cursor[0] if self.cursor and mx <= self.cursor[0] < mx + mw else self.x + random.uniform(-200, 200)
        cx = min(max(cx, mx + 40), mx + mw - 40)
        fw, fh = len(art.FISH[0]) + 2, len(art.FISH) + 2
        win, area = self.layer("manul-treat", fw * self.px, fh * self.px, self.draw_treat)
        dmons = Gdk.Display.get_default().get_monitors()
        for i in range(dmons.get_n_items()):
            if dmons.get_item(i).get_connector() == self.mon_name:
                LayerShell.set_monitor(win, dmons.get_item(i))
        win.connect("map", lambda w: w.get_surface().set_input_region(cairo.Region()))   # click-through
        self.treat = {"win": win, "area": area, "x": cx, "y": self.mon["y"] + 10, "vy": 0.0, "plat": None,
                      "w": fw * self.px, "h": fh * self.px, "margins": None}
        self.place_treat()
        win.present()
        self.react("wide", 1.0, "!")
        self.schedule(30)

    def draw_treat(self, area, cr, w, h):
        cr.scale(self.px, self.px)
        cr.set_source_surface(self.glyph("fish"), 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint()

    def place_treat(self):
        t = self.treat
        ml = round(t["x"] - t["w"] / 2) - self.mon["x"]
        mt = round(t["y"] - t["h"] + self.px) - self.mon["y"]
        if (ml, mt) != t["margins"]:
            t["margins"] = (ml, mt)
            LayerShell.set_margin(t["win"], LayerShell.Edge.LEFT, ml)
            LayerShell.set_margin(t["win"], LayerShell.Edge.TOP, mt)

    def step_treat(self, dt):
        t = self.treat
        if not t or not self.mon:
            return
        if t["plat"] is None:                          # falling
            y0 = t["y"]
            t["vy"] = min(t["vy"] + GRAVITY * dt, 1400)
            t["y"] += t["vy"] * dt
            for p in sorted(self.plats, key=lambda p: p.y):
                if p.has(t["x"]) and y0 <= p.y <= t["y"] or p is self.plats[-1] and t["y"] >= p.y:
                    t["plat"], t["y"] = p, p.y
                    self.chase_treat()
                    break
        self.place_treat()

    def check_treat_plat(self):
        t = self.treat
        if not any(p.addr == t["plat"].addr and p.has(t["x"]) and abs(p.y - t["plat"].y) < 3 for p in self.plats):
            t["plat"], t["vy"] = None, 0.0             # its window went away: it falls again

    def chase_treat(self):
        if self.state in ("held", "sleep", "nap", "jump", "crouch", "fall", "fly") or not self.treat:
            return
        t = self.treat
        side = -1 if t["x"] > self.x else 1           # stop just before it, facing it
        self.go_to(t["plat"], t["x"] + side * 22 * self.k, then=self.eat_treat)

    def eat_treat(self):
        if not self.treat or self.treat["plat"] is None:
            return
        self.facing = 1 if self.treat["x"] > self.x else -1
        self.set_state("eat", 1.4)

    def finish_treat(self):
        self.drop_treat_now()
        self.set_state("sit", random.uniform(6, 12))
        self.react("happy", 1.6, "heart")
        self.cheer(0.25)
        self.stats.add("treats")
        self.stats.log("Ate a treat")

    def drop_treat_now(self):
        if self.treat:
            self.treat["win"].destroy()
            self.treat = None

    # ── drawing
    def eyes(self, now):
        if self.expr and now < self.expr_until:
            return self.expr
        self.expr = None
        if self.hover:
            return "happy"
        if now > self.blink_at:
            if now > self.blink_at + 0.14:
                self.blink_at = now + random.uniform(2.5, 6)
            return "blink"
        if self.state in ("stalk", "wiggle") and self.moth:
            return self.look_dir((self.moth["x"], self.moth["y"] - 4), 9999) or "wide"
        if self.state in ("idle", "loaf", "sit", "walk", "goto", "play") and self.cfg["react_pointer"] and self.cursor:
            d = self.look_dir(self.cursor, 520)
            if d and not (self.state == "loaf" and self.night() and d == "open"):
                return d
        if self.battery_low() or (self.state == "loaf" and self.night()):
            return "sleepy"
        return "open"

    def look_dir(self, point, reach):
        """Which way its pupils go to look at a point: up / down / left / right / open (None: too far)."""
        dx = point[0] - (self.x + self.facing * self.head_dx)
        dy = point[1] - (self.y - 15 * self.px)
        if dx * dx + dy * dy > reach * reach:
            return None
        if dy < -40 and -dy > abs(dx) * 0.9:
            return "up"
        if dy > 40 and dy > abs(dx) * 0.9:
            return "down"
        if abs(dx) > 18:                               # mirrored when it faces left
            return "right" if (dx > 0) == (self.facing > 0) else "left"
        return "open"

    def current_key(self, now):
        s = self.state
        if self.held:
            return ("held",)
        if s == "fly":
            return ("flail", int(now / 0.1) % 2)
        if s == "stalk":
            return ("crouch", self.eyes(now), int(self.walk_t / 0.3) % 2)
        if s == "wiggle":
            return ("crouch", "wide", 1 if int(now / 0.09) % 2 else -1)
        if now < self.ride_until and s in ("idle", "walk", "sit", "loaf", "goto"):
            return ("crouch", "wide")                  # bracing on a moving window
        if s in ("fall", "roll", "puff"):
            return (s,)
        if s == "crouch":
            return ("crouch", "wide")
        if s == "eat":
            return ("crouch", "happy" if int(now / 0.3) % 2 else "blink")
        if s == "jump":
            return ("stand", "happy") if self.jump and self.jump["hop"] else ("jump",)
        if s == "land":
            return ("land", "dizzy" if self.expr == "dizzy" else "squeeze")
        if s == "peek":
            return ("peek", self.eyes(now))
        if s == "stretch":
            return ("stretch", 0 if now - self.since < 0.45 else 1)
        if s in ("sleep", "nap"):
            return ("sleep", int(now / 1.2) % 2)
        bob = 1 if self.music and self.cfg["react_music"] and int(now / 0.42) % 2 else 0
        if s == "loaf":
            if self.hot():                             # too hot: flat out, tongue out
                return ("flop", "sleepy" if self.eyes(now) == "open" else self.eyes(now))
            return ("loaf", self.eyes(now), bob)
        if s == "sit":
            if self.act == "groom":
                up = int(now / 0.28) % 2
                return ("sit", "blink" if up else "happy", "tongue" if up else "closed", (6, 5) if up else (6, 7))
            if self.act == "yawn":
                return ("sit", "squeeze", "open")
            if self.act == "mew":
                return ("sit", "happy", "open")
            return ("sit", self.eyes(now), "closed", None, bob)
        eyes = self.eyes(now)
        if s in ("walk", "goto", "play") and not (s == "play" and self.walk_t == 0):
            i = int(self.walk_t / 0.14) % 4
            return ("stand", eyes, "closed", art.SWISH[i], i)
        if self.expr == "wide":
            tail = "up"                                # a notification: tail high
        elif now < self.swish_until:
            tail = art.SWISH[int(now / 0.25) % 4]
        else:
            tail = "hook"
        return ("stand", eyes, "smile" if eyes == "love" else "closed", tail, -1, bob)

    def redraw(self, now):
        key = self.current_key(now)
        drawn = (key, self.facing, len(self.particles), int(now * 15) if self.particles else 0)
        if drawn != self.shown:
            self.shown, self.key = drawn, key
            self.area.queue_draw()
            self.update_region()
        if self.treat:
            self.treat["area"].queue_draw()

    def place(self):
        if not self.mon:
            return
        ml = round(self.x - (art.AX - art.C0) * self.px) - self.mon["x"]
        mt = round(self.y - self.feet) - self.mon["y"]
        mw = round(self.mon["width"] / self.mon["scale"])
        mh = round(self.mon["height"] / self.mon["scale"])
        # negative is fine: near the edges the empty room around the cat hangs off the screen
        ml = min(max(ml, -self.win_w // 3), mw - self.win_w + self.win_w // 3)
        mt = min(max(mt, -self.feet + 20), mh - self.feet)
        if (ml, mt) != self.margins:
            self.margins = (ml, mt)
            LayerShell.set_margin(self.win, LayerShell.Edge.LEFT, ml)
            LayerShell.set_margin(self.win, LayerShell.Edge.TOP, mt)

    def draw(self, area, cr, w, h):
        now = time.monotonic()
        img, _ = self.sprite(self.key)
        px = self.px
        cr.save()
        if self.facing < 0:
            cr.translate(self.win_w, 0)
            cr.scale(-1, 1)
        cr.scale(px, px)
        cr.set_source_surface(img, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint()
        cr.restore()
        hx, hy = art.HEAD_AT[self.key[0]]
        hx = (hx - art.C0) * px
        if self.facing < 0:
            hx = self.win_w - hx
        hy = (hy - art.TOP) * px
        for name, dx, born, life in self.particles:
            t = (now - born) / life
            g = self.glyph(name)
            cr.save()
            if name in ("drop", "flake"):              # weather: comes down onto its head
                cr.translate(round(hx + dx - g.get_width() * px / 2 + (3 * px * math.sin(t * 6) if name == "flake" else 0)),
                             round(hy - 24 * px + 22 * px * t))
            else:
                cr.translate(round(hx + dx - g.get_width() * px / 2 + (6 * t if name in "zZ" else 0)),
                             round(hy - g.get_height() * px - 2 - 10 * px * t))
            cr.scale(px, px)
            cr.set_source_surface(g, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_NEAREST)
            cr.paint_with_alpha(max(0.0, min(1.0, 3 * (1 - t))))
            cr.restore()

    # ── pointer and commands
    def set_hover(self, on):
        if on and not self.hover:
            self.hover_since = time.monotonic()
        self.hover = on
        self.schedule(30)

    def follow_pointer(self):
        """Carried: hang from the scruff, just under the pointer."""
        c = hypr("cursorpos")
        if c:
            now = time.monotonic()
            cur = (c["x"], c["y"])
            if cur != self.cursor:
                self.still_since = now
            self.cursor = cur
            self.trail = [s for s in self.trail if now - s[0] < 0.12] + [(now, cur[0], cur[1])]
        if self.cursor:
            hx, hy = art.HEAD_AT["held"]
            self.x = self.cursor[0] - (hx - art.AX) * self.px * self.facing
            self.y = self.cursor[1] + (art.GROUND_ROW - hy) * self.px - 4

    def on_press(self, g, x, y):
        self.pressing = True                           # a fast first move mustn't slip off it either
        self.update_region(force=True)

    def pick_up(self):
        self.held, self.state, self.plat, self.jump, self.goal = True, "held", None, None, None
        self.loose, self.still_since = False, time.monotonic()
        self.add_particle("anger")
        self.update_region(force=True)
        self.schedule(30)

    def on_drag(self, g, dx, dy):
        if not self.held and dx * dx + dy * dy > 36:
            self.pick_up()
        if self.held:                                  # keep up with the pointer between ticks
            self.follow_pointer()
            self.place()

    def on_release(self, g, dx, dy):
        self.pressing = False
        if not self.pointer_on_me():
            # Ended with the pointer off the surface: it got away with the button still down, and
            # GTK ends the drag (even reporting a release) on the leave. Carry it anyway and put it
            # down once the pointer stops; a real release happens on the cat, since it follows.
            if not self.held:
                self.pick_up()
            self.loose, self.still_since = True, time.monotonic()
            return
        if self.held:
            self.put_down()
        else:
            self.update_region(force=True)
            self.pet()
        self.schedule(30)

    def pointer_on_me(self):
        c = hypr("cursorpos")
        if not c or not self.mon or not self.margins:
            return True
        x = c["x"] - self.mon["x"] - self.margins[0]
        y = c["y"] - self.mon["y"] - self.margins[1]
        return 0 <= x < self.win_w and 0 <= y < self.win_h

    def put_down(self):
        """Let go: it falls from there, then sulks. Let go while moving fast and it flies."""
        self.held = False
        self.after_land = "grumpy"
        self.fall()
        if not self.loose and len(self.trail) >= 2:
            (t0, x0, y0), (t1, x1, y1) = self.trail[0], self.trail[-1]
            if t1 - t0 > 0.01:
                vx, vy = (x1 - x0) / (t1 - t0), (y1 - y0) / (t1 - t0)
                speed = math.hypot(vx, vy)
                if speed > THROW:
                    f = min(1.0, 2600 / speed)
                    self.state, self.vx, self.vy, self.bonks = "fly", vx * f, vy * f, 0
                    self.after_land = "thrown"
                    self.add_particle("!")
        self.loose, self.trail = False, []
        self.update_region(force=True)
        self.schedule(30)

    def step_fly(self, now, dt):
        """Thrown: flies with the pointer's speed, bonks off the screen edges, lands on an edge."""
        mx, my = self.mon["x"], self.mon["y"]
        mw = round(self.mon["width"] / self.mon["scale"])
        half = self.cat_w / 2
        y0 = self.y
        self.vy = min(self.vy + GRAVITY * dt, 1800)
        self.vx *= max(0.0, 1 - 0.4 * dt)
        self.x += self.vx * dt
        self.y += self.vy * dt
        if abs(self.vx) > 30:
            self.facing = 1 if self.vx > 0 else -1
        if not mx + half <= self.x <= mx + mw - half:  # bonk off the side of the screen
            self.x = min(max(self.x, mx + half), mx + mw - half)
            if abs(self.vx) > 450:
                self.bonks += 1
                self.add_particle("star")
                self.expr, self.expr_until = "dizzy", now + 0.9
            self.vx = -self.vx * 0.45
        if self.y < my + 18 * self.px:                 # and off the top
            self.y = my + 18 * self.px
            if self.vy < -450:
                self.bonks += 1
                self.add_particle("star")
            self.vy = -self.vy * 0.3
        if self.vy > 0:
            for p in sorted(self.plats, key=lambda p: p.y):
                if p.has(self.x) and y0 <= p.y <= self.y and (p.addr or self.floor_ok or p is self.plats[-1]):
                    self.land(p, hard=self.vy > 900 or self.bonks > 0)
                    return True
            if self.plats and self.y > self.plats[-1].y:
                self.land(self.plats[-1], hard=True)
        return True

    def pet(self):
        now = time.monotonic()
        if self.state in ("sleep", "nap"):             # woken with a start
            self.set_state("puff", 0.9)
            self.add_particle("!")
            self.stats.log("Startled awake")
        elif self.plat is not None and self.state not in ("jump", "fall", "crouch", "held", "eat", "fly"):
            self.pets = [t for t in self.pets if now - t < 5] + [now]
            self.stats.pet()
            self.cheer(0.08)
            self.stats.log("Petted", merge="pet")
            if len(self.pets) >= 3:                    # petted a lot: rolls belly up
                self.pets = []
                self.set_state("roll", 2.6)
                self.add_particle("heart", -6)
                self.add_particle("heart", 8, life=1.8)
                self.stats.add("rolls")
                self.stats.log("Rolled over for belly rubs")
            else:                                      # a pet: a happy hop
                self.react("happy", 1.4, "heart")
                self.start_jump(self.plat, self.x, lift=16 * self.k, crouch=False)
                self.jump["T"] = 0.3

    def ready(self):
        return not self.hidden_by and self.plat is not None and not self.held and self.state not in ("jump", "fall", "crouch", "fly")

    def come(self):
        if not self.ready() or not self.cursor:
            return False
        p = self.plat_under(*self.cursor)
        if p:
            self.stats.log("Came when called")
            self.go_to(p, self.cursor[0], then=lambda: self.react("sparkle", 1.2, "heart"))
        return False

    def trick(self, name):
        if not self.ready():
            return
        if self.state in ("sleep", "nap"):
            self.set_state("stretch", 1.3)
            return
        if name == "groom":
            self.set_state("sit", 10)
            self.act, self.act_until = "groom", time.monotonic() + 4
        elif name == "stretch":
            self.set_state("stretch", 1.3)
        elif name == "roll":
            self.set_state("roll", 2.6)
            self.add_particle("heart")
            self.stats.add("rolls")
        elif name == "sit":
            self.set_state("sit", 15)

    def status(self, full=False):
        now = time.monotonic()
        on = ""
        if self.plat is not None and self.state not in ("jump", "fall", "held", "fly"):
            on = "the bottom of the screen" if self.plat.addr is None else nice_class(self.plat.cls)
        d = self.stats.d
        return {"name": self.cfg["name"], "state": self.state, "act": self.act, "key": list(self.key),
                "facing": self.facing, "on": on, "since": now - self.since, "hidden": sorted(self.hidden_by),
                "snooze_until": self.snooze_until, "sleepiness": d["sleepiness"], "happiness": d["happiness"],
                "ws": self.ws_id, "look": self.look, "treat": bool(self.treat), "weather": self.weather,
                "moth": bool(self.moth), "doing": self.doing(),
                "particles": [[n, dx, now - b, life] for n, dx, b, life in self.particles],
                "stats": d if full else None, "mon_width": round(self.mon["width"] / self.mon["scale"]) if self.mon else 1920}

    def reload(self):
        old = self.cfg
        self.cfg = load_settings()
        if int(self.cfg["size"]) != int(old["size"]):  # a new size needs new windows: start over
            self.stats.save()
            relaunch()
        self.set_look()
        self.shown = self.region_key = None
        self.set_hidden("screencast", self.casting and bool(self.cfg["hide_in_screencast"]))
        self.check_hours()
        self.refresh()
        if (self.cfg["weather"], self.cfg["weather_place"]) != (old["weather"], old["weather_place"]):
            self.check_weather()
        if not self.cfg["hunting"]:
            self.drop_moth()
        self.schedule(30)

    # ── weather
    def cold(self):
        w = getattr(self, "weather", None)
        return bool(w) and (w["temp"] <= COLD or w["kind"] == "snow")

    def hot(self):
        return bool(self.weather) and self.weather["temp"] >= HOT

    def wet(self):
        return bool(self.weather) and self.weather["kind"] in WET

    def sheltered(self):
        """Dry: on the bottom of the screen, or with another window's edge above it."""
        if self.plat is None or self.plat.addr is None:
            return True
        return any(p.has(self.x) and p.y < self.y - 30 * self.k for p in self.plats if p.addr != self.plat.addr)

    def go_shelter(self):
        """Head for somewhere dry: under a window (an edge with another edge above it), or the floor."""
        k = self.k
        spots = []
        for p in self.plats:
            if p.addr is None and not self.floor_ok:
                continue
            for x in (p.x1 + 10 * k, (p.x1 + p.x2) / 2, p.x2 - 10 * k):
                if p.addr is None or any(q.has(x) and q.y < p.y - 30 * k for q in self.plats if q.addr != p.addr):
                    spots.append((abs(x - self.x) + abs(p.y - self.y) * 0.5, p, x))
        if not spots:
            return False
        _, p, x = min(spots, key=lambda s: s[0])
        self.stats.log("Went under a window to keep dry", merge="shelter")
        self.go_to(p, x, then=lambda: self.set_state("loaf", random.uniform(20, 45)))
        return True

    def step_weather(self, now):
        """Rain or snow lands on it when it's out in the open; a few drops and it goes for shelter."""
        if not self.wet() or self.sheltered() or self.state not in ("idle", "loaf", "sit", "walk"):
            self.drops = 0
            return
        if now > self.next_drop:
            kind = "drop" if self.weather["kind"] == "rain" else "flake"
            self.particles.append([kind, random.uniform(-8, 8) * self.px, now, 0.9])
            self.next_drop = now + random.uniform(0.9, 2.2)
            self.drops += 1
            if self.drops >= 4 and random.random() < 0.5:
                self.drops = 0
                self.react("squeeze", 0.6)
                self.go_shelter()

    def weather_place(self):
        """The place from settings, or the city in the system timezone (Asia/Kolkata -> Kolkata)."""
        place = self.cfg["weather_place"].strip()
        if not place:
            tz = os.path.realpath("/etc/localtime").split("zoneinfo/")[-1]
            place = tz.split("/")[-1].replace("_", " ") if "/" in tz else ""
        return place

    def check_weather(self):
        """Open-Meteo (no key): find the place once, then the current feels-like temperature and sky."""
        place = self.weather_place() if self.cfg["weather"] else ""
        if not place:
            if self.weather:
                self.weather = None
                self.set_look()
                self.shown = None
            return True
        if getattr(self, "geo", None) and self.geo[0] == place:
            lat, lon = self.geo[1:]
            self.curl("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
                      "&current=apparent_temperature,weather_code" % (lat, lon), self.on_weather)
        else:
            self.curl("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + urllib.parse.quote(place),
                      lambda out: self.on_geo(place, out))
        return True

    def curl(self, url, done):
        try:
            p = Gio.Subprocess.new(["curl", "-sf", "-m", "15", url],
                                   Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            return

        def finish(proc, res):
            try:
                _, out, _ = proc.communicate_utf8_finish(res)
            except GLib.Error:
                return
            if out:
                done(out)
        p.communicate_utf8_async(None, None, finish)

    def on_geo(self, place, out):
        try:
            r = json.loads(out)["results"][0]
        except (ValueError, KeyError, IndexError, TypeError):
            return                                     # unknown place: no weather
        self.geo = (place, round(r["latitude"], 2), round(r["longitude"], 2))
        self.check_weather()

    def on_weather(self, out):
        try:
            cur = json.loads(out)["current"]
            temp, code = round(cur["apparent_temperature"]), int(cur["weather_code"])
        except (ValueError, KeyError, TypeError):
            return                                     # offline: keep what we had
        desc = next(d for codes, d in WMO if code in codes)
        kind = ("snow" if code in range(71, 78) or code in (85, 86)
                else "rain" if code in range(51, 68) or code in range(80, 83) or code >= 95 else "clear")
        was_cold, was_hot = self.cold(), self.hot()
        self.weather = {"temp": temp, "desc": desc, "kind": kind, "place": self.geo[0]}
        if self.cold() != was_cold:
            self.set_look()
            self.shown = None
            if self.cold():
                self.stats.log(f"Puffed up against the cold ({temp}°)")
        if self.hot() and not was_hot:
            self.stats.log(f"Too hot ({temp}°): flopped flat")

    # ── the hover card
    def card_tick(self, now):
        want = (self.cfg["hover_card"] and self.hover and now - self.hover_since > 0.6 and not self.held
                and not self.pressing and self.state not in ("fly", "fall", "jump"))
        if want and not self.card:
            self.show_card()
        elif self.card and not want:
            self.hide_card()
        if self.card:
            if now - self.card["at"] > 1.0:
                self.fill_card()
            self.place_card()

    def show_card(self):
        win = Gtk.ApplicationWindow(application=self)
        win.add_css_class("manul-card")
        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "manul-card")
        LayerShell.set_layer(win, LayerShell.Layer.TOP)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(win, -1)
        LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
        LayerShell.set_anchor(win, LayerShell.Edge.LEFT, True)
        dmons = Gdk.Display.get_default().get_monitors()
        for i in range(dmons.get_n_items()):
            if dmons.get_item(i).get_connector() == self.mon_name:
                LayerShell.set_monitor(win, dmons.get_item(i))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        box.add_css_class("card")
        title, body = Gtk.Label(xalign=0), Gtk.Label(xalign=0)
        title.add_css_class("t")
        body.add_css_class("b")
        box.append(title)
        box.append(body)
        win.set_child(box)
        win.connect("map", lambda w: w.get_surface().set_input_region(cairo.Region()))   # click-through
        self.card = {"win": win, "title": title, "body": body, "at": 0.0, "margins": None}
        self.fill_card()
        self.place_card()
        win.present()

    def hide_card(self):
        if self.card:
            self.card["win"].destroy()
            self.card = None

    def fill_card(self):
        d = self.stats.d
        h, sl = d["happiness"], d["sleepiness"]
        mood = ("Very happy" if h > 0.75 else "Content" if h > 0.5 else "A bit bored" if h > 0.3 else "Grumpy") + " · " + \
               ("very sleepy" if sl > 0.75 else "drowsy" if sl > 0.5 else "awake" if sl > 0.2 else "wide awake")
        lines = [self.doing(), mood]
        if self.weather:
            w = self.weather
            extra = (": puffed up" if self.cold() else ": flopped flat" if self.hot()
                     else ": staying dry" if self.wet() and self.sheltered() else "")
            lines.append(f"{w['temp']}° and {w['desc'].lower()}{extra}")
        self.card["title"].set_text(self.cfg["name"] or "Your Pallas cat")
        self.card["body"].set_text("\n".join(lines))
        self.card["at"] = time.monotonic()

    def place_card(self):
        win = self.card["win"]
        w, h = win.get_width() or 200, win.get_height() or 70
        mw = round(self.mon["width"] / self.mon["scale"])
        cx = self.x + self.facing * self.head_dx
        ml = min(max(round(cx - w / 2) - self.mon["x"], 4), mw - w - 4)
        mt = round(self.y - 21 * self.px - h) - self.mon["y"]
        if mt < 4:                                     # no room above (right under the bar): beside it
            mt = max(round(self.y - 10 * self.px - h / 2) - self.mon["y"], 4)
            right = round(self.x + 22 * self.px) - self.mon["x"]
            ml = right if right + w < mw - 4 else round(self.x - 22 * self.px - w) - self.mon["x"]
        if (ml, mt) != self.card["margins"]:
            self.card["margins"] = (ml, mt)
            LayerShell.set_margin(win, LayerShell.Edge.LEFT, ml)
            LayerShell.set_margin(win, LayerShell.Edge.TOP, mt)

    def doing(self):
        s = self.state
        if self.held:
            return "Being carried by the scruff"
        words = {"idle": "Standing", "walk": "Strolling", "goto": "Trotting over", "sit": "Sitting",
                 "loaf": "Flopped flat in the heat" if self.hot() else "Loafing", "nap": "Napping",
                 "sleep": "Fast asleep", "stretch": "Stretching", "play": "Chasing your pointer",
                 "eat": "Eating a treat", "stalk": "Stalking a moth", "wiggle": "About to pounce",
                 "roll": "Rolling over for belly rubs", "puff": "Startled", "land": "Landing",
                 "peek": "Peeking in", "fly": "Flying through the air", "fall": "Falling",
                 "jump": "Jumping", "crouch": "Getting ready to jump", "away": "Away"}
        w = words.get(s, s.capitalize())
        if s == "sit" and self.act == "groom":
            w = "Washing its face"
        if self.plat is not None and s not in ("fly", "fall", "jump", "crouch"):
            w += " on " + ("the bottom of the screen" if self.plat.addr is None else nice_class(self.plat.cls))
        return w

    # ── moths
    def maybe_moth(self):
        """Now and then (about every 10-20 min while it's up and about) a moth flutters in."""
        if (self.cfg["hunting"] and self.ready() and not self.sleepy and not self.night()
                and self.state not in ("sleep", "nap") and random.random() < 0.04 + 0.06 * self.energy()):
            self.spawn_moth()
        return True

    def spawn_moth(self):
        if self.moth or not self.mon or self.hidden_by or not self.plats:
            return
        k = self.k
        mx, my = self.mon["x"], self.mon["y"]
        mw = round(self.mon["width"] / self.mon["scale"])
        cands = [p for p in self.plats if (p.addr or self.floor_ok) and p.x2 - p.x1 > 30]
        if not cands:
            return
        spots = []
        for p in cands:                                # somewhere it can see, not on top of it
            for _ in range(4):
                x = random.uniform(p.x1, p.x2)
                d = abs(x - self.x) + abs(p.y - self.y)
                if 110 * k < d < 520 * k:
                    spots.append((p, x))
        p, tx = random.choice(spots) if spots else (random.choice(cands), None)
        tx = tx if tx is not None else random.uniform(p.x1, p.x2)
        side = -1 if tx - mx < mw / 2 else 1           # in from the nearer side
        g = art.glyph_rows("moth0")
        w, h = len(g[0]) * self.px, len(g) * self.px
        win, area = self.layer("manul-moth", w, h, self.draw_moth)
        dmons = Gdk.Display.get_default().get_monitors()
        for i in range(dmons.get_n_items()):
            if dmons.get_item(i).get_connector() == self.mon_name:
                LayerShell.set_monitor(win, dmons.get_item(i))
        win.connect("map", lambda w_: w_.get_surface().set_input_region(cairo.Region()))   # click-through
        self.moth = {"win": win, "area": area, "w": w, "h": h, "margins": None, "plat": p, "tx": tx,
                     "x": mx - 10 if side < 0 else mx + mw + 10, "y": p.y - random.uniform(120, 260) * k,
                     "phase": "fly", "t": 0.0, "landed": 0.0, "look_at": 0.0, "flee_at": None, "vx": 0.0}
        self.place_moth()
        win.present()
        self.schedule(30)

    def draw_moth(self, area, cr, w, h):
        m = self.moth
        if not m:
            return
        fast = m["phase"] != "land"
        frame = int(time.monotonic() / (0.07 if fast else 0.45)) % 2
        cr.scale(self.px, self.px)
        cr.set_source_surface(self.glyph(f"moth{frame}"), 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint()

    def place_moth(self):
        m = self.moth
        ml = round(m["x"] - m["w"] / 2) - self.mon["x"]
        mt = round(m["y"] - m["h"] + self.px) - self.mon["y"]
        if (ml, mt) != m["margins"]:
            m["margins"] = (ml, mt)
            LayerShell.set_margin(m["win"], LayerShell.Edge.LEFT, ml)
            LayerShell.set_margin(m["win"], LayerShell.Edge.TOP, mt)

    def step_moth(self, now, dt):
        m = self.moth
        if not m or not self.mon:
            return
        m["t"] += dt
        if m["flee_at"] is not None and now >= m["flee_at"]:
            m["flee_at"] = None
            self.moth_flee()
        if m["phase"] == "fly":                        # flutters toward its spot in a wobbly line
            p = m["plat"]
            dx, dy = m["tx"] - m["x"], p.y - m["y"]
            dist = math.hypot(dx, dy)
            sp = 150 * self.k * dt
            if dist <= max(sp, 3):
                m["x"], m["y"], m["phase"], m["landed"] = m["tx"], p.y, "land", now
            else:
                m["x"] += dx / dist * sp
                m["y"] += dy / dist * sp + math.sin(m["t"] * 7) * 40 * self.k * dt
        elif m["phase"] == "land":
            if now - m["landed"] > 40 and self.state not in ("stalk", "wiggle"):
                self.moth_flee()                       # got bored of being ignored
        elif m["phase"] == "flee":                     # up and away
            m["x"] += m["vx"] * dt
            m["y"] += (-170 + math.sin(m["t"] * 9) * 90) * self.k * dt
            mx, my = self.mon["x"], self.mon["y"]
            mw = round(self.mon["width"] / self.mon["scale"])
            if not (mx - 40 < m["x"] < mx + mw + 40) or m["y"] < my - 40:
                self.drop_moth()
                return
        self.place_moth()
        m["area"].queue_draw()

    def moth_flee(self):
        m = self.moth
        if m and m["phase"] != "flee":
            m["phase"] = "flee"
            m["vx"] = (1 if m["x"] >= self.x else -1) * random.uniform(140, 220) * self.k

    def drop_moth(self):
        if self.moth:
            self.moth["win"].destroy()
            self.moth = None

    def notice_moth(self, now):
        """A moth has landed: it spots it, then sneaks up (walking or jumping to its edge first)."""
        m = self.moth
        if (not m or m["phase"] != "land" or now < m["look_at"] or self.treat or self.play_until > now
                or self.state not in ("idle", "walk", "sit", "loaf") or self.plat is None):
            return
        m["look_at"] = now + 5
        self.react("wide", 0.9, "!")
        self.set_state("idle", 1)
        p = m["plat"]
        side = 1 if self.x <= m["x"] else -1
        same = p.addr == self.plat.addr and abs(p.y - self.plat.y) < 3
        if same and abs(m["x"] - self.x) < 110 * self.k:
            self.start_stalk()
        else:                                          # trot most of the way, then creep the rest
            self.go_to(p, m["x"] - side * 80 * self.k, then=self.start_stalk)

    def start_stalk(self):
        if self.moth and self.moth["phase"] == "land" and self.plat is not None:
            self.set_state("stalk", 20)
            self.walk_t = 0.0

    def step_hunt(self, now, dt):
        m = self.moth
        if not m or m["phase"] != "land":              # it's gone: well then
            self.set_state("idle", random.uniform(1.5, 3))
            self.react("up", 1.2, "?")
            return False
        side = 1 if m["x"] >= self.x else -1
        self.facing = side
        stop = m["x"] - side * 30 * self.k
        if self.state == "stalk":
            gx = min(max(stop, self.plat.x1), self.plat.x2)
            step = 0.6 * self.cfg["walk_speed"] * self.k * dt
            if abs(gx - self.x) <= step or now > self.until:
                self.x = gx
                self.set_state("wiggle", random.uniform(0.8, 1.3))
            else:
                self.x += (1 if gx > self.x else -1) * step
                self.walk_t += dt
            return True
        if now > self.until:                           # wiggle done: pounce!
            if random.random() < 0.65:
                m["flee_at"] = now + 0.12              # usually it's quicker
            self.start_jump(m["plat"], m["x"], lift=26 * self.k, crouch=False)
            self.jump["T"], self.jump["hop"] = 0.42, False          # a real leap, landing and all
            self.jump["then"] = self.after_pounce
        return True

    def after_pounce(self):
        m = self.moth
        if m and m["phase"] == "land" and abs(m["x"] - self.x) < 30 * self.k:
            self.drop_moth()
            self.set_state("sit", random.uniform(6, 10))
            self.react("sparkle", 1.6, "sparkle")
            self.cheer(0.15)
            self.stats.add("moths")
            self.stats.log("Caught a moth!")
        else:                                          # missed: I meant to do that
            self.set_state("sit", random.uniform(8, 12))
            self.add_particle("?")
            self.act, self.act_until = "groom", time.monotonic() + 3.5
            self.stats.log("Missed a moth, then washed its face like nothing happened", merge="miss")

    # ── things happening
    def listen_hyprland(self):
        try:
            conn = Gio.SocketClient().connect(
                Gio.UnixSocketAddress.new(os.path.join(HYPR_DIR, ".socket2.sock")), None)
        except GLib.Error as e:
            print("manul: no Hyprland event socket:", e.message, file=sys.stderr)
            return
        self.hypr_conn = conn
        self.hypr_in = Gio.DataInputStream.new(conn.get_input_stream())
        self.hypr_in.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_hypr_line)

    def on_hypr_line(self, stream, res):
        try:
            line, _ = stream.read_line_finish_utf8(res)
        except GLib.Error:
            line = None
        if line is None:
            self.on_term()
            return
        ev, _, data = line.partition(">>")
        if ev == "screencast":
            self.casting = data.startswith("1")
            self.set_hidden("screencast", self.casting and bool(self.cfg["hide_in_screencast"]))
        elif ev in ("workspacev2", "focusedmonv2", "moveworkspacev2", "monitoraddedv2", "monitorremovedv2"):
            self.refresh()
        elif ev in ("openwindow", "closewindow", "movewindowv2", "changefloatingmode", "fullscreen",
                    "activespecial", "activewindowv2"):
            GLib.timeout_add(60, self.refresh)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_hypr_line)

    def listen_socket(self):
        try:
            os.unlink(SOCK)
        except FileNotFoundError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sock.bind(SOCK)
        self.sock.setblocking(False)
        GLib.io_add_watch(self.sock.fileno(), GLib.IO_IN, self.on_socket)

    def on_socket(self, *_):
        try:
            msg = self.sock.recv(1024).decode().strip()
        except OSError:
            return True
        cmd, _, arg = msg.partition(" ")
        now = time.monotonic()
        if cmd == "status":                            # the settings window asking: "status REPLY_PATH [full]"
            path, _, extra = arg.partition(" ")
            try:
                self.sock.sendto(json.dumps(self.status(full=extra == "full")).encode(), path)
            except OSError:
                pass
            return True
        if cmd == "sleep":                             # hypridle: idle for a minute
            self.sleepy = True
            self.sleep_at = now + max(4, self.cfg["sleep_after"] - 60)
        elif cmd == "wake":
            self.sleepy = False
        elif cmd == "pet":
            self.pet()
        elif cmd == "come":
            GLib.timeout_add(1200, self.come)          # a moment to move the pointer where you want it
        elif cmd == "treat":
            self.drop_treat()
        elif cmd == "nap" and self.ready():
            self.set_state("nap", 90)
        elif cmd == "wakeup":
            self.sleepy = False
            if self.state in ("sleep", "nap"):
                self.set_state("stretch", 1.3)
        elif cmd == "hide":
            secs = float(arg or 3600)
            self.snooze_until = time.time() + secs
            self.set_hidden("snooze", True)
            self.stats.log(f"Hidden for {secs / 60:.0f} min")
        elif cmd == "show":
            self.snooze_until = 0.0
            self.set_hidden("snooze", False)
        elif cmd == "play" and self.ready():
            self.play_until = now + 30
            self.set_state("play", 30)
            self.react("sparkle", 1.0, "!")
        elif cmd == "trick":
            self.trick(arg)
        elif cmd == "moth":
            self.spawn_moth()
        elif cmd == "weather":
            self.check_weather()
        elif cmd == "reload":
            self.reload()
        self.schedule(30)
        return True

    def listen_music(self):
        try:
            p = Gio.Subprocess.new(["playerctl", "--follow", "status"], Gio.SubprocessFlags.STDOUT_PIPE
                                   | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            return
        self.pc = p
        self.pc_in = Gio.DataInputStream.new(p.get_stdout_pipe())
        self.pc_in.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_music)

    def on_music(self, stream, res):
        try:
            line, _ = stream.read_line_finish_utf8(res)
        except GLib.Error:
            line = None
        if line is None:                               # playerctl quit: try again later
            self.music = False
            GLib.timeout_add_seconds(10, lambda: self.listen_music() and False)
            return
        self.music = line.strip() == "Playing"
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_music)

    def listen_notifications(self):
        try:
            addr = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
            mon = Gio.DBusConnection.new_for_address_sync(
                addr, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
                | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
            mon.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus.Monitoring",
                          "BecomeMonitor", GLib.Variant("(asu)", ([
                              "type='method_call',interface='org.freedesktop.Notifications',member='Notify'"], 0)),
                          None, Gio.DBusCallFlags.NONE, -1, None)
            mon.add_filter(self.on_dbus)
            self.dbus_monitor = mon
        except GLib.Error as e:
            print("manul: can't watch notifications:", e.message, file=sys.stderr)

    def on_dbus(self, conn, msg, incoming):
        # GDBus worker thread. Always drop the message: a monitor must never reply.
        try:
            if msg.get_message_type() == Gio.DBusMessageType.METHOD_CALL and msg.get_member() == "Notify":
                urg = msg.get_body().get_child_value(6).lookup_value("urgency", None)
                if not urg or urg.get_byte() >= 1:
                    GLib.idle_add(self.on_notify)
        except Exception:
            pass
        return None

    def on_notify(self):
        if (self.cfg["react_notifications"] and self.state in ("idle", "walk", "sit", "loaf")
                and not self.hidden_by and not self.held):
            if self.state == "walk":
                self.set_state("idle", 2)
            self.react("wide", 1.6, "!")               # perks up, tail high
        return False

    def check_battery(self):
        low = False
        for bat in glob.glob("/sys/class/power_supply/BAT*"):
            try:
                cap = int(open(f"{bat}/capacity").read())
                status = open(f"{bat}/status").read().strip()
                low = low or (cap <= 15 and status == "Discharging")
            except (OSError, ValueError):
                pass
        self.low_battery = low
        return True


def main():
    Manul().run([])
