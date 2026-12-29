# 编程助手：vRSI 技能与插件

[English](../coding-tools.md) · **简体中文** · [日本語](../ja/coding-tools.md) · [한국어](../ko/coding-tools.md) · [Español](../es/coding-tools.md) · [Deutsch](../de/coding-tools.md) · [Français](../fr/coding-tools.md)

开发者用编程助手把 vRSI 接入自己的循环时，不应该还要向助手解释这个库。vRSI 自带两个 **Agent Skill（技能）**：
`vrsi`（一个 `SKILL.md` 加三个参考文件）告诉助手怎样记录一个循环、必须遵守哪些规则、怎样用 `vrsi verify` 证明结果；
`vrsi-adapter`（一个 `SKILL.md`）告诉助手怎样用[适配器 SDK](adapter-sdk.md) 为一个框架编写、测试和打包适配器。
下面所有工具用的是同样的技能；`vrsi skill` 把两个技能都放到各工具读取的位置，由助手按请求选用。
不下载任何东西，也不发布任何东西：文件来自已安装的 `vrsi` 包本身。

## 不用技能：navigator.md

任何助手也可以只靠**一个 Markdown 文件** `navigator.md` 学会使用 vRSI，不需要插件、技能目录或框架。
它包含助手必须知道的内容：vRSI 做什么、不做什么；从哪里下载、怎样校验软件包；接入时的规则、最小的记录代码、
怎样证明结果；错误、调试输出和崩溃转储在哪里；怎样报告 bug 或安全问题；以及两个技能在哪里（用于查细节）。
它针对已安装的版本编写，随 `vrsi` 包一起发布：

```bash
vrsi skill navigator                       # writes ./navigator.md
vrsi skill navigator --to docs/navigator.md
```

然后让助手去读它，例如在 `AGENTS.md` 或 `CLAUDE.md` 里加一行："Before writing code that uses vRSI, read
navigator.md."（在编写使用 vRSI 的代码前，先读 navigator.md。）已被修改的副本不会被替换，除非加 `--force`。
`navigator.md` 和技能由同一组测试检查（其中的示例会运行，提到的每个命令和选项都存在，版本号与包一致）。

## 1. 安装技能

```bash
vrsi skill list                      # 列出工具及其目录
vrsi skill install claude-code       # 装到当前项目：.claude/skills/vrsi/ 和 .claude/skills/vrsi-adapter/
vrsi skill install codex --user      # 装到用户级：~/.agents/skills/vrsi/ 和 ~/.agents/skills/vrsi-adapter/
vrsi skill install --to DIR          # 装到任意技能目录：DIR/vrsi/ 和 DIR/vrsi-adapter/
```

| 工具 | `vrsi skill install` 的名称 | 项目内 | 用户级 | 插件 | 验证方式 |
|---|---|---|---|---|---|
| Codex | `codex` | `.agents/skills/` | `~/.agents/skills/` | 有 | Codex CLI 0.174.0 |
| Claude Code | `claude-code` | `.claude/skills/` | `~/.claude/skills/` | 有 | Claude Code 2.1.337 |
| WorkBuddy（CodeBuddy Code） | `workbuddy` | `.codebuddy/skills/` | `~/.codebuddy/skills/` | 有 | CodeBuddy Code 2.190.0 |
| opencode | `opencode` | `.opencode/skills/` | `~/.config/opencode/skills/` | 无 | opencode，`opencode debug skill` |
| VS Code（GitHub Copilot） | `vscode` | `.github/skills/` | `~/.copilot/skills/` | 无 | 仅依据文档 |
| Trae | `trae` | `.trae/skills/` | `~/.trae/skills/` | 无 | 仅依据文档 |
| Trae 中国版 | `trae-cn` | `.trae/skills/` | `~/.trae-cn/skills/` | 无 | 仅依据文档 |
| Antigravity | `antigravity` | `.agents/skills/` | `~/.gemini/config/skills/` | 无 | 仅依据文档 |
| Gemini CLI | `gemini` | `.gemini/skills/` | `~/.gemini/skills/` | 有 | Gemini CLI 0.73.0 |

“验证方式”一栏写的是 2026-12-09 该工具本身列出或安装了这个技能时的版本。“仅依据文档”表示目录取自该工具的
官方文档，没有实际运行该工具。

重复安装是安全的：内容相同会报告“未变化”。你改过的文件不会被覆盖，除非加 `--force`；同一目录里你自己的
其他文件不受影响。项目内的那份应当提交到项目仓库，这样所有参与的人都有这个技能。

## 2. 作为插件安装

有四个工具用自己的命令安装插件（Gemini CLI 称为扩展）。`vrsi skill plugin` 生成该命令需要的目录，并打印
安装命令：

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

| 工具 | 生成的文件 |
|---|---|
| Claude Code | `.claude-plugin/marketplace.json`、`plugins/vrsi/.claude-plugin/plugin.json`、`plugins/vrsi/skills/` |
| WorkBuddy | `.codebuddy-plugin/marketplace.json`、`plugins/vrsi/.codebuddy-plugin/plugin.json`、`plugins/vrsi/skills/` |
| Codex | `.agents/plugins/marketplace.json`、`plugins/vrsi/.codex-plugin/plugin.json`、`plugins/vrsi/skills/` |
| Gemini CLI | `gemini-extension.json`、`skills/` |

`skills/` 里是 `vrsi/` 和 `vrsi-adapter/`。同一个插件 `vrsi` 里只有这两个技能，别无他物：没有钩子、没有服务、没有会运行的代码。市场是一个名为 `vrsi-local` 的本地目录；
vRSI 没有上架任何公开市场或扩展商店。

opencode、VS Code、Trae 和 Antigravity 读取技能不需要插件：第 1 节就是全部集成。（opencode 的插件是
JavaScript 模块，VS Code 的扩展是打包的程序；读取技能都用不到。）

## 3. 技能告诉助手什么

`vrsi`，记录一个循环：

* 在循环旁边记录；绝不让 vRSI 返回的值改变循环的行为；保留循环自己的接受规则。
* 标签、原因、工具名、运行名里不写原始内容，不写个人数据。
* 传入每个样本的结果，如实标明数据划分，一个存储只有一个写入者，绝不提交存储目录。
* 不为 vRSI 增加网络代码、遥测或依赖。
* 改完之后：把循环跑一遍，运行 `vrsi verify`，并告诉用户哪些已记录、哪些没有。
* 复用模式和证据等级只在用户要求时使用。
* 循环与 vRSI 对不上时（候选等于基线、轮次、不用模型的提议）怎么办。

`vrsi-adapter`，编写适配器：

* 什么时候该写适配器，什么时候直接写记录调用就够了。
* 没有任何东西流回循环；适配器的失败绝不传到循环，所以开发时用 `strict=True`。
* `observes` 里只声明适配器真正看得到的环节；看不到的环节不写，也不猜。
* 用 `vrsi adapter new` 起步，通过回调、包装函数或读取文件接入，并对真实循环运行契约测试（`check_adapter`）；
  每项检查失败意味着什么。

技能里的示例由 `tests/skill/test_skill.py` 对着库实际运行，它提到的每条命令和每个选项都与命令行核对，
所以技能不会在无人察觉的情况下与代码脱节。

## 4. 局限

* 两个技能和 `navigator.md` 都只有英文，因为读它们的是助手，不是用户。
* 没有运行 WorkBuddy 的桌面应用。上面的目录是 CodeBuddy Code 的，即 WorkBuddy 文档所描述的命令行程序。
  如果你的 WorkBuddy 读取别的目录，请用 `--to`。
* 没有运行 VS Code、Trae 和 Antigravity；它们的目录来自各自的文档。Trae 国际版的用户级目录不在我们能读到的
  页面里，是按中国版推断的。
* 某个工具改了目录后，在 `vrsi` 更新之前它那一行就是错的；`--to` 始终可用。
* 含两个技能的插件已生成并由测试检查过文件；加入第二个技能之后没有在那四个工具里重新安装
  （目录结构即 `skills/` 下每个技能一个目录，与 2026-12-09 这些工具安装过的结构相同）。
* 记录编程助手的工具调用是另一回事：见[记录训练与工具调用](adapters.md)（目前只有 Claude Code）。

## 5. 资料来源（2026-12-09 查阅）

* Codex：<https://developers.openai.com/codex/skills>、<https://developers.openai.com/plugins/build/plugins>
* Claude Code：<https://code.claude.com/docs/en/plugins-reference>、<https://code.claude.com/docs/en/plugins/marketplace-reference>
* WorkBuddy / CodeBuddy Code：<https://www.workbuddy.ai/docs/cli/skills>、<https://www.workbuddy.ai/docs/cli/plugins-reference>、<https://www.workbuddy.ai/docs/cli/plugin-marketplaces>
* opencode：<https://opencode.ai/docs/skills>
* VS Code：<https://code.visualstudio.com/docs/agents/reference/agent-skills-reference>
* Trae：<https://docs.trae.cn/ide_skills>
* Antigravity：<https://antigravity.google/docs/skills>
* Gemini CLI：<https://geminicli.com/docs/cli/creating-skills/>、<https://geminicli.com/docs/extensions/reference/>
