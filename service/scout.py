"""Persistent discovery inbox. HTTP reads never hold the SQLite write transaction."""
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
import re
import sqlite3
import threading
from urllib.parse import parse_qsl, urlencode, urlsplit

from service import agent, board, briefing, context_review, domains, linked, notice, public_examples, sources, time_agent, topic_agent, visual_review
from service.url_input import same_url
from nextmove import policy

# Both validators use the same request-local catalog. Concurrent legacy
# extraction and offline replay retain the original five-key schema.
board.TOPICS = policy.TOPICS = domains.Vocabulary(policy.TOPICS)

CAMPUS = {"dku": ("단국", "죽전|천안"), "khu": ("경희", "서울|국제"),
          "daegu": ("대구", "경산|대명동"), "koreatech": ("한국기술교육", "천안|제1|제2")}

# One school can have several boards. The first key identifies the school.
BOARDS = {"dku": sources.DANKOOK}
CAMPUS_BOARDS = set(CAMPUS) | {site for group in BOARDS.values() for site in group}


def campus_site(school):
    name = re.sub(r"\s+", "", school or "").lower()
    if name in ("한기대", "코리아텍"):
        return "koreatech"
    for key, (name_ko, locations) in CAMPUS.items():
        campus = rf"(?:{locations})(?:캠퍼스|캠)?"
        if (name == key and key != "daegu") or re.fullmatch(rf"{name_ko}대(?:학교)?(?:{campus}|\({campus}\))?", name):
            return key
    return ""


def source_selection(sites, follow, campus):
    if not follow:
        return sorted(set(sites))
    return sorted((set(sites) - CAMPUS_BOARDS) | set(BOARDS.get(campus, (campus,) if campus else ())))


def sync_sources(radar, profile):
    """Keep legacy custom selections. Only the original all-sites default follows automatically."""
    follow = radar.setdefault("followSchool", set(radar["sites"]) in (
        set(sources.SITES), set(sources.LEGACY_SITES), set(sources.FIRST_SIX)))
    radar["campusSite"] = campus_site(profile.get("school"))
    sites = source_selection(radar["sites"], follow, radar["campusSite"])
    if set(sites) == set(radar["sites"]):
        return False
    radar.update(sites=sites, last="", alerts=0, failed=False,
                 reports=[r for r in radar["reports"] if r["site"] in sites])
    if not sites:
        radar["enabled"] = False
    return True


def identity(url):
    p = urlsplit(url)
    args = sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                  if not k.lower().startswith("utm_") and k.lower() not in ("fbclid", "gclid"))
    route = p.netloc.lower() + p.path.rstrip("/") + "?" + urlencode(args)
    return hashlib.sha256(route.encode()).hexdigest()[:24]


def initial():
    return dict(cards={}, history=[], reports=[], enabled=False, interval=6,
                sites=list(sources.SITES), last="", feedback={}, busyDays=[], alerts=0, autoReview=False)


def scenario(now, step):
    """Fictional public pages. Same extraction and policy as collected notices."""
    board.ensure(step in ("start", "repeat", "earlier", "lost"), "예시 단계를 확인하세요.")
    result = []
    for i, (title, rule) in enumerate([
        ("일반 KDT", "일반 KDT 미수강자만 지원 가능"),
        ("내일배움카드 교육", "내일배움카드 보유자"),
        ("KDT 심화 과정", "기졸업자만" if step == "lost" else "일반 KDT 수료자, 심화 과정 미수강자"),
    ]):
        days = 3 if i == 2 and step in ("earlier", "lost") else 7
        deadline = (now + timedelta(days=days)).strftime("%Y.%m.%d")
        activity = (now + timedelta(days=21)).strftime("%Y.%m.%d")
        heading = "AI 에이전트 프로젝트 · " + title
        result.append(dict(site="demo", title=heading, url=f"https://demo.example/program/{i}",
                           org="가상 개발학교", official=True, source=(
                               f"{heading}\n지원 자격: {rule}\n접수 마감: {deadline} 18:00\n"
                               f"행사 일시: {activity} 14:00\n제출물: 지원서, 프로젝트 기획서")))
    return result


def differences(old, card):
    if not old:
        return ["처음 발견"]
    changes = []
    before, after = old["fields"], card["fields"]
    if old.get("registrationStart") != card.get("registrationStart"):
        changes.append("접수 시작 " + (old.get("registrationStart") or "미확인") + " → " +
                       (card.get("registrationStart") or "미확인"))
    if old.get("until") != card.get("until"):
        changes.append("접수 마감일 " + (old.get("until") or "미확인") + " → " + (card.get("until") or "미확인"))
    if before["deadline"] != after["deadline"]:
        changes.append("접수 마감 " + (before["deadline"] or "미확인") + " → " + (after["deadline"] or "미확인"))
    if old["closed"] != card["closed"]:
        changes.append("조기 종료" if card["closed"] else "접수 재개")
    if old["activity"] != card["activity"]:
        changes.append("행사 일정 변경")
    if old["eligibility"] != card["eligibility"] or before["rules"] != after["rules"]:
        changes.append("지원 자격 변경")
    if before["docs"] != after["docs"]:
        changes.append("준비물 변경")
    return changes or ["조건 변경"]


def event_days(card):
    days = set()
    for line in card["activity"]:
        if re.search(r"(?:종료일|대회\s*기간)", line):
            continue
        dates = re.findall(r"(20\d\d)[./년-]\s*(\d{1,2})[./월-]\s*(\d{1,2})", line)
        if re.search(r"교육\s*기간|활동\s*기간|근무\s*기간|행사\s*기간", line) and len(dates) == 2:
            try:
                start, end = [datetime(*map(int, parts)).date() for parts in dates]
                if 0 < (end - start).days <= 365:
                    days.update((start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1))
            except ValueError:
                pass
        for year, month, day in dates:
            days.add(f"{year}-{int(month):02}-{int(day):02}")
    return days


def rank(radar, card):
    f = card["fields"]
    score = sum((1 if pref == "more" else -1)
                for key, pref in radar["feedback"].items() if pref in ("more", "less")
                and set(f["topics"]) & set(radar["cards"][key]["fields"]["topics"]))
    practical = bool(re.search("프로젝트|해커톤|실습|개발대회|인턴", f["title"] + "\n" + f["source"]))
    card.update(weight=score, practical=practical, feedback=radar["feedback"].get(card["key"], ""))
    if card["feedback"] == "hide":
        card["unread"] = False


@domains.live_topics()
def preview(s, fields, now):
    scratch = dict(items=[], logs=[], profile=s["profile"])
    board.mutate(scratch, "save", fields, now, "mine")
    return scratch["items"][0]


def stop_item(s, item, now, reason):
    if item["artifact"]:
        board.log(s, item, "기존 제안과 앱 일정 무효화 · " + reason, now)
    item.pop("answers", None)
    item.update(artifact=None, ai=None, approval="none", stamp=board.token(),
                updated=now.isoformat(), decision="RETRACT", reason="LOST_ELIGIBILITY",
                message=reason, rules=["other_unknown"], checks={"other_unknown": "미확인"})


def conflicts(card, dates):
    return sorted(event_days(card).intersection(dates) |
                  {d for d in dates if d[:7] in card.get("months", [])})


@domains.live_topics()
def evaluate(s, card, now, changed=False, profile=False):
    radar = s["radar"]
    f = card["fields"]
    items = s["items"]
    item = next((v for v in items if v["id"] == card.get("item")), None)
    if not item:
        item = next((v for v in items if same_url(v["url"], card["url"])
                     or (v["title"], v["org"]) == (f["title"], f["org"])), None)
        if item:
            card.update(item=item["id"], manual=True)
    active = card.get("decision") in board.ACTIVE
    hidden = radar["feedback"].get(card["key"]) == "hide"
    clash = conflicts(card, radar["busyDays"])
    if card.get("months") or card.get("condition") in ("solo_prototype", "domestic_developer"):
        f["attendance"] = card.get("answer", "unknown")
    before_open = card.get("startsAt", card.get("opens", "")) > now.isoformat()[:16]
    card["waitingForStart"] = before_open and not card["closed"] and not card.get("manual")
    card["conflict"] = clash
    if domains.administrative(card["title"], f["source"]) and not item:
        action, why = "SILENT", "행정·학사 안내예요."
    elif item and item["applied"]:
        action, why = "SILENT", "이미 지원한 공고예요."
    elif item and card.get("manual"):
        if changed:
            card["review"] = True
            if item["artifact"]:
                stop_item(s, item, now, "원문이 변경됐어요. 직접 입력한 값과 비교해 주세요.")
        action, why = ("DEFER", "직접 관리하는 공고예요. 변경된 원문을 확인하세요.") if card.get("review") else (
            "SILENT", "이미 보드에서 관리하고 있어요.")
    elif hidden and not item:
        action, why = "SILENT", "직접 숨긴 공고예요."
    elif card["closed"] or not f["deadline"] or not card["official"] or clash or before_open or card.get("poster"):
        if card["closed"]:
            action, why = "SILENT", "원문에 접수 종료·정원 마감·취소가 표시됐어요."
        elif clash:
            action, why = "DEFER", "참석 불가일과 행사 날짜가 겹쳐요. " + ", ".join(clash)
        elif before_open:
            action, why = "SILENT", "접수 시작 전이에요."
        elif card.get("poster") or card.get("inviteOnly"):
            action, why = "DEFER", card["flags"][0]
        elif card.get("until") and card["official"] and card.get("verified"):
            action, why = linked.day_decision(card, s["profile"], now,
                                              domestic_campus=bool(campus_site(s["profile"].get("school"))))
        elif card.get("accessNote"):
            action, why = "DEFER", card["accessNote"]
        elif not set(f["topics"]) & set(s["profile"]["goals"]):
            action, why = "SILENT", "관심 분야와 일치하지 않아요."
        else:
            action, why = "DEFER", " · ".join(card["flags"]) or "공식 접수 마감을 확인하세요."
        if item and item["artifact"]:
            stop_item(s, item, now, why)
            card["paused"] = True
    else:
        try:
            if not item or changed or profile or card.get("paused"):
                sample = preview(s, f, now)
                if item:
                    old = deepcopy(item)
                    item.update(board.validate(f))
                    item.pop("answers", None)
                    # A changed activity may not affect the policy's original fingerprint.
                    board.evaluate(s, item, now, old if board.build(old) != board.build(item) else None)
                    if old["approval"] in ("cancelled", "rejected") and item["artifact"]:
                        item["approval"] = old["approval"]
                    card.pop("paused", None)
                elif sample["decision"] in board.ACTIVE and not hidden:
                    card["item"] = board.mutate(s, "save", f, now, "mine")
                    item = board.find(s, card["item"])
                    if card.pop("saved", False):
                        item["saved"] = True
            result = item or sample
            action, why = result["decision"], result["message"]
            if card.get("condition") in ("solo_prototype", "domestic_developer") and action == "DEFER":
                why = card["question"]
            if card.get("months") and action == "RECOMMEND":
                why = "학부 재학·졸업 예정월과 확인한 인턴십 일정이 맞아요. AI 에이전트와 언어 모델 연구 과정이에요."
            if card.get("months") and action == "DEFER":
                reasons = []
                if result["checks"].get("graduation_range") == "미확인":
                    reasons.append("내 조건에서 학부 졸업 예정월을 확인하세요.")
                if f["attendance"] == "unknown":
                    reasons.append(card["question"])
                why = " ".join(reasons) or why
            if action == "DEFER" and card["flags"]:
                why = " · ".join(card["flags"])
        except board.Bad:
            action, why = "DEFER", "원문의 자격·마감 형식을 직접 확인하세요."
            if item and item["artifact"]:
                stop_item(s, item, now, why)
                card["paused"] = True
    if action in board.ACTIVE and active and changed:
        action = "UPDATE"
    if active and action not in board.ACTIVE and not (item and item["applied"]):
        action = "RETRACT"
    alert = (not hidden and not (item and item["approval"] in ("rejected", "cancelled"))
             and ((action in board.ACTIVE and (not active or changed)) or (active and action == "RETRACT")))
    if alert:
        card.update(unread=True, notified=now.isoformat())
        if radar.get("inScan"):
            radar["alerts"] += 1
        radar["history"].insert(0, dict(time=now.isoformat(), key=card["key"], title=f["title"],
                                         decision=action, reason=why, changes=card["changes"],
                                         event=item["event"]["id"] if item else None,
                                         approval=item["approval"] if item else "none"))
        del radar["history"][100:]
    elif action == "SILENT" or hidden or (item and item["approval"] in ("approved", "rejected", "cancelled")):
        card["unread"] = False
    card.update(decision=action, reason=why)
    rank(radar, card)


def due_sites(radar, now):
    """Old boards have one timestamp. New reports have independent retry clocks."""
    previous = {r["site"]: r for r in radar["reports"]}
    due = []
    for site in radar["sites"]:
        report = previous.get(site, {})
        last = report.get("attempt", radar["last"])
        if not last or (report.get("error") == "gaierror" and "attempt" not in report):
            due.append(site)
            continue
        due_at = datetime.fromisoformat(last) + timedelta(hours=radar["interval"])
        if report.get("retry"):
            due_at = min(due_at, datetime.fromisoformat(report["retry"]))
        if due_at <= now:
            due.append(site)
    return due


def record_attempt(radar, reports, now):
    previous = {r["site"]: r for r in radar["reports"]}
    for report in reports:
        site = report["site"]
        old = previous.get(site, {})
        report["attempt"] = now.isoformat()
        report["lastRead"] = old.get("lastRead", "")
        if report.get("read"):
            report["lastRead"] = now.isoformat()
        issues = report.get("issues", [])
        if report.get("status") == "error" and issues and all(
                i["kind"] in ("dns", "timeout", "network") for i in issues):
            failures = min(4, old.get("consecutive", 0) + 1)
            minutes = (5, 15, 30, 60)[failures - 1]
            report.update(consecutive=failures, retry=(now + timedelta(minutes=minutes)).isoformat())
        previous[site] = report
    radar["reports"] = [previous[site] for site in radar["sites"] if site in previous]
    radar.update(last=now.isoformat(), failed=bool(reports) and all(r.get("status") == "error" for r in reports))


def ingest(s, records, reports, now):
    radar = s["radar"]
    radar.update(alerts=0, inScan=True)
    seen = set()
    for report in reports:
        if report.get("site") != "dev":
            continue
        for url, months in report.pop("monthRepairs", {}).items():
            old = radar["cards"].get(identity(url))
            if (not old or old["site"] != "dev" or old["url"] != url
                    or old.get("listingMonth") or old.get("manual")):
                continue
            if len(months) == 1:
                old["listingMonth"] = months[0]
                old.pop("ambiguousMonth", None)
            else:
                old["ambiguousMonth"] = True
    unavailable = {issue.get("host"): issue for report in reports for issue in report.get("issues", [])
                   if issue.get("redirect") or issue.get("code") == 429}
    for row in sorted(records, key=lambda x: not x["official"]):
        key = identity(row["url"])
        old = radar["cards"].get(key)
        if key in seen:
            continue
        if (old and old.get("organizerRead") and not row.get("organizerRead")
                and old["organizerUrl"] == row.get("organizerUrl")
                and old["title"] == row["title"]
                and old["fields"]["source"].partition("\n[주최 측 공식 안내]\n")[0] == row["source"]):
            # A transient failure must not replace a verified text with poster OCR.
            old["organizerStale"] = True
            continue
        if old and old["official"] and not row["official"]:
            continue
        seen.add(key)
        try:
            extracted = notice.extract(row)
            for name in ("truncated", "applicationProof", "applicationUrl", "ambiguousMonth",
                         "organizerUrl", "organizerRead", "originalPoster"):
                if row.get(name):
                    extracted[name] = row[name]
            if row.get("links"):
                extracted = linked.inspect(row, extracted)
            if not row["official"] and row["site"] == "dev":
                issue = unavailable.get(urlsplit(row["url"]).hostname)
                if issue and issue.get("redirect"):
                    extracted["accessNote"] = "수집 정책이 다른 주소로 이동해 원문 조회를 멈췄어요. 주최 측에서 직접 확인하세요."
                elif issue:
                    extracted["accessNote"] = "주최 측이 요청을 제한했어요. 대기 시간이 지난 뒤 다음 탐색에서 다시 확인하세요."
            if row.get("dynamic"):
                extracted["dynamic"] = True
            if row.get("ocr") or (row.get("poster") and row.get("posterHash")):
                text = row["ocr"]
                extracted.update(poster=row["poster"],
                                 version=hashlib.sha256((extracted["version"] + (text or row["posterHash"])).encode()).hexdigest())
                if row.get("posterHash"):
                    extracted["posterHash"] = row["posterHash"]
                    if old and old.get("posterHash") == row["posterHash"] and old.get("vision"):
                        extracted["vision"] = old["vision"]
                extracted["posterLines"] = [l[:160] for l in text.splitlines() if re.search(
                    r"모집|자격|대상|접수|신청|마감|일시|기간|학점|재학|휴학|수강|20\d\d[.년]|\d[./]\d.+[~∼]", l)][:8]
                extracted["flags"] = ["포스터 인식 결과 · 자격과 마감 원문 확인 필요"]
                extracted["fields"]["source"] = (row["source"] + "\n[포스터 OCR · 확인 필요]\n" + text).strip()
                if not text:
                    extracted.update(ocrFailed=True, flags=["포스터 글자를 읽지 못했어요. 원본을 확인하세요."])
                    extracted["fields"]["source"] = row["source"]
        except (ValueError, KeyError, TypeError, OverflowError):
            for report in reports:
                if report["site"] == row["site"]:
                    report.update(status="partial", failures=report.get("failures", 0) + 1)
                    report.setdefault("issues", []).append(sources.problem(ValueError(), "extract", row["url"]))
            continue
        retained = {k: v for k, v in (old or {}).items() if k in (
            "item", "manual", "review", "paused", "changes", "previous", "unread", "notified", "saved",
            "decision", "reason", "feedback", "weight", "practical", "conflict", "expired", "answer")}
        card = dict(retained, **extracted, key=key, site=row["site"], official=row["official"],
                    title=row["title"], url=row["url"], checked=now.isoformat())
        if not (card.get("opens") or card.get("startsAt")):
            set_registration_start(card)
        if old and "registrationStart" not in old and not (old.get("opens") or old.get("startsAt")):
            set_registration_start(old)
        changed = bool(old and (old["version"] != card["version"] or
                               (old.get("registrationStart") or "") != card.get("registrationStart", "")))
        if old and old.get("timeReview") and old["timeReview"]["source"] == time_agent.source_id(card):
            card["timeReview"] = old["timeReview"]
        if old and old.get("topicReview") and old["topicReview"]["source"] == topic_agent.source_id(card):
            topic_agent.apply(card, old["topicReview"])
        elif old and old.get("topicReview"):
            changed = True
        if row.get("listingMonth"):
            card["listingMonth"] = row["listingMonth"]
        elif old and old.get("listingMonth") and row.get("listing") and old.get("listing") == row["listing"]:
            card["listingMonth"] = old["listingMonth"]
        if old and not changed:
            for k in ("prepTrack", "prepStamp", "prepPlan"):
                if k in old:
                    card[k] = old[k]
        if (old and not changed and old.get("prepDone")
                and old["prepDone"]["token"] == briefing.describe(card, s["profile"], now)["token"]):
            card["prepDone"] = old["prepDone"]
        if changed and (old.get("question") != card.get("question") or old["eligibility"] != card["eligibility"]):
            card.pop("answer", None)
        if card.get("months") or card.get("condition") in ("solo_prototype", "domestic_developer"):
            card["fields"]["attendance"] = card.get("answer", "unknown")
        if not old or changed:
            card.pop("expired", None)
            card["changes"] = differences(old, card)
            if old:
                card["previous"] = {k: old[k] for k in ("activity", "eligibility", "proof", "checked")}
        radar["cards"][key] = card
        start = card.get("startsAt", card.get("opens", ""))
        new_day = False
        if card.get("until"):
            day = linked.registration_date(card, now)
            card.update(date_check=day, expired=day > card["until"])
            new_day = old and old.get("date_check") != day
        if (not old or changed or new_day or (start and not card.get("manual")
                and bool(old.get("waitingForStart")) != (start > now.isoformat()[:16]))):
            evaluate(s, card, now, changed)
        elif old.get("waitingForStart") and not card.get("manual"):
            card["waitingForStart"] = True
    radar.pop("inScan", None)
    record_attempt(radar, reports, now)
    if radar["failed"]:
        board.log(s, {}, f"자동 탐색 실패 · 이번에 시도한 출처 {len(reports)}곳을 읽지 못함", now)
    else:
        board.log(s, {}, f"자동 탐색 · 원문과 목록 {len(seen)}건 · 새 알림 {radar['alerts']}건", now)


def set_registration_start(card):
    card["registrationStart"] = start = briefing.registration_start(card)
    if start:
        card["opens"] = start[:10]
        if len(start) > 10:
            card["startsAt"] = start


class WatchBoard(board.Board):
    def __init__(self, path, collector=sources.collect):
        super().__init__(path)
        self.lock = threading.RLock()
        self.scanning = threading.Lock()
        self.collector = collector
        self.wake = threading.Event()

    def action(self, space, op="state", data=None, rev=None, now=None):
        if op == "time_review":
            board.ensure(space == "mine", "내 공고에서 사용할 수 있어요.")
            state = self.action(space, now=now)
            if state["rev"] != rev:
                raise board.Conflict("공고가 변경됐어요. 다시 확인하세요.")
            card = self.time_candidate(state, data["key"], now or board.clock())
            quote = time_agent.review(card)
            return self.action(space, "time_result", dict(key=card["key"], source=time_agent.source_id(card),
                                                         quote=quote), rev, now)
        if op == "topic_review":
            board.ensure(space == "mine", "내 공고에서 사용할 수 있어요.")
            state = self.action(space, now=now)
            if state["rev"] != rev:
                raise board.Conflict("공고가 변경됐어요. 다시 확인하세요.")
            return self.review_topic(state, data["key"], now)
        if op == "scan":
            board.ensure(space == "mine", "예시에서는 가상 공고만 사용해요.")
            return self.scan(now)
        with self.lock, domains.live_topics():
            return self._action(space, op, data or {}, rev, now or board.clock())

    def _action(self, space, op, data, rev, now):
        # The frozen board checks exact URLs in its transaction. Check aliases
        # under the same service lock, preserving revision conflicts across tabs.
        if op == "save" and data.get("url"):
            current = super().action(space, now=now)
            if current["rev"] == rev:
                url = board.txt(data["url"], 1500)
                board.ensure(not any(a["id"] != data.get("id") and same_url(a["url"], url)
                                     for a in current["items"]),
                             "이미 등록한 공고예요. 해당 항목에서 수정해 주세요.")
        custom = op in ("scenario", "settings", "feedback", "read", "collected", "confirm_condition", "bookmark",
                        "vision_result", "accept_plan", "clear_plan", "watch_check", "watch_track", "topic_result", "set_topic", "time_result")
        base = super().action(space, "state" if custom else op, data, rev, now)
        if not custom and "radar" not in base and (space != "mine" or op == "reset"):
            return base
        if custom and op not in ("collected", "vision_result") and base["rev"] != rev:
            raise board.Conflict("탐색 결과가 변경됐어요. 다시 확인하세요.")
        s = {k: v for k, v in base.items() if k not in ("space", "now", "focus")}
        existing = "radar" in s
        radar = s.setdefault("radar", initial())
        changed_sources = space == "mine" and sync_sources(radar, s["profile"])
        cards = radar["cards"]
        modified = custom or op != "state" or (changed_sources and existing)
        if op == "reset":
            s.pop("radar")
        elif op == "time_result":
            card = self.time_candidate(s, data["key"], now)
            board.ensure(space == "mine" and data["source"] == time_agent.source_id(card)
                         and (data["quote"] == "" or data["quote"] in time_agent.evidence(card)),
                         "공고가 바뀌어 마감 검토를 반영하지 않았어요.")
            card["timeReview"] = dict(source=data["source"], quote=data["quote"])
        elif op == "set_topic":
            card = cards.get(data["key"])
            topic = data.get("topic")
            board.ensure(space == "mine" and card and card["site"] in radar["sites"]
                         and topic_agent.editable(card) and not briefing.describe(card, s["profile"], now)["ended"]
                         and isinstance(topic, str) and (topic == "other" or topic in domains.LABELS),
                         "공고와 분야를 다시 확인하세요.")
            topic_agent.apply(card, dict(topic=topic, quote="", manual=True))
            evaluate(s, card, now, profile=True)
        elif op == "topic_result":
            card = cards.get(data["key"])
            board.ensure(card and card["site"] in radar["sites"] and topic_agent.possible(card)
                         and topic_agent.source_id(card) == data["source"]
                         and not briefing.describe(card, s["profile"], now)["ended"],
                         "모집 상태가 변경돼 분류를 적용하지 않았어요.")
            topic_agent.apply(card, data["result"])
            evaluate(s, card, now, profile=True)
        elif op == "watch_track":
            from service.readiness import TRACK
            card = cards.get(data["key"])
            board.ensure(card and not card.get("manual") and card["site"] in radar["sites"], "현재 공고를 확인하세요.")
            brief = briefing.describe(card, s["profile"], now)
            board.ensure(brief["trackChoice"] and not brief["ended"] and brief["token"] == data["token"]
                         and data["track"] in ("idea", "product", ""), "참가 부문과 공고를 확인하세요.")
            completed = {brief["tasks"][i]["label"] for i in brief["done"]}
            card["prepTrack"] = data["track"]
            card.pop("prepPlan", None)
            card.pop("prepStamp", None)
            new = briefing.describe(card, s["profile"], now)
            if data["track"]:
                completed.add(TRACK)
            else:
                completed.discard(TRACK)
            card["prepDone"] = dict(token=new["token"], indices=[
                i for i, t in enumerate(new["tasks"]) if t["label"] in completed])
            if card.get("item"):
                item = board.find(s, card["item"])
                board.ensure(item["artifact"] and not item["applied"] and TRACK in item["docs"],
                             "현재 추천 중인 공고를 확인하세요.")
                item.pop("plan", None)
                item.pop("planStamp", None)
                item["done"] = [d for d in item["done"] if d != TRACK]
                if data["track"]:
                    item["done"].append(TRACK)
        elif op == "watch_check":
            card = cards.get(data["key"])
            board.ensure(card, "공고를 다시 확인하세요.")
            brief = briefing.describe(card, s["profile"], now)
            index = data["index"]
            board.ensure(not brief["ended"] and brief["token"] == data["token"]
                         and type(index) is int and 0 <= index < len(brief["tasks"]),
                         "마감 또는 준비 목록이 바뀌었어요. 새로고침해 주세요.")
            done = set(brief["done"])
            done.symmetric_difference_update([index])
            card["prepDone"] = dict(token=brief["token"], indices=sorted(done))
        elif op == "accept_plan":
            from service.preparation import eligible, planning_item
            item = planning_item(s, data["id"], now)
            docs = eligible(item, now)
            board.ensure(data["stamp"] == item["stamp"] and data["day"] == now.date().isoformat()
                         and docs == [t["doc"] for t in data["tasks"]], "현재 준비 목록을 확인하세요.")
            if item.get("preparationOnly"):
                cards[item["id"][6:]].update(prepPlan=data["tasks"], prepStamp=item["stamp"])
            else:
                target = board.find(s, item["id"])
                target.update(plan=data["tasks"], planStamp=item["stamp"])
                target.pop("planReset", None)
            board.log(s, item, "맞춤 준비 계획 적용", now)
        elif op == "clear_plan":
            board.ensure(isinstance(data.get("id"), str), "공고를 다시 선택하세요.")
            if data["id"].startswith("found-"):
                item = cards.get(data["id"][6:])
                board.ensure(item and item.pop("prepPlan", None), "저장된 계획이 없어요.")
                item.pop("prepStamp", None)
            else:
                item = board.find(s, data["id"])
                board.ensure(item.pop("plan", None), "저장된 계획이 없어요.")
                item.pop("planStamp", None)
            board.log(s, item, "기본 준비 목록 복원", now)
        elif op == "scenario":
            board.ensure(space == "demo", "예시 공간 전용이에요.")
            if data["step"] in ("start", "public"):
                s["items"] = [v for v in s["items"] if not v["url"].startswith("https://demo.example/program/")]
                radar = s["radar"] = initial()
            else:
                board.ensure(radar.get("anchor"), "먼저 예시 탐색을 시작하세요.")
            radar.setdefault("anchor", now.isoformat())
            # Re-reading must see the current notice, not rewind to the first one.
            if data["step"] != "repeat":
                radar["scene"] = data["step"]
            elif "scene" not in radar:
                radar["scene"] = radar["step"] if radar.get("step") in ("earlier", "lost") else "start"
            radar["step"] = data["step"]
            rows = (public_examples.examples() if data["step"] == "public"
                    else scenario(datetime.fromisoformat(radar["anchor"]), radar["scene"]))
            ingest(s, rows, [], now)
        elif op == "vision_result":
            card = cards.get(data["key"])
            if (space != "mine" or not radar.get("posterReview") or not card or card.get("manual")
                    or card["site"] not in radar["sites"] or card.get("feedback") == "hide"
                    or card["version"] != data["version"] or card.get("posterHash") != data["image_hash"]):
                return base
            card["vision"] = data["result"]
        elif op == "collected":
            if radar["sites"] != data["sites"] or (data["scheduled"] and not radar["enabled"]):
                return base
            ingest(s, data["rows"], data["reports"], now)
        elif op == "settings":
            board.ensure(space == "mine" and type(data["enabled"]) is bool
                         and data["interval"] in (1, 3, 6, 12, 24), "탐색 설정을 확인하세요.")
            follow = data.get("followSchool", False)
            board.ensure(type(follow) is bool, "대학 자동 선택을 확인하세요.")
            sites = source_selection(board.selection(data["sites"], sources.SITES), follow, radar["campusSite"])
            board.ensure(sites, "탐색할 출처를 하나 이상 선택하세요.")
            radar["followSchool"] = follow
            days = data.get("busyDays", [])
            board.ensure(isinstance(days, list) and len(days) <= 60, "참석 불가일은 60개까지 가능해요.")
            dates = sorted({datetime.strptime(v, "%Y-%m-%d").date().isoformat() for v in days})
            if (not radar["enabled"] and data["enabled"]) or sites != radar["sites"]:
                radar.update(last="", reports=[], alerts=0, failed=False)
            board.ensure(type(data.get("autoReview", False)) is bool, "검토 설정을 확인하세요.")
            topics = data.get("topicReview", radar.get("topicReview", False))
            board.ensure(type(topics) is bool, "분야 검토 설정을 확인하세요.")
            radar["topicReview"] = topics
            review = data.get("posterReview", radar.get("posterReview", False))
            board.ensure(type(review) is bool, "포스터 보조 판독 설정을 확인하세요.")
            radar["posterReview"] = review
            if not review:
                for card in cards.values():
                    card.pop("vision", None)
            if dates != radar["busyDays"]:
                for card in cards.values():
                    card.pop("prepPlan", None)
                    card.pop("prepStamp", None)
                for item in s["items"]:
                    item.pop("plan", None)
                    item.pop("planStamp", None)
            radar.update(autoReview=data.get("autoReview", False), enabled=data["enabled"], interval=data["interval"], sites=sites, busyDays=dates)
            for c in cards.values():
                if c["conflict"] != conflicts(c, dates):
                    evaluate(s, c, now, profile=True)
        elif op == "confirm_condition":
            card = cards.get(data["key"])
            board.ensure(card and card.get("question") and card.get("verified") and
                         not card["closed"] and not card.get("expired") and
                         not (card.get("item") and board.find(s, card["item"])["applied"]) and
                         card["version"] == data["version"] and not card.get("manual") and
                         data["answer"] in ("yes", "no", "unknown"), "현재 공고의 조건을 다시 확인하세요.")
            if card.get("answer", "unknown") != data["answer"]:
                card["answer"] = data["answer"]
                card["changes"] = ["참여 조건 답변 변경"]
                evaluate(s, card, now, profile=True)
                board.log(s, {"title":card["title"]}, "탐색 공고의 조건 확인", now)
        elif op == "bookmark":
            card = cards.get(data["key"])
            board.ensure(card and not card.get("item"), "현재 공고를 다시 확인하세요.")
            card["saved"] = not card.get("saved", False)
        elif op == "feedback":
            key, value = data["key"], data["value"]
            board.ensure(key in cards and value in ("more", "less", "hide", ""), "피드백 값을 확인하세요.")
            if value:
                radar["feedback"][key] = value
            else:
                radar["feedback"].pop(key, None)
            if not cards[key].get("item"):
                evaluate(s, cards[key], now, profile=True)
            for c in cards.values():
                rank(radar, c)
            board.log(s, {"title": cards[key]["title"]}, "탐색 선호 변경", now)
        elif op == "read":
            for c in cards.values():
                c["unread"] = False
        else:
            for c in cards.values():
                uid = c.get("item")
                if op == "delete" and uid and data["id"] == uid:
                    radar["feedback"][c["key"]] = "hide"
                    c.pop("item", None)
                    c.pop("manual", None)
                elif op == "save" and (uid == base["focus"] or same_url(data.get("url"), c["url"])):
                    if c.pop("saved", False):
                        board.find(s, base["focus"])["saved"] = True
                    c.update(manual=True, item=base["focus"], review=False)
                    c.pop("waitingForStart", None)
                elif op == "state":
                    deadline = c["fields"]["deadline"]
                    if (c["site"] in radar["sites"] and not c.get("manual") and not c.get("closed")
                            and not c.get("expired")):
                        if "registrationStart" not in c and not (c.get("opens") or c.get("startsAt")):
                            set_registration_start(c)
                            modified = True
                        start = c.get("startsAt") or c.get("opens")
                        if start and bool(c.get("waitingForStart")) != (start > now.isoformat()[:16]):
                            evaluate(s, c, now, profile=True)
                            modified = True
                    if c.get("until"):
                        today = linked.registration_date(c, now)
                        if c.get("date_check") == today:
                            continue
                        c["date_check"] = today
                        c["expired"] = today > c["until"]
                        modified = True
                    elif not deadline or deadline > now.strftime("%Y-%m-%dT%H:%M") or c.get("expired"):
                        continue
                    else:
                        c["expired"] = modified = True
                elif op != "profile" and (not uid or uid != data.get("id")):
                    continue
                evaluate(s, c, now, profile=op == "profile" and not uid)
        if op in ("ai_result", "approve", "reject", "cancel", "reopen"):
            item = board.find(s, data["id"])
            for entry in radar["history"]:
                if entry.get("event") != item["event"]["id"]:
                    continue
                entry["approval"] = item["approval"]
                ai = item.get("ai") or {}
                trace = ai.get("trace", {})
                if op == "ai_result" and trace.get("event") == entry["event"]:
                    entry["assessment"] = dict(
                        proposed=ai["action"], final=item["decision"], source=ai["source"],
                        blocked=ai["guard"]["blocked"], steps=trace["steps"],
                        context=trace["context_sha256"], previous=trace["previous"],
                        tasks=ai["tasks"], at=ai["at"])
                break
        for item in s["items"]:
            if op == "reopen" and data["id"] == item["id"] and item.get("plan"):
                item["planStamp"] = item["stamp"]
            if item.get("plan") and item["stamp"] != item.get("planStamp"):
                item.pop("plan", None)
                item.pop("planStamp", None)
                if not item["applied"]:
                    item["planReset"] = True
                    board.log(s, item, "공고나 조건이 바뀌어 이전 준비 계획을 취소했어요.", now)
                modified = True
        if modified:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                current = json.loads(db.execute("SELECT data FROM spaces WHERE id=?", (space,)).fetchone()[0])
                if current["rev"] != s["rev"]:
                    raise board.Conflict("다른 창에서 변경됐어요.")
                s["rev"] += int(custom or op == "state")
                db.execute("UPDATE spaces SET data=? WHERE id=?", (json.dumps(s, ensure_ascii=False), space))
        if op == "settings" or (changed_sources and radar["enabled"]):
            self.wake.set()
        return dict(**s, space=space, now=now.isoformat(), focus=base["focus"])

    @staticmethod
    def time_candidate(state, key, now):
        radar = state["radar"]
        card = radar["cards"].get(key)
        board.ensure(card and card["site"] in radar["sites"]
                     and not domains.administrative(card["title"], card["fields"]["source"])
                     and time_agent.possible(card, briefing.describe(card, state["profile"], now)),
                     "마감일을 검토할 근거가 없거나 이미 검토한 공고예요.")
        return card

    def review_topic(self, state, key, now=None):
        radar = state["radar"]
        card = radar["cards"].get(key)
        board.ensure(card and card["site"] in radar["sites"] and topic_agent.possible(card)
                     and not briefing.describe(card, state["profile"], now or board.clock())["ended"],
                     "현재 공고는 분야 검토 대상이 아니에요.")
        result = topic_agent.review(card)
        return self.action("mine", "topic_result",
                           dict(key=key, source=topic_agent.source_id(card), result=result), state["rev"], now)

    def scan(self, now=None, scheduled=False):
        board.ensure(self.scanning.acquire(False), "이미 탐색 중이에요.")
        try:
            before = self.action("mine", now=now)
            radar = before.get("radar", initial())
            stamp = now or board.clock()
            if scheduled and not radar["enabled"]:
                return before
            sites = due_sites(radar, stamp) if scheduled else radar["sites"]
            if not sites:
                board.ensure(scheduled, "연결된 학교가 없어요. 탐색 설정에서 출처를 선택하세요.")
                return before
            batch = visual_review.Batch()
            options = {"extra": batch.capture} if radar.get("posterReview") and self.collector is sources.collect else {}

            def discover(_):
                rows, reports = self.collector(sites, stamp, list(radar["cards"].values()), **options)
                batch.mark(rows)
                return dict(rows=rows, reports=reports, sites=radar["sites"], scheduled=scheduled)

            def decide(payload):
                checked = now or board.clock()
                # Compare eligibility and persist notifications in one transaction.
                result = self.action("mine", "collected", payload, now=checked)
                return dict(board=result, checked=checked)

            def route(state):
                latest = state["board"].get("radar", {})
                return "review" if latest.get("autoReview") and latest["alerts"] else "finish"

            def review(state):
                return dict(state, board=self.review_new(state["board"]))

            def finish(state):
                current = state["board"]
                r = current.get("radar", {})
                if r.get("topicReview"):
                    candidates = [c for c in r["cards"].values() if c["site"] in sites
                                  and topic_agent.possible(c) and c.get("checked") == state["checked"].isoformat()
                                  and not briefing.describe(c, current["profile"], state["checked"])["ended"]]
                    if candidates:
                        target = max(candidates, key=lambda c: (c["official"], c["practical"]))
                        try:
                            current = self.review_topic(current, target["key"], now)
                        except (board.Bad, board.Conflict) as exc:
                            current = self.action("mine", now=now)
                            current["topicError"] = str(exc)
                batch.start(self, current, state["checked"])
                return current

            if radar.get("autoReview"):
                try:
                    from langgraph.graph import StateGraph, START, END
                except ImportError:
                    pass  # Standard-library mode keeps the same policy and never needs a model.
                else:
                    graph = StateGraph(dict)
                    for name, fn in (("discover", discover), ("policy", decide),
                                     ("review", review), ("finish", finish)):
                        graph.add_node(name, fn)
                    graph.add_edge(START, "discover")
                    graph.add_edge("discover", "policy")
                    graph.add_conditional_edges("policy", route, ["review", "finish"])
                    graph.add_edge("review", "finish")
                    graph.add_edge("finish", END)
                    return graph.compile().invoke({})
            state = decide(discover({}))
            return finish(review(state) if route(state) == "review" else state)
        finally:
            self.scanning.release()

    def review_new(self, state):
        """At most one local proposal for a newly notified version, never a retry."""
        radar = state["radar"]
        recent = radar["history"][:radar["alerts"]]
        candidates = [radar["cards"][h["key"]] for h in recent if h["decision"] in board.ACTIVE
                      and radar["cards"][h["key"]].get("item")]
        if not candidates or not agent.busy.acquire(False):
            return state
        try:
            candidates = [c for c in candidates if not c.get("manual")
                          and c.get("feedback") != "hide"
                          and board.find(state, c["item"])["approval"] == "pending"
                          and not board.find(state, c["item"]).get("ai")]
            if not candidates:
                return state
            card = max(candidates, key=lambda x: (x["weight"], x["practical"]))
            item = board.find(state, card["item"])
            digest = agent.available()
            if digest and item["approval"] == "pending" and not item.get("ai"):
                proposal = context_review.review(item, state["profile"], digest)
                # Do not install a late draft after rejection, opt-out or a newer scan.
                with self.lock:
                    latest = self.action("mine")
                    current = latest["radar"]
                    fresh = current["cards"].get(card["key"])
                    if (not current.get("autoReview") or not fresh or fresh.get("manual")
                            or (radar["enabled"] and not current["enabled"])
                            or current["feedback"].get(card["key"]) == "hide"
                            or fresh["version"] != card["version"] or fresh.get("item") != item["id"]):
                        return latest
                    target = board.find(latest, item["id"])
                    if (target["stamp"] != item["stamp"] or target["approval"] != "pending"
                            or target.get("ai") or target["decision"] not in board.ACTIVE):
                        return latest
                    return self.action("mine", "ai_result",
                                       dict(id=item["id"], stamp=item["stamp"], result=proposal))
        except Exception as exc:
            print("NextMove local review", type(exc).__name__, flush=True)
        finally:
            agent.busy.release()
        return self.action("mine")

    def run(self):
        while True:
            try:
                self.scan(scheduled=True)
            except Exception as exc:
                print("NextMove scout", type(exc).__name__, flush=True)
            self.wake.wait(60)
            self.wake.clear()
