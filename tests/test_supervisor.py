"""No services. Simulate failing validation subprocesses and a missing market checkpoint."""
import os
import json
from pathlib import Path
import runpy
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


class AcceptanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        root = Path(__file__).resolve().parents[1]
        source = root / "infra/supervisor.py"
        with TemporaryDirectory() as tmp, patch.dict(os.environ, CH_RUNTIME_ROOT=str(Path(tmp).resolve())):
            original = Path.cwd()
            try:
                path = shutil.copyfile(source if source.exists() else root / "demo", Path(tmp) / "demo")
                module = runpy.run_path(str(path))
                self.env = module["verify"].__globals__
                self.env["ROOT"] = Path(self.tmp.name)
            finally:
                os.chdir(original)

    def test_seed_stack_rejects_light_or_wrong_clock_before_mutation(self):
        mode = self.tmp.name
        with patch.dict(self.env, RUN=Path(mode), require_offline_ready=Mock(), get=Mock()):
            (Path(mode)/"mode").write_text("single backend assistant")
            with self.assertRaisesRegex(SystemExit, "双节点"):
                self.env["require_seed_stack"]()
            self.env["get"].assert_not_called()
            (Path(mode)/"mode").write_text("up")
            self.env["get"].return_value = '{"fixed":true,"now":"2027-01-01T10:00:00"}'
            with self.assertRaisesRegex(SystemExit, "固定演示时钟"):
                self.env["require_seed_stack"]()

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
        with patch.dict(self.env, print=Mock(), run=Mock(side_effect=[subprocess.CalledProcessError(1, ["mock"]), None])):
            checks = self.env["new_checks"]()
            self.assertFalse(checks.check("python", "early"))
            self.assertTrue(checks.check("python", "late"))
            with self.assertRaisesRegex(SystemExit, "early"):
                checks.finish()

    def simulate(self, failed, capture=True):
        calls = []
        def run(*args, **kwargs):
            calls.append(args)
            if failed in args:
                raise subprocess.CalledProcessError(17, args)
        with patch.dict(self.env, print=Mock(), run=run, require_offline_ready=Mock(),
                        rotate_logs=Mock(), stop=Mock(), start=Mock(), restart_stack=Mock()), \
                patch.object(subprocess, "check_output", return_value="{}"):
            checks = self.env["new_checks"]("test", capture)
            checks.step('prepare', lambda: None)
            self.env["verify"](checks, "test")
        if failed:
            with self.assertRaises(SystemExit):
                checks.finish()
        else:
            checks.finish()
        return checks, calls

    def test_failed_market_does_not_validate_against_a_previous_checkpoint(self):
        checks, calls = self.simulate("tests/market.py")
        self.assertTrue(any("tests/redeem_recovery.py" in args for args in calls))
        self.assertFalse(any("--restart-check" in args for args in calls))
        for name in ("market-rolling","market-restart","cross-store-trace"):
            self.assertEqual(["market"], checks.steps[name]["missing"])
        self.assertEqual("passed", checks.steps["purchase-trace"]["state"])

    def test_browser_failure_blocks_only_its_own_trace(self):
        previous = self.env["new_checks"]("test", True).folder
        stale = previous / "evidence/screens/browser.json"
        stale.parent.mkdir(parents=True)
        stale.write_text("{}")
        checks, calls = self.simulate("e2e")
        self.assertNotEqual(previous, checks.folder)
        self.assertFalse((checks.folder/"evidence/screens/browser.json").exists())
        self.assertFalse(any("purchase-trace" in args for args in calls))
        report = json.loads((checks.folder/"report.json").read_text())
        self.assertEqual("failed", report["state"])
        self.assertEqual(17, report["steps"]["browser"]["exit"])
        self.assertEqual({"state":"blocked", "missing":["browser"]}, checks.steps["purchase-trace"])
        for name in ("desk","events","product","guide-trace","metrics","cross-store-trace","final-ledger"):
            self.assertEqual("passed", checks.steps[name]["state"])

    def test_missing_tools_block_only_dependents(self):
        checks, _ = self.simulate("experiments/requirements.txt")
        for name in ("purchase","redeem","desk"):
            self.assertEqual(["driver-deps"], checks.steps[name]["missing"])
        self.assertEqual("passed",checks.steps["market"]["state"])

    def test_interrupted_or_unstarted_is_not_success(self):
        checks = self.env["new_checks"]("test", True)
        with self.assertRaises(SystemExit):
            checks.finish()
        self.assertEqual("not_run", checks.steps["browser"]["state"])
        self.assertEqual("failed", checks.report["state"])

    def test_complete_run_preserves_both_restart_checks(self):
        for capture in (True, False):
            checks, calls = self.simulate(None, capture)
            self.assertEqual(2, sum("--restart-check" in args for args in calls))
            self.assertEqual(capture, "purchase-trace" in checks.steps)

    def test_previous_run_is_not_selected_when_prepare_fails(self):
        self.env["new_checks"]("check")
        checks = self.env["new_checks"]("check")
        with patch.dict(self.env, print=Mock()), patch('traceback.print_exc'):
            self.assertFalse(checks.step("prepare",Mock(side_effect=SystemExit(9))))
        with self.assertRaises(SystemExit):
            checks.finish()
        self.assertEqual(checks.folder.name, (checks.folder.parent/"latest").read_text().strip())
        self.assertEqual(9,checks.steps["prepare"]["exit"])
        self.assertEqual("not_run",checks.steps["desk"]["state"])

    def test_idea_mode_does_not_spawn_java_or_build_a_second_app(self):
        with patch.dict(self.env,middleware=Mock(),start=Mock(),status=Mock(return_value=True),
                        run=Mock(),prepare_assistant=Mock(),print=Mock()), \
                patch.dict(os.environ,CLIMB_INSTANCE="test"):
            self.env["light"]("dev",False)
            self.env["start"].assert_not_called()
            self.env["run"].assert_not_called()
            self.env["light"]("dev",True)
            self.env["start"].assert_called_once_with("assistant",api="http://127.0.0.1:18740")
            self.env["start"].reset_mock()
            self.env["light"]("single",False)
            self.env["start"].assert_called_once_with("backend")
            self.env["run"].assert_called_once_with("mvn","-B","-ntp","clean","package")


class RuntimeRootTest(unittest.TestCase):
    def test_supervisor_setup_under_symlinked_tempdir(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        target = root / "private"
        target.mkdir()
        alias = root / "var"
        alias.symlink_to(target, target_is_directory=True)
        case = AcceptanceTest()
        self.addCleanup(case.doCleanups)
        with patch("tempfile.tempdir", str(alias)):
            case.setUp()
        self.assertEqual(Path(case.tmp.name).parent, alias)
        self.assertEqual(case.env["RUN"].parent.parent, target.resolve())
