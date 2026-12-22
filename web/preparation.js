"use strict";

// Read dates only, here in the browser. Never send event titles, attendees or the file.
function calendarDays(text, first, limit) {
  const unsupported = () => { throw Error("반복 일정이나 지원하지 않는 날짜 형식이 있어요. 파일을 빼고 불가일을 직접 적어 주세요."); };
  const day = 86400000, days = new Set();
  const iso = n => new Date(n).toISOString().slice(0,10);
  function parse(line) {
    const m = /^(?:DTSTART|DTEND)(;VALUE=DATE|;TZID=Asia\/Seoul)?:(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})(Z)?)?$/i.exec(line);
    if (!m || (m[1] && m[8]) || (m[1] === ";VALUE=DATE" && m[5])) unsupported();
    const date = Date.UTC(+m[2], +m[3]-1, +m[4]);
    if (iso(date) !== m.slice(2,5).join("-") || +m[5]>23 || +m[6]>59 || +m[7]>59) unsupported();
    return date + (m[5] ? ((+m[5]+(m[8]?9:0))*3600 + +m[6]*60 + +m[7])*1000 : 0);
  }
  const lines = text.replace(/\r?\n[ \t]/g,"").split(/\r?\n/);
  let event = null, count = 0;
  for (const line of lines) {
    if (line === "BEGIN:VEVENT") {
      if (event) unsupported();
      event = [];
    } else if (line === "END:VEVENT") {
      if (!event) unsupported();
      const fields = event;
      event = null;
      count++;
      if (fields.some(x => /^(STATUS:CANCELLED|TRANSP:TRANSPARENT)$/i.test(x))) continue;
      if (fields.some(x => /^(RRULE|RDATE|EXDATE|RECURRENCE-ID|DURATION)[:;]/i.test(x))) unsupported();
      const start = fields.filter(x => /^DTSTART[:;]/i.test(x)), end = fields.filter(x => /^DTEND[:;]/i.test(x));
      if (start.length !== 1 || end.length > 1) unsupported();
      const a = parse(start[0]), b = end.length ? parse(end[0]) : a;
      if (b < a || b-a > day*3660) unsupported();
      for (let t = Math.max(Math.floor(a/day)*day, Date.parse(first)); t < Math.max(a+1,b) && iso(t) < limit; t += day) {
        days.add(iso(t));
        if (days.size > 366) unsupported();
      }
    } else if (event) event.push(line);
  }
  if (event || !count) unsupported();
  return [...days].sort();
}

function planLabel(a, i, fallback) {
  const task = a.plan?.find(t => t.doc === a.docs[i]);
  if (!task) return e(fallback);
  return '<b>'+e(task.day ? shortDate(task.day,false) : "시간 부족")+' · '+e(task.doc)+'</b><br>'+e(task.action);
}

// Project the same approved plans and checklist indices as the detail pane.
function preparationRows() {
  const today = nowDay(), rows = [], bookings = new Map();
  for (const a of opportunities()) {
    if (a.applied || a.watch?.feedback==="hide" || group(a)!=="good") continue;
    const brief = a.discovered ? a.watch.brief : null;
    if (brief ? !brief.ready : !a.artifact || a.planStamp!==a.stamp) continue;
    const plan = brief ? brief.plan : a.plan;
    if (!plan?.length) continue;
    const docs = brief ? brief.tasks.map(t=>t.label) : a.docs;
    for (const task of plan) {
      const index = docs.indexOf(task.doc);
      if (index<0 || (a.visibleDocs && !a.visibleDocs.includes(task.doc))) continue;
      const done = brief ? brief.done.includes(index) : a.done.includes(task.doc);
      const group = done ? "done" : !task.day ? "unassigned" : task.day < today ? "late" :
        task.day===today ? "today" : "next";
      if (task.day && !done) bookings.set(task.day,(bookings.get(task.day)||0)+1);
      rows.push({a, task, index, group});
    }
  }
  for (const row of rows) row.overlap = row.group!=="done" && bookings.get(row.task.day)>1;
  return rows.sort((x,y)=>x.task.day.localeCompare(y.task.day) ||
    x.a.deadline.localeCompare(y.a.deadline) || x.a.title.localeCompare(y.a.title,"ko") || x.index-y.index);
}

function planResets() {
  return opportunities().filter(a=>a.planReset && !a.plan && !a.applied && a.artifact &&
    a.watch?.feedback!=="hide" && group(a)==="good");
}
function planResetCards() {
  return planResets().map(a=>'<section class="panel agenda-group plan-reset"><h3>이전 준비 계획을 취소했어요</h3>'+
    '<article class="agenda-entry"><div class="agenda-meta"><button type="button" class="link" data-act="taskOpen" data-id="'+e(a.id)+'">'+
    e(a.title)+ic("arrow-right",14)+'</button><span>마감 '+e(deadlineLabel(a,a.deadline.length>10))+'</span></div>'+
    '<p>공고나 내 조건이 바뀌었어요. 지금 마감에 맞춰 다시 계획해 주세요.</p>'+
    btn("plan","다시 계획하기","calendar-days","soft small",'data-id="'+e(a.id)+'"')+'</article></section>').join("");
}

function preparationPage() {
  const rows = preparationRows(), resets = planResetCards();
  if (!rows.length && resets) return '<div class="agenda">'+resets+'</div>';
  if (!rows.length) return '<section class="panel empty">'+ic("list-checks",34)+
    '<h2>아직 적용한 준비 계획이 없어요</h2><p>추천 공고에서 맞춤 지원 계획을 만들고 준비 목록에 적용해 보세요.</p>'+
    btn("nav","기회 보드로","layout-grid","primary",'data-page="board"')+'</section>';
  const labels = {late:"준비일 지남",today:"오늘 할 일",unassigned:"날짜 미배정",next:"앞으로 할 일",done:"완료"};
  const completed = rows.filter(r=>r.group==="done").length;
  const count = new Set(rows.map(r=>r.a.id)).size;
  const replan = new Set();
  const entry = ({a,task,index,group,overlap}) => {
    const attrs = 'data-id="'+e(a.id)+'"';
    const check = a.discovered ? 'data-prep="'+index+'" data-key="'+e(a.watch.key)+'"' : 'data-task="'+index+'" '+attrs;
    const offer = (overlap || ["late","unassigned"].includes(group)) && !replan.has(a.id);
    if (offer) replan.add(a.id);
    return '<article class="agenda-entry"><div class="agenda-meta"><button type="button" class="link" data-act="taskOpen" '+
      attrs+'>'+e(a.title)+ic("arrow-right",14)+'</button><span>마감 '+e(deadlineLabel(a,a.deadline.length>10))+
      (a.deadline.length===10?' · 시각 미확인':'')+'</span></div>'+
      '<label class="todo"><input type="checkbox" '+check+(group==="done"?" checked":"")+'><span>'+
      (task.day?'<b>'+e(shortDate(task.day,false))+'</b> ':'')+e(task.doc)+'</span></label>'+
      '<p>'+e(task.action)+'</p>'+(overlap?'<p class="overlap">다른 과제와 준비일이 겹쳐요.</p>':'')+
      (offer?btn("plan","다시 계획하기","calendar-days","soft small",attrs):"")+'</article>';
  };
  return '<div class="agenda">'+resets+'<section class="panel agenda-progress"><div class="sectiontitle"><h2>지원 준비 현황</h2>'+
    '<span>공고 '+count+'건 · '+completed+' / '+rows.length+' 완료</span></div>'+
    '<div class="progress"><i style="width:'+Math.round(completed*100/rows.length)+'%"></i></div>'+
    '<p>완료 표시는 공고의 체크리스트와 연동돼요.</p></section>'+
    Object.entries(labels).map(([key,label])=>{
      const items = rows.filter(r=>r.group===key);
      if (!items.length) return "";
      const name = e(label)+' <small>'+items.length+'건</small>';
      const body = items.map(entry).join("");
      return key==="done" ? '<details class="panel agenda-group"><summary>'+name+'</summary>'+body+'</details>' :
        '<section class="panel agenda-group '+key+'"><h3>'+name+'</h3>'+body+'</section>';
    }).join("")+'</div>';
}

function planButtons(a) {
  if (a.applied || !["RECOMMEND","UPDATE"].includes(a.decision)) return "";
  return (a.planReset && !a.plan ? '<p class="plan-note">공고나 내 조건이 바뀌어 이전 준비 계획을 취소했어요.</p>' : "")+
    '<div class="watch-line plan-actions">'+
    (a.done.length < a.docs.length ? btn("plan",a.plan || a.planReset?"다시 계획하기":"맞춤 지원 계획","sparkles","soft small") : "")+
    (a.plan ? btn("clearPlan","기본 목록 복원","","outline small") : "")+'</div>';
}

function comparePlans(comparison) {
  const rows = comparison.revised.rows;
  const first = rows.find(r=>r.id==="P01"), changed = rows.find(r=>r.id==="P07");
  const day = task => e(shortDate(task.day,false));
  const example = (row, title) => {
    const task = row.display[0];
    const input = row.input["경험"].find(v=>v.experience===task.experience);
    return '<article class="plan-card"><b>'+title+' · 경험 '+e(task.experience)+'</b>'+
      '<p>'+e(task.action)+'</p><details class="plan-note"><summary>입력과 도구 호출 보기</summary>'+
      row.input["경험"].map(x=>'<p>'+(x===input?"선택한 경험":"다른 경험")+' · '+e(x.text)+'</p>').join("")+
      row.trace.map(t=>'<p>'+e(t.tool)+' · '+e(t.id)+'</p>').join("")+'</details></article>';
  };
  return '<details class="plan-compare" open><summary>같은 공고, 다른 지원 계획</summary>'+
    '<p>'+e(first.input["공고"])+' · 가상 사례 실측 재생</p>'+
    '<p class="plan-note">기본 목록　'+first.baseline.map(e).join(" · ")+'</p>'+
    '<div class="plan-pair">'+example(first,"지원서 A")+example(changed,"지원서 B")+'</div>'+
    '<p>과거 경험만 바꾸면 지원서에서 강조할 내용도 달라져요.</p>'+
    '<article class="plan-card"><b>준비할 수 있는 날만 바꾸면</b>'+
    '<p>기획서 준비일　'+day(first.display[1])+' → '+day(first.changed_days[1])+'</p>'+
    '<small>'+day(first.changed_days[1])+'을 비우면 기획서를 하루 일찍 준비할 수 있어요. 같은 제안으로 날짜만 다시 계산했어요.</small></article>'+
    '<p class="plan-note">E59·60 · Qwen3가 고른 경험에 서류별 안내를 더했어요. 지금은 모델을 호출하거나 일정을 저장하지 않아요.</p></details>';
}

function planTrace(plan) {
  return '<section class="plan-intro"><b>E47 · 맞춤 지원 계획</b><p>가상 공고의 Qwen3 실측 재생 · '+e(plan.seconds)+'초</p>'+
    '<p>'+e(plan.input["공고"])+'</p><p>기존 목록　'+plan.baseline.map(e).join(" · ")+'</p>'+
    '<details><summary>경험 두 개 중 어떤 것을 골랐나요?</summary>'+
    plan.input["경험"].map(s=>'<p>경험 '+s.experience+' · '+e(s.text)+'</p>').join("")+
    '<p>준비 불가일　'+plan.excluded.map(e).join(" · ")+'</p></details></section>'+
    plan.tasks.map(t=>'<article class="plan-card"><b>'+e(shortDate(t.day,false))+' · '+e(t.doc)+
      ' · 경험 '+e(t.experience)+'</b><p>'+e(t.action)+'</p></article>').join("")+
    '<details class="plan-note"><summary>사용한 도구와 모델 응답</summary>'+
    plan.trace.map(t=>'<p>'+e(t.tool)+' · '+e(t.id)+'</p>').join("")+
    '<pre>'+e(plan.response)+'</pre></details>';
}

function planForm(a) {
  pending = "plan";
  edit = a;
  const sample = "동아리 축제에서 부스 장식을 담당했다.\nPython으로 AI 에이전트의 도구 호출 오류를 분석하고 재시도 로직을 구현했다.";
  openDialog("맞춤 지원 계획",
    '<section class="plan-intro"><b>'+e(a.title)+'</b><p>마감 '+e(deadlineLabel(a,a.deadline.length>10))+
    (a.end.length===10?" · 시각 미확인":"")+'</p></section>'+
    '<label>계획 방식<select id="planMode" name="mode"><option value="ai">AI로 경험 연결</option>'+
    '<option value="dates">준비일만 배정</option></select></label>'+
    '<p class="plan-note" id="planHint" aria-live="polite"></p>'+
    '<div id="planExperience"><label>관련 경험 <small>선택 · 한 줄에 하나씩 최대 6개, 각 180자</small>'+
    '<textarea name="experience" rows="4" autocomplete="off" maxlength="1100" placeholder="이력서에서 담당한 일과 결과만 발췌하세요. 이름·연락처·링크는 빼 주세요.">'+
    (space==="demo"?e(sample):"")+'</textarea></label>'+
    '<p class="plan-note">경험 원문은 별도로 저장하지 않아요. 제안 문장에 경험 내용이 포함될 수 있어요.</p></div>'+
    '<label>추가로 준비할 수 없는 날 <small>선택 · 쉼표로 구분</small>'+
    '<input name="days" placeholder="'+[1,3].map(n=>new Date(Date.parse(nowDay())+n*86400000).toISOString().slice(0,10)).join(", ")+'" autocomplete="off"></label>'+
    '<label>일정 파일 <small>선택 · 반복 일정이 없는 .ics, 최대 1 MB</small>'+
    '<input id="planCalendar" type="file" accept=".ics,text/calendar"></label>'+
    '<p class="plan-note">오늘부터 마감 전날까지 하루 한 건씩 배정해요. 참석 불가일과 다른 공고의 미완료 준비일을 피해요. 파일은 브라우저에서 읽고 날짜만 로컬 앱에 전달해요. 추가 날짜와 파일은 매번 다시 입력해 주세요.</p>',
    "초안 만들기", true);
  const form = $("#form");
  const mode = $("#planMode");
  mode.value = online && !a.plan ? "ai" : "dates";
  function syncMode() {
    const dates = mode.value === "dates";
    $("#planExperience").hidden = dates;
    form.elements.experience.disabled = dates;
    $("#planHint").textContent = dates
      ? "AI 호출 없이 준비일을 잡아요. 기존 계획의 안내 문구는 유지해요."
      : online ? "로컬 Qwen3 4B로 미완료 항목 중 앞 3건까지 경험을 연결하고 모두 날짜를 배정해요."
        : "Qwen3 연결을 확인해 주세요. ‘준비일만 배정’은 연결 없이 가능해요.";
  }
  mode.addEventListener("change",syncMode);
  syncMode();
  modal.addEventListener("close",()=>{
    if (!modal.open && $("#form")===form) modal.replaceChildren();
  },{once:true});
}

async function previewPlan(form, values) {
  const a = edit, file = $("#planCalendar").files[0], target = space, rev = state.rev;
  if (busy) throw Error("진행 중인 분석이 끝나면 다시 시도하세요.");
  if (file?.size > 1000000) throw Error("1 MB 이하의 .ics 파일을 선택해 주세요.");
  const fromFile = file ? calendarDays(await file.text(), nowDay(), a.end.slice(0,10)) : [];
  const typed = [...new Set(values.days.split(/[,\s]+/).filter(Boolean))];
  const days = [...new Set([...typed, ...fromFile])];
  const mode = values.mode, dates = mode==="dates";
  const experience = dates ? "" : (values.experience || "").trim(), lines = experience.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
  if (!modal.open || form!==$("#form")) return;
  $("#formError").textContent = dates ? "준비할 수 있는 날을 찾고 있어요." : "경험을 준비 과제와 연결하고 있어요. 로컬 모델 실행에 시간이 걸릴 수 있어요.";
  let preview;
  busy = a.id;
  try {
    preview = await api("plan_preview",{id:a.id,stamp:a.stamp,days,experience,mode},target,rev);
  } finally {
    busy = "";
  }
  const reject = () => api("plan_resolve",{token:preview.token,approve:false},target,rev).catch(()=>{});
  if (!modal.open || form!==$("#form") || target!==space) return reject();
  pending = "applyPlan";
  const {free,reserved} = preview.capacity;
  const shortage = preview.tasks.filter(t=>!t.day).length;
  const skipped = reserved.slice(0,3).map(d=>e(shortDate(d,false))).join(", ");
  const cards = preview.tasks.map(t =>
    '<article class="plan-card"><b>'+e(t.day ? shortDate(t.day,false) : "배정할 날 부족")+' · '+e(t.doc)+'</b>'+
    '<p>'+e(t.action)+'</p><small>'+(dates ? (t.ai?"기존 AI 안내 유지":"기본 안내") :
      (t.ai?"":"기본 안내 · ")+(t.experience ? "경험 "+t.experience+" · "+e(lines[t.experience-1]) :
      "연결한 경험 없음 · 직접 확인"))+'</small></article>').join("");
  openDialog("준비 계획 검토",
    '<input type="hidden" name="token" value="'+e(preview.token)+'">'+
    '<p class="plan-note">'+e(a.title)+' · '+e(deadlineLabel(a,a.deadline.length>10))+' 마감<br>직접 입력한 불가일 '+typed.length+'일 · 일정 파일 '+fromFile.length+'일 · 한국 시간</p>'+
    '<p class="plan-note"><b>준비 가능 '+free+'일 · 미완료 '+preview.tasks.length+'건</b>'+
    (reserved.length?'<br>다른 공고 준비일 제외 · '+skipped+(reserved.length>3?' 외 '+(reserved.length-3)+'일':''):'')+
    (shortage?'<br><strong>시간이 부족해 '+shortage+'건은 날짜 없이 남겨요.</strong>':'')+'</p>'+
    cards+(dates?'':'<details class="plan-note"><summary>Deep Agents 도구 기록</summary>'+
    preview.trace.map(t=>'<p>'+e(t.tool)+' · '+e(t.id)+'</p>').join("")+'</details>')+
    '<p class="plan-note">'+(dates?'':'실제 경험과 맞는지 확인하세요. ')+'적용하면 날짜와 안내 문장을 이 PC에 저장해요. 일정 등록이나 지원서 제출은 하지 않아요.</p>',
    "준비 목록에 적용",true);
  const previewForm = $("#form");
  modal.addEventListener("close",()=>{
    if (!previewForm.dataset.accepted) reject();
    if (!modal.open && $("#form")===previewForm) modal.replaceChildren();
  },{once:true});
}
