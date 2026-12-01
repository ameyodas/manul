#!/usr/bin/env bash
# Install manul for this user, straight from this checkout (no sudo, nothing copied):
#   ~/.local/bin/manul, ~/.local/bin/manul-settings  -> bin/*
#   ~/.config/systemd/user/manul.service             -> systemd/manul.service
# so a `git pull` here is all an update needs (then: systemctl --user restart manul).
#
#   ./install.sh             link everything, reload systemd
#   ./install.sh --enable    ...and start the cat now and with every graphical session
#   ./install.sh --uninstall stop it and remove the links (your settings and stats stay)
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
BIN="$HOME/.local/bin"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT="$UNITS/manul.service"
WANTS="$UNITS/graphical-session.target.wants/manul.service"

say() { printf '  %s\n' "$*"; }

# link SRC DST: replace DST with a symlink to SRC; anything else already there is kept as DST.bak
link() {
    local src="$1" dst="$2"
    [ "$(readlink -f "$dst" 2>/dev/null)" = "$(readlink -f "$src")" ] && { say "already linked  ${dst/#$HOME/\~}"; return; }
    if [ -e "$dst" ] && [ ! -L "$dst" ]; then mv "$dst" "$dst.bak"; say "kept the old ${dst/#$HOME/\~} as .bak"; fi
    mkdir -p "$(dirname "$dst")"
    ln -sfn "$src" "$dst"
    say "linked  ${dst/#$HOME/\~} -> ${src/#$HOME/\~}"
}

check_deps() {
    local missing=()
    /usr/bin/python3 -c 'import gi; gi.require_version("Gtk", "4.0"); from gi.repository import Gtk' 2>/dev/null \
        || missing+=(python-gobject gtk4)
    /usr/bin/python3 -c 'import cairo' 2>/dev/null || missing+=(python-cairo)
    [ -e /usr/lib/libgtk4-layer-shell.so ] || missing+=(gtk4-layer-shell)
    if [ ${#missing[@]} -gt 0 ]; then
        say "Missing packages. Install them, then run this again:"
        say "  sudo pacman -S --needed ${missing[*]}"
        exit 1
    fi
    for opt in curl playerctl pactl; do
        command -v "$opt" >/dev/null || say "optional: $opt isn't installed (weather / music / call hiding)"
    done
}

case "${1:-}" in
    --uninstall)
        systemctl --user disable --now manul.service 2>/dev/null || true
        for f in "$BIN/manul" "$BIN/manul-settings" "$UNIT" "$WANTS"; do
            [ -L "$f" ] && rm "$f" && say "removed ${f/#$HOME/\~}"
        done
        systemctl --user daemon-reload
        say "Uninstalled. Settings (~/.config/manul) and stats (~/.local/state/manul) are still there."
        exit 0 ;;
    ""|--enable) ;;
    *) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac

check_deps
link "$HERE/bin/manul" "$BIN/manul"
link "$HERE/bin/manul-settings" "$BIN/manul-settings"
link "$HERE/systemd/manul.service" "$UNIT"
# Enabled before from another copy of the unit: point its autostart link at this one by hand.
# (Not `systemctl reenable`: disabling a linked unit deletes the link to it in $UNITS too.)
if [ -L "$WANTS" ] && [ "$(readlink -f "$WANTS")" != "$(readlink -f "$HERE/systemd/manul.service")" ]; then
    ln -sfn "$UNIT" "$WANTS" && say "re-pointed its autostart link"
fi
systemctl --user daemon-reload
if [ "${1:-}" = --enable ]; then
    systemctl --user enable --now manul.service && say "enabled and started"
elif systemctl --user is-active -q manul.service; then
    systemctl --user restart manul.service && say "restarted the running cat"
fi
case ":$PATH:" in *":$BIN:"*) ;; *) say "note: $BIN isn't on your PATH; call it as $BIN/manul";; esac
say "Done. Try: manul treat"
