# SPDX-License-Identifier: MPL-2.0
"""Real Tk controls with a disposable profile. No browser, shortcuts or user documents."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import secrets
import sys
import time
import tkinter as tk
import win32event

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from limit import Picker,Service,Vault,STATIC
from desktop import Panel,request_show
from test_ntfs import create_personal_folder, personal_fixture


def main():
    with TemporaryDirectory(dir=Path.cwd().parent) as d:
        base=Path(d)
        folder=base/'Example'
        create_personal_folder(folder)
        item=folder/'example.txt'
        item.write_bytes(b'example')
        personal_fixture(folder,item)
        root=tk.Tk()
        root.withdraw()
        errors=[]
        root.report_callback_exception=lambda cls,exc,tb:errors.append(exc)
        v=Vault(base/'store')
        pw=secrets.token_urlsafe(24)
        app=Service(v,Picker(root))
        panel=Panel(root,app,STATIC/'mark.ico')
        arc=panel.archive
        panel.error=lambda exc:errors.append(exc)
        def settle():
            until=time.monotonic()+30
            root.update()
            while (panel.busy or (panel.state is None and not panel.closed)) and time.monotonic()<until:
                root.update()
                time.sleep(.01)
            root.update()
            if errors:
                raise errors[0]
            assert not panel.busy
        def click(name):
            panel.buttons[name].invoke()
            settle()
        def locked():
            try:
                item.open('ab').close()
            except PermissionError:
                return
            raise AssertionError('test file writable')
        try:
            assert panel.tray.visible and app.host is None
            assert request_show(v.path)
            assert win32event.WaitForSingleObject(panel.event,400)==0
            for code,label in [('en','Choose folder'),('hy','Ընտրել պանակ'),('ru','Выбрать папку')]:
                click(code)
                assert app.ready()['language']==code
                assert panel.buttons['choose']['text'].strip()==label
                click('settings')
                click('center')
                assert 'external' in panel.buttons and 'verify' in panel.buttons
                assert 'updates' in panel.buttons
                with patch('releases.latest_version',return_value='1.0.0') as check, \
                     patch('webbrowser.open') as launch,patch.object(panel,'prompt',side_effect=[None,{},None]):
                    click('updates')
                    check.assert_not_called()
                    click('updates')
                    check.assert_called_once_with()
                    launch.assert_not_called()
                click('folders')
            with patch('desktop.filedialog.askdirectory',return_value=''):
                click('choose')
            assert not panel.pending and not app.folders.status()
            with patch('desktop.filedialog.askdirectory',return_value=str(folder)):
                click('choose')
                click('cancel')
                click('choose')
            item.open('ab').close()
            click('hy')
            click('protect')
            click('center')
            click('check')
            assert app.folders.safety.report
            assert panel.buttons['marker'].instate(['disabled'])
            def save_draft():
                win=panel.modal
                if win:
                    for child in win.winfo_children():
                        if child.winfo_class()=='Text':
                            child.insert('end',' example')
                        if child.winfo_class()=='TButton' and child['style']=='primary.TButton':
                            child.invoke()
                            return
                root.after(30,save_draft)
            with patch('center_ui.filedialog.askopenfilename',return_value=str(item)):
                root.after(40,save_draft)
                panel.center.select(panel.records[0]['id'],panel.records[0],True)
                settle()
            assert panel.tab=='copies' and panel.copies.key.startswith('edit-')
            locked()
            click('folders')
            assert not v.db.exists() and not app.sessions and app.host is None
            locked()
            key=panel.records[0]['id']
            click('action'+key)
            item.open('ab').close()
            assert panel.records[0]['paused']
            click('action'+key)
            locked()
            root.tk.eval(root.protocol('WM_DELETE_WINDOW'))
            settle()
            assert root.state()=='withdrawn' and panel.tray.visible
            locked()
            with patch.object(panel,'prompt',return_value={}):
                with patch.object(arc,'menu',side_effect=lambda _,items:items[-1][1]()):
                    click('details'+key)
            item.open('ab').close()
            assert not app.folders.status()
            print('Native: RU/EN/HY, selection, cancel, one-click protection, pause, resume, close and remove OK')

            click('archive')
            with patch.object(panel,'prompt',side_effect=lambda *a,**kw:dict(password=pw,confirm=pw)):
                click('loginVault')
            assert arc.state['owner'] and not v.locked
            with patch('archive_ui.filedialog.askopenfilenames',return_value=(str(item),)), \
                 patch.object(panel,'prompt',return_value=dict(password=pw)):
                arc.import_files()
                settle()
            assert len(arc.rows)==1
            arc.tree.selection_set('0')
            click('cmd1')
            assert arc.section=='versions'
            arc.tree.selection_set('0')
            with patch('archive_ui.filedialog.asksaveasfilename',return_value=str(base/'copy.txt')):
                click('cmd0')
            assert (base/'copy.txt').read_bytes()==item.read_bytes()
            for tab in ('review','log','trash','docs','shots'):
                click(tab)
            with patch.object(panel,'prompt',return_value=dict(password=pw)), \
                 patch.object(app.folders,'pick',return_value=folder):
                click('cmd0')
            assert len(arc.rows)==1
            arc.tree.selection_set('0')
            with patch.object(panel,'prompt',return_value=dict(password=pw)), \
                 patch('archive_ui.filedialog.asksaveasfilename',return_value=str(base/'export.zip')):
                click('cmd2')
            assert (base/'export.zip').read_bytes()[:2]==b'PK'
            with patch.object(app.folders,'pick',return_value=folder):
                app.handle('protect',dict(password=pw),arc.token)
            panel.hide()
            settle()
            assert v.locked and not app.sessions and not arc.state and not arc.token
            locked()
            key=app.folders.status()[0]['id']
            with patch.object(panel,'prompt',return_value=dict(password=pw)):
                click('manage'+key)
            item.open('ab').close()
            assert v.locked and not app.sessions and not app.folders.status()
            assert app.host is None
            print('Native vault: create, import, history, export, snapshot, owner rules and sealing OK')
            panel.from_explorer(folder)
            settle()
            assert panel.pending and not app.folders.rules
            click('smart')
            assert panel.records[0]['observed']==1
            key=panel.records[0]['id']
            click('action'+key)
            locked()
            with patch.object(panel,'prompt',return_value={}):
                click('action'+key)
            item.open('ab').close()
            click('settings')
            with patch.object(panel,'prompt',return_value=dict(password=pw)):
                click('control')
            assert app.folders.control and not app.sessions and v.locked
            click('center')
            with patch.object(panel,'prompt',side_effect=[{},dict(password=pw)]),patch('hello.confirm',return_value=True) as confirmation:
                click('hello')
                assert confirmation.called and app.folders.safety.state['hello']
            with patch.object(panel,'prompt',side_effect=[{},dict(password=pw)]):
                click('hello')
                assert not app.folders.safety.state['hello']
            click('folders')
            with patch.object(panel,'prompt',side_effect=[{},None]):
                panel.forget_smart(panel.records[0])
                settle()
            assert app.folders.rules
            with patch.object(panel,'prompt',side_effect=[{},dict(password=pw)]):
                panel.forget_smart(panel.records[0])
                settle()
            assert not app.folders.rules and app.host is None
            print('Smart mode, manual lock, review, owner approval and cancel OK')
            panel.from_explorer(folder)
            settle()
            with patch.object(panel,'prompt',return_value=None):
                click('system')
            assert panel.pending and not app.folders.rules
            with patch.object(panel,'prompt',side_effect=[{},dict(password=pw)]):
                click('system')
            assert panel.records[0]['system_ok']
            key=panel.records[0]['id']
            locked()
            panel.copies.pick(key)
            settle()
            with patch.object(panel,'prompt',side_effect=[{},dict(password=pw)]):
                click('autosave')
            assert panel.records[0]['auto'] and 'recover0' in panel.buttons
            recovered=base/'restored'
            recovered.mkdir()
            with patch.object(panel,'prompt',side_effect=[{},dict(password=pw)]), \
                 patch('history_ui.filedialog.askdirectory',return_value=str(recovered)), \
                 patch('history_ui.messagebox.showinfo'):
                click('recover0')
            assert next(recovered.rglob('example.txt')).read_bytes()==item.read_bytes()
            with patch.object(panel,'prompt',side_effect=[{},dict(password=pw)]):
                click('autosave')
            assert not panel.records[0]['auto']
            click('folders')
            locked()
            print('Owner-approved automatic copies and native folder recovery OK')
            with patch.object(panel,'prompt',side_effect=[{},dict(password=pw)]):
                click('action'+key)
            assert not app.folders.rules
            item.open('ab').close()
            print('Native NTFS opt-in, cancel, owner approval and removal OK')
        finally:
            panel.shutdown()
        item.open('ab').close()


if __name__=='__main__':
    main()
