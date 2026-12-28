# Developing Devin Local Quota Optimizer

English · [日本語](docs/ja/DEVELOPMENT.md) · [README](README.md)

Development happens on [GitLab](https://gitlab.com/kmats/devin-local-quota-optimizer). Please [open issues](https://gitlab.com/kmats/devin-local-quota-optimizer/-/issues) and [submit merge requests](https://gitlab.com/kmats/devin-local-quota-optimizer/-/merge_requests) there. GitLab pushes branches and tags to the [GitHub mirror](https://github.com/k-mats/devin-local-quota-optimizer).

## Run the offline checks

From the repository root on macOS with Python 3.9 or later, run the following commands.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B build.py
git diff --check
git status --short
```

The tests use a fake Devin CLI and temporary configuration directories. They require no account, send no model requests, and leave your Desktop registry untouched. A successful run ends in `OK`. The build writes an executable and a source ZIP under `dist/`.

## Check a signed-in Devin CLI

Run either command from the repository root after building. Neither sends a model prompt.

| Command | What it checks |
| --- | --- |
| `python3 dist/devin-local-quota-optimizer.pyz usage` | Prints JSON with daily and weekly quota readings and the Sidekick the proxy would select. |
| `python3 dist/devin-local-quota-optimizer.pyz check` | Reads the quota, switches to the other Sidekick and back in one temporary ACP session, and verifies XHigh and a single matching menu choice at each step. |

If `check` fails, run `usage` separately to isolate quota parsing from ACP configuration. See the [README](README.md) for Desktop setup and troubleshooting.

## Session setup and prompt handling

1. `app/bridge.py` checks quota when opening a session (`session/new`, `session/load`, or `session/resume`) and again before each `session/prompt`. An asynchronous task performs the check so the bridge can keep reading ACP replies. Each session has its own state. A second prompt in a busy session is rejected while other sessions can continue.
2. `app/quota.py` runs `/usage` in a separate pseudoterminal and parses the daily and weekly windows. The bridge allows 20 seconds for this check.
3. `app/policy.py` chooses a Sidekick and derives the mode from that same decision. Missing quota data selects SWE-2.1 and requests Code if currently in Smart. An unverified change blocks the prompt.
4. On startup, the bridge returns the verified configuration to Desktop. Before a prompt, it updates the menu if needed and forwards the prompt once. It relays streamed output, tool notifications, permission requests, replies, and cancellations. A cancellation during preparation stops the pending prompt. The bridge never retries a forwarded prompt automatically.

`app/desktop.py` handles installation and removal. `tests/test_desktop.py` launches the command written to a temporary registry and simulates 100% → 5% → 100% remaining in one conversation. It exercises Sonnet → SWE → Sonnet with both effort representations below and checks the model ID at the receiving end.

## Session modes

The proxy maps Sonnet to `smart` and SWE to Code (`accept-edits`, or `code` if advertised). Only Code and Smart participate. The proxy never switches into or out of Ask, Plan or Bypass. It uses the session's current mode on each check, without storing how it was selected. If Smart is unavailable it leaves Code alone. If a downgrade from Smart cannot be confirmed, the prompt stays unsent.

The proxy sends `session/set_config_option` only for a necessary, advertised change and verifies the resulting mode, Fusion pair, speed and effort. It also tracks mode-only notifications and legacy `session/set_mode` acknowledgements. Opening replies keep `modes.currentModeId` in sync with the final `configOptions`. See [ACP session configuration](https://agentclientprotocol.com/protocol/session-config-options).

`tests/test_modes.py` covers boundaries, protected modes, manual changes, missing options, conflicting notifications and cancellation. `tests/test_desktop.py` checks Smart → Code → Smart on the receiving CLI and in Desktop's options. The packaged `check` prints the mode for each step. If you see `mode=not advertised`, the CLI exposed no mode selector and the check only exercised Fusion.

### Verify mode synchronization

Devin CLI 3000.18.13 can emit `config_option_update` and `current_mode_update` for its default Code mode **before** the `session/new` reply. Desktop can replay early events after applying that reply. Since 1.3.1 the proxy suppresses those early settings for the opening session, including a reused ID on load or resume. The verified reply supplies the initial mode. Live changes in other sessions still pass through.

For a Desktop smoke test, use a new Local session with both balances over 5% and Smart available. Wait for Sonnet and check the mode menu. Send a reply-only prompt. Verify that Smart remains selected, manually select Code and send another reply-only prompt. Check that Smart returns and that the same session in the CLI reports Smart. These two messages can consume quota. The packaged `check` sends no prompts and cannot test the Desktop menu.

## Agent icon

The installer embeds [app/icon.svg](app/icon.svg) in the ACP registry's `icon` field as a data URI. Desktop uses it as a monochrome mask in **App Settings → Agents**. After **Reload ACP Connections**, check that the Q and its gauge needle are visible. On Home, Desktop 3.18.13 prioritizes its own logo for agents with “Devin” in the display name or `cognition.ai/` keys in the advertised capabilities. The proxy forwards those capabilities unchanged.

## Desktop model picker

The bridge keeps the full CLI catalog in `Session.options`. Desktop groups native `fusion-*` IDs under a generic Fusion label. To show the active pair, `app/picker.py` gives Desktop one choice with a display ID of `auto-sonnet-56` or `auto-swe-21`. It removes the legacy `models` list and related controls such as effort and speed. Other controls, including mode, remain available.

The proxy filters cached selections on startup and handles edits to managed fields locally. It sends `config_option_update` when the visible options change. A `session/options` request before a session exists gets a pending label. There is no idle polling.

`tests/test_picker.py` covers startup, reopening, stale selections, notifications, and cancellation. For a visual check, open a trusted Local folder in Desktop, select **Devin Local Quota Optimizer**, and open the model menu. Verify that the button and the only choice agree with the current quota. You can do this without sending a prompt.

## Fusion model IDs

Devin CLI `3000.18.13` exposed different catalogs to the standalone check and Devin Desktop `3.18.13`. Use the options returned by the current session.

| Session | Sidekick | ACP model ID |
| --- | --- | --- |
| Desktop | Sonnet 5.6 Medium | `fusion-gpt-6-3-astra-xhigh-sidekick-claude-sonnet-5-6-medium` |
| Desktop | SWE-2.1 Medium | `fusion-gpt-6-3-astra-xhigh-sidekick-swe-2-1-medium` |
| CLI check | Sonnet 5.6 Medium | `fusion-gpt-6-3-astra-high-sidekick-claude-sonnet-5-6-medium` |
| CLI check | SWE-2.1 Medium | `fusion-gpt-6-3-astra-high-sidekick-swe-2-1-medium` |

The proxy prefers the explicit XHigh ID when advertised. If the session exposes a separate `thought_level`, that control is authoritative. The proxy sets it to `xhigh` if needed and verifies the reply. Without that control, the selected ID must encode XHigh and appear in the returned catalog. A High ID alone cannot pass verification. The proxy restores standard speed when the session offers a speed option. See [ACP session configuration options](https://agentclientprotocol.com/protocol/session-config-options).

## Packaging and releases

- Edit the application in `app/`. Keep credentials, local settings, logs, and generated files out of Git.
- Keep [the English README](README.md) and [its Japanese translation](docs/ja/README.md) in sync. Update both development guides when the workflow changes.
- `dist/devin-local-quota-optimizer.pyz` contains the Python application and the MIT license. `dist/devin-local-quota-optimizer-source.zip` includes the source, tests, build script, license, and both language versions of the guides.
- Match the version in `app/desktop.py` to the release tag, for example `1.2.0` and `v1.2.0`. Publish release tags on GitLab.
- The first commit collects the work that predates Git tracking. The `v1.0.0` tag preserves the source for rebuilding the original executable and source ZIP.

## Back up and restore the Git history

A Git bundle contains committed history and the selected refs. Uncommitted changes are excluded. From the repository root, create and verify a backup.

```sh
git bundle create ../devin-local-quota-optimizer.bundle HEAD --branches --tags
git bundle verify ../devin-local-quota-optimizer.bundle
```

To restore the backup into a separate directory, run the following command.

```sh
git clone ../devin-local-quota-optimizer.bundle ../devin-local-quota-optimizer-restored
```

The restored clone's `origin` points to the local bundle. Cloning the bundle does not publish anything or set up mirroring.
