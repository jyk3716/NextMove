"""Bounded media readers for approved public sources only, never user-provided URLs."""
from html.parser import HTMLParser
from http.client import HTTPSConnection
import os
import shutil
from html import escape
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urljoin, urlsplit

POSTERS = {
    "cms.dankook.ac.kr": r"/documents/portlet_file_entry/[0-9]+/[^/]+\.(?:png|jpe?g)/[0-9a-f-]{36}",
    "swedu.khu.ac.kr": r"/data/editor/[0-9]+/[\w.-]+\.(?:png|jpe?g)",
}
MAX_BYTES = 7_000_000


def allowed_image(url):
    p = urlsplit(url)
    if p.netloc == "aisw.daegu.ac.kr":
        return bool(re.fullmatch(r"https://aisw\.daegu\.ac\.kr/cmmn/fileView\?path=/ckeditor//notice25"
                                 r"&physical=[0-9]{10,19}\.(?:png|jpe?g)&contentType=image", url))
    return (p.scheme == "https" and p.netloc in POSTERS and not p.fragment
            and p.query in ("", "imagePreview=1") and url.isascii() and len(url) <= 1800
            and not re.search(r"\\|\.\.|%(?:2e|2f|5c|25|00|0d|0a)", p.path, re.I)
            and bool(re.fullmatch(POSTERS[p.netloc], p.path, re.I)))


class Posters(HTMLParser):
    def __init__(self, page, html):
        super().__init__()
        self.page, self.urls = page, []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            url = urljoin(self.page, dict(attrs).get("src") or "")
            if urlsplit(url).netloc == urlsplit(self.page).netloc and allowed_image(url) and url not in self.urls:
                self.urls.append(url)


def image_bytes(url):
    from service.sources import BOT
    if not allowed_image(url):
        raise ValueError("image route")
    p = urlsplit(url)
    conn = HTTPSConnection(p.hostname, timeout=7)
    try:
        conn.request("GET", p.path + ("?" + p.query if p.query else ""), headers={"User-Agent": BOT})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        if response.headers.get_content_type() not in ("image/png", "image/jpeg"):
            raise ValueError("image format")
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or not raw.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
            raise ValueError("image data")
        return raw
    finally:
        conn.close()


def merge_ocr(output):
    primary, _, secondary = output.partition("\x1e")
    text = primary.strip()
    if len(text) < 24:
        return secondary.strip()[:10000] if len(secondary.strip()) >= 24 else text
    seen = {"".join(line.split()) for line in text.splitlines()}
    extra = []
    for line in secondary.splitlines():
        key = "".join(line.split())
        if key not in seen and re.search(r"신청|자격|접수|모집|마감|대상|학기|학점|재학|휴학|수강|\d[./:년월]", key):
            seen.add(key)
            extra.append(line.strip())
    if extra:
        text += "\n[배율 변경 판독 · 원본과 대조 필요]\n" + "\n".join(extra)
    return text[:10000]


def ocr(raw):
    if os.name != "nt":
        raise ValueError("ocr unavailable")
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    code = Path(__file__).with_name("poster_ocr.ps1").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp) / "poster.bin"
        image.write_bytes(raw)
        try:
            proc = subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-Command", code],
                                  env=dict(os.environ, NEXTMOVE_POSTER_PATH=str(image)), capture_output=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW, timeout=18)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError() from exc
    text = merge_ocr(proc.stdout.decode("utf-8", "replace"))
    if proc.returncode or len(text) < 24:
        raise ValueError("ocr unavailable")
    return text[:10000]


def edge_dom(url):
    if os.name != "nt" or not re.fullmatch(r"https://daker\.ai/public/hackathons/[a-z0-9-]{1,120}", url):
        raise ValueError("browser unavailable")
    paths = [Path(os.environ.get(key, "C:/Program Files")) / "Microsoft/Edge/Application/msedge.exe"
             for key in ("ProgramFiles(x86)", "ProgramFiles")]
    exe = next((p for p in paths if p.is_file()), None)
    if not exe:
        raise ValueError("browser unavailable")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        node = shutil.which("node.exe")
        if not node:
            raise ValueError("browser unavailable")
        args = [node, str(Path(__file__).with_name("render_public.cjs")), str(exe), tmp, url]
        try:
            proc = subprocess.run(args, capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError() from exc
        if proc.returncode or not 0 < len(proc.stdout) <= MAX_BYTES:
            raise ValueError("browser unavailable")
        return "<p>" + escape(proc.stdout.decode("utf-8")).replace("\n", "</p><p>") + "</p>"


def extra(kind, url):
    if kind == "poster":
        return ocr(image_bytes(url))
    if kind == "dynamic":
        return edge_dom(url)
    raise ValueError("unsupported")
