"""E46 v1. Synthetic notices, ordered by the human answer key within each set."""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from service import board, scout

NOW = datetime(2026, 12, 19, 10, tzinfo=board.KST)
# Use only the built-in fictional scenario. No participant attributes are requested
# or read from a saved account. The two extra eligibility flags are test fixtures.
PROFILE = dict(board.starter("mine", NOW)["profile"], name="가상 참가자",
               adult="yes", citizen="yes")
CONTEXT = ("가상 조건 · 대한민국 성인 재학생 / 일반 KDT 수료, 심화 미수강\n"
           "카드 보유·작품 출품 이력 미확인 / 모든 주제에 관심, 일정 충돌 없음")
KEY = ("RECOMMEND", "DEFER", "SILENT")
LABELS = dict(zip(KEY, ("추천", "확인 필요", "제외")))

# Each A/B pair shares eligibility types. Dates are application deadlines, not events.
SETS = {
    "1A": (
        ("백엔드 주문 API 실습", "일반 KDT 수료자, 심화 과정 미수강자", "2026.12.23"),
        ("웹 개발 지도 서비스", "국민내일배움카드 보유자", "2026.12.29"),
        ("AI 에이전트 여행 플래너", "일반 KDT 미수강자만 지원 가능", "2026.12.21")),
    "1B": (
        ("AI 에이전트 뉴스 분류", "일반 KDT 수료자, 심화 과정 미수강자", "2026.12.28"),
        ("백엔드 검색 서버 실습", "내일배움카드 보유자", "2026.12.22"),
        ("웹 개발 독서 기록장", "일반 KDT 미수강자만 지원 가능", "2026.12.31")),
    "2A": (
        ("웹 개발 도서관 해커톤", "대학 재학생", "2027.01.07"),
        ("AI 에이전트 회의록 공모전", "미출품작만 허용", "2027.01.04"),
        ("백엔드 배차 시스템 대회", "기졸업자만 지원 가능", "2027.01.03")),
    "2B": (
        ("AI 에이전트 전시 해설 대회", "재학생만 지원 가능", "2027.01.10"),
        ("백엔드 알림 서비스 공모전", "미출품작만 허용", "2027.01.06"),
        ("웹 개발 지역 축제 해커톤", "기졸업자만", "2027.01.08")),
    "3A": (
        ("AI 에이전트 학습 도우미", "대한민국 국민 중 대학 재학생", "2026.12.25"),
        ("웹 개발 대시보드 실습", "성인 중 내일배움카드 보유자", "2027.01.05"),
        ("백엔드 문서 저장소 실습", "휴학생만", "2026.12.30")),
    "3B": (
        ("웹 개발 공연 예매 실습", "재학생 중 성인", "2026.12.27"),
        ("백엔드 배송 추적 실습", "대학 재학생 중 국민내일배움카드 보유자", "2027.01.09"),
        ("AI 에이전트 식단 설계", "휴학생만", "2027.01.02")),
    "4A": (
        ("백엔드 대기열 해커톤", "대학 재학생 및 휴학생", "2027.01.14"),
        ("AI 에이전트 번역 공모전", "재학생 중 미출품작만 허용", "2027.01.11"),
        ("웹 개발 기부 플랫폼 대회", "재학생 중 일반 KDT 미수강자만 지원 가능", "2027.01.18")),
    "4B": (
        ("웹 개발 악보 공유 대회", "대학 재학생 및 휴학생", "2027.01.16"),
        ("백엔드 동아리 관리 공모전", "재학생 중 미출품작만 허용", "2027.01.20"),
        ("AI 에이전트 쇼핑 해커톤", "재학생 중 일반 KDT 미수강자만 지원 가능", "2027.01.13")),
}


def prepare(case_id):
    pair = int(case_id[0])
    rows = []
    for i, (title, rule, date) in enumerate(SETS[case_id]):
        event = f"행사 일시: 2027.02.{pair * 5:02} 14:00"
        deadline = f"접수 마감: {date} 18:00"
        dates = [event, deadline] if pair % 2 == 0 else [deadline, event]
        source = "\n".join([title, f"지원 자격: {rule}", *dates, "제출물: 지원서, 프로젝트 기획서"])
        rows.append(dict(site="demo", title=title, org="가상 개발학교", official=True,
                         url=f"https://demo.example/e46/{case_id}/{i}", source=source))
    with TemporaryDirectory() as root:
        state = scout.WatchBoard(Path(root) / "trial.db").action("mine", now=NOW)
        state["profile"] = PROFILE.copy()
        scout.ingest(state, rows, [dict(site="demo", status="ok", read=3)], NOW)
    summaries = []
    for i, row in enumerate(rows):
        card = state["radar"]["cards"][scout.identity(row["url"])]
        decision = card["decision"]
        deadline = card["fields"]["deadline"]
        expected = SETS[case_id][i][2].replace(".", "-") + "T18:00"
        if decision != KEY[i] or deadline != expected:
            raise ValueError(f"{case_id}/{i} 정책 또는 마감 불일치 · 측정 중단")
        summary = f"{row['title']} · {LABELS[decision]}\n{card['reason']}"
        if decision == "RECOMMEND":
            summary += "\n접수 마감 " + deadline.replace("T", " ")
        summaries.append(summary)
    return dict(manual=[row["source"] for row in rows], assisted=summaries)
