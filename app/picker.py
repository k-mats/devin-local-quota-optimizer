"""Project raw Devin options into one Desktop choice, keeping CLI IDs private."""
from policy import SONNET, SWE, Unverified, mode, verify

# Desktop groups native fusion-* values together under "Fusion", ignoring name.
# These IDs only travel between Desktop and this proxy.
LABELS = {
    SONNET: ("auto-sonnet-56", "Astra XHigh + Sonnet 5.6"),
    SWE: ("auto-swe-21", "Astra XHigh + SWE-2.1"),
    None: ("auto-pending", "Quota Optimizer (pending)"),
}
MANAGED = {"model", "model_config", "thought_level", "speed", "fast_mode",
           "free_only", "sidekick", "lead", "reasoning_effort"}


def managed(option):
    return option.get("id") in MANAGED or option.get("category") in MANAGED


def owned(key, options):
    return key in MANAGED or any(x.get("id") == key and managed(x) for x in options)


def confirmed(options):
    for side in (SONNET, SWE):
        try:
            verify(options, side)
        except Unverified:
            continue
        return side
    return None


def visible(options, *, pending=False):
    """No CLI metadata or other model selectors, even for an unverified state."""
    value, name = LABELS[None if pending else confirmed(options)]
    one = dict(id="model", category="model", type="select", name="Model",
               currentValue=value, options=[dict(value=value, name=name)])
    return [x for x in options if not managed(x)] + [one]


def project(data, options, *, pending=False):
    # Legacy ACP clients may otherwise fall back to the full model catalog.
    out = dict(data, configOptions=visible(options, pending=pending))
    if not pending and isinstance(out.get("modes"), dict) and mode(options):
        out["modes"] = dict(out["modes"], currentModeId=mode(options))
    out.pop("models", None)
    return out


def setup(params):
    """Drop cached selections on new/load/resume, including our display IDs."""
    out = dict(params)
    out.pop("modelId", None)
    if isinstance(out.get("configOptions"), list):
        out["configOptions"] = [x for x in out["configOptions"]
                                if x.get("configId") not in MANAGED and not managed(x)]
    return out
