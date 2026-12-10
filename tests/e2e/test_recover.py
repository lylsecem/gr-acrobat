# The window's page process dies (an old PC out of memory, a graphics driver fault): the page starts afresh by itself,
# and a file opened afterwards (a double-click in Explorer: a second launch) opens in it. Before 3.2.3 the window came
# up empty and the file never opened.
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from helpers import App, FIX, Report, display

r = Report()
check = r.check

with display(), sync_playwright() as pw:
    app = App('recover')
    app.start(FIX / 'doc1.pdf')
    try:
        b, pg = app.page(pw)
        pg.wait_for_function('typeof state === "object" && state.fileName === "doc1.pdf"', timeout=30000)
        try:
            pg.context.new_cdp_session(pg).send('Page.crash')
        except Exception:
            pass                                       # the answer never comes: the page is gone
        b.close()
        time.sleep(3)
        b, pg = app.page(pw)
        pg.wait_for_function('typeof state === "object" && settingsSeen', timeout=30000)
        check('page_starts_afresh', pg.evaluate('docs.length') == 0, pg.evaluate('docs.map(d => d.fileName)'))
        app.start(FIX / 'doc2.pdf')
        pg.wait_for_function('state.fileName === "doc2.pdf"', timeout=30000)
        check('file_opens_after_it', pg.evaluate('docs.map(d => d.fileName)') == ['doc2.pdf'], pg.evaluate('docs.map(d => d.fileName)'))
        b.close()
    finally:
        app.stop()
r.finish()
