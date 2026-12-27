"""Offline lifecycle checks. No Docker, sockets or browser."""
from contextlib import nullcontext
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import MagicMock, Mock, patch

with patch.dict(os.environ, CH_RUNTIME_ROOT=str(Path(__file__).resolve().parents[1])):
    import desk


class Sessions(unittest.TestCase):
    def test_observer_reuses_one_reader_outside_ddl_and_drops_account(self):
        conn = MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        cur.rowcount = 1
        cur.fetchone.side_effect = [(0,), (2,), (4, 1, 1, 1)]
        with patch.object(desk, 'db') as ddl, patch.object(desk, 'connection', return_value=nullcontext(conn)) as open_db:
            with desk.observer() as read:
                desk.await_writers(8, 2, read)
                self.assertEqual(desk.balance(8, read), [4, 1, 1, 1])
                self.assertRaises(ValueError, read, 'SELECT 1; DELETE FROM cards')
                self.assertEqual(ddl.call_count, 1)
            self.assertEqual(ddl.call_count, 2)
            open_db.assert_called_once()
            create, drop = [c.args[0] for c in ddl.call_args_list]
            self.assertEqual(create.count('GRANT SELECT'), 4)
            self.assertNotIn('GRANT ALL', create)
            self.assertIn('REQUIRE SSL', create)
            self.assertIn(open_db.call_args.args[0], drop)

    def test_cleanup_timeout_cannot_replace_readiness_error(self):
        with patch.object(desk, 'db', side_effect=[None, TimeoutError('cleanup')]), \
                patch.object(desk, 'connection', side_effect=ValueError('wrong database')):
            with self.assertRaisesRegex(ValueError, 'wrong database') as error:
                with desk.observer():
                    self.fail('not ready')
            self.assertIn('TimeoutError', str(error.exception.__notes__))

    def test_missing_card_aborts_before_browser_and_rolls_back(self):
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = None
        with patch.object(desk, 'connection', return_value=nullcontext(conn)):
            with self.assertRaises(AssertionError):
                with desk.hold_card(9):
                    self.fail('unlocked')
        conn.rollback.assert_called_once()

    def test_held_row_released_on_assertion(self):
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (9,)
        with patch.object(desk, 'connection', return_value=nullcontext(conn)):
            with self.assertRaisesRegex(AssertionError, 'browser failed'):
                with desk.hold_card(9):
                    raise AssertionError('browser failed')
        conn.rollback.assert_called_once()

    def test_writer_count_is_a_real_deadline(self):
        with patch.object(desk.time, 'monotonic', side_effect=[1, 10]):
            self.assertRaisesRegex(AssertionError, 'waiting writers', desk.await_writers, 9, 2, lambda _: '1')


class Browser(unittest.TestCase):
    def test_truncated_checkpoint_is_not_success(self):
        child = Mock()
        with patch.object(desk, 'select', return_value=([1], [], [])), \
                patch.object(desk.os, 'read', side_effect=[b'{"step"', b'']):
            self.assertRaisesRegex(RuntimeError, 'truncated', list, desk.checkpoints(child))

    def test_stalled_partial_line_stops(self):
        with patch.object(desk, 'select', side_effect=[([1], [], []), ([], [], [])]), \
                patch.object(desk.os, 'read', return_value=b'{'):
            self.assertRaisesRegex(TimeoutError, 'stalled', list, desk.checkpoints(Mock()))

    def test_child_terminated_and_reaped_while_preserving_first_failure(self):
        child = Mock()
        timeout = subprocess.TimeoutExpired(['node'], 5)
        child.wait.side_effect = [timeout, timeout, -9]
        with patch.object(desk.subprocess, 'Popen', return_value=child):
            with self.assertRaisesRegex(RuntimeError, 'first error'):
                with desk.browser({}):
                    raise RuntimeError('first error')
        child.terminate.assert_called_once()
        child.kill.assert_called_once()
        child.stdout.close.assert_called_once()
        self.assertEqual(child.wait.call_count, 3)

    def test_child_nonzero_fails_even_with_all_checkpoints(self):
        child = Mock()
        child.wait.return_value = 1
        self.assertRaisesRegex(RuntimeError, 'exited 1', desk.stop_browser, child)


if __name__ == '__main__':
    unittest.main()
