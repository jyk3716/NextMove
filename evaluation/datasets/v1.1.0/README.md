# recruitment-kr v1.1.0 · 지원 조건 확인

[공고와 출처](notices.json) · [정답](expected.json) · [가상 프로필](profile.json) · [해시](manifest.json) · [실험 일지](../../../docs/DEVELOPMENT_LOG.md)

**단위는 서로 다른 실제 모집 공고 20건에서 발췌한 지원 조건입니다.** [이전 표본](../v1.0.0/notices.json)과 [마감 검사](../../../tests/public_dates.json)의 공고 23건을 제외했습니다. 정규화한 공고명과 URL을 검사하고 모집 주체·사업·기수·직무도 대조했습니다. 별도 게시물로 모집한 다른 직무는 별개 공고로 봅니다. 같은 게시처나 기관이 일부 반복되며 모델 사전학습 자료와의 중복 여부는 알 수 없습니다.

2026년 12월 19일 KST에 기업 채용 페이지, 대학 게시판과 모집 첨부문서, 공공기관, 모집 플랫폼에서 한국어 공고를 목적 표집했습니다. 제목은 식별용으로 줄였고 `site`는 게시처입니다. 카카오 영입 3건은 자바스크립트 페이지의 검색 색인에 표시된 본문으로 대조했습니다. 원문은 향후 수정·삭제될 수 있습니다. 공고별 주소는 아래 표에 있습니다.

- 입력은 `source`만 사용합니다. 자격 문구를 짧게 발췌하고 공백·목록 기호·줄바꿈을 정리했습니다. 떨어진 문구는 줄로 구분했습니다. 조건의 적용 범위를 판단하는 데 필요한 우대 표제는 유지했습니다. 입력에 따라서는 실제 공고의 다른 자격 조건이 생략돼 있습니다. 현재 모집 정보 또는 공고 전체에 대한 추천에 사용할 수 없습니다.
- 고정한 8개 범주는 일정, 경력·취업 상태, 수업 이수, 기술·프로젝트 경험, 제작물 증빙, 소속 학교 범위, 거주지, 재참여입니다. 같은 범주가 반복돼도 공고당 한 번만 셉니다. 지원 마감, 혜택, 단순 우대, 전국 대학생의 일반 학적은 별도 질문에서 제외합니다. 여러 조건이 있으면 모두 기록했습니다.
- 정답은 단일 검토로 부여했습니다. `anchors`의 키는 확인할 범주이고 값은 인용의 내용 검토용 핵심 구절입니다. 키가 없는 4건도 채점에 포함합니다. 1개 7건, 2개 8건, 3개 1건으로 총 26개입니다. 핵심 구절 일치만으로 의미의 정확성을 보증할 수 없습니다.
- 보조 정책 검사는 재학생인 성인 국민이 모든 공고에 관심이 있고 학교·경력·거주·일정 등 추가 정보는 미확인이라는 가정입니다. 범주 밖 조건은 충족한다고 봅니다. `other`를 공통 관심 분야로 사용합니다. 가상 시각 2026-12-19 09시와 가상 마감 2026-12-26 18시(KST)를 일괄 적용합니다. 실제 모집일 평가에는 쓰지 않습니다. 기대 행동은 미확인 필수 조건이 있으면 DEFER, 없으면 RECOMMEND입니다.
- 미사용 표본에서의 첫 검사입니다. 결과를 보고 수정한 엔진의 성능을 다시 검증할 때는 회귀용으로 사용하세요. 원문·정답은 덮어쓰지 않습니다.

| ID | 공고 | 게시처 |
| --- | --- | --- |
| H01 | 2025 K-HTML 해커톤 | [경희대학교](https://swedu.khu.ac.kr/bbs/board.php?bo_table=07_01&page=44&sod=asc&sop=and&sst=wr_datetime&wr_id=2464) |
| H02 | 2025 제12회 세종대학교 SW·AI 해커톤 | [세종대학교](https://sw.sejong.ac.kr/sw/notice.do?articleNo=3438&attachNo=3417&mode=download) |
| H03 | 2025 제3회 KISIA 정보보호 개발자 해커톤 | [상명대학교 공과대학](https://smcu.smu.ac.kr/ceng/community/notice.do?article.offset=130&articleLimit=10&articleNo=757792&mode=view) |
| H04 | 2026 POSTECH OIBC Big Data Challenge | [UNIST 산업공학과](https://ie.unist.ac.kr/ie/community/news.do?articleNo=307606&mode=view) |
| H05 | 제4회 인공지능 온라인 경진대회 | [서울사이버대학교](https://www.iscu.ac.kr/05_campuslife/01_01_notice_view.asp?Board_Id=302&Page=813&PageSize=10&SeqNo=781330) |
| H06 | 2025 여성가족부 AI·데이터 융복합 아이디어 및 분석활용 공모전 | [건양대학교](https://pharm.konyang.ac.kr/cop/bbs/BBSMSTR_000000002131/selectBoardArticle.do?kind=&mno=sitemap_02&nttId=272856&pageIndex=3&searchCnd=&searchWrd=) |
| H07 | 2025 AI 라이프 솔루션 챌린지 | [서울대학교 컴퓨터공학부](https://cse.snu.ac.kr/ko/community/notice/24477) |
| H08 | 카카오모빌리티 내비 서비스 백엔드 개발자 | [카카오 영입](https://careers.kakao.com/jobs/S-4752) |
| H09 | 카카오스타일 물류 시스템 백엔드 개발자 | [카카오 영입](https://careers.kakao.com/jobs/S-4784) |
| H10 | 카카오모빌리티 공간정보 시스템 백엔드 개발자 | [카카오 영입](https://careers.kakao.com/jobs/S-4757) |
| H11 | LG경영개발원 Computer Vision Data Engineer Internship | [링커리어](https://linkareer.com/activity/256459) |
| H12 | 네이버클라우드 사용자 맞춤형 학습 에이전트 개발 인턴 | [링커리어](https://linkareer.com/activity/226005) |
| H13 | 그로들 프론트엔드 개발자 인턴 | [링커리어](https://linkareer.com/activity/260703) |
| H14 | 포티투닷 2025 하반기 LLM 채용 연계형 인턴십 | [링커리어](https://linkareer.com/activity/260603) |
| H15 | 동영상지능연구실 학부연구원 모집 | [경북대학교 컴퓨터학부](https://cse.knu.ac.kr/bbs/board.php?bo_table=sub6_3_a&wr_id=276) |
| H16 | 2026 상반기 도제식 학부연구생 · XR 영상과 인터랙션 품질 평가 | [한림대학교 SW중심대학사업단](https://www.hallym.ac.kr/bbs/hlsw/335/227916/download.do) · [모집 안내](https://www.hallym.ac.kr/bbs/hlsw/335/383687/artclView.do) |
| H17 | 2025 시민대상 AI 데이터 실무역량 강화 교육 | [광양시](https://gwangyang.go.kr/boardDownload.es?bid=0175&list_no=189061&seq=1) |
| H18 | 알고 있으면 유용한 엑셀 실무 2기 | [고용24](https://www.work24.go.kr/wk/v/b/1000/youngGrowPgmDetail.do?paramKey1=CSPP81332601304001) |
| H19 | 2025 동계 산학연계 국내 인턴십·현장실습 | [전남대학교 SW중심대학사업단](https://swintern.jnu.ac.kr/main/jnu?bwrite_id=V2817L6v8qIc&do=view&gc=605XOAS&page=1) |
| H20 | 새싹 광진캠퍼스 AI 프로덕트 디자이너 양성과정 | [인사이드아웃](https://insideout.or.kr/project/sesac-aiproductdesign) |
