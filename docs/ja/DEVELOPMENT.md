# 開発とバージョン管理

[English](../../DEVELOPMENT.md) · 日本語 · [README](README.md)

[GitLab](https://gitlab.com/kmats/devin-auto-fusion) で開発しています。[Issues](https://gitlab.com/kmats/devin-auto-fusion/-/issues) と [Merge Requests](https://gitlab.com/kmats/devin-auto-fusion/-/merge_requests) は GitLab で受け付け、ブランチとタグは [GitHub](https://github.com/k-mats/devin-auto-fusion) に自動同期します。

`main` でソース、テスト、ビルド手順、検証用スクリプトを管理します。`v1.0.0` は最初に配布した実行ファイルとソース ZIP を再生成できる時点です。Git 導入前の実装は最初のコミットにまとめました。

## 作業手順

このリポジトリのルートで実行します。テストはダミーの CLI と一時的な設定ディレクトリを使います。

```sh
python3 -B -m unittest discover -s tests -v
python3 -B build.py
git diff --check
git status --short
```

テストが `OK` で終了することを確認してください。実際の CLI で検証する場合は `python3 dist/devin-auto-fusion.pyz check` を実行します。検証用の新規セッションで両方のペアを切り替えます。モデルへのプロンプトは送信しません。

## プロンプトの処理

1. `app/bridge.py` が ACP の `session/prompt` を受け取ります。同じ会話での二重送信は拒否し、別の会話は独立して処理します。
2. `app/quota.py` が別の擬似端末で `/usage` を実行し、日次と週次の残量を読み取ります。待ち時間の上限は20秒です。
3. `app/policy.py` が Sidekick を選び、ACP が返した設定を検証します。残量が不明なら SWE-2.1 を選択し、設定を確認できなければ送信を中止します。
4. プロンプトを一度だけ転送し、応答、ツールの通知、承認要求と回答、キャンセルを中継します。送信前にキャンセルされた入力は送らず、送信済みの入力は自動で再送しません。

登録と解除は `app/desktop.py` が担当します。`tests/test_desktop.py` は一時レジストリに登録したコマンドから実行ファイルを起動し、同じ会話で残量が100% → 5% → 100%と変わったときの動作を確認します。

## Fusion のモデル ID

Devin CLI `3000.18.13` で確認したペアの ID は[日本語の README](README.md#選択ルール) に記載しています。ID に含まれる `high` はペア選択時の値です。選択後に Lead の `thought_level` を必要に応じて `xhigh` に設定します。速度を選べる場合は通常速度に戻し、設定応答を検証します。

## 検証用スクリプト

`probes/` は開発中に使った単体検証の記録です。配布物に含めず、実行時も読み込みません。実際のアカウントで実行するときは、開発用の検証スクリプトよりも同梱の `check` を優先してください。

| ファイル | 目的 |
| --- | --- |
| `probe_devin_fusion.py` | 同一の ACP セッションで Sidekick と Lead の推論強度を検証 |
| `probe_devin_usage.py` | Devin CLI の `/usage` から日次と週次の利用枠を取得 |
| `probe_devin_quota.py` | 初期案の CodexBar 連携を検証。自動認証の問題があり、配布版は Devin CLI を使用 |

## 配布とリリース

- 配布用のコードは `app/` で修正します。ビルドした `dist/`、資格情報、個別の設定とログはコミット対象から外します。
- 使い方や開発手順を変更するときは、英語版と日本語版を一緒に更新してください。
- `dist/devin-auto-fusion.pyz` にはアプリ本体と MIT ライセンスが入ります。`dist/devin-auto-fusion-source.zip` にはソース、テスト、ビルドスクリプト、ライセンスと両言語のドキュメントが入ります。
- リリース時は `app/desktop.py` の `VERSION` とタグの番号を合わせます。たとえば `1.0.1` のタグは `v1.0.1` です。タグは GitLab にプッシュします。

## 履歴の持ち運び

バックアップはコミット済みのブランチとタグをまとめた Git bundle です。未コミットの変更は入りません。最初の2行をリポジトリのルートで実行すると新しいバックアップを作成し検証できます。最後の1行は別のディレクトリに復元するときに使います。

```sh
git bundle create ../devin-auto-fusion.bundle HEAD --branches --tags
git bundle verify ../devin-auto-fusion.bundle
git clone ../devin-auto-fusion.bundle ../devin-auto-fusion-restored
```

`git clone` でこのバックアップを使うと、復元先の `origin` がローカルの bundle ファイルを指します。ネットワークへの公開や継続的な同期は行われません。
