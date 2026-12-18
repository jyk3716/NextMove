"""No network, no key. Use the actual tool adapter and predetermined model responses."""

from unittest.mock import patch
from google.genai.models import Models
from run_gemini import ROOT, run, build_model, Meter, REPORT
from tests.mock_transport import responses
import tempfile, shutil

if __name__ == "__main__":
    print("OFFLINE ONLY | 테스트 응답 재생 · 실제 LLM 성능 평가 제외")
    with tempfile.TemporaryDirectory() as folder:
        from pathlib import Path

        with patch.object(
            Models,
            "generate_content",
            side_effect=responses([3, 4, 5, 6, 7, 10, 0, 1, 2]),
        ):
            code = run(
                Path(folder), build_model("placeholder-for-tests"), Meter(0), test=True
            )
        shutil.copyfile(
            Path(folder) / REPORT, ROOT / "evaluations" / "offline_results.json"
        )
        print("OFFLINE ONLY | evaluations/offline_results.json")
        raise SystemExit(code)
