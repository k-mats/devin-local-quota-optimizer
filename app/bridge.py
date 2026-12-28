"""Bidirectional ACP over stdio. No prompt text or tool arguments are logged."""
import asyncio
import json
import sys
from dataclasses import dataclass, field

import picker
from policy import Unverified, choose, configure, mode, remaining, verify, with_mode, SWE, SONNET

LIMIT = 64 * 1024 * 1024
OPEN = {"session/new", "session/load", "session/resume"}
CLOSE = {"session/close", "session/delete"}
EDIT = {"session/set_config_option", "session/set_model", "session/set_mode"}
PROMPT = "session/prompt"


def line(obj):
    return (json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode()


def result(i, **reply):
    return dict(jsonrpc="2.0", id=i, result=reply)


def error(i, message, code=-32000):
    return dict(jsonrpc="2.0", id=i, error=dict(code=code, message=message))


def info(msg):
    print("[Devin Local Quota Optimizer]", msg, file=sys.stderr, flush=True)


def emit(obj):
    sys.stdout.buffer.write(line(obj))
    sys.stdout.buffer.flush()


@dataclass
class Session:
    options: list
    opening: bool = False
    displayed: object = None
    preparing: object = None
    active: bool = False
    editing: int = 0
    sequence: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


async def stop(proc):
    if proc.returncode is not None:
        return
    try:
        proc.terminate()
        await asyncio.wait_for(proc.wait(), 3)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        await proc.wait()
    except ProcessLookupError:
        pass


async def quota_report(command):
    proc = await asyncio.create_subprocess_exec(*command, stdin=asyncio.subprocess.DEVNULL,
               stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), 20)
        report = json.loads(out)
        if not isinstance(report, dict) or (proc.returncode and report.get("status") == "PASS"):
            return {"status": "INVALID"}
        return report
    except (ValueError, UnicodeError, asyncio.TimeoutError):
        return {"status": "UNAVAILABLE"}
    finally:
        await stop(proc)


class Bridge:
    def __init__(self, proc, reader, send=emit, check=False):
        self.proc = proc
        self.get_usage = reader
        self.send = send
        self.check = check
        self.serial = 0
        self.local = {}       # Internally generated calls, never visible to Desktop.
        self.forwarded = {}   # Backend ID -> (client ID, method, session ID, legacy mode).
        self.sessions = {}
        self.jobs = set()

    def next_id(self):
        self.serial += 1
        return self.serial

    def write(self, msg):
        self.proc.stdin.write(line(msg))

    async def call(self, method, **params):
        i = self.next_id()
        fut = self.local[i] = asyncio.get_running_loop().create_future()
        try:
            self.write(dict(jsonrpc="2.0", id=i, method=method, params=params))
            reply = await asyncio.wait_for(fut, 30 if method in OPEN else 12)
        except asyncio.TimeoutError:
            raise Unverified(method + " がタイムアウトしました。") from None
        finally:
            self.local.pop(i, None)
        if "error" in reply or not isinstance(reply.get("result"), dict):
            raw = str(reply.get("error", {})).lower()
            kind = "接続失敗" if "connection failed" in raw else "要求が拒否されました"
            raise Unverified(method + " " + kind)
        return reply["result"]

    async def select(self, sid, session, side):
        epoch = session.sequence

        async def setter(key, value):
            if session.sequence != epoch:
                raise Unverified("設定変更をキャンセルしました。")
            params = dict(sessionId=sid, configId=key, value=value)
            if isinstance(value, bool):
                params["type"] = "boolean"
            reply = await self.call("session/set_config_option", **params)
            if reply.get("sessionId", sid) != sid:
                raise Unverified("応答のセッション ID が一致しません。")
            return reply.get("configOptions")
        return await configure(session, side, setter)

    def forward(self, msg, sid):
        if "id" in msg and "method" in msg:
            i = self.next_id()
            legacy_mode = (msg.get("params") or {}).get("modeId") if msg["method"] == "session/set_mode" else None
            self.forwarded[i] = (msg["id"], msg["method"], sid, legacy_mode)
            msg = dict(msg, id=i)
        self.write(msg)

    def spawn(self, coro):
        task = asyncio.create_task(coro)
        self.jobs.add(task)
        task.add_done_callback(self.jobs.discard)
        return task

    async def decision(self):
        try:
            report = await self.get_usage()
        except (OSError, ValueError):
            report = {"status": "UNAVAILABLE"}
        if remaining(report) is None:
            info("Quota unavailable. Using SWE-2.1.")
        return choose(report)

    async def opened(self, msg, sid, s):
        # The pump must remain free to process the configuration replies.
        try:
            side = await self.decision()
            if self.sessions.get(sid) is not s:
                raise Unverified("セッションが変更されました。")
            await self.select(sid, s, side)
            if self.sessions.get(sid) is not s:
                raise Unverified("セッションが変更されました。")
            verify(s.options, side)
            data = picker.project(msg["result"], s.options)
            s.displayed = data["configOptions"]
            s.opening = False
            self.send(dict(msg, result=data))
        except Exception as exc:
            if self.sessions.get(sid) is s:
                del self.sessions[sid]
            why = str(exc) if isinstance(exc, Unverified) else "初期設定を確認できません。"
            self.send(error(msg["id"], "Devin Local Quota Optimizer: " + why))

    def notify_options(self, sid, s):
        visible = picker.visible(s.options)
        if s.opening or visible == s.displayed:
            return
        s.displayed = visible
        update = dict(sessionUpdate="config_option_update", configOptions=visible)
        self.send(dict(jsonrpc="2.0", method="session/update", params=dict(sessionId=sid, update=update)))

    async def prepare(self, msg, sid, s):
        """Only the user's next prompt waits. Replies and other sessions keep flowing."""
        i = msg["id"]
        epoch = s.sequence
        try:
            async with s.lock:
                side = await self.decision()
                if s.sequence != epoch or self.sessions.get(sid) is not s:
                    return
                asyncio.current_task().setting = True
                await self.select(sid, s, side)
                if s.sequence != epoch or self.sessions.get(sid) is not s:
                    return
                verify(s.options, side)
                self.notify_options(sid, s)
                s.active = True
                self.forward(msg, sid)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            s.active = False
            if s.sequence == epoch:
                why = str(exc) if isinstance(exc, Unverified) else "設定を確認できません。"
                self.send(error(i, "Devin Local Quota Optimizer: " + why + " プロンプトは未送信です。"))
        finally:
            if s.sequence == epoch:
                s.preparing = None
            # A cancelled switch can still finish in the CLI. Reconcile the UI
            # after its last reply, never exposing intermediate effort settings.
            if self.sessions.get(sid) is s and s.displayed is not None and not s.preparing:
                self.notify_options(sid, s)

    def cancel_pending(self, s):
        if s.preparing is None:
            return False
        job, i = s.preparing
        s.preparing = None
        s.sequence += 1
        # Cancelling while waiting for a configuration response could leave
        # stale options. Let that response settle before the next prompt.
        if not getattr(job, "setting", False):
            job.cancel()
        self.send(result(i, stopReason="cancelled"))
        return True

    def client(self, msg):
        # A response to a request from Devin (e.g. permission) travels unchanged.
        method = msg.get("method")
        if not method:
            self.write(msg)
            return
        params = msg.get("params") or {}
        sid = params.get("sessionId")
        s = self.sessions.get(sid)
        if method in OPEN:
            msg = dict(msg, params=picker.setup(params))
        if method == "session/set_model" or (
                method == "session/set_config_option" and
                picker.owned(params.get("configId"), s.options if s else [])):
            # Desktop may echo a selection cached before the latest quota check.
            # Acknowledge the actual selection without forwarding an alias.
            if "id" in msg:
                if not s or s.opening:
                    self.send(error(msg["id"], "Quota Optimizer の設定を確認中です。"))
                elif method == "session/set_model":
                    self.send(error(msg["id"], "Quota Optimizer がモデルを管理しています。", -32602))
                else:
                    self.send(result(msg["id"], configOptions=s.displayed or picker.visible(s.options)))
            return
        if method == PROMPT:
            if "id" not in msg:
                return
            if not s:
                self.send(error(msg["id"], "先に Devin Local Quota Optimizer でセッションを開いてください。"))
                return
            if s.opening or s.preparing or s.active or s.editing:
                self.send(error(msg["id"], "このセッションは処理中のため送信できません。"))
                return
            job = self.spawn(self.prepare(msg, sid, s))
            s.preparing = (job, msg["id"])
            return
        if s and (method == "session/cancel" or method in CLOSE):
            if self.cancel_pending(s) and method == "session/cancel":
                if "id" in msg:
                    self.send(result(msg["id"]))
                return
        if s and method in EDIT and "id" in msg:
            if s.preparing or s.opening:
                self.send(error(msg["id"], "モデルとモードを設定中です。変更は適用されていません。"))
                return
            s.editing += 1
        self.forward(msg, sid)

    def backend(self, msg):
        if "method" in msg:
            if self.check:
                if "id" in msg:
                    self.write(error(msg["id"], "Not available in check mode", -32601))
                return
            if msg["method"] == "session/update":
                p = msg.get("params") or {}
                update = p.get("update") or {}
                sid = p.get("sessionId")
                s = self.sessions.get(sid)
                kind = update.get("sessionUpdate")
                if kind in ("current_mode_update", "config_option_update"):
                    # The CLI emits defaults before replying to new/load/resume.
                    # Desktop can replay these *after* the verified opening reply.
                    # A reopened ID can still point to its previous session here.
                    if s is None or any(method in OPEN and key == sid
                                        for _, method, key, _ in self.forwarded.values()):
                        return
                    if kind == "current_mode_update":
                        s.options = with_mode(s.options, update.get("currentModeId"))
                    else:
                        s.options = update.get("configOptions") or []
                    if s.opening:
                        return
                    if not s.preparing:
                        self.notify_options(sid, s)
                    if kind == "config_option_update":
                        return  # Only forward the projected menu.
            self.send(msg)
            return
        i = msg.get("id")
        if i in self.local:
            fut = self.local[i]
            if not fut.done():
                fut.set_result(msg)
            return
        mapping = self.forwarded.pop(i, None)
        if not mapping:
            return  # Late internal reply or an unsolicited response.
        old, method, sid, legacy_mode = mapping
        result_obj = msg.get("result")
        data = result_obj if isinstance(result_obj, dict) else {}
        s = self.sessions.get(sid)
        if method in OPEN and "error" not in msg:
            key = data.get("sessionId") or sid
            if not isinstance(key, str) or not key or (sid and key != sid):
                self.send(error(old, "Quota Optimizer: セッション ID を確認できません。"))
                return
            previous = self.sessions.get(key)
            if previous and (previous.opening or previous.preparing or previous.active or previous.editing):
                self.send(error(old, "Quota Optimizer: この会話は処理中です。"))
                return
            opts = data.get("configOptions") or []
            legacy = data.get("modes")
            if isinstance(legacy, dict) and legacy.get("currentModeId") and mode(opts) and (
                    legacy["currentModeId"] != mode(opts)):
                self.send(error(old, "Quota Optimizer: セッションのモードが一致しません。"))
                return
            new = self.sessions[key] = Session(opts, opening=True)
            self.spawn(self.opened(dict(msg, id=old), key, new))
            return
        elif method == "session/options" and isinstance(result_obj, dict):
            # Preflight has no session ID, so no configuration is verified yet.
            msg = dict(msg, result=picker.project(data, data.get("configOptions") or [], pending=True))
        elif s and method in EDIT:
            s.editing = max(0, s.editing - 1)
            if "configOptions" in data:
                s.options = data["configOptions"] or []
            elif method == "session/set_mode" and "error" not in msg:
                # Legacy clients can receive an empty acknowledgement and no update.
                s.options = with_mode(s.options, legacy_mode)
                self.notify_options(sid, s)
            elif "error" not in msg:
                s.options = []
            if isinstance(result_obj, dict) and ("configOptions" in data or "models" in data):
                data = picker.project(data, s.options)
                s.displayed = data["configOptions"]
                msg = dict(msg, result=data)
        elif s and method == PROMPT:
            s.active = False
        elif s and method in CLOSE and "error" not in msg:
            self.sessions.pop(sid, None)
        self.send(dict(msg, id=old))

    async def pump(self):
        try:
            while True:
                raw = await self.proc.stdout.readline()
                if not raw:
                    return
                if raw.strip():
                    self.backend(json.loads(raw))
                    await self.proc.stdin.drain()
        finally:
            for fut in list(self.local.values()):
                if not fut.done():
                    fut.set_exception(Unverified("Devin ACP との接続が終了しました。"))

    async def read_client(self):
        stream = asyncio.StreamReader(limit=LIMIT)
        link, _ = await asyncio.get_running_loop().connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(stream), sys.stdin.buffer)
        try:
            while True:
                raw = await stream.readline()
                if not raw:
                    return
                if raw.strip():
                    self.client(json.loads(raw))
                    await self.proc.stdin.drain()
        finally:
            link.close()

    async def selfcheck(self, cwd):
        # Uses real ACP settings only. No session/prompt, tool approvals or tool calls.
        report = await self.get_usage()
        pair = remaining(report)
        if pair is not None:
            print(f"quota OK  daily={pair[0]:g}%  weekly={pair[1]:g}% remaining", flush=True)
        else:
            print("quota unavailable", report.get("status"), flush=True)
        hello = await self.call("initialize", protocolVersion=1, clientCapabilities={},
                                clientInfo=dict(name="devin-local-quota-optimizer-check", version="1.0"))
        print("initialize OK", flush=True)
        data = await self.call("session/new", cwd=cwd, mcpServers=[])
        sid = data.get("sessionId")
        if not sid:
            raise Unverified("session/new did not return a session ID")
        s = Session(data.get("configOptions") or [])
        try:
            current = choose(report)
            for name, side in (("current", current), ("switch", SWE if current == SONNET else SONNET),
                               ("restore", current)):
                await self.select(sid, s, side)
                verify(s.options, side)
                menu = picker.visible(s.options)[-1]
                if len(menu["options"]) != 1 or menu["currentValue"] != picker.LABELS[side][0]:
                    raise Unverified("モデル表示を確認できません。")
                current_mode = mode(s.options) or "not advertised"
                print(f"{name} OK  {menu['options'][0]['name']}  (one choice)  mode={current_mode}", flush=True)
        finally:
            caps = hello.get("agentCapabilities", {}).get("sessionCapabilities", {})
            if caps.get("close") is not None:
                await self.call("session/close", sessionId=sid)
        if pair is None:
            raise Unverified("残量の取得に失敗しました。")
        print("PASS  quota + ACP round trip, one temporary session, zero prompts")
        return 0


async def launch(devin, usage_command, check_dir=None):
    proc = await asyncio.create_subprocess_exec(devin, "acp", stdin=asyncio.subprocess.PIPE,
             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
             cwd=check_dir, limit=LIMIT)
    b = Bridge(proc, lambda: quota_report(usage_command), check=check_dir is not None)
    pump = asyncio.create_task(b.pump())
    action = asyncio.create_task(b.selfcheck(check_dir) if check_dir else b.read_client())
    try:
        done, _ = await asyncio.wait([pump, action], return_when=asyncio.FIRST_COMPLETED)
        if action in done:
            return action.result() or 0
        pump.result()
        raise Unverified("Devin ACP が終了しました。")
    finally:
        tasks = [pump, action, *b.jobs]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        proc.stdin.close()
        await stop(proc)
