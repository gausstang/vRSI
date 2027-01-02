# Engineering-Handbuch

[English](../engineering.md) · [简体中文](../zh-CN/engineering.md) · [日本語](../ja/engineering.md) · [한국어](../ko/engineering.md) · [Español](../es/engineering.md) · **Deutsch** · [Français](../fr/engineering.md)

vRSI wird von oben nach unten entwickelt. Jede Ebene gibt es, weil die Ebene darüber sie verlangt, und sie wird
gegen diese geprüft. Eine Änderung, die nicht benennen kann, welche höhere Ebene sie verlangt, wird nicht gemacht.

## 1. Die Ebenen

| # | Ebene | was sie festlegt | wo es steht | wer entscheidet |
|---|---|---|---|---|
| 1 | Auftrag | eine sichere Community für RSI-Überwachung und allgemeinen RSI-Datenfluss; vRSI zeichnet getreu auf und zeigt an, urteilt nicht und nimmt nicht an der Schleife teil | [README](../../README.de.md) | Projektverantwortlicher |
| 2 | Anforderungen | was immer gelten muss (Abschnitt 2) | diese Datei | Projektverantwortlicher |
| 3 | Architektur | die Pakete und welches welches importieren darf; das Datenformat | [CONTRIBUTING](../../CONTRIBUTING.md), [data-format.md](data-format.md) | Maintainer; beim Format der Verantwortliche |
| 4 | Änderung | der Grund, die Dateien, die für Nutzer sichtbare Wirkung | ein Änderungsprotokoll in `audit/changes/`, `CHANGELOG.md` | Autor |
| 5 | Code und Tests | die Umsetzung und der Nachweis, dass sie funktioniert | `src/`, `tests/` | Autor |
| 6 | Verifikation | die Qualitätsprüfungen (Abschnitt 4) | Ergebnisse im Änderungsprotokoll | Werkzeuge |
| 7 | Review | eine zweite Person nimmt die Änderung an | das Review im Änderungsprotokoll | Reviewer |
| 8 | Release | welche Paketdateien das Release sind | signiertes Manifest ([releasing.md](releasing.md)) | Projektverantwortlicher |
| 9 | Kunde | das erhaltene Paket ist das veröffentlichte Paket | [verify-package.md](verify-package.md) | Kunde |

## 2. Anforderungen

| Id | Anforderung | geprüft durch |
|---|---|---|
| R1 | Compliance zuerst (DSGVO): standardmäßig keine Rohinhalte; personenbezogene Daten bleiben lokal und lassen sich löschen | `tests/dashboard/test_gdpr_dashboard_cli.py`, `docs/gdpr.md` |
| R2 | Getreue, manipulationserkennende Aufzeichnung: jede Änderung an einem Log wird erkannt | `tests/core/test_store.py`, `tests/core/test_conformance.py` |
| R3 | Keine Telemetrie; das Netz wird nur genutzt, wenn der Nutzer es startet, dann mit TLS 1.3 und fest hinterlegten Zertifikaten | `tests/test_layout.py`, `packages/vrsi-center/tests/test_center.py` |
| R4 | Beide Dashboards verlangen eine Anmeldung; Passwörter werden als gesalzene scrypt-Hashes gespeichert | `tests/security/test_accounts.py` |
| R5 | Der Kern hat keine Fremdabhängigkeit und läuft ab Python 3.8, auch auf ARM | `pyproject.toml`, `scripts/test-matrix.sh` |
| R6 | Das Datenformat ist streng und versioniert: unbekannte Typen werden abgelehnt | `tests/core/test_schema.py`, `docs/data-format.md` |
| R7 | Jede angezeigte Zahl lässt sich bis zu den Rohdatensätzen zurückverfolgen | `tests/core/test_trace.py` |
| R8 | Quellcode nach Zuständigkeit geordnet; ein Paket importiert nur, was seine Regel erlaubt | `tests/test_layout.py` |
| R9 | Oberfläche, Kommandozeile und Dokumentation in sieben Sprachen | `tests/test_i18n.py` |
| R10 | Kein Code, der tot, ungültig oder nicht erklärbar ist | `pyproject.toml` (Lint-Regeln), Review-Liste in Abschnitt 3 |
| R11 | Jede Änderung wird protokolliert, geprüft und reviewt | `tools/change_audit/change_audit.py`, `tests/tools/test_change_audit.py` |
| R12 | Ein Kunde kann prüfen, dass ein Paket vollständig, unverändert und von den Maintainern ist | `tools/verify/vrsi_verify.py`, `tests/tools/test_verify_package.py` |
| R13 | Nichts wird ohne Entscheidung des Projektverantwortlichen veröffentlicht | `docs/releasing.md`, `.github/workflows/release.yml` |
| R14 | Jede Änderung aktualisiert die Produktkarte und die Versionshinweise, oder ihr Protokoll nennt den Grund, warum sie unverändert bleiben | `tools/change_audit/change_audit.py`, `docs/spec-card.md` |
| R15 | Eine Ausgaberegel: Ein Befehl gibt sein Ergebnis auf der Standardausgabe und seine Fehler auf der Standardfehlerausgabe aus; jede andere Ausgabe läuft über `logging.getLogger(__name__)` in einem Format (`docs/debugging.md`, „Das Log“) | ruff-Regeln `T20`, `TID251`, `LOG`, `G` (`pyproject.toml`), `tests/test_logging.py` |

Eine neue Anforderung bekommt die nächste Id und eine Prüfung. Eine Anforderung mit schwacher Prüfung steht in
Abschnitt 7.

## 3. Der Weg einer Änderung

1. **Grund.** Eine Anforderung von oben, ein Befund (zum Beispiel eine Id aus einem Auditbericht) oder eine
   Entscheidung des Projektverantwortlichen. Er kommt ins Änderungsprotokoll.
2. **Eine logische Änderung.** Klein genug, dass ein Reviewer sie vollständig lesen kann.
3. **Tests mit der Änderung.** Zu einer Korrektur gehört ein Test, der ohne sie fehlschlägt.
4. **Dokumentation** in den sieben Sprachen und ein Eintrag in `CHANGELOG.md`, wenn Nutzer die Änderung sehen.
5. **Protokoll.** `python tools/change_audit/change_audit.py record --id 20261208-short-name --title ... --reason ... --author ...`
   führt die Qualitätsprüfungen aus und schreibt das Protokoll. Schlägt eine Prüfung fehl, wird nichts protokolliert.
6. **Review** durch jemand anderen als den Autor, zuerst die als hohes Risiko markierten Dateien, danach
   `python tools/change_audit/change_audit.py review ID --reviewer NAME --notes ...`.
7. **Übergeben** nur, wenn `change_audit.py check` besteht; **veröffentlichen** nur, wenn `check --release` besteht.

Der Reviewer prüft:

* der Grund trägt, und die Änderung tut nicht mehr, als der Grund verlangt;
* jede neue Zeile wird in irgendeinem Fall ausgeführt, und ihr Zweck geht aus dem Code oder einem Kommentar hervor;
* keine neue Abhängigkeit, keine neue Netznutzung, keine Rohinhalte in Datensätzen, keine personenbezogenen Daten
  in Logs;
* Fehler werden dort behandelt, wo sie auftreten, mit einer Meldung, die sagt, was zu tun ist;
* Tests prüfen Verhalten (sie würden fehlschlagen, wenn der Code falsch wäre);
* die Dokumentation sagt, was der Code tut.

## 4. Qualitätsprüfungen

| Prüfung | Befehl | läuft |
|---|---|---|
| alle vier unten, danach das Änderungsaudit | `python tools/change_audit/change_audit.py gates` | vor einem Pull Request (dieselben Prüfungen wie bei einem Protokoll und in CI) |
| Tests, mit einer Untergrenze für die Zweigabdeckung (`fail_under` in `pyproject.toml`) | `python -m pytest -q --cov` | bei jedem Protokoll; CI auf jedem unterstützten Python und System (Abdeckung in einem Job) |
| Lint, mit Sicherheitsregeln | `ruff check src tests scripts tools examples packages` | bei jedem Protokoll; CI |
| Typen | `mypy` | bei jedem Protokoll; CI |
| Sicherheitsprüfung | `bandit -q -r src/vrsi packages/vrsi-center/src -ll` | bei jedem Protokoll; CI, die auch `pip-audit` ausführt |
| Aufbau | `tests/test_layout.py` | mit den Tests |
| Formatkonformität | `python scripts/make_conformance.py` und kein Unterschied in `conformance/` | CI; von Hand, wenn sich Store oder kanonische Form ändern |
| Python 3.8 bis 3.15 | `scripts/test-matrix.sh` | vor einem Release |
| Robustheit und Leistung | Skripte in `tools/audit/` | vor einem Release |
| Änderungsaudit | `python tools/change_audit/change_audit.py check` | CI; `tools/hooks/pre-push`; `--release` vor einem Release |

## 5. Änderungsaudit

```
audit/baseline.json     der auditierte Ausgangszustand: SHA-256 jeder Datei
audit/changes/ID.json   ein Protokoll je Änderung
```

Ein Protokoll enthält: Id, Titel, Grund, Art, Autor, Zeit, den Commit, auf dem gearbeitet wurde, jede geänderte
Datei mit ihrem SHA-256 davor und danach, die als hohes Risiko markierten Dateien (Sicherheit, Kern, Zentralknoten,
Format, Release- und Audit-Werkzeuge, CI), das Ergebnis jeder Qualitätsprüfung und das Review (Reviewer, Zeit,
Notizen und den Hash des Protokolls, wie es reviewt wurde).

`check` belegt:

* jede Datei ist genau in dem Zustand, zu dem Ausgangszustand und Protokolle führen; keine Datei wurde also
  außerhalb eines Protokolls geändert, hinzugefügt oder entfernt;
* die Protokolle schließen lückenlos aneinander an;
* ein reviewtes Protokoll wurde danach nicht bearbeitet;
* mit `--release`: jedes Protokoll ist von jemand anderem als seinem Autor freigegeben.

`check` belegt nicht, dass der Reviewer sorgfältig gelesen hat oder wer einen Namen eingetippt hat. Die Identität
kommt aus der Signatur des Release ([verify-package.md](verify-package.md)). Es funktioniert ohne git und ohne
Hosting-Dienst; mit git den Hook einmal einschalten: `git config core.hooksPath tools/hooks`.

Protokolle enthalten die Namen von Autoren und Reviewern. Das sind personenbezogene Daten, die das Projekt
aufbewahrt, um über seine Änderungen Rechenschaft zu geben; wer beiträgt, darf ein Kürzel verwenden.

## 6. Release

Schritte und Release-Schlüssel: [releasing.md](releasing.md). Was Kunden mit dem Ergebnis tun:
[verify-package.md](verify-package.md).

## 7. Bekannte Lücken (2026-12-29)

* Es gibt einen Release-Schlüssel (seit dem 2026-12-10, Fingerabdruck in [verify-package.md](verify-package.md)); jedes
  Release seit 0.1.0a1 ist damit signiert. Er liegt auf dem Rechner des Projektverantwortlichen; es gibt keinen
  zweiten Unterzeichner und kein Verfahren, ihn zu ersetzen.
* Namen in Änderungsprotokollen sind getippt, nicht signiert.
* `pip-audit` (bekannte Sicherheitsmeldungen zu Abhängigkeiten) braucht das Netz und läuft nur in CI.
* Zwei Funktionen sind weit komplexer als der Rest (`_semantic`, `verify_store`); dort ist R10 schwer zu reviewen.
* Zwischen zwei Veröffentlichungen kann die Dokumentation auf Japanisch, Koreanisch, Spanisch, Deutsch und Französisch
  hinter den englischen und chinesischen Seiten zurückliegen (Entscheidung des Projektverantwortlichen, 2026-12-08).
  Keine Prüfung vergleicht den Inhalt der Übersetzungen; sie auf den Stand zu bringen ist ein Schritt der
  Release-Checkliste.
* Die gehostete CI läuft erst seit dem 2026-12-10 bei jedem Push in das öffentliche Repository. Davor liefen die
  Prüfungen nur, wenn eine Änderung protokolliert wurde.
* GitHub Actions sind auf einen Commit festgelegt (die Version steht in einem Kommentar daneben); Dependabot schlägt
  Aktualisierungen vor. Die Robustheits- und Leistungsskripte in `tools/audit/` laufen vor einem Release von Hand,
  nicht in CI.
