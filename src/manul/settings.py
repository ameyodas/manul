"""Pallas cat settings: right-click the cat, or "Pallas cat settings" in the command palette.

Home         a live preview of what the cat is doing right now, its two moods, and quick actions
             (pet, come here, treat, nap / wake, hide for an hour)
Where        its workspaces (or follow you), monitor, stay off the bar, the floor, apps to ignore
Behaviour    energy, walk speed, when it falls asleep, night time, what it reacts to, quiet hours,
             hiding during calls
Look         size, coat (classic / winter / seasonal / wallpaper), collar, Santa hat
Play         chase the pointer, a treat, and tricks: sit, bath, stretch, roll over, nap
About        its name, stats and a diary of its day

Same frame and colours as the clipboard manager. Settings go to ~/.config/manul/settings.json and the
running cat reloads them at once (over its socket); the preview uses the same sprites (art.py).
Esc closes it. Run it with `manul settings [--page home|where|behaviour|look|play|about]`.
"""
import datetime
import json
import os
import socket
import subprocess
import sys
import time

os.environ.setdefault("GDK_WAYLAND_DISABLE", "ext_background_effect_manager_v1")

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_foreign("cairo")
import cairo  # noqa: E402
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from . import art  # noqa: E402

APP_ID = "dev.ameyo.ManulSettings"
WAL_CSS = os.path.expanduser("~/.cache/wal/colors-waybar.css")
REPLY = os.path.join(os.path.dirname(art.SOCK), f"manul-ui-{os.getpid()}.sock")

CSS = """
window.manulset {
  background: alpha(@background, 0.30);
  color: @foreground;
  font-family: "SF Pro Text";
  font-size: 13px;
}
.sidebar { background: alpha(@foreground, 0.03); border: none; box-shadow: none; }
.sidebar list, .sidebar viewport, .detail scrolledwindow, .detail viewport { background: transparent; }
.sidebar row { margin: 1px 12px; padding: 8px 10px; border-radius: 12px; background: transparent; outline: none; }
.sidebar row:hover { background: alpha(@foreground, 0.05); }
.sidebar row:selected { background: alpha(@foreground, 0.10); color: @foreground; }
.sym { font-family: "Material Symbols Rounded"; font-size: 18px; color: alpha(@foreground, 0.55); }
.sidebar row:selected .sym { color: @foreground; }
.who { margin: 18px 22px 2px 22px; font-size: 17px; font-weight: 700; }
.doing { margin: 0 22px 14px 22px; color: alpha(@foreground, 0.55); font-size: 12px; }
.footer { margin: 10px 22px 16px 22px; }
.footer label { color: alpha(@foreground, 0.6); font-size: 12px; }

.detail { padding: 16px 22px 18px 22px; }
.page-title { font-size: 20px; font-weight: 700; margin: 4px 0 2px 0; }
.page-sub { color: alpha(@foreground, 0.55); font-size: 12px; margin-bottom: 10px; }
.section { color: alpha(@foreground, 0.5); font-size: 11px; font-weight: 700; margin: 16px 2px 6px 2px; }
.card { background: alpha(@foreground, 0.05); border-radius: 14px; padding: 4px 0; }
.card > .row { padding: 10px 14px; }
.card > .row:not(:last-child) { border-bottom: 1px solid alpha(@foreground, 0.06); }
.row .rtitle { font-weight: 600; font-size: 13px; }
.row .sub { color: alpha(@foreground, 0.5); font-size: 11px; }
.preview { background: alpha(@foreground, 0.05); border-radius: 14px; }
.status { font-size: 14px; font-weight: 600; margin: 10px 2px 0 2px; }
.status-sub { color: alpha(@foreground, 0.5); font-size: 12px; margin: 2px 2px 0 2px; }

button.pill {
  min-height: 30px; padding: 0 16px; border-radius: 999px; background: alpha(@foreground, 0.08);
  border: none; box-shadow: none; color: @foreground; font-weight: 600;
}
button.pill:hover { background: alpha(@foreground, 0.14); }
button.pill .sym { font-size: 17px; color: @foreground; margin-right: 6px; }
button.tile {
  min-width: 118px; min-height: 92px; border-radius: 16px; background: alpha(@foreground, 0.06);
  border: none; box-shadow: none; color: @foreground; font-weight: 600;
}
button.tile:hover { background: alpha(@foreground, 0.12); }
button.tile .sym { font-size: 28px; color: @foreground; margin-bottom: 6px; }
button.tile .sub { color: alpha(@foreground, 0.5); font-size: 11px; font-weight: 500; }
button.icon {
  min-width: 30px; min-height: 30px; padding: 0; border-radius: 999px; background: alpha(@foreground, 0.08);
  border: none; box-shadow: none; color: @foreground; font-family: "Material Symbols Rounded"; font-size: 17px;
}
button.icon:hover { background: alpha(#ed5f6e, 0.28); }
.chips button {
  min-height: 22px; padding: 2px 10px 0 10px; border-radius: 999px; border: none; box-shadow: none;
  color: alpha(@foreground, 0.70); font-size: 11px; font-weight: 600; background: alpha(@foreground, 0.06);
}
.chips button:hover { background: alpha(@foreground, 0.10); }
.chips button:checked { background: alpha(@foreground, 0.18); color: @foreground; }
.chips button:disabled { opacity: 0.4; }
.tag { background: alpha(@foreground, 0.08); border-radius: 999px; padding: 2px 4px 2px 10px; }
.tag button { min-width: 18px; min-height: 18px; padding: 0; border-radius: 999px; background: transparent;
  border: none; box-shadow: none; color: alpha(@foreground, 0.6); }
.tag button:hover { background: alpha(#ed5f6e, 0.3); color: @foreground; }
switch { min-width: 38px; min-height: 20px; border: none; border-radius: 999px; background: alpha(@foreground, 0.16); box-shadow: none; }
switch:checked { background: @color4; }
switch slider { min-width: 16px; min-height: 16px; margin: 2px; border-radius: 999px; background: @foreground; box-shadow: none; border: none; }
scale trough { min-height: 6px; border-radius: 999px; background: alpha(@foreground, 0.15); border: none; }
scale highlight { border-radius: 999px; background: @foreground; }
scale slider { min-width: 16px; min-height: 16px; margin: -5px 0; border-radius: 999px; background: #ffffff; border: none;
  box-shadow: 0 1px 3px alpha(black, 0.35); }
scale marks, scale mark label { color: alpha(@foreground, 0.5); font-size: 11px; }
levelbar trough { min-height: 8px; border-radius: 999px; background: alpha(@foreground, 0.12); border: none; padding: 0; }
levelbar block.filled { border-radius: 999px; background: @foreground; }
levelbar block.empty { background: transparent; }
levelbar.sleep block.filled { background: #8fb4e8; }
levelbar.happy block.filled { background: #e8a0a8; }
spinbutton, entry, dropdown > button {
  background: alpha(@foreground, 0.07); border: none; border-radius: 10px; box-shadow: none; color: @foreground;
  min-height: 30px;
}
entry { padding: 0 12px; }
popover > contents { background: alpha(@background, 0.97); border: 1px solid alpha(#ffffff, 0.12); border-radius: 12px; }
.stat { background: alpha(@foreground, 0.05); border-radius: 14px; padding: 12px 14px; min-width: 128px; }
.stat .big { font-size: 20px; font-weight: 700; }
.stat .sub { color: alpha(@foreground, 0.5); font-size: 11px; }
.diary, .diary row { background: transparent; }
.diary row { padding: 5px 4px; }
.diary .when { color: alpha(@foreground, 0.45); font-size: 11px; font-family: "JetBrainsMono Nerd Font"; }
.hint { color: alpha(@foreground, 0.42); font-size: 11px; margin: 8px 2px 0 2px; }
"""

PAGES = [("home", "home", "Home"), ("where", "location_on", "Where it lives"), ("behaviour", "tune", "Behaviour"),
         ("look", "palette", "Look"), ("play", "toys", "Play & tricks"), ("about", "pets", "About")]
DOING = {"idle": "standing about", "walk": "out for a stroll", "loaf": "loafing", "nap": "napping",
         "sleep": "fast asleep", "stretch": "stretching", "crouch": "about to jump", "jump": "jumping",
         "fall": "falling!", "land": "landing", "held": "being carried", "roll": "rolling on its back",
         "puff": "startled", "peek": "peeking over the edge", "goto": "on its way", "play": "playing chase",
         "eat": "eating a treat", "away": "on the move", "sit": "sitting", "fly": "flying through the air!",
         "stalk": "stalking a moth", "wiggle": "about to pounce"}
ACTS = {"groom": "washing its face", "yawn": "yawning", "mew": "mewing"}


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()


def label(text, *classes, xalign=0.0, wrap=False):
    lb = Gtk.Label(label=text, xalign=xalign, wrap=wrap)
    for c in classes:
        lb.add_css_class(c)
    return lb


def sym(name):
    return label(name, "sym", xalign=0.5)


class Preview(Gtk.DrawingArea):
    """The cat as it is right now (from its status), standing on a little window edge."""
    def __init__(self, app, scale, height, still_key=None, look=None):
        super().__init__(content_height=height, hexpand=True)
        self.app, self.scale, self.still_key, self.look = app, scale, still_key, look
        self.add_css_class("preview")
        self.set_draw_func(self.draw)
        self.cache = {}

    def surf(self, key, look, pal):
        ck = (key, json.dumps(look, sort_keys=True))
        if ck not in self.cache:
            self.cache[ck] = art.to_surface(art.crop(key, look), pal)
        return self.cache[ck]

    def draw(self, area, cr, w, h):
        st = self.app.status
        if self.still_key:                             # the Look page: fixed poses in the chosen look
            look = self.app.look_from_cfg()
            pal = art.palette(look)
            keys = self.still_key
            z = self.scale
            cw = art.CROP_W * z
            gx = (w - cw * len(keys)) / 2
            ground = h - 26
            self.edge(cr, w, ground)
            for i, k in enumerate(keys):
                self.paint(cr, self.surf(k, look, pal), gx + i * cw, ground - (art.GROUND_ROW - art.TOP) * z, z, 1)
            return
        ground = h - 30
        self.edge(cr, w, ground)
        z = self.scale
        if st is None:
            look, key, facing, parts = {}, ("sleep", 0), 1, []
        else:
            look, key, facing, parts = st["look"], art.as_key(st["key"]), st["facing"], st["particles"]
        pal = art.palette(look)
        x0 = (w - art.CROP_W * z) / 2
        y0 = ground - (art.GROUND_ROW - art.TOP) * z
        alpha = 0.35 if st is None or st["hidden"] else 1.0
        self.paint(cr, self.surf(key, look, pal), x0, y0, z, facing, alpha)
        if st is None:
            return
        hx, hy = art.HEAD_AT[key[0]]
        hx = (hx - art.C0) * z
        if facing < 0:
            hx = art.CROP_W * z - hx
        for name, dx, age, life in parts:
            t = min(1.0, age / life)
            g = self.app.glyph(name, pal)
            cr.save()
            cr.translate(round(x0 + hx + dx * z / 2 - g.get_width() * z / 2),
                         round(y0 + (hy - art.TOP) * z - g.get_height() * z - 2 - 10 * z * t))
            cr.scale(z, z)
            cr.set_source_surface(g, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_NEAREST)
            cr.paint_with_alpha(max(0.0, min(1.0, 3 * (1 - t))) * alpha)
            cr.restore()

    @staticmethod
    def edge(cr, w, ground):
        cr.set_source_rgba(1, 1, 1, 0.05)
        cr.rectangle(24, ground, w - 48, 30)
        cr.fill()
        cr.set_source_rgba(0.72, 0.42, 0.45, 0.9)              # a window's top border
        cr.rectangle(24, ground - 1, w - 48, 2)
        cr.fill()

    @staticmethod
    def paint(cr, img, x, y, z, facing, alpha=1.0):
        cr.save()
        cr.translate(round(x), round(y))
        if facing < 0:
            cr.translate(img.get_width() * z, 0)
            cr.scale(-1, 1)
        cr.scale(z, z)
        cr.set_source_surface(img, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint_with_alpha(alpha)
        cr.restore()


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Pallas cat")
        self.app = app
        self.add_css_class("manulset")
        self.set_decorated(False)
        self.set_default_size(920, 620)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda c, kv, *_: kv == Gdk.KEY_Escape and (self.close() or True))
        self.add_controller(keys)

        root = Gtk.Box()
        self.set_child(root)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        side.add_css_class("sidebar")
        side.set_size_request(250, -1)
        root.append(side)
        self.who = label("Your Pallas cat", "who")
        self.doing = label("", "doing", wrap=True)
        # A wrapping or ellipsized label asks for its full text width unless
        # capped, which made the sidebar grow with every status change. Cap
        # them so the sidebar stays at its 250px and the text wraps inside it.
        self.who.set_ellipsize(Pango.EllipsizeMode.END)
        for lb in (self.who, self.doing):
            lb.set_max_width_chars(1)
        side.set_hexpand(False)
        side.append(self.who)
        side.append(self.doing)
        self.nav = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE, vexpand=True)
        for pid, icon, title in PAGES:
            row = Gtk.ListBoxRow()
            row.pid = pid
            box = Gtk.Box(spacing=12)
            box.append(sym(icon))
            box.append(label(title))
            row.set_child(box)
            self.nav.append(row)
        self.nav.connect("row-selected", lambda lb, row: row and self.stack.set_visible_child_name(row.pid))
        side.append(self.nav)
        foot = Gtk.Box(spacing=10)
        foot.add_css_class("footer")
        foot.append(label("Cat on desktop", xalign=0))
        foot.get_first_child().set_hexpand(True)
        self.power = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.power.set_active(sh("systemctl --user is-active manul.service") == "active")
        self.power.connect("state-set", self.on_power)
        foot.append(self.power)
        side.append(foot)

        right = Gtk.Overlay(hexpand=True)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120)
        right.set_child(self.stack)
        close = Gtk.Button(label="close", halign=Gtk.Align.END, valign=Gtk.Align.START, margin_top=14, margin_end=16)
        close.add_css_class("icon")
        close.connect("clicked", lambda *_: self.close())
        right.add_overlay(close)
        root.append(right)

        self.stack.add_named(self.page_home(), "home")
        self.stack.add_named(self.page_where(), "where")
        self.stack.add_named(self.page_behaviour(), "behaviour")
        self.stack.add_named(self.page_look(), "look")
        self.stack.add_named(self.page_play(), "play")
        self.stack.add_named(self.page_about(), "about")
        start = [pid for pid, _, _ in PAGES].index(getattr(app, "first_page", "home")) if getattr(app, "first_page", "home") in [p[0] for p in PAGES] else 0
        self.nav.select_row(self.nav.get_row_at_index(start))

    # ── building blocks
    def page(self, title, sub):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.add_css_class("detail")
        box.append(label(title, "page-title"))
        box.append(label(sub, "page-sub", wrap=True))
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        sc.set_child(box)
        sc.body = box
        return sc

    def section(self, page, title):
        page.body.append(label(title.upper(), "section"))
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.add_css_class("card")
        page.body.append(card)
        return card

    def row(self, card, title, sub, widget):
        r = Gtk.Box(spacing=14)
        r.add_css_class("row")
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(label(title, "rtitle"))
        if sub:
            texts.append(label(sub, "sub", wrap=True))
        r.append(texts)
        if widget is not None:
            widget.set_valign(Gtk.Align.CENTER)
            r.append(widget)
        card.append(r)
        return r

    def switch(self, key):
        sw = Gtk.Switch(active=bool(self.app.cfg[key]))
        sw.connect("state-set", lambda s, v: self.app.set(key, bool(v)) or False)
        return sw

    def chips(self, options, active, on_pick, multi=False):
        box = Gtk.Box(spacing=5)
        box.add_css_class("chips")
        first, buttons = None, {}
        for value, text in options:
            b = Gtk.ToggleButton(label=text)
            if not multi:
                if first is None:
                    first = b
                else:
                    b.set_group(first)
            b.set_active(value in active if multi else value == active)
            b.connect("toggled", lambda b, v=value: (b.get_active() or multi) and on_pick(v, b.get_active()))
            box.append(b)
            buttons[value] = b
        box.buttons = buttons
        return box

    def hours(self, key_from, key_to):
        box = Gtk.Box(spacing=6)
        for key in (key_from, key_to):
            sp = Gtk.SpinButton.new_with_range(0, 23, 1)
            sp.set_value(self.app.cfg[key])
            sp.set_width_chars(2)
            sp.connect("value-changed", lambda s, k=key: self.app.set(k, int(s.get_value())))
            if key == key_to:
                box.append(label("to", "sub"))
            box.append(sp)
            if key == key_from:
                pass
        box.append(label(":00", "sub"))
        return box

    def pill(self, icon, text, cb):
        b = Gtk.Button()
        b.add_css_class("pill")
        inner = Gtk.Box()
        inner.append(sym(icon))
        b.lbl = label(text)
        inner.append(b.lbl)
        b.set_child(inner)
        b.connect("clicked", lambda *_: cb())
        return b

    def tile(self, icon, text, sub, cb):
        b = Gtk.Button()
        b.add_css_class("tile")
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        inner.append(sym(icon))
        inner.append(label(text, xalign=0.5))
        inner.append(label(sub, "sub", xalign=0.5))
        b.set_child(inner)
        b.connect("clicked", lambda *_: cb())
        return b

    # ── pages
    def page_home(self):
        p = self.page("Home", "What your cat is up to, and things to do with it.")
        self.preview = Preview(self.app, 4, 230)
        p.body.append(self.preview)
        self.status_lbl = label("", "status", wrap=True)
        self.status_sub = label("", "status-sub", wrap=True)
        p.body.append(self.status_lbl)
        p.body.append(self.status_sub)
        card = self.section(p, "Mood")
        self.sleep_bar = Gtk.LevelBar(min_value=0, max_value=1, hexpand=True)
        self.sleep_bar.add_css_class("sleep")
        self.sleep_bar.set_size_request(260, -1)
        self.happy_bar = Gtk.LevelBar(min_value=0, max_value=1, hexpand=True)
        self.happy_bar.add_css_class("happy")
        self.happy_bar.set_size_request(260, -1)
        for bar in (self.sleep_bar, self.happy_bar):     # no low/high colour bands, just one colour
            for off in ("low", "high", "full"):
                bar.remove_offset_value(off)
        self.sleep_row = self.row(card, "Sleepiness", "grows while it's awake; naps reset it", self.sleep_bar)
        self.happy_row = self.row(card, "Happiness", "pets, treats and play; a happy cat walks and hops more", self.happy_bar)
        p.body.append(label("DO SOMETHING", "section"))
        acts = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8, row_spacing=8, max_children_per_line=6)
        acts.append(self.pill("favorite", "Pet", lambda: self.app.send("pet")))
        acts.append(self.pill("near_me", "Come here", lambda: self.app.send("come")))
        acts.append(self.pill("set_meal", "Treat", lambda: self.app.send("treat")))
        self.nap_btn = self.pill("bedtime", "Nap", self.toggle_nap)
        acts.append(self.nap_btn)
        self.hide_btn = self.pill("visibility_off", "Hide for 1 hour", self.toggle_hide)
        acts.append(self.hide_btn)
        p.body.append(acts)
        p.body.append(label("Come here: it runs to your pointer a second after you click, so point where you want it.", "hint", wrap=True))
        return p

    def page_where(self):
        p = self.page("Where it lives", "Which workspaces and screens it shows up on, and where it may walk.")
        cfg = self.app.cfg
        card = self.section(p, "Workspaces")
        self.ws_chips = self.chips([(i, str(i)) for i in range(1, 11)], cfg["workspaces"], self.pick_ws, multi=True)
        self.row(card, "Lives on", "shows only on these; it hops in from the side when you switch between them", self.ws_chips)
        follow = self.switch("follow")
        follow.connect("state-set", lambda s, v: self.ws_chips.set_sensitive(not v) or False)
        self.ws_chips.set_sensitive(not cfg["follow"])
        self.row(card, "Follow me", "comes along to every workspace instead", follow)
        mons = [m["name"] for m in json.loads(sh("hyprctl monitors -j") or "[]")]
        opts = ["Any screen"] + mons
        dd = Gtk.DropDown.new_from_strings(opts)
        dd.set_selected(opts.index(cfg["monitor"]) if cfg["monitor"] in opts else 0)
        dd.connect("notify::selected", lambda d, _: self.app.set("monitor", "" if d.get_selected() == 0 else opts[d.get_selected()]))
        self.row(card, "Screen", "for when another monitor is plugged in", dd)
        card = self.section(p, "Walking")
        self.row(card, "Stay off the bar", "keeps away from window edges right under the bar, so it never covers it", self.switch("stay_off_bar"))
        self.row(card, "Walk along the bottom of the screen", "otherwise only window tops (the floor is still there if nothing else is)", self.switch("floor"))
        card = self.section(p, "Ignored apps")
        self.tags = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=6, row_spacing=6, hexpand=True)
        self.row(card, "Never stands on", "games, video players, calls…", None)
        tagrow = Gtk.Box()
        tagrow.add_css_class("row")
        tagrow.append(self.tags)
        card.append(tagrow)
        classes = sorted({c.get("class") for c in json.loads(sh("hyprctl clients -j") or "[]")
                          if c.get("class") and not c["class"].startswith(("dev.ameyo.", "dev.steppe."))})
        add = Gtk.Box(spacing=8)
        self.add_dd = Gtk.DropDown.new_from_strings(classes or ["(no windows open)"])
        add.append(self.add_dd)
        b = self.pill("add", "Add", lambda: classes and self.add_ignored(classes[self.add_dd.get_selected()]))
        add.append(b)
        self.row(card, "Add an open app", None, add)
        self.fill_tags()
        return p

    def page_behaviour(self):
        p = self.page("Behaviour", "How lively it is, when it sleeps, and what it notices.")
        cfg = self.app.cfg
        card = self.section(p, "Personality")
        energy = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.05)
        energy.set_value(cfg["energy"])
        energy.set_draw_value(False)
        energy.set_size_request(260, -1)
        energy.add_mark(0, Gtk.PositionType.BOTTOM, "Lazy")
        energy.add_mark(1, Gtk.PositionType.BOTTOM, "Playful")
        energy.connect("value-changed", lambda s: self.app.set("energy", round(s.get_value(), 2), later=True))
        self.row(card, "Energy", "how often it walks and hops rather than loafs", energy)
        speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 14, 50, 1)
        speed.set_value(cfg["walk_speed"])
        speed.set_draw_value(False)
        speed.set_size_request(260, -1)
        speed.add_mark(14, Gtk.PositionType.BOTTOM, "Amble")
        speed.add_mark(50, Gtk.PositionType.BOTTOM, "Trot")
        speed.connect("value-changed", lambda s: self.app.set("walk_speed", int(s.get_value()), later=True))
        self.row(card, "Walking speed", None, speed)
        card = self.section(p, "Sleep")
        self.row(card, "Falls asleep after you're idle for",
                 "it lies down after a minute, then dozes off",
                 self.chips([(60, "1 min"), (90, "1½"), (120, "2"), (180, "3"), (300, "5"), (600, "10 min")], cfg["sleep_after"],
                            lambda v, on: self.app.set("sleep_after", v)))
        self.row(card, "Night time", "drowsier, naps more", self.hours("night_from", "night_to"))
        card = self.section(p, "Reacts to")
        self.row(card, "Notifications", "perks up, tail high, \"!\"", self.switch("react_notifications"))
        self.row(card, "Music", "bobs along with little notes", self.switch("react_music"))
        self.row(card, "The pointer", "watches it, and wonders \"?\" if you hover nearby", self.switch("react_pointer"))
        self.row(card, "Low battery", "looks drowsy below 15%", self.switch("react_battery"))
        self.row(card, "Weather", "puffs up below 8°, heads under a window in rain or snow, flops flat above 30° "
                                  "(Open-Meteo, every 30 min)", self.switch("weather"))
        tz = os.path.realpath("/etc/localtime").split("zoneinfo/")[-1]
        place = Gtk.Entry(text=cfg["weather_place"], placeholder_text=tz.split("/")[-1].replace("_", " ") if "/" in tz else "City")
        place.set_width_chars(16)
        place.connect("changed", lambda e: self.app.set("weather_place", e.get_text().strip(), later=True))
        self.row(card, "Weather for", "a city; empty uses your timezone's", place)
        card = self.section(p, "Fun")
        self.row(card, "Moths", "now and then one flutters in and it hunts it (it usually misses)", self.switch("hunting"))
        self.row(card, "Hover card", "rest the pointer on it to see its name, mood and the weather", self.switch("hover_card"))
        card = self.section(p, "Staying out of the way")
        self.row(card, "Quiet hours", "hidden during these hours", self.switch("quiet"))
        self.row(card, "Quiet from", None, self.hours("quiet_from", "quiet_to"))
        self.row(card, "Hide during calls", "while an app uses the microphone (Hex dictation doesn't count)", self.switch("hide_in_calls"))
        self.row(card, "Hide while screen sharing", "while the screen is streamed or recorded (Discord, OBS, …)",
                 self.switch("hide_in_screencast"))
        return p

    def page_look(self):
        p = self.page("Look", "Its size, coat and accessories.")
        cfg = self.app.cfg
        self.look_preview = Preview(self.app, 3, 190, still_key=[("stand",), ("sit",), ("loaf", "happy")])
        p.body.append(self.look_preview)
        card = self.section(p, "Size")
        self.row(card, "Size on screen", "each art pixel is this many screen pixels (it restarts to resize)",
                 self.chips([(1, "Small 1×"), (2, "Normal 2×"), (3, "Big 3×")], cfg["size"],
                            lambda v, on: self.app.set("size", v)))
        card = self.section(p, "Coat")
        self.row(card, "Coat", "winter is paler and fluffier; seasonal wears it from December to February, like the real cats; "
                               "wallpaper takes a tint of your wallpaper's colour",
                 self.chips([("classic", "Classic"), ("winter", "Winter"), ("seasonal", "Seasonal"), ("wallpaper", "Wallpaper")],
                            cfg["coat"], lambda v, on: self.set_look("coat", v)))
        card = self.section(p, "Accessories")
        collar = self.switch("collar")
        collar.connect("state-set", lambda *_: GLib.idle_add(self.look_preview.queue_draw) and False)
        self.row(card, "Collar", "in your wallpaper's accent colour, with a little gold tag", collar)
        self.row(card, "Santa hat", "seasonal: 20 December to 1 January",
                 self.chips([("off", "Off"), ("seasonal", "Seasonal"), ("on", "Always")], cfg["hat"],
                            lambda v, on: self.set_look("hat", v)))
        return p

    def page_play(self):
        p = self.page("Play & tricks", "Tap one and watch your cat.")
        self.play_preview = Preview(self.app, 3, 170)
        p.body.append(self.play_preview)
        grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=10, row_spacing=10,
                           max_children_per_line=4, min_children_per_line=4, margin_top=14, homogeneous=True)
        for icon, text, sub, cmd in [
                ("sports_esports", "Play chase", "30 s after your pointer", "play"),
                ("set_meal", "Treat", "a fish drops in", "treat"),
                ("near_me", "Come here", "to your pointer", "come"),
                ("chair", "Sit", "sits up nicely", "trick sit"),
                ("bathtub", "Bath time", "washes its face", "trick groom"),
                ("self_improvement", "Stretch", "a big one", "trick stretch"),
                ("cruelty_free", "Roll over", "belly up", "trick roll"),
                ("bedtime", "Nap", "a short doze", "nap"),
                ("pest_control", "Moth", "one flutters in", "moth")]:
            grid.append(self.tile(icon, text, sub, lambda c=cmd: self.app.send(c)))
        p.body.append(grid)
        return p

    def page_about(self):
        p = self.page("About your cat", "Its name, its numbers, and what it got up to.")
        card = self.section(p, "Name")
        self.name_entry = Gtk.Entry(text=self.app.cfg["name"], placeholder_text="Give it a name")
        self.name_entry.set_width_chars(18)
        self.name_entry.connect("changed", lambda e: self.app.set("name", e.get_text().strip(), later=True))
        self.row(card, "Name", "used here and in its diary", self.name_entry)
        p.body.append(label("STATS", "section"))
        self.stats_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8, row_spacing=8,
                                     max_children_per_line=4, homogeneous=True)
        self.stat_lbls = {}
        for key, sub in [("days", "days together"), ("pets_today", "pets today"), ("pets_total", "pets in all"),
                         ("naps", "naps"), ("treats", "treats"), ("plays", "games of chase"),
                         ("distance", "screen widths walked"), ("rolls", "belly rubs"), ("falls", "falls"),
                         ("dizzy", "dizzy landings"), ("carried", "times carried"), ("throws", "times thrown"),
                         ("moths", "moths caught"), ("fav", "favourite spot")]:
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            b.add_css_class("stat")
            big = label("–", "big")
            b.append(big)
            b.append(label(sub, "sub"))
            self.stat_lbls[key] = big
            self.stats_box.append(b)
        p.body.append(self.stats_box)
        p.body.append(label("DIARY", "section"))
        self.diary = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.diary.add_css_class("diary")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.add_css_class("card")
        card.append(self.diary)
        p.body.append(card)
        return p

    # ── actions
    def pick_ws(self, ws, on):
        cur = set(self.app.cfg["workspaces"])
        (cur.add if on else cur.discard)(ws)
        if not cur:                                    # it needs somewhere to live
            self.ws_chips.buttons[ws].set_active(True)
            return
        self.app.set("workspaces", sorted(cur))

    def add_ignored(self, cls):
        cur = list(self.app.cfg["ignored"])
        if cls not in cur:
            self.app.set("ignored", cur + [cls])
            self.fill_tags()

    def fill_tags(self):
        while (c := self.tags.get_first_child()):
            self.tags.remove(c)
        for cls in self.app.cfg["ignored"]:
            t = Gtk.Box(spacing=4)
            t.add_css_class("tag")
            t.append(label(cls))
            x = Gtk.Button(label="×")
            x.connect("clicked", lambda *_, c=cls: (self.app.set("ignored", [i for i in self.app.cfg["ignored"] if i != c]),
                                                    self.fill_tags()))
            t.append(x)
            self.tags.append(t)
        if not self.app.cfg["ignored"]:
            self.tags.append(label("none yet", "sub"))

    def set_look(self, key, value):
        self.app.set(key, value)
        self.look_preview.queue_draw()

    def toggle_nap(self):
        st = self.app.status
        self.app.send("wakeup" if st and st["state"] in ("sleep", "nap") else "nap")

    def toggle_hide(self):
        st = self.app.status
        self.app.send("show" if st and "snooze" in st["hidden"] else "hide 3600")

    def on_power(self, sw, on):
        if on:
            sh("systemctl --user enable --now manul.service")
        else:                                          # off stays off (only the autostart link goes)
            sh("systemctl --user stop manul.service; rm -f ~/.config/systemd/user/graphical-session.target.wants/manul.service")
        return False

    # ── live
    def update(self):
        st = self.app.status
        name = (st or {}).get("name") or self.app.cfg["name"] or "Your Pallas cat"
        self.who.set_text(name)
        if st is None:
            text, sub = f"{name} is off.", "Turn it on with the switch at the bottom left."
        else:
            hidden = set(st["hidden"])
            doing = ACTS.get(st["act"]) if st["state"] == "sit" and st["act"] else DOING.get(st["state"], st["state"])
            w = st.get("weather")
            if st["state"] == "loaf" and w and w["temp"] >= 30:
                doing = "flopped flat in the heat"
            where = f" on {st['on']}" if st["on"] else ""
            mins = st["since"] / 60
            text = f"{name} is {doing}{where}" + (f" · {mins:.0f} min" if mins >= 2 and st["state"] not in ("walk", "play") else "")
            sub = ""
            if "snooze" in hidden:
                sub = "Hidden until " + datetime.datetime.fromtimestamp(st["snooze_until"]).strftime("%H:%M")
            elif "quiet" in hidden:
                sub = "Hidden: quiet hours"
            elif "call" in hidden:
                sub = "Hidden while you're on a call"
            elif "screencast" in hidden:
                sub = "Hidden while your screen is shared or recorded"
            elif "fullscreen" in hidden:
                sub = "Behind a fullscreen app"
            elif "away" in hidden:
                ws = self.app.cfg["workspaces"]
                text = f"{name} is on workspace {', '.join(map(str, ws))}" if not self.app.cfg["follow"] else text
                sub = "You're on another workspace right now"
        self.doing.set_text(text if st is None or not st["hidden"] else sub or text)
        self.status_lbl.set_text(text)
        self.status_sub.set_text(sub)
        if st:
            self.sleep_bar.set_value(st["sleepiness"])
            self.happy_bar.set_value(st["happiness"])
            asleep = st["state"] in ("sleep", "nap")
            self.nap_btn.lbl.set_text("Wake up" if asleep else "Nap")
            self.hide_btn.lbl.set_text("Show now" if "snooze" in st["hidden"] else "Hide for 1 hour")
        self.preview.queue_draw()
        self.play_preview.queue_draw()

    def update_stats(self, d, mon_width):
        try:
            days = (datetime.date.today() - datetime.date.fromisoformat(d["first_seen"])).days + 1
        except (KeyError, ValueError):
            days = 1
        today = datetime.date.today().isoformat()
        fav = max(d.get("window_time", {}).items(), key=lambda kv: kv[1], default=("–", 0))[0]
        vals = {"days": days, "pets_today": d["pets_day"][1] if d["pets_day"][0] == today else 0,
                "pets_total": d["pets_total"], "naps": d["naps"], "treats": d["treats"], "plays": d["plays"],
                "distance": f"{d['distance'] / max(1, mon_width):.1f}", "rolls": d["rolls"], "falls": d["falls"],
                "dizzy": d["dizzy"], "carried": d["carried"], "throws": d.get("throws", 0),
                "moths": d.get("moths", 0), "fav": fav}
        for k, v in vals.items():
            self.stat_lbls[k].set_text(str(v))
        entries = list(reversed(d.get("diary", [])))[:60]
        sig = (len(d.get("diary", [])), entries[0][0] if entries else 0)
        if getattr(self, "diary_sig", None) == sig:
            return
        self.diary_sig = sig
        while (c := self.diary.get_first_child()):
            self.diary.remove(c)
        for e in entries:
            t = datetime.datetime.fromtimestamp(e[0])
            day = t.date()
            when = t.strftime("%H:%M") if day == datetime.date.today() else (
                "yesterday " + t.strftime("%H:%M") if (datetime.date.today() - day).days == 1 else t.strftime("%d %b %H:%M"))
            r = Gtk.Box(spacing=12, margin_start=10, margin_end=10)
            r.append(label(when, "when"))
            r.append(label(e[1]))
            self.diary.append(r)
        if not entries:
            self.diary.append(label("Nothing yet: give it a pet.", "sub"))


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.cfg = art.load_settings()
        self.status = None
        self.last_reply = 0.0
        self.save_id = None
        self.win = None
        self.glyphs = {}

    def look_from_cfg(self):
        return {"coat": art.coat_now(self.cfg["coat"]), "collar": bool(self.cfg["collar"]), "hat": self.cfg["hat"]}

    def glyph(self, name, pal):
        key = (name, id(pal))
        if key not in self.glyphs:
            self.glyphs = {k: v for k, v in self.glyphs.items() if k[1] == id(pal)}
            self.glyphs[key] = art.to_surface(art.glyph_rows(name), pal)
        return self.glyphs[key]

    def do_startup(self):
        Gtk.Application.do_startup(self)
        try:
            css = open(WAL_CSS).read()
        except OSError:
            css = "@define-color background #101014;\n@define-color foreground #e6e6e6;\n@define-color color4 #7a9cc6;\n"
        prov = Gtk.CssProvider()
        prov.load_from_string(css + CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        try:
            os.unlink(REPLY)
        except FileNotFoundError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sock.bind(REPLY)
        self.sock.setblocking(False)
        GLib.io_add_watch(self.sock.fileno(), GLib.IO_IN, self.on_reply)
        self.n = 0
        GLib.timeout_add(120, self.ask)

    def do_activate(self):
        if self.win is None:
            self.win = Window(self)
            self.win.connect("close-request", lambda *_: self.quit() or False)
        self.win.present()
        self.ask()

    def do_shutdown(self):
        try:
            os.unlink(REPLY)
        except OSError:
            pass
        Gtk.Application.do_shutdown(self)

    def send(self, msg):
        try:
            self.sock.sendto(msg.encode(), art.SOCK)
        except OSError:
            pass

    def ask(self):
        self.n += 1
        self.send(f"status {REPLY}" + (" full" if self.n % 12 == 1 else ""))
        if time.monotonic() - self.last_reply > 1.5 and self.status is not None:
            self.status = None                         # the cat is off
            self.win and self.win.update()
        elif self.status is None and self.win:
            self.win.update()
        return True

    def on_reply(self, *_):
        try:
            data = self.sock.recv(262144)
        except OSError:
            return True
        try:
            st = json.loads(data)
        except ValueError:
            return True
        self.last_reply = time.monotonic()
        stats = st.pop("stats", None)
        self.status = st
        if self.win:
            self.win.update()
            if stats:
                self.win.update_stats(stats, st.get("mon_width", 1920))
        return True

    def set(self, key, value, later=False):
        """Change a setting: saved to settings.json, and the cat reloads it."""
        self.cfg[key] = value
        if self.save_id:
            GLib.source_remove(self.save_id)
        self.save_id = GLib.timeout_add(350 if later else 1, self.save)

    def save(self):
        self.save_id = None
        art_cfg = {k: self.cfg[k] for k in art.DEFAULTS}
        os.makedirs(os.path.dirname(art.CONFIG), exist_ok=True)
        tmp = art.CONFIG + ".tmp"
        with open(tmp, "w") as f:
            json.dump(art_cfg, f, indent=1)
        os.replace(tmp, art.CONFIG)
        self.send("reload")
        if self.win:
            self.win.look_preview.queue_draw()
        return False


def main(args=()):
    args = list(args)
    page = args[args.index("--page") + 1] if "--page" in args[:-1] else "home"
    app = App()
    app.first_page = page
    return app.run(["manul-settings"])
