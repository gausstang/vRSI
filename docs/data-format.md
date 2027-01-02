# vRSI data format specification, `vrsi/0.1`

Status: **draft, normative for vRSI 0.1.x**. The key words MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119.
Translations: [简体中文](zh-CN/data-format.md) · [日本語](ja/data-format.md) · [한국어](ko/data-format.md) · [Español](es/data-format.md) · [Deutsch](de/data-format.md) · [Français](fr/data-format.md). If a translation differs, this English text wins.

The machine-readable schema is [`schema/vrsi-0.1.schema.json`](../schema/vrsi-0.1.schema.json) (JSON Schema draft 2020-12),
generated from `src/vrsi/core/schema.py`. The language-neutral conformance suite is in [`conformance/`](../conformance).

## 1. Goals

The format records the data flow of a recursive self-improvement (RSI) loop: candidates (artifacts), their lineage,
per-item evaluation results, paired statistics, accept/reject decisions, model-call metadata, and the reads a loop makes
when it reuses the data. It is designed to be:

* **Tamper-evident**: an append-only, hash-chained log; any edit, deletion, reordering or truncation is detectable.
* **Minimal and GDPR-friendly**: no raw text by default; identifiers that could relate to a person are keyed pseudonyms.
* **Portable**: UTF-8 JSON lines in RFC 8785 canonical form; no host byte order, no pickle, no library-specific encodings.
  A log written on an ARM board verifies byte-for-byte on x86 and in any language with SHA-256.
* **Mergeable**: every summary statistic is a sum, so data from many runs or machines aggregates with `GROUP BY ... SUM()`.
* **Model- and provider-neutral**: model calls are described by normalised metadata mapped to OpenTelemetry GenAI names.

## 2. Store layout

A *store* is a directory:

```
vrsi.json                store manifest (no secrets)
log/000001.jsonl         segment 1 (one record per line)
log/000001.ckpt          sidecar written when segment 1 is closed
log/000002.jsonl         ...
keys/                    secrets, owner-only, NEVER exported or committed
  pseudonym.key          32-byte HMAC key for pseudonyms
  000001.dek             wrapped data key of segment 1 (encrypted stores only)
  payload/<subject>.key  payload keys (payload store only)
payload/                 optional payload store, absent unless enabled
context/                 local debugging context files (§6.2 `env`); not part of the log, never exported
spool/                   tool calls a harness hook has reported and not yet written to the log (docs/adapters.md)
hook-errors.log          one line per failed hook call: time, event, exception class
.lock                    single-writer lock file
.gitignore               ignores keys/, payload/, index files, .lock
```

Segment file names are six decimal digits starting at `000001`, with no gaps. A new segment is opened when the current
one exceeds `segment_max_bytes` (default 64 MiB) and every time a writer starts (a writer never appends to a segment it
did not create).

### 2.1 Manifest `vrsi.json`

| key | type | meaning |
|---|---|---|
| `format` | string | `"vrsi/0.1"` |
| `store` | UUIDv7 string | store id, also written in every `seg` record |
| `created` | timestamp string | creation time (§3.4) |
| `writer` | string | software that created the store |
| `segment_max_bytes` | integer | rotation threshold |
| `enc` | object or `null` | encryption configuration (§8); `null` when not encrypted |
| `payload` | object | `{"enabled": bool, "encrypted": bool}` |

The manifest is configuration, not evidence. Verifiers MUST NOT trust it for integrity decisions (see §9).

### 2.2 Checkpoint sidecar `NNNNNN.ckpt`

JSON object written when a segment is closed: `seg`, `lines` (number of lines including the checkpoint record), `bytes`,
`last` (SHA-256 hex of the segment's final line), `next_seq`, and in zero-trust mode `mac` (§9). A verifier MUST report
an error when a sidecar exists and its `last` or `lines` disagree with the segment. It SHOULD also report a sidecar that
is not a JSON object, or whose `seg`, `bytes` or `next_seq` disagree with the segment.

## 3. Lines and encoding

### 3.1 Canonical JSON

Each line is one JSON object serialised with the **JSON Canonicalization Scheme, RFC 8785**, encoded as UTF-8, followed by a
single `\n` (0x0A). There is no BOM and no `\r`. Consequently:

* object keys are sorted by UTF-16 code units; no whitespace is emitted;
* strings escape only `"`, `\`, and U+0000-U+001F (`\b \f \n \r \t` short forms, otherwise `\u00xx` lower-case hex);
* numbers use the ECMAScript `Number.prototype.toString` form (`1`, `0.1`, `1e+21`, `5e-324`; `-0` is written `0`).

A verifier MUST re-serialise each parsed line and reject it if the bytes differ. Parsers MUST reject duplicate keys.

### 3.2 Numbers (I-JSON, RFC 7493)

* Integers MUST satisfy `|n| <= 2^53 - 1`. Larger integers MUST be encoded as decimal strings (as `tns` is).
  This includes integral values in `(2^53-1, 1e21)`, which RFC 8785 would print as plain digits.
* `NaN`, `Infinity` and `-Infinity` MUST NOT appear.
* Non-integers are IEEE 754 binary64.

### 3.3 Hashes and identifiers

| form | pattern | use |
|---|---|---|
| content hash | `sha256:` + 64 lower-case hex | unkeyed SHA-256 of non-personal content: code, prompt templates, configs, weights |
| pseudonym | `hmac:` + 64 lower-case hex | HMAC-SHA256 with the store's `keys/pseudonym.key`; for anything that may relate to a person |
| chain hash | 64 lower-case hex | SHA-256 of a raw line (`prev`, `last`) |
| record id | UUIDv7 (RFC 9562), lower-case, hyphenated | globally unique, time-ordered; idempotency key for exports |

Pseudonymised data is still personal data (EDPB Guidelines 01/2025). The pseudonym key MUST NOT be written to the log,
exports or reports. `run.pkey` carries a fingerprint (`sha256("vrsi-pkey-fp|" || key)`) so that consumers can tell whether two
stores share a pseudonym domain without learning the key.

### 3.4 Time

`ts` is UTC in the exact form `YYYY-MM-DDTHH:MM:SS.nnnnnnnnnZ` (nanoseconds, always 9 digits). `tns` is the same instant as
integer nanoseconds since the Unix epoch, written as a decimal **string** (it exceeds 2^53). They MUST agree.

### 3.5 Bitsets

Per-item binary results are bitsets. Item *i* (0-based position in the item index) is bit `i mod 8` (least significant bit
first) of byte `floor(i / 8)`. The byte string has `ceil(n / 8)` bytes; padding bits beyond `n` MUST be zero. On the wire it is
standard base64 with padding (RFC 4648 §4). Example: `n = 10`, items {0, 3, 8} set: bytes `09 01`, base64 `CQE=`.

## 4. Hash chain and sequence numbers

* `seq` is a global, gap-free counter over the whole store, starting at 0. It doubles as a **snapshot**: "the store at
  snapshot *s*" means all records with `seq < s`. Because the log is append-only, a snapshot never changes.
* `prev` is the SHA-256 (hex) of the **raw bytes of the previous line** (without its newline), across segment boundaries.
  The first line of the store has `prev` = 64 zeros.
* The hash is computed over the line exactly as stored: for encrypted records, over the ciphertext envelope (§8).

A verifier MUST check, in order of lines: valid JSON object; canonical bytes; `prev` equals the hash of the previous line;
`seq` equals the expected counter; schema validity (§6); unique `id`; segment structure (§5).

## 5. Segment structure

* Line 1 of every segment MUST be a `seg` record whose `seg` equals the file number and whose `store` equals the manifest id.
* A closed segment ends with a `checkpoint` record; no record may follow it in that segment. `count` is the number of lines
  in the segment before the checkpoint; `last` is the hash of the line before it (equal to the checkpoint's `prev`).
* A segment without a checkpoint is either the active segment (the last one) or was left by a writer that crashed. The latter
  is reported as a warning, not an error, because the chain still proves its content.
* **Torn tail**: if a writer crashed mid-line, the final bytes of the last segment lack a newline. They were never committed.
  The next writer truncates them and records `{"seg", "bytes", "sha256"}` of the removed bytes in the new `seg` record's
  `torn` field. Before repair a verifier reports the torn tail as an error.

## 6. Records

### 6.1 Envelope (every record)

| field | type | required | meaning |
|---|---|---|---|
| `v` | `"vrsi/0.1"` | yes | format version |
| `t` | string | yes | record type (§6.2) |
| `id` | UUIDv7 | yes | unique record id |
| `run` | name | yes (except `seg`, `checkpoint`) | run id; `[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}` |
| `seq` | integer | yes | global sequence number (§4) |
| `ts`, `tns` | string | yes | time (§3.4) |
| `prev` | hex64 | yes | chain hash (§4) |
| `pd` | `none` / `pseudo` / `ref` | yes | personal-data class: none; contains pseudonyms; contains payload references |
| `src` | `obs` / `inf` / `imp` | yes | provenance: observed live; inferred by an adapter; imported after the fact |
| `x` | object | no | extensions, keys `namespace/name` (e.g. `org.example/notes`), at most 32 |
| `inferred` | list of field names | no | fields of this record that the adapter inferred instead of observing them; each MUST be a field present in the record, envelope fields excluded |

**Strictness.** Unknown fields are errors. Unknown values are **omitted**, never filled with defaults (write no `tok.cache_r`
rather than `0` when a provider does not report it). Records are immutable; corrections are new records.

`pd` rules: a record holding any `hmac:` value MUST have `pd` = `pseudo` (or `ref`); a record holding a payload reference
MUST have `pd` = `ref`.

### 6.2 Record types

#### `seg` — segment header (written by the store)
| field | type | req | meaning |
|---|---|---|---|
| `seg` | int ≥ 1 | yes | segment number |
| `store` | UUIDv7 | yes | store id |
| `writer` | string ≤128 | yes | writer software and runtime |
| `enc` | `{alg, kid, dek}` | no | present in encrypted stores: algorithm, key id, SHA-256 of the wrapped-key file |
| `anchored` | bool | no | zero-trust: the checkpoint of this segment carries an anchor MAC |
| `torn` | `{seg, bytes, sha256}` | no | uncommitted bytes removed from the previous segment |

#### `run` — run declaration
| field | type | req | meaning |
|---|---|---|---|
| `mode` | `observe` / `reuse` | yes | observe = vRSI never feeds anything back; reuse = pull-only queries enabled |
| `name` | string ≤256 | no | human label |
| `framework` | `{name, version}` | no | the RSI system being observed |
| `reuse` | list of features | no | enabled reuse features (§7); MUST be empty in observe mode |
| `metrics` | list of `{name, lower_is_better, score_type, min?, max?, exact?}` | no | metric declarations; `score_type` ∈ binary, continuous, levels. `exact: true` declares that the score is deterministic and that the dev items are the complete target, not a sample (for example one optimisation instance); a positive dev gain then gives E2 without a significance test, and E2 is the highest level |
| `holdout_budget` | int | no | number of metered holdout uses allowed (§7.3) |
| `budget` | object | no | what the loop was given at the start: any of `usd`, `tokens`, `evals`, `secs`, `iterations` (at least one); see `run_end` |
| `retention_days` | int | no | payload retention period |
| `seed` | int | no | run seed |
| `config` | content hash | no | hash of the run configuration |
| `pkey` | content hash | no | pseudonym key fingerprint (§3.3) |
| `labels` | map name→string ≤256 | no | free labels (do not put personal data here) |
| `latents` | list of `{space, dtype, shape, encoder, layer?, pooling?}` | no | declarations of latent spaces (§6.3) |

#### `item_index` — ordered item list of a split
| field | type | req | meaning |
|---|---|---|---|
| `split` | `[a-z][a-z0-9_-]{0,31}` | yes | `search`, `dev` and `holdout` have defined leakage rules (§7.2); others allowed |
| `ver` | int ≥ 1 | yes | version within (run, split) |
| `n` | int | yes | number of items; MUST equal `len(items)` |
| `items` | list | yes | item ids: pseudonyms by default, or public ids when `pd` = `none` |
| `hash` | content hash | yes | SHA-256 of the canonical JSON of `items` |

Bit *i* of every result referencing this index is item `items[i]`.

#### `artifact` — candidate
| field | type | req | meaning |
|---|---|---|---|
| `hash` | content hash or pseudonym | yes | content address of the candidate; the content itself is never stored |
| `kind` | prompt, memory, skill, config, code, weights, adapter, workflow, data, other | yes | |
| `parents` | list of ids (≤64) | yes | lineage edges; MUST NOT contain `hash` |
| `op` | name | no | operator that produced it (mutation, crossover, reflect, ...) |
| `gen` | int | no | generation |
| `ctx` | content hash | no | hash of the proposer's context |
| `label` | string ≤200 | no | human label |
| `size` | int | no | content size in bytes |
| `train` | UUIDv7 | no | id of the `train` record of the training that produced this artifact |
| `shown` | list of ids (≤64) | no | other recorded artifacts the proposer was shown when it made this one, **besides its parents**: inspirations, examples taken from an archive or a list of best candidates. MUST NOT contain `hash` or an id of `parents`; ids are unique. Absent = the writer does not say |

#### `eval` — one evaluation of one artifact on one item index
| field | type | req | meaning |
|---|---|---|---|
| `artifact` | id | yes | evaluated artifact |
| `evaluator` | string ≤256 | yes | evaluator id (a content hash is recommended); readers warn when two paired evaluations name different ones ([debugging.md](debugging.md) section 12) |
| `split`, `index` | split, UUIDv7 | yes | split name and the `id` of the `item_index` record |
| `metric` | name | yes | |
| `n` | int | yes | equals the index's `n` |
| `k` | int ≥ 1 | yes | samples per item |
| `bits` / `counts` / `scores` | | exactly one, unless failed | per-item results: bitset (requires `k` = 1); success counts 0..k; numbers. Absent when the evaluation failed |
| `mask` | bitset | no | items actually evaluated; absent = all |
| `seed` | int | no | replicate seed (evidence level E3 needs ≥2 distinct seeds) |
| `mean` | number | yes, unless failed | mean over evaluated items (counts: successes / (k · items)). Absent when the evaluation failed |
| `cost` | `{usd, secs, tok_in, tok_out}` | no | |
| `outcome` | `ok` / `error` / `timeout` / `invalid` / `infra` | no | how the evaluation ended; absent = `ok`. Every other value means the candidate got **no score** |
| `error` | class name ≤128 | no | class or kind of the error that ended a failed evaluation (`ZeroDivisionError`, `TimeoutError`); never the message. Only with an `outcome` other than `ok` |
| `attempt` | int ≥ 1 | no | which attempt at these items this evaluation records; 1 = the first. Absent = the writer does not say |
| `after` | UUIDv7 | no | `id` of the `eval` record of the attempt this one follows; only with `attempt` ≥ 2 |
| `feedback` | `{kind, items?, hints?}` | no | what the evaluated system was shown about the previous attempt before it tried again; only with `attempt` ≥ 2 |

**Attempts and feedback.** A loop that lets the system answer an item, shows it something and lets it answer again
writes one `eval` per attempt: the same `artifact` and item index, `attempt` 1, 2, ..., each later one naming the one
before in `after`. `feedback.kind` is one of `none` (asked again, shown nothing), `verdict` (told only whether it was
right), `error` (an error message or the checker's output), `hint`, `reference` (the reference answer), `critique`
(a review by a model or a person), `other`. `feedback.items` is a bitset of the items that were shown something;
absent = the writer does not say which. `feedback.hints` lists, for exactly those items in index order, the content
hash (or pseudonym, then `pd` = `pseudo`) of what each was shown. The text of a hint is never stored. These fields are
facts the loop reports; vRSI derives nothing from them and compares attempts only by the recorded results.

**Failed before a score.** A candidate whose evaluation ended without a result is recorded as an `eval` with an
`outcome` other than `ok`: `error` (it raised or exited with an error), `timeout` (it ran out of time), `invalid` (a
check refused it before it was scored, for example it did not compile or a guard rejected it) or `infra` (the machine
or a service failed, not the candidate). Such a record has no `bits`, `counts`, `scores`, `mask` or `mean`: a score
the framework wrote only to stand for "no result" (for example 0.0) is not recorded as a score. `error` names the class
or kind of the error; the message is never stored, because it can hold personal data or the candidate's content.
Readers keep failed evaluations apart from scored ones: they count them (how many candidates failed, and how) and
leave them out of every mean, comparison and statistic. A failure of single items inside an evaluation that did
produce results stays in the results as the evaluator scored it. A proposal that produced no candidate at all has no
`artifact` to evaluate and is not an `eval`; it counts in `family_size` (§ `decision`).

#### `stats` — mergeable paired statistics, `d_i = cand_i − base_i`
`base`, `cand`, `split`, `metric`, `index`, `n`, `sum_d` (Σd), `sum_d2` (Σd²), `n10` (base right, candidate wrong),
`n01` (candidate right, base wrong), optional `log_e` (log e-value), `e_n`, `evals` (ids of the base eval and the candidate eval used, in that order; older logs list the candidate eval only).
For lower-is-better metrics the difference is sign-flipped so that positive always means "candidate better".
`base` MUST differ from `cand`; `n10 + n01 ≤ n`. All fields except `log_e` add component-wise when merging.
A `stats` record referenced by a `decision` describes one paired comparison on the single `index` it names;
replicates merged for evidence level E3 are not written into it.

#### `decision`
`artifact`, `verdict` (accept / reject / hold), `by` (rsi / human / gate), optional `base`, `gate`, `evidence` (E0–E4),
`stats` (id of the `stats` record), `reason` (≤500 chars; no personal data), `holdout_left`, `family`, `family_size`,
`p_adj`. vRSI records the loop's decision; it does not make it.

`evidence` is **vRSI's interpretation** of the recorded facts, not a recorded fact. It is absent by default: a writer
MUST NOT write it unless interpretation was explicitly enabled (`Recorder(interpret=True)`). Readers MUST NOT require it
and MUST present it as an interpretation, apart from the facts (`verdict`, `stats`, `p_adj`, the `eval` records). A reader
may compute a level from the facts on request; it then uses its own `alpha` (default 0.05), which may differ from the one
used for a stored level.

**Multiple candidates per step.** When a loop tests several candidates against the same base in one step (one proposer
round, one batch), the decisions of that step share a `family` name. `family_size` (≥ 1) is the number of hypotheses in
the step, **including proposals that produced no candidate** (they count as p = 1), so the correction can be recomputed
from the log alone. `p_adj` is the Benjamini–Hochberg adjusted one-sided dev p-value of `artifact` within the family.
When `p_adj` is present, evidence level E2 requires `p_adj ≤ alpha` (the loop's own level, e.g. its BH `q`) instead of
the single-test `p < alpha`; without a family, E2 is a single test and overstates evidence when many candidates are tried.

**Selection over a whole run.** When the loop finally picks its best candidate on the dev split, record that choice
as one more decision (best candidate against the starting artifact) whose `family` holds every candidate that was
scored on that split. E2 for the final choice then uses the p-value adjusted for the selection.

**Contradicted gains.** E1 needs a positive paired gain on a non-holdout split. When several non-holdout splits have
a paired comparison, the one with the most items decides (dev wins a tie). A gain on a smaller split (for example a
3-item minibatch) that the larger split does not confirm stays at E0 and the evidence result carries
`contradicted: true`.

#### `model_call` — metadata of one LLM call
| field | OTel GenAI attribute | meaning |
|---|---|---|
| `provider` | `gen_ai.provider.name` | normalised: openai, anthropic, gcp.gemini, deepseek, mistral_ai, local, ... |
| `model` / `model_resp` | `gen_ai.request.model` / `gen_ai.response.model` | requested and actual model |
| `tok.in` | `gen_ai.usage.input_tokens` | **includes** cached input (Anthropic's `input_tokens` + cache read + cache write) |
| `tok.out` | `gen_ai.usage.output_tokens` | |
| `tok.cache_r` / `tok.cache_w` | `gen_ai.usage.cache_read.input_tokens` / `cache_creation.input_tokens` | |
| `tok.reason` | `gen_ai.usage.reasoning.output_tokens` | |
| `params` | request attributes | temperature, top_p, top_k, max_tokens, seed, reasoning_effort |
| `finish`, `latency_ms` | response attributes | |
| `msgs_ref` | (messages) | payload reference only; message text is never in the log |
| `engine`, `weights_hash`, `role`, `artifact`, `cost` | — | inference engine, local weights hash, proposer/evaluator/judge, related artifact |

#### `train` — start of one training (full fine-tuning, LoRA, QLoRA ...)
Every field is optional: a field that is absent was not observed. vRSI stores no method label. A `peft` object says an adapter was trained; `peft.type` `LORA` together with a `quant` object is what is commonly called QLoRA.

| field | type | meaning |
|---|---|---|
| `base` | id | artifact id of the weights trained from |
| `base_model` | string ≤256 | base model name as the training tool gave it; of a local path only the last component |
| `base_rev` | string ≤128 | revision of the base model |
| `trainer` | {name, version} | training library |
| `peft` | object | adapter settings: `type` (required, e.g. `LORA`), `r`, `alpha`, `dropout`, `targets` (target modules), `bias`, `task`, `dora`, `rslora`, `save` (modules_to_save), `config` (SHA-256 of `adapter_config.json`) |
| `quant` | object | quantisation of the base model during training: `bits` (required), `type` (e.g. `nf4`), `double`, `compute`, `lib` |
| `hp` | object | hyperparameters: `lr`, `epochs`, `max_steps`, `batch`, `grad_accum`, `weight_decay`, `warmup`, `optimizer`, `scheduler`, `max_grad_norm`, `precision`, `seed` |
| `data` | object | training data: `n` (example count), `fingerprint`, `artifact` (id of a recorded `data` artifact); never the examples |
| `params` | object | parameter counts: `total`, `trainable` |
| `steps` | int | optimisation steps planned |
| `device` | string ≤64 | device the model was on |
| `label` | string ≤200 | human label |

#### `train_log` — numbers a training logged at one step
| field | type | meaning |
|---|---|---|
| `train` | UUIDv7 | id of the `train` record |
| `step` | int | optimisation step |
| `epoch` | number | epoch (may be fractional) |
| `metrics` | {name: number} | logged numbers by name (`loss`, `learning_rate`, `grad_norm`, `eval_loss`, ...) |
| `nonfinite` | list of names | names of logged numbers that were NaN or infinite; JSON cannot hold such a number, so the name is kept instead |

#### `train_end` — a training reported its end
A `train` record without a `train_end` record did not report its end: it crashed, was killed, or is still running.

| field | type | meaning |
|---|---|---|
| `train` | UUIDv7 | id of the `train` record |
| `outcome` | enum | `ok` or `error` |
| `steps` | int | optimisation steps done |
| `epoch` | number | epoch (may be fractional) |
| `secs` | number | wall-clock seconds |
| `error` | string ≤128 | exception class name when `outcome` is `error`; never the message |

#### `tool_call` — one tool call of an agent harness
Arguments and results are never stored. `args`, `result`, `session`, `call` and `parent` are HMAC pseudonyms (§3.3), so `pd` is `pseudo` when any of them is present. Equal `args` values mean equal inputs.

**Calls made from code (programmatic tool calling).** A model can write a program that calls tools, for example the Claude API's programmatic tool calling, where each `tool_use` block of such a call names the code run in `caller.tool_id`. The program gets the results; only its own output goes into the model's context. `via` `code` marks such a call and `parent` holds the keyed hash of the code run's id, so `parent` equals the `call` of the code run's own record when the harness records that run with its id. Without `via` the log does not say how the call was made.

| field | type | meaning |
|---|---|---|
| `harness` | name | harness name, e.g. `claude-code` |
| `tool` | string ≤256 | tool name as the harness names it |
| `server` | string ≤128 | MCP server that provides the tool |
| `agent` | string ≤128 | agent or sub-agent type that made the call |
| `outcome` | enum | `ok` (ran and returned), `error` (ran and failed), `denied` (refused before it ran) |
| `interrupt` | bool | the failure was an abort, not an error the tool reported |
| `session` | pseudonym | pseudonym of the harness's session id |
| `call` | pseudonym | pseudonym of the harness's call id |
| `args`, `args_size` | pseudonym, int | pseudonym and byte size of the serialised arguments |
| `result`, `result_size` | pseudonym, int | pseudonym and byte size of the serialised result |
| `latency_ms` | number | duration as the harness measured it |
| `artifact` | id | candidate the agent was running, if known |
| `via` | enum | `direct` (the model asked for the call) or `code` (a program the model wrote made the call; its result went to that program, not into the model's context) |
| `parent` | pseudonym | pseudonym of the harness's id of the code run that made the call; only with `via` `code` |
| `at` | string (ns) | Unix time in ns at which the harness reported the call, when the record was written later (hook spool) |

#### `run_end` — the loop reported how the run ended
A run without a `run_end` record did not report its end: it crashed, was killed, is still running, or its framework does not say. The record is written only when the loop says the run ended (`Recorder.end(...)` or an adapter that sees the framework's end event), never because a recorder closed. A run that is resumed and ends again writes another `run_end`; the last one counts.

| field | type | meaning |
|---|---|---|
| `outcome` | enum | `done` (the loop's own stop rule), `budget` (the loop says a budget ran out), `stopped` (stopped from outside) or `error` |
| `error` | string ≤128 | exception class name when `outcome` is `error`; never the message |
| `best` | artifact id | the artifact the loop picked in the end, when it names one |
| `used` | object | what the run used, in the units of `run.budget`: `usd`, `tokens`, `evals`, `secs`, `iterations` (at least one) |
| `budget` | object | a budget the loop only names at its end, same units; one known at the start goes to `run.budget` |

vRSI does not judge whether a budget was kept: the overview shows the share used next to the outcome the loop reported.

#### `latent` — reference to a vector or tensor
`hash` (SHA-256 of the bytes), `space` (hash identifying encoder weights, layer, pooling, normalisation, dimension and
tokenizer), `dtype` (f16, bf16, f32, f64, i8, u8), `shape`, optional `store` (payload reference), `artifact`, `item`.
Vectors computed from personal data are personal data (embedding inversion is practical), so the bytes live only in the
payload store. Vectors from different `space` values MUST NOT be compared.

#### `read` — one reuse query (§7)
`query`, `snapshot` (seq), `outcome` (ok, timeout, error, denied, budget_exhausted), `latency_ms`, optional `split`,
`result` (SHA-256 of the canonical answer, only when ok), `budget_left`.

#### `env` — where and with what a part of the log was written
One record each time a recorder opens the store (a *session*). Every field except `level` is optional and is left out
when it cannot be read.

| field | type | meaning |
|---|---|---|
| `level` | `basic` / `host` | `host`: a local context file exists for this session |
| `host` | pseudonym | keyed pseudonym of the host name: tells "same machine" from "another machine" |
| `os` | `{system, release, machine}` | operating system and CPU architecture |
| `py` | `{impl, version}` | Python implementation and version |
| `vrsi` | string | vRSI version |
| `cpus`, `pid` | int | CPU count, process id |
| `pkgs` | map name→version | versions of known ML packages the process had already imported |
| `git` | hex | commit checked out in the working directory |
| `detail` | pseudonym | keyed hash (HMAC-SHA256 with the pseudonym key) of the local context file |

**Local context file.** Host name, user name, working directory, store path, script path, interpreter path, command
line (likely secrets replaced by `***`) and an allow-list of environment variables are written to
`context/<hex of detail>.json` in the store directory, never to the log. The file is not covered by the hash chain,
MUST NOT be exported, and MAY be deleted at any time; deleting it is recorded as an `erase` record with
`target` = `context` and `ref` = the `detail` value. A reader MUST NOT show a context file whose keyed hash differs
from `detail`. Writers MUST NOT create a context file for an encrypted store. A record with `host` or `detail` MUST
have `pd` = `pseudo`. Collection is passive: no subprocess, no network, no DNS lookup.

#### `adapter` — what an adapter can observe
One record per adapter and run, written when the adapter starts. It is the adapter's own statement of its reach, not a measurement. A reader uses it to tell a part of the loop the adapter cannot see from a part it can see but for which no record exists. A run without an `adapter` record makes no statement.

| field | type | meaning |
|---|---|---|
| `name` | name | identifier of the adapter |
| `version` | string, optional | version of the adapter |
| `via` | `callback` / `files` / `protocol` / `api` | where the adapter attaches to the loop |
| `observes` | list | record types the adapter reports, out of `artifact`, `eval`, `decision`, `model_call`, `latent`, `train`, `train_log`, `train_end`, `tool_call`, `run_end` |
| `roles` | list, optional | for `model_call`: the roles whose calls the adapter reports. Absent: any role |

#### `template` — which template a run was set up with
Written when a run is set up from a template ([Templates](templates.md)). It states which description of the loop was chosen, not anything the loop did. The same template and hash are written once per run; a run set up again with a changed template gets a further record, and the newest one is in force. A run without a `template` record was not set up from one.

| field | type | meaning |
|---|---|---|
| `template` | template identifier | identifier of the template: lower-case letters, digits, `_` or `-`, starting with a letter, at most 64 characters |
| `hash` | 64 hex digits | SHA-256 of the template's content, as `vrsi template show` prints it. The template file itself is not in the log |

#### `erase` — erasure event
`target` (payload, subject, segment_key, context), `ref` (payload reference, subject pseudonym or `segment:NNNNNN`),
`reason` (retention, request, other), `key_destroyed`.

#### `checkpoint` — segment trailer (written by the store)
`count`, `last`, optional `mac` (zero-trust anchor, §9).

### 6.3 Semantic rules not expressible in JSON Schema

1. `item_index.n == len(items)`; `eval.n` equals the referenced index's `n`; bitset lengths match `n`.
2. `eval` has exactly one of `bits`, `counts`, `scores`; `bits` requires `k == 1`; every count ≤ `k`.
3. An `eval` holds exactly one of `bits`, `counts`, `scores` and a `mean` unless its `outcome` is other than `ok`, in which case it holds none of them and no `mask`; `error` only with such an outcome. `stats.n10 + stats.n01 ≤ stats.n`; `base ≠ cand`; `decision.base ≠ decision.artifact`; an artifact is not its own parent; `artifact.shown` holds unique ids, neither `hash` nor a parent, and `pd` is `pseudo` when one of them is a pseudonym.
4. `pd` consistency (§6.1); `run.reuse` empty in observe mode; `ts` and `tns` agree.
5. `train_log` has `metrics` or `nonfinite`, and no name in both; `train_end.error` only with `outcome` `error`; `train.params.trainable ≤ total`; `run_end.error` only with `outcome` `error`, and `pd` is `pseudo` when `run_end.best` is a pseudonym; a `tool_call` with `session`, `call`, `args`, `result` or `parent` has `pd` `pseudo`, and `parent` only appears with `via` `code`.
6. `adapter.observes` and `adapter.roles` hold no value twice; `roles` only when `observes` lists `model_call`.
7. `eval.after` and `eval.feedback` only with `attempt` ≥ 2; `after` is not the record's own `id`; `feedback.items` has
   length `n`; `feedback.hints` needs `feedback.items` and has one entry per item set in it.

## 7. Reuse semantics

### 7.1 Guarantees

Reuse mode is opt-in per run and per feature. vRSI only answers **pull** queries made by the RSI loop; it never calls into,
pushes to or edits the loop. Every query reads an immutable snapshot, and is logged as a `read` record with the snapshot and
a hash of the answer, so any answer can be replayed. On timeout or error the answer is "no advice" and the loop continues
with its own default.

Features: `eval_cache`, `parent_select`, `contrast`, `regression_guard`, `holdout_gate`, `advise`.

### 7.2 Leakage rules by split

| split | what a query may return |
|---|---|
| `search` | per-item detail including item ids |
| `dev` | positions and correctness only (no item ids) |
| `holdout` | only `{"pass": bool}` from `holdout_gate`, which spends budget |
| other | treated like `dev` |

### 7.3 Holdout metering

`run.holdout_budget` bounds adaptive use of the holdout split. Each answered `holdout_gate` spends one unit
(`read` records with `query = holdout_gate` and `outcome = ok`). When the budget is spent, queries return
`budget_exhausted`, and evidence level E4 becomes unavailable for later candidates.

## 8. Encryption at rest (optional, off by default)

* Encrypted records are written as an envelope `{"v","t":"enc","seq","prev","kid","ct"}`; `seg` and `checkpoint` stay in
  clear (they hold no personal data). `ct` is base64 of AEAD(plaintext = canonical inner record).
* Algorithms: AES-256-GCM (default) or ChaCha20-Poly1305. No RSA.
* Nonce: 4-byte big-endian segment number || 8-byte big-endian `seq`. Each segment has a fresh 256-bit data key, so a nonce
  is never reused under a key.
* Associated data: canonical JSON of the envelope without `ct` (binds version, seq, prev and key id).
* Key hierarchy: passphrase → KEK via Argon2id (t=3, p=4, m=64 MiB; RFC 9106 second recommended option) or scrypt
  (N=2^17, r=8, p=1) where Argon2id is unavailable, or a raw 32-byte key file. Per-segment data keys are wrapped with the KEK
  (AES-256-GCM, AAD `vrsi-dek|store|seg|alg`) in `keys/NNNNNN.dek`, outside the chain; `seg.enc.dek` holds the file's hash.
* The inner record's `seq` and `prev` MUST equal the envelope's.
* Deleting a `.dek` file crypto-shreds its segment: the chain still verifies, the content is unreadable.
* Encryption hides content, not record count, sizes or timing.

## 9. Zero-trust anchoring (optional, off by default)

An unkeyed hash chain proves internal consistency but an attacker who can rewrite the whole directory can recompute it.
In zero-trust strict mode each closed segment's `checkpoint.mac` is
`HMAC-SHA256(anchor_key, "vrsi-anchor|" || store_id || "|" || seg || "|" || last)` (hex), and the sidecar carries the same MAC
over the final head. The anchor key MUST be stored outside the store (default `~/.config/vrsi/anchor.key`). A verifier with
the key MUST report a mismatch as an error; a strict verifier MUST report a closed segment without a MAC as an error.
The active (not yet closed) segment is protected by the chain only until it is closed.

## 10. Exports

| format | layout | notes |
|---|---|---|
| JSONL | `records-<since>-<until>.jsonl` | canonical records, decrypted |
| CSV | `<type>-<since>-<until>.csv` + `schema.{mysql,postgres,sqlite,hive}.sql` | one table per type; nested objects flattened `parent_child`; lists as JSON text |
| SQLite | `vrsi.sqlite` | incremental; `vrsi_meta.until` records progress |
| Parquet | `<type>/run=<run>/date=<YYYY-MM-DD>/part-<since>-<until>.parquet` | Hive partitioning for Spark/Hive/Trino; needs `vrsi[parquet]` |
| Grafana | `grafana-dashboard.json` | for Grafana's SQLite data source; vRSI never runs or contacts Grafana |

Every export writes `_manifest.json` with the snapshot range. Re-importing is idempotent by `id`. Keys and payloads are never
exported. Exporting an encrypted store requires an explicit `--allow-plaintext`.

## 11. Versioning

* Minor versions (`vrsi/0.x` → `0.y`) may only add optional fields, record types or enumeration values (for example a
  new `artifact.kind`); they never rename, retype or remove.
* Validation stays strict within a version: an enumeration value that the version does not define is an error. Until a
  value is added, writers MUST use the closest defined value (`other` for `artifact.kind`) and MAY put the precise type
  in the extension map, e.g. `"x": {"org.example/kind": "policy_checkpoint"}`.
* Readers MUST reject a `v` they do not know rather than guess.
* Each version ships its JSON Schema and conformance suite. Additions from the 0.1 draft discussed in the design notes: the
  `seg` header record, global `seq`, the `x` extension map, `latent`, and zero-trust `mac`/`anchored` fields.
* Added to `vrsi/0.1` on 2026-12-10, all optional: `eval.attempt`, `eval.after`, `eval.feedback`. A log without them
  is unchanged and valid. A reader built before that date rejects a log that uses them.
* Added to `vrsi/0.1` on 2026-12-30, both optional: `tool_call.via` and `tool_call.parent` (calls made from code,
  programmatic tool calling). A log without them is unchanged and valid. A reader built before that date rejects a
  log that uses them.
* Added to `vrsi/0.1` on 2026-12-30, optional: `artifact.shown` (what the proposer was shown besides the parents).
  A log without it is unchanged and valid. A reader built before that date rejects a log that uses it.
* Added to `vrsi/0.1` on 2026-12-31, optional: `eval.outcome` and `eval.error` (an evaluation that failed before a
  score); with an `outcome` other than `ok`, the results and `mean` are absent. A log without them is unchanged and
  valid. A reader built before that date rejects a log that uses them.
* Added to `vrsi/0.1` on 2026-12-31, optional: `run.budget` and the record type `run_end` (how a run ended, its best
  artifact and what it used). A log without them is unchanged and valid. A reader built before that date rejects a
  log that uses them.

## 12. Worked example

Two consecutive lines from `conformance/valid/basic/log/000001.jsonl` (each is one physical line on disk):

```json
{"gen":1,"hash":"sha256:fe221f023205bf17e3047ff94eed1ff70e5c7b1367f43550bca4d081d5aa77ab","id":"019b76da-a812-700a-8000-00000000000b","kind":"prompt","op":"append","parents":["sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882"],"pd":"none","prev":"95821d0606e55fcf3a0451bff7a8bae9d22e6e25537eb6f70a584c8e968b8302","run":"conformance","seq":5,"size":33,"src":"obs","t":"artifact","tns":"1767225600016500000","ts":"2026-01-01T00:00:00.016500000Z","v":"vrsi/0.1"}
{"artifact":"sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882","bits":"SQE=","cost":{"secs":1.25},"evaluator":"exact-match@1","id":"019b76da-a815-700c-8000-00000000000d","index":"019b76da-a809-7004-8000-000000000005","k":1,"mean":0.4444444444444444,"metric":"acc","n":9,"pd":"none","prev":"8624a9ab7f33251e0a9ab54f482cc29054376c2c1652fb13272c5577ec551040","run":"conformance","seed":1,"seq":6,"split":"dev","src":"obs","t":"eval","tns":"1767225600019500000","ts":"2026-01-01T00:00:00.019500000Z","v":"vrsi/0.1"}
```

The `eval` line's `bits` = `SQE=` = bytes `49 01` = items {0, 3, 6, 8} solved out of `n` = 9, so `mean` = 4/9.
The second line's `prev` is the SHA-256 of the first line's bytes.
