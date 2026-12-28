"""Offline tests. No local process, socket or database is used."""
import json
import signal
import unittest
from unittest.mock import Mock, patch

import gateway as gw


class IsolationTest(unittest.TestCase):
    def test_late_initialization_preserves_lead_and_probe_phase(self):
        for now in (10, 13.75, 20.5, 112.01, 344.75):
            target = gw.next_target(10, now)
            self.assertGreaterEqual(target-now, 7)
            self.assertLess(target-now, 9)
            self.assertAlmostEqual((target-10) % 2, 1.75)

    def test_shared_marker_does_not_authorize_another_role(self):
        demo = {'owned': lambda name: 123, 'SERVICES': {'backend': (0, '', ['java', '-Dinstance', '-jar', 'a'])}}
        with patch.object(gw.subprocess, 'check_output', return_value='java -Dinstance -jar a --server.port=1'):
            with self.assertRaises(RuntimeError):
                gw.checked_pid(demo, 'backend')

    def test_pause_releases_first_node_even_if_second_stop_fails(self):
        calls = []

        def sender(stack, demo, name):
            def send(sig):
                calls.append((name, sig))
                if name == 'backend2' and sig == signal.SIGSTOP:
                    raise ProcessLookupError
            return send

        with patch.object(gw, 'jvm_signal', sender), patch.object(gw, 'until'):
            with self.assertRaises(ProcessLookupError):
                gw.pause({}, 'short', gw.time.monotonic()+2)
        self.assertEqual(calls[0], ('backend', signal.SIGSTOP))
        self.assertEqual(calls[-1], ('backend', signal.SIGCONT))

    def test_default_gateway_restored_after_failed_trial(self):
        cmd = ['caddy', 'run', '--config', 'Caddyfile']
        initial = cmd.copy()
        launched = []
        demo = dict(CADDY='Caddyfile', SERVICES={'gateway': (0, '', cmd)},
                    start=lambda name: launched.append(cmd.copy()), stop=Mock(), owned=lambda name: 123)
        with patch.object(gw, 'checked_pid'), patch.object(gw.Path, 'read_text') as config:
            config.return_value = '127.0.0.1:18749 127.0.0.1:18740 127.0.0.1:18744'
            with self.assertRaises(TimeoutError):
                gw.compare(demo, Mock(side_effect=TimeoutError))
        self.assertEqual(launched, [initial[:-1]+['Caddyfile.v11', '--adapter', 'caddyfile'], initial])
        self.assertEqual(cmd, initial)
        self.assertEqual(demo['stop'].call_count, 2)

    def test_bad_render_aborts_before_stopping_gateway(self):
        demo = dict(CADDY='Caddyfile', SERVICES={'gateway': (0, '', [])}, stop=Mock())
        with patch.object(gw.Path, 'read_text', return_value='127.0.0.1:18749'):
            with self.assertRaises(RuntimeError):
                gw.compare(demo, Mock())
        demo['stop'].assert_not_called()

    def test_interrupted_hold_restarts_only_the_stopped_role(self):
        demo = dict(stop=Mock(), start=Mock(), owned=lambda name: None)
        with patch.object(gw, 'checked_pid'), patch.object(gw, 'until'), \
                patch.object(gw.time, 'sleep', side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                gw.rolling(demo, 0)
        demo['stop'].assert_called_once_with(['backend2'])
        demo['start'].assert_called_once_with('backend2')


class EvidenceTest(unittest.TestCase):
    def test_event_selection_never_emits_credentials(self):
        probe = dict(ts=12.125, logger='http.handlers.reverse_proxy.health_checker.active',
                     host='127.0.0.1:18740', msg='HTTP request failed', error='secret timeout')
        error = dict(ts=13, logger='http.log.error', status=503, msg='no upstreams available',
                     request={'Authorization': 'secret'})
        lines = ['bad line', json.dumps(probe), json.dumps(error), json.dumps({'ts': 14, 'secret': True})]
        self.assertEqual(list(gw.events(lines)), [
            dict(atUs=12125000, instance=gw.PRIMARY, event='timeout'),
            dict(atUs=13000000, http=503, event='no_upstream')])

    def test_one_attempt_preserves_response_metadata_on_disconnect(self):
        def request(*args, record, **kwargs):
            record.update(http=503, endUs=5, error='IncompleteRead')
            raise ConnectionResetError

        transport = Mock(side_effect=request)
        row = gw.read_once(transport, 'short', 0)
        transport.assert_called_once()
        self.assertEqual((row['http'], row['error']), (503, 'IncompleteRead'))

    def test_only_correlate_known_client_ids(self):
        lines = [json.dumps(dict(ts=14, logger='http.log.error', status=502, duration=.123,
                                 request={'headers': {'X-Lab-Id': [hint]}}))
                 for hint in ('known', 'secret')]
        first, other = gw.events(lines, {'known'})
        self.assertEqual(first['durationMs'], 123)
        self.assertEqual(first['client'], 'known')
        self.assertNotIn('client', other)

    @staticmethod
    def row(port, start, end, kind='list', http=200):
        return dict(instance=port, startUs=start*1000, endUs=end*1000, result='ok' if http==200 else 'unavailable',
                    http=http, ms=end-start, kind=kind, lateMs=0)

    def test_fresh_recovery_excludes_inflight_reads(self):
        rows = [self.row(gw.PRIMARY, 0, 10), self.row(gw.SECONDARY, 10, 20), self.row(gw.PRIMARY, 40, 141),
                self.row(0, 120, 260, http=503), self.row(gw.PRIMARY, 150, 180), self.row(gw.SECONDARY, 160, 170)]
        times = dict(stopUs=30000, bothStoppedUs=31000, resumeUs=139000, resumedUs=140000)
        summary = gw.summarize(rows, times)
        self.assertTrue(summary['bothBeforeAndAfter'])
        self.assertEqual(summary['http503'], 1)
        self.assertEqual(summary['maxMs'], 140)
        self.assertEqual(summary['firstAfterResumeMs'], 30)

    def test_direct_probe_not_counted_as_gateway_traffic(self):
        rows = [self.row(gw.PRIMARY, 40, 45), self.row(gw.SECONDARY, 70, 85, 'direct'),
                self.row(gw.SECONDARY, 90, 106)]
        times = dict(stopUs=15000, exitedUs=30000, restartUs=60000, warmUs=85000)
        summary = gw.summarize(rows, times)
        self.assertEqual(summary['requests'], 2)
        self.assertTrue(summary['allToPrimary'])
        self.assertEqual(summary['directFromRestartMs'], 25)
        self.assertEqual(summary['routedFromRestartMs'], 46)
        self.assertFalse(gw.summarize(rows[1:], times)['allToPrimary'])


if __name__ == '__main__':
    unittest.main()
