"""Check draft creation and export on a private temporary copy only."""
from pathlib import Path
import tempfile
from threading import Thread
import shutil
import json
from playwright.sync_api import sync_playwright
from main import server
from storage import Storage, ROOT
from editor import Editor

def run(root):
    src=root/'SaveGames'
    shutil.copytree(next(ROOT.glob('backups/initial-*/SaveGames')),src)
    path=src/'SaveData1.dat'
    original=path.read_bytes()
    before=Editor(original)
    files=Storage(root,src)
    svc,url=server(files)
    Thread(target=svc.serve_forever,daemon=True).start()
    with sync_playwright() as playwright:
        b=playwright.chromium.launch(channel='msedge',headless=True)
        page=b.new_page(viewport={'width':1280,'height':720})
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.set_default_timeout(9000)
        page.goto(url)
        def choose(k,q):
            page.click(f'[data-tab="{k}"]')
            page.click('#create')
            page.fill('#catalogQuery',q)
            page.locator('[data-template]').first.click()
            assert page.locator('.row.selected.pending').count()==1
            assert page.inner_text('#undo')=='取消新增'
        try:
            choose('gems','伤害上限Ⅴ＋')
            assert page.locator('#second option').count()>5
            page.select_option('#second',index=3)
            page.click('#undo')
            assert page.is_disabled('#review')
            choose('gems','伤害上限Ⅴ＋')
            if page.is_enabled('#sameTrait'):
                page.click('#sameTrait')
            assert page.input_value('#second')=='3696775008'
            choose('summons','罗兰 新版池')
            page.select_option('#bonus',label='能力伤害上限')
            page.select_option('#value','120')
            choose('blessings','畏惧 0131')
            page.select_option('#trait1',index=2)
            page.select_option('#trait2',page.input_value('#trait1'))
            page.click('#reload')
            page.wait_for_selector('#loading',state='hidden')
            assert page.locator('.row.pending').count()==1
            page.click('#review')
            assert page.locator('[data-drop]').count()==3
            page.click('#export')
            page.wait_for_selector('#openDir',timeout=20000)
            receipt=next(root.glob('exports/*/changes.json'))
            exported=Editor((receipt.parent/path.name).read_bytes())
            for edit in json.loads(receipt.read_bytes())['changes']:
                k=edit['kind']
                rows=[r for u,r in exported.rows[k].items() if u not in before.rows[k]]
                assert len(rows)==1 and not rows[0]['warning'],(k,rows)
                assert rows[0]['v']==edit['v'][:len(rows[0]['v'])]
                if k=='gems':assert rows[0]['main']==rows[0]['v'][1]==3696775008
                if k=='summons': assert rows[0]['key']==677927028
            assert not errors and original==path.read_bytes()
            print('Verified new sigil, summon, and duplicate-trait blessing',flush=True)
        except Exception:
            print(errors,page.locator('#dialogBody').text_content()[:350],page.inner_text('#loading'))
            raise
        finally:
            b.close()
    svc.shutdown()
    svc.server_close()

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=ROOT/'research') as d:
        run(Path(d))
