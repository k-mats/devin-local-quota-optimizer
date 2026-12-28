# Devin Local Auto Sidekick

[English](../../README.md) · 日本語 · [開発ガイド](DEVELOPMENT.md) · [Issues](https://gitlab.com/kmats/devin-local-auto-sidekick/-/issues)

**Devin Local Auto Sidekick** は Devin Desktop の **Local 専用**です。Devin の残量に応じて、同じ会話の中で Fusion の Sidekick だけを **Claude Sonnet 5.6** と **SWE-2.1** の間で自動的に切り替えます。Lead は **GPT-6.3 Astra XHigh** に固定します。Devin Cloud のセッションには影響しません。

Devin CLI にログイン済みの Mac と Python 3.9 以降で動作するローカル ACP プロキシです。CodexBar や外部 Python パッケージは不要です。Cognition の公式製品ではありません。

## インストール

[Devin Desktop](https://devin.ai/desktop) と、ACP で両方の Fusion ペアを利用できる Devin CLI が必要です。ソースから実行ファイルを作成するには、以下を実行します。

```sh
git clone https://gitlab.com/kmats/devin-local-auto-sidekick.git
cd devin-local-auto-sidekick
python3 -B build.py
cd dist
```

すでに `devin-local-auto-sidekick.pyz` を持っている場合は、ビルドを省略してそのファイルがあるディレクトリで次の手順から始めてください。`check` で `PASS` を確認し、`preview` で設定を確認してから `install` を実行します。

**Devin Auto Fusion から移行する場合**は旧版の実行ファイルを保存してください。新版のエージェント ID は `local-devin-auto-sidekick` です。以前の会話では旧 ID を参照する場合があるため、進行中の作業を終え、新しい Local の会話で新版のモデル欄を確認してから、旧版で `python3 devin-auto-fusion.pyz uninstall` を実行します。その後、再度 **Reload ACP Connections** を実行してください。

```sh
python3 devin-local-auto-sidekick.pyz check
python3 devin-local-auto-sidekick.pyz preview
python3 devin-local-auto-sidekick.pyz install
```

1. `check` は日次・週次の残量を読み、空のローカルセッションで現在のペア、反対のペア、元のペアを順に検証します。モデルへのプロンプトは送信しません。失敗した場合も現在の作業や会話には接続しません。
2. `preview` で登録先と起動コマンドを確認できます。設定ファイルは変更しません。
3. `install` はユーザーの `~/Library/Application Support/Devin Local Auto Sidekick/` に実行ファイルをコピーし、`~/.windsurf/acp/registry.json` にこのエージェントだけを追加します。ほかのエージェントと拡張は維持します。既存のレジストリを変更する際は同じディレクトリに日時を示す数値付きのバックアップを作ります。競合するID、形式不明の設定、シンボリックリンク、内容が異なる既存の実行ファイルがあれば中止します。バックアップに既存設定が含まれるので共有しないでください。
4. Devin Desktop で Cmd + Shift + P から `Reload ACP Connections` を実行します。`Devin User Settings` の `Agents` で `Devin Local Auto Sidekick` を有効にし、新規会話の右下で選択してください。以前からの Devin Local の会話や既定のプロバイダーは置き換えません。

Devin Desktop Next では `preview`、`install`、`uninstall` にそれぞれ `--next` を追加します。登録先は `~/.windsurf-next/acp/registry.json`、実行ファイルの保存先は `~/Library/Application Support/Devin Local Auto Sidekick Next/` です。CLI の場所を明示する場合は `--devin /opt/homebrew/bin/devin` のように絶対パスを指定してください。

## 選択ルール

セッションの開始時・再開時と各プロンプトの送信直前に、別のローカル CLI を擬似端末で起動し、`/usage` だけを入力します。毎回の起動で数秒の待ち時間が発生します。残量チェックの上限は20秒です。Devin CLI 自体がセッション履歴やログを残す可能性があります。プロキシは生の端末画面、会話本文、認証情報を保存しません。

| 入力 | 選択する Sidekick |
| --- | --- |
| 日次と週次がともに残り5%超 | Claude Sonnet 5.6 Medium |
| どちらかが残り5%以下 | SWE-2.1 Medium |
| 残量が不明、取得失敗、タイムアウト | SWE-2.1 Medium |

両方の残量が戻ると次のプロンプトから Sonnet に戻ります。残量不明を0%として記録することはありません。判定は入力ごとなので、長いターンの途中では切り替わりません。チェック時の出力は `python3 devin-local-auto-sidekick.pyz usage` で診断できます。インストールした実体の確認には以下を使います。

```sh
python3 "$HOME/Library/Application Support/Devin Local Auto Sidekick/devin-local-auto-sidekick.pyz" usage
```

### Desktop での表示

**Settings → App Settings → Agents** では、2本の矢印で「S」を描いたロゴが目印です。Devin Desktop 3.18.13 のホームでは両方のエージェントに Devin のロゴが表示されるため、入力欄の下に **Devin Local Auto Sidekick** と表示されているか確認してください。

**Local** で信頼できるプロジェクトフォルダを開き、**Devin Local Auto Sidekick** を選びます。初回の残量確認が終わると、モデル欄に **Astra XHigh + Sonnet 5.6** または **Astra XHigh + SWE-2.1** が表示されます。メニューは開けますが、選択肢は現在の構成1件だけです。手動で選ぶ場合は **Devin Local** で新しい会話を始めてください。

Lead は GPT-6.3 Astra XHigh、速度は通常、Sidekick の推論強度は Medium です。表示は最後に確認した構成を示します。待機中は監視しないため、残量が変わると送信直前に表示が切り替わることがあります。セッション作成前の事前照会では **Auto Sidekick (pending)** と表示される場合があります。設定を確認できなければプロンプトを送信しません。

応答ストリーム、承認要求と回答、ツール通知、キャンセルは中継します。送信前のキャンセルでは実行を止め、送信したプロンプトは自動再送しません。同じ会話での処理中の二重送信はエラーにし、別の会話は独立して処理します。

## 課金と制限

- GPT 分に ChatGPT を使うには、Devin で ChatGPT を連携し、`Use your ChatGPT plan` を有効にしてください。通常の Devin CLI の `/billing` で確認できます。プロキシはこの設定を変更しません。
- ChatGPT 側の残量や請求先は監視しません。ChatGPT を利用できない場合に Devin の利用枠や有料クレジットへ切り替わる場合があります。長い処理で利用枠を超えることもあるため、5% は課金上限を保証しません。
- `/usage` の出力形式は CLI 更新で変わることがあります。`usage` の結果が `PASS` でなければ、通常の CLI でログイン状態と `/usage` を確認してください。起動時の確認には自動で同意しません。
- `check` は一時的な CLI セッションで残量、設定、表示用の候補1件を確認します。Desktop では[モデル ID と推論強度の扱い](DEVELOPMENT.md#fusion-のモデル-id)が異なる場合があるため、合格後も実際のメニューを確認してください。実際の推論や請求先を確認するには、テスト用フォルダで小さな依頼を1件送り、表示された構成、応答、Devin の利用状況を確認します。利用枠を消費する場合があります。
- モデル欄が空の場合は、信頼できるフォルダと **Devin Local Auto Sidekick** を選び、残量確認が終わるまで待ちます。更新後は **Reload ACP Connections** を実行し、以前の候補が残る場合は新規の Local セッションでエージェントを選び直してください。
- 標準の Devin Local はそのまま併用できます。ワークスペースが Restricted Mode の場合はエージェントを利用できません。

## 登録解除

```sh
python3 devin-local-auto-sidekick.pyz uninstall
```

自分が登録した項目と同じ内容の実行ファイルだけを削除します。レジストリのバックアップやロックファイルは残します。解除後はもう一度 `Reload ACP Connections` を実行してください。

更新するときは旧版の実行ファイルを別に保存し、先に新版の `check` を実行します。合格したら旧版で `uninstall`、新版で `install` を実行し、Desktop で **Reload ACP Connections** を実行します。インストールに失敗した場合は保存した旧版を再登録できます。

## 開発とフィードバック

開発の本拠地は [GitLab](https://gitlab.com/kmats/devin-local-auto-sidekick) です。バグ報告は [Issues](https://gitlab.com/kmats/devin-local-auto-sidekick/-/issues)、変更提案は [Merge Requests](https://gitlab.com/kmats/devin-local-auto-sidekick/-/merge_requests) で受け付けます。[GitHub](https://github.com/k-mats/devin-local-auto-sidekick) には変更が自動で反映されます。詳しくは[開発ガイド](DEVELOPMENT.md)をご覧ください。

ソースのルートで以下を実行します。テストはローカルの偽の CLI と一時フォルダだけを使用し、外部への依頼や実際の Desktop 設定の書き換えは行いません。

```sh
python3 -B -m unittest discover -s tests -v
python3 -B build.py
python3 dist/devin-local-auto-sidekick.pyz check
python3 dist/devin-local-auto-sidekick.pyz install
```

- `app/bridge.py` が ACP の中継、設定応答の確認、キャンセル、実機チェックを担当します。
- `app/picker.py` が Desktop のモデル欄に確認済みの構成だけを出し、表示用 ID が CLI に渡らないようにします。
- `app/policy.py` がペア候補、残量しきい値、速度、推論強度を扱います。
- `app/quota.py` が別の擬似端末で残量を読み取ります。
- `app/desktop.py` がレジストリと実行ファイルを管理します。
- `tests/test_desktop.py` はレジストリに記録されたコマンドから実行ファイルを起動し、同じ会話で残量100%、5%、100%を模擬します。

## ライセンス

Devin Local Auto Sidekick のコードとドキュメントには [MIT ライセンス](../../LICENSE) を適用します。コピーや実質的な部分を再配布する際は、著作権表示とライセンス文を含めてください。実行ファイルにも `LICENSE` を同梱しています。

Devin Desktop、Devin CLI および各社のサービスには、それぞれの利用条件が適用されます。

## 参照先

[Devin Desktop の ACP 設定](https://docs.devin.ai/desktop/acp) · [CLI 変更履歴](https://docs.devin.ai/cli/changelog/stable) · [ChatGPT 連携と請求](https://docs.devin.ai/admin/billing/chatgpt) · [ACP 設定変更の仕様](https://agentclientprotocol.com/protocol/session-config-options)
