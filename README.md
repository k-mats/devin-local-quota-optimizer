# Devin Auto Fusion

English · [日本語](docs/ja/README.md) · [Development](DEVELOPMENT.md) · [Issues](https://gitlab.com/kmats/devin-auto-fusion/-/issues)

Devin Auto Fusion switches the Fusion Sidekick in **Devin Desktop** as your Devin quota runs low. It keeps **GPT-6.3 Astra XHigh** as the Lead and switches back to Claude Sonnet automatically when your quota recovers. You stay in the same conversation.

This is an independent, local [Agent Client Protocol (ACP)](https://agentclientprotocol.com/protocol/session-config-options) proxy for macOS. It uses the Devin CLI and the Python standard library. You don't need CodexBar or any Python packages from PyPI.

## How it chooses a Sidekick

Before each prompt, the proxy reads the daily and weekly percentages **remaining** in Devin's `/usage` output.

| Devin quota | Sidekick for the next prompt |
| --- | --- |
| Both daily and weekly quotas are above 5% | Claude Sonnet 5.6 Medium |
| Either quota is at or below 5% | SWE-2.1 Medium |
| Either value is missing, ambiguous, or unavailable | SWE-2.1 Medium |

For example, if you have 80% left for the day and 5% left for the week, the next prompt uses SWE-2.1. A daily reset alone won't switch you back to Sonnet while the weekly balance is still at 5%.

The proxy checks once per prompt. It never switches during a running turn. The first model shown in Desktop may change when you send your first prompt. The same rule applies after a manual model selection.

## Install on macOS

You'll need Python 3.9 or later, [Devin Desktop](https://devin.ai/desktop), and a signed-in Devin CLI that offers both Fusion pairs over ACP. The model IDs below were observed with Devin CLI `3000.18.13`.

### 1. Build the executable

```sh
git clone https://gitlab.com/kmats/devin-auto-fusion.git
cd devin-auto-fusion
python3 -B build.py
cd dist
```

If you already have `devin-auto-fusion.pyz`, skip the build and run the remaining commands from the directory containing that file.

### 2. Check compatibility and review the installation

```sh
python3 devin-auto-fusion.pyz check
python3 devin-auto-fusion.pyz preview
```

- `check` reads your quota and creates a temporary ACP session. It selects the current pair, switches to the other pair, then restores the first one. It sends **zero model prompts** and leaves your conversations alone. Look for `PASS` before continuing.
- `preview` prints the registry path and launch command without changing any settings.

If the CLI isn't detected, pass its absolute path, for example `--devin /opt/homebrew/bin/devin`. For Devin Desktop Next, add `--next` to `preview`, `install`, and `uninstall`.

### 3. Register the agent

```sh
python3 devin-auto-fusion.pyz install
```

1. In Devin Desktop, press **Cmd + Shift + P** and run **Reload ACP Connections**.
2. Open **Devin User Settings → Agents** and enable **Devin Auto Fusion**.
3. Start a new conversation and select **Devin Auto Fusion** in the lower-right corner.

Your default provider and existing Devin Local conversations stay in place. Agents are unavailable in Restricted Mode.

A successful `check` verifies quota parsing and model configuration. To test an actual response, send a small request in a disposable workspace and check the selected pair and your usage. This can consume quota.

## Billing and privacy

**The 5% threshold does not cap spending.** A single turn can run past a quota limit. The proxy does not monitor ChatGPT usage, choose a billing account, or prevent overages.

To use ChatGPT for the Lead, connect ChatGPT in Devin, enable **Use your ChatGPT plan**, and check `/billing` in the regular Devin CLI. If ChatGPT is unavailable, Devin may use its own quota or paid credits. See [ChatGPT billing in Devin](https://docs.devin.ai/admin/billing/chatgpt).

Each quota check starts a separate local Devin CLI in a pseudoterminal and enters only `/usage`. This usually adds a few seconds. The proxy waits up to 20 seconds for the quota check. It does not save raw terminal output, prompts, or credentials. Devin CLI may keep its own sessions and logs.

## Troubleshooting

**SWE-2.1 stays selected.** Check the quota using the installed copy.

```sh
python3 "$HOME/Library/Application Support/Devin Auto Fusion/devin-auto-fusion.pyz" usage
```

For Desktop Next, use `Devin Auto Fusion Next` in the path. From a build directory, run `python3 devin-auto-fusion.pyz usage`. If the JSON status isn't `PASS`, check your login and run `/usage` in the regular CLI. A changed output format or an unanswered startup prompt can prevent a reading. The proxy never accepts startup prompts automatically or records an unknown balance as zero.

**A prompt was blocked.** The proxy checks the selected pair, standard speed when available, and the Lead's `thought_level` before forwarding a prompt. If the CLI can't confirm the configuration, the prompt stays unsent. Run `check` again and compare the [CLI changelog](https://docs.devin.ai/cli/changelog/stable) with the [tested model IDs](DEVELOPMENT.md#fusion-model-ids).

**The agent is missing.** Check the registry path with `preview`, confirm that you selected the correct Desktop channel, and reload ACP connections. See [Devin Desktop ACP settings](https://docs.devin.ai/desktop/acp).

## Installed files and removal

| Channel | ACP registry | Directory containing `devin-auto-fusion.pyz` |
| --- | --- | --- |
| Desktop | `~/.windsurf/acp/registry.json` | `~/Library/Application Support/Devin Auto Fusion/` |
| Desktop Next | `~/.windsurf-next/acp/registry.json` | `~/Library/Application Support/Devin Auto Fusion Next/` |

The installer preserves other agents and extensions. It backs up an existing registry beside the original before changing it. Keep these backups private. It stops on conflicting registrations, unrecognized registry formats, symlinked destination files, or an installed executable with different contents.

To remove the agent, run the following command with the same build you installed, then run **Reload ACP Connections** again.

```sh
python3 devin-auto-fusion.pyz uninstall
```

The uninstaller removes its own registration and deletes the installed executable only if the contents match. Backups and lock files remain. To upgrade, uninstall the old build before installing the new one.

## Development and license

[GitLab](https://gitlab.com/kmats/devin-auto-fusion) hosts the source, issues, and merge requests. [GitHub](https://github.com/k-mats/devin-auto-fusion) is an automatically updated mirror. See the [development guide](DEVELOPMENT.md) for tests, packaging, and the ACP flow.

The code and documentation are available under the [MIT License](LICENSE). Keep the copyright and license notices with copies or substantial portions of the project. The executable includes `LICENSE`. This project is independent of Cognition. Devin Desktop, Devin CLI, and connected services are subject to their respective terms.
