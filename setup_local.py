"""Local installation. No API credentials are needed or requested here."""

import sys
import os
import subprocess
from pathlib import Path
import hashlib
import venv

root = Path(__file__).resolve().parent
os.chdir(root)
env_dir = root / ".runtime"
python = env_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
marker = env_dir / ".ready"
pin = hashlib.sha256((root / "requirements-lock.txt").read_bytes()).hexdigest()


def setup():
    # Reuse the matching Windows venv in place, never write into the previous project.
    if sys.argv[1:] == ["--local"] and not python.is_file():
        previous = root.parent / "NextMove-032" / ".runtime"
        runtime = previous / "Scripts" / "python.exe"
        ready = previous / ".ready"
        if runtime.is_file() and ready.is_file() and ready.read_text().strip() == pin:
            print(
                "NextMove | 기존 0.3.2 Python 환경 재사용 · 결과는 0.3.5 폴더에 저장",
                flush=True,
            )
            return subprocess.call(
                [str(runtime), "-X", "utf8", str(root / "run_local.py")]
            )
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
                    filename,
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
    entry = {
        (): "run_gemini.py",
        ("--probe",): "run_gemini.py",
        ("--local",): "run_local.py",
        ("--offline",): "offline.py",
    }.get(tuple(sys.argv[1:]))
    if not entry:
        return 2
    print("NextMove | 3/3  ", entry, flush=True)
    return subprocess.call(
        [str(python), "-X", "utf8", entry]
        + (["--probe"] if sys.argv[1:] == ["--probe"] else [])
    )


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
