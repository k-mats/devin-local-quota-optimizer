"""Devin Local Auto Sidekick switches the Fusion Sidekick based on remaining Devin quota."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile

import bridge
import desktop
import quota
from policy import Unverified, choose, remaining


def find_devin(arg):
    if arg:
        paths = [arg]
    else:
        paths = [shutil.which("devin"), "/opt/homebrew/bin/devin", "/usr/local/bin/devin"]
    for item in paths:
        if item and Path(item).is_absolute() and os.access(item, os.X_OK) and Path(item).is_file():
            return item
    raise Unverified("Devin CLI が見つかりません。--devin に絶対パスを指定してください。")


def interrupted(*_):
    raise quota.Stop("CANCELLED")


async def run(devin, command, check_dir):
    loop = asyncio.get_running_loop()
    owner = asyncio.current_task()
    loop.add_signal_handler(signal.SIGTERM, owner.cancel)
    return await bridge.launch(devin, command, check_dir)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "usage", "proxy", "install", "preview", "uninstall"])
    parser.add_argument("--devin", help="absolute path to the local devin executable")
    parser.add_argument("--next", action="store_true", help="use the Devin Desktop Next registry")
    parser.add_argument("--version", action="version", version=desktop.VERSION)
    args = parser.parse_args()
    source = Path(sys.argv[0]).resolve()
    devin = find_devin(args.devin) if args.command != "uninstall" else None
    # Desktop may start with a minimal PATH. Use the same CLI for ACP and /usage.
    if devin:
        os.environ["PATH"] = str(Path(devin).parent) + os.pathsep + os.environ.get("PATH", os.defpath)
    if args.command in ("install", "preview", "uninstall"):
        desktop.apply(Path.home(), source, devin, next_channel=args.next,
                      remove=args.command == "uninstall", preview=args.command == "preview")
        return 0
    if args.command == "usage":
        signal.signal(signal.SIGTERM, interrupted)
        try:
            report = quota.run_cli(devin, source.parent)
        except quota.Stop as exc:
            report = {"status": str(exc)}
        report["sidekick"] = choose(report)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if remaining(report) else 2
    child = [sys.executable, "-I", "-B", str(source), "usage", "--devin", devin]
    if args.command == "check":
        with tempfile.TemporaryDirectory(prefix="devin-local-auto-sidekick-") as temp:
            return asyncio.run(run(devin, child, temp))
    return asyncio.run(run(devin, child, None))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, asyncio.CancelledError):
        sys.exit(130)
    except Unverified as exc:
        bridge.info(str(exc))
        sys.exit(2)
    except (ValueError, OSError) as exc:
        if sys.argv[1:2] in (["install"], ["uninstall"], ["preview"]):
            bridge.info(str(exc))
        else:
            bridge.info(type(exc).__name__ + ": proxy stopped")
        sys.exit(2)
