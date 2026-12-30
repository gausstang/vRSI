# Commands

`python -m vrsi ...` works wherever `vrsi ...` does. Output language: `VRSI_LANG` (en, zh-CN, ja, ko, es, de, fr).

| command | purpose |
|---|---|
| `vrsi init STORE [--encrypt]` | create a store |
| `vrsi info STORE` | store metadata |
| `vrsi verify STORE [--json]` | check chain, canonical form, schema, sequence, checkpoints; exit 1 on failure |
| `vrsi cat STORE [--type T]` | print records |
| `vrsi compare STORE --cand H --base H --metric M` | recorded facts of a candidate versus a base, per split; `H` is a full id, a shortened one is refused |
| `vrsi trace STORE ID` | the log lines a record was computed from |
| `vrsi metrics STORE [--out FILE]` | the store's numbers as one CSV table |
| `vrsi export STORE --format jsonl\|csv\|sqlite\|parquet\|grafana --out DIR` | files for the user's own data systems |
| `vrsi serve STORE [--port N]` | local dashboard (127.0.0.1, port 8765); runs until stopped |
| `vrsi report STORE --out FILE` | self-contained HTML report |
| `vrsi template list` / `vrsi template use ID STORE --run R` | templates: how one kind of loop is shown |
| `vrsi adapter new NAME` | start an adapter with its contract test |
| `vrsi import-adapter`, `import-train`, `import-scalars`, `import-lm-eval`, `import-autoresearch`, `import-penguin`, `import-openevolve`, `import-shinka`, `import-verl`, `watch` | see `training-and-tools.md` |
| `vrsi hook claude-code STORE --settings` | record Claude Code tool calls |
| `vrsi gdpr record\|erase\|retention STORE` | GDPR tools |
| `vrsi doctor` / `vrsi demo STORE` | environment check / simulated run |
| `vrsi skill list\|install\|plugin\|navigator` | install this skill for a coding tool, or write `navigator.md` (one file for any assistant) |

Use `vrsi <command> --help` for the options; do not invent flags.

`vrsi cat` prints one record per line and may be cut short by a pipe (`vrsi cat STORE | head -n 5`).

Sending metrics to another machine is not part of `vrsi`. It is the separate package `vrsi-center`, which only the
user installs and starts.
