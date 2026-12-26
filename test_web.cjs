"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const tools = require("./docs/solver.js");
const data = require("./docs/runs.json");
const all = new Set();
let checks = 0;
for (const r of data.runs) {
  const s = data.shows.find(x => x.key === r.case);
  assert.ok(s);
  const k = [r.case,r.prompt,r.mode].join("/");
  assert.ok(!all.has(k));
  all.add(k);
  for (const t of r.turns) {
    assert.deepStrictEqual(tools.quote(s,t.seats),t.result,k);
    checks++;
  }
}
assert.equal(all.size,108);
assert.equal(checks,237);
for(const s of data.shows) {
  const groups = tools.groups(s);
  const answer = tools.quote(s,groups[0]||[]);
  assert.ok(answer.ok);
  assert.ok(answer.reason==="no_fit"||answer.preferred);
  assert.equal(tools.inventory(s,"ledger").seats.length,40);
}
const s = structuredClone(data.shows[0]);
assert.equal(tools.quote(s,["A5","A6"]).reason,"aisle");
assert.deepStrictEqual(tools.groups(s),[["B4","B5"],["C8","C9"]]);
s.plan[1]="xxxx.xxxxx";
assert.deepStrictEqual(tools.groups(s),[["C8","C9"]]);
s.budget=55;
assert.deepStrictEqual(tools.groups(s),[]);
for (const file of ["compact","conversation","groups","quote","comparison"]) {
  assert.ok(fs.statSync(__dirname+"/docs/"+file+".jpg").size>1000);
}
console.log("Verified",checks,"quotes across",all.size,"runs and all 12 deterministic outcomes.");
