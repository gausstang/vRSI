# Releases (für Maintainer)

[English](../releasing.md) · [简体中文](../zh-CN/releasing.md) · [日本語](../ja/releasing.md) · [한국어](../ko/releasing.md) · [Español](../es/releasing.md) · **Deutsch** · [Français](../fr/releasing.md)

> **Nichts wird automatisch veröffentlicht.** Eine Veröffentlichung auf PyPI oder npm macht den Code öffentlich und lässt
> sich nicht rückgängig machen (eine PyPI-Versionsnummer kann nie wiederverwendet werden). Jedes Release braucht eine
> ausdrückliche Entscheidung des Maintainers.

## Checkliste

1. Alle CI-Jobs auf `main` grün; die manuellen Prüfungen auf Edge-Geräten aus [test-environment.md](test-environment.md)
   erledigt.
2. `scripts/test-matrix.sh` läuft lokal durch; `python scripts/make_conformance.py && git diff --exit-code conformance/`.
3. Die Version in `src/vrsi/_version.py`, in `npm/package.json` **und** in `packages/vrsi-center` (`_version.py` und die
   Zeile `vrsi==` seiner `pyproject.toml`) erhöhen; alle müssen übereinstimmen (npm schreibt eine Vorabversion auf seine
   Weise: `0.1.0a1` in Python ist `0.1.0-alpha.1` in `npm/package.json`; ein Test und der Release-Workflow prüfen das);
   „Unreleased“ in `CHANGELOG.md` mit Datum zur neuen Version verschieben. Die Dokumentation auf Japanisch, Koreanisch,
   Spanisch, Deutsch und Französisch auf den Stand der englischen Seiten bringen (zwischen zwei Veröffentlichungen werden
   nur Englisch und vereinfachtes Chinesisch aktuell gehalten, siehe [engineering.md](engineering.md)); Codeblöcke
   bleiben in allen Sprachen gleich. Die neue Version und das Datum auf die Produktkarte ([spec-card.md](spec-card.md))
   setzen und ihre Zahlen neu messen (`python tools/audit/footprint.py`). Die neue Version an den zwei Stellen von `src/vrsi/skill/navigator.md` eintragen, die sie nennen (ein Test prüft beide).
4. Bauen und prüfen:
   ```bash
   python -m build && python -m build --outdir dist packages/vrsi-center && python -m twine check dist/*
   (cd npm && npm pack --dry-run)
   ```
5. Tag: `git tag -s v0.1.0a1 -m "vRSI 0.1.0a1" && git push origin v0.1.0a1`.
6. Den Workflow **Release** von Hand mit dem Tag starten (Actions → Release → Run workflow). Er baut sdist, Wheel und
   npm-Tarball, erzeugt eine SBOM und Prüfsummen und lädt sie als Workflow-Artefakte hoch. Die Veröffentlichungsjobs
   laufen nur, wenn die Eingabe `publish` `true` ist **und** ein Maintainer die geschützte Umgebung `pypi` / `npm`
   freigibt.

## Einmalige Einrichtung (wenn der Maintainer sich für die Veröffentlichung entscheidet)

* **PyPI**: das Projekt mit einem [Trusted Publisher](https://docs.pypi.org/trusted-publishers/) für
  `gausstang/vRSI`, Workflow `release.yml`, Umgebung `pypi` anlegen. In GitHub wird kein API-Token gespeichert.
* **npm**: npm Trusted Publishing für das Paket `@vrsi/vrsi` mit demselben Repository und Workflow einrichten oder ein
  Automations-Token als Secret `NPM_TOKEN` der Umgebung `npm` hinterlegen. Die Veröffentlichung nutzt `--provenance`.
* In den Repository-Einstellungen die Umgebungen `pypi` und `npm` anlegen und „Required reviewers“ auf den Maintainer
  setzen.
* Zuerst TestPyPI ausprobieren (`repository-url: https://test.pypi.org/legacy/`).

Beachten Sie, dass npm-Provenance und PyPI-Attestierungen voraussetzen, dass das Quell-Repository zum Zeitpunkt der
Veröffentlichung öffentlich ist; entscheiden Sie vor dem ersten Release über die Sichtbarkeit des Repositorys.

## Änderungsaudit, Manifest und Signatur

Kunden prüfen Pakete gegen ein signiertes Manifest ([verify-package.md](verify-package.md)).

* Vor dem Bauen: `python tools/change_audit/change_audit.py check --release` muss bestehen ([engineering.md](engineering.md)).
* Nach dem Bauen: `python tools/release/make_release.py manifest dist` schreibt `dist/vrsi-<version>.manifest.json`. Der Release-Workflow tut dasselbe.
* Auf dem eigenen Rechner des Maintainers: `python tools/release/make_release.py sign dist/vrsi-<version>.manifest.json vrsi-release.key` schreibt die `.sig`-Datei. Es verweigert die Signatur, wenn das
  Manifest Probleme im Änderungsaudit meldet. Manifest und `.sig`-Datei mit den Paketen weitergeben.
* Einmalig: `python tools/release/make_release.py keygen vrsi-release.key vrsi-release.pub` erzeugt den Release-Schlüssel (braucht `vrsi[crypto]`). `vrsi-release.key` und seine Passphrase
  offline aufbewahren, mit Sicherungskopie, nie im Repository und nie in CI. `vrsi-release.pub` und seinen
  Fingerabdruck an mindestens zwei Stellen veröffentlichen. Ein verlorener oder offengelegter Schlüssel bedeutet
  einen neuen Schlüssel und eine Mitteilung an jeden Kunden.
