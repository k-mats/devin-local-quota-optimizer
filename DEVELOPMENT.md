# 開発とバージョン管理

`main` でソース、テスト、ビルド手順、検証用スクリプトを管理します。`v1.0.0` は最初に配布した実行ファイルとソース ZIP を再生成できる時点です。Git 導入前の実装は最初のコミットにまとめました。

## 作業手順

このリポジトリのルートで実行します。テストはダミーの CLI と一時的な設定ディレクトリを使います。

```sh
python3 -B -m unittest discover -s tests -v
python3 -B build.py
git diff --check
git status --short
```

リリース時は `app/desktop.py` の `VERSION` とタグの番号を合わせます。ビルドした `dist/`、資格情報、個別の設定とログはコミット対象から外します。配布用のコードは `app/` で修正します。

## 検証用スクリプト

`probes/` は開発中に使った単体検証の記録です。配布物に含めず、実行時も読み込みません。実際のアカウントで実行するときは、開発用の検証スクリプトよりも同梱の `check` を優先してください。

| ファイル | 目的 |
| --- | --- |
| `probe_devin_fusion.py` | 同一の ACP セッションで Sidekick と Lead の推論強度を検証 |
| `probe_devin_usage.py` | Devin CLI の `/usage` から日次と週次の利用枠を取得 |
| `probe_devin_quota.py` | 初期案の CodexBar 連携を検証。自動認証の問題があり、配布版は Devin CLI を使用 |

## 履歴の持ち運び

バックアップはコミット済みのブランチとタグをまとめた Git bundle です。未コミットの変更は入りません。最初の2行をリポジトリのルートで実行すると新しいバックアップを作成し検証できます。最後の1行は別のディレクトリに復元するときに使います。

```sh
git bundle create ../devin-auto-fusion.bundle HEAD --branches --tags
git bundle verify ../devin-auto-fusion.bundle
git clone ../devin-auto-fusion.bundle ../devin-auto-fusion-restored
```

`git clone` でこのバックアップを使うと、復元先の `origin` がローカルの bundle ファイルを指します。ネットワークへの公開や継続的な同期は行われません。
