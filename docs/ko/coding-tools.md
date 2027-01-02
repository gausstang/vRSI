# 코딩 어시스턴트: vRSI 스킬과 플러그인

[English](../coding-tools.md) · [简体中文](../zh-CN/coding-tools.md) · [日本語](../ja/coding-tools.md) · **한국어** · [Español](../es/coding-tools.md) · [Deutsch](../de/coding-tools.md) · [Français](../fr/coding-tools.md)

코딩 어시스턴트로 vRSI를 루프에 넣는 개발자가 어시스턴트에게 라이브러리를 설명해야 해서는 안 됩니다. vRSI에는 두 개의
**Agent Skill**이 들어 있습니다. `vrsi`(`SKILL.md` 하나와 참조 파일 세 개)는 루프를 기록하는 방법, 지켜야 할 규칙,
`vrsi verify`로 결과를 증명하는 방법을 어시스턴트에게 알려 줍니다. `vrsi-adapter`(`SKILL.md` 하나)는
[어댑터 SDK](adapter-sdk.md)로 프레임워크용 어댑터를 작성하고, 테스트하고, 패키지로 만드는 방법을 알려 줍니다. 아래의
모든 도구가 같은 스킬을 씁니다. `vrsi skill`은 둘 다 각 도구가 읽는 위치에 두고, 어시스턴트가 요청에 맞는 쪽을 고릅니다.
아무것도 내려받지 않고 아무것도 게시하지 않습니다. 파일은 설치된 `vrsi` 패키지에서 나옵니다.

## 스킬 없이: navigator.md

어떤 어시스턴트든 플러그인, 스킬 디렉터리, 프레임워크 없이 **Markdown 파일 하나**, `navigator.md`로 vRSI를 배울 수
있습니다. 여기에는 어시스턴트가 알아야 할 것이 들어 있습니다: vRSI가 하는 일과 하지 않는 일, 어디서 내려받고 패키지를
어떻게 확인하는지, 통합 규칙, 최소 기록 코드, 결과를 증명하는 법, 오류·디버그 출력·크래시 덤프가 가는 곳, 버그나 보안
문제를 알리는 법, 자세한 내용을 담은 두 스킬의 위치. 설치된 버전에 맞춰 쓰였고 `vrsi` 패키지 안에 들어 있습니다:

```bash
vrsi skill navigator                       # writes ./navigator.md
vrsi skill navigator --to docs/navigator.md
```

그런 다음 어시스턴트가 그것을 읽게 하세요. 예를 들어 `AGENTS.md`나 `CLAUDE.md`에 한 줄: "Before writing code that uses
vRSI, read navigator.md." 편집한 사본은 `--force`를 주지 않으면 바꾸지 않습니다. `navigator.md`는 스킬과 같은 테스트로
확인합니다(예제가 실행되고, 언급한 모든 명령과 옵션이 존재하고, 버전이 패키지의 버전임).

## 1. 스킬 설치

```bash
vrsi skill list                      # the tools and their directories
vrsi skill install claude-code       # into the current project: .claude/skills/vrsi/ and .claude/skills/vrsi-adapter/
vrsi skill install codex --user      # for the user: ~/.agents/skills/vrsi/ and ~/.agents/skills/vrsi-adapter/
vrsi skill install --to DIR          # into any skills directory: DIR/vrsi/ and DIR/vrsi-adapter/
```

| 도구 | `vrsi skill install` 이름 | 프로젝트 안 | 사용자용 | 플러그인 | 확인에 쓴 것 |
|---|---|---|---|---|---|
| Codex | `codex` | `.agents/skills/` | `~/.agents/skills/` | 있음 | Codex CLI 0.174.0 |
| Claude Code | `claude-code` | `.claude/skills/` | `~/.claude/skills/` | 있음 | Claude Code 2.1.337 |
| WorkBuddy (CodeBuddy Code) | `workbuddy` | `.codebuddy/skills/` | `~/.codebuddy/skills/` | 있음 | CodeBuddy Code 2.190.0 |
| opencode | `opencode` | `.opencode/skills/` | `~/.config/opencode/skills/` | 없음 | opencode, `opencode debug skill` |
| VS Code (GitHub Copilot) | `vscode` | `.github/skills/` | `~/.copilot/skills/` | 없음 | 문서만 확인 |
| Trae | `trae` | `.trae/skills/` | `~/.trae/skills/` | 없음 | 문서만 확인 |
| Trae(중국판) | `trae-cn` | `.trae/skills/` | `~/.trae-cn/skills/` | 없음 | 문서만 확인 |
| Antigravity | `antigravity` | `.agents/skills/` | `~/.gemini/config/skills/` | 없음 | 문서만 확인 |
| Gemini CLI | `gemini` | `.gemini/skills/` | `~/.gemini/skills/` | 있음 | Gemini CLI 0.73.0 |

"확인에 쓴 것"은 2026-12-09에 그 도구 자체가 스킬을 나열하거나 설치한 버전입니다. "문서만 확인"은 디렉터리가 그 도구의
문서에 나온 것이며 도구는 실행하지 않았다는 뜻입니다.

다시 설치해도 안전합니다. 동일한 사본은 변경 없음으로 보고됩니다. 직접 편집한 파일은 `--force`를 주지 않는 한 절대
바뀌지 않으며, 같은 디렉터리에 있는 내 파일은 건드리지 않습니다. 프로젝트용 사본은 프로젝트의 저장소에 넣으세요. 그러면
거기서 일하는 모두가 스킬을 받습니다.

## 2. 플러그인으로 설치

네 개의 도구는 자체 명령으로 플러그인(Gemini CLI는 확장이라고 부릅니다)을 설치합니다. `vrsi skill plugin`은 그 명령이
받는 디렉터리를 쓰고 실행할 명령을 출력합니다:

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

| 도구 | 기록되는 파일 |
|---|---|
| Claude Code | `.claude-plugin/marketplace.json`, `plugins/vrsi/.claude-plugin/plugin.json`, `plugins/vrsi/skills/` |
| WorkBuddy | `.codebuddy-plugin/marketplace.json`, `plugins/vrsi/.codebuddy-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Codex | `.agents/plugins/marketplace.json`, `plugins/vrsi/.codex-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Gemini CLI | `gemini-extension.json`, `skills/` |

`skills/`에는 `vrsi/`와 `vrsi-adapter/`가 들어 있습니다. 하나의 플러그인 `vrsi`가 두 스킬을 담고 그 밖에는 아무것도
없습니다. 훅도, 서버도, 실행되는 코드도 없습니다. 마켓플레이스는 `vrsi-local`이라는 이름의 로컬 디렉터리입니다. vRSI는
어떤 공개 마켓플레이스나 확장 갤러리에도 올라가 있지 않습니다.

opencode, VS Code, Trae, Antigravity는 스킬을 위해 플러그인이 필요하지 않습니다. 1절이 통합의 전부입니다. (opencode
플러그인은 JavaScript 모듈이고 VS Code 확장은 패키지된 프로그램입니다. 스킬을 읽는 데는 둘 다 필요하지 않습니다.)

## 3. 스킬이 어시스턴트에게 알려 주는 것

`vrsi`, 루프 기록:

* 루프 옆에서 기록한다. vRSI에서 나온 값이 루프의 동작을 바꾸게 하지 않는다. 루프 자체의 수락 규칙을 유지한다.
* 레이블, 이유, 도구 이름, 실행 이름에 원본 콘텐츠나 개인 데이터를 넣지 않는다.
* 모든 항목의 결과를 넘긴다. 분할의 이름을 사실대로 붙인다. 스토어 하나에 기록기 하나. 스토어를 커밋하지 않는다.
* vRSI 때문에 네트워크 코드, 텔레메트리, 의존성을 추가하지 않는다.
* 변경 후: 루프를 한 번 실행하고, `vrsi verify`를 실행하고, 무엇이 기록되고 무엇이 기록되지 않는지 사용자에게 알린다.
* 재사용 모드와 증거 수준은 사용자가 요청할 때만.
* 루프와 vRSI가 맞지 않는 곳(기준과 같은 후보, 라운드, 모델 없이 제안하기)에서 무엇을 할지.

`vrsi-adapter`, 어댑터 작성:

* 언제 어댑터가 알맞은 형태이고 언제 단순한 기록 호출로 충분한지.
* 루프로 되돌아가는 것은 없다. 어댑터의 실패는 절대 루프에 닿지 않으므로 `strict=True`로 개발한다.
* `observes`에는 어댑터가 실제로 볼 수 있는 것만 선언한다. 볼 수 없는 단계는 추측하지 않고 뺀다.
* `vrsi adapter new`로 시작하고, 콜백으로, 함수를 감싸서, 또는 파일을 읽어서 연결하고, 실제 루프에 대해 계약
  테스트(`check_adapter`)를 실행한다. 실패한 각 검사가 무엇을 뜻하는지.

스킬 안의 예제는 `tests/skill/test_skill.py`가 라이브러리에 대해 실행하고, 예제에 나오는 모든 명령과 옵션은 명령줄과
대조합니다. 그래서 스킬이 눈에 띄지 않게 코드에서 벗어날 수 없습니다.

## 4. 한계

* 스킬과 `navigator.md`는 영어로만 쓰여 있습니다. 읽는 쪽이 사용자가 아니라 어시스턴트이기 때문입니다.
* WorkBuddy 데스크톱 애플리케이션은 실행하지 않았습니다. 위의 디렉터리는 WorkBuddy 문서가 설명하는 명령줄 프로그램
  CodeBuddy Code의 것입니다. 사용 중인 WorkBuddy가 다른 디렉터리를 읽는다면 `--to`를 쓰세요.
* VS Code, Trae, Antigravity는 실행하지 않았습니다. 디렉터리는 각 도구의 문서에서 가져왔습니다. 중국 밖 Trae의 사용자
  디렉터리는 우리가 읽을 수 있었던 페이지에 없어서 중국판의 것에서 추정했습니다.
* 도구가 디렉터리를 바꾸면 `vrsi`가 갱신될 때까지 그 행은 틀립니다. `--to`는 항상 동작합니다.
* 스킬 두 개가 든 플러그인은 작성되었고 파일은 테스트로 확인했습니다. 두 번째 스킬을 추가한 뒤 네 도구에 다시
  설치하지는 않았습니다(`skills/` 아래 스킬마다 디렉터리 하나라는 배치는 이 도구들이 2026-12-09에 설치한 것과 같습니다).
* 코딩 어시스턴트의 도구 호출을 기록하는 것은 다른 일입니다. [학습과 도구 호출 기록](adapters.md)을 보세요
  (Claude Code만 해당).

## 5. 출처(2026-12-09에 읽음)

* Codex: <https://developers.openai.com/codex/skills>, <https://developers.openai.com/plugins/build/plugins>
* Claude Code: <https://code.claude.com/docs/en/plugins-reference>, <https://code.claude.com/docs/en/plugins/marketplace-reference>
* WorkBuddy / CodeBuddy Code: <https://www.workbuddy.ai/docs/cli/skills>, <https://www.workbuddy.ai/docs/cli/plugins-reference>, <https://www.workbuddy.ai/docs/cli/plugin-marketplaces>
* opencode: <https://opencode.ai/docs/skills>
* VS Code: <https://code.visualstudio.com/docs/agents/reference/agent-skills-reference>
* Trae: <https://docs.trae.cn/ide_skills>
* Antigravity: <https://antigravity.google/docs/skills>
* Gemini CLI: <https://geminicli.com/docs/cli/creating-skills/>, <https://geminicli.com/docs/extensions/reference/>
