# リリース手順（メンテナー向け）

[English](../releasing.md) · [简体中文](../zh-CN/releasing.md) · **日本語** · [한국어](../ko/releasing.md) · [Español](../es/releasing.md) · [Deutsch](../de/releasing.md) · [Français](../fr/releasing.md)

> **自動的に公開されるものは何もありません。** PyPI または npm への公開はコードを公開状態にし、取り消せません（PyPI の
> バージョン番号は二度と再利用できません）。すべてのリリースに、メンテナーによる明示的な決定が必要です。

## チェックリスト

1. `main` ですべての CI ジョブが成功していること。[test-environment.md](test-environment.md) にあるエッジデバイスの手動確認が済んでいること。
2. `scripts/test-matrix.sh` がローカルで通ること。`python scripts/make_conformance.py && git diff --exit-code conformance/`。
3. `src/vrsi/_version.py`、`npm/package.json`、**および** `packages/vrsi-center`（`_version.py` と、その
   `pyproject.toml` の `vrsi==` の行）のバージョンを上げる。すべて一致していなければなりません（npm はプレリリースを独自の
   書き方で表します。Python の `0.1.0a1` は `npm/package.json` では `0.1.0-alpha.1` です。テストと Release ワークフローが
   これを確認します）。`CHANGELOG.md` の "Unreleased" を、日付を付けて新しいバージョンへ移す。日本語、韓国語、スペイン語、
   ドイツ語、フランス語のドキュメントを英語のページに合わせて最新にする（リリースの間は英語と簡体字中国語だけを最新に
   保ちます。[engineering.md](engineering.md) を参照）。コードブロックはすべての言語で同一のままにする。製品カード
   （[spec-card.md](spec-card.md)）に新しいバージョンと日付を書き、数値を測り直す（`python tools/audit/footprint.py`）。`src/vrsi/skill/navigator.md` でバージョンを示す 2 か所にも新しいバージョンを書く（テストが両方を確認します）。
4. ビルドして確認する:
   ```bash
   python -m build && python -m build --outdir dist packages/vrsi-center && python -m twine check dist/*
   (cd npm && npm pack --dry-run)
   ```
5. タグを付ける: `git tag -s v0.1.0a1 -m "vRSI 0.1.0a1" && git push origin v0.1.0a1`。
6. **Release** ワークフローを、タグを指定して手動で実行する（Actions → Release → Run workflow）。sdist、wheel、npm の
   tarball をビルドし、SBOM とチェックサムを生成し、ワークフローの成果物としてアップロードします。公開ジョブは、
   `publish` 入力が `true` で、**かつ** メンテナーが保護された `pypi` / `npm` 環境を承認した場合にのみ実行されます。

## 一度だけ行う設定（メンテナーが公開を決めたとき）

* **PyPI**: `gausstang/vRSI`、ワークフロー `release.yml`、環境 `pypi` に対する
  [Trusted Publisher](https://docs.pypi.org/trusted-publishers/) を付けてプロジェクトを作成します。API トークンは GitHub に保存されません。
* **npm**: パッケージ `@vrsi/vrsi` に対して、同じリポジトリとワークフローで npm の trusted publishing を設定するか、`npm` 環境の
  `NPM_TOKEN` シークレットとして自動化トークンを追加します。公開には `--provenance` を使います。
* リポジトリの設定で、"Required reviewers" をメンテナーに設定した環境 `pypi` と `npm` を作成します。
* 先に TestPyPI で試します（`repository-url: https://test.pypi.org/legacy/`）。

npm の provenance と PyPI の attestation は、公開の時点でソースリポジトリが公開されていることを要求します。最初のリリースの
前に、リポジトリの公開範囲を決めてください。

## 変更監査、一覧、署名

顧客は署名付きの一覧に照らしてパッケージを確認します ([verify-package.md](verify-package.md))。

* ビルド前: `python tools/change_audit/change_audit.py check --release` が通ること ([engineering.md](engineering.md))。
* ビルド後: `python tools/release/make_release.py manifest dist` が `dist/vrsi-<version>.manifest.json` を書きます。Release ワークフローも同じことをします。
* 保守者自身のマシンで: `python tools/release/make_release.py sign dist/vrsi-<version>.manifest.json vrsi-release.key` が `.sig` ファイルを書きます。一覧に変更監査の問題があると拒否します。一覧と `.sig` ファイルをパッケージと一緒に渡します。
* 一度だけ: `python tools/release/make_release.py keygen vrsi-release.key vrsi-release.pub` がリリース鍵を作ります (`vrsi[crypto]` が必要)。`vrsi-release.key` とそのパスフレーズはオフラインで保管してバックアップを取り、リポジトリにも CI にも決して置きません。`vrsi-release.pub` とその指紋を少なくとも 2 か所で公開します。鍵を失ったり漏らしたりした場合は、新しい鍵を作り、すべての顧客に知らせます。
