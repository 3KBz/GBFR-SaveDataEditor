"""Desktop layout and interaction checks against a read-only snapshot.

From the project root in PowerShell:
    $env:PYTHONPATH='app'
    .\research\build\Scripts\python.exe tests\layout_check.py

No real game state is consulted. The only backed API calls are ping and load.
"""
from datetime import datetime
import threading
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from editor import Editor
from main import server
from storage import ROOT


SIZES = [(1366, 768), (1280, 720), (1024, 720), (1920, 1080)]
TABS = ('gems', 'summons', 'blessings', 'items', 'mastery')


class Snapshot:
    def __init__(self):
        path = next(ROOT.glob('backups/initial-*/SaveGames/SaveData1.dat'))
        self.data = dict(Editor(path.read_bytes()).public(), slot=path.name, token='read-only',
                         backups=[path.parent.parent.name], version=True,
                         time=datetime.fromtimestamp(path.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S'))

    def slots(self):
        return [self.data['slot']]

    def load(self, name):
        assert name == self.data['slot']
        return self.data


MEASURE = """() => {
    const faults = [];
    const rect = el => el.getBoundingClientRect();
    const label = el => el.id || el.dataset.u || el.className || el.tagName;
    const out = el => {
        const b = rect(el);
        return !b.width || !b.height || b.x < -1 || b.right > innerWidth + 1 ||
               b.y < -1 || b.bottom > innerHeight + 1;
    };
    const modal = document.querySelector('dialog[open]');
    const visible = modal ? 'dialog[open], #dialogBody .actions button, #dismiss' :
        'header, .brand img, .wordmark, .subtitle, #reload, #manualBackup, #history, #slot, #tabs button, #query, #filter, #rows, #detail, footer, #review';
    for (const e of document.querySelectorAll(visible)) {
        if(out(e)) faults.push('outside viewport: '+label(e));
    }
    const containers = modal ? '#modal, #dialogBody, .reviewList' :
        'body, header, nav, #workspace, #rows, #detail, .form, .effects, .row, .hero, .hero h2, footer';
    for (const e of document.querySelectorAll(containers)) {
        if(e.scrollWidth > e.clientWidth + 2) faults.push('horizontal overflow: '+label(e));
    }
    if(!modal) {
        const rows = document.querySelector('#rows');
        const pairs = [['.brand','#slot'], ['#tabs','#runState'], ['#query','#filter'], ['#guard','#review']];
        for(const [a,b] of pairs) {
            const x = rect(document.querySelector(a)), y = rect(document.querySelector(b));
            if(x.right>y.left+1 && x.top<y.bottom && x.bottom>y.top) faults.push('overlap: '+a+' '+b);
        }
        if(rect(rows).right > rect(document.querySelector('#detail')).left + 1) faults.push('columns overlap');
        for (const row of rows.querySelectorAll('.row')) {
            const b = rect(row);
            for(const cell of row.children) {
                const c = rect(cell);
                if(c.y < b.y - 1 || c.bottom > b.bottom + 1) faults.push('clipped row: '+label(row));
            }
        }
    }
    return faults.slice(0, 5);
}"""


def alter(page, selector):
    field = page.locator(selector)
    index = field.evaluate('(s) => [...s.options].findIndex(o => !o.selected && !o.disabled)')
    assert index >= 0, selector
    field.select_option(index=index)


def exercise(page, directory, width, height):
    size = f'{width}x{height}'
    page.set_viewport_size({'width': width, 'height': height})

    def inspect(tag, capture=True):
        page.mouse.move(2, 2)
        faults = page.evaluate(MEASURE)
        if capture or faults:
            page.screenshot(path=directory / f'{size}-{tag}.png', animations='disabled')
        assert not faults, (size, tag, faults)

    assert page.is_disabled('#review')
    for tab in TABS:
        page.click(f'[data-tab="{tab}"]')
        assert page.locator('.row.selected').count() == 1
        inspect(tab)
        if tab == 'gems':
            page.focus('.row.selected')
            for key, expected in [('ArrowDown', 1), ('ArrowUp', 0), ('End', -1), ('Home', 0)]:
                page.keyboard.press(key)
                assert page.locator('.row').nth(expected).evaluate(
                    """el=> el === document.activeElement && el.matches('.selected[aria-pressed="true"]')
                    && el.tabIndex===0 && el.matches(':focus-visible')"""), key
            assert page.locator('.row[tabindex="0"]').count() == 1
            assert page.locator('#rows').evaluate('el=>el.scrollTop<2')
        # Exercise the longest real name found in this particular inventory.
        longest = page.locator('.row .title strong').evaluate_all(
            '(els) => els.map(x=>x.textContent.trim()).sort((a,b)=>b.length-a.length)[0]')
        assert longest, tab
        page.fill('#query', longest)
        assert page.locator('.row.selected').count() == 1
        inspect(tab+'-long', width == 1024)
        page.fill('#query', '')
        page.locator('.row').first.click()
        if tab == 'gems':
            page.select_option('#filter', 'swap')
            alter(page, '#second')
            assert page.is_enabled('#undo') and page.is_enabled('#review')
            page.click('#undo')
            assert page.is_disabled('#review') and not page.locator('.row.pending').count()
            alter(page, '#shell')
        elif tab == 'summons':
            alter(page, '#main')
        elif tab == 'blessings':
            alter(page,'#blessType')
        elif tab == 'items':
            page.fill('#amount', '1' if page.input_value('#amount') != '1' else '2')
        else:
            alter(page, '#eff0')
        assert page.locator('.row.pending.selected').count() == 1
        assert page.is_enabled('#undo')
        assert page.locator('#mark.modified').count() == 1
        assert page.locator('#detail .edited').count() >= 1
        inspect(tab+'-changed', width == 1366)
    page.click('#review')
    assert page.locator('[data-drop]').count() == len(TABS)
    assert page.is_disabled('#apply')
    inspect('review')
    page.locator('[data-drop]').last.click()
    assert page.locator('[data-drop]').count() == len(TABS)-1
    page.click('#cancel')
    page.click('#clear')
    inspect('undo', False)
    page.click('#yes')
    assert page.is_disabled('#review') and page.is_disabled('#clear')
    page.click('#history')
    assert page.is_disabled('#restore')
    inspect('history', width == 1024)
    page.keyboard.press('Escape')
    page.wait_for_selector('dialog[open]', state='detached')
    print(size, 'OK', flush=True)


def run():
    directory = ROOT/'research'/'layout'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    directory.mkdir(parents=True)
    print('Screenshots:', directory, flush=True)
    srv, url = server(Snapshot())
    with patch('main.game_running', return_value=True), srv, sync_playwright() as p:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        browser = p.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(10000)
            errors = []
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.on('response', lambda res: errors.append(res.url) if res.status >= 400 else None)
            page.goto(url)
            page.wait_for_selector('#loading', state='hidden')
            page.evaluate('document.fonts.ready')
            assert page.title() == 'Granblue Fantasy: Relink'
            assert page.locator('.brand img').evaluate('img=>img.complete && img.naturalWidth>0')
            assert page.locator('.wordmark').evaluate("""el => {
                const family = getComputedStyle(el).fontFamily.split(',')[0].replace(/["']/g,'').trim();
                return [...document.fonts].some(font => font.family.replace(/["']/g,'') === family && font.status === 'loaded');
            }"""), 'Decorative title font failed to load'
            for size in SIZES:
                exercise(page, directory, *size)
            assert not errors, errors
        finally:
            browser.close()
            srv.shutdown()


if __name__ == '__main__':
    run()
