"""Read-only check on a running game. Block the write endpoint even if clicked."""
from main import server
from storage import Storage
from live import Relink
from unittest.mock import patch
from threading import Thread
from playwright.sync_api import sync_playwright

with patch.object(Relink,'apply_record',side_effect=AssertionError('No real write')) as guard:
    svc,url=server(Storage())
    Thread(target=svc.serve_forever,daemon=True).start()
    with sync_playwright() as p:
        b=p.chromium.launch(channel='msedge',headless=True)
        page=b.new_page(viewport={'width':1280,'height':720})
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(url)
        page.click('#connect')
        page.click('#yes')
        page.get_by_text('返回存档',exact=True).wait_for()
        page.wait_for_selector('#loading',state='hidden')
        for k in ['mastery','summons','gems','items']:
            page.click('[data-tab="'+k+'"]')
        page.select_option('#filter','wallet')
        print(page.inner_text('#rows'))
        page.click('#plus')
        page.click('#review')
        assert page.is_enabled('#apply') and page.is_hidden('#export')
        page.click('#apply')
        assert '离线' in page.inner_text('#yes')
        page.click('#cancel')
        page.click('#connect')
        page.click('#yes')
        page.get_by_text('连接游戏',exact=True).wait_for()
        print('errors',errors)
        assert not errors
        guard.assert_not_called()
        b.close()
    svc.shutdown()
    svc.server_close()
