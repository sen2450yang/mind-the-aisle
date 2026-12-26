# Mind the Aisle

[Play a recorded run](https://sen2450yang.github.io/mind-the-aisle/?run=01/compact/schema) · [Compare the fix](https://sen2450yang.github.io/mind-the-aisle/?run=01/groups/schema) · [Raw records](docs/runs.json) · [Sentry conversation](docs/conversation.jpg)

A theater has two open seats in row A. One is to the left of the aisle. The other is to the right. Can an agent quote a pair together for $80 or less?

This project starts with a small agent and ends with a case for doing less with the model. It ran Qwen3-1.7B locally, sent synthetic traces to Sentry and kept the results of **every** call in the experiment. No real theater inventory, payments or booking APIs are involved.

## The case to inspect

Start with [open seats by row](https://sen2450yang.github.io/mind-the-aisle/?run=01/compact/example). On plan 01 the only openings are A5, A6, B4, B5, C8 and C9. The aisle is between 5 and 6. The first admissible pair is B4 and B5 for $68.

| What changes | First proposal | Attempts | Total tokens | Sentry evidence |
| --- | --- | ---: | ---: | --- |
| Example A1, A2 in the prompt | Taken seats A1 and A2 | 3 | 969 | [Timeline](docs/compact.jpg) |
| Replace only those labels with D9, D10 | Taken seats D9 and D10 | 3 | 963 | [Timeline](docs/comparison.jpg) |
| Replace the example with a schema description | A5 and A6 across the aisle | 3 | 975 | [Timeline](docs/quote.jpg) |
| Keep that description and return ranked legal groups | B4 and B5 | 1 | 239 | [Timeline](docs/groups.jpg) |

The screenshot for each row is an unedited capture from the Agents conversation timeline. Conversation IDs include the UTC batch, plan, inventory view and prompt condition. For example, `aisle-20261226110201-01-compact-schema` has trace ID `14d94a1f77464fd98e7d2b55b665a2d2`. The browser replays the recorded responses and checks each quote with an independent JavaScript implementation. Editing the venue uses only the local solver.

## What was measured

Twelve deliberately tricky plans × three forms of inventory × three prompt conditions produced 108 runs, 237 model calls and 147,823 input plus output tokens. A three-run pilot on plan 01 motivated the prompt comparison and is excluded from these counts. This is an exploratory diagnostic suite, not a held-out performance estimate.

| Inventory | Prompt | Correct / 12 | First try | Calls | Tokens | Median run |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| All 40 seats | A1, A2 | 2 | 1 | 33 | 32,724 | 1,309 ms |
| All 40 seats | D9, D10 | 1 | 0 | 36 | 37,456 | 3,539 ms |
| All 40 seats | Schema | 1 | 1 | 34 | 35,117 | 2,400 ms |
| Open by row | A1, A2 | 2 | 1 | 33 | 11,035 | 1,050 ms |
| Open by row | D9, D10 | 3 | 2 | 31 | 10,456 | 1,059 ms |
| Open by row | Schema | 1 | 1 | 34 | 11,802 | 1,591 ms |
| Valid groups | A1, A2 | 12 | 12 | 12 | 3,075 | 338 ms |
| Valid groups | D9, D10 | 12 | 12 | 12 | 3,087 | 349 ms |
| Valid groups | Schema | 12 | 12 | 12 | 3,071 | 390 ms |

* Each request provides the party size and total budget as structured inputs. The runner calls `inventory` once. The model supplies JSON arguments for `quote`. Each rejection adds the previous reply and the failure reason to the next input. Runs stop at the first valid response or the third attempt.
* The tool checks headcount, row, consecutiveness, aisle, availability and total cost. Returning an empty list is correct only when no legal group exists. Eight plans have solutions. Four have none. Valid quotes and an additional preferred-rank flag are recorded separately.
* The inventory tool computes and sorts the candidate groups in the last three rows. That gives the model an easier task. An ordinary function that selects the first candidate or returns an empty array also solves every fixture, with **zero** model calls. For this exact structured request, use the function.
* Local greedy decoding, thinking off, 64 new tokens maximum, one unmeasured warm-up. One pass per cell on Windows, Python 3.14.3, PyTorch 2.11.0+cu126, RTX 4090 D, bfloat16. The first view and prompt rotate. Times include tokenization, inference, copying token IDs to the host, decoding, validation and local instrumentation. They exclude loading, warm-up and the final network flush. GPU clocks and competing work may change timings. No hosted-model bill. Hardware and electricity are unpriced.
* `gen_ai.invoke_agent` contains `gen_ai.chat` and `gen_ai.execute_tool` spans. Input counts include formatting and all prior turns. Output counts include a generated stop token when present. The local JSON stores monotonic times. The Sentry timeline rounds separately. An exhausted run has one failed parent span in addition to three domain rejections, so counting all red spans overstates rejected calls.

## Inspect the evidence offline

Python 3.11+ and Node 18+ are sufficient for the checks below. Only the in-memory telemetry test needs `sentry-sdk` and will skip without it.

```sh
python -B -m unittest -v
python -B audit.py
node test_web.cjs
python -B -m http.server 8000 --bind 127.0.0.1 --directory docs
```

Open [the local replay](http://127.0.0.1:8000/). No npm packages, analytics, logins or live Sentry connections are needed. The static files have no access to a DSN.

## Reproduce the run

In a fresh environment, install an appropriate [PyTorch build](https://pytorch.org/get-started/locally/) followed by the pinned dependencies. CPU inference works in float32 and will be slower. Different hardware or libraries can change generated tokens.

```sh
python -m pip install -r requirements.txt
python run.py --case 01 --view compact --prompt schema --out output-one.json
python run.py --out output-all.json
python audit.py output-all.json
```

The first run can download about 4 GB from [the pinned Apache-2.0 Qwen checkpoint](https://huggingface.co/Qwen/Qwen3-1.7B/tree/70d244cc86ccca08cf5af4e1e306ecf908b1ad5e). Use `--model-path` for a local copy of that revision. Weights are not redistributed. Every output filename must be new.

To inspect your own synthetic traces, set `SENTRY_DSN` in the shell to a project you control and add `--trace`. This sends the fixture request, synthetic inventory, model responses and tool arguments to that project. Without the flag no Sentry client is initialized. Do not adapt this fixture-only capture policy to private inputs. The code uses [Sentry's manual agent instrumentation](https://docs.sentry.io/platforms/python/agent-tracing/manual-instrumentation/) with the Python 2.78.0 SDK in transaction mode. Search **Explore → Agents → Conversations** for the batch ID from the output's start time.

## Credits and use

An original LedgerLensLab experiment created with Codex for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02). Codex wrote the code and text, ran the model and checked the recordings. Sentry product UI appears in the evidence screenshots. Third-party software, marks and model weights remain subject to their respective terms. You may run this project for personal evaluation and reproduce the experiment. No resale or redistribution license is granted.
