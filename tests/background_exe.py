# SPDX-License-Identifier: MPL-2.0
"""Exercise the frozen executable in a private test profile, without registering logon."""
from pathlib import Path
import secrets
import subprocess
import tempfile
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from folders import FolderService
from vault import Vault
from test_ntfs import create_personal_folder, personal_fixture
def stop_fixture(proc):
    # End only the isolated child created by this test, including the one-file loader.
    if proc.poll() is None:
        subprocess.run(['taskkill.exe','/PID',str(proc.pid),'/T','/F'],stdout=subprocess.DEVNULL,check=True)
        proc.wait(timeout=10)

def may_write(p):
    try:
        with p.open('ab'):
            return True
    except PermissionError:
        return False

def main():
    executable=Path('dist/OLYMPUS-LIMIT.exe').resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=Path.cwd().parent) as t:
        base=Path(t)
        docs=base/'Example'
        docs.mkdir()
        item=docs/'contract.txt'
        item.write_bytes(b'example')
        vault=Vault(base/'private')
        password=secrets.token_urlsafe(24)
        vault.setup(password)
        manager=FolderService(vault,lambda _:docs,persistent=True)
        try:
            manager.dispatch('owner','protect',dict(password=password))
        finally:
            manager.close()
            vault.close()
        assert may_write(item)
        args=[str(executable),'--background','--data',str(vault.path)]
        quick=base/'Quick'
        quick.mkdir()
        quick_item=quick/'example.txt'
        quick_item.write_bytes(b'quick')
        smart=base/'Watching'
        smart.mkdir()
        samples=[smart/(str(i)+'.txt') for i in range(8)]
        for p in samples:
            p.write_bytes(b'original')
        permanent=base/'System'
        create_personal_folder(permanent)
        deep=permanent/'Sub'
        deep.mkdir()
        protected=deep/'protected.txt'
        protected.write_bytes(b'original')
        personal_fixture(permanent,deep,protected)
        for repetition in (1,2,3):
            if repetition==3:
                fresh=Vault(base/'fresh')
                manager=FolderService(fresh,lambda _:quick,persistent=True)
                try:
                    manager.protect_local(manager.preview(quick))
                    smart_key=manager.smart_local(manager.preview(smart))
                    system_key=manager.system_local(manager.preview(permanent))
                finally:
                    manager.close()
                    fresh.close()
                assert not fresh.db.exists()
                item=quick_item
                args=[str(executable),'--background','--data',str(fresh.path)]
            proc=subprocess.Popen(args,cwd=t,creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                end=time.monotonic()+35
                while may_write(item):
                    if proc.poll() is not None or time.monotonic()>end:
                        raise RuntimeError('Background startup failed.')
                    time.sleep(.25)
                assert item.read_bytes()==(b'example' if repetition<3 else b'quick')
                if repetition==3:
                    assert not fresh.db.exists()
                    from history import History
                    history=History(fresh.path)
                    until=time.monotonic()+15
                    while not history.list() and time.monotonic()<until:
                        time.sleep(.25)
                    first=history.list()
                    assert len(first)==1 and first[0]['key']==smart_key
                    assert history.read(smart_key,first[0]['uid'])[:2]==b'PK'
                    print('Encrypted automatic history available before edits.')
                    for f in samples[:5]:
                        f.write_bytes(b'edited document')
                    until=time.monotonic()+7
                    while may_write(samples[-1]) and time.monotonic()<until:
                        time.sleep(.1)
                    assert not may_write(samples[-1])
                    print('Packaged smart protection observed bulk edits and blocked a subsequent write.')
                if repetition==1:
                    duplicate=subprocess.Popen(args,cwd=t,creationflags=subprocess.CREATE_NO_WINDOW)
                    try:
                        assert duplicate.wait(timeout=22)==0
                    finally:
                        stop_fixture(duplicate)
                    assert not may_write(item)
            finally:
                stop_fixture(proc)
            assert may_write(item)
            if repetition==3:
                # There is no LIMIT process, guard or open archive in this test profile now.
                assert history.list()==first
                assert not may_write(protected)
                assert protected.read_bytes()==b'original'
                for change in (protected.unlink,lambda:protected.rename(deep/'moved'),lambda:(permanent/'new').touch()):
                    try:
                        change()
                    except PermissionError:
                        pass
                    else:
                        raise AssertionError('NTFS failed after forced process termination')
                reopened=Vault(fresh.path)
                manager=FolderService(reopened,lambda _:permanent,persistent=True)
                try:
                    assert next(r for r in manager.status() if r['id']==system_key)['system_ok']
                    manager.local_action(system_key,'forget')
                finally:
                    manager.close()
                    reopened.close()
                assert may_write(protected) and protected.read_bytes()==b'original'
                print('NTFS still enforced after forced exit. Verified removal restored access.')
            print(f'Background launch {repetition} restored guard before vault unlock. Shutdown released it.')

if __name__=='__main__':
    main()
