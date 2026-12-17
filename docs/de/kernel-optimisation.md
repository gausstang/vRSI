# Eine Kernel-Optimierungsschleife aufzeichnen

[English](../kernel-optimisation.md) · [简体中文](../zh-CN/kernel-optimisation.md) · [日本語](../ja/kernel-optimisation.md) · [한국어](../ko/kernel-optimisation.md) · [Español](../es/kernel-optimisation.md) · **Deutsch** · [Français](../fr/kernel-optimisation.md)

Eine Kernel-Optimierungsschleife schreibt einen Kandidaten-Kernel (von Hand, mit einem Sprachmodell oder mit einer Suche), prüft ihn auf Korrektheit und Geschwindigkeit, behält ihn, wenn er besser ist, und beginnt mit dem behaltenen Kernel von vorn. Das ist dieselbe Schleife wie die Optimierung von Prompts oder Skills, daher zeichnet vRSI sie mit den vorhandenen Datensätzen auf. Diese Seite sagt, welcher Datensatz welche Tatsache enthält, und gibt die Zeilen an, die Sie Ihrem eigenen Benchmark-Harness hinzufügen. Ein vollständiges Beispiel, das auf einer CPU oder einer NVIDIA-GPU läuft, liegt in [examples/kernel_opt](../../examples/kernel_opt/README.md).

vRSI kompiliert, startet, misst oder prüft keinen Kernel und fügt keine Abhängigkeit von PyTorch, Triton oder CUDA hinzu. Ihr Harness misst; vRSI zeichnet auf, was es gemessen hat, damit sich jede Zahl später bis zu einer Testform zurückverfolgen und gegen die Hash-Kette prüfen lässt.

## 1. Welcher Datensatz welche Tatsache enthält

| Tatsache | Datensatz | Hinweise |
|---|---|---|
| die Testfälle (Form, Datentyp, Eingabebereich) | `item_index`, einer je Aufteilung | eine öffentliche ID je Fall, z. B. `M4096_N4096_K4096_bf16`; `public=True` speichert die IDs im Klartext |
| die Fälle, mit denen die Suche auswählt | Aufteilung `dev` | |
| Fälle, mit denen die Suche nie auswählt | Aufteilung `holdout` | Holdout-Budget und Leckregeln von vRSI gelten wie für jede andere Schleife |
| eine Kernel-Version | `artifact`, `kind="code"` | der Inhalt ist der Quelltext des Kernels mit seinen Build-Optionen; nur SHA-256 und Größe werden gespeichert, nie der Quelltext. `parents` nennt die Version, aus der er entstand, `op` die Änderung |
| korrekt oder nicht, je Fall | `eval`, Metrik `correct` | eine Liste von Wahrheitswerten in der Reihenfolge des Index |
| numerischer Fehler, je Fall | `eval`, Metrik `max_abs_err` | optional; nur die Fälle mit endlichem Wert aufzeichnen (eine Zuordnung von Fall-ID zu Wert) |
| Geschwindigkeit, je Fall | `eval`, Metrik `latency_us` | als `lower_is_better` deklarieren, damit Vergleiche eine kürzere Zeit als Gewinn zählen |
| wer gemessen hat | `evaluator` jedes `eval` | eine ID für Harness und Maschine: Hash des Benchmark-Skripts + GPU + Treiber + Bibliotheksversionen |
| behalten oder verwerfen | `decision` | Urteil und Begründung Ihrer Schleife; mit `base` und `metric` zeichnet vRSI auch den gepaarten Vergleich mit dem Elternteil auf |

Ein `eval`-Datensatz enthält eine Metrik, daher ergibt eine Bewertung eines Kernels zwei oder drei `eval`-Datensätze.

## 2. Die Zeilen für Ihren Harness

```python
import vrsi

METRICS = [{"name": "correct", "lower_is_better": False, "score_type": "binary"},
           {"name": "latency_us", "lower_is_better": True, "score_type": "continuous"}]
CASES = ["M1024_N1024_K1024_bf16", "M4096_N4096_K4096_bf16", "M8192_N1024_K4096_bf16"]
EVALUATOR = "gemm-bench-3f9a1c2e|RTX 5070 Ti|570.153|torch 2.9|triton 3.5"   # your harness + machine

with vrsi.attach("kernel-opt", "./store", run="gemm-search-1", metrics=METRICS) as run:
    rec = run.rec
    dev = rec.item_index("dev", CASES, public=True)
    start = rec.artifact(start_source, kind="code")
    for source, parent, change in my_search():                  # your proposer
        h = rec.artifact(source, kind="code", parents=[parent], op=change)
        ok, latency = my_bench(source, CASES)                   # your harness: lists aligned with CASES
        rec.eval(h, dev, ok, metric="correct", evaluator=EVALUATOR)
        rec.eval(h, dev, latency, metric="latency_us", evaluator=EVALUATOR)
        keep = all(ok) and my_gate(latency)                     # your rule, not vRSI's
        rec.decide(h, "accept" if keep else "reject", base=parent, metric="latency_us",
                   gate="correct-and-faster", reason="your reason in words")
```

`vrsi.attach("kernel-opt", ...)` zeichnet auf, dass der Lauf die eingebaute Vorlage `kernel-opt` verwendet; das Dashboard zeichnet deshalb ihr Diagramm: Kernel-Versionen, Korrektheit und Latenz auf den Dev-Fällen, Vergleich, Entscheidung, angenommen und abgelehnt sowie Korrektheit auf den Holdout-Fällen. Ohne Vorlage erstellen Sie einen `vrsi.Recorder` mit denselben `metrics`; die Datensätze sind dieselben.

Wenn der Quelltext vRSI überhaupt nicht durchlaufen darf, berechnen Sie den Hash selbst und übergeben `rec.artifact(hash="sha256:<hex>", kind="code", ...)`.

## 3. Was das zeigt

- **Ein Kernel, der im Mittel schneller, aber in einem Fall falsch ist.** `vrsi items STORE --metric correct` listet jeden Fall jeder Bewertung; die Item-Tabelle des Dashboards ebenso. Eine mittlere Beschleunigung verdeckt keinen Fall, der von richtig zu falsch wechselte.
- **Schneller auf den Dev-Fällen, nicht auf den Holdout-Fällen.** Bewerten Sie den Start-Kernel und den behaltenen Kernel auf der Holdout-Aufteilung; `vrsi items STORE --metric latency_us --split holdout` und der Vergleich der beiden zeigen es Fall für Fall.
- **Ein Wechsel von Harness oder Maschine.** Nennen zwei verglichene Bewertungen verschiedene Bewerter, warnt vRSI im Dashboard, im Bericht, in `vrsi compare` und in `vrsi items`. Ein während der Suche geändertes Benchmark-Skript oder ein Lauf auf einer anderen GPU oder einem anderen Treiber fällt dann auf, statt als Beschleunigung durchzugehen. Das funktioniert nur, wenn sich die Bewerter-ID mit Skript oder Maschine ändert; bilden Sie sie daher wie oben aus dem Hash des Skripts und dem Gerät.
- **Die Abstammung jedes Kernels**: aus welcher Version, durch welche Änderung, mit Korrektheit und Geschwindigkeit.

## 4. Grenzen

- vRSI zeichnet auf, was Ihr Harness meldet. Ob eine Messung belastbar ist (Aufwärmen, feste Taktrate, Zwischenspeicherung der Eingaben, Toleranz der Korrektheitsprüfung), liegt in der Verantwortung Ihres Harness.
- Die Latenz wird aufgezeichnet, weil sie in dieser Schleife die Punktzahl ist, die die Schleife optimiert. vRSI beobachtet nicht die Leistung eines Trainings- oder Serving-Systems.
- Die Vorlage ist als `experimental` markiert: Sie lief mit dem Beispiel in `examples/kernel_opt`, noch nicht mit einem benannten Framework für die Kernel-Suche.
