# SPDX-License-Identifier: MPL-2.0
"""No live network or floating versions in CI."""
import json
import unittest
from unittest.mock import patch
import releases
from vault import Problem


def feed(version):
    return dict(tag_name='v'+version,draft=False,prerelease=False,
                assets=[dict(name='OLYMPUS-LIMIT-'+version+'.exe'+suffix,state='uploaded')
                        for suffix in ('','.sig')])


class Updates(unittest.TestCase):
    def query(self,value,status=200):
        with patch('releases.HTTPSConnection') as client, patch('limit.VERSION','0.9.0'):
            conn=client.return_value
            reply=conn.getresponse.return_value.__enter__.return_value
            reply.status=status
            reply.read.return_value=value if isinstance(value,bytes) else json.dumps(value).encode()
            try:
                return releases.latest_version()
            finally:
                client.assert_called_once_with('api.github.com',timeout=10)
                conn.request.assert_called_once_with('GET','/repos/toneyan001-svg/OLYMPUS-LIMIT/releases/latest',
                    headers={'User-Agent':'Olympus-Limit','Accept':'application/vnd.github+json'})
                conn.close.assert_called_once()
                if status!=200:
                    reply.read.assert_not_called()
                else:
                    reply.read.assert_called_once_with(releases.MAX_METADATA+1)

    def test_numeric_versions(self):
        self.assertEqual(self.query(feed('0.10.0')),'0.10.0')
        self.assertEqual(self.query(feed('1.0.0')),'1.0.0')
        for v in ('0.9.0','0.8.19'):
            self.assertIsNone(self.query(feed(v)))

    def test_unavailable_is_not_a_success(self):
        for status in (301,403,404,429,503):
            with self.assertRaises(Problem):
                self.query(feed('1.0.0'),status)
        good=feed('1.0.0')
        for bad in (b'bad',b' '*releases.MAX_METADATA+b'1',None,[],{},
                    dict(good,draft=True),dict(good,prerelease=True),
                    dict(good,assets=good['assets'][:1]),dict(good,assets=feed('0.8.0')['assets']),
                    feed('1.0.0-rc1'),feed('1.00.0'),feed('1.0.0/other'),feed('1.0.0\n')):
            with self.assertRaises(Problem):
                self.query(bad)
        with patch('releases.HTTPSConnection',side_effect=TimeoutError),self.assertRaises(Problem):
            releases.latest_version()
