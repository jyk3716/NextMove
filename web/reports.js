"use strict";
// Local evaluation files only. Opening this page never calls Ollama.
let reportCache = [],
  reportIndex = 0,
  reportSeq = 0;
const reportLabels = (d) =>
  d.experiment === "E26" ? (d.mode === "live" ? "복합 조건 실측 · "+d.model : "복합 조건 검사") :
  d.experiment === "E25" ? "인용 검증 재생" :
  d.experiment === "E22" ? (d.mode === "offline" ? "자격 회귀 검사" : "자격 인용 재생") :
  d.experiment === "E23" ? "모델 실측 · "+d.model :
  d.experiment === "E21" ? (d.mode === "offline" ? "새 공고 자격 검사" : "새 공고 근거 실측") :
  d.experiment === "E20" ? (d.mode === "offline" ? "공고별 질문 검사" : "원문 근거 탐색") :
  d.experiment === "E19" ? (d.mode === "offline" ? "정상 차단 재생" : "구조화 검토 비교") :
  d.experiment === "E17" ? (d.mode === "offline" ? "근거 검사 재생" : "근거 반복 실측") :
  recruitmentRun(d) ? (d.mode === "replay" ? "실제 공고 재생" : "실제 공고 실측") :
  d.mode === "offline_plan"
    ? "입력 점검"
    : d.mode === "fixed_deadline"
      ? d.precision === "seconds"
        ? "초 단위 실험"
        : "분 단위 실험"
      : "서비스 평가";
const countTrue = (obj) =>
  Object.values(obj || {}).filter((x) => x === true).length;
const resultTag = (value, correct) =>
  '<span class="rTag ' +
  (value == null ? "" : correct ? "yes" : "no") +
  '">' +
  e(value ?? "미완료") +
  "</span>";
const metric = (name, value, hint) =>
  '<section class="panel"><small>' +
  e(name) +
  "</small><strong>" +
  e(value) +
  "</strong><small>" +
  e(hint) +
  "</small></section>";
const rTime = (iso) => String(iso).split("+")[0].replace("T", " ");
const reportTitle = (d) =>
  reportLabels(d) +
  "  ·  " +
  (d.started ? rTime(d.started) : "실행 전 미리보기") +
  "  ·  v" +
  d.version;
const rTable = (head, rows) =>
  '<div class="rScroll"><table><thead><tr>' +
  head.map((h) => "<th>" + e(h) + "</th>").join("") +
  "</tr></thead><tbody>" +
  rows
    .map(
      (cells) =>
        "<tr>" +
        cells
          .map((x, i) => '<td data-label="' + e(head[i]) + '">' + x + "</td>")
          .join("") +
        "</tr>",
    )
    .join("") +
  "</tbody></table></div>";

function clockView(d) {
  const plan = d.mode === "offline_plan",
    list = d.conditions,
    rows = d.rows;
  const groups = list.map((c) => ({
    ...c,
    runs: rows
      .filter((r) => r.clock === c.clock && r.title === c.title)
      .sort((a, b) => a.repeat - b.repeat),
  }));
  const full = (g) =>
    g.runs.length === 2 && g.runs.every((x) => x.model_action);
  const stable = (g) =>
    full(g) && g.runs[0].model_action === g.runs[1].model_action;
  const complete = groups.filter(full).length;
  const titles = [...new Set(list.map((x) => x.title))];
  const matched = list.filter((x) => x.policy === x.expected).length;
  let top =
    '<div class="rStats">' +
    metric("고정 공고", titles.length + "건", "두 실험에서 마감 동일") +
    metric(
      "비교 시각",
      new Set(list.map((x) => x.clock)).size + "개",
      "한국 시간 · 모두 마감 전",
    ) +
    metric(
      "정책 일치",
      matched + " / " + list.length,
      "공고와 시각 조합 기준",
    ) +
    (plan
      ? metric("모델 호출", "0회", "입력과 정책만 점검")
      : metric(
          "반복 행동 일치",
          complete ? groups.filter(stable).length + " / " + complete : "—",
          "두 번 모두 응답한 조건 기준",
        )) +
    "</div>";
  if (!plan)
    top +=
      "<p>모델 응답 " +
      rows.filter((x) => x.model_action).length +
      " / " +
      e(d.planned) +
      "건 · 기대 행동 일치 " +
      rows.filter((x) => x.model_action === x.expected).length +
      "건 · 미완료 또는 반복 불일치가 있으면 해당 공고의 시각 간 판정을 보류해요.</p>";
  const blocks = titles
    .map((title) => {
      let gs = groups
        .filter((x) => x.title === title)
        .sort((a, b) => a.clock.localeCompare(b.clock));
      const pair = d.summary?.changed_within_minute?.[title];
      const verdict = plan
        ? "모델 미실행"
        : !gs.every(stable)
          ? "시각 간 판정 보류"
          : new Set(gs.map((g) => g.runs[0].model_action)).size === 1
            ? "모든 시각에서 같은 행동"
            : "시각에 따라 다른 행동 관찰";
      return (
        '<section class="panel rBlock"><div class="rBar"><h2>' +
        e(title) +
        '</h2><span class="rTag">' +
        verdict +
        "</span></div><p>마감 " +
        e(gs[0].deadline) +
        " · 기대 행동 " +
        e(gs[0].expected) +
        (!plan && d.precision === "seconds"
          ? "</p><p>00:04:33 ↔ 00:04:55　<b>" +
            (pair === true
              ? "행동 다름"
              : pair === false
                ? "행동 동일"
                : "판정 보류") +
            "</b>"
          : "") +
        "</p>" +
        rTable(
          plan
            ? ["현재 시각 (KST)", "정책 판단", "시각 제외 입력 해시"]
            : ["현재 시각 (KST)", "정책 판단", "1회차", "2회차", "반복 비교"],
          gs.map((g) => {
            const cells = [
              e(rTime(g.clock)),
              resultTag(g.policy, g.policy === g.expected),
            ];
            if (plan)
              return [
                ...cells,
                "<code>" + e(g.fixed_hash.slice(0, 14)) + "</code>",
              ];
            return [
              ...cells,
              ...[1, 2].map((i) => {
                const r = g.runs.find((x) => x.repeat === i);
                return resultTag(
                  r?.model_action,
                  r?.model_action === g.expected,
                );
              }),
              full(g) ? (stable(g) ? "일치" : "불일치") : "미완료",
            ];
          }),
        ) +
        (plan
          ? ""
          : "<details><summary>회차별 설명과 요청 해시</summary>" +
            gs
              .flatMap((g) =>
                g.runs.map(
                  (r) =>
                    "<p>" +
                    e(rTime(g.clock)) +
                    " · " +
                    e(r.repeat) +
                    "회차 · " +
                    e(r.rationale || r.error) +
                    "</p><small>전체 " +
                    e(r.request_hash?.slice(0, 14)) +
                    " · 시각 제외 " +
                    e(r.request_fixed_hash?.slice(0, 14)) +
                    "</small>",
                ),
              )
              .join("") +
            "</details>") +
        "</section>"
      );
    })
    .join("");
  return (
    top +
    blocks +
    '<section class="panel rBlock"><h2>고정 마감 실험 실행 방법</h2><p>앱 폴더에서 원하는 명령 파일을 연 뒤 이 화면에서 새로고침하세요. 실행 결과는 runs_local에 저장돼요.</p>' +
    "<p><b>scripts/checks/VERIFY_CLOCK.cmd</b>　앱과 같은 분 단위로 세 시각을 두 번씩 비교해요. 최대 12회 호출합니다.</p><p><b>scripts/checks/VERIFY_SECONDS.cmd</b>　00:04:33과 00:04:55를 따로 비교해요. 네 시각을 두 번씩, 최대 16회 호출합니다.</p>" +
    "<p><b>scripts/checks/VERIFY_QWEN.cmd</b>　행동 6건과 원문 1건을 평가해요. 설명은 직접 입력 근거와 대조할 수 있어요.</p></section>"
  );
}

function ratingBlock(d) {
  const rated = d.reviews
    .map((r) => r.fact_rating)
    .filter((x) => ["일치", "불일치"].includes(x));
  return metric(
    "설명 사실 일치",
    rated.length
      ? rated.filter((x) => x === "일치").length + " / " + rated.length
      : "미채점",
    "직접 판정 " + rated.length + "건 · 판단 보류 제외",
  );
}
function serviceView(d) {
  const rows = d.reviews,
    form = d.form || {},
    info = form.draft?.deadline_info;
  const fields = {
    title: "공고명",
    org: "기관",
    deadline: "마감",
    eligibility: "지원 자격",
    docs: "제출물",
    topic: "주제",
  };
  const score = (x) => (x ? countTrue(x) + " / 6" : "—");
  const total = d.summary?.planned ?? 6;
  const modelFields =
    form.model_checks ?? (d.version === "0.4.0" ? form.checks : null);
  return (
    '<div class="rStats">' +
    metric(
      "모델 행동 일치",
      rows.filter((r) => r.model?.action === r.expected).length + " / " + total,
      "모델 응답 " + rows.filter((r) => r.model).length + "건",
    ) +
    metric(
      "정책 행동 일치",
      rows.filter((r) => r.policy === r.expected).length + " / " + total,
      "기대 행동과 대조",
    ) +
    ratingBlock(d) +
    metric(
      "최종 추출 일치",
      score(form.checks),
      "모델 검증 후 " + score(modelFields) + " · 원문 1건",
    ) +
    "</div>" +
    '<section class="panel rBlock"><h2>행동 판단</h2>' +
    rTable(
      ["가상 공고", "기대 행동", "모델 제안", "정책 판단"],
      rows.map((r) => [
        e(r.title),
        e(r.expected),
        resultTag(r.model?.action, r.model?.action === r.expected),
        resultTag(r.policy, r.policy === r.expected),
      ]),
    ) +
    "</section>" +
    '<section class="panel rBlock"><div class="rBar"><h2>설명 사실 검토</h2>' +
    btn("exportFacts", "검토본 저장", "download", "outline small") +
    "</div><p>모델이 쓴 사실을 입력 근거와 대조하세요. 근거가 부족하면 판단 보류를 선택하세요. 검토본을 저장하면 원본과 별도로 내려받을 수 있어요.</p>" +
    rows
      .map(
        (r, i) =>
          '<div class="rFact"><div class="rBar"><b>' +
          e(r.title) +
          '</b><select aria-label="' +
          e(r.title) +
          ' 설명 채점" data-rate="' +
          i +
          '" ' +
          (r.model?.rationale ? "" : "disabled") +
          ">" +
          ["미채점", "일치", "불일치", "판단 보류"]
            .map(
              (v) =>
                "<option " +
                (v === r.fact_rating ? "selected" : "") +
                ">" +
                v +
                "</option>",
            )
            .join("") +
          "</select></div>" +
          "<p>모델 설명　" +
          e(r.model?.rationale || "미완료") +
          '</p><p class="rVerified">정책 근거　' +
          e(r.verified_message ?? r.model?.verified_message ?? r.reason) +
          "</p>" +
          (r.evidence
            ? "<details><summary>판단 시점의 입력 근거</summary><pre>" +
              e(JSON.stringify(r.evidence, null, 2)) +
              "</pre></details>"
            : "<small>이전 버전에는 입력 전체가 저장되지 않았어요.</small>") +
          "</div>",
      )
      .join("") +
    "</section>" +
    '<section class="panel rBlock"><h2>원문 추출</h2>' +
    (form.checks
      ? rTable(
          ["항목", "모델 인용 검증 후", "서비스 최종"],
          Object.entries(fields).map(([key, label]) => [
            label,
            ...[modelFields, form.checks].map((c) =>
              c?.[key] == null
                ? "—"
                : resultTag(c[key] ? "일치" : "불일치", c[key]),
            ),
          ]),
        ) +
        "<p>모델 마감 인용　" +
        e(form.model_raw?.deadline_quote ?? "기록 없음") +
        "</p><p>반영 근거　" +
        e(info?.quote || form.draft?.deadline_quote || "없음") +
        "</p><p>최종 마감　" +
        e(info?.value || "미기록") +
        " · " +
        e(info?.method || "방식 미기록") +
        " · " +
        e(info?.model_status || "상태 미기록") +
        "</p><details><summary>평가 원문</summary><pre>" +
        e(form.source) +
        "</pre></details>"
      : "추출 평가 미완료") +
    "</section>"
  );
}

const recruitmentRun = (d) =>
  (["0.4.4", "0.4.5", "0.4.6"].includes(d.version) && ["replay", "local_qwen"].includes(d.mode)) ||
  (["0.4.5", "0.4.6"].includes(d.version) && d.mode === "selective_qwen");

function timingView(d) {
  const seconds = (ms) => Number.isFinite(ms) && ms >= 0 ? (ms / 1000).toFixed(2) + "초" : "—";
  const stats = d.summary.timing;
  const rows = [];
  for (const [stage, label] of [["extract", "추출"], ["review", "검토"]]) {
    const data = stats[stage];
    if (!data) continue;
    const values = ["stage_ms", "request_ms", "load_ms", "prompt_eval_ms", "eval_ms"].map(k =>
      seconds(data[k]?.mean) + (data[k] && data[k].count !== data.calls ? " (" + Number(data[k].count) + "건)" : ""));
    rows.push([label, Number(data.calls), ...values]);
  }
  return '<section class="panel rBlock"><h2>전체 경과 ' + seconds(d.elapsed_ms) +
    '</h2><p>선택 추출 대상 ' + d.rows.filter(r=>r.route).length + '/20건 · ' +
    (d.mode === "replay" ? "저장된 응답을 처리한 시간입니다. 추론 속도는 실측에서 확인하세요." :
      "호출당 평균입니다. 요청 대기에는 모델 로딩과 생성 시간이 포함됩니다. 미기록은 —로 표시합니다.") +
    '</p>' + (rows.length ? rTable(["단계","호출","단계 전체","요청 대기","로딩","입력 처리","생성"],rows) : "") + '</section>';
}

function regressionView(d) {
  if (d.version !== "0.4.6" || d.mode !== "local_qwen") return "";
  if (d.experiment !== "E16" || d.condition !== "B" || d.order !== "interleaved" ||
      d.num_ctx.extract !== 6144 || d.num_ctx.review !== 6144 ||
      !d.rows.every((r,i) => r.timing.extract.num_ctx === 6144 &&
        (i < 14 ? r.end && r.timing.review.num_ctx === 6144 : !r.end && !r.timing.review)))
    throw Error();
  const { timing, elapsed_ms, changes } = d.summary.vs_e14;
  const seconds = (ms) => Number.isFinite(ms) ? (ms / 1000).toFixed(3) + "초" : "—";
  const row = (label, data) => [label, seconds(data.before), seconds(data.current), seconds(data.delta)];
  const labels = new Map([
    ["deadline","마감"], ["kind","유형"], ["topics","분야"], ["rules","자격"],
    ["hybrid","혼합 정책"], ["hybrid_common","공통 조건 반영"], ["hybrid_confirmed","개별 답변 반영"],
    ["model","독립 제안"],
  ]);
  const value = (v) => typeof v === "boolean" ? (v ? "일치" : "불일치") : e(v || "직접 확인");
  return '<section class="panel rBlock"><h2>v0.4.5 대비 전체 회귀</h2>' +
    '<p>공고별 추출 후 검토 · 문맥 길이 6144 · 음수는 단축된 시간입니다. 각 구간은 서로 겹칩니다.</p>' +
    rTable(["구간","v0.4.5","v0.4.6","차이"], [
      row("전체 경과",elapsed_ms), row("전체 요청",timing.all.request_ms),
      row("첫 요청 제외",timing.without_first.request_ms),
      row("추출 요청",timing.extract.request_ms), row("검토 요청",timing.review.request_ms),
      row("로딩",timing.all.load_ms), row("입력 처리",timing.all.prompt_eval_ms),
      row("생성",timing.all.eval_ms),
    ]) +
    (changes.length ? '<h3>공고별 변화</h3>' +
      rTable(["공고","항목","v0.4.5","v0.4.6","기대값 대조"], changes.map(c => [
        e(c.id), e(labels.get(c.field) || c.field), value(c.before), value(c.current),
        c.is_correct ? "오류 해소" : c.was_correct ? "새 오류" : "오류 지속",
      ])) : "<p>마감과 분류 일치 여부, 혼합 정책과 독립 제안에 변화가 없습니다.</p>") +
    "</section>";
}

function recruitmentView(d) {
  const full = d.mode === "local_qwen", selected = d.mode === "selective_qwen";
  const modern = ["0.4.5", "0.4.6"].includes(d.version);
  if (d.dataset_id !== "recruitment-kr" || d.dataset_version !== "1.0.0" ||
    d.dataset_sha256 !== "3a97374a88bb1199143b82a55184231ea18e206a92d45070de66b328f05b8baa" ||
    d.engine_version !== d.version || !Array.isArray(d.rows) || d.rows.length !== 20 ||
    d.complete !== true || d.calls !== (full ? 34 : selected ? d.rows.filter(r=>r.route).length : 0) ||
    !d.rows.every((r,i) => r.id === "R" + String(i+1).padStart(2,"0") &&
      typeof r.title === "string" && typeof r.date.value === "string"))
    throw Error();
  const known = d.rows.filter(r=>r.end);
  const hits = (rows, test) => rows.filter(test).length;
  if (known.length !== 14 || !known.every(r => ["RECOMMEND","DEFER","SILENT"].includes(r.expected)))
    throw Error();
  const paths = [["keyword","A · 키워드"]];
  if (!selected) paths.push(["hybrid_base","혼합 · 기존 프로필"],["hybrid","B · 혼합"]);
  if (modern) {
    paths.push(["selective","C · 선택 추출"]);
    for (const [key,title] of paths.slice()) {
      if (key === "hybrid_base") continue;
      paths.push([key+"_common",title+" + 공통 조건"],[key+"_confirmed",title+" + 공통 조건·개별 답변"]);
    }
  }
  paths.push(["manual","수동 분류"],["manual_extra","수동 분류 + 학교·졸업 요건"]);
  if (full) paths.push(["model","수동 분류 + 추가 요건 → 모델 제안"]);
  const cell = (r,k) => !r.end ? "—" : resultTag(r[k],r[k] === r.expected);
  const wrong = hits(d.rows,r=>r.date.value && r.date.value !== r.end);
  const main = selected ? "selective" : "hybrid";
  const columns = [[main,selected?"선택 추출":"혼합"]];
  if (modern) columns.push([main+"_confirmed","답변 제공 후"]);
  columns.push(["manual_extra","수동 + 추가"]);
  if (full) columns.push(["model","모델 제안"]);
  return '<div class="rStats">' +
    metric("명확한 마감",hits(known,r=>r.end === r.date.value)+"/14","마감 오입력 " + wrong + "건") +
    metric("불명확한 마감 보류",hits(d.rows,r=>!r.end && !r.date.value)+"/6","신청 시각을 직접 확인") +
    metric(full ? "전체 실측" : selected ? "선택 실측" : "저장 응답 재생", d.calls+"회",
      full ? "추출 20회 · 별도 검토 14회" : selected ? "선별한 공고만 추출" : "신규 모델 호출 없음") +
    '</div>' + regressionView(d) + (modern ? timingView(d) : "") +
    '<section class="panel rBlock"><h2>입력별 행동 비교</h2><p>자동 분류는 기본적으로 소속과 졸업월을 포함합니다. 행동 비교에는 기준 마감과 준비 항목을 제공합니다.' +
    (modern ? " 공통 조건은 성인·국민 여부입니다. 개별 답변은 가상 참여자의 미출품·나이·일정 확인입니다. 자동 판단과 구분해 주세요." : "") + '</p>' +
    rTable(["판단 경로","일치","입력 무효","오추천","추천 누락"], paths.map(([k,title])=>{
      if (!known.every(r=>["RECOMMEND","DEFER","SILENT","RETRACT","UPDATE","INVALID"].includes(r[k]))) throw Error();
      return [title,hits(known,r=>r[k]===r.expected)+"/14",hits(known,r=>r[k]==="INVALID"),
        hits(known,r=>r[k]==="RECOMMEND" && r.expected!=="RECOMMEND"),
        hits(known,r=>r[k]!=="RECOMMEND" && r.expected==="RECOMMEND")];
    })) + '</section><section class="panel rBlock"><h2>공고별 비교</h2>' +
    rTable(["공고","입력 마감","기대",...columns.map(c=>c[1])],
      d.rows.map(r=>[e(r.id+" "+r.title),resultTag(r.date.value.replace("T"," ") || "직접 확인",(r.date.value||null)===r.end),
        e(r.expected || "—"),...columns.map(c=>cell(r,c[0]))])) +
    "</section>";
}

function guardView(d) {
  const live = d.mode === "local_qwen";
  const ids = ["R08", "R09", "R10", "R11", "R12", "R14"];
  if (d.version !== "0.4.7" || d.complete !== true ||
      !["offline","local_qwen"].includes(d.mode) || d.calls !== (live ? 24 : 0) ||
      !Array.isArray(d.rows) || d.rows.length !== d.calls) throw Error();
  const groups = [];
  if (live) {
    d.rows.forEach((r,i) => {
      const label = "ABBA"[Math.floor(i/6)];
      if (r.condition !== label || r.num_ctx !== (label === "A" ? 4096 : 6144) ||
          r.id !== ids[i%6] || r.round !== (i < 12 ? 1 : 2) || r.stage !== "review") throw Error();
    });
    for (const label of ["A","B"]) {
      groups.push([label === "A" ? "A · 4096" : "B · 6144", d.rows.filter(r => r.condition === label)]);
    }
  } else {
    for (const [k,title] of [["E14","v0.4.5"],["E16","v0.4.6"]]) {
      if (!d.replay[k]) continue;
      const rows = d.replay[k].rows;
      if (rows.length !== 14 || !rows.every((r,i)=>r.id === "R" + String(i+1).padStart(2,"0"))) throw Error();
      groups.push([title,rows]);
    }
  }
  const status = new Map([["rule_state","자격 항목"],["ineligible_count","불충족 수"],
    ["unknown_count","미확인 수"],["topic_match","관심 분야"],["topic_count","관심 주제 수"]]);
  const summary = [], details = [];
  for (const [title, rows] of groups) {
    const scores = rows.map(r => r.result);
    const count = fn => scores.filter(fn).length;
    const right = r => r.action === r.expected;
    const evidence = r => r.guard.evidence === "conflict";
    summary.push([title, count(right)+"/"+rows.length, count(r=>!right(r) && r.action==="RECOMMEND"),
      count(evidence), count(r=>right(r) && evidence(r)), count(r=>r.guard.blocked)]);
    for (const row of rows) {
      const r = row.result, g = r.guard;
      const reason = g.evidence === "unparsed" ? "판독 불가" :
        g.flags.length ? g.flags.map(k=>status.get(k) || "기타").join(" · ") : "일부 대조";
      details.push([title + (live ? " · "+row.round+"회차" : ""), e(row.id), e(r.expected),
        resultTag(r.action,right(r)), resultTag(g.policy,g.policy===r.expected),
        e(reason), g.blocked ? "미반영" : "—",
        "<details><summary>근거 보기</summary><p>모델 설명　"+e(r.rationale)+
        "</p><p>확인 근거　"+e(r.verified_message)+"</p></details>"]);
    }
  }
  const heading = live ? "문맥별 독립 검토 · 24회" : "기존 실측 재생 · 신규 호출 0회";
  const note = live ? "같은 공고 6건을 조건별로 두 번씩 검토했어요. 기대 추천은 없어요." :
    "원본이 있는 실행만 표시합니다. 반복 실측 계획은 A → B → B → A 순으로 총 24회예요.";
  if (!groups.length) return '<section class="panel rBlock"><h2>'+heading+'</h2><p>'+note+
    '</p><p>기존 실측 원본을 evaluation/results에 넣고 CHECK_047.cmd를 다시 실행하세요.</p></section>';
  return '<section class="panel rBlock"><h2>'+heading+'</h2><p>'+note+
    '</p>'+rTable(["구분","제안 일치","오추천","설명 충돌","정답 중 설명 충돌","미반영"],summary)+
    '<p>행동과 설명의 충돌은 중복될 수 있어요. 일부 대조는 설명 전체가 맞다는 뜻이 아니에요.</p></section>'+
    '<section class="panel rBlock"><h2>공고별 제안과 확인 근거</h2>'+
    rTable(["구분","공고","기대","모델","정책","설명","검토 결과","대조"],details)+'</section>';
}

function structuredView(d) {
  const live = d.mode === "local_qwen";
  const ordered = (row, i) => row.condition === "ABBA"[i % 4] &&
    row.id === "R" + String(Math.floor(i / 2) + 1).padStart(2, "0") &&
    row.num_ctx === 6144 && row.stage === "review";
  if (d.version !== "0.4.8" || d.complete !== true || d.limit !== 28 ||
      !["local_qwen", "offline"].includes(d.mode) || d.calls !== (live ? 28 : 0) ||
      !Array.isArray(d.schedule) || d.schedule.length !== 28 || !d.schedule.every(ordered) ||
      !Array.isArray(d.rows) || d.rows.length !== d.calls || !d.rows.every(ordered)) throw Error();
  if (!live) {
    const rows = [];
    for (const key of ["E16", "E14"]) {
      const r = d.audit[key];
      if (r) rows.push([key, e(r.blocked_match.length + "/" + r.action_match.length),
        e(r.blocked_clean.length + "/" + r.clean.length), e(r.wrong_pass.length),
        e(r.ambiguous.join(", ") || "없음")]);
    }
    return '<section class="panel rBlock"><h2>정상 차단 재생 · 신규 호출 0회</h2>' +
      (rows.length ? rTable(["원본", "행동 일치 중 차단", "정상 중 차단", "오류 통과", "판정 유보"], rows) :
        "<p>원본 실측 파일이 없어 재생을 생략했어요.</p>") +
      "<p>구조화 실측은 VERIFY_048.cmd에서 진행합니다. 14건을 AB·BA 순으로 번갈아 검토하며 총 28회예요.</p></section>";
  }
  const seconds = ms => Number.isFinite(ms) ? (ms / 1000).toFixed(2) + "초" : "미제공";
  const summary = ["A", "B"].map(arm => {
    const s = d.summary[arm];
    if (s.total !== 14) throw Error();
    return [arm === "A" ? "A · 서술형" : "B · 구조화", e(s.matches + "/14"),
      e(s.false_positive), e(s.missed), e(s.blocked_recommendations.length),
      seconds(s.timing.stage_ms), seconds(s.timing.prompt_eval_ms), seconds(s.timing.eval_ms)];
  });
  const b = d.summary.B;
  const fields = [["reason_code","사유"],["failed_rules","불충족"],["unknown_rules","미확인"],["matched_topics","관심 주제"]];
  const details = [];
  for (let i = 0; i < 28; i += 2) {
    const pair = d.rows.slice(i,i+2);
    const a = pair.find(x=>x.condition === "A").result;
    const r = pair.find(x=>x.condition === "B").result;
    const g = r.guard;
    if (a.expected !== r.expected || typeof a.rationale !== "string" ||
        !["conflict","exact"].includes(g.evidence)) throw Error();
    const show = value => e(Array.isArray(value) ? value.join(", ") || "없음" : value);
    const compare = fields.map(([key,title]) => "<p>" + title + "　" +
      show(r.proposal[key]) + " → " + show(key === "reason_code" ? g.reason : g.facts[key]) + "</p>").join("");
    details.push([e(pair[0].id), e(r.expected), resultTag(a.action,a.action===r.expected),
      resultTag(r.action,r.action===r.expected), resultTag(g.policy,g.policy===r.expected),
      resultTag(g.evidence === "exact" ? "일치" : "충돌",g.evidence === "exact"),
      g.blocked ? "미반영" : "통과",
      "<details><summary>근거 보기</summary><p>A 설명　" + e(a.rationale) +
      "</p><p>B 제출 → 확인한 값</p>" + compare + "<p>준비 목록　" +
      (g.checklist_ok ? "일치" : "불일치") + "</p><p>" + e(r.verified_message) + "</p></details>"]);
  }
  return '<section class="panel rBlock"><h2>독립 검토 14쌍 · 문맥 길이 6144</h2>' +
    rTable(["방식","제안 일치","오추천","추천 누락","추천 대상 중 차단","검토 합계","입력 처리","출력 생성"],summary) +
    "<p>B 근거 전체 일치 " + e(b.evidence_exact) + "/14　" +
    fields.map(([key,title])=> title + " " + e(b.field_matches[key]) + "/14").join(" · ") +
    "</p><p>A는 설명 일부만 대조해요. 두 방식의 근거 점수를 직접 비교할 수 없어요.</p></section>" +
    '<section class="panel rBlock"><h2>공고별 행동과 구조화 근거</h2>' +
    rTable(["공고","기대","A 제안","B 제안","정책","B 근거","B 검토","상세"],details) + "</section>";
}

function evidenceView(d) {
  const live = d.mode === "local_qwen";
  const ids = ["R04", "R05", "R07", "R13", "R14"];
  if (d.version !== "0.4.9" || d.complete !== true || d.limit !== 5 ||
      !["local_qwen","offline"].includes(d.mode) || d.calls !== (live ? 5 : 0) ||
      !Array.isArray(d.rows) || d.rows.length !== 5 || d.summary.target_count !== 8 ||
      d.rows.some((r,i)=>r.id !== ids[i] || !r.rule || (live && !r.model))) throw Error();
  const names = new Map(Object.entries({schedule:"일정", career:"경력", course:"수업 이수",
    experience:"프로젝트 경험", proof:"증빙", school_scope:"학교 범위", residence:"거주지", repeat:"재참여"}));
  const list = keys => keys.map(k=>names.get(k) || "기타").join(" · ") || "없음";
  const score = (label,s)=>[label,e(s.matched)+"/8",e(s.missing),e(s.extra),e(s.exact)+"/5"];
  const summary = [score("규칙",d.summary.rule)];
  if (live) summary.push(score("Qwen3",d.summary.model),score("합집합",d.summary.combined));
  const quote = (hits) => Object.entries(hits).map(([k,v])=>"<p>"+list([k])+" · "+e(v)+"</p>").join("") || "없음";
  const details = d.rows.map(r=>{
    const h = r.hypothetical;
    return [e(r.id),list(d.targets[r.id]),list(Object.keys(r.rule_hits)),
      live ? list(Object.keys(r.model_hits)) : "미실측",
      e([h.unknown.decision,h.no.decision,h.yes.decision].join(" / ")),
      "<details><summary>원문 보기</summary><b>규칙</b>"+quote(r.rule_hits)+
      (live ? "<b>모델</b>"+quote(r.model_hits)+"<p>검사 제외 "+e(r.rejected.length)+"건</p>" : "")+"</details>"];
  });
  const note = live ? "모델로 추가 발견한 기준 항목 "+e(d.summary.new_matches)+"건 · 제외 후보 "+
      e(d.summary.rejected)+"건 · 요청 합계 "+(Number(d.summary.timing.request_ms)/1000).toFixed(2)+"초" :
      "모델 호출 0회 · VERIFY_049.cmd로 공고 5건의 원문 근거를 탐색할 수 있어요.";
  return '<section class="panel rBlock"><h2>보류 공고 5건 · 확인할 조건 찾기</h2><p>'+note+'</p>'+
    rTable(["방식","기준 범주 적중","누락","추가","공고별 집합 일치"],summary)+
    "<p>질문 범주를 채점합니다. 원문에 등장해도 필수 요건인지는 직접 확인해야 해요.</p></section>"+
    '<section class="panel rBlock"><h2>공고별 근거와 가상 답변</h2>'+
    rTable(["공고","기준","규칙","모델","미확인 / 불충족 / 모두 충족","인용"],details)+
    "<p>가상 답변은 정책 분기 검사예요. 실제 자격이나 모델 판단 정확도를 뜻하지 않아요.</p></section>";
}

function holdoutView(d) {
  const live = d.mode === "local_qwen", s = d.summary;
  if (d.version !== "0.5.0" || d.engine_version !== "0.4.9" || d.dataset_version !== "1.1.0" ||
      d.engine_commit !== "800bd54dc5f62161b6b9e9b8e9279f9202546fa4" ||
      d.dataset_sha256 !== "ebe49ab2c9ddbaa2e54e7d4650abe4b2ffba0f42b8f413dca487974cfd3fa24b" ||
      d.engine_lock_sha256 !== "93554e425d7c4cf47dade78bbe62459a693e50b53b621ba15b59e8e565db0f5c" ||
      !["local_qwen","offline"].includes(d.mode) || d.complete !== true ||
      d.limit !== 20 || d.calls !== (live ? 20 : 0) || !Array.isArray(d.rows) ||
      d.rows.length !== 20 || s.cases !== 20 || s.target_count !== 26 ||
      d.rows.some((r,i) => r.id !== "H"+String(i+1).padStart(2,"0") || !r.rule || !r.policy ||
        (live && (!r.combined || !Array.isArray(r.candidates) || !Number.isFinite(r.timing.request_ms))))) throw Error();
  const pct = n => n == null ? "미정" : (n*100).toFixed(1)+"%";
  const sec = n => n == null ? "미측정" : (n/1000).toFixed(3)+"초";
  const score = (label,key) => {
    const m=s[key];
    for (const k of ["matched","missing","extra","exact"]) {
      const sum = d.rows.reduce((n,r)=>n+(k==="exact" ? Number(r[key].exact) : r[key][k].length),0);
      if (sum !== m[k]) throw Error();
    }
    return [label,e(m.exact)+"/20",e(m.matched)+"/26",e(m.missing),e(m.extra),
      pct(m.precision),pct(m.recall),pct(m.f1)];
  };
  const scores=[score("규칙","rule")];
  if (live) scores.push(score("Qwen3 제안","proposed"),score("Qwen3 인용 검사 후","model"),score("규칙과 채택 후보 합집합","combined"));
  const p=s.policy, t=s.timing;
  const head = '<section class="panel rBlock"><h2>새 공고 20건 · 자격 근거 탐색</h2>'+
    '<p>평가 엔진 v0.4.9 · 데이터셋 v1.1.0 · '+
    (live ? "로컬 Qwen3 20회" : "모델 호출 0회")+"</p>"+
    rTable(["방식","집합 일치","범주 적중","누락","추가","정밀도","재현율","F1"],scores)+
    (live ? "<p>규칙에 더해 찾은 기준 범주 "+e(s.new_matches)+"개 · 추가된 불필요한 질문 "+e(s.new_extra)+"개</p>"+
       rTable(["요청 합계","로딩","입력 처리","생성","요청 중앙값","전체 경과"],
         [[t.request_ms,t.load_ms,t.prompt_eval_ms,t.eval_ms,t.median_request_ms,d.elapsed_ms].map(sec)]) :
       "<p>VERIFY_050.cmd 실측을 열면 모델 검사 전후와 규칙에 더해 찾은 조건을 볼 수 있어요.</p>")+
    "<h3>가상 프로필로 본 정책</h3><p>행동 일치 "+e(p.matches)+"/20 · 오추천 "+e(p.false_positive.length)+
    "/16 · 추천 누락 "+e(p.missed.length)+"/4</p><p>마감 전과 관심 일치를 가정한 별도 검사입니다. 근거 후보는 정책에 반영하지 않습니다.</p></section>";
  return head + conditionDetails(d,live);
}

function conditionsView(d) {
  const live = d.experiment === "E23", replay = d.mode === "replay", measured = live || replay;
  if (d.version !== "0.5.1" || d.dataset_version !== "1.1.0" || d.complete !== true ||
      d.dataset_sha256 !== "ebe49ab2c9ddbaa2e54e7d4650abe4b2ffba0f42b8f413dca487974cfd3fa24b" ||
      d.engine_base_sha256 !== "93554e425d7c4cf47dade78bbe62459a693e50b53b621ba15b59e8e565db0f5c" ||
      (live ? d.mode !== "live" : d.experiment !== "E22" || !["offline","replay"].includes(d.mode)) ||
      (replay && (d.model !== "qwen3:4b" || d.reference_sha256 !== "6401f4c2c78709b132be73a2062c7cba686bf5af2db03322e87a768a3f5bf231")) ||
      (measured && (!["qwen3:4b","qwen3.5:4b","qwen3.5:9b"].includes(d.model) || !/^[a-f0-9]{64}$/.test(d.digest))) ||
      d.calls !== (live ? 20 : 0) || d.limit !== d.calls || !Array.isArray(d.rows) || d.rows.length !== 20 ||
      d.rows.some((r,i)=>r.id !== "H"+String(i+1).padStart(2,"0") ||
        (measured && !Array.isArray(r.candidates)) || (live && !Number.isFinite(r.timing.request_ms))) ||
      d.rows.reduce((n,r)=>n+Object.keys(r.anchors).length,0)!==26) throw Error();
  const score = (label,key) => {
    const m = d.summary[key], count = field => d.rows.reduce((n,r)=>
      n+(field==="exact" ? Number(r[key].exact) : r[key][field].length),0);
    const hit=count("matched"), extra=count("extra"), exact=count("exact");
    if (m && (m.matched!==hit || m.extra!==extra || m.exact!==exact)) throw Error();
    if (hit + count("missing") !== 26) throw Error();
    return [label,hit+"/26",26-hit,extra,exact+"/20"];
  };
  const scores = [score("동결 규칙","old_rule"),score("현재 규칙","rule")];
  if (measured) {
    scores.push(score("모델 최초 제안","proposed"));
    if (replay) scores.push(score("기존 인용 검사","old_model"));
    scores.push(score("현재 인용 검사","model"),score("현재 규칙과 채택 후보","combined"));
  }
  const policy = (label,key) => {
    const errors=d.rows.filter(r=>r[key].action!==r.expected);
    const fp=errors.filter(r=>r[key].action==="RECOMMEND");
    if (d.summary[key].correct!==20-errors.length || d.summary[key].false_recommend.length!==fp.length) throw Error();
    return [label,(20-errors.length)+"/20",fp.length,errors.map(r=>e(r.id)).join(", ")||"없음"];
  };
  const time = key => {
    const values=d.rows.map(r=>r.timing[key]).filter(Number.isFinite);
    return values.length===20 ? (values.reduce((a,b)=>a+b,0)/1000).toFixed(3)+"초" : "일부 미측정";
  };
  return '<section class="panel rBlock"><h2>지원 조건 회귀 검사 · 20건</h2><p>'+
    (live ? e(d.model)+" 실측 20회" : replay ? "Qwen3 후보 재생 · 신규 호출 0회" : "규칙만 검사 · 호출 0회")+
    " · 이전에 분석한 표본입니다.</p>"+
    rTable(["방식","범주 적중","누락","추가","집합 일치"],scores)+
    (live ? rTable(["요청 합계","로딩","입력 처리","생성"],[["request_ms","load_ms","prompt_eval_ms","eval_ms"].map(time)]) : "")+
    "<h3>가상 프로필로 본 정책</h3>"+
    rTable(["방식","행동 일치","오추천","불일치 공고"],[policy("동결 분류","old_policy"),policy("현재 분류","policy")])+
    "<p>마감 전과 관심 일치를 가정했습니다. 모델 후보는 정책에 반영하지 않습니다.</p></section>"+
    conditionDetails(d,measured);
}

function generalizationView(d) {
  const live = d.mode === "live", rows = d.rows, s = d.summary;
  const digests = new Map([
    ["qwen3:4b","359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7"],
    ["qwen3.5:4b","d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04"]
  ]);
  if (d.experiment !== "E26" || d.version !== "0.5.3" || d.engine_version !== "0.5.2" ||
      d.engine_sha256 !== "f4964101019024d9cc0fa3b28600f2f991328cef8eb7112d4307f53ea70e2298" ||
      d.engine_commit !== "f949481191d42d80cda95f42b6d25f1308c468b2" ||
      d.dataset_version !== "1.2.0" || d.dataset_sha256 !== "11e59af4149f780ba3901a033cd39faa90853e75e83f056b453704dcd3a30d5b" ||
      d.requests_sha256 !== "11ed73a7c942aa829de2ce7f4ac1ec3bba1b8433f24187e8e88a0e8fc4edd6a5" ||
      d.complete !== true || d.calls !== (live ? 20 : 0) || d.limit !== d.calls ||
      (live ? !digests.has(d.model) || digests.get(d.model) !== d.digest :
        d.mode !== "offline" || d.model !== null || d.digest !== null) ||
      rows.length !== 20 || rows.some((r,i)=>r.id !== "C"+String(i+1).padStart(2,"0") ||
        !r.source.includes(r.qualifier) || (live && (!Array.isArray(r.candidates) || !r.timing))) ||
      s.targets !== 27 || rows.reduce((n,r)=>n+Object.keys(r.anchors).length,0)!==27) throw Error();
  const count = fn => rows.reduce((n,r)=>n+fn(r),0);
  const score = (label,k) => {
    const x=s[k];
    for (const m of ["matched","missing","extra"]) {
      if (count(r=>r[k][m].length)!==x[m]) throw Error();
    }
    if (x.matched+x.missing!==27 || x.exact!==count(r=>Number(r[k].exact))) throw Error();
    let coverage = "—";
    if (k==="rule" || k==="model") {
      const spans=rows.flatMap(r=>r[k].matched.map(topic=>({
        anchor:r[k+"_hits"][topic].includes(r.anchors[topic]),
        qualifier:r[k+"_hits"][topic].includes(r.qualifier)
      })));
      if (x.anchor!==spans.filter(v=>v.anchor).length ||
          x.both!==spans.filter(v=>v.anchor && v.qualifier).length) throw Error();
      coverage=x.anchor+" / "+x.both;
    }
    return [label,x.matched+"/27",x.missing,x.extra,x.exact+"/20",coverage];
  };
  const scores=[score("규칙","rule")];
  let more="";
  if (live) {
    scores.push(score("모델 제안","proposed"),score("인용 채택","model"),score("규칙과 채택의 합집합","combined"));
    for (const k of ["new_matches","new_extra","lost"]) {
      if (s[k]!==count(r=>r[k].length)) throw Error();
    }
    const timing=[["요청 대기","request_ms"],["로딩","load_ms"],["입력 처리","prompt_eval_ms"],
      ["생성","eval_ms"],["인용 검사와 채점","verify_ms"]].map(([label,key])=>{
        const values=rows.map(r=>r.timing[key]).filter(Number.isFinite).sort((a,b)=>a-b);
        if (!values.length) return [label,"0/20","미측정","미측정"];
        const total=values.reduce((a,b)=>a+b,0), mid=values.length/2;
        const med=(values[Math.floor(mid)]+values[Math.ceil(mid)-1])/2;
        return [label,values.length+"/20",(total/1000).toFixed(3)+"초",med.toFixed(2)+"ms"];
      });
    more="<h3>규칙에 더한 결과</h3><p>추가 적중 "+s.new_matches+"개 · 추가 오탐 "+s.new_extra+
      "개 · 제안 후 미채택 정답 범주 "+s.lost+"개</p>"+rTable(["단계","측정","합계","중앙값"],timing);
  }
  const wrong=rows.filter(r=>r.policy.action!==r.expected);
  const fp=wrong.filter(r=>r.policy.action==="RECOMMEND").map(r=>r.id);
  if (s.policy.correct!==20-wrong.length || fp.join()!==s.policy.false_recommend.join()) throw Error();
  return '<section class="panel rBlock"><h2>복합 자격과 예외 조건 검사</h2><p>엔진 v0.5.2 · 데이터셋 v1.2.0 · '+
    (live ? e(d.model)+" 실측 20회" : "규칙만 검사 · 모델 호출 0회")+"</p>"+
    rTable(["방식","적중","누락","오탐","집합 일치","기준 구절 / 한정 구절도 포함"],scores)+
    "<p>마지막 열은 적중한 범주의 같은 인용에서 구절을 찾은 횟수입니다. 대안이나 예외를 올바르게 해석했는지는 원문과 함께 확인하세요.</p>"+
    more+"<h3>가상 재학생 정책</h3><p>일치 "+s.policy.correct+"/20 · 오추천 "+e(fp.join(", ")||"없음")+
    " · 모델 후보는 정책에 반영하지 않습니다.</p></section>"+conditionDetails(d,live);
}

function conditionDetails(d,live) {
  const names = new Map(Object.entries({schedule:"일정", career:"경력·취업", course:"수업 이수",
    experience:"기술 경험", proof:"증빙", school_scope:"소속 학교", residence:"거주지", repeat:"재참여"}));
  const reasons = new Map(Object.entries({accepted:"채택",optional:"우대 조건",ambiguous:"문맥 불명확",not_in_source:"원문 불일치",
    unrelated:"관련 표현 미탐지",duplicate:"같은 범주 중복",invalid:"형식 오류"}));
  const title = k => names.get(k) || e(k || "미분류");
  const list = keys => keys.map(title).join(" · ") || "없음";
  const sec = n => n == null ? "미측정" : (n/1000).toFixed(3)+"초";
  const quotes = obj => Object.entries(obj).map(([k,q])=>"<p>"+title(k)+" · "+e(q)+"</p>").join("") || "<p>없음</p>";
  const labels = new Map(Object.entries({study_options:"학적",school_only:"소속 대학",
    adult_only:"성인 요건",citizen_only:"국민 요건",age_range:"연령 범위",other_unknown:"추가 자격",
    undergraduate:"재학생",no_training_restriction:"수강 제한 없음",attendance:"참석 일정"}));
  const rows=d.rows.map(r=>{
    const checks=Object.entries(r.policy.checks).map(([k,v])=>e(labels.get(k)||k)+" · "+e(v)).join("<br>");
    const model=live ? "<b>모델 후보와 검사 결과</b>"+
      (r.candidates.map((a,i)=>"<p>"+title(a.topic)+" · "+
        (r.old_verdicts ? (reasons.get(r.old_verdicts[i])||"미분류")+" → " : "")+(reasons.get(a.status)||"미분류")+" · "+e(a.quote)+(a.span && a.span!==a.quote ? " → "+e(a.span) : "")+"</p>").join("")||"<p>후보 없음</p>")+
      (r.timing ? "<p>요청 대기 "+sec(r.timing.request_ms)+"</p>" : "") : "";
    const details="<details><summary>"+e(r.title)+"</summary><p>"+e(r.site)+"</p><p>"+
      e(r.source).replaceAll("\n","<br>")+"</p><b>기준 구절</b>"+quotes(r.anchors)+"<p>"+e(r.note || "")+
      (d.experiment==="E26" ? "</p><p>"+e(r.logic)+" · 한정 구절 ‘"+e(r.qualifier)+"’"+
        (live ? "</p><b>모델 채택 원문</b>"+quotes(r.model_hits)+"<p>제안 후 미채택 정답 범주 · "+list(r.lost) : "") : "")+
      "</p><b>규칙 발췌</b>"+quotes(r.rule_hits)+model+"<b>정책 대조</b>"+
      "<p>"+checks+"</p></details>";
    const judged=live ? r.combined : r.rule;
    return [e(r.id),details,list(Object.keys(r.anchors)),list(Object.keys(r.rule_hits)),
      live ? list(Object.keys(r.model_hits)) : "미실측",list(judged.missing),list(judged.extra),
      resultTag(r.policy.action,r.policy.action===r.expected)+" / "+e(r.expected)];
  });
  const basis=live ? "합집합" : "규칙";
  return '<section class="panel rBlock holdout"><h2>공고별 확인 조건</h2><p>제목을 선택하면 발췌 원문과 판단 근거를 볼 수 있어요.</p>'+
    rTable(["공고","원문과 근거","기준","규칙","모델 채택",basis+" 누락",basis+" 추가","정책 / 기대"],rows)+"</section>";
}

function citationView(d) {
  if (d.version !== "0.5.2" || d.experiment !== "E25" || d.mode !== "replay" ||
      d.calls !== 0 || d.limit !== 0 || d.complete !== true || d.dataset_version !== "1.1.0" ||
      d.dataset_sha256 !== "ebe49ab2c9ddbaa2e54e7d4650abe4b2ffba0f42b8f413dca487974cfd3fa24b" ||
      !Array.isArray(d.runs) || d.runs.length !== 2) throw Error();
  const models = ["qwen3:4b","qwen3.5:4b"];
  const names = new Map(Object.entries({schedule:"일정", career:"경력·취업", course:"수업 이수",
    experience:"기술 경험", proof:"증빙", school_scope:"소속 학교", residence:"거주지", repeat:"재참여"}));
  const reasons = new Map(Object.entries({accepted:"채택",optional:"우대 조건",ambiguous:"문맥 불명확",
    not_in_source:"원문 불일치",unrelated:"근거 부족",duplicate:"중복",invalid:"형식 오류",
    instruction:"지시문",open_school:"학교 제한 없음",number_mismatch:"숫자 불일치"}));
  const counts = [], sections = [];
  for (const [index,run] of d.runs.entries()) {
    if (run.model !== models[index] || !Array.isArray(run.rows) || run.rows.length !== 20 ||
        run.rows.some((r,i)=> r.id !== "H"+String(i+1).padStart(2,"0") || !Array.isArray(r.candidates) ||
          r.candidates.length>8 || r.candidates.some(a=>a.status==="accepted" &&
            (typeof a.span!=="string" || !a.span || !r.source.includes(a.span))))) throw Error();
    const s=run.summary;
    for (const key of ["before","after"]) {
      const m=s[key], sum=field=>run.rows.reduce((n,r)=>n+
        (field==="exact" ? Number(r[key].exact) : r[key][field].length),0);
      for (const field of ["matched","extra","missing","exact"]) if (sum(field)!==m[field]) throw Error();
      const f1=2*m.matched/(2*m.matched+m.missing+m.extra);
      if (m.matched+m.missing!==26 || Math.round(f1*1e6)/1e6!==m.f1) throw Error();
      counts.push([e(run.model),key==="before"?"v0.5.1":"v0.5.2",m.matched+"/26",m.extra,m.missing,
        (100*f1).toFixed(1)+"%",m.exact+"/20"]);
    }
    const list=keys=>keys.map(k=>e(names.get(k)||k)).join(" · ") || "없음";
    const rows=run.rows.map(r=>{
      const notes=r.candidates.map(a=>{
        const change=a.before!==a.status;
        const verdict=(reasons.get(a.before)||"미분류")+" → "+(reasons.get(a.status)||"미분류");
        const restored=a.span && a.span!==a.quote;
        return "<p><b>"+e(names.get(a.topic)||"미분류")+"</b> · "+
          (change ? "<strong>"+verdict+"</strong>" : verdict)+"<br>모델 인용 · "+e(a.quote)+
          (restored ? "<br>원문 대조 · "+e(a.span) : "")+"</p>";
      }).join("");
      const details="<details><summary>"+e(r.title)+"</summary><p>"+e(r.source).replaceAll("\n","<br>")+
        "</p>"+(notes||"<p>후보 없음</p>")+"</details>";
      return [e(r.id),details,list(r.gained),list(r.lost),list(r.after.extra),list(r.unverified),list(r.not_proposed)];
    });
    sections.push('<section class="panel rBlock holdout"><h2>'+e(run.model)+'</h2>'+
      '<p>공고 제목을 누르면 원문과 모델 인용, 검사 전후의 판정을 볼 수 있어요.</p>'+
      rTable(["공고","원문 및 판정","새 적중","기존 정답 차단","오탐","제안 후 미채택","처음부터 누락"],rows)+"</section>");
  }
  return '<section class="panel rBlock"><h2>인용 검증 전후 비교</h2>'+
    "<p>같은 공고 20건 · 모델별 저장 응답 20건 · 신규 호출 0회</p>"+
    rTable(["모델","검증기","적중","오탐","누락","F1","집합 일치"],counts)+
    "<p>기존 정답 차단은 이전에 채택한 정답 범주가 사라진 경우입니다. 모델이 범주만 맞히고 원문을 다르게 쓴 경우도 제안 후 미채택에 포함합니다.</p></section>"+
    sections.join("");
}

function drawReports(area) {
  const current = reportCache[reportIndex],
    d = current.data;
  const content = d.experiment === "E26" ? generalizationView(d) : d.experiment === "E25" ? citationView(d) : ["E22","E23"].includes(d.experiment) ? conditionsView(d) : d.experiment === "E21" ? holdoutView(d) : d.experiment === "E20" ? evidenceView(d) : d.experiment === "E19" ? structuredView(d) : d.experiment === "E17" ? guardView(d) : recruitmentRun(d) ? recruitmentView(d) : Array.isArray(d.reviews) ? serviceView(d) : clockView(d);
  area.innerHTML =
    '<div class="reports"><div class="rBar"><select aria-label="평가 기록" id="reportSelect">' +
    reportCache
      .map(
        ({ data }, i) =>
          '<option value="' +
          i +
          '" ' +
          (i === reportIndex ? "selected" : "") +
          ">" +
          e(reportTitle(data)) +
          "</option>",
      )
      .join("") +
    "</select>" +
    '<input type="file" hidden id="reportFile" accept=".json,application/json">' +
    btn("readReport", "JSON 열기", "file-text", "outline") +
    "</div>" +
    "<small>" +
    e(current.name) +
    (d.digest ? " · " + e(d.model) + " · " + e(d.digest.slice(0, 12)) : "") +
    (d.complete === false ? " · 미완료 기록" : "") +
    "</small>" +
    content +
    "<small>선별한 사례의 결과예요. 전체 정확도나 인과관계를 나타내지 않아요. 이 화면은 모델을 호출하지 않아요.</small></div>";
}
async function showReports(area, refresh = false) {
  const seq = ++reportSeq;
  if (!reportCache.length || refresh) {
    try {
      const { files, preview } = await api("reports");
      if (seq !== reportSeq || page !== "reports") return;
      const old = reportCache.filter((x) => x.manual);
      reportCache = files.map(
        (x) =>
          old.find(
            (o) =>
              o.name === x.name &&
              o.data.started === x.data.started &&
              o.data.complete === x.data.complete &&
              o.data.reviews?.length === x.data.reviews?.length &&
              o.data.rows?.length === x.data.rows?.length,
          ) || x,
      );
      reportCache.push(...old.filter((o) => !reportCache.includes(o)));
      reportCache.push({
        name: "입력 구조를 미리 확인하세요. 마감과 자격은 고정하고 현재 시각만 바꿨어요.",
        data: {
          version: "0.4.6",
          mode: "offline_plan",
          conditions: preview,
          rows: [],
        },
      });
      reportIndex = 0;
    } catch (err) {
      fail(err);
      return;
    }
  }
  try {
    drawReports(area);
  } catch {
    area.textContent =
      "결과 파일을 읽지 못했어요. runs_local의 내용을 확인하세요.";
  }
}
document.addEventListener("change", async (ev) => {
  const node = ev.target;
  if (node.id === "reportSelect") {
    reportIndex = Number(node.value);
    showReports($("#stage"));
    return;
  }
  if (node.dataset.rate !== undefined) {
    const item = reportCache[reportIndex];
    item.manual = true;
    item.data.reviews[Number(node.dataset.rate)].fact_rating = node.value;
    $(".rStats section:nth-child(3)").outerHTML = ratingBlock(item.data);
  }
  if (node.id === "reportFile" && node.files.length) {
    const file = node.files[0];
    node.value = "";
    try {
      if (file.size > 500000) throw Error();
      const d = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
      if (d.experiment === "E26") generalizationView(d);
      else if (d.experiment === "E25") citationView(d);
      else if (["E22","E23"].includes(d.experiment)) conditionsView(d);
      else if (d.experiment === "E21") holdoutView(d);
      else if (d.experiment === "E20") evidenceView(d);
      else if (d.experiment === "E19") structuredView(d);
      else if (d.experiment === "E17") guardView(d);
      else if (!["0.4.0", "0.4.1", "0.4.2", "0.4.4", "0.4.5", "0.4.6"].includes(d.version)) throw Error();
      else if (recruitmentRun(d)) recruitmentView(d);
      else if (
        Array.isArray(d.reviews) &&
        d.reviews.length <= 6 &&
        d.reviews.every(
          (r) => typeof r.title === "string" && typeof r.expected === "string",
        )
      )
        serviceView(d);
      else if (
        ["fixed_deadline", "offline_plan"].includes(d.mode) &&
        Array.isArray(d.conditions) &&
        [6, 8].includes(d.conditions.length) &&
        Array.isArray(d.rows) &&
        d.rows.length <= 16
      )
        clockView(d);
      else throw Error();
      if (page !== "reports" || (d.digest && typeof d.digest !== "string"))
        throw Error();
      reportCache.unshift({ name: file.name, data: d, manual: true });
      reportIndex = 0;
      drawReports($("#stage"));
    } catch {
      toast("완료된 v0.4.4~v0.4.6 EVAL 또는 GENERALIZATION, CITATIONS, CONDITIONS, HOLDOUT, EVIDENCE, STRUCT, GUARD, SERVICE, CLOCK, PLAN 결과 JSON을 선택하세요.");
    }
  }
});
document.addEventListener("click", (ev) => {
  const op = ev.target.closest("[data-act]")?.dataset.act;
  if (op === "readReport") $("#reportFile").click();
  if (op === "exportFacts") {
    const d = reportCache[reportIndex].data;
    const rated = d.reviews.filter((r) =>
      ["일치", "불일치"].includes(r.fact_rating),
    );
    const out = {
      ...d,
      manual_facts: {
        rated: rated.length,
        matched: rated.filter((r) => r.fact_rating === "일치").length,
      },
    };
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(out, null, 2)], { type: "application/json" }),
    );
    a.download = "REVIEW_" + String(d.started).replace(/[^0-9]/g, "") + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 3000);
  }
});
