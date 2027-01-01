# SPDX-License-Identifier: MPL-2.0
"""Windows I/O regression using only inert temporary fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
import io
import secrets
import sys
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from folders import FolderService
from vault import Vault

def can_open_for_append(file):
    try:
        with file.open('ab'):
            return True
    except PermissionError:
        return False

def main():
    with TemporaryDirectory(dir=Path.cwd().parent) as tmp:
        sample=Path(tmp)/'Contracts'
        sample.mkdir()
        fixtures={}
        for i in range(1000):
            directory=sample/str(i//100)
            directory.mkdir(exist_ok=True)
            f=directory/f'Test-{i}.txt'
            fixtures[f]=f'Demonstration document {i}'.encode()
            f.write_bytes(fixtures[f])
        password=secrets.token_urlsafe(28)
        vault=Vault(Path(tmp)/'storage')
        vault.setup(password)
        folders=FolderService(vault,lambda _:str(sample))
        def call(action,**data):
            return folders.dispatch('owner',action,dict(password=password,**data))
        try:
            result=call('protect')
            assert result['files']==1000 and result['missed']==0
            with ThreadPoolExecutor(max_workers=8) as pool:
                assert not any(pool.map(can_open_for_append,fixtures))
            assert all(f.read_bytes()==raw for f,raw in fixtures.items())
            shot=call('snapshot')
            assert shot['count']==1000
            call('release',id=folders.status()[0]['id'])
            assert all(can_open_for_append(f) for f in fixtures)
            check=vault.backup(password)
            with zipfile.ZipFile(io.BytesIO(call('exportshot',id=shot['id']))) as archive:
                assert len(archive.namelist())==1000
                assert all(archive.read(f.relative_to(sample).as_posix())==raw for f,raw in fixtures.items())
            print('1000 of 1000 writers blocked, 1000 readable, 1000 released, 1000 snapshot files verified.')
        finally:
            folders.close()
            vault.close()

if __name__=='__main__':
    main()
