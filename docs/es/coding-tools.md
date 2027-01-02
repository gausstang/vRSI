# Asistentes de programación: las skills y plugins de vRSI

[English](../coding-tools.md) · [简体中文](../zh-CN/coding-tools.md) · [日本語](../ja/coding-tools.md) · [한국어](../ko/coding-tools.md) · **Español** · [Deutsch](../de/coding-tools.md) · [Français](../fr/coding-tools.md)

Quien añade vRSI a un bucle con un asistente de programación no debería tener que explicarle la biblioteca. vRSI
incluye dos **Agent Skills**. `vrsi` (un `SKILL.md` con tres archivos de referencia) le dice al asistente cómo
registrar un bucle, qué reglas debe respetar y cómo demostrar el resultado con `vrsi verify`. `vrsi-adapter` (un
`SKILL.md`) le dice cómo escribir, probar y empaquetar un adaptador para un framework con el
[SDK de adaptadores](adapter-sdk.md). Las mismas skills sirven para todas las herramientas de abajo; `vrsi skill`
coloca ambas donde las lee cada herramienta, y el asistente elige la que corresponde a la petición. No se descarga
nada y no se publica nada: los archivos salen del paquete `vrsi` instalado.

## Sin skills: navigator.md

Cualquier asistente también puede aprender vRSI a partir de **un solo archivo Markdown**, `navigator.md`, sin plugin,
sin directorio de skills y sin framework. Contiene lo que el asistente debe saber: qué hace y qué no hace vRSI, dónde
descargarlo y cómo comprobar un paquete, las reglas de una integración, el código mínimo de registro, cómo demostrar
el resultado, adónde van los errores, la salida de depuración y los volcados de fallos, cómo informar de un error o
de un problema de seguridad, y dónde están las dos skills para los detalles. Está escrito para la versión instalada
y viene dentro del paquete `vrsi`:

```bash
vrsi skill navigator                       # writes ./navigator.md
vrsi skill navigator --to docs/navigator.md
```

Luego indique al asistente que lo lea, por ejemplo con una línea en `AGENTS.md` o `CLAUDE.md`: "Before writing code
that uses vRSI, read navigator.md." Una copia editada no se reemplaza salvo con `--force`. `navigator.md` se comprueba
con las mismas pruebas que las skills (su ejemplo se ejecuta, cada comando y opción que nombra existe, su versión es
la del paquete).

## 1. Instalar las skills

```bash
vrsi skill list                      # the tools and their directories
vrsi skill install claude-code       # into the current project: .claude/skills/vrsi/ and .claude/skills/vrsi-adapter/
vrsi skill install codex --user      # for the user: ~/.agents/skills/vrsi/ and ~/.agents/skills/vrsi-adapter/
vrsi skill install --to DIR          # into any skills directory: DIR/vrsi/ and DIR/vrsi-adapter/
```

| herramienta | nombre para `vrsi skill install` | en un proyecto | para el usuario | plugin | comprobado con |
|---|---|---|---|---|---|
| Codex | `codex` | `.agents/skills/` | `~/.agents/skills/` | sí | Codex CLI 0.174.0 |
| Claude Code | `claude-code` | `.claude/skills/` | `~/.claude/skills/` | sí | Claude Code 2.1.337 |
| WorkBuddy (CodeBuddy Code) | `workbuddy` | `.codebuddy/skills/` | `~/.codebuddy/skills/` | sí | CodeBuddy Code 2.190.0 |
| opencode | `opencode` | `.opencode/skills/` | `~/.config/opencode/skills/` | no | opencode, `opencode debug skill` |
| VS Code (GitHub Copilot) | `vscode` | `.github/skills/` | `~/.copilot/skills/` | no | solo documentación |
| Trae | `trae` | `.trae/skills/` | `~/.trae/skills/` | no | solo documentación |
| Trae, edición china | `trae-cn` | `.trae/skills/` | `~/.trae-cn/skills/` | no | solo documentación |
| Antigravity | `antigravity` | `.agents/skills/` | `~/.gemini/config/skills/` | no | solo documentación |
| Gemini CLI | `gemini` | `.gemini/skills/` | `~/.gemini/skills/` | sí | Gemini CLI 0.73.0 |

«Comprobado con» nombra la versión en la que la propia herramienta listó o instaló la skill el 2026-12-09.
«Solo documentación» significa que el directorio es el que da la documentación de la herramienta; la herramienta no
se ejecutó.

Instalar de nuevo es seguro: una copia idéntica se informa como sin cambios. Un archivo que usted editó nunca se
reemplaza salvo que pase `--force`, y los archivos propios del mismo directorio no se tocan. Una copia de proyecto
pertenece al repositorio del proyecto, para que todos los que trabajan en él reciban la skill.

## 2. Instalar como plugin

Cuatro herramientas instalan plugins (Gemini CLI los llama extensiones) con un comando propio. `vrsi skill plugin`
escribe el directorio que ese comando recibe e imprime los comandos:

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

| herramienta | archivos escritos |
|---|---|
| Claude Code | `.claude-plugin/marketplace.json`, `plugins/vrsi/.claude-plugin/plugin.json`, `plugins/vrsi/skills/` |
| WorkBuddy | `.codebuddy-plugin/marketplace.json`, `plugins/vrsi/.codebuddy-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Codex | `.agents/plugins/marketplace.json`, `plugins/vrsi/.codex-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Gemini CLI | `gemini-extension.json`, `skills/` |

`skills/` contiene `vrsi/` y `vrsi-adapter/`. El único plugin `vrsi` contiene ambas skills y nada más: ningún hook,
ningún servidor, ningún código que se ejecute. El marketplace es un directorio local llamado `vrsi-local`; vRSI no
está en ningún marketplace público ni galería de extensiones.

opencode, VS Code, Trae y Antigravity no necesitan plugin para una skill: la sección 1 es toda la integración. (Un
plugin de opencode es un módulo JavaScript y una extensión de VS Code es un programa empaquetado; ninguno hace falta
para leer una skill.)

## 3. Qué le dicen las skills al asistente

`vrsi`, registrar un bucle:

* Registrar al lado del bucle; no dejar nunca que un valor de vRSI cambie lo que hace el bucle; conservar la regla
  de aceptación propia del bucle.
* Ningún contenido en bruto ni dato personal en etiquetas, motivos, nombres de herramientas o nombres de ejecución.
* Pasar el resultado de cada ítem, nombrar la partición con veracidad, un escritor por almacén, no hacer nunca
  commit de un almacén.
* No añadir para vRSI código de red, telemetría ni dependencias.
* Después del cambio: ejecutar el bucle una vez, ejecutar `vrsi verify` y decirle al usuario qué se registra y qué
  no.
* Modo de reutilización y niveles de evidencia solo cuando el usuario lo pida.
* Donde un bucle y vRSI no encajan (un candidato igual a su base, rondas, proponer sin modelo): qué hacer.

`vrsi-adapter`, escribir un adaptador:

* Cuándo un adaptador es la forma adecuada y cuándo bastan llamadas de registro simples.
* Nada vuelve al bucle; un fallo del adaptador nunca llega al bucle, por eso se desarrolla con `strict=True`.
* Declarar en `observes` solo lo que el adaptador puede ver de verdad; una etapa que no puede ver se omite, no se
  adivina.
* Empezar con `vrsi adapter new`, conectar por callback, envolviendo una función o leyendo archivos, y ejecutar la
  prueba de contrato (`check_adapter`) contra el bucle real; qué significa cada comprobación que falla.

Los ejemplos de las skills los ejecuta `tests/skill/test_skill.py` contra la biblioteca, y cada comando y opción
que nombran se comprueba contra la línea de comandos, de modo que una skill no puede alejarse del código sin que se
note.

## 4. Límites

* Las skills y `navigator.md` están escritos solo en inglés, porque los lee el asistente, no el usuario.
* La aplicación de escritorio de WorkBuddy no se ejecutó. Los directorios de arriba son los de CodeBuddy Code, el
  programa de línea de comandos que describe la documentación de WorkBuddy. Si su WorkBuddy lee otro directorio, use
  `--to`.
* VS Code, Trae y Antigravity no se ejecutaron; sus directorios proceden de su documentación. El directorio de
  usuario de Trae fuera de China no está en la página que pudimos leer y se deduce del de la edición china.
* Una herramienta que cambia su directorio deja su fila equivocada hasta que se actualice `vrsi`; `--to` funciona
  siempre.
* Los plugins con dos skills se escribieron y las pruebas comprobaron sus archivos; no se volvieron a instalar en
  las cuatro herramientas después de añadir la segunda skill (la disposición, un directorio por skill bajo `skills/`,
  es la que esas herramientas instalaron el 2026-12-09).
* Registrar las llamadas a herramientas de un asistente de programación es otra cosa: véase [Registrar el
  entrenamiento y las llamadas a herramientas](adapters.md) (solo Claude Code).

## 5. Fuentes (leídas el 2026-12-09)

* Codex: <https://developers.openai.com/codex/skills>, <https://developers.openai.com/plugins/build/plugins>
* Claude Code: <https://code.claude.com/docs/en/plugins-reference>, <https://code.claude.com/docs/en/plugins/marketplace-reference>
* WorkBuddy / CodeBuddy Code: <https://www.workbuddy.ai/docs/cli/skills>, <https://www.workbuddy.ai/docs/cli/plugins-reference>, <https://www.workbuddy.ai/docs/cli/plugin-marketplaces>
* opencode: <https://opencode.ai/docs/skills>
* VS Code: <https://code.visualstudio.com/docs/agents/reference/agent-skills-reference>
* Trae: <https://docs.trae.cn/ide_skills>
* Antigravity: <https://antigravity.google/docs/skills>
* Gemini CLI: <https://geminicli.com/docs/cli/creating-skills/>, <https://geminicli.com/docs/extensions/reference/>
