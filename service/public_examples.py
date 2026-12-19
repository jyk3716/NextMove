"""Public schedule excerpts for offline replay. No inferred eligibility or exact-time defaults."""
from service.sources import SITES, detail_url


def examples():
    rows = [
        ("af", "/ko/competitions/9332", "AI Co-Scientist Challenge Korea 2027 · Track 1",
         "참가 접수\n2026.12.11 13:00 ~ 2027.01.07 18:00\n대회 기간\n2026.12.11 13:00 ~ 2027.02.22 18:00"),
        ("af", "/ko/competitions/9326", "2026 LangChain Personal Agent Hackathon",
         "참가 접수\n2026.12.01 23:17 ~ 2026.12.21 20:00\n대회 기간\n2026.12.07 20:00 ~ 2026.12.21 20:00"),
        ("af", "/ko/competitions/9323", "Be My Agent [선착 마감으로 인한 조기 종료]",
         "참가 접수\n2026.11.27 14:00 ~ 2026.12.01 21:00\n대회 기간\n2026.11.27 14:00 ~ 2026.12.23 18:00"),
        ("khu", "?bo_table=07_01&wr_id=2617", "경희대 미래기술학교 로블록스 크리에이터 양성 과정",
         "신청 마감: 2026. 12. 4.(금) 18:00"),
        ("dku", "?_dku_bbs_web_BbsPortlet_bbsMessageId=186862", "단국대 EasyThon",
         "행사 일시: 2026년 11월 14일 (토) 09:00 ~ 21:30"),
    ]
    return [dict(site=site, url=detail_url(site, route), title=title, source=text,
                 official=True, org=SITES[site][0], truncated=True)
            for site, route, title, text in rows]
