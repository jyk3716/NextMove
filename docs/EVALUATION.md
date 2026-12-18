# 실제 모집 공고 평가

[공고 20건](../evaluation/datasets/v1.0.0/notices.json) · [정규화 입력](../evaluation/datasets/v1.0.0/annotations.json) · [기대값](../evaluation/datasets/v1.0.0/expected.json) · [가상 프로필](../evaluation/datasets/v1.0.0/profile.json)

2024~2026년의 국내 모집 공고를 목적 표집했습니다. 마감 회귀 검사에 쓴 대학 공고 3건은 제외했습니다. 모집 당시를 가정한 시각을 사용하며 현재 모집 상태를 나타내지 않습니다.

## v0.4.4 회귀 검사

기존 20건을 보고 개선한 뒤 동일 사례로 검사했습니다. 독립 표본의 일반화 성능은 아직 측정하지 않았습니다. v1.0.0 파일과 v0.4.2 ZIP은 보존했습니다. 아래 결과는 [보관한 Qwen3 추출 초안](../evaluation/reference/qwen3-4b.json)의 재생입니다. **신규 모델 호출은 0회**이며 지시문 044의 효과는 따로 측정해야 합니다.

| 입력 경로 | 행동 일치 | 검증 실패 | 오추천 | 추천 누락 |
| --- | ---: | ---: | ---: | ---: |
| v0.4.2 Qwen3 추출 후 정책 | 2/14 | 9 | 0 | 3 |
| v0.4.4 혼합 분류와 기존 프로필 | 5/14 | 0 | 0 | 3 |
| v0.4.4 혼합 분류와 확장 프로필 | 9/14 | 0 | 0 | 3 |
| v0.4.4 키워드와 확장 프로필 | 9/14 | 0 | 0 | 3 |
| 기존 수동 분류와 기존 프로필 | 10/14 | 0 | 0 | 0 |
| 수동 분류에 추가 요건과 확장 프로필 적용 | 14/14 | 0 | 0 | 0 |

- 행동 평가에는 기준 마감, 준비 항목과 모집 시점을 제공합니다. 혼합 분류는 모델 초안을 원문 규칙과 대조합니다. 확장 프로필은 [기존 실험 가정](../evaluation/README.md)의 단국대, 2027년 8월을 추가합니다. R06의 졸업월과 R08~R10의 소속 제한을 대조해 4건이 보류에서 제외로 바뀌었습니다. **14/14는 수동 분류를 제공한 진단 결과**입니다.
- 혼합 분류는 R01~R03을 보류해 추천 대상 3건을 모두 놓쳤습니다. R11·R12도 제외 대신 보류했습니다. 자동 추천이 한 건도 없어 추천 정밀도는 정의되지 않습니다.
- 혼합 분류의 기존 항목 일치는 유형 20/20, 분야 15/20, 자격 13/20입니다. 추가 학교·졸업 필드는 기존 정답 스키마 밖에 있어 이 점수에서 제외했습니다.
- 자동 마감 입력은 13/14입니다. 신청 기간에 연도가 없는 R01을 비워 뒀습니다. 모호한 R15~R20은 모두 빈칸이었고 20건 중 오입력은 0건입니다. 확장 프로필의 혼합 분류에서 마감과 행동이 함께 일치한 공고는 9/14입니다.

재생을 재확인한 서비스 소스 해시(`engine_sha256`)는 `86ec30f350c9cdfd06d70efad1065f777739c7c904f1aac6a7169a7c70b35ee0`입니다. [호출 경로 테스트](../tests/test_recruitment044.py)는 모의 응답 34건과 모델 변경 시 중단을 검사합니다.

### 현재 버전 재실행

저장소 루트에서 `python -B -S evaluate_044.py` 또는 CHECK_044.cmd로 재생합니다. VERIFY_044.cmd 또는 준비된 Python 환경의 `python -B evaluate_044.py --qwen`은 20회 추출과 14회 별도 검토를 수행합니다. 모델 제안은 수동 분류와 추가 요건을 받은 독립 검토입니다. 두 모드 모두 `evaluation/results/EVAL_*.json`에 저장합니다. 실행 중단 시 `complete`가 false인 기록은 집계에서 제외합니다. 해시가 바뀐 데이터셋, 저장 응답 또는 실행 중 교체된 모델은 거부합니다.

## v0.4.2 기준 엔진의 단계별 성능

| 검사 | 키워드 및 규칙 | Qwen3 4B |
| --- | --- | --- |
| 과정 유형 일치 | 18/20 | 13/20 |
| 관심 주제 집합 일치 | 18/20 | 7/20 |
| 필수 자격 집합 일치 | 5/20 | 2/20 |
| 명확한 마감의 최종 입력 일치 | 4/14 | 4/14 |
| 불명확한 마감 빈칸 유지 | 6/6 | 6/6 |
| 추출한 분류를 정책에 넣었을 때 행동 일치 | 5/14 | 2/14 |

**마감.** 14건만 분 단위 시각을 확정할 수 있습니다. 오프라인 규칙은 자동 입력한 4건을 모두 맞혔고 10건을 놓쳤습니다. Qwen3 마감 인용이 채택된 건수는 2건입니다. 원문 보완을 거친 최종 입력과 구분합니다.

**행동.** 명확한 14건의 기대값은 추천 3건, 보류 5건, 제외 6건입니다. 모든 분류 방식에 기준 마감, 준비할 일 한 가지와 같은 프로필을 제공했습니다. 키워드 분류는 추천해야 할 3건을 모두 놓쳤고 나머지 11건 중 3건을 잘못 추천했습니다. 수동 분류를 정책에 입력하면 추천 3건이 모두 맞고 오추천은 0건이지만 전체 행동은 10/14입니다. 보류와 제외 사이에서도 오류가 발생합니다.

**모델 검토.** 저장된 실측은 추출 20회와 독립 검토 14회로 총 34회입니다. 검토에는 사람이 확인한 필드를 줬으며 모델 제안은 7/14였습니다. 추출 결과에 정책을 적용한 2/14는 다른 실험입니다. [실측 원본](../evaluation/reference/qwen3-4b.json)과 [오프라인 기준](../evaluation/reference/offline.json)에서 같은 공고 ID를 비교하세요.

## 실제로 잘못된 단계

**마감 인용.** 명확한 14건에서 원문에 없는 인용 8건(`not_in_source`), 검증하지 못한 인용 4건(`not_verified`), 채택 2건(R07·R14)이었습니다. R02·R11은 원문에서 보완해 최종 4건이 일치했습니다.

**추출 후 정책.** `INVALID` 9건을 실패로 포함했습니다. R02·05·06·07·10·13은 자격이 모순됐고, 그중 R10을 제외한 5건은 자격 9개를 모두 선택했습니다. R01·09·11은 유형이 `unknown`으로 남았습니다. 나머지 5건은 모두 보류했습니다. 행동이 맞은 R04·R14 중 R04도 카드 보유 확인을 이유로 들어 근거까지 맞았다고 볼 수 없습니다.

**확인된 입력의 독립 제안.** 추출 오류를 분리하기 위해 동일한 수동 입력과 가상 프로필을 제공했습니다.

| 기대 행동 | 모델 추천 | 모델 보류 | 모델 제외 | 정책 일치 |
| --- | ---: | ---: | ---: | ---: |
| 추천 3건 | 3 | 0 | 0 | 3/3 |
| 보류 5건 | 1 | 4 | 0 | 5/5 |
| 제외 6건 | 2 | 4 | 0 | 2/6 |

모델 제안의 추천 정밀도는 3/6, 재현율은 3/3입니다. R07·11·12의 오추천은 정책에서 각각 보류·제외·제외로 바로잡았습니다. R06·08·09·10은 모델과 정책 모두 보류했습니다. 기준 프로필·분류만으로 졸업월과 학교 제한을 충분히 표현하지 못했습니다.

<a id="field-study"></a>

## 필드별 대입 실험

[실험 일지 E10](DEVELOPMENT_LOG.md)에서 어떤 입력을 검증할지 결정하기 위해 수행했습니다. 기준 엔진, 프로필, 시각, 마감과 준비 항목은 고정했습니다. 각 열의 초안에 지정된 필드만 사람이 정리한 값으로 교체했습니다. 모델 호출은 0회입니다. **각 셀은 행동 일치 / 입력 검증 실패 / 오추천 / 추천 누락 건수**이며 각 조건의 분모는 14건입니다. 지표는 서로 겹칠 수 있습니다.

| 수동으로 교체한 항목 | Qwen3 초안 | 키워드 초안 |
| --- | ---: | ---: |
| 없음 | 2 / 9 / 0 / 3 | 5 / 0 / 3 / 3 |
| 유형 | 2 / 6 / 0 / 3 | 5 / 0 / 3 / 3 |
| 분야 | 2 / 9 / 0 / 3 | 4 / 0 / 4 / 3 |
| 자격 | 7 / 3 / 1 / 1 | 10 / 0 / 0 / 0 |
| 유형·분야 | 2 / 6 / 0 / 3 | 4 / 0 / 4 / 3 |
| 유형·자격 | 8 / 0 / 1 / 1 | 10 / 0 / 0 / 0 |
| 분야·자격 | 8 / 3 / 0 / 1 | 10 / 0 / 0 / 0 |
| 유형·분야·자격 | 10 / 0 / 0 / 0 | 10 / 0 / 0 / 0 |

자격 교체 효과가 가장 컸습니다. Qwen3 초안에서 자격만 고치면 R12를 잘못 추천했습니다. 유형까지 고쳐도 그 오추천은 남았습니다. 입력 검증 통과와 적절한 추천을 별개로 측정해야 합니다. 이는 입력을 교체한 진단이며 자동 추출기의 개선 폭을 예측하지 않습니다.

<details>
<summary>저장된 두 초안으로 16개 조건 재계산하기</summary>

저장소 루트에서 `cd evaluation` 후 `python -B -S`를 열어 아래 코드를 실행합니다. [기준 정책 호출](../evaluation/assess_eval.py)과 저장된 관측값만 사용합니다.

```python
from itertools import combinations
import json
from pathlib import Path
import assess_eval as ev

notices, ann, truth, keyword, profile = ev.datasets()
data = json.loads(Path("reference/qwen3-4b.json").read_bytes())
qwen = {r["id"]: r["extract"] for r in data["rows"]}
for count in range(4):
    for keys in combinations(("kind", "topics", "rules"), count):
        for name, drafts in (("qwen", qwen), ("keyword", keyword)):
            pairs = []
            for notice in notices:
                key = notice["id"]
                ref = ann[key]
                if not ref["confirmed_end"]:
                    continue
                fields = {**drafts[key], **{k: ref[k] for k in keys}}
                actual = ev.project(notice, ref, fields, profile)["action"]
                pairs.append((actual, truth[key]["action"]))
            assert len(pairs) == 14
            print(keys, name, sum(a == b for a, b in pairs),
                  sum(a == "INVALID" for a, b in pairs),
                  sum(a == "RECOMMEND" and a != b for a, b in pairs),
                  sum(b == "RECOMMEND" and a != b for a, b in pairs))
```

</details>

<a id="hybrid-study"></a>

## 혼합 분류의 보류 원인 진단

[실험 일지 E12](DEVELOPMENT_LOG.md)에서는 v0.4.4의 완성된 재생 결과에 수동 기준을 대입했습니다. 위 기준 엔진 실험과 달리 확장 프로필과 원문에서 얻은 학교·졸업 요건을 유지했습니다. 각 조건에서 같은 14건을 비교했습니다.

| 수동으로 교체한 항목 | 행동 일치 | 오추천 | 추천 누락 | 불일치 사례 |
| --- | ---: | ---: | ---: | --- |
| 없음 | 9/14 | 0 | 3 | R01~03, R11·12 |
| 분야 | 9/14 | 0 | 3 | R01~03, R11·12 |
| 자격 | 13/14 | 1 | 0 | R12 |
| 자격·분야 | 14/14 | 0 | 0 | 없음 |

R12의 추출 분야는 `ai_agent`, 수동 기준은 `other`였습니다. 자격을 확인하기 전에는 보류 상태가 분야 오탐을 가렸습니다. 14/14는 두 필드를 수동으로 교체했을 때의 진단 수치입니다. 자동 판단은 9/14이고 신규 추론은 수행하지 않았습니다.

<details>
<summary>저장소 루트에서 Python 표준 라이브러리로 재현하기</summary>

```python
from pathlib import Path
from tempfile import TemporaryDirectory
import evaluate_044 as ev

data, _ = ev.fixtures()
profile = dict(ev.board.profile(dict(data["profile"], **ev.EXTRA_PROFILE)), version=1)
with TemporaryDirectory() as folder:
    run, _ = ev.run(folder=Path(folder))

assert run["complete"] and run["mode"] == "replay" and run["calls"] == 0
for keys in [(), ("topics",), ("rules",), ("rules", "topics")]:
    errors = []
    for notice, row in zip(data["notices"], run["rows"], strict=True):
        assert notice["id"] == row["id"]
        if not row["end"]:
            continue
        ref = data["annotations"][row["id"]]
        fields = {**row["extract"], **{k: ref[k] for k in keys}}
        action = ev.assess(notice, ref, fields, profile)["decision"]
        if action != row["expected"]:
            errors.append((row["id"], action, row["expected"]))
    print(keys, errors)
```

</details>

## 오류를 읽는 방법

- R04·R05에서는 카드가 필요 없다는 부정 표현을 카드 과정으로 읽는 문제가 있었습니다.
- R07~R09에서는 재학 여부 외에도 전일 근무, 학교, 학과 등 추가 조건을 확인해야 합니다. 표현할 수 없는 조건은 보류로 남습니다.
- R18은 마감 표기가 충돌하는 사례입니다. 하나를 임의로 고르면 오답입니다.

단일 평가자가 기준을 만들었고 공고의 제목·요약·일부 발췌를 사용했습니다. 긴 원문, 이미지와 첨부파일까지 포함한 성능으로 일반화할 수 없습니다. 이 자료로 수정한 뒤에는 같은 20건을 회귀 검사에 쓰고 별도 표본에서 개선 여부를 평가해야 합니다.

## 기준 엔진 재실행과 전체 테스트

저장소 루트에서 `python -B -S evaluation/assess_eval.py`를 실행합니다. 모델을 호출하지 않고 마감 규칙을 재실행하며 보관한 브라우저 관측값으로 정책을 검증합니다. 새 브라우저 측정과 로컬 모델 측정은 [평가 실행 안내](../evaluation/README.md)를 따르세요.

Python 3.12와 잠금 파일에 지정된 패키지로 테스트합니다. 아래 PowerShell 명령은 활성화된 Python 환경을 사용합니다. 이미 의존성이 설치돼 있다면 첫 줄은 생략하세요. 테스트는 실제 모델을 호출하지 않습니다.

```powershell
python -m pip install -r engine/requirements-lock.txt
foreach ($folder in @('.', 'engine', 'evaluation')) {
    Push-Location $folder
    try {
        python -B -m unittest discover -s tests -q
        if ($LASTEXITCODE -ne 0) { throw "테스트 실패 ($folder)" }
    } finally {
        Pop-Location
    }
}
```

v0.4.4에서 서비스 53개, 엔진 56개, 평가 도구 11개로 총 120개 테스트를 통과했습니다. 이 중 [실측 검증 테스트](../evaluation/tests/test_published_results.py)는 저장된 공고 ID, 분류 점수, 기대 행동, 정책 계산과 집계를 대조합니다. 테스트 통과 수는 모델의 정답 건수와 별개입니다.
