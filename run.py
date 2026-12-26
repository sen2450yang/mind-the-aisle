"""Run the published synthetic suite with a local model, optionally sending Sentry traces."""
from __future__ import annotations
from datetime import datetime, timezone
import argparse
import json
import os
from pathlib import Path
from time import perf_counter

from venue import MODES, SHOWS
from tracekit import MODEL, REVISION, Trace, activate, attach, message, compact

SYSTEM = """You are a theater usher. Call the read-only quote tool with ONLY JSON arguments.
Format: {"seats":["A1","A2"]}. That is a format example only. Use {"seats":[]} only if no group fits.
Seat labels combine the row letter and seat number. Row A is closest, then B, C and D.
All seats must be open, consecutive in ONE row, SAME bank. The aisle ALWAYS separates 5 from 6.
Numbers 1-5 are bank L, 6-10 bank R. Never cross the aisle. The budget is for the entire party.
If the inventory lists valid_groups, choose the first group or [] if it is empty.
If it lists seats or open_by_row, derive a valid group from the data. Return only the JSON object."""
MAX_NEW = 64
MAX_CALLS = 3
PROMPTS = ("example", "schema", "swap")
EXAMPLE = 'Format: {"seats":["A1","A2"]}. That is a format example only.'


def instruction(prompt):
    override = {"example": EXAMPLE,
                "schema": 'Return one object with key "seats" and a JSON array of seat-label strings.',
                "swap": EXAMPLE.replace('"A1","A2"', '"D9","D10"')}
    return SYSTEM.replace(EXAMPLE, override[prompt])


def unique_fields(fields):
    result = dict(fields)
    if len(result) != len(fields):
        raise ValueError("duplicate key")
    return result


def arguments(answer):
    try:
        parsed = json.loads(answer.strip(), object_pairs_hook=unique_fields)
    except (ValueError, TypeError):
        return None
    if not isinstance(parsed, dict) or set(parsed) != {"seats"}:
        return None
    return parsed["seats"]


def elapsed(t):
    return round((perf_counter() - t) * 1000, 3)


class LocalModel:
    def __init__(self, path=None):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.dtype = torch.bfloat16 if self.device == "cuda" and torch.cuda.is_bf16_supported() else torch.float32
        options = {"local_files_only": True} if path else {"revision": REVISION}
        source = path or MODEL
        self.tokenizer = AutoTokenizer.from_pretrained(source, trust_remote_code=False, **options)
        self.model = AutoModelForCausalLM.from_pretrained(
            source, use_safetensors=True, trust_remote_code=False, dtype=self.dtype, **options
        ).to(self.device).eval()
        config = self.model.generation_config
        config.do_sample = False
        config.top_p = config.top_k = config.temperature = None

    def __call__(self, messages, system=SYSTEM):
        tok, torch = self.tokenizer, self.torch
        prompt = tok.apply_chat_template(
            [{"role": "system", "content": system}] + messages,
            tokenize=False, add_generation_prompt=True, enable_thinking=False)
        encoded = tok(prompt, return_tensors="pt", add_special_tokens=False).to(self.device)
        count = int(encoded.input_ids.shape[-1])
        with torch.inference_mode():
            sequence = self.model.generate(
                **encoded, max_new_tokens=MAX_NEW, do_sample=False, pad_token_id=tok.pad_token_id
            )
        ids = sequence[0, count:].tolist()  # copy to host before taking the stop time
        endings = self.model.generation_config.eos_token_id
        if not isinstance(endings, list):
            endings = [endings]
        return {"text": tok.decode(ids, skip_special_tokens=True).strip(),
                "input": count, "output": len(ids),
                "finish": "stop" if ids and ids[-1] in endings else "length"}


def run_case(model, show, mode, batch, sdk=None, verbose=False, prompt="example"):
    system = instruction(prompt)
    trace = Trace(sdk, mode, show.key, batch, prompt)
    rec = {"case": show.key, "mode": mode, "prompt": prompt, "turns": []}
    req = show.request()
    if verbose:
        print(f"\n{show.key} / {mode} / {prompt} | {req}", flush=True)
    with trace.transaction():
        begin = perf_counter()
        with trace.span("invoke_agent", trace.name, {
            "gen_ai.request.model": MODEL, "gen_ai.input.messages": compact([message("user", req)]),
            "gen_ai.tool.definitions": compact([{"name": "inventory"}, {"name": "quote"}]),
        }) as agent:
            params = {"party": show.people, "budget": show.budget, "view": mode}
            with trace.tool("inventory", params, 0) as tool:
                start = perf_counter()
                inventory = show.inventory(mode)
                payload = compact(inventory)
                rec["inventory_ms"] = elapsed(start)
                trace.result(tool, inventory)
            messages = [{"role": "user", "content": req + "\nInventory: " + payload}]
            for turn in range(1, MAX_CALLS + 1):
                offset = elapsed(begin)
                with trace.chat(system, messages, turn, MAX_NEW) as chat:
                    tick = perf_counter()
                    reply = model(messages, system)
                    model_ms = elapsed(tick)
                    trace.usage(chat, reply)
                seats = arguments(reply["text"])
                with trace.tool("quote", {"seats": seats}, turn) as tool:
                    tick = perf_counter()
                    result = show.quote(seats)
                    quote_ms = elapsed(tick)
                    trace.result(tool, result)
                rec["turns"].append({**reply, "seats": seats, "ms": model_ms,
                                     "offset": offset, "quote_ms": quote_ms, "result": result})
                if verbose:
                    print(f"  {turn} | {reply['input']} in / {reply['output']} out | "
                          f"{model_ms:.0f} ms | {reply['text']} -> {result['reason']}", flush=True)
                if result["ok"]:
                    break
                messages += [{"role": "assistant", "content": reply["text"]},
                             {"role": "user", "content": "quote rejected: " + result["reason"]
                              + ". Correct the arguments using the same inventory. JSON only."}]
            rec["ok"] = result["ok"]
            rec["preferred"] = result["ok"] and result.get("preferred", True)
            attach(agent, **{
                "gen_ai.output.messages": compact([message("assistant", compact(result))]),
                "aisle.valid": rec["ok"], "aisle.preferred": rec["preferred"],
                "aisle.attempts": turn, "aisle.rejections": turn - int(rec["ok"]),
            })
            if not rec["ok"] and agent is not None:
                agent.set_status("failed_precondition")
        rec["ms"] = elapsed(begin)
    rec["trace_id"] = trace.trace_id
    return rec


def suite(cases, modes, prompts):
    # Each view and each prompt goes first four times across the full suite.
    for i, show in enumerate(cases):
        shift = i % len(modes)
        for mode in modes[shift:] + modes[:shift]:
            j = (i // len(modes) + modes.index(mode)) % len(prompts)
            for prompt in prompts[j:] + prompts[:j]:
                yield show, mode, prompt


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-path", type=Path, help="local copy of the pinned model")
    ap.add_argument("--trace", action="store_true", help="send synthetic traces using SENTRY_DSN")
    ap.add_argument("--case", choices=[s.key for s in SHOWS], action="append")
    ap.add_argument("--view", choices=MODES, action="append")
    ap.add_argument("--prompt", choices=PROMPTS, action="append")
    ap.add_argument("--out", type=Path, required=True, help="new JSON file")
    args = ap.parse_args()
    if args.out.exists():
        ap.error("use a new output filename")
    if args.trace and not os.environ.get("SENTRY_DSN"):
        ap.error("--trace requires SENTRY_DSN")
    selected = [s for s in SHOWS if not args.case or s.key in args.case]
    modes = [m for m in MODES if not args.view or m in args.view]
    prompts = [p for p in PROMPTS if not args.prompt or p in args.prompt]
    model = LocalModel(args.model_path)
    print(MODEL, model.device, model.dtype, "warming up", flush=True)
    model([{"role": "user", "content": "Warm-up only. No seats available. Return empty seats."}])
    start = datetime.now(timezone.utc)
    batch = start.strftime("%Y%m%d%H%M%S")
    sdk = activate(os.environ["SENTRY_DSN"]) if args.trace else None
    data = {"started": start.isoformat(), "model": MODEL, "revision": REVISION,
            "device": model.device, "dtype": str(model.dtype), "max_turns": MAX_CALLS,
            "shows": [s.export() for s in selected], "runs": []}
    try:
        for show, mode, prompt in suite(selected, modes, prompts):
            data["runs"].append(run_case(model, show, mode, batch, sdk, verbose=True, prompt=prompt))
    finally:
        if sdk:
            sdk.flush(timeout=25)
    with args.out.open("x", encoding="utf8") as dest:
        json.dump(data, dest, ensure_ascii=False, indent=2, allow_nan=False)
    print("Recorded", len(data["runs"]), "runs in", args.out)


if __name__ == "__main__":
    main()
