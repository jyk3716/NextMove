"""Launcher paths and source pins. No installs, model requests or personal data."""

import os
from subprocess import CompletedProcess
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from service import board, start


class Layout(unittest.TestCase):
    def test_root_paths(self):
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(board.ROOT, root)
        self.assertEqual(start.root, root)
        self.assertEqual(start.env_dir, root / ".runtime")
        self.assertTrue((root / "web/index.html").is_file())

    def test_launch_targets(self):
        # Pretend a compatible runtime is ready and inspect the command only.
        self.addCleanup(os.chdir, Path.cwd())
        targets = {
            "": ["-m", "service.app"],
            "--selective046": ["-m", "scripts.evaluate_046", "--selective"],
            "--recruitment046": ["-m", "scripts.evaluate_046", "--qwen"],
            "--guard047": ["-m", "scripts.evaluate_047", "--run"],
            "--structured048": ["-m", "scripts.evaluate_048", "--run"],
            "--evidence049": ["-m", "scripts.evaluate_049", "--run"],
            "--holdout050": ["-m", "scripts.evaluate_050", "--run"],
            "--clock": ["-m", "scripts.checks.clock_test", "--run"],
            "--seconds": ["-m", "scripts.checks.clock_test", "--run", "--seconds"],
            "--verify": ["-m", "scripts.checks.verify_qwen"],
            "--context046": [str(start.root / "evaluation/experiments/context_046.py"), "--run"],
        }
        marker = Path(self.enterContext(tempfile.TemporaryDirectory())) / ".ready"
        marker.write_text(start.pin, encoding="ascii")
        self.enterContext(patch.object(start, "marker", marker))
        self.enterContext(patch.object(start, "python", Path(sys.executable)))
        self.enterContext(patch("subprocess.run", return_value=CompletedProcess([], 1)))
        self.enterContext(patch("venv.create", side_effect=AssertionError))
        launch = self.enterContext(patch("subprocess.call", return_value=0))
        for flag, args in targets.items():
            with self.subTest(flag=flag), patch.object(sys, "argv", ["start.py", *flag.split()]):
                self.assertEqual(start.setup(), 0)
                launch.assert_called_once_with([str(start.python), "-X", "utf8", *args])
                launch.reset_mock()
                if args[0] == "-m":
                    self.assertIsNotNone(find_spec(args[1]))
                else:
                    self.assertTrue(os.path.isfile(args[0]))
