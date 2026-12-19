// Run with a completed E25 replay. No model calls.
const fs = require("node:fs");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const ctx = { document: {addEventListener() {}}, e: s => String(s).replaceAll("<", "&lt;") };
vm.runInNewContext(fs.readFileSync("web/reports.js", "utf8"), ctx);
const d = JSON.parse(fs.readFileSync(process.argv[2]));
const render = ctx.citationView;
d.runs[0].rows[0].title = "<img>";
const html = render(d);
assert(html.includes("22/26") && html.includes("14/26"));
assert(html.includes("원문 대조") && html.includes("학교 제한 없음"));
assert(!html.includes("<img>"));
for (const patch of [{calls:1},{mode:"live"},{complete:false},{runs:d.runs.slice(1)},{runs:[...d.runs].reverse()}])
  assert.throws(()=>render({...d,...patch}));
d.runs[0].summary.after.matched++;
assert.throws(()=>render(d));
