#!/usr/bin/env python3
"""Offline fixture. The only subprocess used by the end-to-end tests."""
import json
import os
import sys
import time
import tty
from pathlib import Path

root = Path(os.environ["FIXTURE"])
sonnet = "fusion-gpt-6-3-astra-high-sidekick-claude-sonnet-5-6-medium"
swe = "fusion-gpt-6-3-astra-high-sidekick-swe-2-1-medium"


def event(text):
    with (root / "calls").open("a") as out:
        print(text, file=out, flush=True)


def terminal():
    assert sys.argv[1:] == ["--process-model", "in-process"]
    assert os.isatty(0)
    tty.setraw(0)
    print("\r\n❭ Ask Devin to build features\r\n", flush=True)
    buf = b""
    while not buf.endswith(b"\r"):
        char = os.read(0, 1)
        if not char:
            return
        os.write(1, char)
        buf += char
    assert buf == b"/usage\r"
    event("usage")
    daily, weekly = (root / "quota").read_text().split()
    print(f"\r\n\x1b[32mDaily\x1b[0m {daily}% used resets in 14h 44m\r\nWeekly {weekly}% used resets in 5d 14h\r\n", flush=True)
    time.sleep(10)


def send(**msg):
    print(json.dumps(dict(jsonrpc="2.0", **msg)), flush=True)


def acp():
    models = {}
    reverse = {}
    modes = {"accept-edits":"Code", "smart":"Smart", "ask":"Ask", "plan":"Plan", "bypass":"Bypass Permissions"}
    embedded = (root / "embedded-effort").exists()
    ids = [sonnet, swe]
    if embedded:
        ids = [pair.replace("-high-", "-" + level + "-") for pair in ids
               for level in ("low", "medium", "high", "xhigh", "max")]
    for row in sys.stdin:
        msg = json.loads(row)
        method = msg.get("method")
        key = msg.get("id")
        p = msg.get("params", {})
        if not method:
            assert key in reverse
            assert msg["result"]["outcome"]["outcome"] == "cancelled"
            send(id=reverse.pop(key), result={"stopReason": "end_turn"})
            continue
        event(method)
        if method == "initialize":
            send(id=key, result={"protocolVersion":1, "agentCapabilities":{"sessionCapabilities":{"close":{}}}})
            continue
        if method == "session/new":
            sid = "s" + str(len(models)+1)
            models[sid] = {"model":"swe-2-high", "thought_level":"high", "mode":"accept-edits"}
        else:
            sid = p["sessionId"]
        state = models[sid]
        if method == "session/set_config_option":
            if (root / "deny").exists():
                send(id=key, error={"code":-32602, "message":"SENSITIVE_DEBUG"})
                continue
            k, v = p["configId"], p["value"]
            event(k + "=" + v)
            if k == "model":
                assert v in ids
                state["thought_level"] = "high"
            elif k == "mode":
                assert v in modes
                update = dict(sessionUpdate="current_mode_update", currentModeId=v)
                send(method="session/update", params=dict(sessionId=sid, update=update))
            else:
                assert not embedded and k == "thought_level"
            state[k] = v
        if method in ("session/new","session/set_config_option"):
            fields = [("model", ids)]
            if not embedded:
                fields.append(("thought_level", ["high", "xhigh"]))
            opts = [dict(id=k, type="select", category=k, currentValue=state[k],
                         options=[dict(value=x, name=x) for x in options])
                    for k,options in fields]
            opts.append(dict(id="mode", type="select", category="mode", currentValue=state["mode"],
                             options=[dict(value=k, name=v) for k,v in modes.items()]))
            if embedded:
                update = dict(sessionUpdate="config_option_update", configOptions=opts)
                send(method="session/update", params=dict(sessionId=sid, update=update))
            if method == "session/new":
                # Real CLI sends its default before the opening reply, even when
                # the proxy will configure Smart before returning that reply.
                update = dict(sessionUpdate="current_mode_update", currentModeId=state["mode"])
                send(method="session/update", params=dict(sessionId=sid, update=update))
            result = dict(sessionId=sid, configOptions=opts)
            if method == "session/new":
                result["modes"] = dict(currentModeId=state["mode"],
                                       availableModes=[dict(id=k, name=v) for k,v in modes.items()])
            send(id=key, result=result)
        elif method == "session/prompt":
            assert state["model"] in ids
            event("prompt-mode=" + state["mode"])
            if embedded:
                assert "-xhigh-sidekick-" in state["model"]
            else:
                assert state["thought_level"] == "xhigh"
            assert msg["_meta"]["fixture"] and p["prompt"][0]["text"] == "PRIVATE_PROMPT"
            update = {"sessionUpdate":"agent_message_chunk","content":{"type":"text","text": state["model"]}}
            send(method="session/update",params=dict(sessionId=sid,update=update))
            reverse[1]=key
            send(id=1,method="session/request_permission",params=dict(sessionId=sid,options=[]))
        elif method == "session/close":
            send(id=key,result={})
        elif method == "session/cancel":
            for item in list(reverse):
                send(id=reverse.pop(item),result={"stopReason":"cancelled"})
        else:
            send(id=key, result=p)


if __name__ == "__main__":
    if sys.argv[1:] == ["acp"]:
        acp()
    else:
        terminal()
