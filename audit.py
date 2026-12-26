"""Validate all recorded quotes and rebuild the aggregate numbers without an LLM."""
from __future__ import annotations
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import re
import statistics

from run import MODEL, REVISION, MAX_CALLS, SHOWS, MODES, PROMPTS, arguments


def tokens(t):
    return t["input"] + t["output"]


def metrics(runs):
    steps = [t for r in runs for t in r["turns"]]
    retry = [t for r in runs for t in r["turns"][1:]]
    return {
        "n":len(runs), "ok":sum(r["ok"] for r in runs),
        "first":sum(r["turns"][0]["result"]["ok"] for r in runs),
        "preferred":sum(r["preferred"] for r in runs),
        "solved":sum(r["turns"][-1]["result"]["reason"] == "quoted" for r in runs),
        "no_fit":sum(r["turns"][-1]["result"]["reason"] == "no_fit" for r in runs),
        "calls":len(steps), "retry_tokens":sum(map(tokens, retry)),
        "input":sum(t["input"] for t in steps), "output":sum(t["output"] for t in steps),
        "tokens":sum(map(tokens, steps)),
        "median_ms":round(statistics.median(r["ms"] for r in runs), 1),
        "rejections":dict(Counter(t["result"]["reason"] for t in steps if not t["result"]["ok"])),
        "first_A":sum(r["turns"][0]["seats"] == ["A1","A2"] for r in runs),
        "first_D":sum(r["turns"][0]["seats"] == ["D9","D10"] for r in runs),
    }


def check(ok, what):
    if not ok:
        raise ValueError(f"Invalid record: {what}")


def audit(data):
    shows = {s.key:s for s in SHOWS}
    check(data["model"] == MODEL and data["revision"] == REVISION, "model")
    check(data["shows"] == json.loads(json.dumps([s.export() for s in SHOWS])), "fixtures")
    expected = set(product(shows, MODES, PROMPTS))
    traces = set()
    for r in data["runs"]:
        key = (r["case"],r["mode"],r["prompt"])
        check(key in expected, key)
        expected.remove(key)
        trace = r["trace_id"]
        if trace is not None:
            check(re.fullmatch("[0-9a-f]{32}",trace) and trace not in traces, "trace")
            traces.add(trace)
        check(1 <= len(r["turns"]) <= MAX_CALLS, "turn count")
        show = shows[r["case"]]
        last = 0
        for i,t in enumerate(r["turns"],1):
            check(t["offset"] >= last - 0.01 and t["ms"] > 0 and t["quote_ms"] >= 0, "time")
            last = t["offset"] + t["ms"]
            check(all(type(t[k]) is int and t[k] > 0 for k in ("input","output")), "token count")
            check(arguments(t["text"]) == t["seats"], "argument parse")
            result = show.quote(t["seats"])
            check(result == t["result"], "replayed quote")
            check(not result["ok"] or i == len(r["turns"]), "retried success")
        check(r["ms"] >= last - 0.01, "run duration")
        check(r["ok"] == result["ok"] and (r["ok"] or len(r["turns"]) == MAX_CALLS), "outcome")
        check(r["preferred"] == (r["ok"] and result.get("preferred", True)), "rank")
    check(not expected and len(traces) in (0,len(data["runs"])), "coverage or trace mixture")
    return {f"{m}/{p}": metrics([r for r in data["runs"] if (r["mode"],r["prompt"]) == (m,p)])
            for m in MODES for p in PROMPTS}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, nargs="?", default=Path("docs/runs.json"))
    data = json.loads(parser.parse_args().record.read_text("utf8"))
    print(json.dumps(audit(data),indent=2))
