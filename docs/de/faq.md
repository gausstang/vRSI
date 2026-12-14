# Häufige Fragen

[English](../faq.md) · [简体中文](../zh-CN/faq.md) · [日本語](../ja/faq.md) · [한국어](../ko/faq.md) · [Español](../es/faq.md) · **Deutsch** · [Français](../fr/faq.md)

## Mein Programm startet mehrere Prozesse. Welcher bindet vRSI ein, und wie vermeide ich Konflikte?

Nur der Prozess, der entscheidet, zeichnet auf: die Steuerschleife, die einen Kandidaten erzeugt, seine Ergebnisse
sammelt und ihn annimmt oder ablehnt. Worker, Auswertungs-Unterprozesse und Modellserver öffnen den Store nicht; sie
geben ihre Ergebnisse an den Steuerprozess zurück, der sie mit `rec.eval(...)` und `rec.model_call(...)` aufzeichnet.
Threads im Steuerprozess dürfen seinen einen `Recorder` gemeinsam nutzen. Ein `Recorder` schreibt nur in dem Prozess,
der ihn geöffnet hat: Ein mit `fork` gestarteter Kindprozess erbt ihn, aber ein Schreibversuch über diese Kopie wird
mit `StoreLocked` abgewiesen (in `rec.errors` gezählt und protokolliert oder mit `strict=True` ausgelöst), sodass die
Hash-Kette intakt bleibt.

Unabhängige Schleifen (zwei Experimente, eine Schleife pro GPU) nutzen jeweils ein eigenes Store-Verzeichnis. Um
mehrere Stores auf einer Seite zu beobachten, senden Sie jeden an einen [Zentralknoten](center.md). Mehrere Prozesse,
die in einen Store schreiben, werden in dieser Version nicht unterstützt.

Beispiel und Einzelheiten: [Schnellstart, Abschnitt 7](quickstart.md#7-wenn-ihr-programm-mehrere-prozesse-startet).

## Was passiert, wenn ein zweiter Prozess denselben Store öffnet?

Er wird sofort abgewiesen; es wird nichts geschrieben und nichts zusammengeführt:

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked` ist eine Unterklasse von `vrsi.StoreError`. Dasselbe geschieht mit einem zweiten `Recorder` im selben
Prozess. Die Sperre wird frei, wenn der erste `Recorder` geschlossen wird oder sein Prozess endet, auch nach einem
Absturz. Befehle, die nur lesen (`vrsi serve`, `verify`, `report`, `items`, `metrics`, `vrsi-center uplink`),
funktionieren, während die Schleife schreibt.
