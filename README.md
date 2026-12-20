# NextMove

**Personal Opportunity Agent · 어떤 기회에 지원하고, 언제 다시 확인해야 할까?**

NextMove는 AI 프로젝트 기회를 찾는 대학생을 위해 국내외 공개 공고를 주기적으로 확인합니다. 자격·관심사·지원 이력과 대조해 새 기회와 중요한 변경을 알려 줍니다. 지원할 공고를 고르면 **내 경험 중 무엇을 어떤 서류에 쓰고, 언제 준비할지** 제안합니다. 이미 지원한 공고는 다시 추천하지 않습니다.

[2026 LangChain Personal Agent Hackathon](https://aifactory.space/ko/competitions/9326) · **팀 AI빌더** · Python · LangChain Deep Agents · Ollama Qwen3 4B · SQLite

**v0.12.1 개발본** · [실행 방법](#3분-안에-체험하기) · [상세 일정 표시 검증](docs/EVALUATION.md#schedule-056) · [맞춤 계획 실측](evaluation/reference/e47-demo.json) · [사용 가이드](docs/SERVICE.md#preparation)

## 한 사람의 지원 준비가 어떻게 달라지나요?

일반 KDT를 수료한 학생은 매주 비슷한 공고에서 재참여 예외를 찾고, 지원할 때마다 과거 프로젝트를 다시 읽으며 쓸 소재를 골랐습니다. NextMove가 가상 공고 3건을 비교하면 조건이 맞는 심화 과정 한 건이 남습니다. 아래는 **축제 부스 장식과 AI 에이전트 오류 처리** 두 경험을 입력한 [E47 실측](docs/EVALUATION.md#preparation-047)의 요약입니다.

| 기본 목록 | Deep Agents가 고른 소재와 제안 | 준비일 |
| --- | --- | --- |
| 지원서 준비 | 도구 호출 오류를 어떻게 분석했고 재시도 로직 구현에서 무엇을 맡았는지 설명 | 12월 21일 |
| 프로젝트 기획서 준비 | 같은 문제를 해결할 기술과 재시도 효과를 측정할 지표 정의 | 12월 23일 |

두 서류 모두 두 번째 경험을 골랐습니다. 12월 20·22일은 준비 불가일, 마감은 27일이었습니다. **계획 적용과 일정 등록은 따로 승인합니다.** 일정 등록을 거절해도 적용한 계획은 남습니다.

### 핵심 장면 재현

1. **모델 없이 확인** — Windows에서 `START_BASIC.cmd` 실행 → 예시 체험 → 기회 보드 → 탐색 체험 → **Deep Agents 기록**. E47의 두 경험, 선택한 근거, 도구 호출 ID, 실제 응답을 확인합니다. 이어서 E43 자동 탐색과 [E27의 추천·중복 침묵·보류·정정·철회·일정 거절 6건](docs/EXECUTION.md)을 비교합니다. [가상 입력 코드](service/scout.py) · [E27 원본](evaluation/reference/e27-demo.json) · [E43 원본](evaluation/reference/e43-demo.json)
2. **직접 생성** — Ollama에서 `ollama pull qwen3:4b` 실행 후 기본 서버를 닫고 `START_NEXTMOVE.cmd` 실행 → 예시 체험 → 탐색 체험 → **세 공고 탐색** → 추천된 KDT 심화 과정 → **맞춤 지원 계획**. 예시 경험을 확인하고 추가 불가일을 입력한 뒤 **초안 만들기**를 누릅니다. 예시는 실행일을 기준으로 움직입니다. 취소하면 목록이 그대로이고 **준비 목록에 적용**을 누르면 저장합니다.
3. **개인화와 통제** — 같은 공고를 다시 탐색해 새 알림이 0건인지 확인합니다. 일정을 승인한 뒤 **마감 앞당김**을 실행하면 이전 일정과 계획이 무효화됩니다. 새 일정을 거절한 뒤 **자격 상실**을 누르면 추천이 철회됩니다. 수강 이력 하나를 바꾼 사례는 E43 기록에서 확인할 수 있습니다.

### Deep Agents의 역할과 구현 범위

| 단계 | 구현과 책임 |
| --- | --- |
| 탐색과 판단 | [LangGraph](service/scout.py)가 자동 AI 검토를 켠 환경에서 공개 자료 수집과 자격·중복 판정을 연결합니다. 새 알림이 없으면 검토를 생략합니다. [Deep Agents](service/context_review.py)는 검토 대상의 원문·이력만 읽고 행동을 제안합니다. 최종 자격과 마감은 정책이 결정합니다. |
| 지원 준비 | [LangChain 도구와 Deep Agents](service/plan_agent.py)가 `read_application`으로 공고 발췌·미완료 제출물·경험을 읽습니다. Qwen3가 서류별 경험 번호와 작성 행동을 골라 `submit_plan`으로 전달합니다. 도구 순서와 호출 한도는 미들웨어가 고정합니다. |
| 승인과 저장 | [준비 그래프](service/preparation.py)가 번호·중복을 검사하고 불가일을 피해 날짜를 배정합니다. LangGraph가 승인 전 멈추고, 재개 시 최신 상태를 대조합니다. 모델에는 저장·일정 변경 권한이 없습니다. |
| 기록과 평가 | 기본 앱은 로컬에서만 처리합니다. [선택형 LangSmith 재생](docs/SERVICE.md#synthetic-trace)은 무결성을 확인한 E47 가상 기록 하나로 도구·모델 응답과 기본 목록 대비 결과를 비교합니다. |

**기존 자산과 새 구현** — 공개 모집 페이지와 Dev Event 목록, 오픈소스 모델·프레임워크, 글꼴·아이콘을 사용했습니다. 한 사람이 매주 사용하던 기회 탐색 기준을 바탕으로 공고 수집·변경 감지, 개인 자격 대조, 승인·철회, 로컬 화면과 평가 사례를 NextMove에서 구현했습니다. v0.8.0까지의 수집기·판정 정책·SQLite 저장소를 재사용했고 이번 개발본에서 경험 선택, 날짜 배정, 계획 승인과 가상 추적을 추가했습니다.

**한계** — 해외 공고도 유지합니다. 지역·시간대와 등록일·제출일 구분이 불완전할 수 있습니다. 모델은 앞쪽 미완료 제출물 3개까지 다루며 경험 번호가 맞아도 서술의 사실성은 직접 확인해야 합니다. 일정은 하루 단위입니다. 이력서 전체 자동 분석, Google 계정 동기화와 자동 지원은 지원하지 않습니다. E47은 가상 사례 한 건의 재검사입니다.

**개발 기록** · [GitHub Releases](https://github.com/jyk3716/NextMove/releases) · [실험 일지](docs/DEVELOPMENT_LOG.md) · [CHANGELOG](CHANGELOG.md)

**자동 탐색 실측** · [제안과 승인 비교](docs/EXECUTION.md) · [예약 탐색 3회 × 두 설정](evaluation/reference/e43-demo.json) · [개별 검토 기록 6건](evaluation/reference/e27-demo.json)

**공고 3건을 검토하는 시간의 중앙값이 45.4초에서 14.4초로 68.4% 줄었습니다.** [E46 실험](docs/EVALUATION.md#trial-046)에서 참여자 1명이 서로 다른 가상 공고 24건을 세 건씩 읽었습니다. 원문과 NextMove 요약에서 각각 4회 모두 추천 공고, 확인이 필요한 공고, 추천 공고의 접수 마감일을 맞혔습니다. 4회 합계는 176.3초에서 93.4초로 47.0% 줄었습니다. 탐색·추론 시간과 새 지원 계획 기능은 측정에서 제외했습니다. [직접 실행하기](docs/SERVICE.md#trial)

[Windows 직접 조회](docs/EVALUATION.md#autonomy-045)에서 6개 출처의 고유 공고 80건을 찾았습니다. 2건을 추천하고 42건은 추가 확인을 기다리며 36건은 알림에서 제외했습니다. 반복 알림은 0건입니다. 2개 출처에서 일부 조회가 실패했습니다. 수정 후 같은 저장 응답에서 84건을 확인했습니다. 신규 해외 공고 6건의 첫 평가에서는 지원 가능한 3건 중 1건을 찾아냈습니다. 전체 수집량과 적격 공고를 찾은 비율은 따로 평가합니다.

**프로젝트 문서** · [개발 인수인계](docs/HANDOFF.md) · [진행 상황](docs/PROGRESS.md) · [사용 가이드](docs/SERVICE.md) · [설계와 권한](docs/ARCHITECTURE.md) · [평가 결과](docs/EVALUATION.md) · [개발·배포 원칙](docs/CONTRIBUTING.md)

**바로 시작** · Windows에서 `START_BASIC.cmd`를 실행하면 모델 설치 없이 예시 공고를 체험할 수 있습니다. [3분 체험](#3분-안에-체험하기)

## 매주 공고를 받아도 다시 읽어야 했던 이유

개발자와 AI 엔지니어를 준비하면서 AI 에이전트·자연어처리와 웹·백엔드 분야의 교육, 해커톤, 공모전을 매주 찾아봤습니다. 새 목록을 받아도 지난주에 확인한 공고를 다시 읽고, 지원 자격을 대조하고, 제출물과 마감을 따로 정리해야 했습니다.

특히 K-Digital Training(KDT)을 한 번 수료한 뒤에는 재참여가 제한된 일반 과정은 걸러 내면서도, 지원할 수 있는 심화 과정은 계속 받아 보고 싶었습니다. ‘국민내일배움카드’라는 키워드만으로는 이 요청을 처리하기 어렵습니다.

### 같은 사용자에게 공고 세 건이 들어오면

예시 사용자는 일반 KDT를 수료했고 심화 과정은 아직 듣지 않았습니다. 카드 보유 여부는 입력하지 않았습니다. 아래는 앱의 가상 공고 세 건에 명시된 조건을 적용한 결과입니다.

| 예시 공고 | 확인한 조건 | 앱의 다음 행동 |
| --- | --- | --- |
| 클라우드 백엔드 실전 과정 | 일반 KDT 미수강자만 지원 가능 | **알림 제외** · `SILENT` |
| 백엔드 엔지니어 부트캠프 | 카드 보유 여부와 기수강자 참여 가능 여부 미확인 | **조건부 추천** · 자격 판단은 `DEFER` |
| LLM 서비스 개발 심화 과정 | 일반 과정 수료와 심화 과정 미수강 요건 모두 충족 | **추천** · `RECOMMEND` |

추천 탭에 심화 과정과 부트캠프가 함께 보입니다. 심화 과정은 지원서와 개발 포트폴리오를 준비할 수 있습니다. 부트캠프는 두 조건을 확인해야 일정 등록을 제안합니다.

### 한 번 추천한 뒤에는

공고가 바뀌면 현재 판단에 맞는 탭에 표시합니다. 상세의 **탐색 근거와 원문 비교**에서 이전 원문과 비교할 수 있습니다. [탭별 검증 결과](docs/EVALUATION.md#tabs-051)

- **마감이 앞당겨졌다면** `UPDATE`로 이전 마감과 새 마감, 준비 기한을 함께 보여 줍니다. 기존 앱 일정은 취소하고 새 일정은 다시 승인받습니다.
- **지원 자격을 잃었다면** `RETRACT`로 이전 추천을 철회하고 어떤 조건이 달라졌는지 알립니다.
- **이미 지원했다면** `SILENT`로 재추천을 멈춥니다. 알림에서 빠진 이유는 **활동 기록**에 남습니다.

## 3분 안에 체험하기

[2분 30초 시연 순서](docs/DEMO.md) · [자동 탐색과 개별 검토](docs/EXECUTION.md) · [공개 웹 재조회와 확인 범위](docs/EVALUATION.md#delivery-034)

Windows와 Python 3.11~3.13 환경에서 저장소 루트의 `START_BASIC.cmd`를 실행하세요. 기본 모드는 추가 패키지나 모델 없이 동작합니다. 다른 운영체제에서는 `python -S -m service.app`을 실행하고 터미널에 표시된 로컬 주소를 여세요.

**예시 체험 → 기회 보드 → 탐색 체험 → 세 공고 탐색**을 누르세요. KDT 심화 과정은 추천, 카드 보유 여부가 미확인인 교육은 조건부 추천입니다. **탐색 체험**을 다시 열어 **다시 탐색 → 마감 앞당김 → 자격 상실**을 차례로 누르면 새 알림이 각각 0건, 변경 안내 1건, 추천 철회 1건입니다. **실제 공고 발췌 5건**에서는 접수와 행사 날짜를 비교하고 **Deep Agents 기록**에서는 별도로 실측한 제안과 최종 판단을 대조할 수 있습니다. [팀 AI빌더 시연 순서](docs/DEMO.md)

실제 탐색은 **내 공고 → 내 조건 설정**에서 프로필을 확인한 뒤 **기회 보드 → 지금 탐색** 또는 **탐색 설정 → 자동 탐색 켜기**를 선택하세요. 서버가 켜져 있는 동안 기본 6시간마다 조회합니다. 네트워크 오류가 발생하면 직전 결과를 유지합니다. [탐색 범위와 설정](docs/SERVICE.md#discovery)

기회 보드에는 선택한 출처의 공고와 직접 입력한 공고가 표시됩니다. 마감된 공고는 숨깁니다. **추천**에는 관심 분야가 맞고 확인한 조건에 불충족이 없는 **조건부 추천**도 포함합니다. 두 유형을 합쳐 0건이면 **전체**부터 엽니다. [표시 기준과 예외](docs/SERVICE.md#briefing)

접수 마감 없이 행사 날짜만 확인된 공고는 목록에 **행사일 12월 23일** 또는 **행사일 1월 29일~31일**처럼 표시합니다. 대학 게시물에서 공식 안내 링크가 하나로 좁혀지면 주최 측 페이지의 행사명과 회차를 대조하고 접수 기간·자격·준비물을 읽습니다. 본문을 확인하지 못하면 학교 공지와 포스터를 참고합니다. [두 공고로 확인한 결과와 한계](docs/EVALUATION.md#organizer-055)

상세 화면에는 접수 정보 바로 아래에 확인된 **행사 일정**이 표시됩니다. 원문에 마감 시각이 불분명하고 대조할 문구가 있으면 접수 행 오른쪽에서 **AI로 마감 근거 찾기**를 사용할 수 있습니다. [버튼 표시 기준](docs/SERVICE.md#time-review)

**참가 신청 및 팀빌딩 기간**에서 해를 넘기는 접수 마감도 읽습니다. 이전 Dev Event 공고는 저장된 수집월과 양쪽 요일을 대조하고, 다음 탐색에서 목록의 연월을 다시 확인합니다. 자격에 **제한 없음**은 주최 측이 명시한 경우, **기재 없음**은 읽은 본문에 별도 제한이 보이지 않는 경우입니다. 두 경우 모두 일정 등록에는 승인이 필요합니다.

**내 조건 설정**에서 프론트엔드와 게임 개발 등 17개 분야를 선택할 수 있습니다. 관심사와 다른 모집은 **관심 분야 밖**에서, 자격이 맞지 않는 공고는 **제외**에서, 지원한 공고는 **지원 완료**에서 찾습니다. 졸업 요건과 학사 일정 등 단순 안내는 보드에서 숨깁니다.

**개발 전체**를 누르면 백엔드·프론트엔드·웹 개발·모바일 앱·게임 개발·개발 일반이 함께 선택됩니다. 원하는 항목만 골라도 됩니다. AI 도구를 사용하는 프로젝트는 만드는 결과물을 기준으로 분류합니다. 일부 개발 분야만 선택해도 세부 분야가 정해지지 않은 개발 모집은 **확인 필요**에서 볼 수 있습니다.

접수 마감일과 행사일을 구분합니다. 접수일을 찾지 못했어도 본문에서 종료가 확인되는 행사는 보드에서 숨깁니다. **AI로 마감 근거 찾기**는 접수 문구 후보가 있을 때 로컬 Deep Agents로 인용문을 고릅니다. [저장 자료 재생](docs/EVALUATION.md#timing-053)에서 표시된 43건 중 31건은 접수일, 7건은 행사일만 확인했고 5건은 추가 확인이 필요했습니다.

**판단 근거**에서 원문 확보 여부, 자격 문구, 내 조건으로 대조한 결과를 확인하세요. 예를 들어 내 소속 대학과 팀원 중 특정 단과대 학생이 필요한 조건을 따로 봅니다. 분야가 미확인이라면 공고 아래 **분야 직접 선택**에서 마감일 없이도 분야만 저장할 수 있습니다. [자격 근거 확인 방법](docs/SERVICE.md#domains)

분야가 불명확한 공고는 **확인 필요**에서 **AI로 분야 확인**을 누르세요. Deep Agents가 로컬 Qwen3로 공고의 핵심 활동을 판단하고 근거 문장을 고릅니다. [글로벌 게임잼 한 건 실측](docs/EVALUATION.md#domains-050)에서 48시간 동안 게임을 만드는 활동을 근거로 게임 개발을 선택했습니다. 자동 검토는 선택 사항입니다. [설정과 한계](docs/SERVICE.md#domains)

실제 공고에서도 마감 근거와 내 조건을 비교하고 등록·제출·확인 작업을 체크할 수 있습니다. [저장 응답 84건 재생](docs/EVALUATION.md#board-048)에서 기한을 표시한 공고는 17건에서 46건으로 늘었습니다. 24건은 목록 기준이며, 원문에서 확인할 수 없는 서류와 시각은 별도 확인 항목으로 남깁니다.

**공고 추가**에서 공개 URL을 붙여 넣으면 초안을 채우고, 이미 있는 공고라면 해당 항목을 열 수 있습니다. 직접 입력한 주소는 주기적 수집 대상에 추가되지 않습니다. [통합 보드 검증 결과](docs/EVALUATION.md#board-033)

다음 시나리오도 확인할 수 있습니다.

1. **예시 체험**에서 위 세 공고를 비교합니다. **LLM 서비스 개발 심화 과정**의 추천 근거와 준비 목록을 확인합니다.
2. **내 조건 설정 → KDT 심화 과정**을 **추천에서 제외**로 저장한 뒤 **참여 가능하면 추천**으로 되돌립니다. 같은 공고가 알림 제외에서 추천으로 바뀝니다. 이어서 **심화 KDT 수강 이력**을 **예**로 바꾸면 기존 추천이 철회됩니다.
3. **AI 에이전트 빌더 해커톤**에서 준비 항목을 체크하고 일정 등록을 거절합니다. 다시 요청해 승인한 뒤 마감을 다른 미래 시각으로 바꿉니다. **내 일정**과 **활동 기록**에서 이전 일정 취소와 재승인 요청을 확인합니다.

이 흐름은 [서비스 테스트](tests/test_service.py)의 `test_kdt_profile`, `test_rejected_request_and_retry`, `test_deadline_invalidation`에서 재현합니다.

**로컬 AI 모드**를 쓰려면 Ollama를 실행하고 `ollama pull qwen3:4b`로 모델을 준비한 뒤 기본 모드를 닫고 `START_NEXTMOVE.cmd`를 실행하세요. 최초 패키지 설치에는 인터넷이 필요합니다. **내 공고 → 내 조건 설정**에서 프로필을 확인하고 **공고 추가 → Qwen3로 채우기**로 원문을 입력합니다.

## 모델이 제안하고 사용자가 승인하는 범위

- **입력** — 공개 URL로 가져온 본문이나 붙여 넣은 공고에서 마감과 자격 근거를 추출합니다. 원문과 대조해 마감이 불명확하면 직접 입력을 요청합니다.
- **자격** — 재학·휴학·기졸업 상태와 졸업예정 여부를 따로 대조합니다. 소속 대학과 졸업월은 선택 사항입니다. 성인·국민 여부는 필요한 공고에서 한 번만 확인합니다. 자격이 맞지 않는 경우와 정보가 더 필요한 경우를 구분합니다.
- **보류 해소** — 공고 상세에서 **공고별 조건 확인**을 열어 원문과 질문을 대조합니다. 선택 기능인 **AI로 원문 근거 찾기**는 로컬 Qwen3로 관련 구절을 찾습니다. 답변은 직접 선택하고 정책이 다시 판단합니다. [공고별 답변 사용법](docs/SERVICE.md#notice-answers)
- **판단** — 사용자가 확인한 필드로 정책을 판정합니다. 서술형 AI 검토에서는 Deep Agents가 `read_context`로 공고와 이전 상태를 확인한 뒤 `submit_assessment`로 행동과 준비 목록을 제안합니다. 모델이 답하지 못해도 정책 판단은 유지됩니다.
- **실행** — 사용자가 승인하면 앱 일정을 만들고 `.ics` 파일을 제공합니다. 마감이나 자격이 바뀌면 이전 추천과 승인 상태를 재검토합니다.

**내 조건 → 소속 대학**에 단국대·경희대·대구대·한국기술교육대 중 한 곳을 저장하면 해당 학교의 연결된 게시판을 탐색합니다. 다른 대학 게시판도 보려면 [탐색 설정](docs/SERVICE.md#discovery)에서 소속 대학 자동 선택을 해제하세요.

공통 출처 2곳과 대학 게시판 4곳을 지원합니다. Daker 공개 해커톤은 Windows의 Edge와 Node.js 22 이상으로 동적 본문을 읽고, 단국대·경희대·대구대 게시판의 짧은 공고나 접수 기간을 찾기 어려운 공고는 Windows 한국어 OCR로 포스터를 함께 확인합니다. 탐색 설정에서 로컬 Qwen3.5 4B 보조 판독을 켜면 탐색 후 원본을 최대 한 장 더 읽습니다. [실측과 오독 사례](docs/EVALUATION.md#vision-039)를 참고하세요. 지원하지 않는 사이트는 공개 URL을 추가하거나 본문을 붙여 넣으세요. 개인 데이터는 PC의 `data/nextmove.db`에 암호화 없이 저장됩니다.

## 실제 공고에서 어디까지 확인했나요?

[공고 65건 비교](docs/EVALUATION.md#coverage-037)에서 지원 가능을 확인한 4건 중 2건을 놓쳤고 개선 후에는 1건을 놓쳤습니다. 미확인 16건은 별도 집계했습니다. 동일 자료를 개발과 평가에 썼으므로 새로운 공고의 정확도를 보장하지 않습니다.

[자동 탐색 재검사](docs/EVALUATION.md#discovery-031)에서 같은 후보 44건에 연결된 주최 측 본문과 프로필 조건을 반영하자 추천이 0건에서 2건으로 바뀌었습니다. 한 건은 필수 서류 3개와 마감 일정 제안을 만들었습니다. 다른 한 건은 마감 날짜만 확인해 준비를 추천하고 일정은 만들지 않았습니다. 반복 알림은 0건입니다. 추천 수는 정확도를 뜻하지 않습니다.

일반 Windows에서 [앱 수집기의 직접 조회](docs/EVALUATION.md#network-035)를 확인했습니다. 검증용 프로필 기준 고유 63건, 원문 32건, 추천 1건이었습니다. 수정 후 같은 HTML을 재생하면 원문 34건을 읽고 참여 조건 확인 후 2건을 추천합니다. 일부 원문은 여전히 읽지 못합니다. [CHECK_WEB.cmd](scripts/checks/CHECK_WEB.cmd)로 개인 DB를 건드리지 않고 출처별 결과와 중복 알림을 점검할 수 있습니다.

### 현재 서비스의 자격 검사와 모델 비교

현재 분류기는 공고에 명시된 대상 대학과 허용 학적을 대조하고, 필수 참여 기간과 우대 항목을 구분합니다. 학교가 확인되지 않으면 소속 제한을 통과시키지 않습니다. AI가 찾은 구절은 검토용으로만 보여 줍니다.

[지원 조건 회귀 검사](docs/EVALUATION.md#regression-051)에서 규칙은 26개 범주를 모두 찾았고, 가상 프로필의 정책은 20건에서 기대값과 일치했습니다. 오류를 분석한 뒤 같은 발췌문으로 검사한 결과입니다.

[복합 자격과 예외가 있는 별도 공고 20건](docs/EVALUATION.md#holdout-053)에서 규칙은 27개 중 15개를 찾았고 오탐은 2개였습니다. 질문 집합은 10건, 가상 재학생 정책은 15건에서 일치했습니다. 편입생 이수 조건이 있는 공고 1건을 잘못 추천했습니다.

[두 모델의 실측 결과](docs/EVALUATION.md#holdout-053-results)에서 Qwen3 4B는 규칙이 놓친 12개 중 4개를 보완하고 오탐 2개를 추가했습니다. Qwen3.5 4B는 5개를 보완하고 오탐 1개를 추가했습니다. 추가 적중은 모두 소속 학교에 집중됐습니다. Qwen3.5는 건당 대기 시간이 평균 1.23초 길었고 추가로 찾은 5개 모두 지정한 한정 구절이 빠졌습니다. 기본 모델은 Qwen3 4B입니다.

[현재 인용 검사기로 저장 응답 40건을 재생](docs/EVALUATION.md#citations-052)했습니다. 검증 후 Qwen3 4B는 14/26, Qwen3.5 4B는 22/26을 찾았고 두 모델 모두 추가 오탐은 없었습니다. 두 모델 모두 현재 규칙에 더한 정답은 없었습니다. [기존 실측의 대기 시간](docs/EVALUATION.md#models-051-results)도 비교했습니다.

| 실행 | Windows | 신규 모델 호출 |
| --- | --- | ---: |
| 복합 자격 20건 · 규칙과 정책 검사 | [CHECK_053.cmd](scripts/CHECK_053.cmd) | 0회 |
| 같은 공고 · Qwen3 4B 또는 Qwen3.5 4B 실측 | [COMPARE_053.cmd](scripts/COMPARE_053.cmd) | 모델별 최대 20회 |
| 두 모델의 기존 인용과 현재 인용 검사 비교 | [CHECK_052.cmd](scripts/CHECK_052.cmd) | 0회 |
| 기준 평가 · 규칙과 동결 규칙 비교 및 인용 재생 | [CHECK_051.cmd](scripts/CHECK_051.cmd) | 0회 |
| 기준 평가 · 설치된 모델 한 종류로 근거 탐색 | [COMPARE_051.cmd](scripts/COMPARE_051.cmd) | 최대 20회 |

웹앱 **평가 결과 → JSON 열기**에서 [복합 자격 검사](docs/SERVICE.md#holdout-053)는 `evaluation/results/GENERALIZATION_*.json`, [인용 비교](docs/SERVICE.md#citations-052)는 `evaluation/results/CITATIONS_REPLAY_*.json`, 기준 평가는 `evaluation/results/CONDITIONS_*.json`을 선택하세요. [로컬 모델 비교 절차](docs/SERVICE.md#models-051)는 서비스의 기본 모델을 바꾸지 않습니다.

### 처음 보는 공고에서 지원 조건 찾기

[신규 모집 공고 20건](evaluation/datasets/v1.1.0/README.md)의 지원 조건을 발췌해 [동결한 엔진으로 검사](docs/EVALUATION.md#holdout-050)했습니다. 규칙은 확인할 범주 26개 중 21개를 찾았고 3개를 불필요하게 물었습니다. 가상 프로필로 키워드 분류와 정책을 함께 검사한 결과, 학교 소속을 놓쳐 2건을 잘못 추천했습니다. [Qwen3 실측](docs/EVALUATION.md#holdout-050-results)에서 검증 후 후보를 합치면 누락 5개 중 2개를 보완하고 불필요한 질문 2개가 추가됐습니다. 20건 중 질문 범주가 모두 맞은 공고는 두 방식 모두 13건입니다. 후보는 정책에 자동 반영하지 않습니다. 이 평가는 발췌된 조건에 한정됩니다.

| 실행 | Windows | 로컬 Qwen3 |
| --- | --- | ---: |
| 규칙과 정책 검사 | [CHECK_050.cmd](scripts/CHECK_050.cmd) | 호출 없음 |
| 규칙·모델·합집합 비교 | [VERIFY_050.cmd](scripts/VERIFY_050.cmd) | 최대 20회 |

웹앱 **평가 결과 → JSON 열기**에서 `evaluation/results`에 저장된 `HOLDOUT_CHECK_*.json`과 `HOLDOUT_날짜_시각_식별자.json`을 각각 선택하세요. [결과 읽는 법](docs/SERVICE.md#holdout-report)

### 기존 20건에서 마감과 행동 확인하기

국내 모집 공고 발췌 20건과 가상 프로필로 [전체 회귀 검사](docs/EVALUATION.md#regression-046-results)를 진행했습니다. 추출 20회와 독립 검토 14회에 총 408.5초가 걸렸습니다. 확인된 입력을 받은 Qwen3는 14건 중 11건의 행동을 맞혔고 추천 6건 중 3건이 오추천이었습니다. 같은 입력에서 정책은 14건 모두 맞혔습니다. 서비스의 최종 행동은 정책이 결정합니다.

아래 표는 원문을 자동 분류한 뒤 입력 정보에 따라 정책 결과가 어떻게 달라지는지 보여 줍니다. 같은 표본을 반복 사용한 회귀 검사라 새로운 공고에서의 정확도는 별도로 검증해야 합니다.

| 확인 항목 | 결과 |
| --- | --- |
| 마감 | 명확한 마감 13/14 일치, 모호한 마감 6/6 보류, 오입력 0/20 |
| 유형·분야 | 각각 20/20 일치 |
| 소속 대학·졸업월을 제공한 경우 | 행동 9/14 일치, 추천 대상 3건 모두 보류 |
| 성인·국민 여부에 가상 답변을 추가한 경우 | 12/14 일치, 추천 대상 중 2건 보류 |
| 작품·연령·일정에 대한 가상 답변도 추가한 경우 | 14/14 일치. 추가 답변의 효과를 보는 진단 결과 |

행동 비교에는 기준 마감과 준비 항목을 제공했습니다. 동일한 조건에서 키워드·전체 혼합·선택 혼합 방식의 최종 행동은 같았습니다. [선택 추출과 전체 추출 비교](docs/EVALUATION.md#verify-045) · [이전 실측과 시간 분석](docs/EVALUATION.md#live-044)

### 보류 사유와 원문 근거 확인하기

[보류 공고 5건 검사](docs/EVALUATION.md#clarify-049)에서 규칙으로 사전에 정한 8개 범주를 모두 찾았습니다. 가상 답변 15건에서 보류·제외·추천과 승인 대기가 예상대로 동작했습니다. [로컬 Qwen3 실측](docs/EVALUATION.md#clarify-049-results)에서는 인용 검사를 통과한 근거가 8개 범주 중 1개를 뒷받침했습니다. 5회 요청에 총 37.77초가 걸렸습니다. 규칙 설계에 사용한 표본이라 규칙이 놓친 조건을 AI가 보완할 수 있는지는 새 공고에서 확인해야 합니다.

[scripts/CHECK_049.cmd](scripts/CHECK_049.cmd)는 모델 없이 검사합니다. [scripts/VERIFY_049.cmd](scripts/VERIFY_049.cmd)는 로컬 모델을 최대 5회 호출합니다. **평가 결과 → JSON 열기**에서 `evaluation/results`의 완료된 `EVIDENCE_CHECK_*.json`과 `EVIDENCE_날짜_시각_식별자.json`을 각각 열 수 있습니다.

### AI 제안과 판단 근거 확인하기

모델의 행동이 정책과 다르거나 설명에서 충돌이 발견되면 기존 준비 목록을 유지합니다. 대조할 수 있는 표현이 없는 경우도 마찬가지입니다. [기존 전체 결과 재생](docs/EVALUATION.md#guard-047)에서 v0.4.6의 오추천 3건과 행동은 맞았지만 근거가 잘못된 3건을 구분했습니다. 설명은 일부 표현만 자동 검사합니다. [정상 판단 감사](docs/EVALUATION.md#audit-047)에서 행동과 명시한 근거가 맞은 8건은 모두 통과했습니다.

공고 상세에서 실험 기능 **구조화 검토**를 선택하면 사유와 불충족·미확인·관심 주제 목록을 각각 대조합니다. 기본 AI 검토는 서술형입니다. [같은 공고 14건을 비교한 결과](docs/EVALUATION.md#structured-048-results) 서술형은 행동 11건, 구조화 방식은 7건을 맞혔습니다. 구조화 방식은 세 목록을 모두 정확하게 옮겼지만 보류 대상 5건을 모두 추천했습니다. 정책과 다른 제안은 반영하지 않습니다.

| 목적 | Windows | 신규 모델 호출 |
| --- | --- | ---: |
| 정상 차단 재생과 검토 순서 확인 | [CHECK_048.cmd](scripts/CHECK_048.cmd) | 0회 |
| 같은 공고 14건의 서술형·구조화 비교 | [VERIFY_048.cmd](scripts/VERIFY_048.cmd) | 검토 최대 28회 |
| 기존 독립 제안 재생과 실험 계획 확인 | [CHECK_047.cmd](scripts/CHECK_047.cmd) | 0회 |
| 6건의 문맥별 반복 실측 | [VERIFY_047.cmd](scripts/VERIFY_047.cmd) | 검토 최대 24회 |

웹앱의 **평가 결과 → JSON 열기**에서 `evaluation/results`의 완료된 `STRUCT_*.json`이나 `GUARD_*.json`을 선택합니다. 이름에 `CHECK`가 들어간 파일은 재생과 계획입니다. [6건 반복 실측](docs/EVALUATION.md#guard-047-results)에서 두 문맥 길이의 행동과 설명이 12쌍 중 11쌍에서 일치했습니다. 동일한 설정에서도 한 공고의 판단이 바뀌었습니다. 기존 오류를 보고 고른 표본입니다.

### 공고 20건 전체 회귀 검사

Windows에서는 [scripts 폴더](scripts)에서 CHECK_046 후 VERIFY_046을 실행하세요. 공고별 추출과 독립 검토에 모두 `num_ctx=6144`를 사용합니다. Python 명령은 저장소 루트에서 실행합니다. 세 방식 모두 개인 DB를 열지 않습니다. 신규 실측에는 로컬 Qwen3와 서비스 실행 환경이 필요합니다.

| 목적 | Windows | Python | 신규 모델 호출 |
| --- | --- | --- | ---: |
| 저장 응답 재생 | `scripts/CHECK_046.cmd` | `python -B -S -m scripts.evaluate_046` | 0회 |
| 선택 추출 실측 | `scripts/SELECT_046.cmd` | `python -B -m scripts.evaluate_046 --selective` | 이 표본에서 추출 7회 |
| 전체 실측 | `scripts/VERIFY_046.cmd` | `python -B -m scripts.evaluate_046 --qwen` | 추출 20회와 독립 판단 14회 이내 |

웹앱의 **평가 결과 → JSON 열기**에서 `evaluation/results/EVAL_*.json` 중 완료된 결과를 선택하세요. 동결된 기준 엔진의 결과는 [별도 평가 안내](evaluation/README.md)를 따르세요.

### 추출과 검토를 번갈아 호출하면 얼마나 느려질까요?

[호출 순서·문맥 길이 실험](docs/EVALUATION.md#context-046)은 대표 공고 3건을 네 조건에서 비교합니다. Windows에서는 `evaluation/experiments` 폴더의 [CHECK_046.cmd](evaluation/experiments/CHECK_046.cmd)로 계획을 확인한 뒤 [VERIFY_046.cmd](evaluation/experiments/VERIFY_046.cmd)로 실행합니다. 계획은 모델 호출 0회, 실측은 한 번에 최대 24회입니다.

결과는 `evaluation/results`의 `CTX_PLAN_*.json`과 `CTX_날짜_시각_식별자.json`으로 구분합니다. 실측 결과는 터미널과 JSON에서 확인하세요. [첫 실측](docs/EVALUATION.md#context-046-results)에서 교차 호출의 문맥 길이를 6144로 통일하면 6회 요청 합계가 113.82초에서 74.98초로 34.1% 줄었습니다. 공고 3건의 행동은 동일했습니다. 각 조건을 한 번씩 측정했습니다. 전체 회귀와 표본 수가 다릅니다.

## 저장소 구성

| 경로 | 내용 |
| --- | --- |
| [service/](service) · [web/](web) | 로컬 서버, 공고 처리, 개인 설정과 웹 화면 |
| [engine/](engine) | 행동 판단 정책, 모델 연동과 초기 실험 |
| [scripts/](scripts) | 현재 서비스 평가, [추가 검사](scripts/checks), [이전 버전 데이터 가져오기](scripts/migrations) |
| [evaluation/](evaluation) | 고정 기준 엔진, 공고 데이터셋, 실험과 결과 비교 |
| [tests/](tests) · [docs/](docs) | 서비스 회귀 테스트와 설계·검증 기록 |

## 버전과 재현성

| 구성 요소 | 버전 | 근거 |
| --- | --- | --- |
| 현재 웹 서비스 | v0.12.1 개발본 · [직전 v0.8.0](https://github.com/jyk3716/NextMove/releases/tag/v0.8.0) · [변경 이력](CHANGELOG.md) | [통합 보드](web/discover.js) · [탐색과 판단](service/scout.py) · [재현](scripts/checks/discovery.py) |
| 웹 검토 기준 | [v0.5.4 Pre-release](https://github.com/jyk3716/NextMove/releases/tag/v0.5.4) | [공고 조회와 제안](service/context_review.py) · [조건부 자격 확인](service/intake.py) · [회귀 결과](docs/EVALUATION.md#review-054) |
| 복합 자격 평가 | [v0.5.3 Pre-release](https://github.com/jyk3716/NextMove/releases/tag/v0.5.3) | [실행기](scripts/evaluate_053.py) · [엔진 고정](evaluation/engine-052.json) |
| 복합 자격 평가 데이터셋 | [recruitment-kr v1.2.0](https://github.com/jyk3716/NextMove/tree/dataset/v1.2.0/evaluation/datasets/v1.2.0) | [공고와 출처](evaluation/datasets/v1.2.0/README.md) |
| 복합 자격 평가 엔진과 인용 재생 | [v0.5.2 Pre-release](https://github.com/jyk3716/NextMove/releases/tag/v0.5.2) | [인용 검사](service/citations.py) · [실행기](scripts/evaluate_052.py) |
| 모델 비교 기준 | v0.5.1 | [분류](service/conditions.py) · [인용 검사](service/condition_evidence.py) · [실행기](scripts/evaluate_051.py) |
| 신규 공고 평가 도구 | v0.5.0 | [실행기](scripts/evaluate_050.py) · [v0.4.9 엔진 고정](evaluation/engine-049.json) |
| 신규 자격 평가 데이터셋 | [recruitment-kr v1.1.0](https://github.com/jyk3716/NextMove/tree/dataset/v1.1.0/evaluation/datasets/v1.1.0) | [표본과 파일 명세](evaluation/datasets/v1.1.0/manifest.json) |
| 공고별 조건 확인 기준 버전 | [v0.4.9 Pre-release](https://github.com/jyk3716/NextMove/releases/tag/v0.4.9) | [질문](service/clarify.py) · [실행기](scripts/evaluate_049.py) |
| 구조화 검토 | [v0.4.8 실험 기록](https://github.com/jyk3716/NextMove/tree/b6142a7f146359fc8fbc904f131f6eb7e75b8ad6) | [검사 코드](service/structured_review.py) · [실행기](scripts/evaluate_048.py) |
| 서술형 근거 검사 | [v0.4.7 Pre-release](https://github.com/jyk3716/NextMove/releases/tag/v0.4.7) | [검사 코드](service/review_guard.py) · [실행기](scripts/evaluate_047.py) |
| 20건 전체 회귀와 3건 통제 실험 | [v0.4.6 Pre-release](https://github.com/jyk3716/NextMove/releases/tag/v0.4.6) | [전체 회귀](scripts/evaluate_046.py) · [통제 실험](evaluation/experiments/context_046.py) |
| 초기 비교 기준 | v0.4.2 | [원본 ZIP](evaluation/NextMove-v0.4.2.zip) |
| 초기 평가 도구 | v0.4.3 | [고정 버전 및 SHA-256](evaluation/release.json) |
| 기존 회귀 데이터셋 | recruitment-kr v1.0.0 | [표본과 파일 명세](evaluation/datasets/v1.0.0/manifest.json) |

이전 버전의 실행 파일과 경로는 [해당 태그](https://github.com/jyk3716/NextMove/tags)에서 확인하세요. 최근 실험의 [소스 해시와 재현 방법](docs/EVALUATION.md#layout-reproduction)을 함께 기록했습니다.

초기 Git 이력은 보관한 작업본의 파일 차이로 복원했습니다. 초기 커밋 날짜는 복원 시점입니다. [실험 일지](docs/DEVELOPMENT_LOG.md)에서 당시 관찰한 실패와 후속 실험을, [설계 기록](docs/ARCHITECTURE.md)에서 판단과 승인 절차를 선택한 이유를 확인할 수 있습니다.

폰트와 아이콘의 라이선스는 [Pretendard](web/pretendard-license.txt)와 [Lucide](web/lucide-license.txt)에 있습니다.
