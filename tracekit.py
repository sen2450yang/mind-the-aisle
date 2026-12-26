"""Optional Sentry 2.x manual instrumentation. Only the fixed, synthetic suite is sent."""
from contextlib import contextmanager
import json

MODEL = "Qwen/Qwen3-1.7B"
REVISION = "70d244cc86ccca08cf5af4e1e306ecf908b1ad5e"


def compact(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def message(role, text):
    return {"role": role, "parts": [{"type": "text", "content": text}]}


def activate(dsn):
    import sentry_sdk
    from urllib.parse import urlsplit

    url = urlsplit(dsn)
    if not (url.scheme == "https" and url.username and not url.password and url.hostname
            and url.hostname.endswith(".sentry.io") and url.path[1:].isdigit()
            and not url.fragment and not url.query):
        raise ValueError("A public Sentry project DSN is required")

    def reduce_event(event, hint):
        if not event.get("transaction", "").startswith("aisle/"):
            return None
        for key in ("user", "request", "server_name", "breadcrumbs", "modules",
                    "extra", "threads", "exception", "logentry"):
            event.pop(key, None)
        event["contexts"] = {"trace": event["contexts"]["trace"]}
        return event

    sentry_sdk.init(
        dsn=dsn,
        traces_sample_rate=1.0,  # this bounded fixture suite only
        environment="synthetic",
        release="seat-lab@1.0",
        default_integrations=False,
        auto_enabling_integrations=False,
        # Bound each short run to one transaction so the allowlist below sees every span.
        stream_gen_ai_spans=False,
        auto_session_tracking=False,
        send_default_pii=False,
        send_client_reports=False,
        max_value_length=16000,
        before_send_transaction=reduce_event,
        before_send=lambda event, hint: None,
    )
    return sentry_sdk


def attach(span, **fields):
    if span is not None:
        for k, value in fields.items():
            span.set_data(k, value)


class Trace:
    def __init__(self, sdk, mode, case, batch, prompt):
        self.sdk = sdk
        self.mode, self.case = mode, case
        self.name = f"Ushers-{mode}"
        self.prompt = prompt
        self.conversation = f"aisle-{batch}-{case}-{mode}-{prompt}"
        self.trace_id = None

    @contextmanager
    def transaction(self):
        if not self.sdk:
            yield
            return
        with self.sdk.start_transaction(op="task", name=f"aisle/{self.mode}/{self.prompt}/case-{self.case}") as tx:
            self.trace_id = tx.trace_id
            tx.set_tag("view", self.mode)
            tx.set_tag("case", self.case)
            tx.set_tag("prompt_variant", self.prompt)
            yield

    @contextmanager
    def span(self, kind, name, data=None):
        if not self.sdk:
            yield None
            return
        common = {
            "gen_ai.operation.name": kind,
            "gen_ai.agent.name": self.name,
            "gen_ai.conversation.id": self.conversation,
            "gen_ai.provider.name": "huggingface",
            "aisle.mode": self.mode,
            "aisle.case": self.case,
            "aisle.prompt": self.prompt,
        }
        with self.sdk.start_span(op="gen_ai." + kind, name=f"{kind} {name}") as span:
            attach(span, **common, **(data or {}))
            yield span

    @contextmanager
    def tool(self, name, args, turn):
        fields = {"gen_ai.tool.name": name, "gen_ai.tool.type": "function",
                  "gen_ai.tool.call.id": f"{name}-{turn}",
                  "gen_ai.tool.call.arguments": compact(args), "aisle.turn": turn}
        with self.span("execute_tool", name, fields) as span:
            yield span

    def result(self, span, value):
        attach(span, **{"gen_ai.tool.call.result": compact(value)})
        if "ok" in value:
            attach(span, **{"aisle.reason": value["reason"], "aisle.accepted": value["ok"]})
            if not value["ok"] and span is not None:
                # An invalid group is a domain rejection. The validator itself ran normally.
                span.set_status("invalid_argument")

    @contextmanager
    def chat(self, system, messages, turn, limit):
        fields = {"gen_ai.request.model": MODEL, "gen_ai.system_instructions": system,
                  "gen_ai.request.max_tokens": limit, "aisle.turn": turn,
                  "gen_ai.input.messages": compact([message(m["role"], m["content"]) for m in messages])}
        with self.span("chat", MODEL, fields) as span:
            yield span

    def usage(self, span, reply):
        fields = {"gen_ai.response.model": MODEL,
                  "gen_ai.response.finish_reasons": compact([reply["finish"]]),
                  "gen_ai.output.messages": compact([message("assistant", reply["text"])]),
                  "gen_ai.usage.input_tokens": reply["input"],
                  "gen_ai.usage.output_tokens": reply["output"],
                  "gen_ai.usage.total_tokens": reply["input"] + reply["output"]}
        attach(span, **fields)
