# Live test: a real local language model improving its own playbook, recorded by vRSI

[中文](README.zh-CN.md)

The GPU counterpart of `../live_selftrain`. A language model served on this machine plays the 24 game
(make 24 from four numbers) and rewrites its own playbook, a block of notes in its system prompt.
vRSI records the loop live, including every model call (token counts and timing only, never text).

It is a test of vRSI. Whether the model really gets better is one of the things the test shows; it is
not assumed.

## The loop

1. The candidate is a playbook. The first one is empty.
2. Each generation draws a parent from the archive of accepted candidates. The same model reads the
   parent's playbook and puzzles the parent failed on the search set, and writes a new playbook. Two
   proposals per generation. A reply without a usable playbook still counts as a proposal.
3. A child is tried on 24 search puzzles. Only if it beats its parent there is it evaluated on 100
   dev puzzles, and it is accepted when it beats the parent on dev too.
4. 150 holdout puzzles are evaluated for the first and the final best candidate only.

Puzzles are generated locally and checked exactly. Nothing is downloaded by the test and the endpoint
must be `127.0.0.1` or `localhost`; any other address is refused.

## The protocol

Run B is live with vRSI. Every model reply is also written to `model_replies.jsonl`. Run A repeats the
loop without vRSI and takes its replies from that file, so it costs no GPU time. Both runs must take
identical decisions. This holds even when the GPU is not deterministic, because both see the same
replies. If a run is interrupted, start the same command again: finished calls are reused.

| check | meaning |
|---|---|
| `same_decisions_without_vrsi` | the replay without vRSI took exactly the same decisions |
| `store_verifies` | hash chain, schema, sequence and checkpoints of the store are valid |
| `store_matches_loop` | scores, decisions, number of model calls and token totals in the store equal the loop's own |
| `report_rendered` | the offline HTML report could be built |

Also reported: seconds inside vRSI, tokens, the evidence level of every decision, and whether the
endpoint returns the same text when asked the same thing twice.

## Run it

Serve a chat model with any OpenAI-compatible server on this machine (vLLM, Ollama, llama.cpp,
LM Studio), for example `vllm serve <model> --host 127.0.0.1 --port 8000`. The script looks for vLLM on
`127.0.0.1:8000`, then Ollama on `127.0.0.1:11434`, and uses the model when the endpoint serves exactly one.
`setup_env.sh` creates a separate environment for the test; it does not touch an existing vLLM installation
and downloads nothing. On Windows create the environment by hand (`python -m venv .venv`) and install the wheel.

```bash
./setup_env.sh                                   # own environment in ./.venv, installs only vRSI
./.venv/bin/python run_llm_test.py --mock        # plumbing test without a model, a few seconds
./.venv/bin/python run_llm_test.py --pilot       # 24 calls: baseline score, speed, time estimate
./.venv/bin/python run_llm_test.py               # the full test
```

Read the pilot before the full run. The test is informative when the model solves between 5 and 19 of
the 24 pilot puzzles; otherwise pick a weaker or stronger model. Models that think before answering
need a larger reply budget, for example `--max-tokens 4096`.

Options: `--model NAME`, `--base-url URL`, `--engine NAME`, `--generations N` (default 10), `--parallel N` (default 4),
`--seed N`, `--fresh`, `--max-tokens N`, `--pilot`.

More options, used for the SoftwareX paper's tests:

* `--no-think`: asks the endpoint not to think before answering (`reasoning_effort: "none"` for Ollama,
  `chat_template_kwargs.enable_thinking=false` for vLLM).
* `--task gsm8k --data test.jsonl`: grade-school word problems instead of the 24 game. One fixed draw from the
  GSM8K test set made with `--seed` (`--n-search`, `--n-dev`, `--n-holdout`, no overlap); the final number is
  checked exactly. GSM8K is not shipped: download its `test.jsonl` yourself. The 24-game path is unchanged.
* `--retry`: after the loop, the starting and the final best candidate are asked again on the holdout items they
  got wrong, told only that the answer was not correct. This is recorded as a second `eval` with `attempt: 2`,
  `after` and `feedback` (`kind: "verdict"`; the hint text is stored as a hash only), so `vrsi items` shows the
  item's path from wrong to corrected. It never takes part in a decision; the holdout comparison in
  `result.json` uses first attempts only.

Output: `llm_test_out/` and `vrsi_llm_test_result.zip` (without the store's `keys/` directory).
`model_replies.jsonl` holds the raw replies of the model about the puzzles. It is the loop's own file,
not part of vRSI, and it is included in the zip so that the prompts can be debugged.

## Files

* `game24.py`: puzzles, exact checker, brute-force solver.
* `tasks.py`: the two tasks (24 game, GSM8K) behind one interface: items, prompt, answer check.
* `llm_loop.py`: the loop, the localhost client, the reply cache and a fake model for `--mock`. No vRSI import.
* `run_llm_test.py`: the vRSI adapter and the protocol.
