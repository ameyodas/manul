"""The Pallas cat's pixel art, shared by the cat (app.py) and its settings window (settings.py).

Everything is drawn facing right in art pixels; the cat mirrors it to face left. A pose is a list
of parts painted in order; compose() paints one onto a canvas, adds the dark outline, and
crop() cuts every pose to the same box so the feet always land on the same row.

The look (coat, collar, Santa hat) changes colours and adds bits; it never changes the box.
"""
import datetime
import json
import os

import cairo

# ───────────────────────── settings (shared with the settings window) ─────────────────────────
CONFIG = os.path.expanduser("~/.config/manul/settings.json")
STATS = os.path.join(os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state")), "manul", "stats.json")
SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"), "manul.sock")
DEFAULTS = {
    "name": "", "workspaces": [5], "follow": False, "monitor": "", "stay_off_bar": False, "floor": True,
    "ignored": [], "energy": 0.5, "walk_speed": 26, "sleep_after": 90, "night_from": 23, "night_to": 6,
    "react_notifications": True, "react_music": True, "react_pointer": True, "react_battery": True,
    "quiet": False, "quiet_from": 9, "quiet_to": 18, "hide_in_calls": False, "hide_in_screencast": False,
    "size": 2, "coat": "classic", "collar": False, "hat": "seasonal",
    "weather": True, "weather_place": "", "hunting": True, "hover_card": True,
}


def load_settings():
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.load(open(CONFIG)))
    except (OSError, ValueError):
        pass
    return cfg

# ───────────────────────── colours ─────────────────────────
CLASSIC = {
    "g": (0x93, 0x8a, 0x80), "l": (0xbd, 0xb3, 0xa6), "w": (0xee, 0xe6, 0xd8),   # grey fur, frost, white
    "d": (0x55, 0x4c, 0x45), "y": (0xd3, 0xbb, 0x62), "k": (0x1d, 0x19, 0x17),   # markings, eyes, pupils
    "n": (0xc0, 0x86, 0x7e), "o": (0x2b, 0x24, 0x20), "s": (0xff, 0xff, 0xff),   # nose, outline, sparkle
    "r": (0xe0, 0x6c, 0x75), "b": (0x8f, 0xc4, 0xe8), "e": (0xe8, 0x5a, 0x4f),   # heart, sweat, anger
    "q": (0xf2, 0xd7, 0x6b), "c": (0xd0, 0x5a, 0x5a), "h": (0xd6, 0x3c, 0x3c),   # gold, collar, hat red
    "f": (0x7f, 0xa8, 0xc9), "F": (0xc9, 0xdd, 0xec),                           # fish, its belly
}
WINTER = {"g": (0xaa, 0xa3, 0x9a), "l": (0xd3, 0xcc, 0xc2), "d": (0x6c, 0x63, 0x5c), "w": (0xf5, 0xf1, 0xea)}
COATS = ["classic", "winter", "seasonal", "wallpaper"]
WAL_JSON = os.path.expanduser("~/.cache/wal/colors.json")


def _hex(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def wal_accent():
    """The wallpaper's accent colour (pywal color4), or None."""
    try:
        return _hex(json.load(open(WAL_JSON))["colors"]["color4"])
    except (OSError, ValueError, KeyError):
        return None


def coat_now(coat):
    """'seasonal' is the winter coat in December to February, like the real cats."""
    if coat == "seasonal":
        return "winter" if datetime.date.today().month in (12, 1, 2) else "classic"
    return coat if coat in COATS else "classic"


def hat_season(today=None):
    d = today or datetime.date.today()
    return (d.month == 12 and d.day >= 20) or (d.month == 1 and d.day == 1)


def palette(look):
    pal = dict(CLASSIC)
    coat = coat_now(look.get("coat", "classic"))
    accent = wal_accent()
    if coat == "winter":
        pal.update(WINTER)
    elif coat == "wallpaper" and accent:             # a gentle tint of the wallpaper's colour
        for k in "gld":
            pal[k] = tuple(round(a * 0.8 + b * 0.2) for a, b in zip(pal[k], accent))
    if accent:
        pal["c"] = accent
    pal["%"] = tuple((a + b) // 2 for a, b in zip(pal["g"], pal["o"]))   # soft chin corners
    return pal


# ───────────────────────── parts ─────────────────────────
BODY = [                    # 16 x 10: the back is the highest point
    ".....gggggg.....",
    "...gggggggggg...",
    "..ggdggdggggggg.",
    ".gdggdgggggggggg",
    "gdggdggggggggggg",
    "gggggggggggggggg",
    "gggggggggggggggg",
    "ggggggggggggllll",
    "ggggggglllllllll",
    ".ggglllllllllll.",
]
SIT_BODY = [                # 15 x 11: sitting up, same bulk as standing
    ".......gggggg..",
    ".....gggggggggg",
    "....ggdgggggggg",
    "...gdggdggggggl",
    "..gdggdgggggggl",
    ".ggggggggggggll",
    "gggggggggggglll",
    "ggggggggggglll.",
    "gggggggggglll..",
    "ggggggggglll...",
    ".gggggglll.....",
]
HEAD = [                    # 12 x 10: boxy, flat chin, small low ears, spotted forehead
    "............",
    ".gg.gggg.gg.",
    "ggggdggdgggg",
    "BBBBBBBBBBBB",
    "EEEEEEEEEEEE",
    "FFFFFFFFFFFF",
    "gdgwwnnwwgdg",
    "MMMMMMMMMMMM",
    "glwwwwwwwwlg",
    "%llllllllll%",         # % = the two chin corners, softened (palette: fur blended into the outline)
]
EYES = {                    # brow row, eye row 1, eye row 2 (eyes at columns 2-4 and 7-9)
    "open":    ("gggggddggggg", "ggyskggyskgg", "ggykkggykkgg"),
    "left":    ("gggggddggggg", "ggskyggskygg", "ggkkyggkkygg"),
    "right":   ("gggggddggggg", "ggyskggyskgg", "ggyykggyykgg"),
    "up":      ("gggggddggggg", "ggkskggkskgg", "ggyyyggyyygg"),
    "down":    ("gggggddggggg", "ggyyyggyyygg", "ggkskggkskgg"),
    "blink":   ("gggggddggggg", "gggggggggggg", "ggdddggdddgg"),
    "happy":   ("gggggddggggg", "gggdggggdggg", "ggdgdggdgdgg"),
    "squeeze": ("gggggddggggg", "ggdggggggdgg", "gggdggggdggg"),
    "wide":    ("gggggddggggg", "ggyyyggyyygg", "ggykyggykygg"),
    "grumpy":  ("gggggddggggg", "ggdddggdddgg", "ggykkggykkgg"),
    "sleepy":  ("gggggddggggg", "gggggggggggg", "ggykkggykkgg"),
    "love":    ("gggggddggggg", "ggrgrggrgrgg", "gggrggggrggg"),
    "dizzy":   ("gggggddggggg", "ggdgdggdgdgg", "gggdggggdggg"),
    "sparkle": ("gggggddggggg", "ggsksggsksgg", "ggkkkggkkkgg"),
}
MOUTHS = {"closed": "gdwwwwwwwwdg", "open": "gdwwwkkwwwdg", "tongue": "gdwwwnwwwwdg", "smile": "gdwwkwwkwwdg"}
TAILS = {                   # the right edge joins the body's rear
    "hook":   [".kk.......", "kkkk......", "dddd......", "gggggdggdg", "gggggdggdg", "gggggdggdg", ".ggggdggd."],
    "hook_l": ["kk........", "kkk.......", "dddd......", ".ggggdggdg", "gggggdggdg", "gggggdggdg", ".ggggdggd."],
    "hook_r": ["..kk......", ".kkkk.....", ".dddd.....", "gggggdggdg", "gggggdggdg", "gggggdggdg", ".ggggdggd."],
    "straight": [".kkgdggdgg", "kkkgdggdgg", "kkkgdggdgg", ".kkgdggdgg"],
    "up":     [".kk.", "kkkk", "dddd", "gggg", "gggg", "dddd", "gggg", "gggg", "gggg"],
    "puff":   ["..kk..", ".kkkk.", "kkkkkk", "dddddd", "gggggg", "gggggg", "dddddd", "gggggg", "gggggg", ".gggg."],
    "down":   [".....ggdgg", "....gggdgg", "...ggdggg.", "..gggdgg..", ".kggdgg...", "kkkgdg....", "kkkg......"],
    "hang":   ["gggg", "gggg", "dddd", "gggg", "gggg", "dddd", "gggg", "kkkk", ".kk."],
}
TAIL_WRAP = ["ggdggdggdggdkk.", "ggdggdggdggdkkk", ".gdggdggdggdkk."]   # asleep: round the front
LEG = ["gg", "ll"]
PAW_UP = [".oo.", "ollo", "ollo", "oggo", "oggo", "oggo"]                # grooming paw, with its own outline
HAT = ["........ww", "......hhww", "....hhhhh.", "..hhhhhhh.", ".wwwwwwww."]   # Santa hat
COLLAR = "%ccccqqcccc%"     # replaces the head's bottom row
FISH = ["..ffff.f", ".fkfffff", ".fFFFFff", "..ffff.f"]                      # the treat
GLYPHS = {
    "z": ["wwww", "..ww", "ww..", "wwww"], "Z": ["wwwww", "...w.", "..w..", ".w...", "wwwww"],
    "!": ["q", "q", "q", ".", "q"], "?": ["www", "..w", ".ww", "...", ".w."],
    "heart": [".r.r.", "rrrrr", "rrrrr", ".rrr.", "..r.."], "note": ["..ww", "..w.", "..w.", "www.", "ww.."],
    "sweat": [".b.", "bbb", "bbb", ".b."], "anger": ["e.e", ".e.", "e.e"],
    "sparkle": [".q.", "qqq", ".q."], "star": ["..q..", ".qqq.", "qqqqq", ".q.q."],
    "drop": [".b.", "bbb", ".b."], "flake": ["w.w", ".w.", "w.w"],
    "moth0": ["ll.ll", "lldll", ".ldl.", "..d.."], "moth1": ["..d..", ".ldl.", "lldll", "ll.ll"],
}


def head(eyes="open", mouth="closed"):
    b, e1, e2 = EYES[eyes]
    rows = [r.replace("BBBBBBBBBBBB", b).replace("EEEEEEEEEEEE", e1).replace("FFFFFFFFFFFF", e2)
             .replace("MMMMMMMMMMMM", MOUTHS[mouth]) for r in HEAD]
    if mouth == "open":
        rows[8] = "glwwwnnwwwlg"
    return rows


def outline(g):
    h, w = len(g), len(g[0])
    out = [list(r) for r in g]
    for y in range(h):
        for x in range(w):
            if g[y][x] == "." and any(0 <= x + dx < w and 0 <= y + dy < h and g[y + dy][x + dx] != "."
                                      for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                out[y][x] = "o"
    return out


def shear(part, k, pivot=0):
    w, h = len(part[0]), len(part)
    dys = [round(k * (x - pivot)) for x in range(w)]
    lo, hi = min(dys), max(dys)
    out = [["."] * w for _ in range(h + hi - lo)]
    for x in range(w):
        for y in range(h):
            if part[y][x] != ".":
                out[y + dys[x] - lo][x] = part[y][x]
    return ["".join(r) for r in out]


def rot_ccw(part):
    w, h = len(part[0]), len(part)
    return ["".join(part[y][w - 1 - x] for y in range(h)) for x in range(w)]


def puffy(part):
    """Fluffier fur: tufts on the top and the sides (one pixel bigger up and left)."""
    w, h = len(part[0]), len(part)
    g = [["."] * (w + 2) for _ in range(h + 1)]
    for y in range(h):
        for x in range(w):
            if part[y][x] != ".":
                g[y + 1][x + 1] = part[y][x]
    for x in range(1, w + 1):
        top = next((y for y in range(h + 1) if g[y][x] != "."), None)
        if top and x % 2 == 0:
            g[top - 1][x] = "g"
    for y in range(2, h, 2):
        cols = [x for x in range(w + 2) if g[y][x] != "."]
        if cols and cols[0] > 0:
            g[y][cols[0] - 1] = "g"
    return ["".join(r) for r in g]


PUFFY = {id(BODY): puffy(BODY), id(SIT_BODY): puffy(SIT_BODY)}

# ───────────────────────── poses ─────────────────────────
# Lists of (part, x, y) painted in order; the feet stand on row 12. The canvas origin is moved by
# OX/OY so poses can reach up and to the left.
OX, OY, CW, CH = 12, 16, 64, 50
GROUND = 12
LEGX = (11, 15, 22, 27)
WALK = [(-1, 1, 1, -1), (0, 0, 0, 0), (1, -1, -1, 1), (0, 0, 0, 0)]
SWISH = ["hook_l", "hook", "hook_r", "hook"]
TAIL_Y = {"hook": 5, "hook_l": 5, "hook_r": 5, "straight": 5, "up": -5, "puff": -7, "down": 6}


def p_stand(eyes="open", mouth="closed", tail="hook", legs=-1, bob=0):
    items = [(TAILS[tail], {"up": 7}.get(tail, 0), TAIL_Y[tail]), (BODY, 9, 1 + bob)]
    items += [(LEG, x + d, 11) for x, d in zip(LEGX, WALK[legs] if legs >= 0 else (0, 0, 0, 0))]
    return items + [(head(eyes, mouth), 19, 1 + bob)]


def p_loaf(eyes="open", bob=0):
    return [(TAILS["hook"], 0, 6), (BODY, 9, 3 + bob), (head(eyes), 19, 3 + bob)]


def p_sleep(breathe=0):
    body = BODY[1:] if breathe else BODY
    return [(body, 9, 3 + breathe), (head("blink"), 19, 4), (TAIL_WRAP, 4, 10)]


def p_sit(eyes="open", mouth="closed", paw=None, bob=0):
    items = [(TAILS["down"], -1, GROUND - 6), (SIT_BODY, 8, GROUND - 10 + bob)]
    items += [(["gg", "gg", "ll"], x, GROUND - 2) for x in (17, 20)]
    items += [(["lll"], 10, GROUND)]
    hy = GROUND - 16 + bob
    items += [(head(eyes, mouth), 12, hy)]
    if paw:
        items += [(PAW_UP, 12 + paw[0], hy + paw[1])]
    return items


def p_stretch(i=0):
    body = shear(BODY, 0.3, pivot=12)
    by = GROUND - len(body) + 3
    return [(TAILS["up"], 6, by - 6), (body, 9, by),
            (["gg", "gg", "gg", "ll"], 10, GROUND - 3), (["gg", "gg", "gg", "ll"], 13, GROUND - 3),
            (["gggll"], 25 + i, GROUND), (["gggll"], 23 + i, GROUND),
            (head("squeeze" if i else "blink", "open" if i else "closed"), 21, GROUND - 9)]


def p_crouch(eyes="wide", wig=0):
    """Low and ready; `wig` shifts the rear a pixel (the butt wiggle before a pounce)."""
    return [(TAILS["straight"], wig, 8 - abs(wig)), (BODY, 9 + wig, 2), (["ll"], 12 + wig, 12),
            (["ll"], 16 + wig, 12), (["ll"], 23, 12), (["ll"], 27, 12), (head(eyes), 19, 3)]


def p_flail(i=0):
    """Thrown: tail puffed straight up, legs everywhere."""
    legs = [(8, 6), (13, 8), (22, 8), (29, 6)] if i else [(10, 8), (14, 7), (24, 7), (27, 8)]
    return ([(TAILS["puff"], 6, -6), (BODY, 9, -2)] + [(LEG, x, y) for x, y in legs]
            + [(head("wide", "open"), 19, -3 + i)])


def p_flop(eyes="sleepy"):
    """Too hot: flat on its tummy, legs out front and back, tongue out."""
    flat = [BODY[i] for i in (0, 2, 4, 6, 8, 9)]
    return [(TAILS["straight"], -2, 8), (flat, 7, 6), (["lggg"], 3, 12), (["ggl"], 29, 12),
            (head(eyes, "tongue"), 18, 3)]


def p_jump():
    return ([(TAILS["straight"], -1, 1), (BODY, 9, -3)] + [(LEG, x, 7) for x in (8, 11)]
            + [(LEG, x, 6) for x in (28, 31)] + [(head("open"), 20, -4)])


def p_fall():
    return ([(TAILS["up"], 6, -9), (BODY, 9, -3)] + [(LEG, x, 7) for x in (7, 12, 24, 30)]
            + [(head("wide", "open"), 19, -3)])


def p_land(eyes="squeeze"):
    return [(TAILS["hook"], 0, 6), (BODY[:5] + BODY[6:], 9, 3), (["gggl"], 8, 12), (["lggg"], 28, 12),
            (["ll"], 14, 12), (["ll"], 23, 12), (head(eyes), 19, 3)]


def p_held():
    return [(TAILS["hang"], 21, 21), (rot_ccw(BODY), 19, 8), (["gg", "gg", "ll"], 29, 10),
            (["gg", "gg", "ll"], 29, 15), (["gg", "ll"], 29, 21), (head("grumpy"), 18, -1)]


def p_roll():
    return ([(list(reversed(TAILS["hook"])), 0, 4), (list(reversed(BODY)), 9, 3)]
            + [(["ll", "gg"], x, 1) for x in (12, 16, 22, 26)] + [(list(reversed(head("happy", "smile"))), 20, 3)])


def p_puff():
    return ([(TAILS["puff"], 4, -8), (puffy(BODY), 8, 0)] + [(LEG, x, 11) for x in LEGX]
            + [(head("wide", "open"), 19, 1)])


def p_peek(eyes="open"):
    return [(head(eyes)[:8], 19, 4), (["ll"], 20, 11), (["ll"], 28, 11)]


POSES = {"stand": p_stand, "loaf": p_loaf, "sleep": p_sleep, "sit": p_sit, "stretch": p_stretch,
         "crouch": p_crouch, "jump": p_jump, "fall": p_fall, "land": p_land, "held": p_held,
         "roll": p_roll, "puff": p_puff, "peek": p_peek, "flail": p_flail, "flop": p_flop}
# where each pose's head is (top-centre, canvas art px): particles float up from there
HEAD_AT = {"stand": (37, 17), "loaf": (37, 19), "sleep": (37, 20), "sit": (30, 12), "stretch": (39, 19),
           "crouch": (37, 19), "jump": (38, 12), "fall": (37, 13), "land": (37, 19), "held": (36, 15),
           "roll": (38, 19), "puff": (37, 17), "peek": (37, 20), "flail": (37, 13), "flop": (36, 19)}


def compose(key, look=None):
    """Paint a pose key like ("sit", "blink", "tongue", (6, 5)) for a look; returns outlined rows."""
    look = look or {}
    winter = coat_now(look.get("coat", "classic")) == "winter" or look.get("fluff")
    hat = look.get("hat") == "on" or (look.get("hat") == "seasonal" and hat_season())
    name, *args = key
    c = [["."] * CW for _ in range(CH)]

    def paint(part, x, y):
        for j, row in enumerate(part):
            for i, ch in enumerate(row):
                X, Y = OX + x + i, OY + y + j
                if ch != "." and 0 <= X < CW and 0 <= Y < CH:
                    c[Y][X] = ch

    for part, x, y in POSES[name](*args):
        if winter and id(part) in PUFFY:                 # winter coat: fluffier
            part, x, y = PUFFY[id(part)], x - 1, y - 1
        is_head = len(part) in (8, 10) and part[0] == "............"
        if is_head and look.get("collar") and len(part) == 10:
            part = part[:9] + [COLLAR]
        paint(part, x, y)
        if is_head and hat:
            paint(HAT, x + 1, y - 3)                     # brim on the ears
    return outline(c)


# ───────────────────────── one box for every pose ─────────────────────────
AX = 27                       # canvas column the cat is centred on (the mirror axis)
GROUND_ROW = OY + GROUND + 2  # canvas row just below the feet's outline: the ground line


def _bounds():
    keys = [("stand",), ("stand", "open", "closed", "up"), ("sit",), ("sit", "blink", "tongue", (6, 5)),
            ("loaf",), ("sleep",), ("stretch", 1), ("crouch",), ("jump",), ("fall",), ("land",), ("held",),
            ("roll",), ("puff",), ("peek",)]
    xs, ys = [], []
    for look in ({}, {"coat": "winter", "hat": "on", "collar": True}):
        for k in keys:
            for y, r in enumerate(compose(k, look)):
                for x, ch in enumerate(r):
                    if ch != ".":
                        xs.append(x)
                        ys.append(y)
    half = max(AX - min(xs), max(xs) + 1 - AX)
    return AX - half, 2 * half, min(ys) - 14, max(ys) + 1    # x0, width, top (room for particles), bottom


C0, CROP_W, TOP, BOTTOM = _bounds()
CROP_H = BOTTOM - TOP


def crop(key, look=None):
    """The pose cut to the shared box: CROP_H rows of CROP_W characters."""
    g = compose(key, look)
    blank = ["."] * CW
    return ["".join((g[y] if 0 <= y < CH else blank)[C0:C0 + CROP_W]) for y in range(TOP, BOTTOM)]


def to_surface(rows, pal):
    h, w = len(rows), len(rows[0])
    stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_ARGB32, w)
    data = bytearray(stride * h)
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c != ".":
                r, g, b = pal[c]
                data[y * stride + x * 4: y * stride + x * 4 + 4] = bytes((b, g, r, 255))
    return cairo.ImageSurface.create_for_data(data, cairo.FORMAT_ARGB32, w, h, stride)


def glyph_rows(name):
    g = GLYPHS[name] if name in GLYPHS else FISH
    w = len(g[0]) + 2
    return ["".join(r) for r in outline([list("." * w)] + [list("." + r + ".") for r in g] + [list("." * w)])]


def as_key(k):
    """JSON gives lists back; pose keys must be tuples (they're cache keys)."""
    return tuple(as_key(x) if isinstance(x, list) else x for x in k)
