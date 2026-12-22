"use strict";
const campusNames = {dku:"단국대학교", khu:"경희대학교", daegu:"대구대학교", koreatech:"한국기술교육대학교"};
const channels = {af:"AIFactory", dev:"Dev Event", dku:"단국대 SW", dkuNotice:"단국대 일반공지", khu:"경희대 SW",
  daegu:"대구대 SW", koreatech:"한국기술교육대 컴퓨터공학부"};
const campusBoards = {dku:["dku","dkuNotice"]};
const boardsOf = campus => campusBoards[campus] || (campus ? [campus] : []);
const campusSites = Object.keys(campusNames).flatMap(boardsOf);
function onBoard(c) {
  if (space === "mine" && state.radar?.sites && !state.radar.sites.includes(c.site)) return false;
  if (c.administrative || c.closed || c.expired || c.brief?.ended) return false;
  const item = c.item && get(c.item);
  return !item || (item.reason !== "CLOSED" && item.deadline > state.now.slice(0,16));
}
const unreadCount = () => Object.values(state?.radar?.cards || {}).filter(c => c.unread && onBoard(c)).length;
const watchDate = d => d ? d.slice(0,16).replace("T"," ") : "미확인";
// A linked discovery and its preparation record occupy one row, with one detail view.
function opportunities(boardOnly = true) {
  const cards = Object.values(state.radar?.cards || {});
  const byItem = new Map(cards.filter(c => c.item).map(c => [c.item, c]));
  const items = state.items.filter(a => !boardOnly ||
    (a.reason !== "CLOSED" && a.deadline > state.now.slice(0,16) &&
      (!byItem.has(a.id) || onBoard(byItem.get(a.id))))).map(a => ({...a, watch:byItem.get(a.id)}));
  for (const c of cards) {
    if (boardOnly && !onBoard(c)) continue;
    if (c.item && get(c.item)) continue;
    items.push({...c.fields, id:"found-"+c.key, art:parseInt(c.key.slice(0,2),16)%images.length,
      watch:c, discovered:true, deadline:c.brief?.deadline || c.fields.deadline || c.until || "",
      saved:!!c.saved, updated:c.checked, decision:c.brief?.ready ? "RECOMMEND" : c.decision, conditional:!!c.brief?.conditional});
  }
  return items;
}
function group(a) {
  if (a.applied) return "applied";
  if (a.watch?.waitingForStart) return "check";
  if (a.conditional || a.artifact || (a.discovered && ["RECOMMEND","UPDATE"].includes(a.decision))) return "good";
  const c = a.watch, p = state.profile;
  if (["ELIGIBILITY_CONFLICT","LOST_ELIGIBILITY","PROFILE_EXCLUDED"].includes(a.reason) ||
      Object.values(a.checks || {}).includes("불충족") ||
      (!c?.manual && (c?.brief?.facts?.some(f=>f.status==="불충족") || c?.answer==="no")) ||
      c?.conflict?.length || (a.kind==="advanced_kdt" && p?.preferences?.advanced_kdt==="exclude"))
    return "excluded";
  if (c?.inviteOnly || c?.review || c?.paused || c?.accessNote ||
      c?.startsAt > state.now.slice(0,16) || c?.opens > state.now.slice(0,10)) return "check";
  if (a.topics?.includes("other") || a.related || (a.discovered && c?.brief?.related)) return "check";
  if (a.topics?.length && p?.goals && !a.topics.some(t=>p.goals.includes(t))) return "outside";
  return "check";
}
function matchesTab(a, key) {
  if (a.watch?.feedback === "hide") return key === "hide";
  if (key === "all") return true;
  return group(a) === key;
}
function compareRows(a,b) {
  return Number(!!b.watch?.unread)-Number(!!a.watch?.unread) ||
    (b.watch?.weight||0)-(a.watch?.weight||0) ||
    Number(!!b.watch?.practical)-Number(!!a.watch?.practical) ||
    (a.deadline || "z").localeCompare(b.deadline || "z");
}
function focusOpportunity(id, key, prefer="all") {
  const a = opportunities().find(x => key ? x.watch?.key === key : x.id === id);
  if (!a) return;
  page = "board";
  followFirstTab = false;
  query = "";
  tab = a.watch?.feedback==="hide" ? "hide" : matchesTab(a,prefer) ? prefer : group(a);
  active = a.id;
  mobileDetail = true;
  modal.close();
  render();
  window.scrollTo(0,0);
  $(".card.active")?.scrollIntoView({block:"nearest"});
}
function scanError(r) {
  const reports = r.reports || [];
  if (!reports.some(x=>["partial","error"].includes(x.status))) return "";
  if (reports.some(x=>x.status!=="error")) return "일부 실패";
  return reports.every(x=>x.error==="gaierror" || x.issues?.every(i=>i.kind==="dns")) ? "DNS 오류" : "탐색 실패";
}
function sourceReport(x, enabled) {
  const stages = {robots:"수집 정책",listing:"목록",detail:"원문",organizer:"주최 측 페이지",extract:"정보 추출",poster:"포스터 OCR",dynamic:"동적 화면"};
  const causes = {dns:"DNS 오류",timeout:"시간 초과",network:"연결 오류",http:"HTTP",tls:"TLS 오류",
    policy:"수집 제한",content:"본문 확인 실패",external:"별도 안내 페이지 확인 필요",no_text:"정적 본문 없음",
    ocr:"한국어 OCR 확인 필요",limit:"조회 한도 도달",renderer:"Edge·Node.js 실행 확인 필요"};
  const status = {ok:"확인",partial:"일부 실패",empty:"목록 미확인",error:"실패"};
  const redirects = {origin:"다른 사이트로 이동",loop:"반복 이동",other_path:"다른 경로로 이동",parameters:"허용 범위 밖 이동"};
  const issues = new Set((x.issues||[]).map(i=>
    [i.host,stages[i.stage],causes[i.kind],i.code,redirects[i.redirect],
      i.retrySeconds ? "조회 당시 약 "+Math.ceil(i.retrySeconds/60)+"분 대기" : ""].filter(Boolean).join(" ")));
  const lines = [x.label+" · "+(x.error==="gaierror" && !issues.size?"DNS 오류":status[x.status]),
    "목록 "+x.found+"건 · 읽음 "+x.read+"건"+(x.attempted?" · 원문 "+x.details+"/"+x.attempted+"건":""),
    ...(x.dynamic ? ["동적 페이지 "+x.dynamic+"건"] : []),
    ...(x.organizers ? ["주최 측 본문 "+x.organizers+"건"] : []),
    ...(x.posters ? ["포스터 OCR "+x.posters+"건"] : []), ...issues];
  if (x.lastRead && x.lastRead!==x.attempt) lines.push("마지막 수집 "+watchDate(x.lastRead));
  if (enabled && x.retry) lines.push("재시도 예정 "+watchDate(x.retry));
  return '<span class="watch-site '+x.status+'">'+lines.map(e).join("<br>")+'</span>';
}
function watchStatus() {
  const r = state.radar || {};
  const error = scanError(r);
  const label = space==="demo" ? (r.step==="public" ? "공개 발췌 재생" : "예시 체험") :
    r.enabled ? "자동 탐색 중" : "자동 탐색 꺼짐";
  return '<button type="button" class="scan-state '+(r.enabled?"on":"")+'" data-act="watchOptions">'+
    '<i></i>'+label+(r.last ? " · 시도 "+watchDate(r.last).slice(5).replace("-","/") :
    space==="mine" ? " · 탐색 전" : "")+
    (error ? '<b>'+error+'</b>' : "")+'</button>';
}
function nextDemo(r) {
  if (!r?.anchor || r.step==="public") return null;
  const scene = r.scene || r.step;
  return r.step==="start" ? ["repeat","다시 탐색"] : scene==="start" ? ["earlier","마감 앞당김"] :
    scene==="earlier" ? ["lost","자격 상실"] : null;
}
function watchTools() {
  const demo = space==="demo", unread = unreadCount(), next = demo ? nextDemo(state.radar) : null;
  return '<div class="scan-tools">'+(unread ? btn("watchHistory","새 소식 "+unread,"","soft small") : "")+
    (next ? btn("watchDemo","다음 · "+next[1],"arrow-right","soft",'data-step="'+next[0]+'"') : "")+
    (demo ? btn("watchOptions","탐색 체험","refresh-cw","outline") :
      btn("watchScan","지금 탐색","refresh-cw","outline")+
      ib("watchOptions","탐색 설정","settings","outline"))+'</div>';
}
function watchDetail(c) {
  const f = c.fields, key = ' data-key="'+e(c.key)+'"';
  const link = /^https:\/\//i.test(c.url) && c.site !== "demo" ?
    '<a target="_blank" rel="noopener noreferrer" href="'+e(c.url)+'">원문 열기 ↗</a>' : "";
  const feedback = [["more","비슷한 기회 우선"],["less","후순위"],["hide","숨기기"]]
    .map(([v,label]) => btn("watchVote",c.feedback===v ? label+" 취소" : label,"",
       "small "+(c.feedback===v?"soft":"outline"),key+' data-value="'+(c.feedback===v?"":v)+'"')).join("");
  const detail = (label, text) => text ? '<p><strong>'+label+'</strong>'+e(text)+'</p>' : "";
  const vision = c.vision?.text
    ? '<details><summary>포스터 보조 판독 · '+e(c.vision.model)+ic("chevron-down",15)+'</summary>'+
      '<p>날짜와 자격은 포스터 원본에서 확인하세요. 판독 내용은 추천과 일정에 반영되지 않아요.</p>'+
      '<pre>'+e(c.vision.text)+'</pre></details>'
    : c.vision?.error ? '<p>'+(c.vision.error==="model"?"설치된 보조 모델을 확인할 수 없어요.":"보조 판독을 완료하지 못했어요.")+
      ' 포스터 원본에서 내용을 확인해 주세요.</p>' : "";
  const known = (c.condition==="adult_student" && state.profile.adult==="yes") ||
    (c.condition==="domestic_student" && state.radar?.campusSite && ["student","leave"].includes(state.profile.education));
  const needsAnswer = !known || c.answer==="no";
  const questions = c.question && needsAnswer && !c.manual && !c.closed && !c.expired && !get(c.item || "-")?.applied ?
    '<div class="watch-question"><strong>'+e(c.question)+'</strong><div class="watch-line">'+
    [["yes","예"],["no","아니요"],["unknown","미확인"]].map(([v,t])=>btn("watchConfirm",t,"",
      (c.answer || "unknown")===v?"small soft":"small outline",
      key+' data-value="'+v+'" aria-pressed="'+((c.answer || "unknown")===v)+'"')).join("")+
    '</div></div>' : "";
  const proof = detail("접수 근거", c.brief?.proof || c.proof || "마감을 확정할 근거가 부족해요.") +
    detail("행사·활동", c.activity.join("\n")) + detail("자격", (c.brief?.quotes || c.eligibility).join("\n")) +
    detail("준비할 일", c.brief?.tasks.filter(t=>t.kind!=="확인").map(t=>t.label).join("\n")) +
    detail("발견한 목록", c.listing) +
    (c.originalPoster ? '<p><a target="_blank" rel="noopener noreferrer" href="'+e(c.originalPoster)+'">학교 게시물 포스터 열기 ↗</a></p>' : "") +
    (c.dynamic ? detail("수집 방식","브라우저에서 불러온 동적 본문") : "") +
    (c.poster ? detail("포스터 OCR · 원본과 대조하세요",(c.posterLines||[]).join("\n"))+
      '<a target="_blank" rel="noopener noreferrer" href="'+e(c.poster)+'">포스터 원본 열기 ↗</a>' : "") +
    (c.links || []).filter(u=>u!==c.url && /^https:\/\//i.test(u)).map(u=>
      '<p><a target="_blank" rel="noopener noreferrer" href="'+e(u)+'">추가 근거 열기 ↗</a></p>').join("") +
    detail("이전 원문", c.previous ? [c.previous.proof,...c.previous.activity,...c.previous.eligibility].filter(Boolean).join("\n") : "") +
    detail("마지막 조회",watchDate(c.checked)) +
    '<pre>'+e(f.source)+'</pre>';
  const change = c.previous || c.review;
  const review = c.topicReview;
  const editable = space==="mine" && !c.item && !c.manual && (review || f.topics.includes("other")) &&
    onBoard(c) && c.feedback!=="hide";
  const picker = editable ? '<details><summary>분야 직접 선택'+ic("chevron-down",15)+'</summary>'+
    '<p>마감일 없이 분야만 저장할 수 있어요. 원문이 바뀌면 다시 분류해요.</p>'+
    '<div class="watch-line"><select aria-label="공고 분야">'+Object.entries(topics).map(([value,label])=>
      '<option value="'+e(value)+'"'+(f.topics.includes(value)?" selected":"")+'>'+e(label)+'</option>').join("")+
    '</select>'+btn("watchSetTopic","분야 저장","","soft small",key)+'</div></details>' : "";
  const subject = review?.manual ? '<p class="topic-review">직접 선택 · '+e(topics[review.topic])+'</p>' :
    review ? '<p class="topic-review">'+ic("sparkles",15)+
    (review.quote ? 'AI 분야 분류 · '+e(topics[review.topic])+'<br>“'+e(review.quote)+'”' :
     'AI가 분야를 확정하지 못했어요. 원문을 보고 분야를 직접 선택할 수 있어요.')+'</p>' :
    editable
      ? btn("watchTopic","AI로 분야 확인","sparkles","soft small",key) : "";
  return '<section class="watch">'+
    subject+picker+
    (c.organizerUrl?.startsWith("https://") ? '<p class="source-quote">'+
      (c.organizerStale ? "이번 조회에 실패해 이전 본문을 표시해요." : c.organizerRead ? "주최 측 본문 대조 완료" : "주최 측 본문을 확인하지 못했어요.")+
      '　<a target="_blank" rel="noopener noreferrer" href="'+e(c.organizerUrl)+'">주최 측 페이지 열기 ↗</a></p>' : "")+
    (c.accessNote ? '<p class="notice">'+e(c.accessNote)+'</p>' : "")+
    (change?'<div class="watch-diff">'+e(c.changes.join(" · ").replace(/(\d)T(?=\d)/g,"$1 "))+'</div>':"")+
    (c.item && (c.review || (!c.verified && !c.manual)) && c.reason !== get(c.item)?.message ? '<p>'+e(c.reason)+'</p>' : "")+
    (questions && c.answer==="yes" ? '<details><summary>확인한 참여 조건 수정'+ic("chevron-down",15)+'</summary>'+questions+'</details>' : questions)+
    '<details><summary>'+ic("file-text",16)+'탐색 근거와 원문 비교'+ic("chevron-down",15)+'</summary>'+
    proof+'</details>'+vision+'<div class="watch-line">'+feedback+link+'</div></section>';
}
function trackPicker(c, plan) {
  return '<div class="watch-line" role="group" aria-label="참가 부문">'+
    [["idea","아이디어 기획"],["product","제품·서비스 개발"],["","미정"]].map(([v,title])=>
      btn("watchTrack",title,"",(c.prepTrack||"")===v?"soft small":"outline small",
        'data-key="'+e(c.key)+'" data-value="'+v+'" aria-pressed="'+((c.prepTrack||"")===v)+'"')).join("")+
    '</div>'+(plan?'<p class="prep-note">부문을 바꾸면 적용한 맞춤 계획이 초기화돼요.</p>':"");
}
function foundChecklist(c) {
  const b = c.brief;
  if (!b?.tasks.length) return "";
  const total = b.tasks.length, count = b.done.length;
  const goal = b.target ? "준비 목표　"+shortDate(b.target,false) : "";
  const tracks = b.trackChoice && !c.item ? trackPicker(c,b.plan) : "";
  const plan = {plan:b.plan,docs:b.tasks.map(t=>t.label)};
  return '<section class="prep"><div class="sectiontitle"><h3>준비 체크리스트 <small>'+
    count+' / '+total+'</small></h3><span>'+goal+'</span></div>'+tracks+
    '<div class="progress"><i style="width:'+Math.round(100*count/total)+'%"></i></div>'+
    b.tasks.map((t,i)=>'<label class="todo found-task"><input type="checkbox" data-prep="'+i+'" data-key="'+e(c.key)+'"'+
      (b.done.includes(i)?" checked":"")+(b.ended?" disabled":"")+'><span><small>'+e(t.kind)+'</small>'+planLabel(plan,i,t.label)+'</span></label>').join("")+
    (b.ready && c.feedback!=="hide" ? planButtons({...plan,done:b.done,decision:"RECOMMEND"}) : "")+
    '<p class="prep-note">확인 항목은 직접 점검할 일이에요. 체크해도 자격이나 일정은 바뀌지 않아요.</p></section>';
}
function foundEvidence(c) {
  const b = c.brief;
  const good = c.fields.topics.filter(t=>state.profile.goals.includes(t)).map(t=>topics[t]);
  const row = (label,value,ok,neutral=false) => '<div class="condition">'+ic(neutral?"file-text":ok?"circle-check":"circle-help",16)+
    e(label)+'<b class="'+(neutral?"":ok?"ok":"no")+'">'+e(value)+'</b></div>';
  const category = group({...c.fields,watch:c,discovered:true});
  const scope = b.disclosure==="제한 없음" ? "주최 측이 누구나 참여할 수 있다고 명시했어요." :
    "확인한 공고 본문에 별도 자격 제한이 적혀 있지 않아요.";
  const pending = (c.flags || []).filter(x=>!(b.deadline?.length===16 && x==="접수 마감 시각 미확인") &&
    !(b.disclosure && /^(지원 자격|필수 자격|자격 해석|공식 페이지의 자격)/.test(x)));
  const reason = b.ready ? b.prepReason+" 관심 분야와 맞아요. 아래 준비 과제를 마감 전에 진행하세요."
    : b.conditional ? (b.disclosure ? "관심 분야가 맞아요. "+scope : conditionalReason)
    : b.facts.some(f=>f.status==="불충족") ? "공고에서 요구하는 조건이 내 설정과 맞지 않아요."
    : category==="outside"
    ? "내 관심 분야와 겹치지 않아요. 내 조건 설정에서 분야를 추가할 수 있어요."
    : b.related && !c.inviteOnly && !c.accessNote && category==="check"
    ? "개발 분야를 특정하지 않은 공고예요. 내 조건 설정에서 ‘개발 일반’을 선택하면 추천 대상으로 검토해요."
    : c.fields.topics.includes("other") && category==="check" && !c.inviteOnly && !c.accessNote
    ? (c.official ? "공고에서 구체적인 기술 분야를 찾지 못했어요." : "목록의 제목과 분류만으로는 분야를 알기 어려워요.")
    : c.flags?.length && c.reason===c.flags.join(" · ") && pending.length!==c.flags.length
    ? [b.disclosure ? scope : "", ...pending].filter(Boolean).join(" · ") || "아래 접수 정보와 참가 조건을 확인하세요."
    : c.reason==="필수 자격 추가 확인 필요"
    ? (b.quotes.length ? "원문에 있는 조건 중 내 정보만으로 확인할 수 없는 항목이 있어요." :
       "지원 자격을 확정할 문구가 부족해 추천을 보류했어요. 아래 등록·제출 요건을 먼저 확인하세요.") : c.reason;
  return '<div class="why"><h3>'+ic("sparkles",18)+'판단 근거</h3><p>'+e(reason)+'</p>'+
    '<div class="evidence">'+
    b.facts.map(f=>row(f.label,f.status,["충족","제한 없음"].includes(f.status),f.status==="기재 없음")).join("")+
    b.quotes.map(q=>'<p class="source-quote">'+e(q)+'</p>').join("")+
    row("접수 정보",deadlineSource(b),Boolean(b.deadline && b.source==="원문"),Boolean(b.deadline && b.source.startsWith("목록")))+
    row(good.length?"관심 분야 일치":"관심 분야",good.join(" · ")||(b.related?"개발 일반 연관":c.fields.topics.includes("other")?"분야 확인 후 비교":"겹치는 주제 없음"),good.length)+
    '</div>'+(b.missing?.length ? '<p>내 조건에서 '+e(b.missing.join(" · "))+' 정보를 확인해 주세요.</p>' : "")+
    (b.missing?.length || b.related ?
      btn("profile","내 조건 설정","sliders-horizontal","outline small") : "")+'</div>';
}
function deadlineSource(b) {
  if (!b.deadline || b.source==="항목별 시각 확인") return b.source;
  return b.source+(b.deadline.length===10?" · 시각 미확인":" · 날짜와 시각");
}
function dateRows(a, label, value, controls) {
  const start = a.watch?.waitingForStart && (a.watch.startsAt || a.watch.opens);
  const event = a.scheduleText ?? a.watch?.brief?.scheduleText;
  const period = event?.split(" ~ ").map(s=>'<span>'+e(s)+'</span>').join(" ~ ");
  const heading = (icon, title) => '<span class="date-label">'+ic(icon,17)+e(title)+'</span>';
  return '<div class="dates">'+
    (start?'<div class="date-line">'+heading("calendar-days","접수 시작")+
      '<div class="date-value"><b>'+e(shortDate(start,start.length>10))+'</b></div></div>':"")+
    '<div class="date-line">'+heading("calendar-days",label)+
    '<div class="date-value"><b>'+e(value)+'</b>'+(a.deadline?'<strong>'+e(dd(a))+'</strong>':"")+'</div>'+
    (controls?'<div class="date-actions">'+controls+'</div>':"")+'</div>'+
    (event?'<div class="date-line event-date">'+heading("clock-3","행사 일정")+
      '<div class="date-value"><b>'+period+'</b></div></div>':"")+'</div>';
}
function foundDetail(a) {
  const c = a.watch;
  const b = c.brief;
  const review = c.timeReview && !(b.deadline?.length===16 && b.source==="원문") ? '<p class="source-quote">'+(c.timeReview.quote ?
    'AI가 찾은 접수 근거 · 원문 확인 필요<br>'+e(c.timeReview.quote) : "AI가 접수 마감 근거를 확정하지 못했어요.")+'</p>' : "";
  const action = b.reviewTime && space==="mine" ? btn("watchTime","AI로 마감 근거 찾기","sparkles","soft small",
    'data-key="'+e(c.key)+'" title="접수 문구에서 마감 근거를 찾습니다. AI 모드와 로컬 모델이 필요합니다."') : "";
  const date = a.deadline ? deadlineLabel(a,a.deadline.length>10) +
    (a.deadline.length===10 ? (b.source==="항목별 시각 확인"?" · 항목별 시각 확인":" · 시각 미확인") : "") :
    b.pastEvent ? "행사 종료" : b.source==="행사일만 확인" ? "마감 미확인" : b.source;
  return btn("back","목록으로","arrow-left","back")+
    '<div class="panel">'+hero(a)+'<div class="inside">'+
    dateRows(a,b.source==="서류 제출"?"제출 마감":!a.deadline?"접수":"접수 마감",date,action)+
    ((!a.deadline || b.source==="신청 페이지" || b.source==="항목별 시각 확인") && b.proof?'<p class="source-quote">'+e(b.proof)+'</p>':"")+
    (b.posterHint?'<p class="source-quote">포스터 날짜 후보 · 원본 대조 필요<br>'+
      (b.posterRange?e(b.posterRange)+' (제목 연도 기준)<br>':"")+e(b.posterHint)+'</p>':"")+
    (c.applicationUrl?.startsWith("https://docs.google.com/forms/")?'<p><a target="_blank" rel="noopener noreferrer" href="'+e(c.applicationUrl)+'">신청 페이지 열기 ↗</a></p>':"")+
    review+
    foundEvidence(c)+foundChecklist(c)+watchDetail(c)+
    '</div><div class="bottom">'+star(a)+'<span class="spacer"></span>'+
    (!c.brief.ended ? btn("watchEdit","정보 보완","pencil","outline small",'data-key="'+e(c.key)+'"') : "")+
    '</div></div>';
}
function assessmentDetails(h) {
  const a=h.assessment;
  if (!a) return "";
  const approval=({pending:"승인 대기",approved:"승인",rejected:"거절",none:"제안 없음"})[h.approval];
  const prior=a.previous?.["이전 마감"];
  const result=a.blocked ? "제안 차단" : a.source==="model_draft" ? "초안 채택" : "기존 판단 유지";
  return '<p><b>AI '+e(acts[a.proposed] || a.proposed)+' → 최종 '+e(acts[a.final] || a.final)+'</b> · '+result+'</p>'+
    (prior ? '<p>이전 마감 '+e(prior)+'</p>' : "")+
    '<p>당시 일정 · '+e(approval || h.approval)+'　'+e((a.tasks || []).join(" · "))+'</p>'+
    '<details><summary>'+e(a.steps.map(t=>t.tool).join(" → ") || "도구 기록 없음")+'</summary>'+
    a.steps.map(t=>'<small>'+e(t.tool)+" · "+e(t.id)+'</small><br>').join("")+
    '<small>입력 SHA-256 · '+e(a.context)+'</small></details>';
}
function autoTrace(report) {
  const rows=report.agent.scans.map((s,i)=>{
    const event=report.agent.history.find(h=>h.time===s.at);
    return '<div class="watch-trace"><b>'+["신규 발견","동일 공고 재확인","마감 앞당김"][i]+
      ' · 알림 '+s.alerts+'건</b><p>검토 끔 '+report.control.scans[i].seconds+'초 / 켬 '+s.seconds+'초</p>'+
      (event ? '<p>'+e(event.reason)+'</p>'+assessmentDetails(event) : '<p>새 제안 없이 승인 유지 · 모델 호출 0회</p>')+'</div>';
  });
  return '<div class="notice">E43 · 가상 공고 3건을 자동 탐색한 Qwen3 4B 실측이에요. 저장 기록을 열어도 모델은 실행되지 않아요.</div>'+
    rows.join("")+'<p>이후 심화 수강 이력만 바꾸자 추천을 철회했어요. 두 설정의 최종 판단과 준비물은 같았어요.</p>';
}
function watchHistory() {
  pending = null;
  const cards=state.radar?.cards || {}, history=state.radar?.history || [];
  openDialog("탐색 알림", (unreadCount()?btn("watchRead","모두 읽음","","soft small"):"")+
    (history.map(h=>'<div class="watch-trace"><small>'+e(watchDate(h.time))+" · "+e(acts[h.decision])+'</small><h3>'+
      e(h.title)+'</h3><p>'+e(h.reason)+'</p>'+assessmentDetails(h)+(cards[h.key] && onBoard(cards[h.key])?btn("watchJump","공고 보기","","soft small",'data-key="'+e(h.key)+'"'):"")+
      '</div>').join("") || "받은 알림이 없어요."));
}
function watchOptions() {
  const r = state.radar || {}, demo = space==="demo";
  const sites = r.sites || Object.keys(channels);
  const follow = r.followSchool !== false;
  const campus = r.campusSite;
  const hint = campus ? boardsOf(campus).map(k=>channels[k]).join(", ")+" 게시판 연결" :
    state.profile.school ? "아직 연결되지 않은 학교예요. 아래에서 다른 대학 게시판을 선택할 수 있어요." :
    "내 조건에 소속 대학을 입력하면 지원하는 학교 게시판을 연결해요.";
  const controls = demo ? [["start",r.anchor?"처음부터":"세 공고 탐색"],["repeat","다시 탐색"],["earlier","마감 앞당김"],["lost","자격 상실"],["public","실제 공고 발췌 5건"]]
    .map(([v,label])=>btn("watchDemo",label,"",(!r.anchor && v==="start" || r.step===v)?"primary":"outline",
      'data-step="'+v+'"'+((!r.anchor || r.step==="public") && !["start","public"].includes(v)?" disabled":""))).join("") + btn("watchTrace","Deep Agents 기록","","soft") :
    btn("watchToggle",r.enabled?"자동 탐색 중지":"자동 탐색 켜기","","soft");
  const reports = (r.reports||[]).map(x=>sourceReport(x,r.enabled)).join("");
  const dns = r.reports?.some(x=>x.error==="gaierror" || x.issues?.some(i=>i.kind==="dns"));
  const options = demo ? "" : '<div class="watch-config">'+
    '<div class="watch-line"><label><input type="checkbox" id="followSchool" '+(follow?"checked":"")+'>소속 대학 자동 선택</label>'+
    '<small id="campusHint"></small></div>'+
    '<div class="watch-line">'+Object.entries(channels).map(([v,t])=>'<label><input name="site" type="checkbox" value="'+v+'" '+
      (sites.includes(v)?"checked":"")+'>'+t+'</label>').join("")+
    '<label>반복 <select id="watchInterval">'+[1,3,6,12,24].map(v=>'<option value="'+v+'" '+(v===(r.interval||6)?"selected":"")+'>'+v+'시간마다</option>').join("")+
    '</select></label></div><div class="watch-line"><label>참석 불가일 <input id="watchDays" placeholder="2026-12-21, 2027-01-12" value="'+e((r.busyDays||[]).join(", "))+'"></label>'+
    '<label><input id="watchReview" type="checkbox" '+(r.autoReview?"checked":"")+'>새 추천·변경 중 한 건을 로컬 Qwen3로 추가 검토</label>'+
    '<label><input id="watchTopic" type="checkbox" '+(r.topicReview?"checked":"")+'>분야 미확인 공고를 탐색마다 최대 한 건씩 로컬 Qwen3로 분류</label>'+
    '<label><input id="watchPoster" type="checkbox" '+(r.posterReview?"checked":"")+'>포스터 원본 한 장을 로컬 Qwen3.5 4B로 추가 판독</label>'+
    '<small>탐색 후 백그라운드에서 처리해요. 수 분이 걸릴 수 있어요. 끄면 보조 판독 기록이 지워져요.</small>'+
    btn("watchSettings","설정 저장","","soft small")+'</div><p>행사에 명시된 날짜와 비교해요. 대회 종료일은 참석일로 보지 않아요. 시간대는 직접 확인해 주세요. 프로필은 PC에만 저장해요.</p></div>';
  pending = null;
  openDialog(demo?"탐색 체험":"탐색 설정",'<section class="watch">'+
    (demo ? '<p>가상 공고의 추천과 변경을 확인하세요. 실제 공고 발췌는 접수 마감을 확인하는 별도 예시예요.</p>' :
    '<p>앱 실행 중 선택한 출처를 주기적으로 확인해요. 프로필은 PC에만 저장돼요.</p>')+
    '<div class="watch-line">'+controls+'</div>'+options+
    (r.last?'<p>최근 시도 '+e(watchDate(r.last))+' KST · '+
      (r.failed || ["탐색 실패","DNS 오류"].includes(scanError(r)) ? "이번 조회 실패" : "새 알림 "+r.alerts+"건")+'</p>':"")+
    (dns?'<p>사이트 주소를 찾지 못했어요. 브라우저에서 해당 사이트가 열리는지 확인한 뒤 지금 탐색을 눌러 주세요. 기존 공고는 마지막 조회 기준이에요.</p>':"")+
    (reports?'<div class="watch-line">'+reports+'</div>':"")+
    '<div class="watch-line">'+btn("watchHistory","알림 이력 "+(r.history?.length||0),"history","outline small")+
    btn("profile","내 조건","sliders-horizontal","outline small")+'</div></section>',"",true);
  if (!demo) {
    const update = () => {
      const auto = $("#followSchool").checked;
      $("#campusHint").textContent = auto ? hint : "다른 대학 게시판도 직접 선택할 수 있어요.";
      for (const input of $$('.watch input[name="site"]')) {
        if (!campusSites.includes(input.value)) continue;
        input.disabled = auto;
        input.checked = auto ? boardsOf(campus).includes(input.value) : sites.includes(input.value);
      }
    };
    $("#followSchool").addEventListener("change", update);
    update();
  }
}
async function watchAction(b) {
  const {act,key,value,step} = b.dataset, r=state.radar || {};
  if (act==="watchTrack") {
    if ((r.cards[key].prepTrack||"")===value) return;
    return change("watch_track",{key,track:value,token:r.cards[key].brief.token},"참가 부문에 맞게 준비 목록을 바꿨어요.");
  }
  if (act==="watchOptions") return watchOptions();
  if (act==="watchHistory") return watchHistory();
  if (act==="watchTime") {
    const label = b.innerHTML;
    b.disabled=true; b.textContent="접수 근거 확인 중…";
    try {
      await change("time_review",{key});
      if (space==="mine") focusOpportunity("",key,tab);
    } finally { b.disabled=false; b.innerHTML=label; }
    return;
  }
  if (act==="watchSetTopic") {
    const topic = b.closest("details").querySelector("select").value;
    await change("set_topic",{key,topic});
    if (space==="mine") focusOpportunity("",key,"good");
    return;
  }
  if (act==="watchTopic") {
    const label = b.innerHTML;
    b.disabled=true; b.textContent="분야 검토 중…";
    try {
      await change("topic_review",{key});
      if (space!=="mine") return;
      const review = state.radar.cards[key]?.topicReview;
      if (review) {
        focusOpportunity("",key,"good");
        toast(review.quote ? "원문 근거로 "+topics[review.topic]+" 분야를 적용했어요." : "분야를 확정할 근거가 부족해요.");
      }
    } finally { b.disabled=false; b.innerHTML=label; }
    return;
  }
  if (act==="watchJump") return focusOpportunity("",key);
  if (act==="watchStar") return change("bookmark",{key},r.cards[key].saved?"저장을 취소했어요.":"저장한 기회에 추가했어요.");
  if (act==="watchTrace") {
    const [trace,auto,plan,comparison] = await Promise.all([
      api("trace"),api("auto_trace"),api("plan_trace"),api("plan_comparison")]);
    if (space !== "demo") return;
    pending = "";
    openDialog("Deep Agents 실행 기록",comparePlans(comparison)+planTrace(plan)+autoTrace(auto)+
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
    focusOpportunity("",key,"good");
    toast("저장한 답변으로 다시 판단했어요. " + acts[updated.decision]);
    return;
  }
  if (act==="watchEdit") return editor(r.cards[key].fields);
  if (act==="watchVote") return change("feedback",{key,value},"탐색 선호를 저장했어요. 지원 자격은 그대로예요.");
  if (act==="watchDemo") {
    if (["start","public"].includes(step) && r.anchor && !confirm("이전 자동 탐색 예시와 해당 예시 일정을 초기화할까요?")) return;
    await change("scenario",{step});
    const candidate = Object.values(state.radar.cards).find(c=>["RECOMMEND","RETRACT","UPDATE"].includes(c.decision)) || Object.values(state.radar.cards)[0];
    if (candidate) focusOpportunity("",candidate.key,step==="public"?"all":"good");
    toast("새 알림 "+state.radar.alerts+"건");
    return;
  }
  if (act==="watchScan") {
    const html=b.innerHTML;
    b.disabled=true; b.textContent="공고 확인 중…";
    try { await change("scan");
      if (space!=="mine" || !state.radar) return;
      const r = state.radar;
      const error = scanError(r);
      toast(state.topicError || (error ? error+" · 탐색 설정에서 출처별 상태를 확인하세요." : "탐색 완료 · 새 알림 "+r.alerts+"건"));
    } finally { b.disabled=false; b.innerHTML=html; }
    return;
  }
  const enabled=act==="watchToggle"?!r.enabled:!!r.enabled;
  return change("settings",{enabled,interval:Number($("#watchInterval").value),
    sites:$$('.watch input[name="site"]:checked').map(x=>x.value),followSchool:$("#followSchool").checked,
    autoReview:$("#watchReview").checked,posterReview:$("#watchPoster").checked,topicReview:$("#watchTopic").checked,
    busyDays:$("#watchDays").value.split(/[,\s]+/).filter(Boolean)},
    enabled?"앱이 열려 있는 동안 자동으로 탐색해요.":"탐색 설정을 저장했어요.");
}
