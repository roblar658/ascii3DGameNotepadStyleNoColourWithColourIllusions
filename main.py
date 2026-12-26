"""Startpunkt for mork 3D ASCII-nattverden med 4 NPC-er, snakkebobler og auto-kamera."""

import multiprocessing
import sys

from ascii_world.app import AsciiNightWorldApp


def _get_arg(args, flag, default, cast):
    if flag in args:
        idx = args.index(flag)
        if idx + 1 < len(args):
            try:
                return cast(args[idx + 1])
            except ValueError:
                return default
    return default


def main():
    multiprocessing.freeze_support()
    args = sys.argv[1:]

    rows = max(80, min(260, _get_arg(args, "--rows", 152, int)))
    font_px = max(2, min(12, _get_arg(args, "--font-size", 3, int)))
    use_cache = "--no-cache" not in args
    use_mp = "--single-thread" not in args

    app = AsciiNightWorldApp(
        rows=rows,
        font_px=font_px,
        use_cache=use_cache,
        use_multiprocessing=use_mp,
    )
    app.run()


if __name__ == "__main__":
    main()
