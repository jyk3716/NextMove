// node tests/test_preparation_page.cjs
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const now = "2026-12-20T17:00", deadline = "2026-12-24T17:00";
const task = (doc,day) => ({doc,day,action:"<예시> & 확인"});
const items = [{id:"manual",title:"<개발>",deadline,stamp:"v1",planStamp:"v1",
  decision:"RECOMMEND",artifact:{},docs:["제외","지도교수","지원서","데모"],
  visibleDocs:["지도교수","지원서","데모"],done:["데모"],plan:[
    task("제외","2026-12-22"),task("지도교수","2026-12-19"),
    task("지원서","2026-12-20"),task("데모","2026-12-21")]}];
const brief = {ready:true,done:[],tasks:[{label:"기획서"},{label:"팀원"}],
  plan:[task("기획서","2026-12-21"),task("팀원","")],deadline};
const card = {site:"dev",key:"aa",brief,fields:{title:"발견",deadline}};
const state = {now,items,radar:{cards:{aa:card},sites:["dev"]}};
const ctx = vm.createContext({state,space:"mine",get:id=>items.find(a=>a.id===id),images:["orbit"],
  nowDay:()=>state.now.slice(0,10),shortDate:d=>d,deadlineLabel:a=>a.deadline,
  e:s=>String(s).replaceAll("<","&lt;"),ic:()=>"",btn:(act,label)=>"["+act+"]"+label});
for (const file of ["discover","preparation"])
  vm.runInContext(fs.readFileSync(require.resolve("../web/"+file+".js"),"utf8"),ctx);
const rows = ()=>Array.from(ctx.preparationRows());
assert.deepEqual(rows().map(r=>r.group).sort(),["done","late","next","today","unassigned"]);
assert.equal(rows().filter(r=>r.overlap).length,0);
const html = ctx.preparationPage();
assert.ok(html.includes('data-task="2" data-id="manual"') && html.includes('data-prep="1" data-key="aa"'));
assert.ok(!html.includes("<개발>") && !html.includes("<예시>"));
assert.equal(html.match(/\[plan\]/g).length,2);
items[0].done=[];
assert.equal(rows().filter(r=>r.overlap).length,2);
assert.ok(ctx.preparationPage().includes("겹쳐요"));
brief.done=[0];
assert.equal(rows().filter(r=>r.overlap).length,0);
assert.equal(rows().find(r=>r.task.doc==="기획서").group,"done");
state.now="2026-12-21T08:00";
assert.equal(rows().find(r=>r.task.doc==="지원서").group,"late");
assert.equal(rows().find(r=>r.task.doc==="데모").group,"today");
for (const update of [{feedback:"hide"},{site:"khu"},{closed:true},{waitingForStart:true},
  {brief:{...brief,ended:true}},{brief:{...brief,ready:false}}]) {
  state.radar.cards.aa={...card,...update};
  assert.equal(rows().length,3);
}
state.radar.cards.aa={...card,item:"manual"};
assert.equal(rows().length,3);
state.radar.cards.aa.feedback="hide";
assert.equal(rows().length,0);
state.radar.cards={};
const kept=items[0];
items[0]={...kept,plan:null,planReset:true};
assert.ok(ctx.preparationPage().includes("이전 준비 계획을 취소했어요") && ctx.preparationPage().includes("[plan]다시 계획하기"));
assert.ok(ctx.planButtons({...items[0],done:[]}).includes("취소했어요"));
items[0]={...items[0],applied:true};
assert.ok(!ctx.preparationPage().includes("취소했어요"));
items[0]=kept;
assert.deepEqual([{anchor:1,step:"start",scene:"start"},{anchor:1,step:"repeat",scene:"start"},{anchor:1,step:"earlier",scene:"earlier"},
  {anchor:1,step:"repeat",scene:"earlier"},{anchor:1,step:"lost",scene:"lost"},{anchor:1,step:"public"},{}].map(r=>ctx.nextDemo(r)?.[0]||""),
  ["repeat","earlier","lost","lost","","",""]);
for(const update of [{applied:true},{planStamp:"v0"},{deadline:now},{artifact:null},{plan:null}]) {
  const original=items[0];
  items[0]={...original,...update};
  assert.equal(rows().length,0);
  assert.ok(ctx.preparationPage().includes("기회 보드"));
  items[0]=original;
}
