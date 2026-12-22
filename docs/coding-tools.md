# Coding assistants: the vRSI skills and plugins

**English** · [简体中文](zh-CN/coding-tools.md) · [日本語](ja/coding-tools.md) · [한국어](ko/coding-tools.md) · [Español](es/coding-tools.md) · [Deutsch](de/coding-tools.md) · [Français](fr/coding-tools.md)

A developer who adds vRSI to a loop with a coding assistant should not have to explain the library to it. vRSI
ships two **Agent Skills**. `vrsi` (a `SKILL.md` with three reference files) tells the assistant how to record a
loop, which rules it must keep, and how to prove the result with `vrsi verify`. `vrsi-adapter` (one `SKILL.md`)
tells it how to write, test and package an adapter for a framework with the [adapter SDK](adapter-sdk.md). The same
skills serve every tool below; `vrsi skill` puts both where each tool reads them, and the assistant picks the one
that fits the request. Nothing is downloaded and nothing is published: the files come out of the installed `vrsi`
package.

## No skills needed: navigator.md

Any assistant can also learn vRSI from **one Markdown file**, `navigator.md`, without a plugin, a skills directory
or a framework. It holds what the assistant must know: what vRSI does and does not do, where to download it and
how to check a package, the rules of an integration, the minimal recording code, how to prove the result, where
errors, debug output and crash dumps go, how to report a bug or a security problem, and where the two skills are
for the details. It is written for the installed version and ships inside the `vrsi` package:

```bash
vrsi skill navigator                       # writes ./navigator.md
vrsi skill navigator --to docs/navigator.md
```

Then point the assistant to it, for example with one line in `AGENTS.md` or `CLAUDE.md`: "Before writing code that
uses vRSI, read navigator.md." An edited copy is not replaced unless `--force` is given. `navigator.md` is checked by
the same tests as the skills (its example runs, every command and option it names exists, its version is the
package's).

## 1. Install the skills

```bash
vrsi skill list                      # the tools and their directories
vrsi skill install claude-code       # into the current project: .claude/skills/vrsi/ and .claude/skills/vrsi-adapter/
vrsi skill install codex --user      # for the user: ~/.agents/skills/vrsi/ and ~/.agents/skills/vrsi-adapter/
vrsi skill install --to DIR          # into any skills directory: DIR/vrsi/ and DIR/vrsi-adapter/
```

| tool | `vrsi skill install` name | in a project | for the user | plugin | checked with |
|---|---|---|---|---|---|
| Codex | `codex` | `.agents/skills/` | `~/.agents/skills/` | yes | Codex CLI 0.174.0 |
| Claude Code | `claude-code` | `.claude/skills/` | `~/.claude/skills/` | yes | Claude Code 2.1.337 |
| WorkBuddy (CodeBuddy Code) | `workbuddy` | `.codebuddy/skills/` | `~/.codebuddy/skills/` | yes | CodeBuddy Code 2.190.0 |
| opencode | `opencode` | `.opencode/skills/` | `~/.config/opencode/skills/` | no | opencode, `opencode debug skill` |
| VS Code (GitHub Copilot) | `vscode` | `.github/skills/` | `~/.copilot/skills/` | no | documentation only |
| Trae | `trae` | `.trae/skills/` | `~/.trae/skills/` | no | documentation only |
| Trae, China edition | `trae-cn` | `.trae/skills/` | `~/.trae-cn/skills/` | no | documentation only |
| Antigravity | `antigravity` | `.agents/skills/` | `~/.gemini/config/skills/` | no | documentation only |
| Gemini CLI | `gemini` | `.gemini/skills/` | `~/.gemini/skills/` | yes | Gemini CLI 0.73.0 |

"Checked with" names the version in which the tool itself listed or installed the skill on 2026-12-09.
"Documentation only" means the directory is the one the tool's documentation gives; the tool was not run.

Installing again is safe: an identical copy is reported as unchanged. A file you edited is never replaced unless
you pass `--force`, and files of your own in the same directory are left alone. A project copy belongs in the
project's repository, so everyone who works on it gets the skill.

## 2. Install as a plugin

Four tools install plugins (Gemini CLI calls them extensions) with a command of their own. `vrsi skill plugin`
writes the directory that command takes and prints the commands:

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

| tool | files written |
|---|---|
| Claude Code | `.claude-plugin/marketplace.json`, `plugins/vrsi/.claude-plugin/plugin.json`, `plugins/vrsi/skills/` |
| WorkBuddy | `.codebuddy-plugin/marketplace.json`, `plugins/vrsi/.codebuddy-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Codex | `.agents/plugins/marketplace.json`, `plugins/vrsi/.codex-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Gemini CLI | `gemini-extension.json`, `skills/` |

`skills/` holds `vrsi/` and `vrsi-adapter/`. The one plugin `vrsi` holds both skills and nothing else: no hook, no
server, no code that runs. The marketplace is a local
directory named `vrsi-local`; vRSI is in no public marketplace or extension gallery.

opencode, VS Code, Trae and Antigravity need no plugin for a skill: section 1 is the whole integration. (An
opencode plugin is a JavaScript module and a VS Code extension is a packaged program; neither is needed to read a
skill.)

## 3. What the skills tell the assistant

`vrsi`, recording a loop:

* Record beside the loop; never let a value from vRSI change what the loop does; keep the loop's own accept rule.
* No raw content and no personal data in labels, reasons, tool names or run names.
* Pass the result of every item, name the split truthfully, one writer per store, never commit a store.
* Add no network code, telemetry or dependency for vRSI.
* After the change: run the loop once, run `vrsi verify`, and tell the user what is recorded and what is not.
* Reuse mode and evidence levels only when the user asks.
* Where a loop and vRSI do not fit (a candidate equal to its base, rounds, proposing without a model): what to do.

`vrsi-adapter`, writing an adapter:

* When an adapter is the right form and when plain recording calls are enough.
* Nothing flows back into the loop; a failure of the adapter never reaches the loop, so it is developed with
  `strict=True`.
* Declare in `observes` only what the adapter can really see; a stage it cannot see is left out, not guessed.
* Start with `vrsi adapter new`, connect by callback, by wrapping a function or by reading files, and run the
  contract test (`check_adapter`) against the real loop; what each failing check means.

The examples in the skills are run by `tests/skill/test_skill.py` against the library, and every command and
option they name is checked against the command line, so a skill cannot drift from the code unnoticed.

## 4. Limits

* The skills and `navigator.md` are written in English only, because the assistant reads them, not the user.
* WorkBuddy's desktop application was not run. The directories above are those of CodeBuddy Code, the command-line
  program WorkBuddy's documentation describes. If your WorkBuddy reads another directory, use `--to`.
* VS Code, Trae and Antigravity were not run; their directories come from their documentation. Trae's
  user directory outside China is not in the page we could read and is inferred from the China edition's.
* A tool that changes its directory makes its row wrong until `vrsi` is updated; `--to` always works.
* The plugins with two skills were written and their files checked by the tests; they were not installed again in
  the four tools after the second skill was added (the layout, one directory per skill under `skills/`, is the one
  those tools installed on 2026-12-09).
* Recording the tool calls of a coding assistant is a different thing: see [Recording training and tool
  calls](adapters.md) (Claude Code only).

## 5. Sources (read 2026-12-09)

* Codex: <https://developers.openai.com/codex/skills>, <https://developers.openai.com/plugins/build/plugins>
* Claude Code: <https://code.claude.com/docs/en/plugins-reference>, <https://code.claude.com/docs/en/plugins/marketplace-reference>
* WorkBuddy / CodeBuddy Code: <https://www.workbuddy.ai/docs/cli/skills>, <https://www.workbuddy.ai/docs/cli/plugins-reference>, <https://www.workbuddy.ai/docs/cli/plugin-marketplaces>
* opencode: <https://opencode.ai/docs/skills>
* VS Code: <https://code.visualstudio.com/docs/agents/reference/agent-skills-reference>
* Trae: <https://docs.trae.cn/ide_skills>
* Antigravity: <https://antigravity.google/docs/skills>
* Gemini CLI: <https://geminicli.com/docs/cli/creating-skills/>, <https://geminicli.com/docs/extensions/reference/>
