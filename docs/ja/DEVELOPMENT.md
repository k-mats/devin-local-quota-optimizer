# 開発とバージョン管理

[English](../../DEVELOPMENT.md) · 日本語 · [README](README.md)

[GitLab](https://gitlab.com/kmats/devin-local-quota-optimizer) で開発しています。[Issues](https://gitlab.com/kmats/devin-local-quota-optimizer/-/issues) と [Merge Requests](https://gitlab.com/kmats/devin-local-quota-optimizer/-/merge_requests) は GitLab で受け付け、ブランチとタグは [GitHub](https://github.com/k-mats/devin-local-quota-optimizer) に自動同期します。

`main` でソース、テスト、ビルド手順を管理します。`v1.0.0` は最初に配布した実行ファイルとソース ZIP を再生成できる時点です。Git 導入前の実装は最初のコミットにまとめました。

## 作業手順

このリポジトリのルートで実行します。テストはダミーの CLI と一時的な設定ディレクトリを使います。

```sh
python3 -B -m unittest discover -s tests -v
python3 -B build.py
git diff --check
git status --short
```

テストが `OK` で終了することを確認してください。

## ログイン済みの Devin CLI での動作確認

ビルド後、リポジトリのルートから実行します。どちらのコマンドもモデルにプロンプトを送りません。

| コマンド | 確認できること |
| --- | --- |
| `python3 dist/devin-local-quota-optimizer.pyz usage` | 日次・週次の残量と、その残量で選ばれる Sidekick を JSON で表示します。 |
| `python3 dist/devin-local-quota-optimizer.pyz check` | 残量を読み、1つの一時 ACP セッションで Sidekick を切り替えて元に戻し、各段階で Lead が XHigh で、表示候補が選んだ構成1件だけであることを確認します。 |

`check` が失敗した場合は `usage` を単独で実行すると、残量の読み取りと ACP の設定変更を切り分けられます。Desktop の設定やトラブル対応は [README](README.md) を参照してください。

## セッションの初期化とプロンプトの処理

1. `app/bridge.py` がセッション開始・再開時（`session/new`、`session/load`、`session/resume`）と各 `session/prompt` の転送直前に残量を確認します。確認中も ACP の応答を受け取れるように、処理を非同期タスクに分けています。同じ会話での二重送信は拒否し、別の会話は独立して処理します。
2. `app/quota.py` が別の擬似端末で `/usage` を実行し、日次と週次の残量を読み取ります。待ち時間の上限は20秒です。
3. `app/policy.py` が Sidekick を選び、その判定結果からモードを決めます。残量が不明なら SWE-2.1 を選択し、Smart の場合は Code に切り替えます。変更を確認できなければ送信を中止します。
4. 初期化時は確認済みの設定を Desktop に返します。プロンプトの送信時は必要に応じて表示を更新し、入力を一度だけ転送します。応答、ツールの通知、承認要求と回答、キャンセルを中継します。送信前にキャンセルされた入力は送らず、送信済みの入力は自動で再送しません。

登録と解除は `app/desktop.py` が担当します。`tests/test_desktop.py` は一時レジストリに登録したコマンドから実行ファイルを起動し、同じ会話で残量が100% → 5% → 100%と変わったときの動作を確認します。以下の2種類の推論強度の指定方法で、Sonnet → SWE → Sonnet と切り替わることを CLI 側が受け取ったモデル ID まで検証します。

## セッションのモード

Sonnet に `smart`、SWE に Code（`accept-edits` または候補にある `code`）を対応させます。切り替えるのは Smart と Code の間だけです。Ask、Plan、Bypass には切り替えず、これらのモードからも移動しません。手動で選択したかどうかは記録せず、毎回現在のモードを使います。Smart が選べなければ Code を維持します。Smart から Code への変更を確認できなければ送信を中止します。

変更が必要で、セッションが変更先を提示している場合にだけ `session/set_config_option` を送ります。応答でモード、Fusion ペア、速度、推論強度を検証します。モード単独の通知と旧形式の `session/set_mode` の成功応答も反映し、開始時の応答では `modes.currentModeId` と最終的な `configOptions` を揃えます。[ACP の設定変更の仕様](https://agentclientprotocol.com/protocol/session-config-options)も参照してください。

`tests/test_modes.py` では閾値、対象外のモード、手動変更、候補の欠落、通知の競合、キャンセルを検証します。`tests/test_desktop.py` では Smart → Code → Smart の切り替えを CLI 側と Desktop に返す表示の両方で確認します。`check` は各段階のモードを表示します。`mode=not advertised` の場合、CLI がモード設定を提示していないため、確認対象は Fusion のみです。

### モード表示の同期を検証する

Devin CLI 3000.18.13 は `session/new` の応答前に、初期値の Code を `config_option_update` と `current_mode_update` で通知することがあります。Desktop は応答を反映した後に先行通知を適用することがあります。v1.3.1 では開始処理中のセッションに限り、これらの設定通知の転送を抑え、検証済みの応答で初期モードを伝えます。load や resume で同じ ID を再利用する場合も対象です。他のセッションのモード変更はそのまま反映します。

実機では日次・週次ともに残量が 5% を超え、Smart が使える状態で Local の新規会話を開きます。Sonnet が表示されたらモード欄を確認し、短い返信だけを求めるメッセージを送信します。返信後も Smart であることを確認し、手動で Code を選んで再度送信します。表示が Smart に戻り、同じセッションの CLI 側のモードと一致することを確認します。この2回の送信では利用枠を消費することがあります。`check` はプロンプトを送らず、Desktop の表示は検証しません。

## エージェントのロゴ

インストーラーは [app/icon.svg](../../app/icon.svg) をデータ URI として ACP 登録の `icon` に埋め込みます。**App Settings → Agents** では単色のマスクとして描画されます。**Reload ACP Connections** の実行後に「Q」と残量計の針が見えることを確認してください。Desktop 3.18.13 のホームでは、表示名に「Devin」を含むか、対応機能に `cognition.ai/` で始まるキーを含む場合に Devin のロゴが優先されます。プロキシは対応機能をそのまま中継します。

## Desktop のモデル欄

CLI が返した全候補は `Session.options` に保持します。Desktop では `fusion-*` の ID が「Fusion」とまとめて表示されるため、`app/picker.py` は表示用 ID（`auto-sonnet-56` または `auto-swe-21`）を使い、現在の構成1件だけを返します。旧式の `models` 一覧や推論強度、速度などの項目は取り除き、モードなどの設定は残します。

起動時に Desktop が再送する古いモデル設定を除外し、管理対象の項目への変更要求はプロキシ内で処理します。表示内容が変わると `config_option_update` で通知します。セッション作成前の `session/options` には確認待ちの表示を返します。待機中に残量の監視は行いません。

`tests/test_picker.py` は初期化、会話の再開、古い選択の再送、設定通知、キャンセルを検証します。実機では信頼できるフォルダを Local で開き、**Devin Local Quota Optimizer** を選びます。モデル欄とメニュー内の候補1件がどちらも残量に合った構成を示すか、プロンプトを送らずに確認できます。

## Fusion のモデル ID

Devin CLI `3000.18.13` では、単体の `check` と Devin Desktop `3.18.13` で異なるモデル一覧が返りました。現在のセッションが提示した候補を使います。

| セッション | Sidekick | ACP のモデル ID |
| --- | --- | --- |
| Desktop | Sonnet 5.6 Medium | `fusion-gpt-6-3-astra-xhigh-sidekick-claude-sonnet-5-6-medium` |
| Desktop | SWE-2.1 Medium | `fusion-gpt-6-3-astra-xhigh-sidekick-swe-2-1-medium` |
| CLI の check | Sonnet 5.6 Medium | `fusion-gpt-6-3-astra-high-sidekick-claude-sonnet-5-6-medium` |
| CLI の check | SWE-2.1 Medium | `fusion-gpt-6-3-astra-high-sidekick-swe-2-1-medium` |

XHigh を指定した ID が候補にあれば優先します。独立した `thought_level` がある場合はその設定が優先されるため、必要に応じて `xhigh` に設定して応答を確認します。この項目がない場合は、選択結果の ID が XHigh を示し、かつ応答の候補一覧に含まれることを確認します。High の ID だけでは検証に合格しません。速度を選べる場合は通常速度に戻します。[ACP の設定変更の仕様](https://agentclientprotocol.com/protocol/session-config-options)も参照してください。

## 配布とリリース

- 配布用のコードは `app/` で修正します。ビルドした `dist/`、資格情報、個別の設定とログはコミット対象から外します。
- 使い方や開発手順を変更するときは、英語版と日本語版を一緒に更新してください。
- `dist/devin-local-quota-optimizer.pyz` にはアプリ本体と MIT ライセンスが入ります。`dist/devin-local-quota-optimizer-source.zip` にはソース、テスト、ビルドスクリプト、ライセンスと両言語のドキュメントが入ります。
- リリース時は `app/desktop.py` の `VERSION` とタグの番号を合わせます。たとえば `1.2.0` のタグは `v1.2.0` です。タグは GitLab にプッシュします。

## 履歴の持ち運び

バックアップはコミット済みのブランチとタグをまとめた Git bundle です。未コミットの変更は入りません。最初の2行をリポジトリのルートで実行すると新しいバックアップを作成し検証できます。最後の1行は別のディレクトリに復元するときに使います。

```sh
git bundle create ../devin-local-quota-optimizer.bundle HEAD --branches --tags
git bundle verify ../devin-local-quota-optimizer.bundle
git clone ../devin-local-quota-optimizer.bundle ../devin-local-quota-optimizer-restored
```

`git clone` でこのバックアップを使うと、復元先の `origin` がローカルの bundle ファイルを指します。ネットワークへの公開や継続的な同期は行われません。
