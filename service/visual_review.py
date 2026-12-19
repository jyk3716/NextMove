"""One optional local transcription per scan. Results never enter the decision engine."""
from hashlib import sha256
from http.client import HTTPException
import struct
from threading import Thread

from service import agent, board, poster_vision, public_media, short_poster, sources

# Pin the tested local weights. Do not request a download from Ollama.
MODEL = "qwen3.5:4b"
DIGEST = "d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04"


def dimensions(raw):
    if raw.startswith(b"\x89PNG\r\n\x1a\n") and raw[12:16] == b"IHDR" and len(raw) >= 24:
        return struct.unpack(">II", raw[16:24])
    if raw.startswith(b"\xff\xd8"):
        pos = 2
        while pos + 9 <= len(raw) and raw[pos] == 255:
            marker, size = raw[pos+1], int.from_bytes(raw[pos+2:pos+4], "big")
            if size < 2 or pos + 2 + size > len(raw) or marker in (0xda, 0xd9):
                break
            if marker in (0xc0, 0xc1, 0xc2) and size >= 7:
                h, w = struct.unpack(">HH", raw[pos+5:pos+9])
                return w, h
            pos += 2 + size
    return 0, 0


def transcribe(raw):
    w, h = dimensions(raw)
    if min(w, h) <= 0 or w*h > 18_000_000 or max(w,h) > 10000:
        raise ValueError("dimensions")
    tags = poster_vision.request("tags", timeout=3)["models"]
    if not any(m.get("name") == MODEL and m.get("digest") == DIGEST for m in tags):
        raise LookupError("local model")
    reader = short_poster if h >= 3*w else poster_vision
    reply = poster_vision.request("chat", reader.payload(raw, MODEL))
    return poster_vision.content(reply, MODEL)


class Batch:
    """Reuse only the bytes just fetched and allowed by the source's robots policy."""
    def __init__(self):
        self.images = {}

    def capture(self, kind, url):
        if kind != "poster":
            return public_media.extra(kind, url)
        raw = public_media.image_bytes(url)
        self.images[url] = raw
        try:
            return public_media.ocr(raw)
        except (OSError, ValueError) as exc:
            raise sources.UnreadablePoster("ocr unavailable") from exc

    def mark(self, rows):
        for row in rows:
            raw = self.images.get(row.get("poster"))
            if raw:
                row["posterHash"] = sha256(raw).hexdigest()

    def start(self, db, state, stamp):
        radar = state.get("radar", {})
        if not radar.get("posterReview"):
            return
        candidates = [c for c in radar["cards"].values()
                      if c.get("poster") in self.images and c["site"] in radar["sites"]
                      and c.get("checked") == stamp.isoformat() and c.get("posterHash")
                      and not c.get("closed") and not c.get("manual") and c.get("feedback") != "hide"
                      and not c.get("vision")]
        if not candidates or not agent.busy.acquire(False):
            return
        try:
            card = max(candidates, key=lambda c: (c.get("ocrFailed", False),
                                                  bool(set(c["fields"]["topics"]) & set(state["profile"]["goals"])),
                                                  c.get("weight", 0), -len(c.get("posterLines", []))))
            raw = self.images[card["poster"]]
            args = (db, card["key"], card["version"], card["posterHash"], raw)
            Thread(target=review, args=args, daemon=True).start()
        except Exception:
            agent.busy.release()
            raise


def review(db, key, version, image_hash, raw):
    try:
        if sha256(raw).hexdigest() != image_hash:
            return
        try:
            result = dict(text=transcribe(raw), model=MODEL)
        except LookupError:
            result = dict(error="model")
        except (OSError, ValueError, HTTPException, AttributeError, TypeError):
            result = dict(error="read")
        db.action("mine", "vision_result", dict(key=key, version=version, image_hash=image_hash, result=result))
    except (board.Conflict, board.Bad):
        pass
    finally:
        agent.busy.release()
