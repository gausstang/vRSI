# Assistants de programmation : les skills et plugins vRSI

[English](../coding-tools.md) · [简体中文](../zh-CN/coding-tools.md) · [日本語](../ja/coding-tools.md) · [한국어](../ko/coding-tools.md) · [Español](../es/coding-tools.md) · [Deutsch](../de/coding-tools.md) · **Français**

Un développeur qui ajoute vRSI à une boucle avec un assistant de programmation ne devrait pas avoir à lui expliquer
la bibliothèque. vRSI fournit deux **Agent Skills**. `vrsi` (un `SKILL.md` avec trois fichiers de référence) dit à
l'assistant comment enregistrer une boucle, quelles règles il doit respecter et comment prouver le résultat avec
`vrsi verify`. `vrsi-adapter` (un `SKILL.md`) lui dit comment écrire, tester et empaqueter un adaptateur pour un
framework avec le [SDK d'adaptateurs](adapter-sdk.md). Les mêmes skills servent tous les outils ci-dessous ;
`vrsi skill` place les deux là où chaque outil les lit, et l'assistant choisit celui qui convient à la demande. Rien
n'est téléchargé et rien n'est publié : les fichiers sortent du paquet `vrsi` installé.

## Sans skills : navigator.md

Tout assistant peut aussi apprendre vRSI à partir d'**un seul fichier Markdown**, `navigator.md`, sans plugin, sans
répertoire de skills et sans framework. Il contient ce que l'assistant doit savoir : ce que vRSI fait et ne fait pas,
où le télécharger et comment vérifier un paquet, les règles d'une intégration, le code d'enregistrement minimal,
comment prouver le résultat, où vont les erreurs, la sortie de débogage et les rapports de plantage, comment signaler
un bogue ou un problème de sécurité, et où se trouvent les deux skills pour les détails. Il est écrit pour la version
installée et livré dans le paquet `vrsi` :

```bash
vrsi skill navigator                       # writes ./navigator.md
vrsi skill navigator --to docs/navigator.md
```

Indiquez-le ensuite à l'assistant, par exemple avec une ligne dans `AGENTS.md` ou `CLAUDE.md` : « Before writing code
that uses vRSI, read navigator.md. » Une copie modifiée n'est remplacée qu'avec `--force`. `navigator.md` est vérifié
par les mêmes tests que les skills (son exemple s'exécute, chaque commande et option qu'il nomme existe, sa version
est celle du paquet).

## 1. Installer les skills

```bash
vrsi skill list                      # the tools and their directories
vrsi skill install claude-code       # into the current project: .claude/skills/vrsi/ and .claude/skills/vrsi-adapter/
vrsi skill install codex --user      # for the user: ~/.agents/skills/vrsi/ and ~/.agents/skills/vrsi-adapter/
vrsi skill install --to DIR          # into any skills directory: DIR/vrsi/ and DIR/vrsi-adapter/
```

| outil | nom pour `vrsi skill install` | dans un projet | pour l'utilisateur | plugin | vérifié avec |
|---|---|---|---|---|---|
| Codex | `codex` | `.agents/skills/` | `~/.agents/skills/` | oui | Codex CLI 0.174.0 |
| Claude Code | `claude-code` | `.claude/skills/` | `~/.claude/skills/` | oui | Claude Code 2.1.337 |
| WorkBuddy (CodeBuddy Code) | `workbuddy` | `.codebuddy/skills/` | `~/.codebuddy/skills/` | oui | CodeBuddy Code 2.190.0 |
| opencode | `opencode` | `.opencode/skills/` | `~/.config/opencode/skills/` | non | opencode, `opencode debug skill` |
| VS Code (GitHub Copilot) | `vscode` | `.github/skills/` | `~/.copilot/skills/` | non | documentation seulement |
| Trae | `trae` | `.trae/skills/` | `~/.trae/skills/` | non | documentation seulement |
| Trae, édition chinoise | `trae-cn` | `.trae/skills/` | `~/.trae-cn/skills/` | non | documentation seulement |
| Antigravity | `antigravity` | `.agents/skills/` | `~/.gemini/config/skills/` | non | documentation seulement |
| Gemini CLI | `gemini` | `.gemini/skills/` | `~/.gemini/skills/` | oui | Gemini CLI 0.73.0 |

« Vérifié avec » nomme la version dans laquelle l'outil lui-même a listé ou installé le skill le 2026-12-09.
« Documentation seulement » signifie que le répertoire est celui que donne la documentation de l'outil ; l'outil n'a
pas été exécuté.

Réinstaller est sans danger : une copie identique est signalée comme inchangée. Un fichier que vous avez modifié
n'est jamais remplacé sauf si vous passez `--force`, et vos propres fichiers dans le même répertoire ne sont pas
touchés. Une copie de projet a sa place dans le dépôt du projet, pour que tous ceux qui y travaillent aient le skill.

## 2. Installer comme plugin

Quatre outils installent des plugins (Gemini CLI les appelle extensions) avec leur propre commande.
`vrsi skill plugin` écrit le répertoire que cette commande attend et affiche les commandes :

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

| outil | fichiers écrits |
|---|---|
| Claude Code | `.claude-plugin/marketplace.json`, `plugins/vrsi/.claude-plugin/plugin.json`, `plugins/vrsi/skills/` |
| WorkBuddy | `.codebuddy-plugin/marketplace.json`, `plugins/vrsi/.codebuddy-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Codex | `.agents/plugins/marketplace.json`, `plugins/vrsi/.codex-plugin/plugin.json`, `plugins/vrsi/skills/` |
| Gemini CLI | `gemini-extension.json`, `skills/` |

`skills/` contient `vrsi/` et `vrsi-adapter/`. L'unique plugin `vrsi` contient les deux skills et rien d'autre : pas
de hook, pas de serveur, pas de code qui s'exécute. La place de marché est un répertoire local nommé `vrsi-local` ;
vRSI ne figure dans aucune place de marché publique ni galerie d'extensions.

opencode, VS Code, Trae et Antigravity n'ont pas besoin de plugin pour un skill : la section 1 est toute
l'intégration. (Un plugin opencode est un module JavaScript et une extension VS Code est un programme empaqueté ; ni
l'un ni l'autre n'est nécessaire pour lire un skill.)

## 3. Ce que les skills disent à l'assistant

`vrsi`, enregistrer une boucle :

* Enregistrer à côté de la boucle ; ne jamais laisser une valeur venue de vRSI changer ce que fait la boucle ; garder
  la règle d'acceptation propre à la boucle.
* Aucun contenu brut ni donnée personnelle dans les libellés, les raisons, les noms d'outils ou les noms
  d'exécution.
* Passer le résultat de chaque item, nommer le split honnêtement, un écrivain par magasin, ne jamais committer un
  magasin.
* N'ajouter pour vRSI ni code réseau, ni télémétrie, ni dépendance.
* Après la modification : exécuter la boucle une fois, lancer `vrsi verify`, et dire à l'utilisateur ce qui est
  enregistré et ce qui ne l'est pas.
* Mode réutilisation et niveaux de preuve seulement si l'utilisateur le demande.
* Là où une boucle et vRSI ne s'accordent pas (un candidat égal à sa base, les tours, proposer sans modèle) : que
  faire.

`vrsi-adapter`, écrire un adaptateur :

* Quand un adaptateur est la bonne forme et quand de simples appels d'enregistrement suffisent.
* Rien ne revient dans la boucle ; une défaillance de l'adaptateur n'atteint jamais la boucle, c'est pourquoi on le
  développe avec `strict=True`.
* Ne déclarer dans `observes` que ce que l'adaptateur peut réellement voir ; une étape qu'il ne peut pas voir est
  omise, pas devinée.
* Commencer avec `vrsi adapter new`, se raccorder par callback, en enveloppant une fonction ou en lisant des
  fichiers, et lancer le test de contrat (`check_adapter`) contre la vraie boucle ; ce que signifie chaque
  vérification qui échoue.

Les exemples des skills sont exécutés par `tests/skill/test_skill.py` contre la bibliothèque, et chaque commande et
option qu'ils nomment est vérifiée par rapport à la ligne de commande ; un skill ne peut donc pas s'écarter du code
sans que cela se voie.

## 4. Limites

* Les skills et `navigator.md` sont écrits en anglais seulement, parce que c'est l'assistant qui les lit, pas l'utilisateur.
* L'application de bureau de WorkBuddy n'a pas été exécutée. Les répertoires ci-dessus sont ceux de CodeBuddy Code,
  le programme en ligne de commande que décrit la documentation de WorkBuddy. Si votre WorkBuddy lit un autre
  répertoire, utilisez `--to`.
* VS Code, Trae et Antigravity n'ont pas été exécutés ; leurs répertoires viennent de leur documentation. Le
  répertoire utilisateur de Trae hors de Chine ne figure pas sur la page que nous avons pu lire ; il est déduit de
  celui de l'édition chinoise.
* Un outil qui change de répertoire rend sa ligne fausse jusqu'à la mise à jour de `vrsi` ; `--to` fonctionne
  toujours.
* Les plugins à deux skills ont été écrits et leurs fichiers vérifiés par les tests ; ils n'ont pas été réinstallés
  dans les quatre outils après l'ajout du second skill (la disposition, un répertoire par skill sous `skills/`, est
  celle que ces outils ont installée le 2026-12-09).
* Enregistrer les appels d'outils d'un assistant de programmation est autre chose : voir [Enregistrer
  l'entraînement et les appels d'outils](adapters.md) (Claude Code uniquement).

## 5. Sources (lues le 2026-12-09)

* Codex: <https://developers.openai.com/codex/skills>, <https://developers.openai.com/plugins/build/plugins>
* Claude Code: <https://code.claude.com/docs/en/plugins-reference>, <https://code.claude.com/docs/en/plugins/marketplace-reference>
* WorkBuddy / CodeBuddy Code: <https://www.workbuddy.ai/docs/cli/skills>, <https://www.workbuddy.ai/docs/cli/plugins-reference>, <https://www.workbuddy.ai/docs/cli/plugin-marketplaces>
* opencode: <https://opencode.ai/docs/skills>
* VS Code: <https://code.visualstudio.com/docs/agents/reference/agent-skills-reference>
* Trae: <https://docs.trae.cn/ide_skills>
* Antigravity: <https://antigravity.google/docs/skills>
* Gemini CLI: <https://geminicli.com/docs/cli/creating-skills/>, <https://geminicli.com/docs/extensions/reference/>
