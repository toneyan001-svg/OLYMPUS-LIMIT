# SPDX-License-Identifier: MPL-2.0
"""Version rotation, recovery, privacy, scheduler and smart alert regressions."""
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
import time
import zipfile
from limit import Service,Vault,Problem
from smart import Burst
from history import History


class BackupHistory(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory(dir=Path.cwd().parent)
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name).resolve()
        self.docs=self.p/'Sample'
        self.nested=self.docs/'Nested'
        self.nested.mkdir(parents=True)
        self.doc=self.nested/'private-test-name.txt'
        self.doc.write_bytes(b'unique initial data')
        self.destination=self.p/'Output'
        self.destination.mkdir()
        self.open()

    def open(self):
        self.app=Service(Vault(self.p/'profile'),lambda _:self.docs)
        self.addCleanup(self.app.close)
        self.f=self.app.folders
        self.h=self.f.history

    def start(self):
        self.key=self.f.smart_local(self.f.preview(self.docs))
        self.f.backup_tick()
        return self.h.list()[0]

    def save(self,data):
        self.doc.write_bytes(data)
        return self.f.copies_action(self.key,'now')

    def test_automatic_dedup_rotation_and_restore_after_removal(self):
        first=self.start()
        self.assertFalse(self.f.backup(self.key))
        for i in range(1,8):
            self.assertTrue(self.save(str(i).encode()))
        rows=self.h.list()
        self.assertEqual(len(rows),5)
        self.assertEqual(rows[-1]['uid'],first['uid'])
        self.f.local_action(self.key,'forget')
        self.app.close()
        self.open()
        self.assertFalse(self.f.rules)
        self.assertEqual(self.h.list(),rows)
        for r,expected in zip(rows,[b'7',b'6',b'5',b'4',b'unique initial data']):
            out=self.f.copies_action(self.key,'restore_version',uid=r['uid'],destination=self.destination)
            self.assertEqual((out/'Nested'/self.doc.name).read_bytes(),expected)
        self.assertEqual(self.doc.read_bytes(),b'7')
        self.assertEqual(len(list(self.destination.iterdir())),5)

    def test_scheduler_quiet_window_and_real_change(self):
        self.start()
        self.doc.write_bytes(b'more data')
        self.f.check_changes(True)
        self.f.backup_tick()
        self.assertEqual(len(self.h.list()),1)
        with patch('folders.QUIET',0):
            self.f.backup_tick()
        self.assertEqual(len(self.h.list()),2)
        self.f.copies_action(self.key,'auto_off')
        self.doc.write_bytes(b'edited again')
        self.f.check_changes(True)
        with patch('folders.QUIET',0),patch('folders.PERIODIC',0):
            self.f.backup_tick()
        self.assertEqual(len(self.h.list()),2)
        self.app.close()
        self.open()
        self.assertFalse(self.f.status()[0]['auto'])
        self.f.copies_action(self.key,'auto_on')
        self.assertEqual(len(self.h.list()),3)

    def test_background_without_manual_tick(self):
        self.key=self.f.smart_local(self.f.preview(self.docs))
        with patch('folders.QUIET',.25):
            for data,count in ((None,1),(b'next version',2)):
                if data:
                    self.doc.write_bytes(data)
                until=time.monotonic()+12
                while time.monotonic()<until and (self.f.history_revision<count):
                    time.sleep(.1)
                self.assertEqual(len(self.h.list()),count)

    def test_backup_error_keeps_prior_versions(self):
        self.start()
        for i in range(4):
            self.save(bytes([i]))
        prior=self.h.list()
        with patch('history.CAPACITY',1):
            with self.assertRaises(Problem):
                self.save(b'not fitting')
        self.assertEqual(self.h.list(),prior)
        self.assertTrue(self.f.status()[0]['backup_error'])
        self.assertTrue(self.f.backup(self.key))
        self.assertFalse(self.f.status()[0]['backup_error'])

    def test_corruption_detected_before_restore(self):
        row=self.start()
        raw=self.h.path.read_bytes()
        self.assertNotIn(b'unique initial data',raw)
        self.assertNotIn(self.doc.name.encode(),raw)
        self.assertNotIn(str(self.docs).encode(),raw)
        with sqlite3.connect(self.h.path) as db:
            db.execute('UPDATE copies SET body=?',(b'corrupt',))
        db.close()
        with self.assertRaises(Problem):
            self.f.copies_action(self.key,'restore_version',uid=row['uid'],destination=self.destination)
        self.assertFalse(list(self.destination.iterdir()))

    def test_swapped_versions_rejected(self):
        first=self.start()
        self.save(b'a verified second')
        with sqlite3.connect(self.h.path) as db:
            db.execute('UPDATE copies SET body=(SELECT body FROM copies ORDER BY seq DESC LIMIT 1) WHERE uid=?',
                       (first['uid'],))
        db.close()
        with self.assertRaises(Problem):
            self.h.read(self.key,first['uid'])

    def test_zip_new_file_only_and_no_restore_into_source(self):
        r=self.start()
        target=self.destination/'test.zip'
        self.f.copies_action(self.key,'zip_version',uid=r['uid'],destination=target)
        with zipfile.ZipFile(target) as z:
            self.assertEqual(z.read('Nested/'+self.doc.name),self.doc.read_bytes())
        with self.assertRaises(Problem):
            self.f.copies_action(self.key,'zip_version',uid=r['uid'],destination=target)
        with self.assertRaises(Problem):
            self.f.copies_action(self.key,'restore_version',uid=r['uid'],destination=self.nested)

    def test_burst_suspends_copies_and_retains_initial(self):
        for i in range(5):
            (self.docs/str(i)).write_bytes(b'demo')
        initial=self.start()
        for i in range(5):
            (self.docs/str(i)).write_bytes(b'changed')
        self.f.check_changes(True)
        self.assertTrue(self.f.status()[0]['alert'])
        self.f.backup_tick()
        with self.assertRaises(Problem):
            self.f.backup(self.key)
        self.assertEqual(self.h.list(),[initial])

    def test_pause_password_and_old_rules(self):
        key=self.f.protect_local(self.f.preview(self.docs))['id']
        self.assertFalse(self.f.status()[0]['auto'])
        self.f.copies_action(key,'auto_on')
        self.f.local_action(key,'pause')
        with self.assertRaises(Problem):
            self.f.copies_action(key,'now')
        self.f.set_control(True)
        uid=self.h.list()[0]['uid']
        for act in ('auto_off','now','delete_version','restore_version','zip_version'):
            with self.assertRaises(Problem) as cm:
                self.f.copies_action(key,act,uid=uid,destination=self.destination)
            self.assertEqual(cm.exception.status,403)
        self.f.copies_action(key,'delete_version',uid=uid,authorized=True)
        self.assertFalse(self.h.list())

    def test_stale_capture_is_discarded(self):
        self.start()
        original=History.prepare
        def moved(*args):
            prepared=original(*args)
            self.doc.write_bytes(b'different after capture')
            return prepared
        with patch.object(History,'prepare',side_effect=moved):
            with self.assertRaises(Problem):
                self.save(b'changed while busy')
        self.assertEqual(len(self.h.list()),1)


class Signals(unittest.TestCase):
    def test_small_folder_atomic_save_and_loss(self):
        initial={'file':(10,0)}
        b=Burst(initial)
        self.assertIsNone(b.observe({},1))
        self.assertIsNone(b.observe({'file':(4,2)},2))
        self.assertIsNone(b.observe({'file':(4,2)},4))
        self.assertIsNone(b.observe({},5))
        self.assertEqual(b.observe({},7)['reason'],'loss')

    def test_slow_changes_and_distinct_paths(self):
        files={str(i):(100,i) for i in range(12)}
        b=Burst(dict(files))
        for i in range(12):
            files[str(i)]=(11,20)
            signal=b.observe(dict(files),i*4)
            if i<11:
                self.assertIsNone(signal)
        self.assertEqual(signal['reason'],'slow')

    def test_new_temporary_files_only(self):
        docs={'stable':(20,0)}
        b=Burst(docs)
        current=dict(docs)
        current.update({str(i)+'.tmp':(3,1) for i in range(16)})
        self.assertIsNone(b.observe(current,1))
        self.assertIsNone(b.observe(docs,3))

    def test_large_drop(self):
        b=Burst({str(i):(6000,0) for i in range(3)})
        self.assertEqual(b.observe({str(i):(10,1) for i in range(3)},2)['reason'],'shrink')
