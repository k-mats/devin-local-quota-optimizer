# Devin Local Quota Optimizer

English · [日本語](docs/ja/README.md) · [Development](DEVELOPMENT.md) · [Issues](https://gitlab.com/kmats/devin-local-quota-optimizer/-/issues)

**Devin Local Quota Optimizer** works only in **Local** sessions in Devin Desktop. It switches both the Fusion Sidekick and **Smart / Code** mode based on your remaining Devin quota. The Lead stays fixed at **GPT-6.3 Astra XHigh** in the same conversation. Devin Cloud sessions are unaffected.

This is an independent, local [Agent Client Protocol (ACP)](https://agentclientprotocol.com/protocol/session-config-options) proxy for macOS. It uses the Devin CLI and the Python standard library. You don't need CodexBar or any Python packages from PyPI.

## How it chooses a Sidekick and mode

When you open or resume a session, and again before each prompt, the proxy reads the daily and weekly percentages **remaining** in Devin's `/usage` output.

| Devin quota remaining | Sidekick | If currently in Smart or Code |
| --- | --- | --- |
| Both daily and weekly above 5% | Claude Sonnet 5.6 Medium | Smart |
| Either at or below 5% | SWE-2.1 Medium | Code |
| Either missing, ambiguous, or unavailable | SWE-2.1 Medium | Code |

**Ask and Plan keep their mode.** The Sidekick still follows the table. Other modes are also left alone. A manual choice of Smart or Code lasts until the next check. The proxy keeps no manual override history and skips redundant changes.

Switching from Code to [Smart](https://docs.devin.ai/desktop/devin-local/modes) allows Devin to auto-approve routine actions that would otherwise ask for confirmation. Smart's reviews count toward your usage. If Smart is unavailable, Code stays selected. If the CLI exposes no mode selector, only the Sidekick changes. Use the standard Devin Local agent to keep full manual control.

For example, if you have 80% left for the day and 5% left for the week, the next prompt uses SWE-2.1. A daily reset alone won't switch you back to Sonnet while the weekly balance is still at 5%.

### What you see in Desktop

In **Settings → App Settings → Agents**, look for the Q with a gauge needle. On the Home screen, Devin Desktop 3.18.13 shows the Devin logo for both local agents. Check the full name **Devin Local Quota Optimizer** below the prompt.

Open **Local**, choose a trusted project folder and select **Devin Local Quota Optimizer**. Allow a few seconds for the initial quota check. The model menu opens with one choice, **Astra XHigh + Sonnet 5.6** or **Astra XHigh + SWE-2.1**. Both use GPT-6.3 Astra XHigh at standard speed with a Medium Sidekick. To choose models manually, start a conversation with **Devin Local**.

Version 1.3.1 fixes a startup issue where Desktop could show Code while the CLI was running in Smart. After upgrading, run **Reload ACP Connections** and wait for the initial quota check. If you manually select Code or Smart, the next prompt triggers another check and updates the menu.

The label reflects the last verified configuration. The proxy checks again just before sending, so a quota change while the conversation was idle can change the label at that point. There is no background polling or mid-turn switch. If Desktop asks for a preview before a session exists, it may show **Quota Optimizer (pending)**. The proxy blocks a prompt if it cannot verify the configuration.

## Install on macOS

You'll need Python 3.9 or later, [Devin Desktop](https://devin.ai/desktop), and a signed-in Devin CLI that offers both Fusion pairs over ACP. See the [tested model IDs](DEVELOPMENT.md#fusion-model-ids) for the two ways the CLI can report the Lead's effort.

### 1. Build the executable

```sh
git clone https://gitlab.com/kmats/devin-local-quota-optimizer.git
cd devin-local-quota-optimizer
python3 -B build.py
cd dist
```

If you already have `devin-local-quota-optimizer.pyz`, skip the build and run the remaining commands from the directory containing that file.

**Upgrading from Devin Local Auto Sidekick or Devin Auto Fusion?** Keep your old executable. The new agent uses its own ID, `local-devin-quota-optimizer`. Install it alongside the old agent and check its menu in a fresh Local conversation. Finish any work tied to the previous agent ID, then run `python3 devin-local-auto-sidekick.pyz uninstall` or `python3 devin-auto-fusion.pyz uninstall` with the matching old build. Reload ACP connections again.

### 2. Check compatibility and review the installation

```sh
python3 devin-local-quota-optimizer.pyz check
python3 devin-local-quota-optimizer.pyz preview
```

- `check` reads your quota and creates a temporary ACP session. It selects the current pair, switches to the other pair, then restores the first one. Each step reports the mode (`smart` for Smart, `accept-edits` for Code on Devin CLI 3000.18.13). It sends **zero model prompts** and leaves your conversations alone. Look for `PASS` before continuing.
- `preview` prints the registry path and launch command without changing any settings.

If the CLI isn't detected, pass its absolute path, for example `--devin /opt/homebrew/bin/devin`. For Devin Desktop Next, add `--next` to `preview`, `install`, and `uninstall`.

### 3. Register the agent

```sh
python3 devin-local-quota-optimizer.pyz install
```

1. In Devin Desktop, press **Cmd + Shift + P** and run **Reload ACP Connections**.
2. Open **Devin User Settings → Agents** and enable **Devin Local Quota Optimizer**.
3. Start a new Local conversation, choose your project folder and select **Devin Local Quota Optimizer**. Check for the single model choice before sending anything.

Your default provider and existing Devin Local conversations stay in place. Agents are unavailable in Restricted Mode.

A successful `check` verifies quota parsing, model configuration and the single choice generated by the proxy in a temporary CLI session. Desktop can receive a different model list. Confirm the menu in step 3 even if `check` passes. To test an actual response, send a small request in a disposable workspace and check the selected pair and your usage. This can consume quota.

## Billing and privacy

**The 5% threshold does not cap spending.** A single turn can run past a quota limit. The proxy does not monitor ChatGPT usage, choose a billing account, or prevent overages.

To use ChatGPT for the Lead, connect ChatGPT in Devin, enable **Use your ChatGPT plan**, and check `/billing` in the regular Devin CLI. If ChatGPT is unavailable, Devin may use its own quota or paid credits. See [ChatGPT billing in Devin](https://docs.devin.ai/admin/billing/chatgpt).

Each quota check starts a separate local Devin CLI in a pseudoterminal and enters only `/usage`. This usually adds a few seconds. The proxy waits up to 20 seconds for the quota check. It does not save raw terminal output, prompts, or credentials. Devin CLI may keep its own sessions and logs.

## Troubleshooting

**SWE-2.1 stays selected.** Check the quota using the installed copy.

```sh
python3 "$HOME/Library/Application Support/Devin Local Quota Optimizer/devin-local-quota-optimizer.pyz" usage
```

For Desktop Next, use `Devin Local Quota Optimizer Next` in the path. From a build directory, run `python3 devin-local-quota-optimizer.pyz usage`. If the JSON status isn't `PASS`, check your login and run `/usage` in the regular CLI. A changed output format or an unanswered startup prompt can prevent a reading. The proxy never accepts startup prompts automatically or records an unknown balance as zero.

**The menu is blank or shows old choices.** Select a trusted Local folder and **Devin Local Quota Optimizer**, then allow time for the quota check. After an upgrade, run **Reload ACP Connections**. If the old choices remain, open a new Local conversation and select the agent again.

**A prompt was blocked.** The proxy verifies the pair, standard speed when available, XHigh for the Lead, and any requested mode change. Depending on the session, it reads XHigh from `thought_level` or the exact model ID. If the CLI can't confirm the configuration, the prompt stays unsent. Run `check` again and compare the [CLI changelog](https://docs.devin.ai/cli/changelog/stable) with the [tested model IDs](DEVELOPMENT.md#fusion-model-ids).

**The agent is missing.** Check the registry path with `preview`, confirm that you selected the correct Desktop channel, and reload ACP connections. See [Devin Desktop ACP settings](https://docs.devin.ai/desktop/acp).

## Installed files and removal

| Channel | ACP registry | Directory containing `devin-local-quota-optimizer.pyz` |
| --- | --- | --- |
| Desktop | `~/.windsurf/acp/registry.json` | `~/Library/Application Support/Devin Local Quota Optimizer/` |
| Desktop Next | `~/.windsurf-next/acp/registry.json` | `~/Library/Application Support/Devin Local Quota Optimizer Next/` |

The installer preserves other agents and extensions. It backs up an existing registry beside the original before changing it. Keep these backups private. It stops on conflicting registrations, unrecognized registry formats, symlinked destination files, or an installed executable with different contents.

To remove the agent, run the following command with the same build you installed, then run **Reload ACP Connections** again.

```sh
python3 devin-local-quota-optimizer.pyz uninstall
```

The uninstaller removes its own registration and deletes the installed executable only if the contents match. Backups and lock files remain. To upgrade, keep a copy of the old executable and run `check` with the new one first. Run `uninstall` with the old build, then `install` with the new build and **Reload ACP Connections**. If installation fails, reinstall the old copy.

## Development and license

[GitLab](https://gitlab.com/kmats/devin-local-quota-optimizer) hosts the source, issues, and merge requests. [GitHub](https://github.com/k-mats/devin-local-quota-optimizer) is an automatically updated mirror. See the [development guide](DEVELOPMENT.md) for tests, packaging, and the ACP flow.

The code and documentation are available under the [MIT License](LICENSE). Keep the copyright and license notices with copies or substantial portions of the project. The executable includes `LICENSE`. This project is independent of Cognition. Devin Desktop, Devin CLI, and connected services are subject to their respective terms.
