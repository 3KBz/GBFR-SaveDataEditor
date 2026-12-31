"""Run the real UI against a disposable copy of the pre-edit backup, never a player slot."""
from pathlib import Path
import shutil
import threading
import tempfile
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from editor import Editor
from storage import Storage, ROOT, game_running
from main import server

def run(root):
    backup=next(ROOT.glob('backups/initial-*/SaveGames'))
    src=root/'SaveGames'
    shutil.copytree(backup,src)
    path=src/'SaveData1.dat'
    original=path.read_bytes()
    files=Storage(root,src)
    svc,url=server(files)
    threading.Thread(target=svc.serve_forever,daemon=True).start()
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='msedge',headless=True)
        page=browser.new_page(viewport={'width':1366,'height':820})
        page.set_default_timeout(8000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('console',lambda msg:print(msg.text[:100]) if msg.type=='error' else None)
        def capture(tag):
            page.screenshot(path=str(ROOT/'research'/('test-'+tag+'.png')))
        page.goto(url)
        page.wait_for_selector('#loading',state='hidden')
        page.click('#manualBackup')
        page.wait_for_selector('#openDir',timeout=18000)
        assert len(files.backups())==1
        page.click('#cancel')
        capture('gems')
        print('gems',page.locator('.row').count())
        def tab(k):
            page.click(f'[data-tab="{k}"]')
        def alter(sel):
            field=page.locator(sel)
            idx=field.evaluate('(s)=>[...s.options].findIndex(o=>!o.selected&&!o.disabled)')
            assert idx>=0,(sel,field.inner_text())
            field.select_option(index=idx)
        page.select_option('#filter','swap')
        page.select_option('#shell',label='伤害上限Ⅴ＋')
        assert page.locator('#shell option').count()==80
        assert page.locator('#second option').count()==80
        if page.is_enabled('#sameTrait'):
            page.click('#sameTrait')
        assert page.input_value('#second')=='3696775008'
        assert page.input_value('#lv')=='15' and page.is_disabled('#lv')
        page.select_option('#filter','special')
        page.locator('.row:not(.pending)').first.click()
        assert page.is_disabled('#shell')
        tab('summons')
        page.fill('#query','罗兰')
        page.click('[data-u="96"]')
        page.select_option('#bonus','3463497098')
        assert not errors
        assert '120%' not in page.inner_text('#value')
        assert page.locator('#pool option:checked').inner_text()=='高档池'
        page.select_option('#pool',label='新版池')
        page.select_option('#value','120')
        assert page.locator('#variant').count()==0
        assert page.input_value('#value')=='120'
        assert page.evaluate("view(kind,current)[4]===677927028")
        page.select_option('#bonus',label='攻击力')
        assert page.evaluate("view(kind,current)[4]===677927028")
        page.select_option('#bonus',label='能力伤害上限')
        assert '120%' in page.inner_text('#value')
        page.click('#undo')
        page.fill('#query','')
        alter('#main')
        alter('#bonus')
        if not page.is_disabled('#value'):
            alter('#value')
        capture('summons')
        tab('items')
        page.select_option('#filter','wallet')
        assert page.locator('.row').count()==2
        page.click('#plus')
        page.click('#undo')
        page.select_option('#filter','missing')
        page.click('#plus')
        page.click('#undo')
        page.select_option('#filter','all')
        page.fill('#query','锻武碎片')
        page.fill('#amount','407')
        assert page.locator('#amount').input_value()=='407'
        capture('items')
        tab('mastery')
        alter('#eff0')
        page.click('#best')
        page.set_viewport_size({'width':1280,'height':720})
        capture('mastery')
        page.click('#review')
        assert page.locator('.reviewList>div').count()==4
        capture('review')
        with page.expect_download() as download:
            page.click('#plan')
        plan=Path(download.value.path()).read_text(encoding='utf-8-sig')
        assert '持有道具' in plan and '上限突破' in plan and '召唤石' in plan and '因子' in plan
        assert page.is_disabled('#apply')==game_running()
        page.click('#export')
        page.wait_for_selector('#openDir')
        print('export',page.locator('#dialogBody h2').inner_text())
        exported=next(root.glob('exports/*/SaveData1.dat')).read_bytes()
        assert original!=exported and original==path.read_bytes()
        ed=Editor(exported)
        assert ed.rows['items'][0]['v']==[407]
        page.click('#cancel')
        with patch('main.game_running',return_value=False),patch('storage.game_running',return_value=False):
            page.click('#reload')
            page.wait_for_selector('#loading',state='hidden')
            page.click('#review')
            page.click('#apply')
            page.click('#yes')
            page.wait_for_selector('#dialogBody h2:text-matches("已应用到|已恢复")',timeout=18000)
            assert len(files.backups())==1
            assert path.read_bytes()==exported
            page.click('#cancel')
            page.click('#history')
            page.click('#restore')
            page.click('#yes')
            page.wait_for_selector('#dialogBody h2:text-matches("已应用到|已恢复")',timeout=18000)
            assert len(files.backups())==1
            assert path.read_bytes()==original
            print('apply and restore OK')
        print('errors',errors)
        assert not errors
        browser.close()
    svc.shutdown()
    svc.server_close()

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=ROOT/'research') as tmp:
        run(Path(tmp))
