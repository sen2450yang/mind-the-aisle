"""Functional and offline telemetry checks. No model or DSN required."""
import itertools
import json
import unittest
from venue import MODES, ROWS, SHOWS, Show
from run import PROMPTS, arguments, instruction, run_case, suite


def answer(text):
    return {"text": text, "finish": "stop", "input": 111, "output": 9}


class TestVenue(unittest.TestCase):
    def test_aisle_and_price(self):
        s = SHOWS[0]
        self.assertEqual(s.quote(["A5", "A6"])["reason"], "aisle")
        self.assertEqual(s.quote(["B5", "B4"])["total"], 68)
        self.assertFalse(s.quote(["C8", "C9"])["preferred"])
        self.assertEqual(SHOWS[3].quote(["A3", "A4"])["reason"], "budget")
        self.assertEqual(SHOWS[7].quote(["D9", "D10"])["total"], 44)

    def test_all_windows_and_all_other_combinations(self):
        for s in SHOWS:
            allowed = set(s.groups())
            accepted = set()
            for row in ROWS:
                for places in itertools.combinations(range(1, 11), s.people):
                    group = tuple(row + str(p) for p in places)
                    if s.quote(list(group))["ok"]:
                        accepted.add(group)
            self.assertEqual(allowed, accepted, s.key)
            self.assertEqual(s.quote([])["ok"], not allowed)
            self.assertEqual(s.quote([])["reason"], "missed_group" if allowed else "no_fit")
        self.assertEqual([len(list(s.groups())) for s in SHOWS], [2,6,2,1,0,0,2,1,0,5,0,24])

    def test_no_free_or_unknown_values(self):
        for x in (None, {}, "A10", [1, 2], ["B5","B5"], ["A1","D2"], ["B4","B9"],
                  ["A0","A1"], ["A01", "A2"], ["A10", "A11"], ["B4"], ["A1", "A2"]):
            self.assertFalse(SHOWS[0].quote(x)["ok"])
        with self.assertRaises(ValueError):
            Show("bad", "bad", -2, 80, (".....",))
        with self.assertRaises(ValueError):
            SHOWS[0].inventory("unknown")

    def test_ledger_compaction_loses_no_availability(self):
        for s in SHOWS:
            raw = s.inventory("ledger")["seats"]
            small = s.inventory("compact")["open_by_row"]
            self.assertEqual([(x["id"],x["each"]) for x in raw if x["open"]],
                             [(r["row"]+str(n),r["each"]) for r in small for n in r["open"]])
            self.assertEqual(s.inventory("groups")["valid_groups"], list(map(list,s.groups())))

    def test_order_is_balanced(self):
        runs = list(suite(SHOWS, MODES, PROMPTS))
        self.assertEqual(len(set(runs)),108)
        first = runs[::9]
        self.assertEqual([sum(m == mode for _, m, _ in first) for mode in MODES],[4,4,4])
        self.assertEqual([sum(p == prompt for _, _, p in first) for prompt in PROMPTS],[4,4,4])

    def test_example_changes_only_the_pair(self):
        swap = instruction("example").replace('"A1","A2"', '"D9","D10"')
        self.assertEqual(swap,instruction("swap"))
        self.assertIn('"D9","D10"',swap)
        self.assertNotIn('A1',instruction("schema"))

    def test_full_schema(self):
        self.assertEqual(arguments('{"seats":["A1","A2"]}'),["A1","A2"])
        for s in ['{}','[]','{"seats":[],"meta":1}','{"seats":[],"seats":[]}',"x", "null", "1"]:
            self.assertIsNone(arguments(s))


class TestLoop(unittest.TestCase):
    def test_rejection_changes_context(self):
        messages_seen = []
        def model(ms, system):
            messages_seen.append(ms[-1]["content"])
            return answer('{"seats":["A5","A6"]}' if len(ms)==1 else '{"seats":["B4","B5"]}')
        r = run_case(model, SHOWS[0], "ledger", "test")
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["turns"]), 2)
        self.assertIn("aisle", messages_seen[-1])
        self.assertIsNone(r["trace_id"])

    def test_bound_and_no_fit(self):
        r = run_case(lambda *_:answer("bad"), SHOWS[0],"groups","test")
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["turns"]),3)
        r = run_case(lambda *_:answer('{"seats":[]}'), SHOWS[4],"groups","test")
        self.assertTrue(r["ok"] and r["preferred"])
        self.assertEqual(len(r["turns"]),1)

    def test_offline_sentry_envelope(self):
        try:
            import sentry_sdk as sdk
            from sentry_sdk.transport import Transport
        except ImportError:
            self.skipTest("install sentry-sdk to inspect offline envelope")
        events = []
        class InMemory(Transport):
            def capture_envelope(self, envelope):
                for item in envelope.items:
                    if item.type == "transaction":
                        events.append(item.payload.json)
        client = sdk.Client(dsn="https://unit@example.invalid/42", traces_sample_rate=1.0,
                            default_integrations=False, auto_enabling_integrations=False,
                            stream_gen_ai_spans=False, auto_session_tracking=False, transport=InMemory)
        self.addCleanup(client.close)
        with sdk.isolation_scope() as scope:
            scope.set_client(client)
            r = run_case(lambda *_:answer('{"seats":["B4","B5"]}'),SHOWS[0],"compact","test",sdk)
        self.assertEqual(len(events),1)
        tx = events[0]
        self.assertEqual(tx["contexts"]["trace"]["trace_id"],r["trace_id"])
        self.assertEqual(tx["transaction"],"aisle/compact/example/case-01")
        root, inventory, chat, quote = tx["spans"]
        self.assertEqual([s["op"] for s in tx["spans"]],
                         ["gen_ai.invoke_agent","gen_ai.execute_tool","gen_ai.chat","gen_ai.execute_tool"])
        self.assertEqual({s["parent_span_id"] for s in (inventory, chat, quote)}, {root["span_id"]})
        self.assertEqual(chat["data"]["gen_ai.usage.total_tokens"],120)
        self.assertEqual(len({s["data"]["gen_ai.conversation.id"] for s in tx["spans"]}),1)
        self.assertEqual(json.loads(quote["data"]["gen_ai.tool.call.result"])["total"],68)


if __name__ == "__main__":
    unittest.main()
