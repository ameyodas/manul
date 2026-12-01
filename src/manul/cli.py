"""The `manul` command.

  manul                        run the cat (what manul.service does)
  manul settings [--page P]    open its settings window (also: manul-settings)
  manul COMMAND [ARG]          tell the running cat something: pet, come, treat, play, nap, wakeup,
                               show, hide SECONDS, trick NAME, moth, weather, reload, sleep, wake

Telling it something is just a datagram on $XDG_RUNTIME_DIR/manul.sock, so this path stays tiny:
GTK is only imported to run the cat or its settings.
"""
import os
import socket
import sys

RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
SOCK = os.path.join(RUNTIME, "manul.sock")
LAYER_SHELL = "/usr/lib/libgtk4-layer-shell.so"
COMMANDS = {"pet", "come", "treat", "play", "nap", "wakeup", "show", "hide", "trick", "moth", "weather",
            "reload", "sleep", "wake", "status"}
USAGE = __doc__.split("\n\n")[1]


def relaunch_env():
    """Environment for running this package again with `python -m manul`, however it was installed."""
    env = dict(os.environ)
    root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))   # the dir holding manul/
    env["PYTHONPATH"] = os.pathsep.join(p for p in (root, env.get("PYTHONPATH", "")) if p)
    return env


def relaunch(*args, argv_only=False):
    """Run `python -m manul ARGS` in place of this process (or just return that argv)."""
    argv = [sys.executable, "-m", "manul", *args]
    if argv_only:
        return argv
    os.execve(sys.executable, argv, relaunch_env())


def send(words):
    try:
        socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM).sendto(" ".join(words).encode(), SOCK)
    except OSError:
        return 1                                       # not running: nothing to tell
    return 0


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    if args and args[0] in ("-V", "--version"):
        from . import __version__
        print(__version__)
        return 0
    if args and args[0] == "settings":
        from . import settings
        return settings.main(args[1:])
    if args:
        if args[0] not in COMMANDS:
            print(f"manul: unknown command {args[0]!r}\n\n{USAGE}", file=sys.stderr)
            return 2
        return send(args)
    # gtk4-layer-shell has to be loaded before libwayland-client: start over with it preloaded
    if "libgtk4-layer-shell" not in os.environ.get("LD_PRELOAD", "") and os.path.exists(LAYER_SHELL):
        os.environ["LD_PRELOAD"] = (LAYER_SHELL + " " + os.environ.get("LD_PRELOAD", "")).strip()
        relaunch()
    from . import app
    return app.main()


def settings_main():
    """The `manul-settings` command."""
    from . import settings
    return settings.main(sys.argv[1:])
