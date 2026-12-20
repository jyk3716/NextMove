// node tests/test_board_visibility.cjs
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(require.resolve("../web/discover.js"), "utf8");
const now = "2026-12-20T17:00";
const active = "2026-12-20T18:00";
function card(site, key, extra={}) {
  return {site,key,fields:{deadline:active},brief:{ended:false,tasks:[]},unread:true,...extra};
}
const cards = {
  selected:card("dku","a"),
  disabled:card("khu","b"),
  linked:card("khu","c",{item:"linked"}),
  closed:card("dku","d",{closed:true}),
  dated:card("dku","e",{brief:{ended:true}}),
  expired:card("dku","f",{expired:true}),
};
const state = {now,radar:{sites:["dku"],cards},items:[
  {id:"manual",deadline:active},{id:"linked",deadline:active},{id:"past",deadline:now},
]};
const ctx = {state,space:"mine",images:["icon"],get:id=>state.items.find(i=>i.id===id)};
vm.createContext(ctx);
vm.runInContext(source,ctx);
const ids = (board=true) => Array.from(ctx.opportunities(board),a=>a.id);
assert.deepEqual(ids(),["manual","found-a"]);
assert.equal(vm.runInContext("unreadCount()",ctx),1);
ctx.status = a=>a.applied?"APPLIED":a.decision;
cards.selected.decision = "DEFER";
cards.selected.brief.conditional = true;
const suggestion = ctx.opportunities().find(a=>a.id==="found-a");
assert.ok(ctx.matchesTab(suggestion,"good"));
assert.equal(ctx.group({...suggestion,watch:{waitingForStart:true}}),"check");
assert.equal(ctx.group({...suggestion,watch:{waitingForStart:true},applied:true}),"applied");
assert.ok(!ctx.matchesTab(suggestion,"check"));
assert.ok(!ctx.matchesTab({...suggestion,applied:true},"good"));
assert.ok(!ctx.matchesTab({...suggestion,conditional:false},"good"));
assert.ok(!ctx.matchesTab({...suggestion,watch:{feedback:"hide"}},"good"));
assert.ok(ctx.matchesTab({decision:"DEFER",conditional:true},"good"));
state.profile={goals:["frontend"]};
const adjacent = {discovered:true,topics:["software"],decision:"SILENT",watch:{brief:{related:true}}};
assert.equal(ctx.group(adjacent),"check");
assert.equal(ctx.group({...adjacent,checks:{school_only:"불충족"}}),"excluded");
assert.equal(ctx.group({...adjacent,applied:true}),"applied");
assert.equal(ctx.group({...adjacent,watch:{brief:{related:false}}}),"outside");
const game = {topics:["game"],decision:"DEFER"};
assert.ok(ctx.matchesTab(game,"outside"));
assert.ok(ctx.matchesTab({...game,applied:true},"applied"));
assert.ok(ctx.matchesTab({...game,reason:"ELIGIBILITY_CONFLICT"},"excluded"));
assert.ok(ctx.matchesTab({...game,checks:{adult_only:"불충족"}},"excluded"));
assert.ok(ctx.matchesTab({...game,topics:["other"]},"check"));
assert.ok(ctx.matchesTab({...game,watch:{conflict:["2026-12-21"]}},"excluded"));
state.profile.goals.push("game");
assert.ok(ctx.matchesTab(game,"check"));
cards.selected.administrative=true;
assert.deepEqual(ids(),["manual"]);
assert.equal(vm.runInContext("unreadCount()",ctx),0);
cards.selected.administrative=false;
assert.equal(ids(false).length,8);
state.radar.sites=["khu"];
assert.deepEqual(ids(),["manual","linked","found-b"]);
state.radar.sites=[];
assert.deepEqual(ids(),["manual"]);
ctx.space="demo";
assert.deepEqual(ids(),["manual","linked","found-a","found-b"]);

// An end-of-day cutoff sorts at midnight but belongs to the printed day.
const app = fs.readFileSync(require.resolve("../web/app.js"), "utf8");
const clock = vm.createContext({state});
vm.runInContext(app.slice(app.indexOf("const nowDay ="), app.indexOf("const get =")), clock);
clock.a = {deadline:"2026-12-21T00:00",watch:{brief:{closingDay:"2026-12-20",deadline:"2026-12-21T00:00"}}};
assert.equal(vm.runInContext("deadlineLabel(a)",clock),"12월 20일 밤 12시");
assert.equal(vm.runInContext("deadlineLabel(a,false)",clock),"12월 20일");
assert.equal(vm.runInContext("dd(a)",clock),"D-Day");
clock.a.watch.manual = true;
assert.equal(vm.runInContext("deadlineLabel(a)",clock),"12월 21일 00:00");
assert.equal(vm.runInContext("dd(a)",clock),"D-1");

// Keep both digits in the earlier and revised closing hours.
Object.assign(ctx, {e:String, ic:()=>"", btn:()=>""});
state.profile = {};
const detail = ctx.watchDetail({...cards.selected,activity:[],eligibility:[],review:true,
  changes:["접수 마감 2026-12-21T20:00 → 2026-12-22T20:00"]});
assert.ok(detail.includes("접수 마감 2026-12-21 20:00 → 2026-12-22 20:00"));

state.profile.goals = ["frontend"];
ctx.topics = {frontend:"프론트엔드"};
const notice = {official:true,fields:{topics:["frontend"]},flags:["접수 마감 시각 미확인","지원 자격 근거 부족"],
  reason:"접수 마감 시각 미확인 · 지원 자격 근거 부족",brief:{quotes:[],facts:[],conditional:true,
    deadline:active,source:"원문",disclosure:"기재 없음"}};
assert.match(ctx.foundEvidence(notice),/별도 자격 제한이 적혀 있지 않아요/);
notice.brief.conditional = false;
assert.doesNotMatch(ctx.foundEvidence(notice),/미확인|근거 부족|누구나/);
notice.brief.disclosure = "제한 없음";
assert.match(ctx.foundEvidence(notice),/누구나/);

// The action belongs to the first line. Both rows share the same divider.
ctx.dd = () => "D-1";
const both = ctx.dateRows({deadline:active,watch:{brief:{scheduleText:"1월 1일 ~ 1월 2일"}}},
  "접수 마감","12월 20일 18:00",'<button data-act="watchTime">AI로 마감 근거 찾기</button>');
assert.ok(both.indexOf("접수 마감") < both.indexOf("watchTime"));
assert.ok(both.indexOf("watchTime") < both.indexOf("행사 일정"));
assert.equal((both.match(/class="dates"/g)||[]).length,1);
assert.doesNotMatch(ctx.dateRows({},"접수","마감 미확인",""),/행사 일정|watchTime|D-1/);

// A change is an event on the card, not a separate destination.
const previous = {proof:"2026-12-21 20:00",activity:[],eligibility:[]};
for (const [item, destination] of [
  [{discovered:true,decision:"UPDATE",watch:{previous}}, "good"],
  [{decision:"RETRACT",reason:"LOST_ELIGIBILITY",watch:{previous}}, "excluded"],
  [{decision:"DEFER",watch:{review:true,previous}}, "check"],
  [{applied:true,watch:{previous}}, "applied"],
]) {
  assert.ok(ctx.matchesTab(item,"all"));
  assert.ok(ctx.matchesTab(item,destination));
  assert.ok(!ctx.matchesTab(item,"changed"));
}
