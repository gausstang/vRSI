"""``vrsi import-*``: read what training and evaluation tools left on disk into a store."""

from __future__ import annotations

import argparse
from typing import Any, Callable

from ..core.recorder import Recorder
from ..i18n import tr as _
from .common import EXIT_OK, key_options, read_policy, read_secret


def _recorder(a: argparse.Namespace) -> Recorder:
    return Recorder(a.store, run=a.run, source="imp", passphrase=read_secret(a), zero_trust=read_policy(a))


def cmd_import_adapter(a: argparse.Namespace) -> int:
    from ..adapters.peft import record_adapter_dir
    quant = {"bits": a.quant_bits} if a.quant_bits is not None else None
    with _recorder(a) as rec:
        got = record_adapter_dir(rec, a.dir, base=a.base, quant=quant, label=a.label)
    print(_("training %s: %d log records imported") % (got["train"], got["logs"]))
    print(_("adapter artifact: %s") % (got["artifact"] or _("not recorded (no single weight file)")))
    if quant is None:
        print(_("quantisation is not stored in an adapter directory: pass --quant-bits "
                "if the base model was quantised (QLoRA)"))
    return EXIT_OK


def cmd_import_train(a: argparse.Namespace) -> int:
    from ..adapters.train_dir import record_train_dir
    with _recorder(a) as rec:
        got = record_train_dir(rec, a.dir, base=a.base, base_model=a.base_model, label=a.label)
    print(_("training %s: %d log records imported") % (got["train"], got["logs"]))
    if got["state_file"]:
        print(_("trainer state read from: %s") % got["state_file"])
    else:
        print(_("no trainer_state.json in the directory or its checkpoints: no loss curve imported"))
    print(_("weights artifact: %s") % (got["artifact"] or _("not recorded (no single weight file)")))
    return EXIT_OK


def cmd_import_scalars(a: argparse.Namespace) -> int:
    from ..adapters.scalars import record_scalars
    with _recorder(a) as rec:
        got = record_scalars(rec, a.file, train=a.train, fmt=a.format, step=a.step, epoch=a.epoch,
                             columns=a.columns.split(",") if a.columns else None, trainer=a.trainer,
                             base=a.base, base_model=a.base_model, label=a.label)
    print(_("training %s: %d log records imported") % (got["train"], got["logs"]))
    if got["new"]:
        print(_("a new train record was written; pass --train %s to add another file to it") % got["train"])
    if got["skipped"]:
        print(_("%d lines skipped: no whole step number of at least 0 in column %s") % (got["skipped"], a.step))
    return EXIT_OK


def cmd_import_lm_eval(a: argparse.Namespace) -> int:
    from ..adapters.lm_eval import record_samples
    with _recorder(a) as rec:
        got = record_samples(rec, a.file, artifact=a.artifact, split=a.split, task=a.task,
                             filters=a.filter.split(",") if a.filter else None, scores=a.scores)
    print(_("task %s: %d documents") % (got["task"], got["items"]))
    for e in got["evals"]:
        kind = _("passed or failed per document") if e["binary"] else _("a score per document")
        print(_("evaluation %s: metric %s, %d documents, %s") % (e["id"], e["metric"], e["n"], kind))
    for flt, metric in got["left_out"]:
        print(_("metric %s (filter %s) left out: no document has a single number for it") % (metric, flt))
    if got["skipped"]:
        print(_("%d lines skipped: not an lm-eval sample") % got["skipped"])
    return EXIT_OK


def cmd_import_autoresearch(a: argparse.Namespace) -> int:
    from ..adapters.autoresearch import read_autoresearch, record_autoresearch
    # the file is read first: its metrics and their direction are declared when the run is created
    got = read_autoresearch(a.file, fmt=a.format, metric=a.metric, higher_is_better=a.higher_is_better)
    with Recorder(a.store, run=a.run, source="imp", passphrase=read_secret(a), zero_trust=read_policy(a),
                  metrics=got["metrics"]) as rec:
        out = record_autoresearch(rec, got, descriptions=a.descriptions)
    print(_("%d experiments: %d artifacts, %d measurements, %d kept, %d not kept")
          % (out["rows"], out["artifacts"], out["evals"], out["accepted"], out["rejected"]))
    print(_("%d decisions have a recorded comparison; each rests on one measurement per side") % out["compared"])
    if got["skipped"]:
        print(_("%d lines skipped: not a usable experiment entry") % got["skipped"])
    for what, value in got["left_out"].items():
        print(_("not imported: %s") % ("%s (%s)" % (what, value if isinstance(value, int) else ", ".join(value))))
    return EXIT_OK


def cmd_import_penguin(a: argparse.Namespace) -> int:
    from ..adapters.penguin import METRICS, read_scoreboard, record_scoreboard
    got = read_scoreboard(a.file, agent=a.agent, model=a.model)  # read first: nothing is written for a file that cannot be used
    with Recorder(a.store, run=a.run, source="imp", passphrase=read_secret(a), zero_trust=read_policy(a),
                  metrics=METRICS) as rec:
        out = record_scoreboard(rec, got, split=a.split)
    print(_("%d evaluations of %s on %s: %d versions, %d measurements holding %d run scores")
          % (out["evaluations"], got["agent"], got["model"], out["artifacts"], out["evals"], out["runs"]))
    print(_("averages in the file that differ from the average of the scores they stand for: "
            "%d of %d cases, %d of %d evaluations")
          % (got["differ"]["cases"], sum(len(e["cases"]) for e in got["evaluations"]),
             got["differ"]["evaluations"], out["evaluations"]))
    if got["skipped"]:
        print(_("%d entries skipped: out of shape") % got["skipped"])
    if got["other"]:
        print(_("%d entries not imported: another agent or model setting") % got["other"])
    return EXIT_OK


def _import_programs(a: argparse.Namespace, got: Any) -> int:
    """Write the programs a reader returned and say what was written."""
    from ..adapters.programs import record_programs
    with Recorder(a.store, run=a.run, source="imp", passphrase=read_secret(a), zero_trust=read_policy(a),
                  metrics=got["metrics"]) as rec:
        out = record_programs(rec, got)
    print(_("%d programs: %d artifacts, %d measurements, %d decisions; %d known by id only (no code in the files)")
          % (out["programs"], out["artifacts"], out["evals"], out["decisions"], out["by_id_only"]))
    if out["failed"]:
        print(_("%d evaluations failed before a score: recorded with their outcome, without a number") % out["failed"])
    if out["parent_missing"]:
        print(_("%d programs name a parent that is not in the files") % out["parent_missing"])
    if got["skipped"]:
        print(_("%d entries skipped: not a usable program") % got["skipped"])
    return EXIT_OK


def cmd_import_openevolve(a: argparse.Namespace) -> int:
    from ..adapters.openevolve import read_openevolve
    return _import_programs(a, read_openevolve(a.checkpoint, trace=a.trace, metric=a.metric,
                                               lower_is_better=a.lower_is_better))


def cmd_import_shinka(a: argparse.Namespace) -> int:
    from ..adapters.shinka import read_shinka
    return _import_programs(a, read_shinka(a.database))


def cmd_import_verl(a: argparse.Namespace) -> int:
    from ..adapters.verl import read_verl, record_verl
    got = read_verl(a.dir, metric=a.metric, lower_is_better=a.lower_is_better)
    with Recorder(a.store, run=a.run, source="imp", passphrase=read_secret(a), zero_trust=read_policy(a),
                  metrics=got["metrics"]) as rec:
        out = record_verl(rec, got)
    print(_("%d steps: %d artifacts, %d measurements holding %d sample scores of %d distinct samples")
          % (out["steps"], out["artifacts"], out["evals"], out["scores"], got["samples"]))
    if got["skipped"]:
        print(_("%d lines skipped: no text input or no number in the field") % got["skipped"])
    return EXIT_OK


def register(sub: Any) -> None:
    """Add the ``import-*`` commands to the top-level subparsers."""

    def command(name: str, help_: str, fn: Callable[[argparse.Namespace], int]) -> argparse.ArgumentParser:
        sp: argparse.ArgumentParser = sub.add_parser(name, help=help_, description=help_)
        sp.add_argument("store", help=_("path to a vRSI store directory"))
        key_options(sp)
        sp.set_defaults(fn=fn)
        return sp

    sp = command("import-adapter", _(
        "import a PEFT adapter directory (LoRA, QLoRA): settings, loss curve and weight file hash"),
        cmd_import_adapter)
    sp.add_argument("dir", help=_("directory holding adapter_config.json"))
    sp.add_argument("--run", required=True)
    sp.add_argument("--base", help=_("artifact id of the base weights, if recorded"))
    sp.add_argument("--label")
    sp.add_argument("--quant-bits", type=int, choices=[4, 8],
                    help=_("bits the base model was quantised to during training (QLoRA)"))

    sp = command("import-train", _(
        "import the output directory of a full fine-tuning: loss curve and weight file hash"),
        cmd_import_train)
    sp.add_argument("dir", help=_("output directory of the training, or one of its checkpoint directories"))
    sp.add_argument("--run", required=True)
    sp.add_argument("--base", help=_("artifact id of the base weights, if recorded"))
    sp.add_argument("--base-model", help=_("name of the base model (of a path only the last part is stored)"))
    sp.add_argument("--label")

    sp = command("import-scalars", _(
        "import a training log of numbers per step from a JSONL or CSV file"), cmd_import_scalars)
    sp.add_argument("file", help=_("JSONL file (one object per line) or CSV file (with a header row)"))
    sp.add_argument("--run", required=True)
    sp.add_argument("--train", help=_("id of the train record to add the numbers to (default: write a new one)"))
    sp.add_argument("--format", choices=["jsonl", "csv", "tsv"], help=_("file format (default: by the file extension)"))
    sp.add_argument("--step", default="step", help=_("column holding the step number (default: step)"))
    sp.add_argument("--epoch", help=_("column holding the epoch"))
    sp.add_argument("--columns", help=_("comma-separated columns to import (default: every column with a number)"))
    sp.add_argument("--trainer", help=_("name of the training tool, for a new train record"))
    sp.add_argument("--base", help=_("artifact id of the base weights, if recorded"))
    sp.add_argument("--base-model", help=_("name of the base model (of a path only the last part is stored)"))
    sp.add_argument("--label")

    sp = command("import-lm-eval", _(
        "import per-document results from an lm-evaluation-harness samples file"), cmd_import_lm_eval)
    sp.add_argument("file", help=_("samples_<task>_<time>.jsonl written by lm_eval --log_samples"))
    sp.add_argument("--run", required=True)
    sp.add_argument("--artifact", required=True, help=_("artifact id of the evaluated weights or adapter"))
    sp.add_argument("--split", required=True,
                    help=_("split these documents count as in this run, for example dev or holdout"))
    sp.add_argument("--task", help=_("task name (default: from the file name)"))
    sp.add_argument("--filter", help=_("comma-separated lm-eval filters to import (default: all)"))
    sp.add_argument("--scores", action="store_true",
                    help=_("record every metric as scores, also one whose values are all 0 or 1"))

    sp = command("import-autoresearch", _(
        "import the experiment log of an autoresearch loop: results.tsv or .auto/log.jsonl"),
        cmd_import_autoresearch)
    sp.add_argument("file", help=_("results.tsv of karpathy/autoresearch or .auto/log.jsonl of pi-autoresearch"))
    sp.add_argument("--run", required=True)
    sp.add_argument("--format", choices=["tsv", "jsonl"], help=_("file format (default: by the file extension)"))
    sp.add_argument("--metric", help=_(
        "TSV column holding the number (default: the first column that is not commit, status or description)"))
    sp.add_argument("--higher-is-better", action="store_true",
                    help=_("a higher number is the better one (TSV; default: a lower one)"))
    sp.add_argument("--descriptions", action="store_true",
                    help=_("store the description of each row in the artifact label (default: not stored)"))

    sp = command("import-penguin", _(
        "import the evaluations of a PenguinHarness scoreboard.yaml: the score of every run per case"),
        cmd_import_penguin)
    sp.add_argument("file", help=_("scoreboard.yaml of a PenguinHarness benchmark"))
    sp.add_argument("--run", required=True)
    sp.add_argument("--agent", help=_(
        "agent to import, where the scoreboard holds several (an entry without agent_id is named -)"))
    sp.add_argument("--model", help=_(
        "model setting to import, as provider/model_id@thinking_level, where the scoreboard holds several"))
    sp.add_argument("--split", default="dev", help=_("split the cases count as in this run (default: dev)"))

    sp = command("import-openevolve", _(
        "import the programs of an OpenEvolve checkpoint: code hashes, lineage and the score of each program"),
        cmd_import_openevolve)
    sp.add_argument("checkpoint", help=_("checkpoint_<N> directory of an OpenEvolve run (holds programs/ and metadata.json)"))
    sp.add_argument("--run", required=True)
    sp.add_argument("--trace", help=_(
        "evolution_trace.jsonl of the same run: adds the programs that are no longer in the checkpoint"))
    sp.add_argument("--metric", default="combined_score", help=_("metric to import (default: combined_score)"))
    sp.add_argument("--lower-is-better", action="store_true",
                    help=_("a lower number is the better one (default: a higher one)"))

    sp = command("import-shinka", _(
        "import the programs of a ShinkaEvolve database: code hashes, lineage, score and correctness of each program"),
        cmd_import_shinka)
    sp.add_argument("database", help=_("programs.sqlite in the results directory of a ShinkaEvolve run"))
    sp.add_argument("--run", required=True)

    sp = command("import-verl", _(
        "import the per-sample validation files of a verl training: the score of every sample at every step"),
        cmd_import_verl)
    sp.add_argument("dir", help=_("validation_data_dir of a verl run (holds <step>.jsonl files)"))
    sp.add_argument("--run", required=True)
    sp.add_argument("--metric", default="score", help=_("field holding the number to import (default: score)"))
    sp.add_argument("--lower-is-better", action="store_true",
                    help=_("a lower number is the better one (default: a higher one)"))
