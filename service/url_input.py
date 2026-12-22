"""One user-supplied notice at a time. No cookies, proxies, scripts or subresources."""
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from ipaddress import ip_address, ip_network
import re
import socket
from time import sleep
from urllib.parse import parse_qsl, quote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from service import public_media, sources


def canonical(url):
    """Keep notice identifiers. Drop tracking, default ports and in-page anchors."""
    p = urlsplit(url)
    host = (p.hostname or "").rstrip(".").encode("idna").decode().lower()
    if p.port and (p.scheme, p.port) not in (("https", 443), ("http", 80)):
        host += ":" + str(p.port)
    args = sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                  if not k.lower().startswith("utm_") and k.lower() not in ("fbclid", "gclid")
                  and not (host == "silsokplus.com" and (k, v) == ("ref", "devevent")))
    path = quote(p.path.rstrip("/"), safe="/%:@!$&'()*+,;=-._~")
    if host == "aifactory.space" and re.fullmatch(r"/competitions/\d+", path):
        path = "/ko" + path
    return host, path, tuple(args), p.fragment if p.fragment.startswith(("/", "!/")) else ""


def same_url(left, right):
    if not left or not right:
        return False
    try:
        return canonical(left) == canonical(right)
    except ValueError:
        return left == right


def existing(state, url, skip="", title="", org=""):
    def label(value):
        return "".join(value.casefold().split())
    for item in state["items"]:
        if item["id"] == skip:
            continue
        if same_url(item["url"], url) or (org and title and label(org) == label(item["org"])
                                           and label(title) == label(item["title"])):
            return dict(item=item["id"], title=item["title"])
    for card in state.get("radar", {}).get("cards", {}).values():
        if (not skip or card.get("item") != skip) and same_url(card["url"], url):
            return dict(key=card["key"], title=card["title"])


def target(url):
    from service.board import ensure, Bad
    try:
        p = urlsplit(url)
        host = (p.hostname or "").rstrip(".").encode("idna").decode().lower()
        port = {"http": 80, "https": 443}.get(p.scheme)
        valid = (port and p.port in (None, port) and p.username is None
                 and not re.search(r"[\x00-\x20\\\x7f]", url)
                 and re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,63}", host)
                 and not host.endswith((".local", ".internal", ".localhost", ".home.arpa"))
                 and not any(re.search(r"(token|password|secret|signature|api_key|session|^code$)", k, re.I)
                             for k, _ in parse_qsl(p.query)))
    except ValueError as exc:
        raise Bad("공개 공고 주소를 확인해 주세요.") from exc
    ensure(valid and len(url) <= 1500, "로그인 정보가 없는 공개 공고 주소만 가져올 수 있어요.")
    path = quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~")
    query = quote(p.query, safe="/%?:@!$&'()*+,;=-._~")
    return host, port, path + ("?" + query if query else "")


def public_ip(host, port):
    from service.board import ensure
    rows = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for row in rows:
        ip = ip_address(row[4][0])
        if ip.version == 6:
            ensure(not ip.ipv4_mapped and not ip.sixtofour and not ip.teredo
                   and ip not in ip_network("64:ff9b::/96") and not ip.is_site_local,
                   "공개 주소만 조회할 수 있어요.")
        ensure(ip.is_global and not ip.is_multicast and not ip.is_reserved,
               "공개 주소만 조회할 수 있어요.")
    return rows[0][4][0]


class PinnedConnection:
    """Connect to the checked IP, retaining the original hostname for Host and TLS."""
    def connect(self):
        address = public_ip(self.host, self.port)
        self.sock = socket.create_connection((address, self.port), timeout=self.timeout)
        if isinstance(self, HTTPSConnection):
            self.sock = self._context.wrap_socket(self.sock, server_hostname=self.host)


class PublicHTTP(PinnedConnection, HTTPConnection):
    pass


class PublicHTTPS(PinnedConnection, HTTPSConnection):
    pass


def read_page(url):
    from service.board import ensure, Bad
    host, port, path = target(url)
    conn = (PublicHTTPS if port == 443 else PublicHTTP)(host, timeout=7)
    try:
        conn.request("GET", path, headers={"User-Agent": sources.BOT, "Accept-Encoding": "identity"})
        response = conn.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            location = response.getheader("Location")
            ensure(location and "\\" not in location, "이동할 주소가 올바르지 않아요.")
            nxt = urljoin(url, location)
            ensure(port != 443 or urlsplit(nxt).scheme == "https", "보안 연결을 유지할 수 없어요.")
            return nxt, None
        ensure(response.status == 200, "공고 페이지를 열 수 없어요. 공개 주소인지 확인하세요.")
        ensure(response.headers.get_content_type() in ("text/html", "application/xhtml+xml", "text/plain"),
               "웹페이지 본문만 가져올 수 있어요. 첨부파일은 원문을 붙여 넣어 주세요.")
        raw = response.read(sources.LIMIT + 1)
        ensure(len(raw) <= sources.LIMIT, "페이지가 너무 커요. 공고 본문만 붙여 넣어 주세요.")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = raw.decode("cp949")
            except UnicodeDecodeError as exc:
                raise Bad("페이지 인코딩을 읽지 못했어요.") from exc
        return None, text
    except socket.gaierror as exc:
        raise Bad("DNS에서 사이트 주소를 찾지 못했어요. 같은 주소가 브라우저에서 열리는지 확인해 주세요.") from exc
    except (OSError, HTTPException) as exc:
        raise Bad("페이지 연결에 실패했어요. 주소와 인터넷 연결을 확인하거나 본문을 붙여 넣어 주세요.") from exc
    finally:
        conn.close()


class NoticePage(sources.Page):
    def __init__(self, html, *, separate_inline=False):
        self.meta = {}
        super().__init__(html, separate_inline=separate_inline)

    def handle_starttag(self, tag, attrs):
        if tag == "meta" and not self.skipping:
            values = dict(attrs)
            key = values.get("property") or values.get("name")
            if key and values.get("content"):
                self.meta[key.lower()] = sources.clean(values["content"])
        super().handle_starttag(tag, attrs)


def draft(url, html):
    from service import board, linked, notice
    page = NoticePage(html, separate_inline=urlsplit(url).hostname == "aifellowship.krafton.com")
    daker = (urlsplit(url).hostname == "daker.ai" and linked.routes(url) == [url]
             and all(mark in page.lines[:-1] for mark in ("주최", "참가 신청 기간", "공유", "[참가 자격]")))
    visible = page.text.replace("참가하려면 로그인이 필요합니다", "") if daker else page.text
    board.ensure(len(page.text) >= 35 and not re.search(
        r"Just a moment|Access Denied|페이지를 찾을 수 없|로그인이 필요합니다|접근 권한이 없(?!는 운영 데이터)", visible, re.I),
        "본문을 읽지 못했어요. 로그인이나 화면 로딩이 필요한 공고는 본문을 붙여 넣어 주세요.")
    title = (page.meta.get("og:title") or page.headings.get("h1") or page.headings.get("title")
             or page.headings.get("h2") or page.lines[0])
    org = re.search(r"(?m)^[■●▶○◆※•*# \t-]*(?:주최(?:\s*기관)?|주관|기관)\s*[:：]\s*(.+)$", page.text)
    record = dict(title=re.sub(r"^(?:제목|공고명)\s*[:：]\s*", "", title)[:100],
                  org=org[1].strip()[:72] if org else "", source=page.text[:20000],
                  truncated=len(page.text) > 20000, official=True, url=url)
    if daker:
        record.update(title=page.lines[page.lines.index("공유")+1][:100],
                      org=page.lines[page.lines.index("주최")+1][:72])
    for site in ("af", "dku", "dkuNotice", "khu", "daegu", "koreatech"):
        if sources.detail_url(site, url):
            try:
                specific = sources.detail(site, url, title, html)
                record.update(specific)
                if org:
                    record["org"] = org[1].strip()[:72]
            except ValueError as exc:
                if site == "dku" and str(exc) == "별도 안내":
                    record.update(title=sources.campus_title(page.lines, title), source="[안내 페이지 바로가기]",
                                  org=sources.SITES[site][0], truncated=False)
            break
    card = notice.extract(record)
    routes = linked.routes(url)
    if len(routes) == 1:
        card = linked.inspect(dict(record, links=routes, listing=""), card)
    fields = card["fields"]
    warnings = list(card["flags"])
    if not fields["org"]:
        warnings.append("주최 기관 확인 필요")
    if fields["docs"] == ["공식 공고에서 제출물 확인"]:
        fields["docs"] = []
        warnings.append("제출물 확인 필요")
    if card["closed"] or record["truncated"]:
        fields["deadline"] = ""
        warnings.insert(0, "접수 종료 표시" if card["closed"] else "긴 본문 일부만 가져옴")
    return dict(fields=fields, warnings=warnings, proof=card["proof"])


def public_draft(url, html):
    """The single-URL importer may use the same fixed media routes as discovery."""
    from service import linked
    from service.board import Bad
    host = urlsplit(url).hostname
    kind, target_url = None, None
    if host == "daker.ai" and linked.routes(url) == [url] and not sources.Page(html).text:
        kind, target_url = "dynamic", url
    elif host in public_media.POSTERS:
        site = "dku" if host == "cms.dankook.ac.kr" else "khu"
        if sources.detail_url(site, url):
            images = public_media.Posters(url, html).urls
            if images:
                kind, target_url = "poster", images[0]
    if not kind:
        return draft(url, html)
    try:
        robots = RobotFileParser()
        robots.parse(sources.download("https://" + host + "/robots.txt").splitlines())
        delay = max(1, robots.crawl_delay(sources.BOT) or 0)
        if delay > 15 or not all(robots.can_fetch(sources.BOT, u) for u in (url, target_url)):
            raise ValueError("수집 제한")
        sleep(delay)
        text = public_media.extra(kind, target_url)
    except (OSError, ValueError, HTTPException) as exc:
        if kind == "dynamic":
            raise Bad("동적 페이지를 읽지 못했어요. 공고 본문을 붙여 넣어 주세요.") from exc
        result = draft(url, html)
        result["warnings"].append("포스터를 읽지 못했어요. 원본에서 조건을 확인하세요.")
        return result
    if kind == "dynamic":
        if "초대받은 사용자만" in text or "초대 코드" in text:
            raise Bad("초대 전용 공고예요. 공개된 참가 조건을 확인할 수 없어요.")
        return draft(url, text)
    result = draft(url, html)
    fields = result["fields"]
    fields["source"] = fields["source"][:9800] + "\n[포스터 OCR · 확인 필요]\n" + text[:10000]
    result["warnings"].insert(0, "포스터 인식 결과를 본문에 추가했어요. 원본과 대조하세요.")
    return result


def preview(state, data):
    from service.board import txt, Bad
    url = txt(data["url"], 1500, True)
    for _ in range(4):
        target(url)
        duplicate = existing(state, url)
        if duplicate:
            return dict(duplicate=duplicate)
        nxt, html = read_page(url)
        if not nxt:
            result = public_draft(url, html)
            f = result["fields"]
            duplicate = existing(state, url, title=f["title"], org=f["org"])
            return dict(duplicate=duplicate) if duplicate else result
        url = nxt
    raise Bad("페이지 이동이 너무 많아요. 최종 공고 주소를 입력하세요.")
