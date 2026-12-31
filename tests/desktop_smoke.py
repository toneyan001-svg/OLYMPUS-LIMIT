"""Exercise closing the native window without changing user data or shortcuts."""
import sys
import secrets
import tempfile
from pathlib import Path
import tkinter as tk
from unittest.mock import patch
import win32event
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from limit import Service, Picker, Vault, STATIC
from desktop import Panel,request_show

with tempfile.TemporaryDirectory(dir=Path.cwd().parent) as tmp:
    base=Path(tmp)
    root=tk.Tk()
    root.withdraw()
    folder=base/'Example'
    folder.mkdir()
    file=folder/'example.txt'
    file.write_text('demo')
    v=Vault(base/'data')
    pw=secrets.token_urlsafe(24)
    v.setup(pw)
    p=Picker(root)
    app=Service(v,p)
    panel=Panel(root,app,STATIC/'mark.ico',lambda:None)
    try:
        assert panel.tray.visible
        for code,caption in [('en','Open LIMIT'),('hy','Բացել LIMIT-ը'),('ru','Открыть LIMIT')]:
            panel.buttons[code].invoke()
            root.update_idletasks()
            assert app.ready()['language']==code
            assert any(widget['text']==caption for widget,_ in panel.labels)
            assert 3*max(b.winfo_reqwidth() for b in panel.buttons.values())<=root.winfo_reqwidth()
        assert request_show(v.path)
        assert win32event.WaitForSingleObject(panel.event,400)==0
        token=app.handle('login',{'user':'owner','password':pw},'')['token']
        with patch.object(app.folders,'pick',return_value=folder):
            app.handle('protect',{'password':pw},token)
        root.update()
        root.tk.eval(root.protocol('WM_DELETE_WINDOW'))
        root.update()
        assert root.state()=='withdrawn'
        assert app.vault.locked and not app.sessions
        assert panel.tray.visible
        try:
            file.open('ab').close()
            raise AssertionError('write was allowed after close')
        except PermissionError:
            pass
        print('Native close: archive locked, sessions cleared, icon present, writes denied')
    finally:
        panel.shutdown()
    file.open('ab').close()
    print('Explicit stop released file')
