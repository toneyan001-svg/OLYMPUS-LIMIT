# SPDX-License-Identifier: MPL-2.0
"""Accelerated retention exercise. Synthetic data, no installed profile or real time claims."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from limit import Service,Vault


def main():
    with TemporaryDirectory(dir=Path.cwd().parent) as temp:
        p=Path(temp)
        work=p/'Example'
        out=p/'Restore'
        work.mkdir()
        out.mkdir()
        doc=work/'Report.txt'
        doc.write_bytes(b'0')
        def open_app():
            return Service(Vault(p/'profile'),lambda _:work)
        app=open_app()
        try:
            key=app.folders.smart_local(app.folders.preview(work))
            app.folders.backup_tick()
            first=app.folders.history.list()[0]['uid']
            for n in range(1,101):
                doc.write_bytes(str(n).encode())
                app.folders.copies_action(key,'now')
                if n%10==0:
                    app.close()
                    app=open_app()
                    rows=app.folders.history.list()
                    assert len(rows)==5 and rows[-1]['uid']==first
                    for row,i in zip(rows,[n,n-1,n-2,n-3,0]):
                        restored=app.folders.copies_action(key,'restore_version',uid=row['uid'],destination=out)
                        assert (restored/doc.name).read_bytes()==str(i).encode()
                    assert doc.read_bytes()==str(n).encode()
            assert len(list(out.iterdir()))==50
            print('100 edits, 10 profile restarts, 50 recovered versions matched, first retained')
        finally:
            app.close()


if __name__=='__main__':
    main()
