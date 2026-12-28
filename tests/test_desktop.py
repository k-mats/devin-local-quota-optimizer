"""Simulated Desktop launches the installed artifact with the actual registry entry."""
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"app"))
import desktop

A="fusion-gpt-6-3-astra-high-sidekick-claude-sonnet-5-6-medium"
B="fusion-gpt-6-3-astra-high-sidekick-swe-2-1-medium"


class Desktop(unittest.TestCase):
    def test_stdin_stdout(self):
        self.exercise(embedded=False)

    def test_desktop_effort_in_model_id(self):
        self.exercise(embedded=True)

    def exercise(self, embedded):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            a, b = A, B
            if embedded:
                (root / "embedded-effort").touch()
                a, b = (m.replace("-high-", "-xhigh-") for m in (A, B))
            cli=root/"devin"
            shutil.copyfile(ROOT/"tests/fake_devin.py",cli)
            cli.chmod(0o700)
            subprocess.run([sys.executable,str(ROOT/"build.py"),folder],check=True,stdout=subprocess.DEVNULL)
            app=root/"devin-local-quota-optimizer.pyz"
            registry,pkg=desktop.paths(root,False)
            env=dict(os.environ,HOME=folder,FIXTURE=folder)
            subprocess.run([sys.executable,"-I",str(app),"install","--devin",str(cli)],
                           env=env,stdout=subprocess.DEVNULL,timeout=10,check=True)
            cfg=json.loads(registry.read_bytes())["agents"][0]["distribution"]["binary"]["darwin-aarch64"]
            cmd=[cfg["cmd"],*cfg["args"]]
            with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE,env=env,bufsize=0,cwd=folder) as p:
                def send(**obj):
                    p.stdin.write((json.dumps(dict(jsonrpc="2.0",**obj))+"\n").encode())
                def read():
                    self.assertTrue(select.select([p.stdout],[],[],25)[0],"timeout")
                    raw=p.stdout.readline()
                    self.assertTrue(raw,"proxy exited")
                    return json.loads(raw)

                try:
                    send(id=531,method="initialize",params={"protocolVersion":1})
                    self.assertEqual(read()["id"],531)
                    (root/"quota").write_text("0 0")
                    send(id="session",method="session/new",params={"cwd":folder,"mcpServers":[]})
                    new=read()
                    self.assertEqual(new["id"],"session")
                    sid=new["result"]["sessionId"]
                    sonnet = ("auto-sonnet-56","Astra XHigh + Sonnet 5.6")
                    swe = ("auto-swe-21","Astra XHigh + SWE-2.1")
                    self.assertEqual(new["result"]["modes"]["currentModeId"], "smart")
                    def only(opts, choice):
                        value, name = choice
                        self.assertEqual(opts[0]["id"], "mode")
                        self.assertEqual(opts[0]["currentValue"], "smart" if choice == sonnet else "accept-edits")
                        opts = opts[1:]
                        self.assertEqual(len(opts), 1)
                        self.assertEqual(opts[0]["id"], "model")
                        self.assertEqual(opts[0]["currentValue"], value)
                        self.assertEqual(opts[0]["options"], [dict(value=value, name=name)])
                    only(new["result"]["configOptions"], sonnet)
                    send(id=33,method="session/set_config_option",
                         params=dict(sessionId=sid,configId="model",value="auto-swe-21"))
                    only(read()["result"]["configOptions"], sonnet)
                    params={"sessionId":sid,"prompt":[{"type":"text","text":"PRIVATE_PROMPT"}]}
                    # Cancel a prompt before the guard allows it to leave.
                    send(id=404,method="session/prompt",params=params)
                    send(method="session/cancel",params={"sessionId":sid})
                    self.assertEqual(read()["result"]["stopReason"],"cancelled")
                    last = a
                    for daily,weekly,uid in ((0,0,a),(95,0,b),(0,0,a)):
                        (root/"quota").write_text(f"{daily} {weekly}")
                        send(id=1,method="session/prompt",params=params,_meta={"fixture":True})
                        if uid != last:
                            self.assertEqual(read()["params"]["update"], dict(
                                sessionUpdate="current_mode_update",
                                currentModeId="smart" if uid == a else "accept-edits"))
                            note=read()
                            self.assertEqual(note["method"],"session/update")
                            update=note["params"]["update"]
                            self.assertEqual(update["sessionUpdate"],"config_option_update")
                            only(update["configOptions"], sonnet if uid==a else swe)
                        last = uid
                        chunk=read()
                        self.assertEqual(chunk["params"]["update"]["content"]["text"],uid)
                        approval=read()
                        self.assertEqual(approval["method"],"session/request_permission")
                        self.assertEqual(approval["id"],1) # Same number, opposite direction.
                        send(id=1,result={"outcome":{"outcome":"cancelled"}})
                        done=read()
                        self.assertEqual(done["id"],1)
                        self.assertEqual(done["result"]["stopReason"],"end_turn")
                    send(id=55,method="session/close",params={"sessionId":sid})
                    self.assertEqual(read()["id"],55)
                    p.stdin.close()
                    self.assertEqual(p.wait(8),0)
                    self.assertNotIn(b"PRIVATE",p.stderr.read())
                finally:
                    if p.poll() is None:
                        p.kill()
            log=(root/"calls").read_text().splitlines()
            self.assertEqual(log.count("session/prompt"),3)
            self.assertEqual(log.count("session/new"),1)
            self.assertEqual(log.count("thought_level=xhigh"),0 if embedded else 3)
            self.assertEqual(log.count("usage"),4)
            self.assertEqual([x for x in log if x.startswith("mode=")],
                             ["mode=smart","mode=accept-edits","mode=smart"])
            self.assertEqual([x for x in log if x.startswith("prompt-mode=")],
                             ["prompt-mode=smart","prompt-mode=accept-edits","prompt-mode=smart"])
            self.assertEqual([x for x in log if x.startswith("model=")],["model="+a,"model="+b,"model="+a])
            self.assertFalse(any("PRIVATE" in x for x in log))
            subprocess.run([sys.executable,"-I",str(app),"uninstall"],env=env,check=True,
                           timeout=10,stdout=subprocess.DEVNULL)
            self.assertEqual(json.loads(registry.read_bytes())["agents"],[])
            self.assertFalse(pkg.exists())


if __name__ == "__main__":
    unittest.main()
