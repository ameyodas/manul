# manul

![The cat's poses, classic and winter coat](docs/sprites.png)

A small, fat pixel Pallas cat (a manul) that lives on top of your Hyprland windows.

It walks along the top edges of your windows, hops between them, and falls when its window closes.
It sits and washes its face, yawns, loafs, and naps with its tail wrapped round like a scarf. Two
moods drive it: sleepiness and happiness. A sleepy cat loafs more; a happy one walks and hops more.

- **Pointer.** Its eyes follow the pointer around the screen. Rest the pointer on it and a little
  card shows its name, mood and the weather.
- **Petting.** Click to pet it. Three quick pets and it rolls belly up.
- **Carrying.** Drag it to carry it by the scruff. Fling it and it flies, bonks off the screen
  edges and lands dizzy.
- **Windows.** It rides a window you move, bracing itself, and falls with a "!" when that window
  closes.
- **Moths.** Now and then a moth flutters in. The cat stalks it, wiggles, pounces, and usually
  misses, then washes its face as if nothing happened.
- **Weather** (Open-Meteo, no key needed):
  - it puffs up in the cold;
  - it goes under a window when it rains or snows;
  - it flops flat in the heat.
- **Things it reacts to.** It perks up at notifications, bobs to music, naps while you're away,
  and looks drowsy on low battery.
- **Treats and tricks.** It eats treats you drop for it, plays chase with the pointer, and does
  tricks on command.
- **Staying out of the way.** It hides behind fullscreen apps, and optionally during quiet hours, calls,
  or while the screen is shared or recorded (all in its settings).
  Optionally it also hides during quiet hours and calls.
- **Settings.** Right-click it for its settings window. It has:
  - a live preview and moods;
  - quick actions;
  - which workspaces it lives on (or follow you);
  - energy and sleep;
  - reactions;
  - size, coats, collar and a Santa hat;
  - tricks, its name, stats and a diary of its day.

## Requirements

- Hyprland, which the cat uses to find your windows.
- Arch packages: `python` (3.11+), `python-gobject`, `python-cairo`, `gtk4`, `gtk4-layer-shell`.
- Optional:
  - `curl` for the weather;
  - `playerctl` to react to music;
  - `libpulse` (`pactl`) to hide during calls;
  - `pywal` colours, used for the card, collar and wallpaper coat if they exist.

```bash
sudo pacman -S --needed python-gobject python-cairo gtk4 gtk4-layer-shell curl playerctl
```

## Install

```bash
git clone https://github.com/ameyodas/manul ~/dev/personal/manul
~/dev/personal/manul/install.sh --enable
```

`install.sh` copies nothing and needs no sudo. It symlinks `bin/manul` and `bin/manul-settings`
into `~/.local/bin`, and `systemd/manul.service` into `~/.config/systemd/user`. Updating is then a
`git pull` followed by `systemctl --user restart manul`. To remove it, run
`./install.sh --uninstall`; that keeps your settings and stats.

Alternatively, `pipx install --system-site-packages .` installs the same two commands from the
`pyproject.toml`.

## Commands

```text
manul                        run the cat (what manul.service does)
manul settings [--page P]    the settings window (P: home where behaviour look play about)
manul pet | come | treat | play | nap | wakeup | moth | weather | show | reload
manul hide SECONDS
manul trick groom | stretch | roll | sit
manul sleep | wake           for your idle daemon: you went idle / came back
```

## Hooking it into your desktop

The cat runs on its own. These parts are optional, and they belong in your own dotfiles.

**hypridle:** lets it lie down and fall asleep while you're away.

```ini
listener {
    timeout = 60
    on-timeout = ~/.local/bin/manul sleep
    on-resume = ~/.local/bin/manul wake
}
```

**Hyprland** (Lua config shown; the classic config takes the same rules as `windowrule` and
`layerrule`):

```lua
-- its surfaces move every frame: don't animate them
hl.layer_rule({ match = { namespace = "^manul(-.*)?$" }, no_anim = true })
-- the settings window floats
hl.window_rule({ match = { class = "^dev\\.ameyo\\.ManulSettings$" }, float = true, size = "920 620", center = true })
```

Use full paths (`~/.local/bin/manul`) in Hyprland binds and launchers. Hyprland's own `PATH`
usually doesn't include `~/.local/bin`.

## Files

- **`~/.config/manul/settings.json`:** settings. The settings window writes them and the running
  cat reloads them at once.
- **`~/.local/state/manul/stats.json`:** moods, counters and the diary, saved every 30 s.
- **`$XDG_RUNTIME_DIR/manul.sock`:** the cat's command socket.

## Layout

```text
src/manul/cli.py       the `manul` command (sending a command never imports GTK)
src/manul/app.py       the cat: behaviour, physics, Hyprland, weather, moths, hover card
src/manul/art.py       all the pixel art, poses and palettes (shared with the settings preview)
src/manul/settings.py  the settings window
bin/                   launchers that run straight from this checkout
systemd/manul.service  the user service
```

For a test cat on another workspace, run `MANUL_WORKSPACE=3 manul` after
`systemctl --user stop manul`.

## License

MIT, see [LICENSE](LICENSE).
