"""No services. Simulate failing validation subprocesses and a missing market checkpoint."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


class AcceptanceTest(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        source = root / "infra/supervisor.py"
        with TemporaryDirectory() as tmp, patch.dict(os.environ, CH_RUNTIME_ROOT=tmp):
            original = Path.cwd()
            try:
                path = shutil.copyfile(source if source.exists() else root / "demo", Path(tmp) / "demo")
                module = runpy.run_path(str(path))
                self.env = module["verify"].__globals__
            finally:
                os.chdir(original)

    def test_recheck_precondition_only_and_never_allow_live(self):
        ready = self.env["require_offline_ready"]
        status = Mock(side_effect=[False, TimeoutError(), True])
        with patch.dict(self.env, status=status, get=Mock(return_value=b'{"mode":"offline"}'),
                        time=Mock(), print=Mock()):
            ready()
        self.assertEqual(3, status.call_count)
        with patch.dict(self.env, status=Mock(return_value=False), time=Mock(), print=Mock()):
            with self.assertRaises(SystemExit):
                ready()
        status = Mock(return_value=True)
        with patch.dict(self.env, status=status, get=Mock(return_value=b'{"mode":"live"}')):
            with self.assertRaises(SystemExit):
                ready()
        self.assertEqual(1, status.call_count)

    def test_failure_survives_subsequent_success(self):
        checks = self.env["Checks"]()
        with patch.dict(self.env, print=Mock(), run=Mock(side_effect=[subprocess.CalledProcessError(1, ["mock"]), None])):
            self.assertFalse(checks.check("python", "early"))
            self.assertTrue(checks.check("python", "late"))
            with self.assertRaisesRegex(SystemExit, "early"):
                checks.finish()

    def test_failed_market_does_not_validate_against_a_previous_checkpoint(self):
        checks = self.env["Checks"]()
        run = Mock(side_effect=[None, subprocess.CalledProcessError(1, ["mock"]), None])
        with patch.dict(self.env, print=Mock(), run=run, start=Mock(), stop=Mock()):
            self.assertFalse(self.env["concurrency"](checks, capture=True))
        self.assertIn("tests/redeem_recovery.py", run.call_args.args)
        self.assertEqual(run.call_count, 3)
        with self.assertRaisesRegex(SystemExit, "market.py"):
            checks.finish()
