// Run with a completed E26 file. No model calls.
const fs = require("node:fs");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const ctx = { document: {addEventListener() {}}, e: s => String(s).replaceAll("<", "&lt;") };
vm.runInNewContext(fs.readFileSync("web/reports.js", "utf8"), ctx);
assert(process.argv.length > 2);
for (const path of process.argv.slice(2)) {
  const report = JSON.parse(fs.readFileSync(path));
  const render = ctx.generalizationView;
  report.rows[0].title = "<img>";
  const html = render(report);
  assert(html.includes("15/27") && html.includes("한정 구절"));
  assert(!html.includes("<img>"));
  assert(html.includes(report.mode === "live" ? "추가 적중" : "모델 호출 0회"));
  for (const change of [{complete:false}, {calls:1}, {dataset_sha256:"bad"}, {digest:"bad"},
    {engine_sha256:"bad"}, {rows:[...report.rows].reverse()}]) {
    assert.throws(() => render({...report,...change}));
  }
  report.summary.rule.matched++;
  assert.throws(() => render(report));
}
