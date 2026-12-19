# NextMove 개발 진행 상황

[개발 인수인계](HANDOFF.md) · [작업 지침](../AGENTS.md) · [검증과 배포 절차](CONTRIBUTING.md) · [실험 일지](DEVELOPMENT_LOG.md) · [평가 결과](EVALUATION.md)

## 현재 상태 · 2026-12-19 KST

- [웹 수집과 재시도 수정](https://github.com/jyk3716/NextMove/tree/4cb321cd7d69816dcd116415819528f93376ebf4) 기준 로컬 `d87ca51`. [E35·E36](EVALUATION.md#network-035)에서 일반 Windows의 DNS 네 곳 정상, 직접 조회 63건 중 추천 1건을 확인했다. 추출 수정 후 동일 응답 재생은 고유 64건, 원문 34건, 조건 확인 후 추천 2건, 반복 알림 0건이다. 277개 테스트와 별도 마감 3건 통과, 모델 호출 0회다.
- P1은 부분 완료다. 단국대 별도 안내 1건, Daker 정적 본문 부재 2건의 공식 접근 경로와 마지막 수정 후 새 웹 조회를 확인한다. 재생을 직접 수집으로 집계하지 않는다. 영상은 사용자가 맡고 개발을 우선한다.

## 이전 통합 화면 검증 · 2026-12-19 KST

- [v0.6.1 미배포 개발본](https://github.com/jyk3716/NextMove/tree/d5357e98b90d550133257bba8d637bb7ae40eb9a)으로 통합 보드와 URL 입력을 기록했다. 변경 이력은 원격 `3d602ba`, 실행 창 표시는 `d5357e9`이며 로컬은 `42e9430`, `3212e9f`이다.
- [E34](EVALUATION.md#delivery-034)에서 새로 조회한 공개 목록 41건, 후속 10건 중 원문 9건, 추천 2건, 반복 알림 0건을 확인했다. 네 출처에 대한 앱의 직접 접속은 모두 DNS 실패다. 연결 도구로 가져온 원문 재생과 직접 접속을 구분한다. 모델 추가 호출은 0회다.
- [설명서와 영상](DEMO.md)은 통합 화면으로 다시 만들었다. PDF 10쪽, MP4 124초, [실행 기록 6건](EXECUTION.md)과 깨끗한 소스 사본을 점검했다. 태그·릴리스·공개 전환·제출은 하지 않았다.
- 남은 P1 검증은 외부 접속이 허용된 Windows에서 앱 단독으로 목록과 공식 본문을 읽고 추천 및 반복 동작을 확인하는 것이다. 직접 접속 검사에 실패한 환경에서 같은 결과를 성공으로 재분류하지 않는다. 제출 전 비공개 소스의 심사 접근 방법을 확정한다.

## 통합 기회 보드 · 2026-12-19 KST

- 비공개 main `cbf1f52` 기준으로 [공개 URL 초안과 중복 검사](https://github.com/jyk3716/NextMove/commit/9cf0d3f9720f47bbecb786b9aba27b50169aaf2b)와 [추천 우선 화면](https://github.com/jyk3716/NextMove/commit/b7957dd0e3cdc8ab4261e1b37019fc6f53223507)을 구현했다. 로컬 `98c6dac`과 `bab3af1`의 최종 서비스 변경을 원격에 하나로 반영하고 동결 파일 변경은 제외했다. 화면 로컬 커밋은 `e743318`이다.
- [E33](EVALUATION.md#board-033)에서 추천 2건, 고유 41건, 반복 알림 0건을 확인했다. 265개 테스트와 별도 CMD 3건 통과, 신규 모델 호출 0회다. 개인 DB·릴리스·제출은 변경하지 않았다.
- 다음 검증은 네트워크 사용이 가능한 Windows에서 [공개 URL 가져오기](SERVICE.md#discovery)와 직접 탐색을 실행해 실제 응답의 본문과 마감·자격·제출물 일치 여부를 대조하는 것이다. 이후 E34에서 설명서와 영상에 새 화면을 반영했다.

## 자동 탐색 구현 · 2026-12-19 KST

팀명은 **AI빌더**, 작품명은 **NextMove**다. 초기 기획의 자율 탐색은 이미 사용한 버전 번호와 구분해 v0.6.0 미배포 후보로 관리한다. [공개 출처와 날짜 검사](https://github.com/jyk3716/NextMove/commit/4b6256b02a426fa38e4eee7df38e23dabc7c2532), [주기적 탐색과 판단](https://github.com/jyk3716/NextMove/commit/1cf7c20e7092bdbb69d63985d3331017bffcc8a2), [오프라인 검사와 기록 재생](https://github.com/jyk3716/NextMove/commit/3448d207b12e30ce323572e64b5c44bfa7cb3088)을 확인한다.

- [E29·E30](EVALUATION.md#discovery-060)은 실측 모델 추가 호출 없이 실행했다. 앱 내 HTTP는 DNS 실패, 공개 입력 46건 재생은 중복 제거 후 44건, 실제 추천 0건이다. 가상 공고 흐름은 새 알림 1·0·1·1건이다. [시연 순서](DEMO.md)와 [실행 기록](EXECUTION.md)을 구분한다.
- Windows 경로 설정이 정상화된 뒤 PowerShell과 Python, CMD, Edge 실행을 확인했다. 원격 기준 `d26b330`과 로컬의 문서·표시 차이를 동기화했다. [주최 측 원문 수집과 조건 판정](https://github.com/jyk3716/NextMove/commit/248eae85fde3016aaaa74d48c1a893bd5621de51), [검사 명령](https://github.com/jyk3716/NextMove/commit/5d3c1c29f2ad0b4880fa485d414af02e3f47cd6f)의 로컬 커밋은 각각 `bf3f727`, `78ffa56`이다.
- [E31·E32](EVALUATION.md#discovery-031)에서 같은 44건을 재판정해 2건 추천, 25건 확인 필요, 17건 제외를 확인했다. 공개 목록 41건에서 연결된 원문 9건을 추가로 읽었다. 전체 257개, CMD 마감 3건, 별도 사본의 기본 실행과 AI 의존성을 포함한 실행 기록 검사, 기존 평가 6종을 통과했다. 추가 모델 호출은 0회다.
- 남은 검증은 네트워크가 허용된 Windows 세션의 앱 직접 조회와 새로운 표본의 누락률이다. `python -B -S -m scripts.checks.web_discovery`에서 출처별 연결·본문 수와 실패를 확인한다. 네 곳 모두 DNS 실패한 작업 환경을 실제 웹 직접 연결 성공으로 집계하지 않는다. 시연 자료는 이번 결과와 구분하며 기존 PDF·영상 갱신, 공개·릴리스·최종 제출은 진행하지 않았다.

## v0.5.4 검증 완료 · 2026-12-19 KST

[인수인계 기준 45c25d5](https://github.com/jyk3716/NextMove/commit/45c25d575ca5f94e752ccbdce61fb4c0a7b111e1) 이후 [웹 조회와 제안](https://github.com/jyk3716/NextMove/commit/621bcd0a83746d94d361c373681b620175848f91), [조건부 자격 확인](https://github.com/jyk3716/NextMove/commit/7ec7b3634b8c745c0690951fc9d7914b31540574), [실측 기록](https://github.com/jyk3716/NextMove/commit/57916284caa052659afec0dc91797561069a60b7), [웹 회귀 검사](https://github.com/jyk3716/NextMove/commit/c9e5e7cee77f8f3cb2b6595a3a9b98ed7175df5f)를 반영했다. 기본 모델은 Qwen3 4B다.

- E27은 [가상 공고 6건](EXECUTION.md)으로 확인했다. 서술형 검토에서 그래프가 조회를 강제하고 모델은 근거를 받아 제안한다. 로컬 5/5회 종료, 재시도·잔여 0회다. 모델과 정책 일치 4/5, 최종 정책과 승인 결과 일치 6/6이다. 다음 세션에서는 기존 기록을 재생한다.
- E28은 [C19 회귀](EVALUATION.md#review-054)에서 오추천을 보류로 수정했다. 나머지 19건은 동일했고 신규 추론은 없었다. 전체 자동 테스트 230개, 마감 3건 통과. 실제 브라우저 화면과 깨끗한 제출용 환경의 재현은 별도 확인이 필요하다.

## 이전 인수인계 시점의 작업 목록

1. [공식 제출 체크리스트](HANDOFF.md#hackathon)를 기준으로 시연 화면을 점검한다. 추천과 마감 변경, 거절을 녹화할 수 있어야 한다. 10쪽 설명서, 3분 이내 영상, 팀명과 제출 폼 규격, 기존 자산의 사용 범위를 확인한다. 마감은 12월 21일 20시 KST다.
2. 제출 후보 커밋에서 예시와 검사를 재현하고 배포 자료에 개인 DB·개인 로그·인증 정보가 없는지 다시 검사한다. 공개 전환·최종 제출·릴리스는 개별 승인 범위를 확인한다.
3. 여유가 있으면 C03·09 학교 범위, C11·12 재참여, C13·14 대안·예외를 별도 실험으로 검사한다. E26 후보 73개를 재사용하고 새 일반화 표본과 구분한다.

## 확인한 상태

E26의 평가 코드는 [실행기와 중복 검사 구현 3cbeeb3](https://github.com/jyk3716/NextMove/commit/3cbeeb3cc2ac719c64ebb41bc6b7a10570d09a9b) 기준이다. v0.5.3과 v0.5.4는 미배포, 배포 이력은 v0.5.2 Pre-release와 정식 Latest v0.4.3을 유지한다.

| 항목 | 확인한 근거 | 상태 |
| --- | --- | --- |
| 평가 기준 | [v0.5.2](https://github.com/jyk3716/NextMove/tree/f949481191d42d80cda95f42b6d25f1308c468b2) · [변경 이력](../CHANGELOG.md) | 태그가 가리키는 커밋은 `f949481`이다. E25의 기존 응답 40건 재생과 신규 평가를 구분한다. |
| 평가 자료 | [recruitment-kr v1.2.0](https://github.com/jyk3716/NextMove/tree/069a11897407f175f72d2e66625ba340306a26fd/evaluation/datasets/v1.2.0) | 공고 20건, 정답 범주 27개와 가상 프로필을 고정했다. |
| E26 | [실험 일지](DEVELOPMENT_LOG.md)의 E26 | [규칙 검사](EVALUATION.md#holdout-053) 15/27, 누락 12개와 오탐 2개, 집합 일치 10/20, 정책 일치 15/20이다. 자동 테스트 222개와 마감 검사 3건을 통과했다. |

## 실측 및 분석 완료 · 2026-12-19 KST

[실측 결과](EVALUATION.md#holdout-053-results)와 [실행 파일 3개의 해시](DEVELOPMENT_LOG.md#e26-live)를 대조했다. 두 모델의 기록된 후보 73개를 검증하고 집계와 화면 검사를 마쳤다. Qwen3는 누락 12개 중 4개를 보완하고 오탐 2개를 추가했다. Qwen3.5는 5개와 1개였다. 두 모델 모두 추가 오탐이 없다는 기준을 충족하지 못했다.

**호출 한도 소진**  E26은 Qwen3 20/20회, Qwen3.5 20/20회로 종료했다. 활성 실측은 없으며 추가 분석에는 기존 결과를 쓴다. 실행 표시와 결과 파일을 보존한다. 원본은 Git에 없으므로 이전 첨부 또는 로컬 `evaluation/results`에서 실험 일지의 파일명과 해시를 대조한다. `CHECK_053.cmd`는 규칙 검사용이다.
