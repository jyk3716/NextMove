"""E58. Re-play short, manually selected public notice excerpts in memory."""
import json
import subprocess
from datetime import datetime
from hashlib import sha256
from service import board, briefing, scout
from service.evaluation import signature

DATA = board.ROOT / "evaluation/reference/e58-cases.json"
# Use the actual board tab selector, including linked items and conditional recommendations.
SELECT = """
const vm=require("node:vm"), fs=require("node:fs");
const code=fs.readFileSync("web/discover.js","utf8");
const states=JSON.parse(fs.readFileSync(0,"utf8"));
console.log(JSON.stringify(states.map(state=>{
 const ctx={state,space:"mine",images:["icon"],get:id=>state.items.find(i=>i.id===id)};
 vm.createContext(ctx);vm.runInContext(code,ctx);
 const a=ctx.opportunities()[0];
 return a ? (a.conditional && ctx.group(a)==="good" ? "conditional":ctx.group(a)) : "hidden";
})));
"""


def run():
    cases = json.loads(DATA.read_bytes())
    assert len(cases) == len({c["url"] for c in cases}) == len({c["id"] for c in cases}) == 14
    states, rows = [], []
    for case in cases:
        now = datetime.fromisoformat(case["day"] + "T12:00:00+09:00")
        s = board.starter("mine", now)
        s["profile"].update(name="예시", school="단국대학교", adult="yes", citizen="yes",
                            goals=["data", "software", "ai_agent", "mobile", "embedded"])
        s.update(radar=scout.initial(), now=now.isoformat())
        record = dict(site="dev", official=True, org="공개 모집", **{k: case[k] for k in ("url", "source", "title")})
        for _ in range(2):
            scout.ingest(s, [record], [], now)
        briefing.present(s)
        states.append(s)
        card, = s["radar"]["cards"].values()
        brief = card["brief"]
        checklist = " ".join(t["label"] for t in brief["tasks"]).replace(" ", "")
        rows.append(dict(id=case["id"], decision=card["decision"], deadline=brief["deadline"],
                         topics=card["fields"]["topics"], repeated=s["radar"]["alerts"],
                         missing=[d for d in case["docs"] if d.replace(" ", "") not in checklist]))
    groups = json.loads(subprocess.check_output(["node", "-e", SELECT], cwd=board.ROOT,
                                                input=json.dumps(states).encode()))
    selected = {"good", "conditional"}
    for row, group in zip(rows, groups, strict=True):
        row["group"] = group
    paired = list(zip(cases, rows, strict=True))
    summary = dict(
        tab=sum(c["group"] == r["group"] for c, r in paired),
        confirmed=sum(r["group"] == "good" for r in rows),
        conditional=sum(r["group"] == "conditional" for r in rows),
        expected=sum(c["group"] in selected for c in cases),
        shown=sum(r["group"] in selected for r in rows),
        hits=sum(c["group"] in selected and r["group"] in selected for c, r in paired),
        wrong_school=sum(c["group"] == "excluded" and r["group"] in selected for c, r in paired),
        excluded=sum(c["group"] == r["group"] == "excluded" for c, r in paired),
        date=sum(c["deadline"] == r["deadline"] and bool(c["deadline"]) for c, r in paired),
        dates=sum(bool(c["deadline"]) for c in cases),
        topic=sum(bool(c["topic"]) and c["topic"] in r["topics"] for c, r in paired),
        topics=sum(bool(c["topic"]) for c in cases),
        missing=sum(len(r["missing"]) for r in rows), documents=sum(len(c["docs"]) for c in cases),
        repeated=sum(r["repeated"] for r in rows))
    paths = sorted((board.ROOT/"service").glob("*.py")) + [board.ROOT/"web/discover.js"]
    return dict(experiment="E58", mode="excerpt", complete=True, calls=0,
                dataset=signature(cases), engine=signature([sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                                                            for p in paths]), rows=rows, summary=summary)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
