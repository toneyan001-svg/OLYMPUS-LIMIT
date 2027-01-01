# SPDX-License-Identifier: MPL-2.0
"""Exercise the storage layer on disk, including restart and independent backup."""
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
import time
import shutil
import secrets
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from vault import Vault, change, commit_version, account, check_data

def disk():
    with TemporaryDirectory() as d:
        start=time.monotonic()
        v=Vault(Path(d)/'test')
        pw=secrets.token_urlsafe(22)
        v.setup(pw)
        with v.tx() as c:
            for user in ('anna','adam'):
                account(c,user,secrets.token_urlsafe(22),'editor')
            for i in range(1,1001):
                commit_version(c,change(c,'new',name=f'Doc-{i}.txt',data=str(i).encode()),'owner','owner')
        def replace(i):
            return v.dispatch('adam' if i%2 else 'anna','submit',dict(op='replace',doc=i,base=i,data='ZWRpdA=='))
        def batch(a,b):
            with ThreadPoolExecutor(max_workers=8) as pool:
                return list(pool.map(replace,range(a,b)))
        out=batch(1,501)
        v.close()
        v=Vault(v.path).unlock(pw)
        out+=batch(501,1001)
        n=sum('blocked' in x for x in out)
        assert n==990
        plan=v.dispatch('owner','plan',{})
        ids=[r['doc'] for r in plan['plan']]
        result=v.dispatch('owner','recover',dict(stamp=plan['stamp'],docs=ids,password=pw))
        assert result['count']==10
        backup=v.dispatch('owner','backup',{'password':pw})
        replay=Path(d)/'new-folder'
        replay.mkdir()
        shutil.copyfile(backup['path'],replay/'limit.secure.db')
        archive=Vault(replay).unlock(pw)
        assert archive.dispatch('owner','check',{})['count']==1020
        with archive.tx(False) as c:
            match=sum(check_data(v)==str(v['doc']).encode() for v in c.execute(
                    'SELECT v.* FROM versions v JOIN docs d ON d.head=v.id'))
        archive.close()
        v.close()
        assert match==1000
        print(f'Disk: 8 workers, 2 editors, reopened after 500. Blocked {n}, restored {len(ids)}, verified {match}/1000 from backup. {time.monotonic()-start:.2f}s')

if __name__=='__main__':
    disk()
