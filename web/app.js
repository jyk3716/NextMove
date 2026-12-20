"use strict";
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const modal = $("#modal"),
  root = $("#root");
const e = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const ic = (name, size = 18) =>
  '<svg class="ic" width="' +
  size +
  '" height="' +
  size +
  '" aria-hidden="true"><use href="/icons.svg#' +
  name +
  '"/></svg>';
const btn = (act, label, icon = "", cl = "", attrs = "") =>
  '<button type="button" class="btn ' +
  cl +
  '" data-act="' +
  act +
  '" ' +
  attrs +
  ">" +
  (icon ? ic(icon) : "") +
  label +
  "</button>";
const ib = (act, label, icon, cl = "", attrs = "") =>
  btn(
    act,
    "",
    icon,
    "icon " + cl,
    'title="' + label + '" aria-label="' + label + '" ' + attrs,
  );
const acts = {
  RECOMMEND: "추천",
  CONDITIONAL: "조건부 추천",
  UPDATE: "변경 안내",
  RETRACT: "추천 철회",
  SILENT: "알림 제외",
  DEFER: "확인 필요",
  APPLIED: "지원 완료",
  CLOSED: "마감",
};
const kinds = {
  non_kdt: "일반 공고",
  advanced_kdt: "KDT 심화",
  regular_kdt: "일반 KDT",
  card_other: "내일배움카드 교육",
};
const topics = {
  ai_agent: "AI 에이전트",
  nlp: "자연어 처리",
  backend: "백엔드",
  web_development: "웹 개발",
  frontend: "프론트엔드",
  game: "게임 개발",
  mobile: "모바일 앱",
  data: "데이터 분석",
  ml: "AI·머신러닝",
  security: "정보보안",
  cloud: "클라우드·DevOps",
  embedded: "임베디드·로봇",
  design: "UI·UX 디자인",
  algorithm: "알고리즘",
  blockchain: "블록체인",
  software: "개발 일반",
  quantum: "양자 컴퓨팅",
  other: "분야 미확인",
};
const rules = {
  undergraduate: "재학생",
  graduated: "기졸업자",
  regular_completed: "일반 KDT 수료",
  regular_unused: "일반 KDT 미수강",
  advanced_unused: "심화 KDT 미수강",
  card_holder: "내일배움카드 보유",
  prior_training_unknown: "기수강자 참여 여부 미확인",
  other_unknown: "추가 자격 확인 필요",
  no_training_restriction: "별도 수강 제한 없음",
};
const studyLabels = {student:"재학생", leave:"휴학생", expected:"졸업예정자", graduate:"기졸업자"};
function allowedStudy(a) {
  if (a?.study_options) return a.study_options.split(",");
  if (a?.rules.includes("undergraduate")) return ["student"];
  if (a?.rules.includes("graduated")) return ["graduate"];
  return [];
}
const personalLabels = {
  adult_only: "성인 요건", citizen_only: "대한민국 국민 요건",
  age_range: "공고의 연령·청년 요건", unpublished: "미출품 요건", attendance: "필수 일정 참여",
};
const fields = {
  advanced_kdt_used: "심화 KDT 수강 이력",
  card_holder: "국민내일배움카드 보유",
};
const nav = {
  board: ["layout-grid", "기회 보드"],
  tasks: ["list-checks", "준비할 일"],
  saved: ["bookmark", "저장한 기회"],
  calendar: ["calendar-days", "내 일정"],
  history: ["history", "활동 기록"],
  reports: ["target", "평가 결과"],
};
const tabs = { good:"추천", check:"확인 필요", outside:"관심 분야 밖",
  excluded:"제외", applied:"지원 완료", all:"전체", hide:"숨김" };
const images = ["orbit", "braces", "blocks", "zap", "database", "network"];
const demoKey = "nextmove-workspace";
let space = localStorage.getItem(demoKey) || "demo",
  page = "board",
  state,
  active = "",
  tab = "good",
  followFirstTab = true,
  query = "",
  order = "basic",
  online = false,
  busy = "",
  mobileDetail = false,
  toastID,
  pending = null,
  edit = null;
const nowDay = () => state.now.slice(0, 10);
const shortDate = (s, time = true) =>
  Number(s.slice(5, 7)) +
  "월 " +
  Number(s.slice(8, 10)) +
  "일" +
  (time ? " " + s.slice(11, 16) : "");
const closingDay = (a) => {
  const brief = a.watch?.brief;
  if (!a.watch?.manual && brief?.deadline === a.deadline && brief?.closingDay) return brief.closingDay;
  return a.deadline.slice(0, 10);
};
const deadlineLabel = (a, time = true) =>
  closingDay(a) !== a.deadline.slice(0, 10)
    ? shortDate(closingDay(a), false) + (time ? " 밤 12시" : "")
    : shortDate(a.deadline, time);
const days = (a) =>
  Math.round(
    (Date.parse(closingDay(a)) - Date.parse(a.watch?.brief?.today || nowDay())) / 86400000,
  );
const dd = (a) =>
  !a.deadline ? (a.watch?.brief?.pastEvent ? "행사 종료" :
    ({"상시 모집":"상시 모집","행사일만 확인":"행사일만 확인","포스터 확인 필요":"포스터 확인","신청 페이지 확인":"신청 페이지 확인"})[a.watch?.brief?.source] || "마감 미확인") : days(a) < 0 || a.reason === "CLOSED"
    ? "마감"
    : days(a)
      ? "D-" + days(a)
      : "D-Day";
const get = (id) => state.items.find((x) => x.id === (id || active));
const status = (a) =>
  a.applied ? "APPLIED" : a.reason === "CLOSED" ? "CLOSED" : a.decision;
const badge = (a) => {
  if (a.watch?.waitingForStart && !a.applied) return '<span class="badge DEFER">접수 예정</span>';
  const category = group(a);
  if (category==="outside" || category==="excluded")
    return '<span class="badge">'+tabs[category]+'</span>';
  if (category==="check" && a.topics.includes("other")) return '<span class="badge DEFER">분야 미확인</span>';
  if (category==="check" && (a.related || (a.discovered && a.watch?.brief?.related))) return '<span class="badge DEFER">관련 개발 기회</span>';
  const key = a.conditional ? "CONDITIONAL" : status(a);
  return '<span class="badge ' + key + '">' + acts[key] + "</span>";
};
const conditionalReason = "관심 분야가 맞고 확인한 조건 중 불충족은 없어요. 지원 전에 미확인 항목을 확인하세요.";
const mark = (a) =>
  '<span class="mark v' + a.art + '">' + ic(images[a.art], 23) + "</span>";
function toast(msg) {
  clearTimeout(toastID);
  $("#toast").textContent = msg;
  $("#toast").classList.add("show");
  toastID = setTimeout(() => $("#toast").classList.remove("show"), 3500);
}
async function api(op, data = {}, target = space, rev = state?.rev) {
  const res = await fetch("/api", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-NextMove": $("meta[name=session]").content,
    },
    body: JSON.stringify({ space: target, op, rev, data }),
  });
  if (!res.ok) {
    let msg = (await res.json()).error;
    if (res.status === 409 && target === space) {
      if (op !== "review") modal.close();
      await load();
    }
    throw Error(msg || "처리할 수 없는 요청이에요.");
  }
  return op === "ics" ? res.blob() : res.json();
}
function fail(err) {
  const msg =
    err instanceof TypeError ? "실행 창과 연결을 확인하세요." : err.message;
  if (modal.open && $("#formError")) {
    $("#formError").textContent = msg;
    $("#formError").scrollIntoView({ block: "nearest" });
  } else toast(msg);
}
async function load() {
  let target = space;
  const s = await api("state");
  if (target !== space || (state?.space === target && state.rev > s.rev))
    return;
  state = s;
  render();
}
async function change(op, data = {}, msg = "") {
  let target = space;
  let s = await api(op, data);
  if (target !== space) return;
  if (state.space !== s.space || s.rev >= state.rev) state = s;
  if (op === "save" || op === "clarify") {
    page = "board";
    followFirstTab = false;
    tab = "all";
    query = "";
    order = "basic";
    mobileDetail = true;
  }
  if (op === "delete" || op === "reset") {
    active = "";
    mobileDetail = false;
  }
  if (s.focus) active = s.focus;
  modal.close();
  render();
  if (msg) toast(msg);
}
async function checkOnline() {
  try {
    online = (await api("status")).online;
  } catch {
    online = false;
  }
  const el = $("#model");
  if (el) el.innerHTML = modelText();
}
const modelText = () =>
  '<i class="dot ' +
  (online ? "on" : "") +
  '"></i>' +
  (online ? "Qwen3 연결됨" : "로컬 정책 모드");
async function review(a, format = "text") {
  if (busy) return toast("진행 중인 검토가 끝나면 다시 시도하세요.");
  busy = a.id;
  let target = space;
  render();
  try {
    let s = await api("review", { id: a.id, stamp: a.stamp, format });
    if (target === space) {
      if (s.rev >= state.rev) state = s;
      toast("Qwen3 검토를 완료했어요.");
    }
  } catch (err) {
    fail(err);
  } finally {
    busy = "";
    render();
    checkOnline();
  }
}
function list() {
  let set = opportunities(page === "board")
    .filter((a) => page !== "saved" || a.saved)
    .filter((a) =>
      [a.title, a.org, ...a.topics.map((t) => topics[t]), kinds[a.kind]]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase().trim()),
    );
  if (order === "date")
    set.sort((a, b) => (a.deadline||"z").localeCompare(b.deadline||"z"));
  if (order === "recent")
    set.sort((a, b) => b.updated.localeCompare(a.updated));
  if (order === "basic") set.sort(compareRows);
  return set;
}
const star = (a) =>
  ib(
    a.discovered ? "watchStar" : "star",
    a.saved ? "저장 취소" : "기회 저장",
    "bookmark",
    a.saved ? "selected" : "",
    a.discovered ? 'data-key="'+e(a.watch.key)+'"' : 'data-id="' + a.id + '"',
  );
function sidebar() {
  let p = state.profile;
  const openTasks = preparationRows().filter(r=>r.group!=="done" && (r.group!=="next" || r.overlap)).length;
  return (
    '<aside><div class="brand"><img src="/logo.svg" alt="">NextMove</div><div class="switch">' +
    ["demo", "mine"]
      .map((k) =>
        btn(
          "space",
          k === "mine" ? "내 공고" : "예시 체험",
          "",
          space === k ? "current" : "",
          'data-space="' + k + '"',
        ),
      )
      .join("") +
    '</div><small class="sec">워크스페이스</small><nav>' +
    Object.entries(nav)
      .map(([k, [icon, label]]) =>
        btn(
          "nav",
          label +
            (k === "board"
              ? '<span class="count">' + opportunities().filter(a=>matchesTab(a,"all")).length + "</span>"
              : k==="tasks" && openTasks ? '<span class="count" title="오늘 · 준비일 지남 · 미배정 · 날짜 겹침">' + openTasks + "</span>" : ""),
          icon,
          page === k ? "current" : "",
          'data-page="' + k + '"',
        ),
      )
      .join("") +
    '</nav><small class="sec">개인화</small><nav>' +
    btn("profile", "내 조건 설정", "sliders-horizontal") +
    btn("help", "사용 가이드", "circle-help") +
    '</nav><div class="spacer"></div><button type="button" class="model" data-act="help"><span id="model">' +
    modelText() +
    "</span>" +
    ic("info", 15) +
    '</button><button type="button" class="account" data-act="profile"><span class="avatar">' +
    e(p.name.slice(0, 1)) +
    "</span><span><b>" +
    e(p.name) +
    "</b><small>" +
    (space === "demo" ? "예시 프로필" : "개인 프로필") +
    "</small></span>" +
    ic("settings", 18) +
    '</button></aside><button class="veil" data-act="menu" aria-label="메뉴 닫기"></button>'
  );
}
function render() {
  const currentScroll = $(".stack")?.scrollTop || 0;
  root.innerHTML =
    sidebar() +
    "<main><header>" +
    ib("menu", "메뉴", "menu", "menu") +
    '<div class="title"><h1>' +
    nav[page][1] +
    "</h1>" + (page==="board" ? watchStatus() : "<p>" +
    (page === "reports"
      ? "공고 평가 · "
      : space === "demo"
        ? "체험용 가상 공고 · "
        : "내 공고 · ") +
    state.now.slice(0, 4) +
    "년 " +
    shortDate(state.now, false) +
    " (" +
    "일월화수목금토"[new Date(nowDay() + "T00:00:00Z").getUTCDay()] +
    ')</p>') + '</div><div class="tools">' +
    (["board", "saved"].includes(page)
      ? '<label class="search">' +
        ic("search", 17) +
        '<input type="search" placeholder="공고명, 기관 검색" aria-label="공고 검색" id="q" value="' +
        e(query) +
        '"><kbd>/</kbd></label>'
      : "") +
    (page === "reports"
      ? btn("reloadReports", "새로고침", "refresh-cw", "outline")
      : (page === "board" ? watchTools() : "") + btn("add", "공고 추가", "plus", "primary")) +
    '</div></header><div id="stage"></div></main>';
  stage();
  if ($(".stack")) $(".stack").scrollTop = currentScroll;
}
function stage() {
  const area = $("#stage");
  if (page === "tasks") {
    area.innerHTML = preparationPage();
    return;
  }
  if (page === "reports") return showReports(area);
  if (page === "calendar" || page === "history") {
    area.innerHTML = other();
    return;
  }
  const all = list();
  const allFirst = page === "board" && !all.some(a => matchesTab(a, "good"));
  if (page === "board" && followFirstTab) tab = allFirst ? "all" : "good";
  const rows = all.filter((a) => matchesTab(a,tab));
  if (tab === "good" && order === "basic")
    rows.sort((a,b) => Number(!!a.conditional) - Number(!!b.conditional));
  if (!rows.some((a) => a.id === active)) active = rows[0]?.id || "";
  const a = rows.find(x=>x.id===active);
  const filters =
    '<div class="filters">' +
    Object.entries(allFirst ? {all: tabs.all, ...tabs} : tabs)
      .filter(([k]) => k!=="hide" || tab==="hide" || all.some(a=>matchesTab(a,k)))
      .map(([k, t]) =>
        btn(
          "tab",
          t + (k === "good" || k===tab ? " <b>" + all.filter(a=>matchesTab(a,k)).length + "</b>" : ""),
          "",
          tab === k ? "current" : "",
          'data-tab="' + k + '"',
        ),
      )
      .join("") +
    '<label class="order" title="정렬">' +
    ic("arrow-up-down", 17) +
    '<select id="sort" aria-label="공고 정렬">' +
    Object.entries({
      basic: "기본순",
      date: "마감 임박순",
      recent: "최근 변경순",
    })
      .map(
        ([k, v]) =>
          '<option value="' +
          k +
          '" ' +
          (order === k ? "selected" : "") +
          ">" +
          v +
          "</option>",
      )
      .join("") +
    "</select></label></div>";
  area.innerHTML =
    '<div class="board ' +
    (mobileDetail && a ? "detailonly" : "") +
    '"><section class="left">' +
    filters +
    '<div class="stack">' +
    (rows
      .map(
        (a) =>
          '<div class="card ' +
          (a.id === active ? "active" : "") +
          '"><button class="open" data-act="open" data-id="' +
          a.id +
          '">' +
          mark(a) +
          '<div class="cardbody"><small>' +
          (a.watch?.unread ? '<span class="new-dot">새 소식</span>' : "")+
          e(a.org || channels[a.watch?.site] || "주최 미확인") +
          "</small><h3>" +
          e(a.title) +
          '</h3><div class="row">' +
          badge(a) +
          '<span class="due ' +
          (days(a) <= 3 && days(a) >= 0 ? "hot" : "") +
          '">' +
          (a.watch?.waitingForStart ? "시작" : !a.deadline && a.watch?.brief?.eventLabel ? "행사일" : dd(a)) +
          '</span><span class="sd">' +
          (a.watch?.waitingForStart ? e(shortDate(a.watch.startsAt || a.watch.opens,!!a.watch.startsAt))
            : a.deadline ? deadlineLabel(a, false) : e(a.watch?.brief?.eventLabel || "")) +
          "</span></div></div></button>" +
          star(a) +
          "</div>",
      )
      .join("") ||
      empty(
        query
          ? "검색 결과가 없어요"
          : page === "saved"
            ? (all.length?"이 필터에 저장한 기회가 없어요":"저장한 기회가 없어요")
            : tab==="good" ? "지금 추천할 기회가 없어요" : "표시할 기회가 없어요",
        query || (all.length && tab !== "all")
          ? btn("clear", "전체 보기", "rotate-ccw")
          : btn("add", "공고 추가", "plus"),
      )) +
    '</div></section><section class="right">' +
    (a
      ? (a.discovered ? foundDetail(a) : detail(a))
      : empty(
          "공고를 선택하면 판단 근거가 표시돼요",
          space === "mine"
            ? btn("profile", "내 조건 확인", "sliders-horizontal")
            : "",
        )) +
    "</section></div>";
}
const empty = (text, button = "") =>
  '<div class="empty">' +
  ic("inbox", 35) +
  "<p>" +
  text +
  "</p>" +
  button +
  "</div>";
function hero(a) {
  return '<div class="hero"><div class="hero-top">' +
    badge(a) +
    "<span>" +
    e(a.org) +
    "</span></div><h2>" +
    e(a.title) +
    "</h2><p>" +
    a.topics.map((t) => "<span># " + topics[t] + "</span>").join("") + '</p></div>';
}
function detail(a) {
  let art = a.artifact,
    tasks = art?.checklist || [],
    pendingAI = busy === a.id;
  const visible = a.visibleDocs || a.docs;
  const completed = a.done.filter(d=>visible.includes(d));
  const total = a.visibleDocs ? visible.length : tasks.length;
  let approval = art
    ? a.approval === "pending"
      ? btn("schedule", "일정 등록", "calendar-plus", "primary")
      : a.approval === "approved"
        ? btn("download", "일정 파일 받기", "download", "primary")
        : btn("reopen", "일정 다시 요청", "", "outline small")
    : "";
  let due = a.reason === "CLOSED" ? "마감됨" : "마감";
  let good = a.topics.filter((t) => state.profile.goals.includes(t));
  const reason = Object.entries(a.checks)
    .map(
      ([k, v]) =>
        '<div class="condition">' +
        ic(
          v === "충족"
            ? "circle-check"
            : v === "미확인"
              ? "circle-help"
              : "circle-minus",
          16,
        ) +
        e(k === "study_options" ? allowedStudy(a).map(x => studyLabels[x]).join(" 또는 ") : ({other_unknown:"추가 지원 조건",prior_training_unknown:"기수강자 재참여"})[k] || rules[k] || personalLabels[k] || {school_only:"소속 대학",graduation_range:"졸업(예정)월",department:"학과·계열 제한",nomination:"학교 추천"}[k] || "과정별 재참여 제한") +
        '<b class="' +
        (v === "충족" ? "ok" : "no") +
        '">' +
        v +
        "</b></div>",
    )
    .join("");
  const guard = a.ai?.guard;
  let statusMsg = "프로필과 공고 조건으로 판단했어요.";
  if (pendingAI) statusMsg = "Qwen3가 공고를 검토하고 있어요…";
  else if (a.ai) {
    const different = a.ai.action !== a.decision;
    const inconsistent = guard?.evidence === "conflict";
    const final = "최종 <b>" + acts[a.decision] + "</b>";
    if (!guard) statusMsg = "이전 AI 검토 기록 · " + final;
    else if (a.ai.format === "structured") {
      const names = {reason_code:"사유", failed_rules:"불충족", unknown_rules:"미확인", matched_topics:"관심 주제"};
      const issues = guard.flags.map(k => names[k] || "근거");
      if (different) issues.unshift("행동");
      if (!guard.checklist_ok) issues.push("준비 목록");
      statusMsg = (guard.blocked ? issues.join("·") + " 불일치로 미반영" : "행동과 구조화 근거 일치") + " · " + final;
    } else if (different || inconsistent) {
      const why = different && inconsistent ? "제안과 설명이" : different ? "제안이" : "설명이";
      statusMsg = "AI " + why + " 확인한 조건과 달라 반영하지 않았어요. · " + final;
    } else if (guard.evidence === "unparsed") {
      statusMsg = "AI 설명을 대조할 수 없어 반영하지 않았어요. · " + final;
    } else statusMsg = "AI 제안과 정책의 행동이 같아요. · " + final;
    if (a.ai.trace?.steps?.length === 2) {
      statusMsg += "<br>공고와 이전 상태 조회 → AI 제안 → 정책 대조";
    }
  }
  return (
    btn("back", "목록으로", "arrow-left", "back") +
    '<div class="panel">' + hero(a) + '<div class="inside">' +
    dateRows(a, due, deadlineLabel(a), ib("edit", "공고 수정", "pencil") + ib("more", "공고 관리", "ellipsis")) +
    '<div class="why"><h3>' +
    ic("sparkles", 18) +
    "판단 근거</h3><p>" +
    e(a.conditional ? conditionalReason : a.watch?.verified && !a.watch.manual && !a.applied ? a.watch.reason : a.message) +
    '</p><div class="evidence">' +
    reason +
    (neededAnswers(a).length ? btn("confirmCommon", "공통 요건 확인", "", "soft small") : "") +
    (profileMissing(a) ? btn("profile","내 조건 확인","","soft small") : "") +
    (canClarify(a) && (!a.watch?.question || a.watch.manual) ? btn("questions", a.answers ? "공고별 답변 수정" : "공고별 조건 확인","","soft small") : "") +
    (Object.keys(a.checks).some(k=>k.endsWith("_missing")) ? btn("edit","수강 제한 확인","","soft small") : "") +
    (good.length
      ? '<div class="condition">' +
        ic("target", 16) +
        '관심 분야 일치<b class="ok">' +
        good.map((t) => topics[t]).join(" · ") +
        "</b></div>"
      : '<div class="condition">' + ic("target", 16) + '관심 분야<b class="no">'+(a.related?"개발 일반 연관":"겹치는 주제 없음")+'</b></div>') +
    "</div></div>" +
    (art
      ? '<section class="prep"><div class="sectiontitle"><h3>준비 체크리스트 <small>' +
        completed.length +
        " / " +
        total +
        "</small></h3><span>준비 목표　" +
        shortDate(art.prepare_by, false) +
        '</span></div>'+(a.visibleDocs && !a.applied ? trackPicker(a.watch,a.plan) : "")+
        '<div class="progress"><i style="width:' +
        Math.round((100 * completed.length) / total) +
        '%"></i></div>' +
        tasks
          .map(
            (t, i) => !visible.includes(a.docs[i]) ? "" :
              '<label class="todo"><input type="checkbox" data-task="' +
              i +
              '" ' +
              (a.done.includes(a.docs[i]) ? "checked" : "") +
              "><span>" +
              planLabel(a, i, t) +
              "</span></label>",
          )
          .join("") +
        planButtons({...a,docs:visible,done:completed}) +
        "</section>"
      : a.watch && !a.watch.manual ? foundChecklist(a.watch) : '<section class="prep"><h3>제출물</h3><p>' +
        a.docs.map(e).join(" · ") +
        "</p></section>") +
    (a.watch ? watchDetail(a.watch) : "") +
    '<div class="modelrow">' +
    ic(pendingAI ? "refresh-cw" : "bot", 18) +
    "<span>" +
    statusMsg +
    "</span>" +
    btn(
      "review",
      pendingAI ? "검토 중" : a.ai ? "다시 검토" : "AI 검토",
      "",
      "small",
      busy || a.reason === "CLOSED" ? "disabled" : "",
    ) +
    btn("structured", "구조화 검토", "", "small",
      busy || a.reason === "CLOSED" ? "disabled" : 'title="실험 기능 · Qwen3 한 번 호출"') +
    "</div><details><summary>" +
    ic("file-text", 17) +
    "공고 원문 및 세부 정보" +
    ic("chevron-down", 15) +
    "</summary><p>" +
    e(kinds[a.kind]) +
    " · " +
    e(a.end) +
    "</p><pre>" +
    e(a.source || "직접 입력한 공고입니다.") +
    "</pre>" +
    (a.url
      ? '<a href="' +
        e(a.url) +
        '" target="_blank" rel="noopener noreferrer">원문 열기 ' +
        ic("external-link", 15) +
        "</a>"
      : "") +
    (a.ai
      ? "<p>검토 모델　Qwen3 4B · Deep Agents<br>준비 목록　" +
        (a.ai.source === "model_draft"
          ? "AI 초안 검증 후 채택"
          : a.ai.source === "retained" ? "기존 목록 유지"
          : a.ai.source
            ? "확인한 제출물 사용"
            : "해당 없음") +
        "</p>"
      : "") +
    '</details></div><div class="bottom">' +
    star(a) +
    btn(
      "apply",
      a.applied ? "지원 완료 취소" : "지원 완료",
      "circle-check",
      "outline",
      a.reason === "CLOSED" ? "disabled" : "",
    ) +
    '<span class="spacer"></span>' +
    approval +
    "</div></div>"
  );
}
function other() {
  let cal = page === "calendar",
    items = state.items
      .filter((x) => x.approval === "approved")
      .sort((a, b) => a.deadline.localeCompare(b.deadline)),
    entries = cal ? items : state.logs;
  return (
    '<div class="panel records"><h2>' +
    (cal ? "승인한 마감 일정" : "최근 활동") +
    " <small>" +
    entries.length +
    "</small></h2>" +
    (entries
      .map((v) =>
        cal
          ? '<div class="record"><div class="datebox">' +
            shortDate(v.deadline, false) +
            "<b>" +
            v.deadline.slice(-5) +
            '</b></div><div class="grow"><small>' +
            e(v.org) +
            '</small><button class="link" data-act="jump" data-id="' +
            v.id +
            '">' +
            e(v.title) +
            "</button></div>" +
            ib(
              "download",
              "일정 파일 받기",
              "download",
              "",
              'data-id="' + v.id + '"',
            ) +
            btn(
              "cancel",
              "일정 취소",
              "",
              "outline small",
              'data-id="' + v.id + '"',
            ) +
            "</div>"
          : '<div class="record"><div class="datebox">' +
            shortDate(v.time, false) +
            "<b>" +
            v.time.slice(11, 16) +
            '</b></div><div class="grow"><b>' +
            e(v.title) +
            "</b><p>" +
            e(v.text) +
            "</p></div>" +
            (v.item && get(v.item)
              ? ib(
                  "jump",
                  "공고 보기",
                  "chevron-right",
                  "",
                  'data-id="' + v.item + '"',
                )
              : "") +
            "</div>",
      )
      .join("") ||
      empty(
        cal
          ? "기회 보드에서 일정을 승인하면 여기에 표시돼요."
          : "아직 활동이 없어요.",
        btn("nav", "기회 보드", "layout-grid", "", 'data-page="board"'),
      )) +
    "</div>"
  );
}
function openDialog(title, content, button = "", wide = false) {
  modal.className = wide ? "wide" : "";
  modal.innerHTML =
    '<form id="form"><div class="dialoghead"><h2>' +
    title +
    "</h2>" +
    ib("close", "닫기", "x") +
    '</div><div class="formbody">' +
    content +
    '<div id="formError" role="alert"></div></div>' +
    (button
      ? '<div class="dialogfoot">' +
        btn("close", "취소", "", "outline") +
        '<button class="btn primary" type="submit">' +
        button +
        "</button></div>"
      : "") +
    "</form>";
  if (!modal.open) modal.showModal();
  modal.querySelector(".formbody").scrollTop = 0;
}
function chips(name, data, values) {
  return (
    '<div class="chips">' +
    Object.entries(data)
      .map(
        ([k, text]) =>
          '<label><input type="checkbox" name="' +
          name +
          '" value="' +
          k +
          '" ' +
          (values.includes(k) ? "checked" : "") +
          "><span>" +
          text +
          "</span></label>",
      )
      .join("") +
    "</div>"
  );
}
function opts(data, val) {
  return Object.entries(data)
    .map(
      ([k, t]) =>
        '<option value="' +
        k +
        '" ' +
        (String(val) === k ? "selected" : "") +
        ">" +
        t +
        "</option>",
    )
    .join("");
}
const commonQuestions = { adult: "성인 여부", citizen: "대한민국 국민 여부" };
function canClarify(a) {
  if (a.applied || a.reason === "CLOSED") return false;
  if (a.answers || ["department","nomination","age_range","unpublished","attendance"].some(k=>a[k])) return true;
  return a.decision === "DEFER" && a.rules.some(k=>["other_unknown","prior_training_unknown"].includes(k));
}
function profileMissing(a) {
  const profileKeys = ["card_holder","regular_completed","regular_unused","advanced_unused",
    "study_options","school_only","graduation_range","undergraduate","graduated"];
  return a.decision === "DEFER" && profileKeys.some(k=>a.checks[k] === "미확인");
}
async function askNotice(a) {
  const target = space, rev = state.rev;
  const {questions} = await api("questions",{id:a.id,stamp:a.stamp});
  if (space !== target || get()?.stamp !== a.stamp || modal.open || state.rev !== rev) return;
  edit = a;
  pending = "clarify";
  const ai = a.decision === "DEFER" && a.rules.some(k=>["other_unknown","prior_training_unknown"].includes(k));
  const canSearch = ai && a.source && [...a.source].length <= 2400;
  const choices = {unknown:"아직 모름", yes:"예, 충족해요", no:"아니요, 필수 조건을 충족하지 못해요"};
  const candidateChoices = {...choices, yes:"충족하거나 필수가 아님을 확인했어요"};
  openDialog("공고별 조건 확인",
    '<p class="note"><b>'+e(a.title)+'</b><br>이 공고에만 답을 저장해요. 미확인 조건이 남으면 계속 보류하고, 필수 요건이 맞지 않으면 추천에서 제외해요.</p>' +
    (a.source ? '<details><summary>등록한 원문 보기</summary><pre>'+e(a.source)+'</pre></details>' :
      '<p class="note">저장된 원문이 없어요. 모집처에서 확인한 내용만 답해 주세요.</p>') +
    (a.url ? '<p><a target="_blank" rel="noopener noreferrer" href="'+e(a.url)+'">모집처 원문 열기 ↗</a></p>' : "") +
    (canSearch ? btn("evidence","AI로 원문 근거 찾기","sparkles","soft small") +
      '<small>공고 원문만 로컬 Qwen3에 한 번 보내요. 답은 직접 선택하세요.</small><div id="sourceHits" role="status"></div>' :
      ai && a.source ? '<small>2,400자가 넘는 원문은 직접 확인해 주세요.</small>' : "") +
    questions.map(q=>'<label class="answerRow">'+e(q.label)+
      (q.quote ? '<small>원문 발췌 · '+e(q.quote)+'</small>' : "") +
      '<select name="'+e(q.key)+'" data-covers="'+e((q.covers || []).join(","))+'">'+opts(q.quote && q.key !== "prior_training_unknown" ? candidateChoices : choices, q.value)+'</select></label>').join("") +
    (a.source?.includes("선착순") ? '<p class="note">선착순 공고예요. 모집처에서 남은 자리를 확인하세요.</p>' : "") +
    (a.approval === "approved" ? '<p class="note">답변이 바뀌면 앱 일정이 취소될 수 있어요.</p>' : ""),
    "저장하고 다시 판단");
}
async function searchEvidence(button) {
  const box = $("#sourceHits");
  if (!box || pending !== "clarify" || button.disabled) return;
  button.disabled = true;
  box.textContent = "원문에서 관련 문장을 찾고 있어요…";
  try {
    const result = await api("evidence",{id:edit.id,stamp:edit.stamp});
    if (!box.isConnected) return;
    box.innerHTML = result.candidates.length ?
      "<b>확인할 원문 후보</b>" + result.candidates.map(c=>"<p>"+e(c.label)+" · "+e(c.quote)+"</p>").join("") +
      "<small>예외나 우대 조건은 문맥을 확인하세요. 목록에 없는 필수 조건은 별도로 확인하세요.</small>" :
      "원문과 대조할 수 있는 후보가 없어요. 직접 확인해 주세요.";
  } catch (err) {
    if (box.isConnected) box.textContent = err.message;
    button.disabled = false;
  }
}
function neededAnswers(a) {
  if (a.decision !== "DEFER" || a.applied || !a.topics.some(t => state.profile.goals.includes(t))) return [];
  const missing = Object.keys(a.checks).filter(k => a.checks[k] === "미확인");
  return missing.filter(k=>["adult_only","citizen_only"].includes(k)).map(k => k.replace("_only", ""));
}
function commonFields(keys) {
  return keys.map(k =>
    '<label>' + commonQuestions[k] + '<select name="' + k + '">' +
    opts({"":"미확인",yes:"예",no:"아니요"},state.profile[k] || "") + '</select></label>'
  ).join("");
}
function confirmCommon(a) {
  pending = "common";
  openDialog("지원 요건 확인",
    '<p class="note">' + e(a.title) + '에 필요한 항목이에요. 이 공간에 답을 저장해 같은 조건에 다시 사용해요. 내 조건 설정에서 변경하거나 지울 수 있어요.</p>' +
    commonFields(neededAnswers(a)), "저장하고 다시 판단");
}
const developmentKeys = ["backend","frontend","web_development","mobile","game","software"];
function goalControls(goals) {
  const development = Object.fromEntries(developmentKeys.map(k => [k,topics[k]]));
  const others = Object.fromEntries(Object.entries(topics).filter(([k])=>
    !developmentKeys.includes(k) && (k!=="other" || goals.includes(k))));
  return '<div class="development-goals"><label><input type="checkbox" id="allDevelopment"> 개발 전체'+
    '<small id="developmentCount" aria-live="polite"></small></label>'+
    chips("goals",development,goals)+'</div>'+chips("goals",others,goals);
}
function connectDevelopment() {
  const all = $("#allDevelopment");
  const fields = $$('.development-goals input[name="goals"]');
  function sync() {
    const count = fields.filter(el=>el.checked).length;
    all.checked = count === fields.length;
    all.indeterminate = count > 0 && !all.checked;
    $("#developmentCount").textContent = count+" / "+fields.length+" 선택";
  }
  all.addEventListener("change",()=>{
    fields.forEach(el=>{ el.checked=all.checked; });
    sync();
  });
  fields.forEach(el=>el.addEventListener("change",sync));
  sync();
}
function conditions() {
  let p = state.profile;
  pending = "profile";
  openDialog(
    "내 조건 설정",
    '<p class="note">' +
      (space === "demo"
        ? "예시 체험용 프로필입니다. 내 공고의 설정은 별도로 저장돼요."
        : "저장한 조건을 바탕으로 지원 가능한 기회를 분류해요.") +
      '</p><label>이름<input required maxlength="24" name="name" value="' +
      e(p.name) +
      '"></label><fieldset><legend>관심 분야</legend>' +
      goalControls(p.goals) +
      '</fieldset><div class="pair"><label>학적<select name="education">' +
      opts(
        {
          student: "재학생",
          leave: "휴학생",
          graduate: "기졸업자",
          other: "기타",
          unknown: "미확인",
        },
        p.education,
      ) +
      '</select></label><label>졸업예정자 해당 여부<select name="expected_graduation">' +
      opts({"":"미확인",yes:"예",no:"아니요"}, p.expected_graduation || "") +
      '</select></label><label>일반 KDT 이력<select name="training">' +
      opts(
        {
          completed: "수료",
          started: "수강했으나 미수료",
          unused: "미수강",
          unknown: "미확인",
        },
        p.training,
      ) +
      "</select></label>" +
      Object.entries(fields)
        .map(
          ([k, t]) =>
            "<label>" +
            t +
            '<select name="' +
            k +
            '">' +
            opts({ true: "예", false: "아니요", null: "미확인" }, p[k]) +
            "</select></label>",
        )
        .join("") +
      '<label>소속 대학 · 선택<input name="school" maxlength="60" list="connectedSchools" placeholder="대학교 정식 명칭" value="' + e(p.school || "") + '">'+
      '<datalist id="connectedSchools">'+Object.values(campusNames).map(n=>'<option value="'+e(n)+'"></option>').join("")+'</datalist>'+
      (space==="mine"?'<small>'+(state.radar?.followSchool===false?"탐색 설정에서 대학을 직접 선택 중이에요.":"목록의 학교를 저장하면 게시판이 연결돼요.")+'</small>':"")+'</label>' +
      '<label>졸업(예정)월 · 선택<input name="graduation_month" type="month" placeholder="YYYY-MM" value="' + e(p.graduation_month || "") + '"></label>' +
      commonFields(Object.keys(commonQuestions).filter(k => p[k] === "yes" || p[k] === "no")) +
      '</div><label>KDT 심화 과정<select name="advanced">' +
      opts(
        { include_if_eligible: "참여 가능하면 추천", exclude: "추천에서 제외" },
        p.preferences.advanced_kdt,
      ) +
      '</select></label><p class="note">판단 조건을 변경하면 관련 미지원 공고를 다시 판정하고 해당 공고의 앱 일정을 취소해요. 외부에 저장한 일정은 직접 수정해야 해요.</p>',
    "설정 저장",
  );
  const f = $("#form").elements;
  connectDevelopment();
  function graduation() {
    f.expected_graduation.disabled = f.education.value === "graduate";
    if (f.expected_graduation.disabled) f.expected_graduation.value = "";
  }
  f.education.addEventListener("change", graduation);
  graduation();
}
function extraConditions(a) {
  const status = {"":"해당 없음", unknown:"확인 필요",yes:"충족",no:"불충족"};
  return '<fieldset><legend>학교·졸업 요건</legend>' +
    '<small>허용 학적을 모두 고르세요. 하나만 맞아도 됩니다. 재학과 졸업예정이 모두 필수라면 추가 자격 확인 필요를 유지하세요.</small>' +
    chips("study_options", studyLabels, allowedStudy(a)) +
    '<small>공고에서 제한한 항목만 입력하세요. 대학명은 프로필과 같은 표기로 입력하세요. 학과·추천은 공고별로 확인한 결과를 선택하세요.</small>' +
    '<label>대상 대학<input name="schools" maxlength="400" placeholder="여러 대학은 쉼표로 구분" value="' + e(a?.schools || "") + '"></label>' +
    '<div class="pair"><label>졸업월 시작<input name="grad_from" type="month" placeholder="YYYY-MM" value="' + e(a?.grad_from || "") + '"></label>' +
    '<label>졸업월 종료<input name="grad_to" type="month" placeholder="YYYY-MM" value="' + e(a?.grad_to || "") + '"></label>' +
    '<label>학과·계열 제한<select name="department">' + opts(status,a?.department || "") + '</select></label>' +
    '<label>학교 추천<select name="nomination">' + opts(status,a?.nomination || "") + '</select></label></div></fieldset>';
}
function personalConditions(a) {
  return '<fieldset><legend>공고별 참여 요건</legend><small>성인·국민 요건은 내 조건과 대조해요. 연령 범위와 작품·일정은 이 공고에서 직접 확인하세요. 다른 조건이 남으면 추가 자격 확인 필요를 유지하세요.</small><div class="pair">' +
    Object.entries(personalLabels).map(([key,label]) => {
      const options = key.endsWith("_only")
        ? {"":"해당 없음",required:"필수 · 내 조건과 대조"}
        : {"":"해당 없음",unknown:"확인 필요",yes:"충족",no:"불충족"};
      return '<label>'+label+'<select name="'+key+'">'+opts(options,a?.[key] || "")+'</select></label>';
    }).join("") + '</div></fieldset>';
}
// Only a complete pasted address, Enter or an explicit click starts a request.
function addOpportunity() {
  pending = "url";
  openDialog("공고 추가",
    '<label>공고 URL<input id="importUrl" name="url" type="url" maxlength="1500" placeholder="https://" required autocomplete="off"></label>'+
    '<p class="url-note" role="status">공개 주소를 붙여 넣으면 자동으로 정보를 가져와요. 로그인 링크나 비공개 주소는 사용하지 마세요.</p>'+
    '<div id="duplicate"></div>'+btn("manual","본문 붙여넣기 또는 직접 입력","pencil","soft small"),"가져오기");
  const input = $("#importUrl");
  input.focus();
  input.addEventListener("input", ev=>{
    $("#duplicate").textContent = "";
    $("#formError").textContent = "";
    if (ev.inputType==="insertFromPaste" && input.value && input.validity.valid) importUrl();
  });
}
let importSerial = 0;
async function importUrl() {
  const form = $("#form"), url = form.elements.url.value.trim();
  const token = ++importSerial, button=form.querySelector('[type="submit"]');
  const current = () => token===importSerial && modal.open && form===$("#form");
  $("#formError").textContent = "";
  $("#duplicate").textContent = "";
  button.disabled=true;
  button.textContent="가져오는 중…";
  try {
    const result = await api("url_preview",{url});
    if (!current() || form.elements.url.value.trim()!==url) return;
    if (result.duplicate) {
      const d = result.duplicate;
      $("#duplicate").innerHTML='<div class="notice"><strong>이미 있는 공고예요.</strong><p>'+e(d.title)+'</p>'+
        btn("existing","기존 공고 보기","arrow-up-down","outline small",'data-id="'+e(d.item)+'" data-key="'+e(d.key)+'"')+'</div>';
      return;
    }
    editor(result.fields);
    const hint = $("#parsed");
    hint.classList.toggle("manual",result.warnings.length>0);
    hint.textContent = ["URL에서 공고 정보를 가져왔어요.",...result.warnings,result.proof].filter(Boolean).join("\n");
  } catch (err) {
    if (current() && form.elements.url.value.trim()===url) fail(err);
  } finally {
    if (current()) {button.disabled=false; button.textContent="가져오기";}
  }
}
function editor(a) {
  edit = a || null;
  pending = "save";
  openDialog(
    a?.id ? "공고 수정" : "공고 추가",
    '<div class="notice">' +
      (space === "demo"
        ? "예시 체험 공간에 저장돼요. 실제 공고는 왼쪽 <b>내 공고</b>에서 추가하세요."
        : a?.source ? "마감과 지원 조건을 원문과 대조하고 누락된 내용을 보완해 주세요." : "공고를 붙여 넣고 자동으로 채운 조건을 원문과 대조해 주세요.") +
      '</div><label>공고 원문 <small>선택</small><textarea name="source" maxlength="20000" rows="3" placeholder="모집 공고 본문을 복사해 붙여 넣으세요.">' +
      e(a?.source) +
      '</textarea></label><div class="formrow">' +
      btn("parse", "키워드로 채우기", "wand-sparkles", "soft small") +
      (online ? btn("selective", "필요할 때만 AI", "bot", "outline small") +
        btn("extract", "Qwen3로 채우기", "", "outline small") : "") +
      '</div><small id="parsed" role="status">' +
      (online ? "AI 초안은 원문 2,400자까지 로컬 Ollama로 보내요. " : "") +
      '자동 추출 후 직접 수정할 수 있어요.</small><label>공고명<input name="title" required maxlength="100" placeholder="예시 · AI 에이전트 해커톤" value="' +
      e(a?.title) +
      '"></label><div class="pair"><label>주최 기관<input name="org" required maxlength="72" value="' +
      e(a?.org) +
      '"></label><label>마감 시각 · 한국 시간<input type="datetime-local" name="deadline" required value="' +
      e(a?.deadline) +
      '"></label></div><label>원문 주소 <small>선택</small><input type="url" name="url" maxlength="1500" placeholder="https://" value="' +
      e(a?.url) +
      '"></label><label>과정 유형<select name="kind">' +
      opts(kinds, a?.kind || "non_kdt") +
      "</select></label><fieldset><legend>활동 분야</legend>" +
      chips("topics", topics, a?.topics || []) +
      "</fieldset><fieldset><legend>공고에 명시된 지원 조건</legend>" +
      chips("rules", Object.fromEntries(Object.entries(rules).filter(([k]) => !["undergraduate","graduated"].includes(k))), a?.rules || ["other_unknown"]) +
      '<small>확실하지 않은 조건은 ‘추가 자격 확인 필요’를 선택하세요. 심화 과정은 일반 수료와 심화 미수강 조건을 각각 확인하세요.</small></fieldset>' +
      extraConditions(a) + personalConditions(a) +
      '<label>제출물·준비할 일 <small>한 줄에 하나씩, 최대 12개</small><textarea name="docs" required rows="2" placeholder="참가 신청서&#10;프로젝트 기획서">' +
      e(a?.docs.join("\n")) +
      '</textarea></label><label class="todo"><input type="checkbox" required>원문과 마감, 지원 조건을 확인했습니다.</label>' +
      (a?.answers ? '<p class="note">공고 내용을 수정하면 추가 자격·재참여 답변을 다시 확인해요.</p>' : "") +
    (a?.approval === "approved"
        ? '<p class="note">공고를 변경하면 승인된 앱 일정을 취소합니다.</p>'
        : "") +
      '<label class="todo"><input type="checkbox" name="auto" ' +
      (online ? "" : "disabled") +
      ">" +
      (online
        ? "저장 후 로컬 Qwen3로 추가 검토"
        : "Qwen3 미연결 · 정책으로 즉시 판정") +
      "</label>",
    a?.id ? "변경 저장" : "등록 및 판정",
    true,
  );
}
async function draftForm(b, ai, selective = false) {
  const form = $("#form"),
    f = form.elements,
    source = f.source.value.trim();
  if (!source) throw Error("공고 원문을 붙여 넣어 주세요.");
  if (ai && source.length > 2400)
    throw Error(
      "AI 초안은 2,400자까지 가능해요. 핵심 부분을 붙여 넣거나 키워드로 채우세요.",
    );
  const before = JSON.stringify([...new FormData(form)]);
  const toggles = [
    ...form.querySelectorAll('[data-act="parse"],[data-act="selective"],[data-act="extract"]'),
  ];
  toggles.forEach((el) => (el.disabled = true));
  const prev = b.innerHTML;
  b.textContent = ai ? "Qwen3 분석 중…" : "마감 확인 중…";
  $("#formError").textContent = "";
  try {
    const result = await api(selective ? "selective" : ai ? "extract" : "deadline", { source });
    if (!modal.open || form !== $("#form")) return;
    if (before !== JSON.stringify([...new FormData(form)]))
      throw Error("입력값이 바뀌어 초안을 적용하지 않았어요.");
    parse(result.deadline_info ? result : null, result.deadline_info || result);
  } finally {
    toggles.forEach((el) => (el.disabled = false));
    b.innerHTML = prev;
  }
}
// A changed source may describe a different schedule, age band or work.
document.addEventListener("input", (event) => {
  if (pending !== "save" || event.target.name !== "source") return;
  const f = event.target.form.elements;
  for (const key of ["age_range", "unpublished", "attendance"]) {
    if (f[key].value) f[key].value = "unknown";
  }
});
function parse(draft, deadline) {
  let f = $("#form").elements,
    s = f.source.value.trim();
  if (!s)
    return ($("#formError").textContent = "공고 원문을 붙여 넣어 주세요.");
  const lines = s
    .split("\n")
    .map((x) => x.trim())
    .filter(Boolean);
  const capture = (rx) => s.match(rx)?.[1]?.trim();
  f.title.value = (
    capture(/(?:공고명|제목)\s*[:：]\s*([^\n]+)/) ||
    lines[0].replace(/^#+\s*/, "")
  ).slice(0, 100);
  f.org.value =
    capture(/(?:주최(?: 기관)?|주관|기관)\s*[:：]\s*([^\n]+)/) || f.org.value;
  f.url.value = f.url.value || capture(/(https?:\/\/[^\s<>]+)/) || "";
  f.deadline.value = deadline.value;
  const detail = [
    deadline.message,
    deadline.warning,
    deadline.quote ? "마감 근거　" + deadline.quote : "",
  ]
    .filter(Boolean)
    .join("\n");
  $("#parsed").classList.toggle(
    "manual",
    !deadline.value || !!deadline.warning,
  );
  const suggested = draft || deadline.fields;
  for (const key of ["kind", "schools", "grad_from", "grad_to", "department", "nomination", ...Object.keys(personalLabels)])
    f[key].value = suggested[key];
  const study = allowedStudy(suggested);
  $$("[name=study_options]").forEach(el => el.checked = study.includes(el.value));
  for (const name of ["topics", "rules"])
    $$("[name=" + name + "]").forEach(
      (el) => (el.checked = suggested[name].includes(el.value)),
    );
  const proposals = (suggested.topic_suggestions || []).map(k => topics[k]).filter(Boolean);
  const warnings = suggested.notices.join(" ") +
    (proposals.length ? " (미선택 · " + proposals.join(", ") + ")" : "");
  if (warnings) $("#parsed").classList.add("manual");
  f.docs.value = (
    capture(/(?:제출물|제출 서류|준비물)\s*[:：]\s*([^\n]+)/) || ""
  )
    .replace(/\.$/, "")
    .split(/,\s*| 및 |와 |과 /)
    .join("\n");
  $("#formError").textContent = "";
  $("#form input[required][type=checkbox]").checked = false;
  if (draft) {
    if (draft.title) f.title.value = draft.title;
    if (draft.org) f.org.value = draft.org;
    if (draft.docs.length) f.docs.value = draft.docs.join("\n");
    $("#parsed").textContent =
      "Qwen3 초안 · 분류와 누락을 확인하세요." +
      warnings +
      "\n" +
      detail +
      "\n자격 근거　" +
      (draft.eligibility_quote || "미확인");
    return;
  }
  $("#parsed").textContent =
    "키워드로 채웠어요. 누락된 조건을 확인하세요.\n" + warnings + detail;
}
function help() {
  pending = null;
  openDialog(
    "사용 가이드",
    '<div class="guide"><h3>1. 내 공고로 전환</h3><p>예시는 가상 자료예요. 내 공고로 옮긴 뒤 내 조건 설정에서 수료 이력과 선호를 확인하세요.</p><h3>2. 공고 추가와 판정</h3><p>공개 URL을 붙여 넣으면 공고 초안을 가져와요. 본문 붙여넣기와 직접 입력도 가능해요. 키워드 또는 Qwen3로 양식을 채우고 원문과 대조하세요. AI 초안은 로컬 Ollama에 원문을 보내요. 개인정보는 지우고 붙여 넣으세요. 내용이 변경되면 연필 아이콘에서 수정하세요. 기회 보드의 탐색 설정에서 출처와 주기를 지정하세요. 보류된 공고에서 공고별 조건 확인을 열면 원문을 보고 답할 수 있어요.</p><h3>3. Qwen3와 정책</h3><p>로컬 정책은 확인된 조건을 대조합니다. AI 검토를 선택하면 PC의 Qwen3가 별도 제안을 하고 정책이 최종 행동을 정해요. 제안이 정책과 다르거나 설명에서 조건 충돌이 감지되면 기존 준비 목록을 유지해요. 설명의 일부 표현만 대조하므로 판단 근거는 확인된 조건으로 표시해요. 구조화 검토는 사유와 불충족·미확인·관심 주제 목록을 각각 확인하는 실험 기능이에요. 두 버튼은 각각 한 번씩 로컬 검토를 요청해요. 외부 API 키가 필요 없어요.</p><p>Ollama에서 <code>ollama pull qwen3:4b</code>를 실행한 뒤 연결을 확인하세요.</p>' +
      btn("connect", "연결 확인", "refresh-cw", "outline") +
      "<h3>4. 일정과 데이터</h3><p>승인하면 앱에 마감 일정을 저장해요. .ics 파일을 외부 캘린더에서 가져올 수 있어요. 외부 일정은 자동 갱신되지 않아요. 기록은 앱 폴더의 data/nextmove.db에 보관돼요.</p>" +
      (space === "demo"
        ? btn("reset", "예시 공간 초기화", "rotate-ccw", "outline")
        : "") +
      "</div>",
  );
}
function confirmOp(op, title, body, cta, a) {
  pending = op;
  edit = a;
  openDialog(title, '<div class="guide"><p>' + body + "</p></div>", cta);
}
function gotoPage(k) {
  page = k;
  followFirstTab = k === "board";
  tab = k==="board" ? "good" : "all";
  query = "";
  mobileDetail = false;
  active = "";
  document.body.classList.remove("menuopen");
  render();
  window.scrollTo(0, 0);
}
async function action(b) {
  let op = b.dataset.act,
    id = b.dataset.id,
    a = get(id);
  if (op.startsWith("watch")) return watchAction(b);
  if (op === "taskOpen") return focusOpportunity(id, null, "good");
  if ((op === "plan" || op === "clearPlan") && !a) {
    const found = opportunities().find(x=>x.id===(id||active));
    if (!found?.watch?.brief?.ready) return toast("현재 공고를 다시 선택하세요.");
    a = {...found, plan:found.watch.brief.plan, stamp:found.watch.brief.token, end:found.deadline};
  }
  if (op === "plan") return planForm(a);
  if (op === "clearPlan") return change("clear_plan", {id:a.id}, "기본 목록을 복원했어요.");
  if (op === "reloadReports") return showReports($("#stage"), true);
  if (op === "menu") {
    document.body.classList.toggle("menuopen");
    return;
  }
  if (op === "close") {
    modal.close();
    return;
  }
  if (op === "nav") return gotoPage(b.dataset.page);
  if (op === "space") {
    const target = b.dataset.space;
    const next = await api("state", {}, target);
    if (modal.open) return;
    space = target;
    state = next;
    localStorage.setItem(demoKey, space);
    gotoPage("board");
    return;
  }
  if (op === "open" || op === "jump") {
    if (op === "jump") {
      followFirstTab = false;
      tab = "all";
      page = "board";
      query = "";
      render();
    }
    active = id;
    mobileDetail = true;
    const pos = $(".stack")?.scrollTop;
    stage();
    if (pos) $(".stack").scrollTop = pos;
    window.scrollTo(0, 0);
    return;
  }
  if (op === "back") {
    mobileDetail = false;
    stage();
    return;
  }
  if (op === "clear") {
    query = "";
    followFirstTab = false;
    tab = "all";
    render();
    return;
  }
  if (op === "tab") {
    followFirstTab = false;
    tab = b.dataset.tab;
    mobileDetail = false;
    stage();
    return;
  }
  document.body.classList.remove("menuopen");
  if (op==="manual") {
    const url = $("#importUrl").value.trim();
    editor(null);
    $("#form").elements.url.value = url;
    return;
  }
  if (op==="existing") {
    const form = $("#form");
    await load();
    if (modal.open && form===$("#form")) focusOpportunity(id,b.dataset.key);
    return;
  }
  if (op === "star")
    return change(
      "star",
      { id: a.id },
      a.saved ? "저장을 취소했어요." : "저장한 기회에 추가했어요.",
    );
  if (op === "questions" && a) return askNotice(a);
  if (op === "evidence") return searchEvidence(b);
  if (op === "profile") return conditions();
  if (op === "confirmCommon" && a && neededAnswers(a).length) return confirmCommon(a);
  if (op==="add") return addOpportunity();
  if (op==="edit") return editor(a);
  if (op === "selective") return draftForm(b, false, true);
  if (op === "parse") return draftForm(b, false);
  if (op === "extract") return draftForm(b, true);
  if (op === "help") return help();
  if (op === "connect") {
    await checkOnline();
    b.textContent = online ? "Qwen3 연결됨" : "연결되지 않음 · 재확인";
    return;
  }
  if (op === "review" || op === "structured") {
    const target = space;
    await checkOnline();
    if (target !== space || !get(a.id) || modal.open) return;
    if (!online) return help();
    return review(a, op === "structured" ? "structured" : "text");
  }
  if (op === "more") {
    pending = null;
    openDialog(
      "공고 관리",
      '<div class="guide"><h3>' +
        e(a.title) +
        '</h3><div class="manage">' +
        btn("edit", "공고 수정", "pencil", "outline") +
        btn("delete", "공고 삭제", "trash-2", "outline danger") +
        "</div></div>",
    );
    return;
  }
  if (op === "delete")
    return confirmOp(
      "delete",
      "공고 삭제",
      e(a.title) +
        " 공고와 준비 목록, 앱 일정을 삭제합니다. 활동 기록은 남습니다.",
      "삭제",
      a,
    );
  if (op === "schedule")
    return confirmOp(
      "approve",
      "일정 등록 승인",
      "<b>" +
        e(a.title) +
        "</b><br>" +
        e(a.end) +
        " · 15분<br><br>승인하면 내 일정에 마감 시간을 저장합니다. 외부 캘린더에는 별도로 파일을 가져와야 해요.<br><br>" +
        btn("reject", "이 제안 거절", "", "outline small"),
      "승인하고 저장",
      a,
    );
  if (op === "reject")
    return change(
      "reject",
      { id: edit.id, stamp: edit.stamp },
      "일정 등록을 거절했어요.",
    );
  if (op === "reopen")
    return confirmOp(
      "reopen",
      "일정 다시 제안",
      "새 승인 요청을 만들어요. 일정은 별도 승인 후 저장됩니다.",
      "다시 요청",
      a,
    );
  if (op === "cancel")
    return confirmOp(
      "cancel",
      "앱 일정 취소",
      e(a.title) +
        " 일정을 앱에서 취소합니다. 외부로 가져간 일정은 직접 삭제하세요.",
      "일정 취소",
      a,
    );
  if (op === "apply")
    return confirmOp(
      "apply",
      a.applied ? "지원 완료 취소" : "지원 완료로 표시",
      a.applied
        ? "지원 이력을 해제하고 조건을 다시 검토합니다."
        : "실제 지원 여부를 기록해요. 앱의 마감 일정과 대기 승인은 취소됩니다.",
      "확인",
      a,
    );
  if (op === "reset")
    return confirmOp(
      "reset",
      "예시 공간 초기화",
      "체험 중 변경한 예시 공고와 기록을 초기화합니다. 내 공고는 유지됩니다.",
      "초기화",
      null,
    );
  if (op === "download") {
    let blob = await api("ics", { id: a.id, stamp: a.stamp }),
      url = URL.createObjectURL(blob),
      l = document.createElement("a");
    l.href = url;
    l.download = "NextMove-" + a.id.slice(0, 6) + ".ics";
    l.click();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  }
}
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-act]");
  if (b) action(b).catch(fail);
});
document.addEventListener("input", (ev) => {
  if (
    modal.open &&
    pending === "save" &&
    ev.target.closest("#form") &&
    !ev.target.matches("input[type=checkbox][required],[name=auto]")
  ) {
    const check = $("#form input[type=checkbox][required]");
    check.checked = false;
    if (ev.target.name === "source")
      $("#parsed").textContent =
        "원문 변경 후 양식을 다시 채우거나 직접 수정하세요.";
  }
  if (ev.target.id === "q") {
    query = ev.target.value;
    mobileDetail = false;
    stage();
  }
});
document.addEventListener("change", (ev) => {
  if (ev.target.name === "topics" && ev.target.checked) {
    for (const option of $$('input[name="topics"]')) {
      if (option !== ev.target && (ev.target.value==="other" || option.value==="other"))
        option.checked = false;
    }
  }
  if (ev.target.id === "sort") {
    order = ev.target.value;
    stage();
  }
  if (ev.target.dataset.prep != null) {
    const {key,prep} = ev.target.dataset;
    ev.target.disabled = true;
    change("watch_check", {key, token:state.radar.cards[key].brief.token, index:Number(prep)})
      .catch(err=>{fail(err); render();});
    return;
  }
  if (ev.target.dataset.task != null) {
    const a = get(ev.target.dataset.id);
    ev.target.disabled = true;
    change("check", { id: a.id, doc: a.docs[+ev.target.dataset.task] }).catch(
      (err) => {
        fail(err);
        render();
      },
    );
  }
});
document.addEventListener("keydown", (ev) => {
  if (
    ev.key === "/" &&
    !modal.open &&
    $("#q") &&
    document.activeElement !== $("#q")
  ) {
    ev.preventDefault();
    $("#q").focus();
  }
  if (ev.key === "Escape") document.body.classList.remove("menuopen");
});
modal.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = new FormData(ev.target),
    v = Object.fromEntries(f),
    submit = ev.submitter;
  if (pending === "url") return importUrl();
  if (submit) submit.disabled = true;
  try {
    if (pending === "plan") return await previewPlan(ev.target, v);
    if (pending === "applyPlan") {
      ev.target.dataset.accepted = "true";
      return await change("plan_resolve", {token:v.token,approve:true}, "맞춤 준비 계획을 적용했어요.");
    }
    if (pending === "save") {
      v.id = edit?.id;
      v.rules = f.getAll("rules");
      v.study_options = f.getAll("study_options").join(",");
      if (["student", "graduate"].includes(v.study_options)) {
        v.rules.push(v.study_options === "student" ? "undergraduate" : "graduated");
        v.study_options = "";
      }
      v.topics = f.getAll("topics");
      v.docs = v.docs
        .split("\n")
        .map((x) => x.trim())
        .filter(Boolean);
      await change("save", v, "공고를 저장했어요.");
      if (v.auto && get() && get().reason !== "CLOSED") review(get());
    } else if (pending === "clarify") {
      // One explicit answer applies to all fields named in the combined question.
      for (const el of ev.target.querySelectorAll("select[data-covers]")) {
        if (el.dataset.covers) for (const key of el.dataset.covers.split(",")) v[key] = el.value;
      }
      await change("clarify", {id:edit.id,stamp:edit.stamp,answers:v}, "공고별 답변을 확인했어요.");
    } else if (pending === "common") {
      await change("profile", {...state.profile, ...v}, "지원 요건을 확인했어요.");
    } else if (pending === "profile") {
      let data = {
        name: v.name,
        training: v.training,
        education: v.education,
        expected_graduation: v.expected_graduation || "",
        school: v.school,
        adult: v.adult ?? state.profile.adult ?? "",
        citizen: v.citizen ?? state.profile.citizen ?? "",
        graduation_month: v.graduation_month,
        goals: f.getAll("goals"),
        preferences: { advanced_kdt: v.advanced },
      };
      Object.keys(fields).forEach((k) => (data[k] = JSON.parse(v[k])));
      await change("profile", data, "조건을 저장했어요.");
    } else if (pending)
      await change(
        pending,
        edit ? { id: edit.id, stamp: edit.stamp } : {},
        pending === "approve" ? "내 일정에 저장했어요." : "처리했어요.",
      );
  } catch (err) {
    fail(err);
  } finally {
    if (submit) submit.disabled = false;
  }
});
load().then(checkOnline).catch(fail);
setInterval(async () => {
  if (modal.open || busy || !state || document.hidden) return;
  try {
    let s = await api("state");
    if (
      s.space === space &&
      (s.rev > state.rev || s.now.slice(0, 10) !== nowDay() ||
       s.items.some(a=>a.deadline > state.now.slice(0,16) && a.deadline <= s.now.slice(0,16)) ||
       Object.values(s.radar?.cards || {}).some(c=>c.brief?.ended !== state.radar?.cards[c.key]?.brief?.ended)) &&
      !modal.open
    ) {
      const before = unreadCount();
      state = s;
      render();
      if (unreadCount() > before) toast("기회 보드에 새 소식이 있어요.");
    }
  } catch {}
}, 30000);
