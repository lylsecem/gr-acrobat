# 向左 / 向右旋转 in 查看 in the real program: the page, its thumbnails and its selectable words turn together, and the turn
# is written into the PDF a moment later without asking (closing the tab at once still saves it); other documents are
# not touched. A password-protected PDF and a picture turn on screen only: their files stay as they are.
import hashlib, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from pypdf import PdfReader
from helpers import App, FIX, Report, display, out_dir

D = out_dir('rotate-files')
for n in ('doc1.pdf', 'doc2.pdf', 'landscape.pdf', 'locked.pdf'):
    shutil.copy(FIX / n, D / n)
shutil.copy(FIX / 'img' / 'photo.jpg', D / 'photo.jpg')
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
turns = lambda p: sorted({pg.rotation for pg in PdfReader(str(p)).pages})
KEPT = {n: sha(D / n) for n in ('doc2.pdf', 'locked.pdf', 'photo.jpg')}
r = Report()
check = r.check

with display(), sync_playwright() as pw:
    app = App('rotate')
    app.start(D / 'doc1.pdf')
    try:
        b, pg = app.page(pw)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        ev = pg.evaluate
        pg.wait_for_function('state.pdfDoc && settingsSeen', timeout=30000)
        ev('() => { localStorage.setItem("ocrOffered", "1"); ocrCard({ title: "" }); closeOcrCard(); }')
        layer = 'document.querySelectorAll("#textLayer span").length > 10'
        saved = 'activeDoc() && !activeDoc().rotTimer && !activeDoc().savingRot && state.rotation === 0'
        pg.wait_for_function(layer, timeout=30000); pg.wait_for_timeout(800)
        shape = lambda sel: ev('(s) => { const r = document.querySelector(s).getBoundingClientRect(); return r.width > r.height ? "wide" : "tall"; }', sel)
        heading = '[...document.querySelectorAll("#textLayer span")].find(x => x.textContent === "DOC1 PAGE 1")'
        check('buttons_there', [pg.get_attribute('#rotL', 'title'), pg.get_attribute('#rotR', 'title')] == ['向左旋转', '向右旋转'])
        check('upright_first', [shape('#pageCanvas'), turns(D / 'doc1.pdf')] == ['tall', [0]])

        # ---- turned right: on screen at once, in the file a moment later
        pg.click('#rotR'); pg.wait_for_timeout(200)
        check('turns_on_screen_at_once', [ev('state.rotation'), shape('#pageCanvas')] == [90, 'wide'], [ev('state.rotation'), shape('#pageCanvas')])
        pg.wait_for_function(saved, timeout=30000); pg.wait_for_function(layer, timeout=30000); pg.wait_for_timeout(500)
        thumb = ev('(() => { const c = document.querySelector(".thumb canvas"); return c.width > c.height ? "wide" : "tall"; })()')
        words = ev(f'''(() => {{ const r = {heading}.getBoundingClientRect(), c = document.querySelector("#pageCanvas").getBoundingClientRect();
                      return [r.height > r.width, (r.left - c.left) / c.width > 0.5]; }})()''')   # the heading runs down the right side
        check('saved_into_the_file', [turns(D / 'doc1.pdf'), shape('#pageCanvas'), thumb, words, ev('$("#rotNote").hidden')] == [[90], 'wide', 'wide', [True, True], True],
              [turns(D / 'doc1.pdf'), shape('#pageCanvas'), thumb, words, ev('$("#rotNote").hidden')])
        x, y, w, h = ev('(() => { const b = [...document.querySelectorAll("#textLayer span")].find(x => x.textContent === "DOC1 line 1 of page 1.").getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; })()')
        pg.mouse.move(x + w / 2, y + 1); pg.mouse.down(); pg.mouse.move(x + w / 2, y + h - 1, steps=8); pg.mouse.up()
        check('select_on_turned_page', ev('selectedPageText()') == 'DOC1 line 1 of page 1.', ev('getSelection().toString()'))
        ev('getSelection().removeAllRanges()')
        pg.click('#rotL'); pg.click('#rotL'); pg.wait_for_function(saved, timeout=30000)
        check('two_clicks_saved_once', [turns(D / 'doc1.pdf'), shape('#pageCanvas')] == [[270], 'wide'], [turns(D / 'doc1.pdf'), shape('#pageCanvas')])
        pg.click('#pageWrap', button='right'); pg.click('.ctx .ctx-item:has-text("向右旋转")'); pg.wait_for_function(saved, timeout=30000)
        check('menu_turns_and_saves', [turns(D / 'doc1.pdf'), shape('#pageCanvas')] == [[0], 'tall'], [turns(D / 'doc1.pdf'), shape('#pageCanvas')])

        # ---- other documents are not touched; closing at once still saves
        app.start(D / 'doc2.pdf'); pg.wait_for_function('state.fileName === "doc2.pdf"', timeout=30000); pg.wait_for_timeout(500)
        check('other_document_untouched', [ev('state.rotation'), shape('#pageCanvas'), sha(D / 'doc2.pdf') == KEPT['doc2.pdf']] == [0, 'tall', True])
        app.start(D / 'landscape.pdf'); pg.wait_for_function('state.fileName === "landscape.pdf"', timeout=30000); pg.wait_for_timeout(500)
        pg.click('#rotL'); pg.keyboard.press('Control+w'); pg.wait_for_timeout(1500)
        check('closing_at_once_still_saves', ['landscape.pdf' not in ev('docs.map(d => d.fileName)'), turns(D / 'landscape.pdf')] == [True, [270]],
              [ev('docs.map(d => d.fileName)'), turns(D / 'landscape.pdf')])

        # ---- a protected PDF and a picture turn on screen only
        app.start(D / 'locked.pdf'); pg.wait_for_selector('#pwDlg:not([hidden])', timeout=30000)
        pg.fill('#pwInput', '1234'); pg.keyboard.press('Enter'); pg.wait_for_function('state.fileName === "locked.pdf"', timeout=30000); pg.wait_for_timeout(500)
        pg.click('#rotR'); pg.wait_for_timeout(1500)
        check('protected_turns_on_screen_only', [ev('state.rotation'), shape('#pageCanvas'), sha(D / 'locked.pdf') == KEPT['locked.pdf']] == [90, 'wide', True],
              [ev('state.rotation'), shape('#pageCanvas'), sha(D / 'locked.pdf') == KEPT['locked.pdf']])
        app.start(D / 'photo.jpg'); pg.wait_for_function('state.fileName === "photo.jpg"', timeout=30000); pg.wait_for_timeout(500)
        before = shape('#pageCanvas')
        pg.click('#rotR'); pg.wait_for_timeout(1500)
        check('picture_turns_on_screen_only', [before, shape('#pageCanvas'), sha(D / 'photo.jpg') == KEPT['photo.jpg']] == ['wide', 'tall', True])
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
