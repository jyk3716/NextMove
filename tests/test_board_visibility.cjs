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
assert.equal(ids(false).length,8);
state.radar.sites=["khu"];
assert.deepEqual(ids(),["manual","linked","found-b"]);
state.radar.sites=[];
assert.deepEqual(ids(),["manual"]);
ctx.space="demo";
assert.deepEqual(ids(),["manual","linked","found-a","found-b"]);

// Keep both digits in the earlier and revised closing hours.
Object.assign(ctx, {e:String, ic:()=>"", btn:()=>""});
state.profile = {};
const detail = ctx.watchDetail({...cards.selected,activity:[],eligibility:[],review:true,
  changes:["접수 마감 2026-12-21T20:00 → 2026-12-22T20:00"]});
assert.ok(detail.includes("접수 마감 2026-12-21 20:00 → 2026-12-22 20:00"));
