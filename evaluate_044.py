"""v0.4.4 regression on the existing public fixtures. No personal DB or writes to fixtures."""

import argparse
from datetime import datetime
import hashlib
import json
import secrets
from pathlib import Path
from unittest.mock import patch

import agent
import board
from eligibility import OFFER
from extraction import classify, academic
from evaluation import save, signature

ROOT = Path(__file__).resolve().parent
EVAL = ROOT / "evaluation"
DATA = EVAL / "datasets/v1.0.0"
MANIFEST = "3a97374a88bb1199143b82a55184231ea18e206a92d45070de66b328f05b8baa"
SAVED = "469e24b7380986dd1b9a3228150a32e11255fc2864a583c9b661804e3f04c6cf"
# Two extra fields already specified in the study protocol (evaluation/README.md).
EXTRA_PROFILE = {"school": "단국대학교", "graduation_month": "2027-08"}
FIELDS = ("kind", "topics", "rules")
SOURCE_FILES = (
    "agent.py",
    "board.py",
    "eligibility.py",
    "extraction.py",
    "deadlines.py",
    "engine/nextmove/policy.py",
    "engine/nextmove/feedback.py",
    "engine/nextmove/evidence.py",
    "engine/nextmove/local_model.py",
    "evaluate_044.py",
)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked(path, digest):
    if sha(path) != digest:
        raise ValueError(f"기준 파일 변경 감지 · {path.name}")
    return json.loads(path.read_bytes())


def fixtures():
    manifest = checked(DATA / "manifest.json", MANIFEST)
    data = {Path(k).stem: checked(DATA / k, h) for k, h in manifest["files"].items()}
    previous = checked(EVAL / "reference/qwen3-4b.json", SAVED)
    if previous["dataset_sha256"] != MANIFEST or [
        r["id"] for r in previous["rows"]
    ] != [o["id"] for o in data["notices"]]:
        raise ValueError("공고와 기록 불일치")
    return data, previous


def assess(o, a, fields, p):
    values = {k: fields[k] for k in (*FIELDS, *OFFER) if k in fields}
    item = board.validate(
        dict(
            title=o["title"],
            org=o["site"],
            url=o["url"],
            source=source(o),
            docs=[a["todo"]],
            deadline=a["confirmed_end"],
            **values,
        )
    )
    item.update(id="sample", applied=False, done=[], art=0, saved=False)
    board.evaluate(dict(profile=p, logs=[]), item, datetime.fromisoformat(a["at"]))
    return item


def source(o):
    return "\n".join(o[k] for k in ("title", "description", "excerpt"))


def summarize(rows):
    known = [r for r in rows if r["end"]]
    ambiguous = [r for r in rows if not r["end"]]

    def action(k):
        return dict(
            matches=sum(r.get(k) == r["expected"] for r in known),
            invalid=sum(r.get(k) == "INVALID" for r in known),
            false_positive=sum(
                r.get(k) == "RECOMMEND" and r["expected"] != "RECOMMEND" for r in known
            ),
            missed=sum(
                r.get(k) != "RECOMMEND" and r["expected"] == "RECOMMEND" for r in known
            ),
            total=len(known),
        )

    keys = ["manual", "manual_extra", "keyword", "hybrid_base", "hybrid"]
    if any("model" in r for r in known):
        keys.append("model")
    return dict(
        deadlines=sum(r["date"]["value"] == r["end"] for r in known),
        wrong_date=sum(
            bool(r["date"]["value"]) and r["date"]["value"] != r["end"] for r in rows
        ),
        safe=sum(not r["date"]["value"] for r in ambiguous),
        fields={k: sum(r["fields_ok"][k] for r in rows) for k in FIELDS},
        actions={k: action(k) for k in keys},
        date_and_hybrid=sum(
            r["date"]["value"] == r["end"] and r["hybrid"] == r["expected"]
            for r in known
        ),
    )


def run(live=False, folder=EVAL / "results"):
    data, prior = fixtures()
    digest = agent.available() if live else prior["digest"]
    if not digest:
        raise RuntimeError("로컬 qwen3:4b 연결을 확인하세요. 생성 요청 0회")
    now = board.clock()
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / f"EVAL_{now:%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"
    rows = []
    p = dict(board.profile(data["profile"]), version=1)
    full = dict(board.profile(dict(data["profile"], **EXTRA_PROFILE)), version=1)
    run = dict(
        version="0.4.4",
        engine_version="0.4.4",
        dataset_version="1.0.0",
        engine_sha256=signature({n: sha(ROOT / n) for n in SOURCE_FILES}),
        dataset_id="recruitment-kr",
        dataset_sha256=MANIFEST,
        model="qwen3:4b",
        digest=digest,
        reference_sha256=SAVED,
        mode="local_qwen" if live else "replay",
        started=now.isoformat(),
        extra_profile=EXTRA_PROFILE,
        review_prompt_hash=signature(agent.LOCAL_PROMPT) if live else None,
        complete=False,
        calls=0,
        rows=rows,
    )

    def checkpoint():
        save(path, run)

    def once(row, stage, fn):
        from nextmove import local_model

        if agent.available() != digest:
            raise RuntimeError("모델 연결 또는 해시 변경")
        send = local_model.request

        def guard(endpoint, body):
            key = stage + "_hash"
            if (
                key in row
                or run["calls"] >= 34
                or endpoint != "/api/chat"
                or body["model"] != "qwen3:4b"
            ):
                raise RuntimeError("추가 호출 차단")
            row[key] = signature(body)
            run["calls"] += 1
            checkpoint()
            return send(endpoint, body)

        with patch.object(local_model, "request", guard):
            return fn()

    print("NextMove v0.4.4 · 모집 공고 회귀 검사 ·", run["mode"], path, flush=True)
    for o, old in zip(data["notices"], prior["rows"], strict=True):
        k = o["id"]
        a = data["annotations"][k]
        src = source(o)
        r = dict(id=k, title=o["title"])
        rows.append(r)
        if live:
            draft = once(
                r, "extract", lambda src=src: agent.extract(src, diagnostics=True)
            )
        else:
            draft = agent.finalize(
                src, old["extract"]["diagnostics"]["raw"], diagnostics=True
            )
        r.update(date=draft["deadline_info"], extract=draft)
        checkpoint()
        if a["confirmed_end"]:
            manual = dict(a, **academic(src))
            item = assess(o, a, manual, full)
            r["manual_extra"] = item["decision"]
            r["checks"] = item["checks"]
            if live:
                moment = datetime.fromisoformat(a["at"])
                r["evidence"] = agent.review_input(item, full, moment)
                r["proposal"] = once(
                    r,
                    "review",
                    lambda item=item, moment=moment: agent.review(
                        item, full, digest, instant=moment
                    ),
                )
                r["model"] = r["proposal"]["action"]
            for name, fields, profile in [
                ("manual", a, p),
                ("keyword", classify(src), full),
                ("hybrid_base", draft, p),
                ("hybrid", draft, full),
            ]:
                try:
                    r[name] = assess(o, a, fields, profile)["decision"]
                except board.Bad as e:
                    r[name] = "INVALID"
                    r[name + "_error"] = str(e)
        # Scoring labels are never included in model input or service functions.
        t = data["expected"][k]
        r.update(
            expected=t["action"],
            end=t["deadline"],
            fields_ok={
                f: draft[f] == a[f] if f == "kind" else set(draft[f]) == set(a[f])
                for f in FIELDS
            },
        )
        checkpoint()
        print(
            k,
            r["date"]["value"] or "직접 확인",
            r.get("hybrid", "행동 제외"),
            flush=True,
        )
    run.update(complete=True, summary=summarize(rows))
    checkpoint()
    s = run["summary"]
    print(
        "호출",
        run["calls"],
        "마감",
        s["deadlines"],
        "/14 · 잘못 입력",
        s["wrong_date"],
        "· 보류 적중",
        s["safe"],
        "/6",
    )
    for label, name in [
        ("기존 수동 분류", "manual"),
        ("수동 분류 + 추가 요건", "manual_extra"),
        ("키워드 + 추가 프로필", "keyword"),
        ("혼합 분류 + 기존 프로필", "hybrid_base"),
        ("혼합 분류 + 추가 프로필", "hybrid"),
        ("수동 분류 + 추가 요건 → Qwen3 제안", "model"),
    ]:
        if name in s["actions"]:
            score = s["actions"][name]
            print(
                label,
                score["matches"],
                "/14 · 무효",
                score["invalid"],
                "· 오추천",
                score["false_positive"],
                "· 추천 누락",
                score["missed"],
            )
    print("결과", path)
    return run, path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--qwen", action="store_true", help="로컬 추출 20회 + 별도 행동 검토 14회"
    )
    run(parser.parse_args().qwen)
