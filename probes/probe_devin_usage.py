#!/usr/bin/env python3
"""Read daily and weekly quota from a fresh local Devin CLI /usage panel.

Run: python3 probe_devin_usage.py [--json]    (Python 3.9+, macOS/Linux)
No CodexBar or third-party packages. No --print, no auto-approval, no chat prompt.
Does not attach to an existing session. The CLI itself may create local session records.
Exit 0: both remaining percentages resolved. Exit 2: unavailable or ambiguous.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import struct
import subprocess
import sys
import termios
import time

OSC = re.compile(r"\x1b\].*?(?:\x07|\x1b\\)", re.S)
CSI = re.compile(r"\x1b\[[0-?]*[ -/]*([@-~])")
PERIOD = re.compile(r"\b(daily|weekly)\b|日次|週次|週間|1日あたり", re.I)
PERCENT = re.compile(r"(?<![-\d.])(\d{1,3}(?:\.\d+)?)\s*[%％]")
LEFT = re.compile(r"\b(?:remaining|left|available|remains)\b|残り|残量", re.I)
USED = re.compile(r"\b(?:used|consumed|spent)\b|使用済|消費済|利用済", re.I)
RESET = re.compile(r"\b(?:resets?|refresh(?:es)?)\b|リセット", re.I)
SAFE_WORD = re.compile(
    r"\b(?:daily|weekly|quota|usage|allowance|limit|limits|used|consumed|spent|left|remaining|remains|available|"
    r"resets?|refresh(?:es)?|in|on|at|today|tomorrow|day[s]?|hours?|minutes?|seconds?|"
    r"mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?|"
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|am|pm|jst|utc)\b|"
    r"(?<![\w.])\d{1,4}(?:[.:/-]\d{1,4}){0,2}(?:\s*[%％]|[dhms]|am|pm)?(?!\w)|"
    r"日次|週次|週間|使用済み?|消費済み?|残り|残量|リセット|時間|分|秒", re.I)


def plain(data):
    s = OSC.sub("", data.decode("utf-8", errors="replace"))
    def movement(m):
        c = m[1]
        return "\n" if c in "ABDEFHf" else " " if c in "CG" else ""
    return CSI.sub(movement, s).replace("\r", "\n")


def safe(text):
    # Return only quota vocabulary and short numbers. Do not dump terminal output.
    if "@" in text or "://" in text or re.search(r"token|secret|api.key|bearer", text, re.I):
        return ""
    return " ".join(SAFE_WORD.findall(text))[:125]


def direction(line):
    a, b = bool(LEFT.search(line)), bool(USED.search(line))
    return None if a == b else "left" if a else "used"


def parse(text):
    rows = [" ".join(t.split()) for t in text.splitlines() if t.strip()]
    items = []
    for line in rows:
        pieces = re.split(r"(?i)(?=\b(?:daily|weekly)\b|日次|週次)", line)
        items.extend(p.strip() for p in pieces if p.strip())
    found, hints = {}, []
    for i, row in enumerate(items):
        tag = PERIOD.search(row)
        if not tag:
            continue
        key = "daily" if tag[0].lower() in ("daily", "日次", "1日あたり") else "weekly"
        block = row
        for next_row in items[i+1:i+4]:
            if PERIOD.search(next_row) or (PERCENT.search(block) and PERCENT.search(next_row)):
                break
            if RESET.search(block) and PERCENT.search(block):
                break
            if PERCENT.search(next_row) or RESET.search(next_row) or not PERCENT.search(block):
                block += " " + next_row
            else:
                break
        hint = safe(block)
        if hint and hint not in hints:
            hints.append(hint)
        values = PERCENT.findall(block)
        if len(values) != 1 or float(values[0]) > 100 or not hint:
            continue
        kind = direction(block)
        v = float(values[0])
        item = {"displayedPercent": v, "meaning": kind or "unknown"}
        if kind:
            item["remainingPercent"] = v if kind == "left" else round(100 - v, 5)
        reset = RESET.search(block)
        if reset:
            item["resetText"] = safe(block[reset.start():])
        if key in found and found[key] != item:
            return {"status": "AMBIGUOUS", "hints": hints[-4:]}
        found[key] = item
    complete = all("remainingPercent" in found.get(k, {}) for k in ("daily", "weekly"))
    return {"status": "PASS" if complete else "UNCONFIRMED", "windows": found, "hints": hints[-4:]}


class Stop(Exception):
    pass


def run_cli():
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 52, 154, 0, 0))
    proc = None
    data = bytearray()
    def read_for(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if not select.select([master], [], [], max(0, end-time.monotonic()))[0]:
                break
            try:
                part = os.read(master, 65536)
            except OSError:
                break
            if not part:
                break
            data.extend(part)
            if b"\x1b[6n" in part:
                os.write(master, b"\x1b[1;1R")
            if len(data) > 4000000:
                raise Stop("OUTPUT_LIMIT")
        s = plain(data)
        if re.search("connection failed|failed to fetch team settings|network is unreachable|could not resolve", s, re.I):
            raise Stop("NETWORK")
        if re.search("failed to lock session|session initialization failed", s, re.I):
            raise Stop("SESSION_INIT")
        if re.search(r"trust (?:the files in |this |the current )?(?:folder|directory|workspace)|accept and continue", s, re.I):
            raise Stop("WORKSPACE_TRUST")
        if re.search(r"sign in to devin|choose a login|log in to devin|authentication failed|not logged in", s, re.I):
            raise Stop("LOGIN")
        if proc.poll() is not None:
            raise Stop("CLI_EXITED")
        return s
    try:
        # A separate local session, never the user's active conversation.
        proc = subprocess.Popen(["devin", "--process-model", "in-process"],
                                cwd=Path(__file__).resolve().parent,
                                env=dict(os.environ, TERM="xterm-256color", LANG="en_US.UTF-8"),
                                stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        slave = None
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            startup = read_for(.35)
            if "Ask Devin to" in startup or ("❭" in startup and b"state=idle" in data):
                read_for(1.6)
                break
        else:
            raise Stop("NO_INPUT_PROMPT")
        data.clear()
        for byte in b"/usage":
            os.write(master, bytes([byte]))
            time.sleep(.075)
        preview = read_for(.7)
        if "/usage" not in preview and not re.search(r"\busage\b", preview, re.I):
            raise Stop("NO_COMMAND_PREVIEW")
        data.clear()
        os.write(master, b"\r")
        end = time.monotonic() + 16
        while time.monotonic() < end:
            report = parse(read_for(.5))
            if len(report.get("windows", {})) == 2:
                return parse(read_for(.7))
        return report
    finally:
        if slave is not None:
            os.close(slave)
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        os.close(master)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        r = run_cli()
    except Stop as e:
        r = {"status": str(e)}
    except FileNotFoundError:
        r = {"status": "DEVIN_NOT_FOUND"}
    except OSError as e:
        r = {"status": "OS_ERROR", "errno": e.errno}
    if args.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print("Devin CLI /usage", r["status"])
        for key, label in (("daily", "日次"), ("weekly", "週次")):
            item = r.get("windows", {}).get(key, {})
            if "remainingPercent" in item:
                print(f"{label} 残り {item['remainingPercent']:g}%  {item.get('resetText','')}")
        for h in r.get("hints", []):
            print("表示:", h)
    return 0 if r["status"] == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
