"""Local installation. No API credentials are needed or requested here."""

import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env_dir = root / ".runtime"
python = env_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
marker = env_dir / ".ready"
pin = hashlib.sha256((root / "engine/requirements-lock.txt").read_bytes()).hexdigest()


def setup():
    os.chdir(root)
    commands = {
        "--context046": [str(root / "evaluation/experiments/context_046.py"), "--run"],
        "--recruitment046": ["-m", "scripts.evaluate_046", "--qwen"],
        "--guard047": ["-m", "scripts.evaluate_047", "--run"],
        "--structured048": ["-m", "scripts.evaluate_048", "--run"],
        "--evidence049": ["-m", "scripts.evaluate_049", "--run"],
        "--base051": ["-m", "scripts.evaluate_051", "--model", "qwen3:4b"],
        "--base053": ["-m", "scripts.evaluate_053", "--model", "qwen3:4b"],
        "--small051": ["-m", "scripts.evaluate_051", "--model", "qwen3.5:4b"],
        "--small053": ["-m", "scripts.evaluate_053", "--model", "qwen3.5:4b"],
        "--large051": ["-m", "scripts.evaluate_051", "--model", "qwen3.5:9b"],
        "--holdout050": ["-m", "scripts.evaluate_050", "--run"],
        "--selective046": ["-m", "scripts.evaluate_046", "--selective"],
        "--verify": ["-m", "scripts.checks.verify_qwen"],
        "--clock": ["-m", "scripts.checks.clock_test", "--run"],
        "--seconds": ["-m", "scripts.checks.clock_test", "--run", "--seconds"],
    }
    entry = commands[sys.argv[1]] if len(sys.argv) > 1 else ["-m", "service.app"]
    for dirname in (
        "NextMove-041",
        "NextMove-040",
        "NextMove-034",
        "NextMove-032",
        "NextMove-033",
    ):
        prior = root.parent / dirname / ".runtime"
        exe = prior / "Scripts" / "python.exe"
        if (
            exe.exists()
            and (prior / ".ready").exists()
            and (prior / ".ready").read_text().strip() == pin
        ):
            if subprocess.run(
                [
                    str(exe),
                    "-c",
                    "from importlib.util import find_spec; assert find_spec('deepagents') and find_spec('langchain_core')",
                ],
                capture_output=True,
            ).returncode:
                continue
            print("NextMove | " + dirname + " Python 환경 재사용", flush=True)
            return subprocess.call([str(exe), "-X", "utf8", *entry])
    if not python.is_file():
        print("NextMove | 1/3   Python 환경을 만드는 중입니다.", flush=True)
        venv.create(env_dir, with_pip=True)
    if not marker.is_file() or marker.read_text().strip() != pin:
        print(
            "NextMove | 2/3   최초 실행용 패키지를 설치합니다. 몇 분 걸릴 수 있습니다.",
            flush=True,
        )
        for filename in ("requirements-lock.txt", "requirements.txt"):
            code = subprocess.call(
                [
                    str(python),
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "--only-binary=:all:",
                    "-q",
                    "-r",
                    "engine/" + filename,
                ]
            )
            if code == 0:
                break
            if filename == "requirements-lock.txt":
                print(
                    "전체 버전 고정 설치에 실패해 핵심 패키지 버전만 고정하여 재시도합니다."
                )
        else:
            print(
                "설치 오류입니다. 인터넷 연결과 Python 3.12(64비트) 설치 여부를 확인하세요."
            )
            return 1
        subprocess.check_call(
            [str(python), "-c", "import deepagents, langchain_google_genai, socksio"]
        )
        marker.write_text(pin)
    return subprocess.call([str(python), "-X", "utf8", *entry])


if __name__ == "__main__":
    try:
        sys.exit(setup())
    except (OSError, subprocess.CalledProcessError) as e:
        print(
            "설치에 실패했습니다.",
            type(e).__name__,
            "압축을 풀고 쓰기 가능한 짧은 경로에서 실행하세요.",
        )
        sys.exit(1)
