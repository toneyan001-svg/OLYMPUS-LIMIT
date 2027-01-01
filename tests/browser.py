# SPDX-License-Identifier: MPL-2.0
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
def language(page,code):
    page.locator(f'[data-act=language][data-id={code}]').click()
    expect(page.locator('html')).to_have_attribute('lang',code)
    expect(page.locator('[data-act=language][aria-pressed=true]')).to_have_attribute('lang',code)


def layouts(page):
    for code,title in [('en','Protection overview'),('hy','Պաշտպանության ամփոփում'),('ru','Обзор защиты')]:
        language(page,code)
        page.locator('.navline button[data-id=home]').click()
        expect(page.locator('h1')).to_have_text(title)
        save(page,'home-'+code)
        for width in (1024,768,390,320):
            page.set_viewport_size({'width':width,'height':820})
            for tab in ('home','settings','windows','team','audit','trash','review','lab','folder'):
                page.locator(f'.navline button[data-id={tab}]').click()
                page.locator(f'button.active[data-id={tab}]').wait_for()
                delta=page.evaluate("document.documentElement.scrollWidth - innerWidth")
                assert delta<=1,(code,width,tab,delta)
                if width==390 and tab=='home':
                    save(page,'mobile-'+code)
                if width==390 and tab=='folder' and code=='ru':
                    save(page,'phone')
        page.set_viewport_size({'width':1366,'height':862})


def login(page,url):
    page.goto(url)
    page.locator('[name=password]').fill(PW)
    click(page,'Войти')
    page.locator('.navline [data-id=folder]').click()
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
                language(page,'en')
                expect(page.locator('[name=password]')).to_have_value(PW)
                expect(page.locator('[name=password]')).to_have_attribute('type','password')
                page.locator('[name=confirm]').fill(PW+'x')
                click(page,'Create vault')
                expect(page.locator('.error')).to_have_text('Passwords do not match.')
                language(page,'hy')
                page.locator('[data-act=eye]').first.click()
                expect(page.locator('[name=password]')).to_have_attribute('type','text')
                page.locator('[data-act=eye]').first.click()
                click(page,'Ստեղծել պահոց')
                expect(page.locator('.error')).to_have_text('Գաղտնաբառերը չեն համընկնում։')
                language(page,'ru')
                page.locator('[name=confirm]').fill(PW)
                click(page,'Создать хранилище')
            else:
                login(page,url)
            page.locator('.navline').wait_for()
            save(page,'home')
            page.locator('.navline [data-id=folder]').click()
            page.wait_for_selector('#search')
            save(page,'empty')
            page.locator('#search').fill('ABC')
            language(page,'en')
            expect(page.locator('#search')).to_have_value('ABC')
            language(page,'ru')
            page.locator('#search').fill('')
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
            language(page,'hy')
            expect(page.locator('[data-pick]')).to_be_checked()
            language(page,'ru')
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
                click(page,'Обзор')
                expect(page.locator('.metric b')).to_have_text(['2','1','2','0'])
                save(page,'protected')
                language(page,'hy')
                save(page,'protected-hy')
                language(page,'en')
                save(page,'protected-en')
                language(page,'ru')
                click(page,'Папки Windows')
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
            layouts(page)
            click(page,'Настройки')
            click(page,'Запереть архив')
            click(page,'Запереть')
            page.locator('#auth').wait_for()
            language(page,'hy')
            page.reload()
            expect(page.locator('#auth h2')).to_have_text('Մուտք պահոց')
            save(page,'login-hy')
            language(page,'en')
            page.locator('[name=password]').fill('wrong-example-password')
            click(page,'Sign in')
            expect(page.locator('.error')).to_have_text('Could not open the vault. Check the owner password and database integrity.')
            language(page,'ru')
            login(page,url.split('#')[0])
            click(page,'Выйти')
            page.locator('#auth').wait_for()
            login(page,url.split('#')[0])
            assert page.locator('#files .item').count()==2
            assert not errs,errs
            print('Browser: setup, import, edit, restore, download, review, checkpoint, trash, lab, RU/EN/HY responsive layouts, logout & login OK')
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
