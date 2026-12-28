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
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            cli=root/"devin"
            shutil.copyfile(ROOT/"tests/fake_devin.py",cli)
            cli.chmod(0o700)
            subprocess.run([sys.executable,str(ROOT/"build.py"),folder],check=True,stdout=subprocess.DEVNULL)
            app=root/"devin-auto-fusion.pyz"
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
                    send(id="session",method="session/new",params={"cwd":folder,"mcpServers":[]})
                    new=read()
                    self.assertEqual(new["id"],"session")
                    sid=new["result"]["sessionId"]
                    params={"sessionId":sid,"prompt":[{"type":"text","text":"PRIVATE_PROMPT"}]}
                    # Cancel a prompt before the guard allows it to leave.
                    send(id=404,method="session/prompt",params=params)
                    send(method="session/cancel",params={"sessionId":sid})
                    self.assertEqual(read()["result"]["stopReason"],"cancelled")
                    for daily,weekly,uid in ((0,0,A),(95,0,B),(0,0,A)):
                        (root/"quota").write_text(f"{daily} {weekly}")
                        send(id=1,method="session/prompt",params=params,_meta={"fixture":True})
                        note=read()
                        self.assertEqual(note["method"],"session/update")
                        update=note["params"]["update"]
                        self.assertEqual(update["sessionUpdate"],"config_option_update")
                        current={x["id"]:x["currentValue"] for x in update["configOptions"]}
                        self.assertEqual(current,dict(model=uid,thought_level="xhigh"))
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
            self.assertEqual(log.count("thought_level=xhigh"),3)
            self.assertEqual(log.count("usage"),3)
            self.assertFalse(any("PRIVATE" in x for x in log))
            subprocess.run([sys.executable,"-I",str(app),"uninstall"],env=env,check=True,
                           timeout=10,stdout=subprocess.DEVNULL)
            self.assertEqual(json.loads(registry.read_bytes())["agents"],[])
            self.assertFalse(pkg.exists())


if __name__ == "__main__":
    unittest.main()
