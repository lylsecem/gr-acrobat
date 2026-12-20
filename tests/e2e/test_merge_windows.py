# 查看, in the real program, as in WPS: a tab dragged onto another window's tab bar goes into that window. A window's
# only document drags the whole window along with it; over the other window's tab bar that window says the tab goes in
# there, and when it is let go the document becomes that window's last tab (at the page it was showing) and the emptied
# window closes. Let go anywhere else, the window just stays where it was dragged; Esc puts it back. From a window with
# more documents the tab goes over as its own (the window stays, with the rest); 批注 not saved are asked about first.
# On Windows also: the dragged window is see-through over the other one, so that one's tab bar shows; a maximized one
# stays put and the tab is dragged over it.
import ctypes, os, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from pypdf import PdfReader
from helpers import App, FIX, Report, display, out_dir

D = out_dir('merge-windows-files')
for src, name in [('doc1.pdf', 'report.pdf'), ('doc2.pdf', 'notes.pdf'), ('landscape.pdf', 'wide.pdf')]:
    shutil.copy(FIX / src, D / name)
WIN = os.name == 'nt'
r = Report()
check = r.check


def see_through(title):
    """Whether the program's window with this title is fully see-through (Windows)."""
    u = ctypes.windll.user32
    hwnd = u.FindWindowW(None, title)
    if not hwnd or not (u.GetWindowLongW(hwnd, -20) & 0x80000):        # WS_EX_LAYERED
        return False
    alpha, flags = ctypes.c_ubyte(255), ctypes.c_ulong(0)
    u.GetLayeredWindowAttributes(hwnd, None, ctypes.byref(alpha), ctypes.byref(flags))
    return bool(flags.value & 2) and alpha.value == 0                  # LWA_ALPHA
DRAWN = 'state.pdfDoc && document.querySelector("#pageCanvas").width > 0'
# The test's own mouse: pointer events with their place on the screen (the mouse Playwright moves reports the place in
# the page as the place on the screen, so a window following it would go astray). Its own pointer id: the system mouse,
# should a window move under it, is not taken for it. Capture is the system's, so not asked for here.
POINTER = """([kind, sx, sy, sel]) => {
  Element.prototype.setPointerCapture = () => {};
  const o = origin();
  const el = sel ? document.querySelector(sel) : document;
  el.dispatchEvent(new PointerEvent(kind, { pointerId: 77, pointerType: 'mouse', isPrimary: true, bubbles: true, cancelable: true,
    button: kind === 'pointermove' ? -1 : 0, buttons: kind === 'pointerup' ? 0 : 1,
    screenX: Math.round(sx), screenY: Math.round(sy), clientX: sx - o[0], clientY: sy - o[1] }));
}"""
# Where the page's top-left corner is on the screen: the window's, inside its borders and title bar
ORIGIN = 'window.origin = () => { const side = (outerWidth - innerWidth) / 2; return [screenX + side, screenY + outerHeight - innerHeight - side]; }'


def tabs(p):
    return p.evaluate('[...document.querySelectorAll(".doc-tab")].map(t => t.querySelector(".doc-tab-name").textContent + (t.classList.contains("active") ? "*" : ""))')


def on_screen(p, sel, fx=0.5, dx=0):
    """A point of the page's element on the screen (fx of its width across, dx more)."""
    p.evaluate(ORIGIN)
    return p.evaluate(f'(() => {{ const o = origin(), r = document.querySelector({sel!r}).getBoundingClientRect(); return [o[0] + r.left + r.width * {fx} + {dx}, o[1] + r.top + r.height / 2]; }})()')


def pointer(p, kind, at, sel=None):
    p.evaluate(ORIGIN)
    p.evaluate(POINTER, [kind, at[0], at[1], sel])


def drag(p, nth, path, let_go=True):
    """Presses the nth tab, moves along path (points on the screen, in steps), and lets go there."""
    at = on_screen(p, f'.doc-tab:nth-child({nth + 1})', 0.3)
    pointer(p, 'pointerdown', at, f'.doc-tab:nth-child({nth + 1}) .doc-tab-name')
    for to in path:
        for k in range(1, 9):
            pointer(p, 'pointermove', [at[0] + (to[0] - at[0]) * k / 8, at[1] + (to[1] - at[1]) * k / 8])
            p.wait_for_timeout(15)
        at = to
    if let_go:
        pointer(p, 'pointerup', at)
    return at


with display(), sync_playwright() as pw:
    app = App('merge-windows')
    app.start(D / 'report.pdf', D / 'notes.pdf')
    try:
        b, pg = app.page(pw)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.wait_for_function('typeof state !== "undefined" && docs.length === 2 && ' + DRAWN, timeout=30000)
        pg.evaluate('() => { localStorage.setItem("ocrOffered", "1"); document.querySelector("#ocrCard").hidden = true; }')
        known = [pg]

        def new_page():
            end = time.time() + 30
            while time.time() < end:
                for c in b.contexts:
                    for x in c.pages:
                        if 'index.html' in x.url and x not in known and x.evaluate('typeof docs !== "undefined" && docs.length > 0'):
                            known.append(x)
                            x.on('pageerror', lambda e: errs.append(str(e)))
                            return x
                pg.wait_for_timeout(200)
            raise RuntimeError('no new window')

        def to_own_window(p, nth):
            p.click(f'.doc-tab >> nth={nth}', button='right')
            p.evaluate('() => { [...document.querySelectorAll(".ctx-item")].find(b => b.textContent.includes("在新窗口中打开")).click(); }')
            q = new_page()
            q.wait_for_function('docs.length === 1 && ' + DRAWN, timeout=30000)
            return q

        # ---- notes.pdf in a window of its own, at page 3
        pg2 = to_own_window(pg, 1)
        pg2.evaluate('renderMainPage(3)'); pg2.wait_for_function('state.currentPage === 3 && ' + DRAWN)
        pg.wait_for_function('docs.length === 1')

        # ---- its lone tab drags the whole window; over the first window's tab bar, that window says the tab goes in
        start = pg2.evaluate('[screenX, screenY]')
        target = on_screen(pg, '#docTabs', 1, -60)
        at = drag(pg2, 0, [[target[0] - 150, target[1] + 300]], let_go=False)   # on the way: not over a tab bar yet
        pg2.wait_for_timeout(200)
        moved = pg2.evaluate('[screenX, screenY]')
        check('lone_tab_drags_the_window', moved != start and not pg.evaluate('!!document.querySelector(".tab-ghost")'), [start, moved])
        for k in range(1, 9):
            pointer(pg2, 'pointermove', [at[0] + (target[0] - at[0]) * k / 8, at[1] + (target[1] - at[1]) * k / 8])
            pg2.wait_for_timeout(15)
        pg.wait_for_selector('.tab-ghost', timeout=5000)
        hint = pg.evaluate('(() => { const g = document.querySelector(".tab-ghost"); return [g.querySelector(".tg-name").textContent, g.querySelector(".tg-hint").textContent, document.querySelector("#docTabs").classList.contains("drop-into")]; })()')
        check('window_under_says_it_goes_in', hint == ['notes.pdf', '松开鼠标，放进这个窗口', True], hint)
        if WIN:
            check('dragged_window_see_through', see_through('notes.pdf - GR Acrobat'))

        # ---- let go: it is that window's last tab, at its page, and the emptied window closes
        pointer(pg2, 'pointerup', target)
        pg2.wait_for_event('close', timeout=10000)
        pg.wait_for_function('docs.length === 2 && state.fileName === "notes.pdf" && ' + DRAWN, timeout=30000)
        check('goes_in_as_last_tab', [tabs(pg), pg.evaluate('state.currentPage')] == [['report.pdf', 'notes.pdf*'], 3], [tabs(pg), pg.evaluate('state.currentPage')])
        check('emptied_window_closes', pg2.is_closed() and app.proc.poll() is None)
        check('hint_gone', pg.evaluate('!document.querySelector(".tab-ghost") && !document.querySelector("#docTabs").classList.contains("drop-into")'))

        # ---- a lone tab let go elsewhere: the window stays there; Esc puts it back
        pg3 = to_own_window(pg, 0)                      # report.pdf
        pg.wait_for_function('docs.length === 1')
        start = pg3.evaluate('[screenX, screenY]')
        at = on_screen(pg3, '.doc-tab', 0.3)
        drag(pg3, 0, [[at[0] + 60, at[1] + 50]])
        pg3.wait_for_timeout(300)
        stayed = pg3.evaluate('[screenX, screenY]')
        check('let_go_elsewhere_stays', stayed != start and [tabs(pg3), tabs(pg)] == [['report.pdf*'], ['notes.pdf*']], [start, stayed, tabs(pg3), tabs(pg)])
        at = on_screen(pg3, '.doc-tab', 0.3)
        drag(pg3, 0, [[at[0] + 80, at[1] + 40]], let_go=False)
        pg3.wait_for_timeout(200)
        away = pg3.evaluate('[screenX, screenY]')
        pg3.keyboard.press('Escape'); pg3.wait_for_timeout(300)
        pointer(pg3, 'pointerup', [at[0] + 80, at[1] + 40]); pg3.wait_for_timeout(300)
        check('esc_puts_it_back', away != stayed and pg3.evaluate('[screenX, screenY]') == stayed and tabs(pg3) == ['report.pdf*'],
              [stayed, away, pg3.evaluate('[screenX, screenY]')])

        # ---- from a window with more documents: the tab goes over on its own, the window stays with the rest;
        # 批注 not saved are asked about first and written (保存)
        app.start(D / 'wide.pdf')
        pg.wait_for_function('docs.length === 2 && state.fileName === "wide.pdf" && ' + DRAWN, timeout=30000)
        pg.click('#annBtn'); pg.evaluate('setAnnTool("ink")')
        x, y = pg.evaluate('(() => { const r = document.querySelector("#pageCanvas").getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()')
        pg.mouse.move(x - 80, y); pg.mouse.down()
        for k in range(1, 9):
            pg.mouse.move(x - 80 + k * 20, y + (k % 2) * 10)
        pg.mouse.up()
        pg.wait_for_function('(activeDoc().annOps || []).length > 0', timeout=10000)
        # over a part of the other window's tab bar outside this one (this one's own area is its own: a new window, or
        # nothing): it was put a little to the right of and below this one
        b1 = pg.evaluate('[screenX, screenY, outerWidth, outerHeight]')
        target = on_screen(pg3, '#docTabs', 1, -60)
        target[0] = max(target[0], b1[0] + b1[2] + 10)
        drag(pg, 1, [target], let_go=False)
        pg3.wait_for_selector('.tab-ghost', timeout=5000)
        pointer(pg, 'pointerup', target)
        pg.wait_for_selector('#askDlg:not([hidden])', timeout=10000)
        pg.evaluate('() => { [...document.querySelectorAll("#askActions button")].find(b => b.textContent === "保存").click(); }')
        pg3.wait_for_function('docs.length === 2 && state.fileName === "wide.pdf" && ' + DRAWN, timeout=30000)
        pg.wait_for_function('docs.length === 1')
        ink = [str(a.get_object()['/Subtype']) for a in (PdfReader(str(D / 'wide.pdf')).pages[0].get('/Annots') or [])]
        check('tab_from_a_fuller_window', [tabs(pg3), tabs(pg), ink, pg.is_closed()] == [['report.pdf', 'wide.pdf*'], ['notes.pdf*'], ['/Ink'], False],
              [tabs(pg3), tabs(pg), ink, b1, target])

        # ---- a maximized window's lone tab (Windows): the window stays as it is (Windows doesn't let it down while the
        # mouse button is held) and the tab is dragged over it; the window under the mouse comes in front to show it
        if WIN:
            u = ctypes.windll.user32
            hwnd = u.FindWindowW(None, 'notes.pdf - GR Acrobat')
            u.ShowWindow(hwnd, 3)                                           # SW_MAXIMIZE
            pg.wait_for_function('innerWidth > 1500 || innerWidth >= screen.availWidth - 20', timeout=5000)
            pg.wait_for_timeout(300)
            target = on_screen(pg3, '#docTabs', 1, -60)
            drag(pg, 0, [[target[0] - 200, target[1] + 300], target], let_go=False)
            pg3.wait_for_selector('.tab-ghost', timeout=5000)
            seen = [bool(u.IsZoomed(hwnd)), pg.evaluate('!!document.querySelector(".tab-ghost")'), see_through('notes.pdf - GR Acrobat')]
            check('maximized_stays_tab_dragged_over_it', seen == [True, True, False], seen)
            pointer(pg, 'pointerup', target)
            pg.wait_for_event('close', timeout=10000)
            pg3.wait_for_function('docs.length === 3 && state.fileName === "notes.pdf" && ' + DRAWN, timeout=30000)
            check('maximized_lone_tab_goes_in', [tabs(pg3), app.proc.poll() is None] == [['report.pdf', 'wide.pdf', 'notes.pdf*'], True], tabs(pg3))
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
