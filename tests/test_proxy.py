import asyncio
import base64
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import bridge
import desktop
import policy
import quota

A = "fusion-gpt-6-3-astra-high-sidekick-claude-sonnet-5-6-medium"
B = "fusion-gpt-6-3-astra-high-sidekick-swe-2-1-medium"


def report(d, w):
    return quota.parse(f"Daily {d}% used resets in 14h 44m\nWeekly {w}% used resets in 5d 14h")


def options(model, level, speed=False):
    return [dict(id="model", currentValue=model, options=[{"group":"Fusion","options":[{"value":A},{"value":B}]}]),
            dict(id="thought_level", currentValue=level, options=[{"value":"high"},{"value":"xhigh"}]),
            dict(id="speed", type="boolean", currentValue=speed)]


class Rules(unittest.TestCase):
    def test_boundary(self):
        for d, w, side in [(0,0,policy.SONNET),(94.9,94,policy.SONNET),(95,0,policy.SWE),
                           (0,95,policy.SWE),(100,0,policy.SWE),(0,100,policy.SWE),
                           (100,100,policy.SWE),(3,2,policy.SONNET)]:
            self.assertEqual(policy.choose(report(d,w)),side)

    def test_parser(self):
        data = quota.plain(b"\x1b[32mDaily 20% left\x1b[0m\r\nWeekly 7.2% used\r\n")
        self.assertEqual(policy.remaining(quota.parse(data)), (20,92.8))
        self.assertEqual(policy.remaining(report(0,0)), (100,100))

    def test_bad_data(self):
        for s in ["Daily 5% remaining", "Daily 35%\nWeekly 94% used",
                  "Daily 120% used\nWeekly 0% used","Daily 0% used\nDaily 4% used\nWeekly 77% used",
                  "Daily 88% remaining user@example.com\nWeekly 99% remaining"]:
            r = quota.parse(s)
            self.assertIsNone(policy.remaining(r))
            self.assertEqual(policy.choose(r),policy.SWE)
            self.assertNotIn("@", str(r))
        for bad in [None, {}, {"status":"PASS"}, {"status":"TIMEOUT"}]:
            self.assertEqual(policy.choose(bad), policy.SWE)


class Config(unittest.IsolatedAsyncioTestCase):
    async def test_model_speed_effort_order(self):
        s = bridge.Session(options(B, "xhigh", True))
        calls = []
        async def put(k,v):
            calls.append((k,v))
            if k=="model":return options(v,"high",True)
            if k=="speed":return options(A,"high",False)
            return options(A,v)
        self.assertTrue(await policy.configure(s,policy.SONNET,put))
        self.assertEqual(calls,[("model",A),("speed",False),("thought_level","xhigh")])
        self.assertFalse(await policy.configure(s,policy.SONNET,put))
        self.assertEqual(len(calls),3)

    async def test_reject_unverified(self):
        for bad in [options(A,"high"),options(B,"xhigh"),None,[],options(A,"xhigh",True)]:
            s = bridge.Session(options(B,"xhigh"))
            async def put(k,v):
                return bad
            with self.assertRaises(policy.Unverified):
                await policy.configure(s,policy.SONNET,put)

    async def test_missing_pair(self):
        s=bridge.Session(options(B,"xhigh"))
        s.options[0]["options"]=[]
        with self.assertRaises(policy.Unverified):
            await policy.configure(s,policy.SONNET,None)


class Relay(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sent, self.received = [], []
        writer = SimpleNamespace(write=lambda data:self.sent.append(json.loads(data)))
        async def reader():
            return report(0,0)
        self.b = bridge.Bridge(SimpleNamespace(stdin=writer),reader,self.received.append)
        self.b.sessions["s"]=bridge.Session(options(A,"xhigh"))

    def prompt(self,ident=1,sid="s"):
        self.b.client(dict(id=ident,method="session/prompt",params={"sessionId":sid}))

    async def test_cancel_during_measurement(self):
        async def wait():
            await asyncio.sleep(20)
        self.b.get_usage=wait
        self.prompt()
        await asyncio.sleep(0)
        self.b.client({"method":"session/cancel","params":{"sessionId":"s"}})
        await asyncio.gather(*self.b.jobs,return_exceptions=True)
        self.assertEqual(self.sent,[])
        self.assertEqual(self.received,[bridge.result(1,stopReason="cancelled")])

    async def test_unavailable_uses_swe(self):
        async def fail():
            raise OSError()
        self.b.get_usage=fail
        self.b.sessions["s"].options=options(B,"xhigh")
        self.prompt()
        await asyncio.gather(*self.b.jobs)
        self.assertEqual([m["method"] for m in self.sent],["session/prompt"])

    async def test_cancel_during_config(self):
        self.b.sessions["s"].options=options(B,"xhigh")
        self.prompt()
        await asyncio.sleep(0)
        self.b.client({"method":"session/cancel","params":{"sessionId":"s"}})
        self.b.backend(bridge.result(self.sent[0]["id"],configOptions=options(A,"xhigh")))
        await asyncio.gather(*self.b.jobs)
        self.assertEqual([m["method"] for m in self.sent],["session/set_config_option"])
        self.assertEqual(self.received,[bridge.result(1,stopReason="cancelled")])

    async def test_safety_and_concurrency(self):
        self.b.sessions["second"]=bridge.Session(options(A,"xhigh"))
        self.prompt("abc")
        self.prompt(2)
        self.prompt(3,"second")
        await asyncio.gather(*list(self.b.jobs))
        self.assertIn("error",self.received[0])
        self.assertEqual([m["params"]["sessionId"] for m in self.sent],["s","second"])
        self.b.client({"method":"session/cancel","params":{"sessionId":"s"}})
        self.assertEqual(self.sent[-1]["method"],"session/cancel")
        self.b.backend(bridge.result(self.sent[0]["id"],stopReason="cancelled"))
        self.assertEqual(self.received[-1]["id"],"abc")
        self.assertFalse(self.b.sessions["s"].active)
        self.assertTrue(self.b.sessions["second"].active)

    async def test_backend_rejects_no_forward(self):
        self.b.sessions["s"].options=options(B,"xhigh")
        self.prompt()
        await asyncio.sleep(0)
        self.b.backend(bridge.error(self.sent[0]["id"],"PRIVATE_ERROR"))
        await asyncio.gather(*self.b.jobs)
        self.assertIn("error",self.received[0])
        self.assertNotIn("PRIVATE_ERROR",str(self.received))
        self.assertEqual(len(self.sent),1)


class Packaging(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home=Path(folder.name)
        subprocess.run([sys.executable,str(ROOT/"build.py"),str(self.home)],check=True,stdout=subprocess.DEVNULL)
        self.source=self.home/"devin-local-quota-optimizer.pyz"
        self.dev=self.home/"mock devin"
        shutil.copyfile(ROOT/"tests/fake_devin.py",self.dev)
        self.dev.chmod(0o700)
        self.reg,self.dest=desktop.paths(self.home, False)

    def install(self,remove=False):
        with contextlib.redirect_stdout(io.StringIO()):
            desktop.apply(self.home,self.source,str(self.dev),remove=remove)

    def test_distribution_license(self):
        notice = (ROOT / "LICENSE").read_bytes()
        self.assertTrue(notice.startswith(b"MIT License\n"))
        self.assertIn(b"Devin Local Auto Sidekick contributors", notice)
        self.assertIn(b"Devin Local Quota Optimizer contributors", notice)
        self.assertEqual(desktop.entry(self.dest, str(self.dev))["license"], "MIT")
        with ZipFile(self.source) as app:
            self.assertEqual(app.read("LICENSE"), notice)
        with ZipFile(self.home / "devin-local-quota-optimizer-source.zip") as sources:
            self.assertEqual(sources.read("devin-local-quota-optimizer/LICENSE"), notice)

    def test_packaged_icon_is_self_contained(self):
        svg = (ROOT / "app/icon.svg").read_bytes()
        with ZipFile(self.home / "devin-local-quota-optimizer-source.zip") as sources:
            self.assertEqual(sources.read("devin-local-quota-optimizer/app/icon.svg"), svg)
        raw = subprocess.check_output(
            [sys.executable, "-I", str(self.source), "preview", "--devin", str(self.dev)],
            cwd=self.home, env=dict(os.environ, HOME=str(self.home)), timeout=10)
        agent = json.loads(raw)["agent"]
        self.assertEqual(agent["version"], "1.3.1")
        self.assertEqual(agent, desktop.entry(self.dest, str(self.dev)))
        prefix, encoded = agent["icon"].split(",", 1)
        self.assertEqual(prefix, "data:image/svg+xml;base64")
        self.assertEqual(base64.b64decode(encoded, validate=True), svg)
        self.assertFalse(self.reg.exists())

    def test_register_and_remove(self):
        self.reg.parent.mkdir(parents=True)
        original={"version":"1.0.0","agents":[{"id":"keep"}],"extensions":[{"id":"keep-me"}]}
        self.reg.write_text(json.dumps(original))
        self.install()
        self.install()
        self.assertEqual(len(json.loads(self.reg.read_text())["agents"]),2)
        self.assertEqual(self.dest.read_bytes(),self.source.read_bytes())
        self.assertEqual(len(list(self.reg.parent.glob("*.bak"))),1)
        self.install(True)
        self.assertEqual(original,json.loads(self.reg.read_text()))
        self.assertFalse(self.dest.exists())

    def test_renamed_agent_and_channels(self):
        for next_channel in (False, True):
            registry, package = desktop.paths(self.home, next_channel)
            suffix = " Next" if next_channel else ""
            self.assertEqual(package.parent.name, "Devin Local Quota Optimizer" + suffix)
            self.assertEqual(package.name, self.source.name)
            self.assertEqual(registry.parent.parent.name, ".windsurf-next" if next_channel else ".windsurf")
            agent = desktop.entry(package, str(self.dev))
            self.assertEqual(agent["id"], "local-devin-quota-optimizer")
            self.assertEqual(agent["name"], "Devin Local Quota Optimizer")
            for command in agent["distribution"]["binary"].values():
                self.assertIn(str(package), command["args"])

    def test_install_preserves_legacy_agent_until_explicit_removal(self):
        self.reg.parent.mkdir(parents=True)
        legacy = {"id": "local-devin-auto-fusion", "name": "Devin Auto Fusion"}
        self.reg.write_text(json.dumps({"agents":[legacy]}))
        self.install()
        agents = json.loads(self.reg.read_text())["agents"]
        self.assertEqual(agents[0], legacy)
        self.assertEqual(agents[1]["id"], desktop.ID)
        self.install(True)
        self.assertEqual(json.loads(self.reg.read_text())["agents"], [legacy])

    def test_upgrade_keeps_auto_sidekick_until_verified(self):
        self.reg.parent.mkdir(parents=True)
        prior = {"id": "local-devin-auto-sidekick", "name": "Devin Local Auto Sidekick"}
        self.reg.write_text(json.dumps({"agents": [prior]}))
        self.install()
        self.assertEqual(json.loads(self.reg.read_text())["agents"],
                         [prior, desktop.entry(self.dest, str(self.dev))])
        self.install(remove=True)
        self.assertEqual(json.loads(self.reg.read_text())["agents"], [prior])

    def test_no_clobber(self):
        self.reg.parent.mkdir(parents=True)
        for text in ['{"agents":[{"id":"local-devin-quota-optimizer"}]}','not json','{"agents":[],"agents":[]}']:
            self.reg.write_text(text)
            with self.assertRaises(ValueError):self.install()
            self.assertEqual(text,self.reg.read_text())

    def test_check_no_prompt(self):
        (self.home/"quota").write_text("0 0")
        r=subprocess.run([sys.executable,"-I",str(self.source),"check","--devin",str(self.dev)],
                         env=dict(os.environ,FIXTURE=str(self.home)),capture_output=True,text=True,timeout=40)
        self.assertEqual(r.returncode,0,r.stderr)
        calls=(self.home/"calls").read_text().splitlines()
        self.assertEqual(calls.count("session/new"),1)
        self.assertNotIn("session/prompt",calls)
        self.assertEqual([v for v in calls if v.startswith("mode=")],
                         ["mode=smart","mode=accept-edits","mode=smart"])
        self.assertIn("mode=smart", r.stdout)
        self.assertIn("mode=accept-edits", r.stdout)
        self.assertEqual([v for v in calls if v.startswith("model=")],["model="+A,"model="+B,"model="+A])


if __name__ == "__main__":
    unittest.main()
