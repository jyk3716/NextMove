# NextMove 개발 진행 상황

[개발 인수인계](HANDOFF.md) · [작업 지침](../AGENTS.md) · [검증과 배포 절차](CONTRIBUTING.md) · [실험 일지](DEVELOPMENT_LOG.md) · [평가 결과](EVALUATION.md)

## 자동 탐색 구현 · 2026-12-19 KST

팀명은 **AI빌더**, 작품명은 **NextMove**다. 초기 기획의 자율 탐색은 이미 사용한 버전 번호와 구분해 v0.6.0 미배포 후보로 관리한다. [공개 출처와 날짜 검사](https://github.com/jyk3716/NextMove/commit/4b6256b02a426fa38e4eee7df38e23dabc7c2532), [주기적 탐색과 판단](https://github.com/jyk3716/NextMove/commit/1cf7c20e7092bdbb69d63985d3331017bffcc8a2), [오프라인 검사와 기록 재생](https://github.com/jyk3716/NextMove/commit/3448d207b12e30ce323572e64b5c44bfa7cb3088)을 확인한다.

- [E29·E30](EVALUATION.md#discovery-060)은 실측 모델 추가 호출 없이 실행했다. 앱 내 HTTP는 DNS 실패, 공개 입력 46건 재생은 중복 제거 후 44건, 실제 추천 0건이다. 가상 공고 흐름은 새 알림 1·0·1·1건이다. [시연 순서](DEMO.md)와 [실행 기록](EXECUTION.md)을 구분한다.
- Windows의 로컬 구현 마지막 커밋은 `4437c36`이다. 마지막 전체 검사와 별도 사본 실행의 결과를 읽기 전에 작업 환경의 Windows 경로 설정이 바뀌었다. 원격에서 문서를 이어서 갱신했다. 다음 세션은 양쪽 파일과 SHA를 비교해 합치고 사용자의 변경을 보존한다.
- 우선 검증할 항목은 실시간 수집 성공과 실제 적격 공고의 누락률, 최종 전체 회귀, 깨끗한 사본 검사다. 팀명 반영 PDF 10쪽은 출력 확인, 영상은 완성 여부와 재생 시간 확인이 남았다. 공개·릴리스·최종 제출은 하지 않았다.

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
