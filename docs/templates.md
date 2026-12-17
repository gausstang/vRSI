# Templates: connect and show one kind of RSI loop

**English** · [简体中文](zh-CN/templates.md) · [日本語](ja/templates.md) · [한국어](ko/templates.md) · [Español](es/templates.md) · [Deutsch](de/templates.md) · [Français](fr/templates.md)

RSI loops differ: one rewrites prompts, one trains weights, one is an agent harness calling tools. A **template** describes one kind of loop: which adapters report it and which stages its diagram has. It is one CSV file and holds data only: no code, no formula, nothing about one machine. Choosing a template changes nothing in the loop; vRSI still only records and shows what the loop reports.

## 1. Use a template

```bash
vrsi template list                               # built-in templates and yours
vrsi template show hf-lora                       # sources, adapters on this machine, stages
vrsi template use hf-lora ./store --run exp-1    # record the template for the run
```

`vrsi template use` writes a `template` record into the run (the template's identifier and the SHA-256 of its content) and, for sources that call the recorder themselves, an `adapter` record with what the template says they report. Then it prints, per source, what to do next. A template never installs or downloads an adapter:

| shown as | meaning |
|---|---|
| built in | the adapter ships with vRSI; the line shows the command to run or the Python call |
| installed | a package you installed registers the adapter. Its code is loaded only when you name it: `vrsi.attach(..., allow=["name"])` |
| no adapter | nothing on this machine reports that source. The line shows the `vrsi adapter new ...` command that starts one with the [Adapter SDK](adapter-sdk.md). The run still records what the other sources report |

In Python, `vrsi.attach` does the same and returns the recorder and the adapter objects:

```python
import vrsi

with vrsi.attach("hf-lora", "./store", run="exp-1") as run:
    trainer.add_callback(run.adapter("trainer"))   # trainer: your transformers.Trainer
    trainer.train()

with vrsi.attach("generic", "./store", run="exp-2") as run:
    a = run.rec.artifact("prompt v1", kind="prompt")   # run.rec is a vrsi.Recorder in observe mode
```

The dashboard draws a run that was set up from a template with that template: its boxes, arrows, positions and icons, filled with the numbers of the run's records (`vrsi serve`, `vrsi report`). It uses exactly the version the run recorded; when this machine does not hold that version, it says so and draws nothing from another one. The diagram derived from the records alone stays below it.

## 2. Built-in templates

| template | loop | adapters | status |
|---|---|---|---|
| `generic` | a loop that calls the recorder itself: propose, candidates, evaluate, compare, decide, accepted | `record-api` | `experimental` |
| `selftrain` | a loop that trains its own next weights; training stages optional, through the Hugging Face callback | `record-api`, `hf-trainer` | `experimental` |
| `hf-lora` | one training with Hugging Face Trainer and LoRA / QLoRA; a finished adapter directory can be imported | `hf-trainer`, `peft-dir` | `experimental` |
| `claude-code` | tool calls of a Claude Code session, by outcome | `claude-code` | `experimental` |
| `sft-data` | supervised fine-tuning with a data recipe per round: data, training, weights, evaluation, decision; training and evaluation can be imported from files | `record-api`, `hf-trainer`, `train-dir`, `scalar-log`, `lm-eval-samples` | `experimental` |
| `kernel-opt` | kernel optimisation: kernel versions, correctness and latency per test shape, decision, correctness on holdout shapes ([guide](kernel-optimisation.md)) | `record-api` | `experimental` |

All six are marked `experimental`: their adapters were tested (see [Recording training and tool calls](adapters.md)), but no template has yet been run end to end against a named framework version. A template becomes `verified` only with `tested_with` naming that version.

## 3. Your own templates

```bash
vrsi template new my-loop --from generic         # your copy, version 1
vrsi template export my-loop my-loop.csv         # edit this file in a spreadsheet or an editor
vrsi template validate my-loop.csv               # lists every problem, saves nothing
vrsi template import my-loop.csv                 # saved as version 2
vrsi template show my-loop --store ./store --run exp-1   # the stages with the numbers of a run
```

Your templates live in a directory of your own (`VRSI_TEMPLATES`, else `vrsi/templates` under your configuration directory; `--library DIR` for one command). Saving never overwrites: each import is a new file `<id>/<number>-<hash>.csv`, and the highest number is the current one. Built-in templates are read-only; copy one under a new identifier to change it. Sharing a template is sending the one CSV file.

## 4. The file

A row whose only cell is `[name]` starts a section, the next row is the section's header, the rows after it are its data. Comma, semicolon and tab are accepted as separator, with or without a byte order mark, so the file survives a spreadsheet in any locale.

```
[template]
key,value
format,vrsi-template/1
id,my-loop
name,t_name

[sources]
source,adapter,via,required,observes,roles
loop,record-api,api,yes,artifact eval decision,

[stages]
stage,label,record_type,where,expected,icon,x,y,group
candidate,s_candidate,artifact,,yes,,0,0,
accepted,s_accepted,decision,verdict=accept,optional,,1,0,

[edges]
from,to,kind,label
candidate,accepted,flow,

[tiles]
stage,metric,field,unit,order
candidate,count,,,1

[labels]
key,en,zh-CN,ja,ko,es,de,fr
t_name,My loop,,,,,,
s_candidate,Candidates,,,,,,
s_accepted,Accepted,,,,,,
```

| section | columns | meaning |
|---|---|---|
| `[template]` | `key,value` | `format`, `id`, `name` (a label key); optional `family`, `status`, `tested_with` |
| `[sources]` | `source,adapter,via,required,observes,roles` | one row per place the loop is observed: adapter name, how it attaches, whether the template needs it, the record types (and model-call roles) it reports |
| `[params]` | `source,param,type,required,default` | optional settings of a source: `str`, `int`, `float`, `bool` or `path`. A `path` has no default, since it belongs to one machine |
| `[stages]` | `stage,label,record_type,where,expected,icon,x,y,group` | boxes of the diagram: the record type a box holds, an optional filter, whether the loop is expected to report it, position |
| `[edges]` | `from,to,kind,label` | arrows between boxes: `flow`, `feedback` or `about` |
| `[tiles]` | `stage,metric,field,unit,order` | numbers shown in a box: `count`, or `latest`, `mean`, `min`, `max`, `sum` of one number field |
| `[labels]` | `key,en,zh-CN,ja,ko,es,de,fr` | every text shown, in up to seven languages; English is required, the others fall back to it |
| `[icons]` | `icon,path` | your own images for stages: a name and the path of a PNG or JPEG file on your machine |
| `[alerts]` | `alert,label,level,on,stage,from,to,metric,field,is,op,value` | your own rules for marking a stage or an arrow on the dashboard (section 4.1) |

vRSI ships a set of icons; `vrsi template show` of a built-in template shows their names in the `icon` column. For an icon of your own, add a row to `[icons]` with a name and the path of a PNG or JPEG file (at most 256 KiB; a relative path is taken from your template library) and use that name in `[stages]`. vRSI only reads the file; one it cannot show is named on the page and replaced by the default icon.

### 4.1 Your own rules: `[alerts]`

vRSI records and shows; it has no rule that says when a run is in trouble, and its built-in templates have none. If
you want the dashboard to mark something, you write the rule yourself in the `[alerts]` section of your template. The
state machine of the run ([debugging.md](debugging.md) section 11) then lists every rule with the number it read, and
colours the stage or arrow of a rule that holds. The page says that these are the rules of the template's author.
A rule only changes what is shown. It never stops, gates or changes your loop.

A rule reads **one number** from the records of the run, compares it with **one fixed value**, and names a level.

| column | meaning |
|---|---|
| `alert` | name of the rule, unique in the file |
| `label` | key in `[labels]`: the text shown for the rule |
| `level` | `info`, `warn` or `alarm`: blue, amber or red. You choose; vRSI attaches no meaning to it |
| `on` | what the rule reads: `stage`, `move`, `quiet` or `streak` (below) |
| `op`, `value` | the comparison: `lt` <, `le` ≤, `gt` >, `ge` ≥, `eq` =, `ne` ≠, and the number to compare with |

| `on` | reads | cells it uses |
|---|---|---|
| `stage` | a number of a stage, exactly as a tile shows it | `stage`, `metric` (`count`, `latest`, `mean`, `min`, `max`, `sum`), `field` (not for `count`) |
| `move` | how often the log went from one stage directly to another | `from`, `to` |
| `quiet` | seconds since the latest record of the run, or of one stage | `stage` (optional) |
| `streak` | how many of the latest records of a stage in a row have a given text in a field; `!text` means anything but that text | `stage`, `field`, `is` |

Cells a kind of rule does not use stay empty. Example:

```
[alerts]
alert,label,level,on,stage,from,to,metric,field,is,op,value
low,a_low,warn,stage,evaluate,,,latest,mean,,lt,0.6
rej,a_rej,alarm,streak,decide,,,,verdict,!accept,ge,3
back,a_back,info,move,,evaluate,candidate,,,,gt,0
quiet,a_quiet,alarm,quiet,,,,,,,gt,600
```

The first rule holds while the latest evaluation has a mean below 0.6; the second when the three latest decisions
were not `accept`; the third as soon as an evaluation was directly followed by a new candidate; the fourth when no
record arrived for ten minutes.

* A rule whose number does not exist yet (a mean over no records) is shown as *nothing to read yet*. It neither holds
  nor fails.
* A `quiet` rule is evaluated by the live dashboard only: it needs the time of reading. The offline report and the
  look-back slider do not evaluate it. The live page reads the state machine again every 30 seconds for it.
* There is no rule by round ("no improvement for N rounds"): the data format does not name rounds. `streak` over the
  decisions is the closest that the records support.
* Rules are part of the template's version: a template with other rules has another hash. A template without
  `[alerts]` keeps the hash it had before this section existed.
* The rules are read by the dashboard of the machine that holds the template. They are not sent to the central node.

## 5. Rules of the file

- Reading is strict. An unknown section, column, key, record type or field, or a reference to a stage, source or label the file does not define, makes the whole file invalid. Nothing is saved from an invalid file, and every problem is listed with section, row and column.
- A cell that a spreadsheet would run as a formula (it starts with `=`, `+`, `-` or `@`, also in full-width form) is rejected, not escaped. Only number columns may start with a minus sign.
- `where` is equality only, on text fields of the record type: `role=proposer`, `verdict=accept`, `kind=adapter`; several conditions are joined with `;`.
- A tile is a plain fact of the records in its box. `field` is a number field of the record type, or `map.key` such as `metrics.loss`. With no value the tile is empty, never 0.
- The content hash covers the rows, not the layout: saving again with another separator, quoting or row order does not change it. The `template` record in the log carries this hash, so a reader can tell which version a run was set up with.
- Limits: 1 MiB per file, 500 stages, 2000 edges, 2000 characters per cell.

## 6. Not there yet

- The page cannot edit templates yet; change them with export and import.
- There is no template for GEPA, ACE, OpenEvolve, ShinkaEvolve or LLaMA-Factory yet: they need adapters that do not exist yet.
- There is no command that watches a directory of files a loop writes.
