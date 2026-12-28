# Devin Auto Fusion

[English](../../README.md) · 日本語 · [開発ガイド](DEVELOPMENT.md) · [Issues](https://gitlab.com/kmats/devin-auto-fusion/-/issues)

Devin Desktop で、Devin の利用枠の残量に応じて Fusion の Sidekick を自動で切り替えます。Lead は **GPT-6.3 Astra XHigh** に固定し、残量が戻ると同じ会話のまま Claude Sonnet に戻ります。

Devin CLI にログイン済みの Mac と Python 3.9 以降で動作するローカル ACP プロキシです。CodexBar や外部 Python パッケージは不要です。Cognition の公式製品ではありません。

## インストール

[Devin Desktop](https://devin.ai/desktop) と、ACP で両方の Fusion ペアを利用できる Devin CLI が必要です。ソースから実行ファイルを作成するには、以下を実行します。

```sh
git clone https://gitlab.com/kmats/devin-auto-fusion.git
cd devin-auto-fusion
python3 -B build.py
cd dist
```

すでに `devin-auto-fusion.pyz` を持っている場合は、ビルドを省略してそのファイルがあるディレクトリで次の手順から始めてください。`check` で `PASS` を確認し、`preview` で設定を確認してから `install` を実行します。

```sh
python3 devin-auto-fusion.pyz check
python3 devin-auto-fusion.pyz preview
python3 devin-auto-fusion.pyz install
```

1. `check` は日次・週次の残量を読み、空のローカルセッションで現在のペア、反対のペア、元のペアを順に検証します。モデルへのプロンプトは送信しません。失敗した場合も現在の作業や会話には接続しません。
2. `preview` で登録先と起動コマンドを確認できます。設定ファイルは変更しません。
3. `install` はユーザーの `~/Library/Application Support/Devin Auto Fusion/` に実行ファイルをコピーし、`~/.windsurf/acp/registry.json` にこのエージェントだけを追加します。ほかのエージェントと拡張は維持します。既存のレジストリを変更する際は同じディレクトリに日時を示す数値付きのバックアップを作ります。競合するID、形式不明の設定、シンボリックリンク、内容が異なる既存の実行ファイルがあれば中止します。バックアップに既存設定が含まれるので共有しないでください。
4. Devin Desktop で Cmd + Shift + P から `Reload ACP Connections` を実行します。`Devin User Settings` の `Agents` で `Devin Auto Fusion` を有効にし、新規会話の右下で選択してください。以前からの Devin Local の会話や既定のプロバイダーは置き換えません。

Devin Desktop Next では `preview`、`install`、`uninstall` にそれぞれ `--next` を追加します。登録先は `~/.windsurf-next/acp/registry.json`、実行ファイルの保存先は `~/Library/Application Support/Devin Auto Fusion Next/` です。CLI の場所を明示する場合は `--devin /opt/homebrew/bin/devin` のように絶対パスを指定してください。

## 選択ルール

各 `session/prompt` の直前に別のローカル CLI を擬似端末で起動し、`/usage` だけを入力します。毎回の起動で数秒の待ち時間が発生します。残量チェックの上限は20秒です。Devin CLI 自体がセッション履歴やログを残す可能性があります。プロキシは生の端末画面、会話本文、認証情報を保存しません。

| 入力 | 選択する Sidekick |
| --- | --- |
| 日次と週次がともに残り5%超 | Claude Sonnet 5.6 Medium |
| どちらかが残り5%以下 | SWE-2.1 Medium |
| 残量が不明、取得失敗、タイムアウト | SWE-2.1 Medium |

両方の残量が戻ると次のプロンプトから Sonnet に戻ります。残量不明を0%として記録することはありません。判定は入力ごとなので、長いターンの途中では切り替わりません。チェック時の出力は `python3 devin-auto-fusion.pyz usage` で診断できます。インストールした実体の確認には以下を使います。

```sh
python3 "$HOME/Library/Application Support/Devin Auto Fusion/devin-auto-fusion.pyz" usage
```

Lead は常に GPT-6.3 Astra XHigh で、通常速度を使います。Devin CLI 3000.18.13 の ACP が提示するペアのIDは `fusion-gpt-6-3-astra-high-sidekick-claude-sonnet-5-6-medium` と `fusion-gpt-6-3-astra-high-sidekick-swe-2-1-medium` でした。ペア設定後に `thought_level` が XHigh でなければ再設定し、設定応答を照合します。適合するモデルや検証済みの設定応答がない場合、プロンプト送信を中止します。初回送信の前は Desktop に初期モデルが表示される場合があります。手動のモデル選択も次の送信時にこのルールが適用されます。

応答ストリーム、承認要求と回答、ツール通知、キャンセルは中継します。送信前のキャンセルでは実行を止め、送信したプロンプトは自動再送しません。同じ会話での処理中の二重送信はエラーにし、別の会話は独立して処理します。

## 課金と制限

- GPT 分に ChatGPT を使うには、Devin で ChatGPT を連携し、`Use your ChatGPT plan` を有効にしてください。通常の Devin CLI の `/billing` で確認できます。プロキシはこの設定を変更しません。
- ChatGPT 側の残量や請求先は監視しません。ChatGPT を利用できない場合に Devin の利用枠や有料クレジットへ切り替わる場合があります。長い処理で利用枠を超えることもあるため、5% は課金上限を保証しません。
- `/usage` の出力形式は CLI 更新で変わることがあります。`usage` の結果が `PASS` でなければ、通常の CLI でログイン状態と `/usage` を確認してください。起動時の確認には自動で同意しません。
- `check` の合格は残量とモデル設定の確認です。実際の推論、請求先、Desktop の表示は確認していません。最初はテスト用の作業フォルダで小さな依頼を1件送り、表示された構成、応答、Devin の利用状況を確認してください。実行すると利用枠を消費する場合があります。
- 標準の Devin Local はそのまま併用できます。ワークスペースが Restricted Mode の場合はエージェントを利用できません。

## 登録解除

```sh
python3 devin-auto-fusion.pyz uninstall
```

自分が登録した項目と同じ内容の実行ファイルだけを削除します。レジストリのバックアップやロックファイルは残します。解除後はもう一度 `Reload ACP Connections` を実行してください。別バージョンへの入れ替えは旧版で登録解除してから新版を登録します。

## 開発とフィードバック

開発の本拠地は [GitLab](https://gitlab.com/kmats/devin-auto-fusion) です。バグ報告は [Issues](https://gitlab.com/kmats/devin-auto-fusion/-/issues)、変更提案は [Merge Requests](https://gitlab.com/kmats/devin-auto-fusion/-/merge_requests) で受け付けます。[GitHub](https://github.com/k-mats/devin-auto-fusion) には変更が自動で反映されます。詳しくは[開発ガイド](DEVELOPMENT.md)をご覧ください。

ソースのルートで以下を実行します。テストはローカルの偽の CLI と一時フォルダだけを使用し、外部への依頼や実際の Desktop 設定の書き換えは行いません。

```sh
python3 -B -m unittest discover -s tests -v
python3 -B build.py
python3 dist/devin-auto-fusion.pyz check
python3 dist/devin-auto-fusion.pyz install
```

- `app/bridge.py` が ACP の中継、設定応答の確認、キャンセル、実機チェックを担当します。
- `app/policy.py` がペア候補、残量しきい値、速度、推論強度を扱います。
- `app/quota.py` が別の擬似端末で残量を読み取ります。
- `app/desktop.py` がレジストリと実行ファイルを管理します。
- `tests/test_desktop.py` はレジストリに記録されたコマンドから実行ファイルを起動し、同じ会話で残量100%、5%、100%を模擬します。

## ライセンス

Devin Auto Fusion のコードとドキュメントには [MIT ライセンス](../../LICENSE) を適用します。コピーや実質的な部分を再配布する際は、著作権表示とライセンス文を含めてください。実行ファイルにも `LICENSE` を同梱しています。

Devin Desktop、Devin CLI および各社のサービスには、それぞれの利用条件が適用されます。

## 参照先

[Devin Desktop の ACP 設定](https://docs.devin.ai/desktop/acp) · [CLI 変更履歴](https://docs.devin.ai/cli/changelog/stable) · [ChatGPT 連携と請求](https://docs.devin.ai/admin/billing/chatgpt) · [ACP 設定変更の仕様](https://agentclientprotocol.com/protocol/session-config-options)
