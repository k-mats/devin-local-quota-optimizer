#!/usr/bin/env python3
"""Check the Devin provider in CodexBar, using only Python 3.9+ and CodexBar.

    python3 probe_devin_quota.py
    python3 probe_devin_quota.py --json

Sign in to app.devin.ai in Chrome and open Usage & Limits for your personal
organization first. The CLI runs once. No raw response or provider identifiers
other than 'devin' are saved or printed. This script never handles login data
directly. Exit 0 = both windows, 2 = unavailable, 3 = incomplete or stale.
"""
import argparse
import datetime as dt
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

JST = dt.timezone(dt.timedelta(hours=9))


def cli_path():
    for p in (shutil.which("codexbar"),
              "/Applications/CodexBar.app/Contents/Helpers/CodexBarCLI",
              "~/Applications/CodexBar.app/Contents/Helpers/CodexBarCLI",
              "/opt/homebrew/bin/codexbar", "/usr/local/bin/codexbar"):
        if p and Path(p).expanduser().is_file() and os.access(os.path.expanduser(p), os.X_OK):
            return os.path.expanduser(p)
    return None


def category(text):
    for key, pattern in [
        ("VERSION", "unknown provider|unrecognized provider|unknown option|unexpected argument"),
        ("NO_SESSION", "no devin session found"),
        ("BROWSER_ACCESS", "could not read chromium local storage"),
        ("REAUTH", "token (?:was )?rejected|session expired|unauthorized"),
        ("RATE_LIMIT", "rate limit|429"),
        ("NETWORK", "timed out|timeout|network|offline|connection|resolve host|host.*not be found"),
        ("ORG", "organization|organisation|org id|org-id|orgid"),
        ("ACCESS", "permission|denied|not permitted"),
        ("CONFIG", "disabled|provider is off|not enabled|configuration"),
        ("AUTH", "login|sign.in|logged in|session|authentication|localstorage|token|401|403"),
    ]:
        if re.search(pattern, text, re.I):
            return key
    return "PROVIDER_ERROR"


def timestamp(s):
    if not isinstance(s, str):
        return None
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return t.astimezone(JST) if t.tzinfo else None
    except (ValueError, OverflowError):
        return None


def fmt(t):
    return t.isoformat(timespec="seconds") if t else None


def parse(data, now):
    rows = data if isinstance(data, list) else [data]
    rows = [r for r in rows if isinstance(r, dict) and r.get("provider") == "devin"]
    if len(rows) != 1:
        return {"status": "MULTIPLE_ACCOUNTS" if rows else "UNEXPECTED_JSON"}
    row = rows[0]
    u = row.get("usage")
    if row.get("error") or not isinstance(u, dict):
        return {"status": category(str(row.get("error") or ""))}
    out = {"status": "PARTIAL", "checkedAt": fmt(now), "windows": {}}
    login = (u.get("identity") or {}).get("loginMethod") or u.get("loginMethod")
    if isinstance(login, str) and login.lower().strip() in ("pro", "devin pro"):
        out["plan"] = "Pro"
    measured = timestamp(u.get("updatedAt"))
    if measured:
        out["updatedAt"] = fmt(measured)
    stale = measured is not None and abs((now - measured).total_seconds()) > 300
    labels = row.get("rateWindowLabels") or u.get("rateWindowLabels") or {}
    for slot in ("primary", "secondary", "tertiary"):
        w = u.get(slot)
        if not isinstance(w, dict):
            continue
        used = w.get("usedPercent")
        if type(used) not in (int, float) or not 0 <= used <= 100 or not math.isfinite(used):
            continue
        minutes = w.get("windowMinutes")
        label = str(labels.get(slot, "") if isinstance(labels, dict) else "").lower()
        name = {1440: "daily", 10080: "weekly"}.get(minutes)
        if not name and minutes is None:
            if "daily" in label or "日次" in label:
                name = "daily"
            elif "weekly" in label or "週次" in label:
                name = "weekly"
        name = name or slot
        if name in out["windows"]:
            return {"status": "AMBIGUOUS_WINDOWS"}
        reset = timestamp(w.get("resetsAt"))
        if reset and reset <= now:
            stale = True
        out["windows"][name] = dict(slot=slot, usedPercent=used,
                                    remainingPercent=round(100-used, 6), resetsAt=fmt(reset))
    if stale:
        out["status"] = "STALE"
    elif all(k in out["windows"] for k in ("daily", "weekly")):
        out["status"] = "PASS"
    return out


def probe():
    exe = cli_path()
    if not exe:
        return {"status": "NOT_INSTALLED"}
    try:
        run = subprocess.run([exe, "usage", "--provider", "devin", "--format", "json", "--json-only"],
                             stdin=subprocess.DEVNULL, capture_output=True, timeout=55,
                             text=True, errors="replace")
    except subprocess.TimeoutExpired:
        return {"status": "TIMEOUT"}
    except OSError:
        return {"status": "CLI_START_FAILED"}
    if run.returncode:
        return {"status": category(run.stdout + "\n" + run.stderr), "exit": run.returncode}
    try:
        return parse(json.loads(run.stdout), dt.datetime.now(JST))
    except (ValueError, TypeError, AttributeError, OverflowError):
        return {"status": "UNEXPECTED_JSON"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = probe()
    ok = report["status"] == "PASS"
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("Devin / CodexBar", report["status"], "plan=" + report.get("plan", "未確認"))
        if "checkedAt" in report:
            print("確認時刻", report["checkedAt"], "取得元の更新時刻", report.get("updatedAt", "不明"))
        for k, w in report.get("windows", {}).items():
            title = {"daily": "日次", "weekly": "週次"}.get(k, "期間未確認")
            print(f"{title} ({w['slot']}) 残り {w['remainingPercent']}%  使用 {w['usedPercent']}%  "
                  f"リセット {w['resetsAt'] or '不明'}")
        if report["status"] == "NOT_INSTALLED":
            print("macOS でのインストール方法  brew install --cask codexbar")
        elif report["status"] in ("AUTH", "ORG", "CONFIG", "NO_SESSION", "BROWSER_ACCESS", "REAUTH"):
            print("Chrome で個人用 Devin の Usage & Limits を開き、CodexBar の Devin 設定を Automatic にしてください。")
    return 0 if ok else (3 if report.get("windows") else 2)


if __name__ == "__main__":
    sys.exit(main())
