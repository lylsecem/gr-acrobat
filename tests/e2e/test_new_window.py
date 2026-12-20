# 拖出标签页 in 查看, in the real program, as in WPS: a document tab dragged off the tab bar and let go over the page opens
# its document in a window of its own (at the page it was showing) and leaves the first window; let go on the bar,
# nothing happens; with one document nothing drags. The tab's right-click menu has 在新窗口中打开 too. A protected PDF
# goes with its password (not asked again); a file picked in the page goes as its bytes. 批注 not saved are asked about
# first (取消 keeps the tab). Files from Explorer still go to the first window. On Windows the windows are also closed as
# their × does (WM_CLOSE): a new window just closes (asking first about its 批注) and the program goes on; with the first
# window closed, the one left gets the next file. Also on Windows: all the window's own text is in fonts its CSS names, so
# no window waits for Windows to search its fonts (font_searches).
import ctypes, os, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from pypdf import PdfReader
from helpers import App, FIX, Report, display, out_dir

D = out_dir('new-window-files')
for src, name in [('doc1.pdf', 'report.pdf'), ('doc2.pdf', 'notes.pdf'), ('landscape.pdf', 'wide.pdf'),
                  ('locked.pdf', 'locked.pdf'), ('img/diagram.png', 'diagram.png')]:
    shutil.copy(FIX / src, D / name)
WIN = os.name == 'nt'
r = Report()
check = r.check


def titled(pid, title):
    """The program's visible windows with this title (Windows)."""
    u = ctypes.windll.user32
    found = []
    def each(hwnd, _):
        owner = ctypes.c_ulong()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            u.GetWindowTextW(hwnd, buf, 512)
            if buf.value == title:
                found.append(hwnd)
        return True
    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(each), 0)
    return found


def shown(pid):
    """The program's windows on screen (Windows). Not a tooltip, which clicks go through (WS_EX_TRANSPARENT): one comes up
    when the real mouse happens to rest over the test's window."""
    u = ctypes.windll.user32
    found = []
    def each(hwnd, _):
        owner = ctypes.c_ulong()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(hwnd) and not u.GetWindowLongW(hwnd, -20) & 0x20:
            found.append(hwnd)
        return True
    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(each), 0)
    return found


GENERIC = {'system-ui': 'segoe ui', 'sans-serif': 'arial', 'serif': 'times new roman', 'monospace': 'consolas'}


def font_searches(p):
    """The window's own text drawn in a font its CSS doesn't name (Windows). Windows finds such a font by searching all
    the installed ones when a window is first laid out: about 0.3 s before anything shows, at start and for each tab
    dragged out (ไทย on the language buttons did this). A document's own text (the selectable text layer) is left out."""
    cdp = p.context.new_cdp_session(p)
    cdp.send('DOM.enable')
    cdp.send('CSS.enable')
    found = []
    def visit(n):
        """The fonts named in n and inside it. The fonts Chromium reports for an element include those of the elements in it,
        so one is fine when named there. The program's own fonts (vendor/fonts) are never searched for."""
        attrs = dict(zip(n.get('attributes', [])[::2], n.get('attributes', [])[1::2]))
        if attrs.get('id') == 'textLayer':
            return set()
        named = set()
        for c in n.get('children', []):
            named |= visit(c)
        if n.get('nodeType') != 1:
            return named
        style = {s['name']: s['value'] for s in cdp.send('CSS.getComputedStyleForNode', {'nodeId': n['nodeId']})['computedStyle']}
        own = [f.strip().strip('"\'').lower() for f in style.get('font-family', '').split(',')]
        named |= set(own) | {GENERIC[g] for g in own if g in GENERIC}
        what = n['nodeName'].lower() + ''.join(f'[{k}={attrs[k]}]' for k in ('id', 'class', 'data-lang') if k in attrs)
        for f in cdp.send('CSS.getPlatformFontsForNode', {'nodeId': n['nodeId']})['fonts']:
            if not f.get('isCustomFont') and f['familyName'].lower() not in named:
                found.append(f'{what}: {f["familyName"]}')
        return named
    visit(cdp.send('DOM.getDocument', {'depth': -1})['root'])
    cdp.detach()
    return found


def close_titled(pid, title):
    """WM_CLOSE to the window with this title, as clicking its × does."""
    found = titled(pid, title)
    for h in found:
        ctypes.windll.user32.PostMessageW(h, 0x0010, 0, 0)
    return len(found)


with display(), sync_playwright() as pw:
    app = App('new-window')
    app.start(D / 'report.pdf')
    try:
        b, pg = app.page(pw)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        ev = pg.evaluate
        drawn = 'state.pdfDoc && document.querySelector("#pageCanvas").width > 0'
        tabs = lambda p: p.evaluate('[...document.querySelectorAll(".doc-tab")].map(t => t.querySelector(".doc-tab-name").textContent + (t.classList.contains("active") ? "*" : ""))')
        pg.wait_for_function('typeof state !== "undefined" && ' + drawn, timeout=30000)   # (the page may not have run yet)
        ev('() => { localStorage.setItem("ocrOffered", "1"); document.querySelector("#ocrCard").hidden = true; }')
        known = [pg]
        first_hwnd = shown(app.proc.pid)[0] if WIN else None
        if WIN:
            searched = font_searches(pg)
            check('window_text_needs_no_font_search', not searched, searched[:5])

        def new_page():
            """The window that just opened (its page)."""
            end = time.time() + 30
            while time.time() < end:
                for c in b.contexts:
                    for x in c.pages:
                        if 'index.html' in x.url and x not in known:
                            known.append(x)
                            x.on('pageerror', lambda e: errs.append(str(e)))
                            return x
                pg.wait_for_timeout(200)
            raise RuntimeError('no new window')

        def windows_open():
            """The windows with documents (not the one made ahead, hidden and empty, while a tab is dragged; its page
            can't tell it is hidden: with backgroundThrottling off Electron always says visible)."""
            return len([x for c in b.contexts for x in c.pages if 'index.html' in x.url and not x.is_closed()
                        and x.evaluate('typeof docs !== "undefined" && docs.length > 0')])

        def centre(p, sel):
            return p.evaluate(f'(() => {{ const r = document.querySelector({sel!r}).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()')

        def press(p, label):
            p.wait_for_selector('#askDlg:not([hidden])', timeout=10000)
            p.evaluate('(l) => { [...document.querySelectorAll("#askActions button")].find(b => b.textContent === l).click(); }', label)

        def menu(p, nth):
            p.click(f'.doc-tab >> nth={nth}', button='right')
            return p.evaluate('[...document.querySelectorAll(".ctx .ctx-item > span")].map(s => s.textContent)')

        def pick(p, label):
            p.evaluate('(l) => { [...document.querySelectorAll(".ctx-item")].find(b => b.textContent.includes(l)).click(); }', label)

        def draw(p):
            """A line drawn with 随意画: a 批注 not saved yet."""
            p.click('#annBtn')
            p.evaluate('setAnnTool("ink")')
            x, y = centre(p, '#pageCanvas')
            p.mouse.move(x - 80, y); p.mouse.down()
            for k in range(1, 9):
                p.mouse.move(x - 80 + k * 20, y + (k % 2) * 10)
            p.mouse.up()
            p.wait_for_function('(activeDoc().annOps || []).length > 0', timeout=10000)

        # ---- one document: its tab doesn't drag
        x, y = centre(pg, '.doc-tab')
        pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x, y + 250, steps=8)
        check('one_document_no_drag', ev('!document.querySelector(".tab-ghost")'))
        pg.mouse.up()

        app.start(D / 'notes.pdf')
        pg.wait_for_function('docs.length === 2 && state.fileName === "notes.pdf" && ' + drawn, timeout=30000)
        pg.click('.doc-tab >> nth=0'); pg.wait_for_function('state.fileName === "report.pdf"')
        ev('renderMainPage(4)'); pg.wait_for_function('state.currentPage === 4 && ' + drawn)

        # ---- along the bar and let go there: nothing happens
        x, y = centre(pg, '.doc-tab')                  # the first tab: report.pdf
        pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + 80, y, steps=8)
        check('ghost_on_the_bar', ev('!!document.querySelector(".tab-ghost") && !document.querySelector(".tab-ghost").classList.contains("out")'))
        pg.mouse.up(); pg.wait_for_timeout(500)
        check('let_go_on_the_bar_stays', [tabs(pg), windows_open(), ev('!document.querySelector(".tab-ghost")')] == [['report.pdf*', 'notes.pdf'], 1, True],
              [tabs(pg), windows_open()])
        # the drag made the window it may go to ahead, hidden (so it shows at once when a tab is let go off the bar)
        spare = [x for c in b.contexts for x in c.pages if 'index.html' in x.url and x not in known]
        made = [x.evaluate('typeof docs !== "undefined" && docs.length') for x in spare]
        check('window_made_ahead', made == [0], made)
        if WIN:
            check('window_made_ahead_hidden', not [h for h in shown(app.proc.pid) if h != first_hwnd])

        # ---- down onto the page: it says so, and opens in a new window at the page it was showing
        pg.mouse.move(x, y); pg.mouse.down()
        px, py = centre(pg, '#stage')
        pg.mouse.move(px, py, steps=12)
        hint = ev('(() => { const g = document.querySelector(".tab-ghost"); if (!g) return null; const h = g.querySelector(".tg-hint"); return [g.classList.contains("out"), getComputedStyle(h).display, h.textContent, g.querySelector(".tg-name").textContent]; })()')
        check('ghost_says_new_window', hint == [True, 'block', '松开鼠标，在新窗口中打开', 'report.pdf'], hint)
        pg.mouse.up()
        pg2 = new_page()
        pg2.wait_for_function('docs.length === 1 && state.fileName === "report.pdf" && ' + drawn, timeout=30000)
        pg2.wait_for_function('state.currentPage === 4', timeout=10000)
        check('opens_in_new_window_at_its_page', pg2.evaluate('[docs.length, state.fileName, state.currentPage, state.numPages]') == [1, 'report.pdf', 4, 10],
              pg2.evaluate('[docs.length, state.fileName, state.currentPage, state.numPages]'))
        check('it_is_the_one_made_ahead', pg2 is spare[0])
        pg.wait_for_function('docs.length === 1')
        check('left_the_first_window', [tabs(pg), ev('state.fileName')] == [['notes.pdf*'], 'notes.pdf'], tabs(pg))
        fits = pg2.evaluate('[screenX >= screen.availLeft - 16, screenY >= screen.availTop - 16, screenX + outerWidth <= screen.availLeft + screen.availWidth + 16, screenY + outerHeight <= screen.availTop + screen.availHeight + 16]')
        check('new_window_on_the_screen', all(fits), pg2.evaluate('[screenX, screenY, outerWidth, outerHeight, screen.availLeft, screen.availTop, screen.availWidth, screen.availHeight]'))

        # ---- files from Explorer still go to the first window
        app.start(D / 'wide.pdf')
        pg.wait_for_function('docs.length === 2 && state.fileName === "wide.pdf"', timeout=30000)
        check('explorer_files_to_the_first_window', [tabs(pg), pg2.evaluate('docs.length')] == [['notes.pdf', 'wide.pdf*'], 1], [tabs(pg), pg2.evaluate('docs.length')])

        # ---- a protected PDF, from the tab's menu: its password goes with it
        app.start(D / 'locked.pdf'); pg.wait_for_selector('#pwDlg:not([hidden])', timeout=30000)
        pg.fill('#pwInput', '1234'); pg.keyboard.press('Enter')
        pg.wait_for_function('state.fileName === "locked.pdf" && ' + drawn, timeout=30000)
        items = menu(pg, 2)
        check('menu_offers_new_window', items[:2] == ['在新窗口中打开', '关闭'], items)
        pick(pg, '在新窗口中打开')
        pg3 = new_page()
        pg3.wait_for_function('docs.length === 1 && state.fileName === "locked.pdf" && ' + drawn, timeout=30000)
        check('password_not_asked_again', pg3.evaluate('[document.querySelector("#pwDlg").hidden, state.password, state.numPages]') == [True, '1234', 3],
              pg3.evaluate('[document.querySelector("#pwDlg").hidden, state.password, state.numPages]'))
        pg.wait_for_function('docs.length === 2')

        # ---- a file picked in the page (the program was not handed it): it goes as its bytes
        pg.set_input_files('#openInput', str(D / 'diagram.png'))
        pg.wait_for_function('docs.length === 3 && state.fileName === "diagram.png" && ' + drawn, timeout=30000)
        pick_path = ev('state.filePath')
        menu(pg, 2); pick(pg, '在新窗口中打开')
        pg4 = new_page()
        pg4.wait_for_function('docs.length === 1 && state.fileName === "diagram.png" && ' + drawn, timeout=30000)
        check('picked_file_goes_as_bytes', [pg4.evaluate('state.pdfDoc.isImage'), pg4.evaluate('state.filePath') == pick_path, pg4.evaluate('state.pdfDoc.width')] == [True, True, 640],
              [pg4.evaluate('state.filePath'), pick_path])
        pg.wait_for_function('docs.length === 2')

        # ---- 批注 not saved: asked first; 取消 keeps the tab, 保存 writes them and the new window shows them
        pg.click('.doc-tab >> nth=0'); pg.wait_for_function('state.fileName === "notes.pdf" && ' + drawn)
        draw(pg)
        menu(pg, 0); pick(pg, '在新窗口中打开')
        press(pg, '取消'); pg.wait_for_timeout(800)
        check('unsaved_cancel_keeps_it', [tabs(pg)[0], windows_open()] == ['notes.pdf*', 4], [tabs(pg), windows_open()])
        menu(pg, 0); pick(pg, '在新窗口中打开')
        press(pg, '保存')
        pg5 = new_page()
        pg5.wait_for_function('docs.length === 1 && state.fileName === "notes.pdf" && ' + drawn, timeout=30000)
        ink = [str(a.get_object()['/Subtype']) for a in (PdfReader(str(D / 'notes.pdf')).pages[0].get('/Annots') or [])]
        check('unsaved_saved_then_moved', [ink, tabs(pg)] == [['/Ink'], ['wide.pdf*']], [ink, tabs(pg)])

        if WIN:
            pid = app.proc.pid
            # ---- a new window closes on its own (its 批注 asked about first); the program goes on
            for p, title in ((pg3, 'locked.pdf - GR Acrobat'), (pg4, 'diagram.png - GR Acrobat')):
                close_titled(pid, title)
                p.wait_for_event('close', timeout=10000)
            draw(pg2)
            close_titled(pid, 'report.pdf - GR Acrobat')
            press(pg2, '取消'); pg.wait_for_timeout(500)
            check('new_window_asks_first', [len(titled(pid, 'report.pdf - GR Acrobat')), pg2.evaluate('docs.length')] == [1, 1])
            close_titled(pid, 'report.pdf - GR Acrobat')
            press(pg2, '不保存')
            pg2.wait_for_event('close', timeout=10000)
            check('new_window_closes_alone', [app.proc.poll() is None, len(titled(pid, 'wide.pdf - GR Acrobat')), len(titled(pid, 'notes.pdf - GR Acrobat'))] == [True, 1, 1])

            # ---- the first window closed: the one left gets the next file from Explorer
            close_titled(pid, 'wide.pdf - GR Acrobat')
            pg.wait_for_event('close', timeout=10000)
            app.start(D / 'report.pdf')
            pg5.wait_for_function('docs.length === 2 && state.fileName === "report.pdf" && ' + drawn, timeout=30000)
            check('window_left_gets_files', [app.proc.poll() is None, tabs(pg5)] == [True, ['notes.pdf', 'report.pdf*']], tabs(pg5))
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
