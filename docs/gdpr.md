# GDPR guide

**English** · [简体中文](zh-CN/gdpr.md) · [日本語](ja/gdpr.md) · [한국어](ko/gdpr.md) · [Español](es/gdpr.md) · [Deutsch](de/gdpr.md) · [Français](fr/gdpr.md)

> This page explains how vRSI is designed to support GDPR compliance. It is **not legal advice**. You (the organisation
> running vRSI) are the controller of the data you record; involve your data protection officer or a lawyer.

## 1. Roles

vRSI is software that runs entirely on your machines and never transmits data. The authors of vRSI therefore receive no
personal data and are neither controller nor processor for your use. You are the controller. If you forward exports to
other systems (a data warehouse, a cloud bucket), you build and govern that transfer yourself; vRSI deliberately has no
forwarding feature.

## 2. What vRSI records by default (data minimisation, Art. 5(1)(c), Art. 25)

| data | stored as | personal data? |
|---|---|---|
| evaluation item ids | **HMAC-SHA256 pseudonyms** with a per-store key (`pd: "pseudo"`) | pseudonymised data is still personal data (EDPB Guidelines 01/2025) if items relate to people |
| artifacts (prompts, skills, configs, adapters) | SHA-256 hash only, never content; `private=True` uses HMAC instead | the hash alone is not readable, but low-entropy content can be guessed: use `private=True` for anything sensitive |
| per-item results | bits, counts or numbers | usually not, unless linkable to a person via item ids |
| model calls | provider, model, token counts, latency, cost | no messages or completions are logged |
| training (full fine-tuning, LoRA, QLoRA) | adapter settings, hyperparameters, example count, logged numbers, base model name (of a local path only the last component) | no training examples are logged |
| tool calls of an agent harness | tool, server and agent names, outcome, duration, sizes; input, result, session id and call id as **HMAC-SHA256 pseudonyms** (`pd: "pseudo"`) | arguments, results, working directory and transcript path are not logged; tool names you choose yourself must not contain personal data |
| latents (embeddings, hidden states) | by default only derived scalars; vectors only via the payload store | **yes**: embeddings can be inverted to text |
| raw text, inputs, outputs | **not recorded** unless you enable the payload store | yes |

Never put personal data in free-text fields such as `labels`, run names or `x` extension fields. Use ids.

## 3. Payload store (off by default)

If you must keep raw content (for example to debug a regression), enable the payload store explicitly:

```bash
vrsi payload enable STORE
```

```python
ref = rec.payload(content_bytes, subject="customer-123")   # sealed with a per-subject key (AES-GCM with vrsi[crypto])
```

* Each subject (or each payload, when no subject is given) gets its own key. With `vrsi[crypto]` installed when the
  payload store is enabled, payloads are sealed with AES-256-GCM; without it they are stored as plain files and erasure is
  file deletion only, so install the extra first.
* The log only holds the opaque reference, never the content.
* Erasure destroys the key (**crypto-shredding**) and deletes the file, and appends an `erase` record so the log shows that
  and when it happened without revealing what was erased.

## 4. Data subject rights

| right | how |
|---|---|
| access / portability (Art. 15, 20) | `vrsi cat STORE --run R` or `vrsi export --format jsonl`; to find a person's items, compute the pseudonym with the store key (`vrsi.Store(path).pseudonymizer()(item_id)`) and filter |
| erasure (Art. 17) | `vrsi gdpr erase STORE --subject ID` (all payloads of a subject) or `--ref REF` (one payload) |
| erasure of whole segments | encrypted stores only: `vrsi gdpr shred-segment STORE N --yes` destroys the segment key; the chain still verifies |
| restriction / objection | stop recording the subject's items; the evaluator wrapper accepts any subset |

The event log itself is append-only and holds no raw personal content by design. If a pseudonymised item id must be made
unlinkable, rotate or destroy `keys/pseudonym.key` after exporting what you still need; the pseudonyms then become
irreversible for everyone, including you.

## 5. Storage limitation (Art. 5(1)(e))

Set a retention period per run and apply it regularly (for example from cron):

```python
vrsi.Recorder("STORE", run="exp-1", retention_days=90)
```

```bash
vrsi gdpr retention STORE       # erases payloads older than their run's retention period
```

## 6. Record of processing (Art. 30)

```bash
vrsi gdpr record STORE          # Markdown, fill in controller and DPO
vrsi gdpr record STORE --json
```

It lists the categories of data the store actually contains, pseudonymisation, encryption, retention, whether the
payload store is enabled, and "no recipients, no transfers" (vRSI itself transfers nothing).

## 7. Security of processing (Art. 32)

See [security.md](security.md): local-only design, optional encryption at rest, integrity protection, zero-trust strict
mode, owner-only file permissions.

## 8. Checklist for a deployment

1. Decide the purpose and legal basis for the evaluation data you record.
2. Keep pseudonymisation on (`pseudonymize_items=True`, the default) and use `private=True` for sensitive artifacts.
3. Leave the payload store off unless needed; if on, use subjects and retention.
4. Turn on encryption (`--encrypt`) for stores that hold anything personal; keep passphrases in a secret manager or the OS
   keyring.
5. Generate and file the Art. 30 record.
6. Restrict exports: exports of encrypted stores require `--allow-plaintext`, and you are responsible for where they go.
7. Schedule `vrsi gdpr retention`.

## 9. Run environment and local context files

To let engineers find the machine, directory and command of a run, vRSI records the run environment in two places:

* The `env` record in the log holds runtime facts that do not identify a person (OS, CPU architecture, software
  versions, CPU count, process id, git commit) and the host name **only as a keyed pseudonym**.
* A local file `context/<hex>.json` in the store directory holds host name, user name, directories and the command
  line in clear. A host name or a user name can identify a person, so this file is personal data. It is not part of
  the append-only log, is never exported, is left out of reports unless `--include-host` is given, and is shown only
  by `vrsi env` and the local dashboard behind its login.
* `vrsi-center uplink` (off unless you start it) sends the metrics table to the centre node you name: counts and numbers per
  stage, with the names of runs, templates, stages and fields. If such a name identifies a person it is personal data
  and the centre is a recipient of it, so choose names without personal data. Nothing of a record's content is sent.
  See [Centre node](center.md).

Erasure: `vrsi env STORE --erase` deletes the files and appends one `erase` record per file; the log keeps the
pseudonym only. Minimisation: set `VRSI_CONTEXT=basic` (no file, no host pseudonym) or `off` (nothing) where host
details are not needed. `vrsi gdpr record` lists both in the record of processing.
