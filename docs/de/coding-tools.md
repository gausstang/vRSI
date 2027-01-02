# Programmierassistenten: die vRSI-Skills und -Plugins

[English](../coding-tools.md) · [简体中文](../zh-CN/coding-tools.md) · [日本語](../ja/coding-tools.md) · [한국어](../ko/coding-tools.md) · [Español](../es/coding-tools.md) · **Deutsch** · [Français](../fr/coding-tools.md)

Wer vRSI mit einem Programmierassistenten in eine Schleife einbaut, soll ihm die Bibliothek nicht erklären müssen.
vRSI liefert zwei **Agent Skills** mit. `vrsi` (eine `SKILL.md` mit drei Referenzdateien) sagt dem Assistenten, wie er
eine Schleife aufzeichnet, welche Regeln er einhalten muss und wie er das Ergebnis mit `vrsi verify` belegt.
`vrsi-adapter` (eine `SKILL.md`) sagt ihm, wie er mit dem [Adapter-SDK](adapter-sdk.md) einen Adapter für ein
Framework schreibt, testet und paketiert. Dieselben Skills dienen allen Werkzeugen unten; `vrsi skill` legt beide
dorthin, wo jedes Werkzeug sie liest, und der Assistent wählt den, der zur Anfrage passt. Nichts wird
heruntergeladen und nichts veröffentlicht: Die Dateien stammen aus dem installierten Paket `vrsi`.

## Ohne Skills: navigator.md

Jeder Assistent kann vRSI auch aus **einer Markdown-Datei** lernen, `navigator.md`, ohne Plugin, ohne
Skill-Verzeichnis und ohne Framework. Sie enthält, was der Assistent wissen muss: was vRSI tut und was nicht, wo es
heruntergeladen und wie ein Paket geprüft wird, die Regeln einer Integration, den minimalen Aufzeichnungscode, wie
das Ergebnis nachgewiesen wird, wohin Fehler, Debug-Ausgaben und Absturzberichte gehen, wie ein Fehler oder ein
Sicherheitsproblem gemeldet wird und wo die beiden Skills mit den Einzelheiten liegen. Sie ist für die installierte
Version geschrieben und wird im Paket `vrsi` mitgeliefert:

```bash
vrsi skill navigator                       # writes ./navigator.md
vrsi skill navigator --to docs/navigator.md
```

Dann verweisen Sie den Assistenten darauf, zum Beispiel mit einer Zeile in `AGENTS.md` oder `CLAUDE.md`: „Before
writing code that uses vRSI, read navigator.md.“ Eine bearbeitete Kopie wird nur mit `--force` ersetzt.
`navigator.md` wird von denselben Tests geprüft wie die Skills (ihr Beispiel läuft, jeder Befehl und jede Option,
die sie nennt, existiert, ihre Version ist die des Pakets).

## 1. Die Skills installieren

```bash
vrsi skill list                      # the tools and their directories
vrsi skill install claude-code       # into the current project: .claude/skills/vrsi/ and .claude/skills/vrsi-adapter/
vrsi skill install codex --user      # for the user: ~/.agents/skills/vrsi/ and ~/.agents/skills/vrsi-adapter/
vrsi skill install --to DIR          # into any skills directory: DIR/vrsi/ and DIR/vrsi-adapter/
```

| Werkzeug | Name für `vrsi skill install` | in einem Projekt | für den Benutzer | Plugin | geprüft mit |
|---|---|---|---|---|---|
| Codex | `codex` | `.agents/skills/` | `~/.agents/skills/` | ja | Codex CLI 0.174.0 |
| Claude Code | `claude-code` | `.claude/skills/` | `~/.claude/skills/` | ja | Claude Code 2.1.337 |
| WorkBuddy (CodeBuddy Code) | `workbuddy` | `.codebuddy/skills/` | `~/.codebuddy/skills/` | ja | CodeBuddy Code 2.190.0 |
| opencode | `opencode` | `.opencode/skills/` | `~/.config/opencode/skills/` | nein | opencode, `opencode debug skill` |
| VS Code (GitHub Copilot) | `vscode` | `.github/skills/` | `~/.copilot/skills/` | nein | nur Dokumentation |
| Trae | `trae` | `.trae/skills/` | `~/.trae/skills/` | nein | nur Dokumentation |
| Trae, China-Ausgabe | `trae-cn` | `.trae/skills/` | `~/.trae-cn/skills/` | nein | nur Dokumentation |
| Antigravity | `antigravity` | `.agents/skills/` | `~/.gemini/config/skills/` | nein | nur Dokumentation |
| Gemini CLI | `gemini` | `.gemini/skills/` | `~/.gemini/skills/` | ja | Gemini CLI 0.73.0 |

„Geprüft mit“ nennt die Version, in der das Werkzeug selbst den Skill am 2026-12-09 aufgelistet oder installiert hat.
„Nur Dokumentation“ bedeutet: Das Verzeichnis ist das, das die Dokumentation des Werkzeugs nennt; das Werkzeug wurde
nicht ausgeführt.

Erneutes Installieren ist gefahrlos: Eine identische Kopie wird als unverändert gemeldet. Eine Datei, die Sie
bearbeitet haben, wird nie ersetzt, außer Sie geben `--force` an, und eigene Dateien im selben Verzeichnis bleiben
unberührt. Eine Projektkopie gehört in das Repository des Projekts, damit alle, die daran arbeiten, den Skill bekommen.

## 2. Als Plugin installieren

Vier Werkzeuge installieren Plugins (Gemini CLI nennt sie Erweiterungen) mit einem eigenen Befehl. `vrsi skill plugin`
schreibt das Verzeichnis, das dieser Befehl erwartet, und gibt die Befehle aus:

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

| Werkzeug | geschriebene Dateien |
|---|---|
| Claude Code | `.claude-plugin/marketplace.json`, `plugins/vrsi/.claude-plugin/plugin.json`, `plugins/vrsi/skills/` |
| WorkBuddy | `.codebuddy-plugin/marketplace.json`, `plugins/vrsi/.codebuddy-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Codex | `.agents/plugins/marketplace.json`, `plugins/vrsi/.codex-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Gemini CLI | `gemini-extension.json`, `skills/` |

`skills/` enthält `vrsi/` und `vrsi-adapter/`. Das eine Plugin `vrsi` enthält beide Skills und sonst nichts: keinen
Hook, keinen Server, keinen Code, der läuft. Der Marktplatz ist ein lokales Verzeichnis namens `vrsi-local`; vRSI
steht in keinem öffentlichen Marktplatz und in keiner Erweiterungsgalerie.

opencode, VS Code, Trae und Antigravity brauchen für einen Skill kein Plugin: Abschnitt 1 ist die ganze Integration.
(Ein opencode-Plugin ist ein JavaScript-Modul und eine VS-Code-Erweiterung ein paketiertes Programm; keines von beiden
ist nötig, um einen Skill zu lesen.)

## 3. Was die Skills dem Assistenten sagen

`vrsi`, eine Schleife aufzeichnen:

* Neben der Schleife aufzeichnen; nie einen Wert aus vRSI ändern lassen, was die Schleife tut; die eigene
  Annahmeregel der Schleife beibehalten.
* Keine Rohinhalte und keine personenbezogenen Daten in Bezeichnungen, Begründungen, Werkzeugnamen oder Laufnamen.
* Das Ergebnis jeder Aufgabe übergeben, den Split wahrheitsgemäß benennen, ein Schreiber pro Store, nie einen Store
  committen.
* Für vRSI keinen Netzwerkcode, keine Telemetrie und keine Abhängigkeit hinzufügen.
* Nach der Änderung: die Schleife einmal ausführen, `vrsi verify` ausführen und dem Benutzer sagen, was aufgezeichnet
  wird und was nicht.
* Wiederverwendungsmodus und Evidenzstufen nur, wenn der Benutzer danach fragt.
* Wo eine Schleife und vRSI nicht zusammenpassen (ein Kandidat, der seiner Basis gleicht, Runden, Vorschlagen ohne
  Modell): was zu tun ist.

`vrsi-adapter`, einen Adapter schreiben:

* Wann ein Adapter die richtige Form ist und wann einfache Aufzeichnungsaufrufe genügen.
* Nichts fließt in die Schleife zurück; ein Fehler des Adapters erreicht die Schleife nie, deshalb wird er mit
  `strict=True` entwickelt.
* In `observes` nur angeben, was der Adapter wirklich sehen kann; eine Stufe, die er nicht sehen kann, wird
  weggelassen, nicht geraten.
* Mit `vrsi adapter new` beginnen, per Callback, durch Umhüllen einer Funktion oder durch Lesen von Dateien
  anbinden und den Vertragstest (`check_adapter`) gegen die echte Schleife ausführen; was jede fehlschlagende Prüfung
  bedeutet.

Die Beispiele in den Skills werden von `tests/skill/test_skill.py` gegen die Bibliothek ausgeführt, und jeder Befehl
und jede Option, die sie nennen, wird gegen die Kommandozeile geprüft; ein Skill kann sich also nicht unbemerkt vom
Code entfernen.

## 4. Grenzen

* Die Skills und `navigator.md` sind nur auf Englisch geschrieben, weil der Assistent sie liest, nicht der Benutzer.
* Die Desktop-Anwendung von WorkBuddy wurde nicht ausgeführt. Die Verzeichnisse oben sind die von CodeBuddy Code, dem
  Kommandozeilenprogramm, das die Dokumentation von WorkBuddy beschreibt. Liest Ihr WorkBuddy ein anderes Verzeichnis,
  verwenden Sie `--to`.
* VS Code, Trae und Antigravity wurden nicht ausgeführt; ihre Verzeichnisse stammen aus ihrer Dokumentation. Das
  Benutzerverzeichnis von Trae außerhalb Chinas steht nicht auf der Seite, die wir lesen konnten, und ist aus dem der
  China-Ausgabe abgeleitet.
* Ändert ein Werkzeug sein Verzeichnis, ist seine Zeile falsch, bis `vrsi` aktualisiert wird; `--to` funktioniert immer.
* Die Plugins mit zwei Skills wurden geschrieben und ihre Dateien von den Tests geprüft; sie wurden nach dem
  Hinzufügen des zweiten Skills nicht erneut in den vier Werkzeugen installiert (der Aufbau, ein Verzeichnis pro Skill
  unter `skills/`, ist der, den diese Werkzeuge am 2026-12-09 installiert haben).
* Die Werkzeugaufrufe eines Programmierassistenten aufzuzeichnen ist etwas anderes: siehe [Training und
  Werkzeugaufrufe aufzeichnen](adapters.md) (nur Claude Code).

## 5. Quellen (gelesen am 2026-12-09)

* Codex: <https://developers.openai.com/codex/skills>, <https://developers.openai.com/plugins/build/plugins>
* Claude Code: <https://code.claude.com/docs/en/plugins-reference>, <https://code.claude.com/docs/en/plugins/marketplace-reference>
* WorkBuddy / CodeBuddy Code: <https://www.workbuddy.ai/docs/cli/skills>, <https://www.workbuddy.ai/docs/cli/plugins-reference>, <https://www.workbuddy.ai/docs/cli/plugin-marketplaces>
* opencode: <https://opencode.ai/docs/skills>
* VS Code: <https://code.visualstudio.com/docs/agents/reference/agent-skills-reference>
* Trae: <https://docs.trae.cn/ide_skills>
* Antigravity: <https://antigravity.google/docs/skills>
* Gemini CLI: <https://geminicli.com/docs/cli/creating-skills/>, <https://geminicli.com/docs/extensions/reference/>
