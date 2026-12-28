#!/usr/bin/env python3
"""Devin Desktop 向け Fusion 切替の事前検証。Python 3.9+、外部ライブラリ不要。

    python3 probe_devin_fusion.py
    python3 probe_devin_fusion.py --in-process

空の一時ディレクトリで devin acp を起動し、1つの新規セッション内で
Sonnet 5.6 → SWE-2.1 → Sonnet 5.6 を検査。既存の会話や設定は編集しない。
session/prompt は送らず、ツール実行も許可しない。実際の推論や課金は検証対象外。
終了コード 0 = 設定の往復と XHigh を確認、2 = 未確認、3 = 往復のみ確認。
"""
import argparse
import json
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time

SONNET = "claude-sonnet-5-6"
SWE = "swe-2-1"
PAIR = re.compile(r"fusion-gpt-6-3-astra(?:-(low|medium|high|xhigh|max))?"
                  r"-sidekick-(claude-sonnet-5-6|swe-2-1)(?:-(low|medium|high|xhigh|max))?$")


class Problem(Exception):
    pass


def reason(err):
    # Never print raw messages, session IDs, stderr, or credentials.
    msg = str(err.get("message", "")).lower()
    for phrase, label in (
        ("connection failed", "ネットワーク接続失敗"),
        ("failed to fetch team settings", "チーム設定の取得失敗"),
        ("authentication", "認証失敗"),
        ("invalid value", "設定値が拒否されました"),
        ("invalid param", "引数が拒否されました"),
        ("not found", "要求された機能または項目が見つかりません"),
    ):
        if phrase in msg:
            return label
    return "ACP エラー"


class RPC:
    """Line-delimited JSON-RPC over stdio. Never reuse request IDs."""
    def __init__(self, proc):
        self.proc = proc
        self.queue = queue.Queue()
        self.counter = 0
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            for line in self.proc.stdout:
                self.queue.put(line)
        finally:
            self.queue.put(None)

    def send(self, data):
        self.proc.stdin.write((json.dumps(data) + "\n").encode())
        self.proc.stdin.flush()

    def call(self, method, **params):
        self.counter += 1
        self.send(dict(jsonrpc="2.0", id=self.counter, method=method, params=params))
        deadline = time.monotonic() + 40
        while True:
            wait = deadline - time.monotonic()
            if wait <= 0:
                raise Problem(method + " 応答待ちタイムアウト")
            try:
                line = self.queue.get(timeout=wait)
            except queue.Empty:
                raise Problem(method + " 応答待ちタイムアウト") from None
            if line is None:
                raise Problem(method + " で ACP プロセスが終了")
            obj = json.loads(line)
            if "method" in obj:
                if "id" in obj:
                    self.send(dict(jsonrpc="2.0", id=obj["id"],
                                   error=dict(code=-32601, message="Unsupported by read-only probe")))
                continue
            if obj.get("id") != self.counter:
                continue
            if "error" in obj:
                err = obj["error"]
                raise Problem(f"{method} ({err.get('code')}) {reason(err)}")
            return obj["result"]


def option(opts, key):
    return next((x for x in opts if x.get("id") == key),
                next((x for x in opts if x.get("category") == key), {}))


def values(opt):
    for x in opt.get("options", []):
        if "options" in x:
            yield from values(x)
        elif isinstance(x.get("value"), str):
            yield x["value"]


def match(uid):
    return PAIR.fullmatch(uid or "")


def desired(opts, sidekick):
    ids = [uid for uid in values(option(opts, "model"))
           if match(uid) and match(uid)[2] == sidekick]
    if not ids:
        raise Problem("ACP の選択肢に GPT-6.3 Astra + " + sidekick + " を確認できません")
    # Devin can expose one representative ID per pair plus a separate thought_level.
    return min(ids, key=lambda uid: (match(uid)[3] != "medium", match(uid)[1] != "xhigh"))


def check_session(rpc, session_id, initial):
    opts = initial
    if not option(opts, "model"):
        raise Problem("session/new に model 選択肢がありません")
    candidates = [u for u in values(option(opts, "model"))
                  if u.startswith("fusion-gpt-6-3-astra") and
                  ("sonnet-5-6" in u or "swe-2-1" in u)]
    print("ACP の対象候補数", len(candidates))
    for uid in candidates[:6]:
        if re.fullmatch("[a-zA-Z0-9._-]{1,160}", uid):
            print("  ", uid)

    def change(key, value):
        nonlocal opts
        reply = rpc.call("session/set_config_option", sessionId=session_id,
                         configId=option(opts, key)["id"], value=value)
        if reply.get("sessionId", session_id) != session_id:
            raise Problem("セッション ID が変化しました")
        opts = reply.get("configOptions", [])
        if not option(opts, "model").get("currentValue"):
            raise Problem("応答に model.currentValue がありません")

    def verify_pair(side):
        uid = option(opts, "model").get("currentValue")
        m = match(uid)
        if not m or m[2] != side:
            raise Problem(f"応答が期待した組み合わせ GPT-6.3 Astra + {side} と一致しません")
        return m

    issues = set()
    for i, side in enumerate((SONNET, SWE, SONNET), 1):
        uid = desired(opts, side)
        change("model", uid)
        verify_pair(side)
        effort = option(opts, "thought_level")
        if effort and effort.get("currentValue") != "xhigh" and "xhigh" in values(effort):
            print(f"  {i}. モデル選択後に Lead の推論強度を XHigh に設定")
            change("thought_level", "xhigh")
        m = verify_pair(side)
        effort = option(opts, "thought_level")
        level = effort.get("currentValue") if effort else m[1]
        if level != "xhigh":
            issues.add("全段階での XHigh は未確認")
        if m[3] != "medium":
            issues.add("Sidekick の ID が Medium 以外、または強度不明")
        speed = option(opts, "speed").get("currentValue")
        if speed not in (None, False, "normal", "standard", "default", "off"):
            issues.add("通常速度を要確認")
        level = level if level in ("low", "medium", "high", "xhigh", "max") else "?"
        print(f"{i}/3  {m[0]}  Lead推論強度={level}  同一セッション")
    if issues:
        print("PARTIAL  Sidekick は往復成功。", " / ".join(sorted(issues)))
        return 3
    print("PASS  同一セッション内で Sonnet → SWE → Sonnet の設定応答と XHigh を確認")
    return 0


def probe(proc, cwd):
    rpc = RPC(proc)
    hello = rpc.call("initialize", protocolVersion=1, clientCapabilities={},
                     clientInfo=dict(name="fusion-switch-probe", version="1.0.0"))
    if hello.get("protocolVersion") != 1:
        raise Problem("ACP バージョン不一致")
    print("initialize OK", flush=True)
    info = rpc.call("session/new", cwd=cwd, mcpServers=[])
    sid = info.get("sessionId")
    if not isinstance(sid, str) or not sid:
        raise Problem("sessionId なし")
    print("session/new OK  新規セッション 1 件", flush=True)
    try:
        return check_session(rpc, sid, info.get("configOptions", []))
    finally:
        caps = hello.get("agentCapabilities", {}).get("sessionCapabilities", {})
        if caps.get("close") is not None:
            try:
                rpc.call("session/close", sessionId=sid)
            except (Problem, OSError):
                print("注意  session/close 未確認。検証用プロセスを終了します")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--in-process", action="store_true", help="デーモンを使わず確認")
    args = parser.parse_args()
    cmd = ["devin", "acp"]
    if args.in_process:
        cmd.extend(["--process-model", "in-process"])
    with tempfile.TemporaryDirectory(prefix="devin-fusion-check-") as cwd:
        version = subprocess.run(["devin", "--version"], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, timeout=10, cwd=cwd)
        print(version.stdout.strip(), " / ", " ".join(cmd))
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, cwd=cwd) as proc:
            try:
                return probe(proc, cwd)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        proc.kill()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Problem as exc:
        print("INCONCLUSIVE ", exc)
        sys.exit(2)
    except FileNotFoundError:
        print("INCONCLUSIVE  devin コマンドが見つかりません")
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        print("INCONCLUSIVE  ACP 起動または応答形式を確認してください", type(exc).__name__)
        sys.exit(2)
