// Run with node tests/test_calendar.cjs. No DOM or network access.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const code = fs.readFileSync(require.resolve("../web/preparation.js"), "utf8");
const parse = vm.runInNewContext(code + "\ncalendarDays");
const compare = vm.runInNewContext(code + "\ncomparePlans", {e:String, shortDate:s=>s.slice(5)});
const rendered = compare(require("../evaluation/reference/e59-demo.json"));
for (const part of ["캐시","큐","12-23","12-22","read_application","submit_plan"]) assert.ok(rendered.includes(part));
const days = event => Array.from(parse("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n" + event +
  "\r\nEND:VEVENT\r\nEND:VCALENDAR", "2026-12-20", "2026-12-27"));
assert.deepEqual(days("DTSTART;VALUE=DATE:20261219\nDTEND;VALUE=DATE:20261222"), ["2026-12-20","2026-12-21"]);
assert.deepEqual(days("DTSTART:20261220T150000Z\nDTEND:20261221T150000Z"), ["2026-12-21"]);
assert.deepEqual(days("DTSTART;TZID=Asia/Seoul:20261226T233000\nDTEND;TZID=Asia/Seoul:20261227T001000"), ["2026-12-26"]);
assert.deepEqual(days("DTSTART:20261222T001200\nTRANSP:TRANSPARENT"), []);
assert.deepEqual(days("DTSTART:20261222T001200\nSTATUS:CANCELLED"), []);
assert.deepEqual(days("DTSTART:20261222T001200\nDTEND:20261222T001200"), ["2026-12-22"]);
assert.throws(()=>days("DTSTART:20261222T001200\nRRULE:FREQ=DAILY"));
assert.throws(()=>days("DTSTART;TZID=America/New_York:20261222T001200"));
assert.throws(()=>days("DTSTART:20261232T001200"));
