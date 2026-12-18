"""Reuse a sibling Windows runtime without installing or modifying anything."""

import subprocess
from baseline import APP, ROOT, digest


def main():
    pin = digest(APP / "engine" / "requirements-lock.txt")
    candidates = [ROOT.parent]
    for base in (ROOT.parent, ROOT.parent.parent):
        candidates.extend(base / ("NextMove-" + tag)
                          for tag in ("042", "041", "040", "034", "032", "033", "035"))
    for folder in candidates:
        runtime = folder / ".runtime"
        exe = runtime / "Scripts" / "python.exe"
        marker = runtime / ".ready"
        if (
            not exe.is_file()
            or not marker.is_file()
            or marker.read_text().strip() != pin
        ):
            continue
        if subprocess.run(
            [str(exe), "-c", "import deepagents, langchain_core"],
            capture_output=True,
            check=False,
        ).returncode:
            continue
        print(folder.name, "환경 사용", flush=True)
        return subprocess.call(
            [str(exe), "-B", "-X", "utf8", str(ROOT / "assess_eval.py"), "--qwen"]
        )
    print(
        "저장소 루트에서 START_NEXTMOVE.cmd로 환경을 먼저 준비하세요."
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
