// Run with a completed E22 or E23 file. Only use this with public sample data.
const fs = require("node:fs");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const ctx = { document: {addEventListener() {}}, e: s => String(s).replaceAll("<", "&lt;") };
vm.runInNewContext(fs.readFileSync("web/reports.js", "utf8"), ctx);
assert(process.argv.length > 2);
for (const path of process.argv.slice(2)) {
  const report = JSON.parse(fs.readFileSync(path));
  const render = ctx.conditionsView;
  report.rows[0].title = "<img>";
  const html = render(report);
  assert(html.includes("21/26"));
  assert(html.includes("26/26"));
  assert(!html.includes("<img>"));
  if (report.mode === "live") assert(html.includes("요청 합계"));
  if (report.mode === "replay") assert(html.includes("관련 표현 미탐지 → 채택"));
  for (const change of [{complete:false}, {calls:1}, {dataset_sha256:"bad"}, {rows:[...report.rows].reverse()}])
    assert.throws(() => render({...report,...change}));
  report.summary.rule.matched++;
  assert.throws(() => render(report));
}
