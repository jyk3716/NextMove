# recruitment-kr v1.2.0

2026-12-19 KST에 공개 게시물 20건에서 자격과 예외가 드러나는 부분을 골랐다. 한 공고당 한 표본이며 모집 중인 기회 목록이 아니다. 과거 40건과 마감 회귀 3건의 제목·주소와 모집 주체·회차·직무를 대조했다. 기존 저장소의 제목·주소·첫 구절도 검색했다. 같은 플랫폼이나 기관의 별도 공고는 허용했다. 원문의 목록 기호와 줄바꿈을 정리했고 PDF에서 단어 중간에 끊긴 공백은 붙였다. 떨어진 발췌는 줄로 나눴다. C19는 학과 게시판에서 제목으로 찾는다.

[입력](notices.json)과 [채점표](expected.json)를 분리했다. 모델에는 발췌만 전달한다. [가상 프로필](profile.json)은 학교·졸업월을 비운 학부 재학생이다. [목록 및 해시](manifest.json)는 이전 평가 입력도 고정한다.

- 채점 단위는 공고별로 확인할 질문 범주다. 20건에 27개다. 거주지와 소속교가 대안이면 양쪽 정보를 모두 찾되 자격 판단에서 둘을 모두 요구하지 않는다. 같은 범주가 반복되어도 한 번만 센다.
- 일정은 참여할 시간, 경력은 취업 상태나 경력 기간, 경험은 기술·프로젝트 경험이다. 과목·과정 이수와 제작물은 별도로 센다. 학교는 소속 기관·권역, 거주는 개인 주소, 재참여는 과거 참가에 따른 제한이다. 단순 우대와 학적·학과·팀 규모는 여덟 범주에서 제외한다. C03은 범주가 없는 대조 사례다.
- `anchors`는 범주별 대표 근거, `qualifier`는 대안·예외 등의 한정 구절이다. 해당 표현이 인용 안에 있어도 논리 해석을 보장하지 않는다. `note`는 사람의 해석이다. `action`은 마감 전이고 관심 분야가 일치할 때 발췌만 보고 내린 보조 판단이다. 미확인 자격은 보류한다.
- 단일 검토자의 목적 표집이다. 전체 공고의 합격 자격, 다른 직군의 평균 성능이나 실시간 마감을 추정할 수 없다. 정정할 때는 버전을 올린다.

## 수집 출처

| ID | 공고 및 원문 | 게시처 | 진단 |
|---|---|---|---|
| C01 | [COMPASS 플랫폼 기반 의생명 데이터 분석 해커톤](https://linkareer.com/activity/164192) | 링커리어 | 제외 |
| C02 | [제11회 K-해커톤 1분과](https://linkareer.com/activity/132252) | 링커리어 | 예외 |
| C03 | [2026 차세대통신 X 융합 창업 아이디어 경진대회](https://linkareer.com/activity/362560) | 링커리어 | 제외 |
| C04 | [울산대학교 현직자와 함께하는 AI 현장실무 교육](https://linkareer.com/activity/371643) | 링커리어 | 제외 |
| C05 | [제23회 임베디드 소프트웨어 경진대회 자동차·모빌리티 부문](https://www.eswcontest.or.kr/competition/download.php?type=4th3#page=3) | 임베디드SW경진대회 | 조건부 |
| C06 | [2025 ICT 창업메이커톤](https://scm.kau.ac.kr/ko/program/38/view/2039) | 한국항공대학교 | 예외 |
| C07 | [삼성전자 반도체 연구소 산학과제 학부연구생](https://www.disu.ac.kr/community/notice?bbsidx=7845&md=v) | 차세대반도체 혁신융합대학 | 우대 |
| C08 | [2026년 상반기 OECD 인턴십 학부 모집](https://me.snu.ac.kr/%EA%B3%B5%ED%86%B5-%EA%B3%B5%EC%A7%80%EC%82%AC%ED%95%AD/document/20855/?mod=document&pageid=19&uid=21951) | 서울대학교 기계공학부 | 대안 |
| C09 | [블리자드 엔터테인먼트 코리아 인턴](https://yis.yonsei.ac.kr/stat/board/job.do?article.offset=950&articleLimit=10&articleNo=132970&mode=view) | 연세대학교 | 제외 |
| C10 | [비모소프트 서비스 기획자 전환형 인턴](https://linkareer.com/activity/273800) | 링커리어 | 예외 |
| C11 | [코멘토 2026년 로컬 AI 메이커스랩 4차수](https://linkareer.com/activity/370018) | 링커리어 | 예외 |
| C12 | [수원상공회의소 2026 미래내일 공공행정 일경험 4기](https://linkareer.com/activity/368361) | 링커리어 | 제외 |
| C13 | [차세대융합기술연구원 2026 G-SPEC 전문인력 양성 5회차](https://linkareer.com/activity/364576) | 링커리어 | 대안 |
| C14 | [2025 경기도 자치분권 청년 서포터즈](https://linkareer.com/activity/255138) | 링커리어 | 대안 |
| C15 | [영도구 2027년 동계 대학생 행정체험 연수사업](https://eminwon.yeongdo.go.kr/emwp/gov/mogaha/ntis/web/ofr/action/OfrAction.do?context=NTIS&homepage_pbs_yn=Y&jndinm=OfrNotAncmtEJB&method=selectOfrNotAncmt&methodnm=selectOfrNotAncmtRegst&not_ancmt_mgt_no=36833&subCheck=Y) | 부산광역시 영도구 | 제외 |
| C16 | [LLM Research Engineer (Pre-training)](https://careers.kakao.com/jobs/P-14559?company=KAKAO&page=1&part=TECHNOLOGY) | 카카오 영입 | 대안 |
| C17 | [카카오페이 서버 개발자 데이터 플랫폼](https://careers.kakao.com/jobs/S-4750?company=ALL&employeeType=0&page=1&part=TECHNOLOGY) | 카카오 영입 | 대안 |
| C18 | [카카오톡 톡딜 운영 업무 어시스턴트](https://careers.kakao.com/jobs/P-14561?company=KAKAO&employeeType=4&page=1&part=BUSINESS_SERVICES) | 카카오 영입 | 우대 |
| C19 | [첨단산업 인재양성 부트캠프 AI 자율시스템 트랙 추가 모집](https://ave.kau.ac.kr/pages/notice.php) | 한국항공대학교 AI자율주행시스템공학과 | 조건부 |
| C20 | [2025년 보건의료빅데이터 활용 창업경진대회 제품 및 서비스 개발 부문](https://design.smu.ac.kr/libinfo/community/sm_notice.do?articleNo=754959&attachNo=545317&mode=download#page=1) | 상명대학교 게시 공고문 | 조건부 |
