# Developing Devin Auto Fusion

English · [日本語](docs/ja/DEVELOPMENT.md) · [README](README.md)

Development happens on [GitLab](https://gitlab.com/kmats/devin-auto-fusion). Please [open issues](https://gitlab.com/kmats/devin-auto-fusion/-/issues) and [submit merge requests](https://gitlab.com/kmats/devin-auto-fusion/-/merge_requests) there. GitLab pushes branches and tags to the [GitHub mirror](https://github.com/k-mats/devin-auto-fusion).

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
| `python3 dist/devin-auto-fusion.pyz usage` | Prints JSON with daily and weekly quota readings and the Sidekick the proxy would select. |
| `python3 dist/devin-auto-fusion.pyz check` | Reads the quota, switches to the other Sidekick and back in one temporary ACP session, and verifies XHigh for the Lead at each step. |

If `check` fails, run `usage` separately to isolate quota parsing from ACP configuration. See the [README](README.md) for Desktop setup and troubleshooting.

## How a prompt moves through the proxy

1. `app/bridge.py` receives an ACP `session/prompt` and starts a quota check. Each session has its own state. A second prompt in a busy session is rejected while other sessions can continue.
2. `app/quota.py` runs `/usage` in a separate pseudoterminal and parses the daily and weekly windows. The bridge allows 20 seconds for this check.
3. `app/policy.py` selects a Sidekick, checks the model options advertised by the session, and verifies the configuration returned by ACP. Missing quota data selects SWE-2.1. An unverified configuration blocks the prompt.
4. The bridge forwards the prompt once. It relays streamed output, tool notifications, permission requests, replies, and cancellations. A cancellation during preparation stops the pending prompt. The bridge never retries a forwarded prompt automatically.

`app/desktop.py` handles installation and removal. `tests/test_desktop.py` launches the command written to a temporary registry and simulates 100% → 5% → 100% remaining in one conversation. This exercises the Sonnet → SWE → Sonnet transition.

## Fusion model IDs

Devin CLI `3000.18.13` advertised these two IDs over ACP.

| Sidekick | ACP model ID |
| --- | --- |
| Claude Sonnet 5.6 Medium | `fusion-gpt-6-3-astra-high-sidekick-claude-sonnet-5-6-medium` |
| SWE-2.1 Medium | `fusion-gpt-6-3-astra-high-sidekick-swe-2-1-medium` |

The `high` segment identifies the advertised pair. After selecting a pair, the proxy sets the Lead's `thought_level` to `xhigh` if needed, then verifies the returned settings. It also restores standard speed when the session exposes a speed option. See [ACP session configuration options](https://agentclientprotocol.com/protocol/session-config-options).

## Packaging and releases

- Edit the application in `app/`. Keep credentials, local settings, logs, and generated files out of Git.
- Keep [the English README](README.md) and [its Japanese translation](docs/ja/README.md) in sync. Update both development guides when the workflow changes.
- `dist/devin-auto-fusion.pyz` contains the Python application and the MIT license. `dist/devin-auto-fusion-source.zip` includes the source, tests, build script, license, and both language versions of the guides.
- Match the version in `app/desktop.py` to the release tag, for example `1.0.1` and `v1.0.1`. Publish release tags on GitLab.
- The first commit collects the work that predates Git tracking. The `v1.0.0` tag preserves the source for rebuilding the original executable and source ZIP.

## Back up and restore the Git history

A Git bundle contains committed history and the selected refs. Uncommitted changes are excluded. From the repository root, create and verify a backup.

```sh
git bundle create ../devin-auto-fusion.bundle HEAD --branches --tags
git bundle verify ../devin-auto-fusion.bundle
```

To restore the backup into a separate directory, run the following command.

```sh
git clone ../devin-auto-fusion.bundle ../devin-auto-fusion-restored
```

The restored clone's `origin` points to the local bundle. Cloning the bundle does not publish anything or set up mirroring.
