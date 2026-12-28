"""Quota-driven mode selection and ACP synchronization, without a live account."""
import asyncio
import unittest

from test_picker import BridgeTestCase
from test_proxy import A, B, bridge, options, policy, report


def controls(current, choices=("accept-edits", "smart", "plan", "ask", "bypass")):
    return dict(id="mode", category="mode", type="select", currentValue=current,
                options=[dict(value=v) for v in choices])


def settings(uid, current):
    return options(uid, "xhigh") + [controls(current)]


class Modes(unittest.IsolatedAsyncioTestCase):
    async def test_mode_with_unchanged_model(self):
        for reading, uid, current, expected in [
                (report(94.9, 0), A, "accept-edits", "smart"),
                (report(0, 95), B, "smart", "accept-edits"),
                (report(99, 0), B, "smart", "accept-edits"),
                ({"status": "TIMEOUT"}, B, "smart", "accept-edits"),
                ({"status": "AMBIGUOUS"}, B, "smart", "accept-edits")]:
            with self.subTest(reading=reading):
                session = bridge.Session(settings(uid, current))
                calls = []
                async def put(k, v):
                    calls.append((k, v))
                    return settings(uid, v)
                side = policy.choose(reading)
                self.assertTrue(await policy.configure(session, side, put))
                self.assertFalse(await policy.configure(session, side, put))
                self.assertEqual(calls, [("mode", expected)])

    async def test_other_modes_still_rotate_sidekick(self):
        for current in ("ask", "plan", "bypass", "autonomous", "unknown"):
            with self.subTest(mode=current):
                session = bridge.Session(settings(A, current))
                calls = []
                async def put(k, v):
                    calls.append((k, v))
                    return settings(v, current)
                for side in (policy.SWE, policy.SONNET):
                    await policy.configure(session, side, put)
                    self.assertEqual(policy.mode(session.options), current)
                self.assertEqual(calls, [("model", B), ("model", A)])

    async def test_only_use_advertised_values(self):
        opts = options(A, "xhigh")
        for control in ([], [controls("accept-edits", ["accept-edits", "plan"])]):
            s = bridge.Session(opts + control)
            self.assertFalse(await policy.configure(s, policy.SONNET, None))
        self.assertEqual(policy.target_mode([controls("smart", ["code","smart"])], policy.SWE), "code")
        with self.assertRaises(policy.Unverified):
            policy.target_mode([controls("smart", ["smart","bypass"])], policy.SWE)

    async def test_mode_change_cannot_silently_reset_effort(self):
        s = bridge.Session(settings(A, "accept-edits"))
        async def put(k, v):
            return options(A, "high") + [controls(v)]
        with self.assertRaises(policy.Unverified):
            await policy.configure(s, policy.SONNET, put)


class ModeRelay(BridgeTestCase):
    def mode_update(self, value):
        update = dict(sessionUpdate="current_mode_update", currentModeId=value)
        self.proxy.backend(dict(method="session/update", params=dict(sessionId="s", update=update)))

    async def test_desktop_never_replays_the_pre_open_mode(self):
        # CLI 3000.18.13 emits both notifications before returning a session ID.
        # Desktop queues those messages and applies them after the opening reply.
        for method in ("new", "load", "resume"):
            with self.subTest(method=method):
                self.calls.clear()
                self.output.clear()
                self.readings.append(report(0, 0))
                self.request(method, **({} if method == "new" else {"sessionId": "s"}))
                self.changed(settings(A, "accept-edits"))
                self.mode_update("accept-edits")
                self.assertEqual(self.output, [])
                self.reply(sessionId="s", configOptions=settings(A, "accept-edits"),
                           modes=dict(currentModeId="accept-edits"))
                self.assertEqual((await self.wait_call(2))["value"], "smart")
                self.changed(settings(A, "smart"))
                self.mode_update("smart")
                self.reply(configOptions=settings(A, "smart"))
                await asyncio.gather(*self.proxy.jobs)
                self.assertEqual(len(self.output), 1)
                result = self.output[0]["result"]
                self.assertEqual(result["modes"]["currentModeId"], "smart")
                self.assertEqual(policy.mode(result["configOptions"]), "smart")

    async def test_opening_one_session_preserves_another_sessions_updates(self):
        self.proxy.sessions["s"] = bridge.Session(settings(A, "smart"))
        self.request("resume", sessionId="other")
        self.mode_update("plan")
        self.assertEqual(policy.mode(self.output[0]["params"]["update"]["configOptions"]), "plan")
        self.assertEqual(self.output[1]["params"]["update"]["currentModeId"], "plan")

    async def test_conflicting_initial_modes_do_not_promote_plan(self):
        self.request("new")
        self.reply(sessionId="s", configOptions=settings(A, "accept-edits"), modes=dict(currentModeId="plan"))
        self.assertIn("error", self.output.pop())
        self.assertNotIn("s", self.proxy.sessions)
        self.assertEqual(len(self.calls), 1)

    async def test_resume_and_load_return_verified_mode_in_both_fields(self):
        for method in ("resume", "load"):
            self.calls.clear()
            self.readings.append(report(0, 0))
            self.request(method, sessionId="s")
            self.reply(configOptions=settings(A, "accept-edits"), modes=dict(currentModeId="accept-edits"))
            self.assertEqual(await self.wait_call(2), dict(sessionId="s", configId="mode", value="smart"))
            self.mode_update("smart")
            self.assertFalse(self.output)
            self.reply(configOptions=settings(A, "smart"))
            await asyncio.gather(*self.proxy.jobs)
            result = self.output.pop()["result"]
            self.assertEqual(result["modes"]["currentModeId"], "smart")
            self.assertEqual(policy.mode(result["configOptions"]), "smart")

    async def test_manual_code_rechecked_before_prompt(self):
        self.proxy.sessions["s"] = bridge.Session(settings(A, "smart"))
        self.request("set_config_option", sessionId="s", configId="mode", value="accept-edits")
        self.reply(configOptions=settings(A, "accept-edits"))
        self.readings.append(report(0, 0))
        self.request("prompt", sessionId="s")
        self.assertEqual(await self.wait_call(2), dict(sessionId="s", configId="mode", value="smart"))
        self.reply(configOptions=settings(A, "smart"))
        await asyncio.gather(*self.proxy.jobs)
        self.assertEqual(self.calls[-1]["method"], "session/prompt")
        self.assertEqual(policy.mode(self.output[-1]["params"]["update"]["configOptions"]), "smart")

    async def test_legacy_request_and_agent_notification_respect_read_only_modes(self):
        s = self.proxy.sessions["s"] = bridge.Session(settings(A, "accept-edits"))
        self.request("set_mode", sessionId="s", modeId="ask")
        self.reply()
        self.assertEqual(policy.mode(s.options), "ask")
        self.mode_update("plan")
        self.assertEqual(policy.mode(s.options), "plan")
        self.readings.append(report(0, 0))
        self.request("prompt", sessionId="s")
        await asyncio.gather(*self.proxy.jobs)
        self.assertEqual([r["method"] for r in self.calls], ["session/set_mode", "session/prompt"])

    async def test_unconfirmed_mode_never_forwards(self):
        for outcome in ("rejected", "unchanged", "missing", "wrong-session"):
            with self.subTest(outcome=outcome):
                self.calls.clear()
                self.proxy.sessions["s"] = bridge.Session(settings(B, "smart"))
                self.readings.append({"status":"UNAVAILABLE"})
                self.request("prompt", sessionId="s")
                self.assertEqual((await self.wait_call(1))["value"], "accept-edits")
                if outcome == "rejected":
                    self.proxy.backend(bridge.error(self.calls[-1]["id"], "PRIVATE_ERROR"))
                elif outcome == "unchanged":
                    self.reply(configOptions=settings(B, "smart"))
                elif outcome == "missing":
                    self.reply(configOptions=options(B, "xhigh"))
                else:
                    self.reply(sessionId="other", configOptions=settings(B, "accept-edits"))
                await asyncio.gather(*self.proxy.jobs)
                self.assertEqual(len(self.calls), 1)
                self.assertIn("error", self.output[-1])
                self.assertNotIn("PRIVATE_ERROR", str(self.output))
                if outcome == "missing":
                    self.readings.append({"status":"UNAVAILABLE"})
                    self.request("prompt", sessionId="s")
                    await asyncio.gather(*self.proxy.jobs)
                    self.assertIn("error", self.output[-1])
                    self.assertEqual(len(self.calls), 1)

    async def test_read_only_mode_notification_during_model_update(self):
        s = self.proxy.sessions["s"] = bridge.Session(settings(B, "accept-edits"))
        self.readings.append(report(0, 0))
        self.request("prompt", sessionId="s")
        self.assertEqual((await self.wait_call(1))["configId"], "model")
        self.mode_update("plan")
        self.reply(configOptions=settings(A, "accept-edits"))
        await asyncio.gather(*self.proxy.jobs)
        self.assertIn("error", self.output[-1])
        self.assertEqual(policy.mode(s.options), "plan")
        self.assertEqual(len(self.calls), 1)

    async def test_cancel_during_model_switch_does_not_promote_to_smart(self):
        self.proxy.sessions["s"] = bridge.Session(settings(B, "accept-edits"))
        self.readings.append(report(0, 0))
        self.request("prompt", sessionId="s")
        await self.wait_call(1)
        self.proxy.client(dict(method="session/cancel", params=dict(sessionId="s")))
        self.reply(configOptions=settings(A, "accept-edits"))
        await asyncio.gather(*self.proxy.jobs)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.output, [bridge.result("client", stopReason="cancelled")])
