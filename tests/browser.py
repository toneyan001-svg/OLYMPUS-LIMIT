"""Local browser checks. Only creates an isolated temporary store."""
import os
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright, expect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from limit import server_for, Vault

PW='synthetic-test-words-781'
def click(page, text):
    page.get_by_role('button',name=text,exact=True).last.click()
def save(page,name):
    path=os.getenv('LIMIT_SHOTS')
    if path:
        page.screenshot(path=str(Path(path)/('limit-'+name+'.png')))
def login(page,url):
    page.goto(url)
    page.locator('[name=password]').fill(PW)
    click(page,'Войти')
    page.wait_for_selector('#search')
def test(url,desktop=False):
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM') or None)
        page=browser.new_page(viewport={'width':1366,'height':862})
        page.set_default_timeout(15000)
        errs=[]
        page.on('pageerror',lambda e:errs.append(str(e)))
        page.goto(url)
        try:
            if page.locator('#auth').wait_for(state='visible') is None and page.locator('[name=confirm]').count():
                save(page,'setup')
                page.locator('[name=password]').fill(PW)
                page.locator('[name=confirm]').fill(PW)
                click(page,'Создать хранилище')
            else:
                login(page,url)
            page.wait_for_selector('#search')
            save(page,'empty')
            click(page,'Импорт владельца')
            docs=['Договор аренды.txt','Ստուգում.txt','Agreements.txt']
            page.locator('[type=file]').set_input_files([dict(name=n,mimeType='text/plain',buffer=b'test example') for n in docs])
            page.locator('[name=password]').fill(PW)
            click(page,'Импортировать')
            click(page,docs[0])
            click(page,'Заменить')
            page.locator('[type=file]').set_input_files(dict(name='update.txt',mimeType='text/plain',buffer=b'edited'))
            click(page,'Продолжить')
            expect(page.locator('dialog')).not_to_be_visible()
            page.mouse.move(0,0)
            page.locator('#toast').wait_for(state='hidden',timeout=7500)
            save(page,'dashboard')
            click(page,docs[0])
            expect(page.locator('#title')).to_have_text(docs[0])
            save(page,'versions')
            click(page,'Вернуть')
            page.locator('dialog [name=password]').fill(PW)
            click(page,'Восстановить')
            expect(page.locator('dialog')).not_to_be_visible()
            with page.expect_download() as d:
                page.get_by_role('button',name='Скачать',exact=True).first.click()
            assert Path(d.value.path()).read_bytes()==b'test example'
            click(page,docs[1])
            click(page,'Защитить с первой правки')
            page.locator('dialog [name=password]').fill(PW)
            click(page,'Сохранить правило')
            expect(page.locator('dialog')).not_to_be_visible()
            click(page,docs[1])
            click(page,'В корзину')
            expect(page.locator('dialog [name=ask]')).to_be_checked()
            expect(page.locator('dialog [name=ask]')).to_be_disabled()
            click(page,'Отправить на проверку')
            expect(page.locator('dialog')).not_to_be_visible()
            page.locator('button[data-id=review]').click()
            page.locator('[data-pick]').check()
            click(page,'Одобрить выбранные')
            page.locator('dialog [name=password]').fill(PW)
            click(page,'Подтвердить')
            expect(page.locator('[data-pick]')).to_have_count(0)
            click(page,'Проверить изменения')
            page.locator('[name=password]').fill(PW)
            click(page,'Принять изменения')
            expect(page.locator('dialog')).not_to_be_visible()
            click(page,'Корзина')
            page.get_by_text(docs[1],exact=True).wait_for()
            click(page,'Папки Windows')
            if desktop:
                for button in ('Создать снимок','Запретить запись'):
                    click(page,button)
                    page.locator('dialog [name=password]').fill(PW)
                    click(page,'Выбрать папку')
                    expect(page.locator('dialog')).not_to_be_visible()
                expect(page.locator('#guardRows')).to_contain_text('Заблокировано файлов — 2')
                # Only the directory name belongs in the published demo screenshot.
                if os.getenv('LIMIT_SHOTS'):
                    page.locator('#toast').wait_for(state='hidden',timeout=8000)
                    page.locator('.item h3').evaluate_all(
                        "els => els.forEach(el => {el.textContent='… / '+el.textContent.split(String.fromCharCode(92)).pop()})")
                    save(page,'windows')
                click(page,'Сравнить')
                page.locator('dialog [name=password]').fill(PW)
                click(page,'Выбрать папку')
                expect(page.locator('dialog')).to_contain_text('Изменены · 0')
                click(page,'Закрыть')
                click(page,'Снять запрет')
                page.locator('dialog [name=password]').fill(PW)
                click(page,'Разблокировать')
                expect(page.locator('dialog')).not_to_be_visible()
            else:
                expect(page.get_by_text('Для выбора папки',exact=False)).to_be_visible()
            click(page,'Испытание')
            click(page,'Запустить испытание')
            page.get_by_text('Проверка пройдена').wait_for()
            save(page,'lab')
            for width in (1024,768,390,320):
                page.set_viewport_size({'width':width,'height':820})
                for tab in ('settings','windows','team','audit','trash','review','folder'):
                    page.locator(f'button[data-id={tab}]').click()
                    page.locator(f'button.active[data-id={tab}]').wait_for()
                    delta=page.evaluate("document.documentElement.scrollWidth - innerWidth")
                    assert delta<=1,(width,tab,delta)
                if width==390:
                    save(page,'phone')
            click(page,'Настройки')
            click(page,'Запереть архив')
            click(page,'Запереть')
            page.locator('#auth').wait_for()
            login(page,url.split('#')[0])
            click(page,'Выйти')
            page.locator('#auth').wait_for()
            login(page,url.split('#')[0])
            assert page.locator('#files .item').count()==2
            assert not errs,errs
            print('Browser: setup, import, edit, restore, download, review, checkpoint, trash, lab, responsive layout, logout & login OK')
        except Exception:
            print(page.locator('body').inner_text()[-1300:],errs)
            save(page,'error')
            raise
        finally:
            browser.close()

if __name__=='__main__':
    if len(sys.argv)>1:
        test(sys.argv[1])
    else:
        with TemporaryDirectory(dir=Path.cwd().parent) as temp:
            folder=Path(temp)/'Архив договоров'
            folder.mkdir()
            for name in ('Счёт.txt','Договор.txt'):
                (folder/name).write_text('fixture',encoding='utf8')
            app,server=server_for(Vault(Path(temp)/'vault'),picker=lambda action:str(folder))
            threading.Thread(target=server.run,daemon=True).start()
            try:
                test(app.first_url(),desktop=True)
            finally:
                server.close()
                app.close()
