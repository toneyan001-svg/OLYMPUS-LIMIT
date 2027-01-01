# SPDX-License-Identifier: MPL-2.0
"""One synthetic archive per writer. Never use real data or a real password."""
from pathlib import Path
import os
from contextlib import ExitStack
from tempfile import TemporaryDirectory
from unittest.mock import patch
import argparse
import secrets
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]
FILES={
    'English.txt': b'OLYMPUS public test fixture\n',
    'docs/Пример.txt': 'Искусственные данные'.encode(),
    'docs/Օրինակ.txt': 'Փորձնական տվյալներ'.encode(),
    'binary.dat': bytes(range(256))*300,
    'empty.txt': b'',
}
# The fixture and password are intentionally public. No profile or key accompanies it.
PASSWORD='public-example-only-'+str(len(FILES))


def create(base,destination):
    from limit import Service,Vault
    docs=base/'docs'
    for name,data in FILES.items():
        item=docs/name
        item.parent.mkdir(parents=True,exist_ok=True)
        item.write_bytes(data)
    app=Service(Vault(base/'writer'),lambda _:docs)
    try:
        f=app.folders
        key=f.smart_local(f.preview(docs))
        f.backup_tick()
        with ExitStack() as stack:
            # Hosted Windows normally provides a separate system volume.
            # A local single-volume run only exercises the archive format.
            system=Path(os.environ['SystemRoot']).anchor
            if os.getenv('RUNNER_ENVIRONMENT')=='github-hosted' and system.lower()!=base.anchor.lower():
                drive=Path(stack.enter_context(TemporaryDirectory(dir=system)))
                print('Separate Windows volumes, production identity checks enabled')
            else:
                drive=base/'drive'
                drive.mkdir()
                stack.enter_context(patch('portable.distinct',return_value=True))
                print('One volume, simulated external destination')
            f.safety.connect(key,drive,PASSWORD)
            archive,=drive.glob('*.limit')
            destination.parent.mkdir(exist_ok=True,parents=True)
            with archive.open('rb') as src,destination.open('xb') as out:
                shutil.copyfileobj(src,out)
        print('Created synthetic encrypted file',destination.name)
    finally:
        app.close()


def check(base,source):
    from limit import Service,Vault,Problem
    import portable
    out=base/'restored'
    out.mkdir()
    incoming=base/'input'
    incoming.mkdir()
    sample=incoming/'test.limit'
    shutil.copyfile(source,sample)
    app=Service(Vault(base/'reader'),lambda _:None)
    try:
        for case in ('wrong-password','incomplete'):
            copy=sample
            password=PASSWORD+secrets.token_hex(4)
            if case=='incomplete':
                password=PASSWORD
                copy=incoming/'short.limit'
                copy.write_bytes(sample.read_bytes()[:-17])
            try:
                portable.restore(app.folders,copy,password,out)
            except Problem:
                pass
            else:
                raise AssertionError('Invalid archive accepted')
            assert not list(out.iterdir())
        folder=portable.restore(app.folders,sample,PASSWORD,out)
        assert folder.parent==out
        content={p.relative_to(folder).as_posix():p.read_bytes() for p in folder.rglob('*') if p.is_file()}
        assert content==FILES
        print('Clean restore',source.name,len(content),'files match exactly; wrong password and truncation wrote nothing')
    finally:
        app.close()


if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('action',choices=('write','write-previous','read'))
    action=args.parse_args().action
    old=ROOT/'build'/'baseline-090'
    if action=='write-previous' and not (old/'portable.py').is_file():
        raise SystemExit('Missing baseline checkout')
    sys.path.insert(0,str(old if action=='write-previous' else ROOT))
    import portable
    assert Path(portable.__file__).resolve().parent==(old if action=='write-previous' else ROOT)
    for mode in (('write-previous','write') if action=='read' else (action,)):
        path=ROOT/'build'/'transfer'/('synthetic-'+mode+'.limit')
        with TemporaryDirectory(dir=ROOT.parent) as tmp:
            (check if action=='read' else create)(Path(tmp).resolve(),path)
