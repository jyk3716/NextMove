"use strict";
const channels = {af:"AIFactory", dku:"단국대 SW", khu:"경희대 SW", dev:"Dev Event"};
let watchFilter = "all";
const unreadCount = () => Object.values(state?.radar?.cards || {}).filter(c => c.unread).length;
const watchDate = d => d ? d.slice(0,16).replace("T"," ") : "미확인";
const watchGroup = c => c.feedback === "hide" ? "hide" :
  ["RECOMMEND","UPDATE","RETRACT"].includes(c.decision) ? "focus" :
  c.decision === "DEFER" ? "wait" : "quiet";
function watchCard(c) {
  const f = c.fields, key = ' data-key="'+e(c.key)+'"';
  const link = /^https:\/\//i.test(c.url) && c.site !== "demo" ?
    '<a target="_blank" rel="noopener noreferrer" href="'+e(c.url)+'">원문 열기 ↗</a>' : "";
  const feedback = [["more","비슷한 기회 우선"],["less","후순위"],["hide","숨기기"]]
    .map(([v,label]) => btn("watchVote",c.feedback===v ? label+" 취소" : label,"",
       "small "+(c.feedback===v?"soft":"outline"),key+' data-value="'+(c.feedback===v?"":v)+'"')).join("");
  const detail = (label, text) => text ? '<p><strong>'+label+'</strong>'+e(text)+'</p>' : "";
  const needsAnswer = c.condition !== "adult_student" || state.profile.adult !== "yes" || c.answer === "no";
  const questions = c.question && needsAnswer && !c.manual && !c.closed && !c.expired && !get(c.item || "-")?.applied ?
    '<div class="watch-question"><strong>'+e(c.question)+'</strong><div class="watch-line">'+
    [["yes","예"],["no","아니요"],["unknown","미확인"]].map(([v,t])=>btn("watchConfirm",t,"",
      (c.answer || "unknown")===v?"small soft":"small outline",
      key+' data-value="'+v+'" aria-pressed="'+((c.answer || "unknown")===v)+'"')).join("")+
    '</div></div>' : "";
  const proof = detail("접수 근거", c.proof || "마감을 확정할 근거가 부족해요.") +
    detail("행사·활동", c.activity.join("\n")) + detail("자격", c.eligibility.join("\n")) +
    detail("준비할 일", c.verified ? f.docs.join("\n") : "") +
    detail("발견한 목록", c.listing) +
    (c.links || []).filter(u=>u!==c.url && /^https:\/\//i.test(u)).map(u=>
      '<p><a target="_blank" rel="noopener noreferrer" href="'+e(u)+'">추가 근거 열기 ↗</a></p>').join("") +
    detail("이전 원문", c.previous ? [c.previous.proof,...c.previous.activity,...c.previous.eligibility].filter(Boolean).join("\n") : "") +
    detail("마지막 조회",watchDate(c.checked)) +
    '<pre>'+e(f.source)+'</pre>';
  const item = c.item && get(c.item);
  return '<article class="watch-card'+(c.unread?" fresh":"")+'"><div class="watch-line">'+
    badge(c)+(c.unread?'<b class="watch-new">새 소식</b>':"")+
    '<span>'+e(f.org)+(c.official?"":" · 목록 정보")+'</span>'+link+'</div><h3>'+e(c.title)+'</h3>'+
    '<div class="watch-meta">접수 마감 '+e(c.until ? c.until+" · 시각 미확인" : watchDate(f.deadline))+
    (c.practical?"　·　실습·프로젝트":"")+(c.weight?"　·　선호 "+(c.weight>0?"+":"")+c.weight:"")+'</div>'+
    (c.previous?'<div class="watch-diff">'+e(c.changes.join(" · ").replace(/(\d)T(\d)/g,"$1 $2"))+"</div>":"")+
    '<p>'+e(c.reason)+'</p>'+questions+'<details><summary>근거와 원문 비교</summary>'+proof+'</details>'+
    '<div class="watch-line">'+(item ? btn("jump","기회 보드에서 보기","","soft small",'data-id="'+e(c.item)+'"') :
    !c.closed && !c.expired ? btn("watchEdit","내용 확인 후 추가","","soft small",key) : "")+feedback+'</div></article>';
}
function showDiscovery(area) {
  const r = state.radar || {}, demo = space==="demo";
  const sites = r.sites || Object.keys(channels);
  const cards = Object.values(r.cards || {}).sort((a,b) =>
    Number(!!b.unread)-Number(!!a.unread) ||
    ["focus","wait","quiet","hide"].indexOf(watchGroup(a))-["focus","wait","quiet","hide"].indexOf(watchGroup(b)) ||
    b.weight-a.weight || Number(b.practical)-Number(a.practical) ||
    (a.fields.deadline || "z").localeCompare(b.fields.deadline || "z"));
  const controls = demo ? [["start",r.anchor?"처음부터":"세 공고 탐색"],["repeat","다시 탐색"],["earlier","마감 앞당김"],["lost","자격 상실"],["public","실제 공고 발췌 5건"]]
    .map(([v,label])=>btn("watchDemo",label,"",(!r.anchor && v==="start" || r.step===v)?"primary":"outline",
      'data-step="'+v+'"'+((!r.anchor || r.step==="public") && !["start","public"].includes(v)?" disabled":""))).join("") + btn("watchTrace","Deep Agents 기록","","soft") :
    btn("watchScan","지금 탐색","refresh-cw","primary")+
    btn("watchToggle",r.enabled?"자동 탐색 중지":"자동 탐색 켜기","","outline");
  const status = {ok:"확인",partial:"일부 실패",empty:"목록 없음",error:"연결 실패"};
  const reports = (r.reports||[]).map(x => '<span class="watch-site '+x.status+'">'+e(x.label)+" · "+
    (x.error==="gaierror"?"DNS 연결 실패":status[x.status])+" · 목록 "+x.read+'건'+
    (x.attempted?' · 원문 '+x.details+'/'+x.attempted+'건':"")+'</span>').join("");
  const options = demo ? "" : '<details class="watch-config"><summary>탐색 출처 · 간격 · 참석 불가일</summary>'+
    '<div class="watch-line">'+Object.entries(channels).map(([v,t])=>'<label><input name="site" type="checkbox" value="'+v+'" '+
      (sites.includes(v)?"checked":"")+'>'+t+'</label>').join("")+
    '<label>반복 <select id="watchInterval">'+[1,3,6,12,24].map(v=>'<option value="'+v+'" '+(v===(r.interval||6)?"selected":"")+'>'+v+'시간마다</option>').join("")+
    '</select></label></div><div class="watch-line"><label>참석 불가일 <input id="watchDays" placeholder="2026-12-21, 2027-01-12" value="'+e((r.busyDays||[]).join(", "))+'"></label>'+
    '<label><input id="watchReview" type="checkbox" '+(r.autoReview?"checked":"")+'>새 추천·변경 중 한 건을 로컬 Qwen3로 추가 검토</label>'+
    btn("watchSettings","설정 저장","","soft small")+'</div><p>행사에 명시된 날짜와 비교해요. 대회 종료일은 참석일로 보지 않아요. 시간대는 직접 확인해 주세요. 프로필은 PC에만 저장해요.</p></details>';
  const tabs = [["all","전체"],["focus","추천·변경"],["wait","확인 필요"],["quiet","알림 제외"],["hide","숨김"]];
  const filtered = k => cards.filter(c=> k==="all" ? watchGroup(c)!=="hide" : watchGroup(c)===k);
  area.innerHTML = '<section class="watch"><div class="watch-hero"><div class="watch-eyebrow">'+
    (demo?(r.step==="public"?"공식 일정 발췌 재생 · 2026.12.19 기준":"시연용 가상 공고"):r.enabled?"자동 탐색 중 · "+r.interval+"시간마다":"자동 탐색 꺼짐")+
    (r.last?"　·　최근 탐색 "+watchDate(r.last)+" KST":"")+'</div><h2>'+
    (r.last ? "최근 탐색에서 새 알림 "+r.alerts+"건" : demo?"세 공고 중 어떤 기회를 알릴까요?":"관심 분야에 맞는 기회를 먼저 찾아볼게요.")+
    '</h2><p>'+(demo?(r.step==="public"?"시각을 비교하는 자료예요. 지원 자격을 생략했으므로 추천하지 않아요.":"가상 공고를 읽고 내 조건에 맞춰 판단해요. 반복 탐색과 마감 변경, 자격 상실을 순서대로 시험해 보세요."):
    "앱 실행 중 공개 목록과 원문을 확인해요. 목록에만 있는 정보는 추천하지 않아요. 일정 저장은 승인 후에만 가능해요.")+
    '</p><div class="watch-line">'+controls+'</div>'+options+
    (reports?'<div class="watch-line">'+reports+'</div>':"")+'</div>'+
    '<div class="watch-line watch-tabs">'+tabs.map(([k,t])=>btn("watchFilter",t+" "+filtered(k).length,"",
      watchFilter===k?"soft small":"outline small",'data-value="'+k+'"')).join("")+
    (unreadCount()?btn("watchRead","모두 읽음","","small outline"):"")+'</div>'+
    (r.history?.length?'<details class="watch-trace"><summary>알림 이력 '+r.history.length+'건</summary>'+
      r.history.map(h=>'<p>'+e(watchDate(h.time))+' · '+e(acts[h.decision])+" · "+e(h.title)+"<br>"+e(h.reason)+'</p>').join("")+'</details>':"")+
    '<div class="watch-grid">'+(filtered(watchFilter).map(watchCard).join("")||
      '<p class="watch-empty">'+(r.last?"여기에 표시할 기회가 없어요.":"탐색을 시작하면 공고별 판단과 근거가 여기에 표시돼요.")+'</p>')+'</div></section>';
}
async function watchAction(b) {
  const {act,key,value,step} = b.dataset, r=state.radar || {};
  if (act==="watchFilter") { watchFilter=value; stage(); return; }
  if (act==="watchTrace") {
    const trace = await api("trace");
    if (space !== "demo") return;
    pending = "";
    openDialog("Deep Agents 실행 기록",
      '<div class="notice">E27 · 가상 공고에 대한 로컬 실측 기록을 재생해요. 지금 모델을 호출하지 않아요. Qwen3 4B 제안 5회, 중복 생략 1회.</div>'+
      trace.rows.map((row,i) => '<details class="watch-trace" '+(i===3?"open":"")+'><summary>'+
        (i+1)+". "+e(row.event)+"　"+(row.proposed? e(acts[row.proposed])+" → "+e(acts[row.final]):"호출 생략 · 새 알림 0건")+'</summary>'+
        '<p>'+e(row.steps.map(t=>t.tool).join(" → ")||"동일한 공고와 이전 판단 유지")+'</p>'+
        '<p>'+e(row.result || "기존 추천을 유지했어요.")+'</p><b>일정 · '+
        e(({pending:"승인 대기",none:"제안 없음",rejected:"거절"})[row.approval] || row.approval)+'</b>'+
        (row.reference?'<p>'+e(row.reference).replace(/\n/g,"<br>")+'</p>':"")+
        row.steps.map(t=>'<small>'+e(t.tool)+" · "+e(t.id)+'</small><br>').join("")+
        '</details>').join(""),"",true);
    return;
  }
  if (act==="watchRead") return change("read");
  if (act==="watchConfirm") {
    const c = r.cards[key];
    await change("confirm_condition",{key,version:c.version,answer:value});
    const updated = state.radar.cards[key];
    if (watchFilter !== "all" && watchFilter !== watchGroup(updated)) {
      watchFilter = watchGroup(updated);
      stage();
    }
    toast("저장한 답변으로 다시 판단했어요. " + acts[updated.decision]);
    return;
  }
  if (act==="watchEdit") return editor(r.cards[key].fields);
  if (act==="watchVote") return change("feedback",{key,value},"탐색 선호를 저장했어요. 지원 자격은 그대로예요.");
  if (act==="watchDemo") { if (["start","public"].includes(step) && r.anchor && !confirm("이전 자동 탐색 예시와 해당 예시 일정을 초기화할까요?")) return; watchFilter="all"; return change("scenario",{step}); }
  if (act==="watchScan") {
    const html=b.innerHTML;
    b.disabled=true; b.textContent="공고 확인 중…"; watchFilter="all";
    try { await change("scan"); } finally { b.disabled=false; b.innerHTML=html; }
    return;
  }
  const enabled=act==="watchToggle"?!r.enabled:!!r.enabled;
  return change("settings",{enabled,interval:Number($("#watchInterval").value),
    sites:$$('.watch input[name="site"]:checked').map(x=>x.value),
    autoReview:$("#watchReview").checked,busyDays:$("#watchDays").value.split(/[,\s]+/).filter(Boolean)},
    enabled?"앱이 열려 있는 동안 자동으로 탐색해요.":"탐색 설정을 저장했어요.");
}
