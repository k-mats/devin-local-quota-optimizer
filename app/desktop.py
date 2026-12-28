"""Opt-in per-user installation. Do not overwrite existing or unrecognized agents."""
import base64
import fcntl
import json
import os
from pathlib import Path
import pkgutil
import sys
import tempfile
import time
import zipfile

ID = "local-devin-auto-sidekick"
NAME = "Devin Local Auto Sidekick"
VERSION = "1.2.1"


def paths(home, next_channel):
    settings = ".windsurf-next" if next_channel else ".windsurf"
    dest = "Devin Local Auto Sidekick Next" if next_channel else NAME
    return (home / settings / "acp/registry.json",
            home / "Library/Application Support" / dest / "devin-local-auto-sidekick.pyz")


def entry(package, devin):
    # Read the same transparent mask from source and from the installed zipapp.
    svg = pkgutil.get_data(__name__, "icon.svg")
    icon = "data:image/svg+xml;base64," + base64.b64encode(svg).decode("ascii")
    py = "/usr/bin/python3" if Path("/usr/bin/python3").is_file() else sys.executable
    cmd = {"archive": "", "cmd": py, "args": ["-I", "-B", str(package), "proxy", "--devin", devin]}
    return dict(id=ID, name=NAME, version=VERSION, authors=["Local"], icon=icon,
                description="Automatically switches the Fusion Sidekick in Devin Local based on your remaining Devin quota. The Lead stays fixed.",
                license="MIT", distribution={"binary": {
                    "darwin-aarch64": cmd, "darwin-x86_64": cmd}})


def safe_dict(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("Duplicate JSON key in registry")
        out[key] = value
    return out


def atomic(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            temp.unlink()
            raise
    try:
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def apply(home, source, devin, next_channel=False, remove=False, preview=False):
    registry, package = paths(home, next_channel)
    if preview:
        print(json.dumps({"registry": str(registry), "agent": entry(package, devin)}, indent=2))
        return
    if registry.is_symlink() or package.is_symlink():
        raise ValueError("Symlink destination. No changes made.")
    if remove and not registry.exists():
        print("Already unregistered.")
        return
    registry.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (registry.parent / ".devin-local-auto-sidekick.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        original = registry.read_bytes() if registry.exists() else None
        cfg = (json.loads(original, object_pairs_hook=safe_dict) if original is not None else
               {"version": "1.0.0", "agents": [], "extensions": []})
        if not isinstance(cfg, dict) or not isinstance(cfg.get("agents"), list):
            raise ValueError("Unknown ACP registry format. No changes made.")
        agents = cfg["agents"]
        if not all(isinstance(agent, dict) for agent in agents):
            raise ValueError("Invalid agent list")
        old = [agent for agent in agents if agent.get("id") == ID]
        if len(old) > 1 or any(agent.get("name") == NAME and agent.get("id") != ID for agent in agents):
            raise ValueError("An agent already uses this name or ID")
        if old:
            try:
                old_devin = old[0]["distribution"]["binary"]["darwin-aarch64"]["args"][-1]
            except (KeyError, TypeError, IndexError):
                raise ValueError("This registration is not managed by this installer") from None
            if old[0] != entry(package, old_devin):
                raise ValueError("Registration edited externally. Preserving it.")
        if remove:
            if not old:
                print("Already unregistered.")
                return
            agents.remove(old[0])
        else:
            if not zipfile.is_zipfile(source):
                raise ValueError("Run install from the packaged .pyz")
            payload = source.read_bytes()
            if package.exists() and package.read_bytes() != payload:
                raise ValueError("A different version is already installed. Preserving both files.")
            new = entry(package, devin)
            if old:
                agents[agents.index(old[0])] = new
            else:
                agents.append(new)
            package.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not package.exists():
                atomic(package, payload)
        if original is None or json.loads(original) != cfg:
            if (registry.read_bytes() if registry.exists() else None) != original:
                raise ValueError("Registry changed during installation. Retry.")
            if original is not None:
                backup = registry.with_name("registry.json." + str(time.time_ns()) + ".bak")
                atomic(backup, original)
                print("Backup:", backup)
            atomic(registry, (json.dumps(cfg, ensure_ascii=False, indent=2)+"\n").encode())
        if json.loads(registry.read_bytes()) != cfg:
            raise ValueError("Could not verify written registry")
        if remove and package.exists() and source.is_file() and package.read_bytes() == source.read_bytes():
            package.unlink()
        print("Unregistered" if remove else "Registered", NAME, "in", registry)
        print("In Devin Desktop run: Reload ACP Connections")
