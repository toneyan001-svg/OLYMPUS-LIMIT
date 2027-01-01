# SPDX-License-Identifier: MPL-2.0
"""Isolated 0.9 desktop safety, recovery and release verification contracts."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import io
import os
import secrets
import unittest
import zipfile
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from limit import Service,Vault,Problem
from safety import Safety,event_candidate
from history import History
from smart import Burst
import hello
import portable
import releases


class CenterTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory(dir=Path.cwd().parent)
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.docs=self.base/'docs'
        self.other=self.base/'other'
        self.drive=self.base/'removable'
        for path in (self.docs,self.other,self.drive):
            path.mkdir()
        self.file=self.docs/'example.txt'
        self.file.write_bytes(b'original test text')
        self.open()

    def open(self):
        self.app=Service(Vault(self.base/'profile'),lambda _:self.docs)
        self.addCleanup(self.app.close)
        self.f=self.app.folders
        self.s=self.f.safety

    def smart(self):
        self.key=self.f.smart_local(self.f.preview(self.docs))
        self.f.backup_tick()
        return self.key

    def test_thresholds_and_sustained_losses(self):
        items={str(i):(42,0) for i in range(10)}
        self.assertEqual(Burst(items,'high').observe(dict(list(items.items())[2:]),0)['reason'],'removed')
        self.assertIsNone(Burst(items,'normal').observe(dict(list(items.items())[2:]),0))
        self.assertIsNone(Burst(items,'low').observe(dict(list(items.items())[4:]),0))
        b=Burst({'m':(1,0),'a':(2,0)})
        b.marker='m'
        self.assertIsNone(b.observe({'m':(1,0)},0))
        self.assertEqual(b.observe({'m':(1,0)},3)['reason'],'loss')

    def test_sensor_alert_persists_and_rearm_needs_review(self):
        k=self.smart()
        self.s.sensitivity(k,'high')
        self.s.marker(k,True)
        marker=self.docs/self.s.option(k)['marker']['name']
        self.app.close()
        self.open()
        self.assertEqual(self.f.monitors[k].burst.level,'high')
        with self.f.mutex:
            marker.write_bytes(b'altered')
            self.f.check_changes(True)
        self.assertEqual(self.f.rules[k]['alert']['reason'],'marker')
        self.assertEqual(self.s.state['events'][0]['blocked'],2)
        self.assertNotIn(marker.name.encode(),self.s.path.read_bytes())
        with self.assertRaises(PermissionError):
            self.file.write_bytes(b'must not write')
        with self.assertRaises(Problem):
            self.f.local_action(k,'rearm')
        self.s.marker(k,False)
        self.f.local_action(k,'rearm')
        self.assertEqual(marker.read_bytes(),b'altered')
        self.assertEqual(Safety(self.f).state['events'][0]['reason'],'marker')

    def test_deleted_marker_while_offline(self):
        k=self.smart()
        self.s.marker(k,True)
        self.app.close()
        (self.docs/self.s.option(k)['marker']['name']).unlink()
        self.open()
        self.assertEqual(self.f.rules[k]['alert']['reason'],'marker')

    def test_revision_never_unlocks_original(self):
        k=self.f.protect_local(self.f.preview(self.docs))['id']
        name,original=self.s.document(k,self.file)
        self.assertTrue(self.s.save_edit(k,name,original,b'edited text'))
        self.assertEqual(self.file.read_bytes(),original)
        with self.assertRaises(PermissionError):
            self.file.write_bytes(b'must not write')
        r=self.f.history.list()[0]
        self.assertNotEqual(r['key'],k)
        output=self.f.history.restore(r['key'],r['uid'],self.other)
        self.assertEqual((output/name.name).read_bytes(),b'edited text')
        self.assertNotIn(b'edited text',self.f.history.path.read_bytes())
        working=self.s.working_copy(k,name,self.other)
        self.assertEqual((working/name.name).read_bytes(),original)
        with self.assertRaises(Problem):
            self.s.document(k,working/name.name)
        with self.assertRaises(Problem):
            self.s.working_copy(k,name,self.docs)

    def test_conflict_and_corrupted_latest_copy(self):
        k=self.smart()
        file,raw=self.s.document(k,self.file)
        self.file.write_bytes(b'updated')
        with self.assertRaises(Problem):
            self.s.save_edit(k,file,raw,b'old edit')
        self.assertFalse(self.s.diagnose()[k][1])
        with self.f.history.connect(True) as db:
            db.execute("UPDATE copies SET body=x'00'")
        self.assertTrue(self.s.diagnose()[k][1])

    def test_require_other_volume(self):
        with self.assertRaises(Problem):
            self.s.connect(self.smart(),self.drive,secrets.token_hex(20))
        self.assertFalse(list(self.drive.iterdir()))

    @patch('portable.distinct',return_value=True)
    def test_external_interruption_recovery_and_moved_folder(self,_):
        k=self.smart()
        pw=secrets.token_urlsafe(20)
        self.s.connect(k,self.drive,pw)
        original=next(self.drive.glob('*.limit'))
        expected=original.read_bytes()
        cfg=self.s.option(k)['disk']
        self.file.write_bytes(b'second copy after drive reconnect')
        self.f.backup(k)
        with patch('portable.os.fsync',side_effect=OSError('disconnected')):
            self.s.tick(True)
        self.assertIn(k,self.s.disk)
        self.assertEqual(list(self.drive.iterdir()),[original])
        self.assertEqual(original.read_bytes(),expected)
        self.assertEqual(self.s.option(k)['disk'],cfg)
        # Write succeeds, but receipt persistence is interrupted before commit.
        with patch.object(self.s,'update',side_effect=OSError('receipt interrupted')):
            self.s.tick(True)
        newer=next(p for p in self.drive.glob('*.limit') if p!=original)
        finished=newer.read_bytes()
        self.assertEqual(self.s.option(k)['disk'],cfg)
        self.assertIn(k,self.s.disk)
        newer.write_bytes(finished[:-1])
        self.s.tick(True)
        self.assertIn(k,self.s.disk)
        self.assertEqual(newer.read_bytes(),finished[:-1])
        newer.write_bytes(finished)
        moved=self.base/'moved'
        self.drive.rename(moved)
        self.drive.mkdir()
        with self.assertRaises(Problem):
            self.s.reconnect(k,self.drive)
        self.assertEqual(self.s.option(k)['disk'],cfg)
        self.assertFalse(list(self.drive.iterdir()))
        self.s.reconnect(k,moved)
        self.assertNotIn(k,self.s.disk)
        self.assertEqual(self.s.option(k)['disk']['path'],str(moved))
        self.assertEqual(len(list(moved.iterdir())),2)
        self.assertEqual((moved/newer.name).read_bytes(),finished)
        self.assertEqual((moved/original.name).read_bytes(),expected)
        result=portable.restore(self.f,moved/newer.name,pw,self.other)
        self.assertEqual((result/self.file.name).read_bytes(),self.file.read_bytes())
        self.app.close()
        self.open()
        self.s.tick(True)
        self.assertEqual(len(list(moved.iterdir())),2)
        self.assertNotIn(k,self.s.disk)

    @patch('portable.distinct',return_value=True)
    def test_encrypted_sync_restore_on_clean_profile_and_reconnect(self,_):
        k=self.smart()
        pw=secrets.token_urlsafe(20)
        self.s.connect(k,self.drive,pw)
        file=next(self.drive.glob('*.limit'))
        encrypted=file.read_bytes()
        self.assertNotIn(self.file.name.encode(),encrypted)
        self.assertNotIn(self.file.read_bytes(),encrypted)
        self.assertNotIn(pw.encode(),self.s.path.read_bytes())
        with self.assertRaises(Problem):
            portable.restore(self.f,file,pw+'x',self.other)
        with self.assertRaises(Problem):
            portable.decrypt(encrypted[:-1]+bytes([encrypted[-1]^1]),pw)
        self.app.close()
        self.open()
        self.s.tick(True)
        self.assertEqual(len(list(self.drive.iterdir())),1)
        self.file.write_bytes(b'new document')
        self.f.backup(k)
        self.s.tick()
        self.assertEqual(len(list(self.drive.glob('*.limit'))),2)
        self.drive.rename(self.base/'away')
        self.drive.mkdir()
        self.s.tick(True)
        self.assertIn(k,self.s.disk)
        self.assertFalse(list(self.drive.iterdir()))
        self.drive.rmdir()
        (self.base/'away').rename(self.drive)
        self.s.tick(True)
        self.assertNotIn(k,self.s.disk)
        self.s.disconnect(k)
        self.assertIsNone(self.s.option(k)['disk'])
        app=Service(Vault(self.base/'clean'),lambda _:None)
        self.addCleanup(app.close)
        output=portable.restore(app.folders,file,pw,self.other)
        self.assertEqual((output/self.file.name).read_bytes(),b'original test text')

    def test_external_restore_rejects_invalid_paths_before_creating_folder(self):
        for name in ('../unsafe','C:/unsafe','nul.txt','docs/a:stream','a. /file'):
            raw=io.BytesIO()
            with zipfile.ZipFile(raw,'w') as z:
                z.writestr(name,b'data')
            with self.assertRaises(Problem):
                History.restore_raw(raw.getvalue(),self.other)
            self.assertFalse(list(self.other.iterdir()))

    def test_event_correlation_requires_same_file_and_write(self):
        template='<Event><EventData><Data Name="ObjectType">File</Data><Data Name="ObjectName">{}</Data><Data Name="AccessMask">{}</Data><Data Name="ProcessName">C:\\tools\\editor.exe</Data></EventData></Event>'
        target={os.path.normcase(str(self.file))}
        self.assertFalse(event_candidate(template.format(self.file,'0x1'),target))
        self.assertFalse(event_candidate(template.format(self.other,'0x2'),target))
        self.assertEqual(event_candidate(template.format(self.file,'0x2'),target),'editor.exe')

    def test_invalid_preferences_preserved(self):
        self.smart()
        self.s.path.write_bytes(b'broken')
        state=Safety(self.f)
        self.assertTrue(state.fault)
        with self.assertRaises(Problem):
            state.save(hello=True)
        self.assertEqual(self.s.path.read_bytes(),b'broken')

    def test_windows_hello_interop_no_prompt(self):
        with ThreadPoolExecutor() as pool:
            self.assertTrue(pool.submit(hello.request,None,probe=True).result())
        with patch('hello.request',return_value=False):
            with self.assertRaises(Problem):
                hello.confirm(1)
        with patch('hello.request',return_value=True):
            self.assertTrue(hello.confirm(1))

    def test_detached_signature_binds_bytes_version_and_trusted_key(self):
        key=Ed25519PrivateKey.generate()
        path=self.other/'OLYMPUS-LIMIT-0.9.0.exe'
        path.write_bytes(b'inert test')
        def sign(version):
            Path(str(path)+'.sig').write_bytes(key.sign(releases.message(version,path)))
        sign('0.9.0')
        with self.assertRaises(Problem):
            releases.verify_release(path)
        with patch('releases.PUBLIC',key.public_key().public_bytes_raw().hex()):
            self.assertEqual(releases.verify_release(path),'0.9.0')
            path.write_bytes(b'changed')
            with self.assertRaises(Problem):
                releases.verify_release(path)
            sign('1.0.0')
            with self.assertRaises(Problem):
                releases.verify_release(path)
