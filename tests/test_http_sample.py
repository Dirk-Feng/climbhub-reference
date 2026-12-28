"""Offline protocol regression. Run with python3 -m unittest discover -s tests -p test_http_sample.py."""
from http.client import IncompleteRead
import json
import unittest
from unittest.mock import patch
from http_sample import request


class Protocol(unittest.TestCase):
    def exchange(self,status,raw,headers=None,path='/pay'):
        self.row={}
        with patch('http_sample.HTTPConnection') as conn:
            reply=conn.return_value.getresponse.return_value
            reply.status=status
            reply.getheader.side_effect=(headers or {}).get
            if isinstance(raw,Exception):
                reply.read.side_effect=raw
            else:
                reply.read.return_value=raw
            try:
                return request(18749,path,'secret-token',{'requestId':'secret-key'},record=self.row)
            finally:
                conn.return_value.request.assert_called_once()
                conn.return_value.close.assert_called_once()
                self.assertNotIn('secret',json.dumps(self.row))
                self.assertGreaterEqual(self.row['ms'],0)
                self.assertEqual(self.row['http'],status)
                self.assertEqual(self.row['retries'],0)

    def test_proxy(self):
        for data in (b'',b'<html>secret</html>'):
            self.assertEqual(self.exchange(503,data),(0,503,{}))
            self.assertEqual(self.row['bytes'],len(data))
            self.assertEqual(self.row['result'],'unavailable')
            self.assertTrue(self.row['unknown'])
            self.assertTrue(self.row['error'])

    def test_invalid_success_or_interrupted_write(self):
        for data in (b'{}',b'xxx',IncompleteRead(b'abc'),TimeoutError(),ConnectionResetError()):
            with self.assertRaises((ValueError,IncompleteRead,OSError)):
                self.exchange(200,data)
            self.assertTrue(self.row['unknown'])
            self.assertEqual(self.row['result'],'client_error')

    def test_explicit_rejection(self):
        for code,msg,label in ((429,'繁忙','throttled'),(409,'已售罄','sold_out'),
                               (409,'限购','quota'),(403,'拒绝','other_rejection')):
            self.exchange(code,json.dumps(dict(message=msg)).encode())
            self.assertEqual(self.row['result'],label)
            self.assertFalse(self.row['unknown'])

    def test_receipt_and_degraded(self):
        h={'X-Instance':'18740','X-Request-Id':'secret','Server-Timing':'sql;dur=1.5, auth;dur=1'}
        self.exchange(200,b'{"replay":true,"card":{"orderId":4}}',h)
        self.assertEqual(self.row['result'],'replay')
        self.assertEqual(self.row['timings'],dict(sql=1.5,auth=1))
        self.assertIsNone(self.row['trace'])
        self.exchange(200,b'{"trace":{"status":"timeout"}}',h,'/chat')
        self.assertEqual(self.row['result'],'assistant_timeout')
