# コーディングアシスタント：vRSI のスキルとプラグイン

[English](../coding-tools.md) · [简体中文](../zh-CN/coding-tools.md) · **日本語** · [한국어](../ko/coding-tools.md) · [Español](../es/coding-tools.md) · [Deutsch](../de/coding-tools.md) · [Français](../fr/coding-tools.md)

コーディングアシスタントを使って vRSI をループに組み込む開発者が、アシスタントにライブラリを説明しなければならないようでは
困ります。vRSI には 2 つの **Agent Skill** が同梱されています。`vrsi`（1 つの `SKILL.md` と 3 つの参照ファイル）は、
ループの記録方法、守るべきルール、`vrsi verify` で結果を証明する方法をアシスタントに伝えます。`vrsi-adapter`（1 つの
`SKILL.md`）は、[アダプター SDK](adapter-sdk.md) でフレームワーク向けのアダプターを書き、テストし、パッケージにする方法を
伝えます。下のすべてのツールで同じスキルを使います。`vrsi skill` は両方を各ツールが読む場所に置き、アシスタントが依頼に
合うほうを選びます。何もダウンロードせず、何も公開しません。ファイルはインストール済みの `vrsi` パッケージから取り出されます。

## スキルなしで：navigator.md

どのアシスタントも、プラグインもスキルのディレクトリもフレームワークもなしに、**1 つの Markdown ファイル**
`navigator.md` から vRSI を学べます。そこにはアシスタントが知るべきことが書かれています。vRSI がすること、しないこと、
どこからダウンロードしパッケージをどう確認するか、統合の規則、最小限の記録コード、結果の示し方、エラー・デバッグ出力・
クラッシュダンプの行き先、バグやセキュリティの問題の報告の仕方、詳しくは 2 つのスキルがどこにあるか。インストール済みの
バージョン向けに書かれ、`vrsi` パッケージに同梱されています。

```bash
vrsi skill navigator                       # writes ./navigator.md
vrsi skill navigator --to docs/navigator.md
```

あとはアシスタントにそれを読むよう伝えます。たとえば `AGENTS.md` や `CLAUDE.md` に 1 行：「Before writing code that
uses vRSI, read navigator.md.」。編集したコピーは `--force` を付けない限り置き換えません。`navigator.md` はスキルと同じ
テストで確認されます（例が動くこと、挙げたコマンドとオプションがすべて存在すること、バージョンがパッケージのものであること）。

## 1. スキルをインストールする

```bash
vrsi skill list                      # the tools and their directories
vrsi skill install claude-code       # into the current project: .claude/skills/vrsi/ and .claude/skills/vrsi-adapter/
vrsi skill install codex --user      # for the user: ~/.agents/skills/vrsi/ and ~/.agents/skills/vrsi-adapter/
vrsi skill install --to DIR          # into any skills directory: DIR/vrsi/ and DIR/vrsi-adapter/
```

| ツール | `vrsi skill install` の名前 | プロジェクト内 | ユーザー用 | プラグイン | 確認に使ったもの |
|---|---|---|---|---|---|
| Codex | `codex` | `.agents/skills/` | `~/.agents/skills/` | あり | Codex CLI 0.174.0 |
| Claude Code | `claude-code` | `.claude/skills/` | `~/.claude/skills/` | あり | Claude Code 2.1.337 |
| WorkBuddy (CodeBuddy Code) | `workbuddy` | `.codebuddy/skills/` | `~/.codebuddy/skills/` | あり | CodeBuddy Code 2.190.0 |
| opencode | `opencode` | `.opencode/skills/` | `~/.config/opencode/skills/` | なし | opencode, `opencode debug skill` |
| VS Code (GitHub Copilot) | `vscode` | `.github/skills/` | `~/.copilot/skills/` | なし | ドキュメントのみ |
| Trae | `trae` | `.trae/skills/` | `~/.trae/skills/` | なし | ドキュメントのみ |
| Trae（中国版） | `trae-cn` | `.trae/skills/` | `~/.trae-cn/skills/` | なし | ドキュメントのみ |
| Antigravity | `antigravity` | `.agents/skills/` | `~/.gemini/config/skills/` | なし | ドキュメントのみ |
| Gemini CLI | `gemini` | `.gemini/skills/` | `~/.gemini/skills/` | あり | Gemini CLI 0.73.0 |

「確認に使ったもの」は、2026-12-09 にそのツール自身がスキルを一覧表示またはインストールしたバージョンです。
「ドキュメントのみ」は、ディレクトリがそのツールのドキュメントに書かれているものであり、ツール自体は実行していないという
意味です。

もう一度インストールしても安全です。同一のコピーは変更なしと報告されます。自分で編集したファイルは `--force` を
付けない限り置き換えられず、同じディレクトリにある自分のファイルには触れません。プロジェクト用のコピーはプロジェクトの
リポジトリに入れてください。そこで作業する全員がスキルを使えるようになります。

## 2. プラグインとしてインストールする

4 つのツールは、独自のコマンドでプラグイン（Gemini CLI では拡張機能と呼びます）をインストールします。`vrsi skill plugin` は
そのコマンドが受け取るディレクトリを書き出し、実行するコマンドを表示します：

```bash
vrsi skill plugin claude-code ./vrsi-plugin
#   claude plugin marketplace add /abs/path/vrsi-plugin
#   claude plugin install vrsi@vrsi-local

vrsi skill plugin codex ./vrsi-plugin
#   codex plugin marketplace add /abs/path/vrsi-plugin
#   codex plugin add vrsi@vrsi-local

vrsi skill plugin workbuddy ./vrsi-plugin
#   codebuddy plugin marketplace add /abs/path/vrsi-plugin
#   codebuddy plugin install vrsi@vrsi-local

vrsi skill plugin gemini ./vrsi-extension
#   gemini extensions install /abs/path/vrsi-extension
```

| ツール | 書き出すファイル |
|---|---|
| Claude Code | `.claude-plugin/marketplace.json`, `plugins/vrsi/.claude-plugin/plugin.json`, `plugins/vrsi/skills/` |
| WorkBuddy | `.codebuddy-plugin/marketplace.json`, `plugins/vrsi/.codebuddy-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Codex | `.agents/plugins/marketplace.json`, `plugins/vrsi/.codex-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Gemini CLI | `gemini-extension.json`, `skills/` |

`skills/` には `vrsi/` と `vrsi-adapter/` が入ります。1 つのプラグイン `vrsi` が両方のスキルを含み、それ以外は何も
含みません。フックも、サーバーも、実行されるコードもありません。マーケットプレイスは `vrsi-local` という名前のローカル
ディレクトリです。vRSI は公開のマーケットプレイスにも拡張機能ギャラリーにも登録されていません。

opencode、VS Code、Trae、Antigravity は、スキルのためにプラグインを必要としません。1 節がインテグレーションのすべてです。
（opencode のプラグインは JavaScript モジュール、VS Code の拡張機能はパッケージ化されたプログラムで、どちらもスキルを
読むためには不要です。）

## 3. スキルがアシスタントに伝えること

`vrsi`（ループの記録）：

* ループの横で記録する。vRSI から得た値でループの動作を変えない。ループ自身の受理ルールを保つ。
* ラベル、理由、ツール名、実行名に、生のコンテンツや個人データを入れない。
* すべてのアイテムの結果を渡す。分割を正直に名付ける。ストア 1 つにつき書き込み側は 1 つ。ストアをコミットしない。
* vRSI のためにネットワークコード、テレメトリ、依存関係を追加しない。
* 変更の後：ループを 1 回実行し、`vrsi verify` を実行し、何が記録され何が記録されないかをユーザーに伝える。
* 再利用モードとエビデンスレベルは、ユーザーが求めたときだけ。
* ループと vRSI が合わないところ（ベースと同じ候補、ラウンド、モデルを使わない提案）でどうするか。

`vrsi-adapter`（アダプターの作成）：

* どんなときにアダプターが適切な形で、どんなときに単純な記録呼び出しで足りるか。
* ループには何も戻さない。アダプターの失敗は決してループに届かないので、開発は `strict=True` で行う。
* `observes` には、アダプターが実際に見えるものだけを宣言する。見えないステージは推測せず、省く。
* `vrsi adapter new` から始め、コールバック、関数のラップ、ファイルの読み取りのいずれかで接続し、実際のループに対して
  契約テスト（`check_adapter`）を実行する。失敗した各チェックが何を意味するか。

スキル内の例は `tests/skill/test_skill.py` がライブラリに対して実行し、そこに出てくるすべてのコマンドとオプションは
コマンドラインと照合されます。そのため、スキルが気付かれないままコードからずれることはありません。

## 4. 制限

* スキルと `navigator.md` は英語だけで書かれています。読むのはユーザーではなくアシスタントだからです。
* WorkBuddy のデスクトップアプリは実行していません。上のディレクトリは、WorkBuddy のドキュメントが説明する
  コマンドラインプログラム CodeBuddy Code のものです。お使いの WorkBuddy が別のディレクトリを読む場合は `--to` を
  使ってください。
* VS Code、Trae、Antigravity は実行していません。ディレクトリはそれぞれのドキュメントによるものです。中国以外での
  Trae のユーザーディレクトリは、私たちが読めたページには載っておらず、中国版のものから推定しています。
* ツールがディレクトリを変更すると、`vrsi` が更新されるまでその行は誤りになります。`--to` は常に使えます。
* 2 つのスキルを含むプラグインは書き出され、そのファイルはテストで確認されています。2 つ目のスキルを追加した後、
  4 つのツールに改めてインストールはしていません（`skills/` の下にスキルごとに 1 ディレクトリという構成は、これらの
  ツールが 2026-12-09 にインストールしたものと同じです）。
* コーディングアシスタントのツール呼び出しを記録するのは別の話です。[学習とツール呼び出しの記録](adapters.md) を
  参照してください（Claude Code のみ）。

## 5. 出典（2026-12-09 に参照）

* Codex: <https://developers.openai.com/codex/skills>, <https://developers.openai.com/plugins/build/plugins>
* Claude Code: <https://code.claude.com/docs/en/plugins-reference>, <https://code.claude.com/docs/en/plugins/marketplace-reference>
* WorkBuddy / CodeBuddy Code: <https://www.workbuddy.ai/docs/cli/skills>, <https://www.workbuddy.ai/docs/cli/plugins-reference>, <https://www.workbuddy.ai/docs/cli/plugin-marketplaces>
* opencode: <https://opencode.ai/docs/skills>
* VS Code: <https://code.visualstudio.com/docs/agents/reference/agent-skills-reference>
* Trae: <https://docs.trae.cn/ide_skills>
* Antigravity: <https://antigravity.google/docs/skills>
* Gemini CLI: <https://geminicli.com/docs/cli/creating-skills/>, <https://geminicli.com/docs/extensions/reference/>
