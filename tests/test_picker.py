"""Exercise both ends of the ACP bridge with in-memory messages only."""
import asyncio
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import bridge
import picker
import policy
from test_proxy import A, B, options, report

CODE = dict(id="mode", type="select", category="mode", currentValue="code",
            options=[dict(value="code", name="Code")])
OTHER = [CODE, dict(id="free_only", type="boolean", currentValue=True),
         dict(id="variant", category="model_config", currentValue="high")]
CHOICE = {A: ("auto-sonnet-56", "Astra XHigh + Sonnet 5.6"),
          B: ("auto-swe-21", "Astra XHigh + SWE-2.1")}


class BridgeTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.calls = []
        self.output = []
        self.readings = []
        async def usage():
            return self.readings.pop(0)
        writer = SimpleNamespace(write=lambda buf: self.calls.append(json.loads(buf)))
        self.proxy = bridge.Bridge(SimpleNamespace(stdin=writer), usage, self.output.append)

    def request(self, method, **params):
        self.proxy.client(dict(id="client", method="session/" + method, params=params))

    def reply(self, **data):
        self.proxy.backend(bridge.result(self.calls[-1]["id"], **data))

    def changed(self, opts):
        update = dict(sessionUpdate="config_option_update", configOptions=opts)
        self.proxy.backend(dict(method="session/update", params=dict(sessionId="s", update=update)))

    def assert_choice(self, data, model):
        self.assertNotIn("models", data)
        value, label = CHOICE[model]
        self.assertEqual(data["configOptions"], [CODE, dict(
            id="model", type="select", category="model", name="Model", currentValue=value,
            options=[dict(value=value, name=label)])])

    async def wait_call(self, count):
        for _ in range(25):
            if len(self.calls) >= count:
                return self.calls[-1]["params"]
            await asyncio.sleep(0)
        self.fail("expected internal call " + str(count))


class Picker(BridgeTestCase):
    async def test_preflight_and_cached_startup_options(self):
        self.request("options", cwd="/tmp")
        self.reply(configOptions=options(A, "xhigh") + OTHER, models={"currentModelId": A})
        data = self.output.pop()["result"]
        self.assertNotIn("models", data)
        self.assertEqual(data["configOptions"][-1]["currentValue"], "auto-pending")
        self.assertNotIn(A, str(data))
        mode = dict(configId="mode", value="code")
        self.request("new", modelId=A, configOptions=[
            dict(configId="model", value="auto-sonnet-56"), dict(configId="speed", value=True), mode])
        self.assertEqual(self.calls[-1]["params"], dict(configOptions=[mode]))

    async def test_open_waits_for_verified_response(self):
        self.readings.append(report(0, 0))
        self.request("new")
        self.reply(sessionId="s", configOptions=options("other", "high") + OTHER,
                   models=dict(currentModelId="other"), modes={"currentModeId":"code"})
        self.assertEqual((await self.wait_call(2))["value"], A)
        self.changed(options(A, "high") + OTHER)
        self.reply(configOptions=options(A, "high") + OTHER)
        self.assertEqual((await self.wait_call(3))["value"], "xhigh")
        self.assertFalse(self.output)
        self.reply(configOptions=options(A, "xhigh") + OTHER)
        await asyncio.gather(*self.proxy.jobs)
        self.assertEqual(len(self.output), 1)
        data = self.output[0]["result"]
        self.assert_choice(data, A)
        self.assertEqual(data["modes"]["currentModeId"], "code")
        self.assertEqual(self.output[0]["id"], "client")
        self.assertEqual(len(self.proxy.sessions["s"].options[0]["options"][0]["options"]), 2)

    async def test_load_resume_and_quota_fallback(self):
        for method, reading in (("resume", report(0, 95)), ("load", {"status": "UNAVAILABLE"})):
            self.readings.append(reading)
            self.request(method, sessionId="s")
            self.reply(configOptions=options(B, "xhigh") + OTHER)
            await asyncio.gather(*self.proxy.jobs)
            self.assert_choice(self.output.pop()["result"], B)
        self.assertEqual([m["method"] for m in self.calls], ["session/resume", "session/load"])
        self.assertFalse(self.readings)

    async def test_desktop_reopens_same_side_at_high(self):
        direct = A.replace("-high-", "-xhigh-")
        def desktop(uid):
            return [dict(id="model", currentValue=uid, options=[
                dict(value=A), dict(value=direct)])] + OTHER
        self.readings.append(report(0, 0))
        self.request("resume", sessionId="s")
        self.reply(configOptions=desktop(A))
        self.assertEqual(await self.wait_call(2), dict(sessionId="s", configId="model", value=direct))
        self.reply(configOptions=desktop(direct))
        await asyncio.gather(*self.proxy.jobs)
        self.assert_choice(self.output.pop()["result"], A)
        self.assertEqual(len(self.calls), 2)

    def test_effort_requires_confirmation(self):
        direct = A.replace("-high-", "-xhigh-")
        control = dict(id="model", options=[dict(value=A), dict(value=direct)])
        for uid in (A, A.replace("-high-", "-max-"), direct.replace("-medium", "-high")):
            self.assertIsNone(picker.confirmed([dict(control, currentValue=uid)]))
        self.assertIsNone(picker.confirmed([dict(control, currentValue=direct, options=[])]))
        self.assertIsNone(picker.confirmed(options(direct, "high")))
        self.assertEqual(picker.confirmed([dict(control, currentValue=direct)]), policy.SONNET)

    async def test_desktop_rejects_downgrade_after_selecting_xhigh(self):
        direct = B.replace("-high-", "-xhigh-")
        control = dict(id="model", options=[dict(value=B), dict(value=direct)])
        self.readings.append(report(95, 0))
        self.request("new")
        self.reply(sessionId="s", configOptions=[dict(control, currentValue="swe-2-high")])
        self.assertEqual((await self.wait_call(2))["value"], direct)
        self.reply(configOptions=[dict(control, currentValue=B)])
        await asyncio.gather(*self.proxy.jobs)
        self.assertIn("error", self.output[0])
        self.assertNotIn("s", self.proxy.sessions)

    async def test_open_failure_does_not_offer_an_unverified_pair(self):
        self.readings.append(report(0, 0))
        self.request("new")
        self.reply(sessionId="s", configOptions=[])
        await asyncio.gather(*self.proxy.jobs)
        self.assertIn("error", self.output[0])
        self.assertNotIn("s", self.proxy.sessions)
        self.request("prompt", sessionId="s")
        self.assertEqual(len(self.calls), 1)

    async def test_only_non_model_edits_reach_cli(self):
        self.proxy.sessions["s"] = bridge.Session(options(A, "xhigh") + OTHER)
        for k, v in (("model", "auto-swe-21"), ("model", B), ("thought_level", "low"),
                     ("speed", True), ("variant", "fast"), ("free_only", True)):
            self.request("set_config_option", sessionId="s", configId=k, value=v)
            self.assert_choice(self.output.pop()["result"], A)
        self.request("set_model", sessionId="s", modelId=B)
        self.assertIn("error", self.output.pop())
        self.assertEqual(self.calls, [])
        self.request("set_config_option", sessionId="s", configId="mode", value="code")
        self.reply(configOptions=options(A, "xhigh") + OTHER)
        self.assert_choice(self.output.pop()["result"], A)
        self.assertEqual(len(self.calls), 1)

    async def test_updates_do_not_restore_catalog(self):
        self.changed(options("stale", "high"))
        self.assertFalse(self.output)
        s = self.proxy.sessions["s"] = bridge.Session(options(A, "xhigh") + OTHER)
        self.changed(options("other", "high") + OTHER)
        self.assertEqual(self.output.pop()["params"]["update"]["configOptions"][-1]["currentValue"],
                         "auto-pending")
        self.changed(options(B, "xhigh") + OTHER)
        self.assert_choice(self.output.pop()["params"]["update"], B)
        self.assertEqual(s.options[0]["currentValue"], B)
        self.changed(options(B, "xhigh") + OTHER)
        self.assertEqual(self.output, [])

    async def test_cancelled_switch_keeps_menu_in_sync(self):
        opts = options(B, "xhigh") + OTHER
        self.proxy.sessions["s"] = bridge.Session(opts, displayed=picker.visible(opts))
        self.readings.append(report(0, 0))
        self.request("prompt", sessionId="s")
        await self.wait_call(1)
        self.proxy.client(dict(method="session/cancel", params=dict(sessionId="s")))
        self.reply(configOptions=options(A, "xhigh") + OTHER)
        await asyncio.gather(*self.proxy.jobs)
        self.assertEqual(self.output[0]["result"]["stopReason"], "cancelled")
        self.assert_choice(self.output[1]["params"]["update"], A)
        self.assertNotIn("session/prompt", [c["method"] for c in self.calls])
