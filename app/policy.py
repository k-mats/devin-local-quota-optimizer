"""Fusion selection and verification. The CLI and ACP have different model catalogs."""
import math
import re

SONNET = "claude-sonnet-5-6"
SWE = "swe-2-1"
THRESHOLD = 5
PAIR = re.compile(r"fusion-gpt-6-3-astra-(low|medium|high|xhigh|max)-sidekick-"
                  r"(claude-sonnet-5-6|swe-2-1)-medium")
NORMAL = ("normal", "standard", "default", "off")


class Unverified(Exception):
    """A message safe to display to the client. Never include raw RPC errors."""


def option(opts, key):
    return next((x for x in opts if x.get("id") == key),
                next((x for x in opts if x.get("category") == key), {}))


def values(opt):
    for x in opt.get("options", []):
        if "options" in x:
            yield from values(x)
        elif isinstance(x.get("value"), str):
            yield x["value"]


def remaining(report):
    if not isinstance(report, dict) or report.get("status") != "PASS":
        return None
    try:
        values_ = tuple(report["windows"][key]["remainingPercent"] for key in ("daily", "weekly"))
    except (TypeError, KeyError, IndexError):
        return None
    if any(type(v) not in (int, float) or not 0 <= v <= 100 or not math.isfinite(v) for v in values_):
        return None
    return values_


def choose(report):
    pair = remaining(report)
    if pair is None or min(pair) <= THRESHOLD:
        return SWE
    return SONNET


def model(opts):
    return option(opts, "model").get("currentValue")


def matches(opts, side):
    uid = model(opts)
    match = PAIR.fullmatch(uid) if isinstance(uid, str) else None
    return match is not None and match[2] == side


def target(opts, side):
    candidates = [m for m in values(option(opts, "model")) if isinstance(m, str)
                  and PAIR.fullmatch(m) and PAIR.fullmatch(m)[2] == side]
    if not candidates:
        raise Unverified(f"GPT-6.3 Astra + {side} Medium が選べません。送信を中止しました。")
    # Desktop lists an ID per effort. The CLI may expose just a representative
    # high ID and add a separate thought_level selector after model selection.
    return min(candidates, key=lambda m: ("-xhigh-sidekick-" not in m, "-high-sidekick-" not in m))


def xhigh(opts):
    level = option(opts, "thought_level")
    if level:
        return level.get("currentValue") == "xhigh"
    uid = model(opts)
    match = PAIR.fullmatch(uid) if isinstance(uid, str) else None
    return bool(match and match[1] == "xhigh" and uid in values(option(opts, "model")))


def standard(opts):
    speed = option(opts, "speed")
    if not speed:
        return True
    v = speed.get("currentValue")
    return v is False or v in NORMAL


def verify(opts, side):
    if not matches(opts, side) or not standard(opts):
        raise Unverified("Fusion のペアまたは通常速度を確認できないため送信を中止しました。")
    if not xhigh(opts):
        raise Unverified("Lead の XHigh を確認できないため送信を中止しました。")


async def configure(session, side, setter):
    """Only use values advertised by this session. Never assume a requested value stuck."""
    changed = False

    async def set_value(key, value):
        nonlocal changed
        opt = option(session.options, key)
        if not opt.get("id") or (type(value) is not bool and value not in values(opt)):
            raise Unverified(f"{key} の指定値が利用できません。送信を中止しました。")
        new = await setter(opt["id"], value)
        if not isinstance(new, list) or not all(isinstance(o, dict) for o in new):
            raise Unverified("設定変更後の応答が不明です。送信を中止しました。")
        session.options = new
        changed = True
        if not matches(new, side):
            raise Unverified("指定した Fusion ペアと応答が一致しません。送信を中止しました。")

    if not matches(session.options, side) or (
            not option(session.options, "thought_level") and not xhigh(session.options)):
        await set_value("model", target(session.options, side))
    if not standard(session.options):
        speed = option(session.options, "speed")
        if speed.get("type") == "boolean":
            await set_value("speed", False)
        else:
            normal = next((v for v in NORMAL if v in values(speed)), None)
            if normal is None:
                raise Unverified("通常速度を選択できません。送信を中止しました。")
            await set_value("speed", normal)
    if option(session.options, "thought_level") and not xhigh(session.options):
        await set_value("thought_level", "xhigh")
    verify(session.options, side)
    return changed
