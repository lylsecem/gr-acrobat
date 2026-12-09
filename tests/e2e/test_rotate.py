# 向左 / 向右旋转 and 删除第 n 页 in 查看 in the real program. A turn is for one page (the one shown, or the one whose thumbnail
# was right-clicked): the page, its thumbnail and its selectable words turn, the other pages stay, and the turn is
# written into the PDF a moment later without asking (closing the tab at once still saves it). Deleting asks first, takes
# that one page out of the file and keeps the others (and turns not saved yet). A password-protected PDF and a picture
# turn on screen only; they can't lose pages here, nor can the last page go.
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
turns = lambda p: [pg.rotation for pg in PdfReader(str(p)).pages]
heads = lambda p: [(pg.extract_text() or '').split('\n')[0].strip() for pg in PdfReader(str(p)).pages]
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
        saved = 'activeDoc() && !activeDoc().rotTimer && !activeDoc().savingRot && !Object.keys(state.pageRot).length'
        pg.wait_for_function(layer, timeout=30000); pg.wait_for_timeout(800)
        shape = lambda sel: ev('(s) => { const r = document.querySelector(s).getBoundingClientRect(); return r.width > r.height ? "wide" : "tall"; }', sel)
        thumb = lambda n: ev(f'(() => {{ const c = document.querySelector(\'.thumb[data-page="{n}"] canvas\'); return c.width > c.height ? "wide" : "tall"; }})()')
        heading = '[...document.querySelectorAll("#textLayer span")].find(x => x.textContent === "DOC1 PAGE 2")'
        check('buttons_there', [pg.get_attribute('#rotL', 'title'), pg.get_attribute('#rotR', 'title')] == ['向左旋转这一页', '向右旋转这一页'])

        # ---- page 2 turned right: only page 2, on screen at once, in the file a moment later
        pg.click('#nextPage'); pg.wait_for_function('state.currentPage === 2'); pg.wait_for_function(layer, timeout=30000)
        pg.click('#rotR'); pg.wait_for_timeout(200)
        check('turns_on_screen_at_once', [ev('state.pageRot'), shape('#pageCanvas')] == [{'2': 90}, 'wide'], [ev('state.pageRot'), shape('#pageCanvas')])
        pg.wait_for_function(saved, timeout=30000); pg.wait_for_function(layer, timeout=30000); pg.wait_for_timeout(500)
        check('only_that_page_in_the_file', turns(D / 'doc1.pdf') == [0, 90] + [0] * 8, turns(D / 'doc1.pdf'))
        check('only_its_thumbnail_turns', [thumb(1), thumb(2), thumb(3)] == ['tall', 'wide', 'tall'], [thumb(1), thumb(2), thumb(3)])
        words = ev(f'''(() => {{ const r = {heading}.getBoundingClientRect(), c = document.querySelector("#pageCanvas").getBoundingClientRect();
                      return [r.height > r.width, (r.left - c.left) / c.width > 0.5]; }})()''')
        check('words_turn_with_it', words == [True, True], words)
        x, y, w, h = ev('(() => { const b = [...document.querySelectorAll("#textLayer span")].find(x => x.textContent === "DOC1 line 1 of page 2.").getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; })()')
        pg.mouse.move(x + w / 2, y + 1); pg.mouse.down(); pg.mouse.move(x + w / 2, y + h - 1, steps=8); pg.mouse.up()
        check('select_on_turned_page', ev('selectedPageText()') == 'DOC1 line 1 of page 2.', ev('getSelection().toString()'))
        ev('getSelection().removeAllRanges()')
        pg.click('#prevPage'); pg.wait_for_function('state.currentPage === 1'); pg.wait_for_timeout(500)
        check('other_pages_stay', shape('#pageCanvas') == 'tall')

        # ---- from a thumbnail's menu: that page, not the one shown; two clicks saved once
        pg.click('.thumb[data-page="3"]', button='right'); pg.click('.ctx .ctx-item:has-text("向左旋转第 3 页")')
        pg.click('.thumb[data-page="3"]', button='right'); pg.click('.ctx .ctx-item:has-text("向左旋转第 3 页")')
        pg.wait_for_function(saved, timeout=30000)
        check('thumbnail_menu_turns_that_page', [turns(D / 'doc1.pdf')[:4], ev('state.currentPage'), shape('#pageCanvas')] == [[0, 90, 180, 0], 1, 'tall'],
              [turns(D / 'doc1.pdf')[:4], ev('state.currentPage'), shape('#pageCanvas')])

        # ---- printing follows each page's turn (the file has them now); a turn not saved yet too
        pg.click('#rotR')
        pg.click('#printBtn'); pg.wait_for_selector('#printDlg:not([hidden])')
        angles = ev('Promise.all(selectedPrintPages().slice(0, 3).map(async (p) => ((await p.doc.getPage(p.num)).rotate + p.rot) % 360))')   # saved or not yet
        check('print_follows_each_turn', angles == [90, 90, 180], angles)
        pg.click('#pdCancel'); pg.wait_for_function(saved, timeout=30000)
        ev('state.renderTask ? state.renderTask.promise.then(() => 1, () => 1) : 1'); pg.wait_for_timeout(800)   # the page drawn again after the save

        # ---- 删除第 n 页: asks, then that page leaves the file; the others and their turns stay
        before = heads(D / 'doc1.pdf')
        pg.click('.thumb[data-page="5"]', button='right')
        menu = ev('[...document.querySelectorAll(".ctx .ctx-item span")].map(s => s.textContent)')
        check('menu_has_delete', '删除第 5 页' in menu, menu)
        # (clicked from the page: the long menu at the bottom of the window gets scrolled by Playwright, which closes it)
        ev('() => { [...document.querySelectorAll(".ctx .ctx-item")].find(b => b.textContent.includes("删除第 5 页")).click(); }'); pg.wait_for_selector('#askDlg:not([hidden])')
        check('delete_asks', pg.text_content('#askTitle') == '删除第 5 页？', pg.text_content('#askTitle'))
        ev('() => { [...document.querySelectorAll("#askActions button")].find(b => b.textContent === "取消").click(); }'); pg.wait_for_timeout(300)
        check('cancel_keeps_it', len(PdfReader(str(D / 'doc1.pdf')).pages) == 10)
        pg.click('#rotL')                               # page 1, not saved yet when the delete comes
        pg.click('.thumb[data-page="5"]', button='right'); ev('() => { [...document.querySelectorAll(".ctx .ctx-item")].find(b => b.textContent.includes("删除第 5 页")).click(); }'); pg.wait_for_selector('#askDlg:not([hidden])')
        ev('() => { [...document.querySelectorAll("#askActions button")].find(b => b.textContent === "删除").click(); }')
        pg.wait_for_function('state.numPages === 9 && !activeDoc().savingRot', timeout=30000); pg.wait_for_timeout(500)
        after = heads(D / 'doc1.pdf')
        check('page_deleted', after == before[:4] + before[5:], after)
        check('turns_kept', turns(D / 'doc1.pdf') == [0, 90, 180] + [0] * 6, turns(D / 'doc1.pdf'))
        check('screen_follows', [ev('state.numPages'), ev('document.querySelectorAll(".thumb").length'), pg.text_content('#pageTotal')] == [9, 9, '9'])

        # ---- other documents untouched; closing at once still saves
        app.start(D / 'doc2.pdf'); pg.wait_for_function('state.fileName === "doc2.pdf"', timeout=30000); pg.wait_for_timeout(500)
        check('other_document_untouched', [ev('state.pageRot'), shape('#pageCanvas'), sha(D / 'doc2.pdf') == KEPT['doc2.pdf']] == [{}, 'tall', True])
        app.start(D / 'landscape.pdf'); pg.wait_for_function('state.fileName === "landscape.pdf"', timeout=30000); pg.wait_for_timeout(500)
        pg.click('#rotL'); pg.keyboard.press('Control+w'); pg.wait_for_timeout(1500)
        check('closing_at_once_still_saves', ['landscape.pdf' not in ev('docs.map(d => d.fileName)'), turns(D / 'landscape.pdf')] == [True, [270, 0]],
              [ev('docs.map(d => d.fileName)'), turns(D / 'landscape.pdf')])

        # ---- a protected PDF and a picture: turn on screen only, no deleting
        app.start(D / 'locked.pdf'); pg.wait_for_selector('#pwDlg:not([hidden])', timeout=30000)
        pg.fill('#pwInput', '1234'); pg.keyboard.press('Enter'); pg.wait_for_function('state.fileName === "locked.pdf"', timeout=30000); pg.wait_for_timeout(500)
        pg.click('#rotR'); pg.wait_for_timeout(1500)
        check('protected_turns_on_screen_only', [ev('state.pageRot'), shape('#pageCanvas'), sha(D / 'locked.pdf') == KEPT['locked.pdf']] == [{'1': 90}, 'wide', True],
              [ev('state.pageRot'), shape('#pageCanvas'), sha(D / 'locked.pdf') == KEPT['locked.pdf']])
        ev('() => { deletePage(2); }'); pg.wait_for_selector('#msgDlg:not([hidden])', timeout=10000)
        check('protected_no_delete', [pg.text_content('#msgTitle'), sha(D / 'locked.pdf') == KEPT['locked.pdf']] == ['不能删除', True], pg.text_content('#msgText'))
        pg.click('#msgOk')
        app.start(D / 'photo.jpg'); pg.wait_for_function('state.fileName === "photo.jpg"', timeout=30000); pg.wait_for_timeout(500)
        before_shape = shape('#pageCanvas')
        pg.click('#rotR'); pg.wait_for_timeout(1500)
        pg.click('#pageWrap', button='right')
        menu = ev('[...document.querySelectorAll(".ctx .ctx-item span")].map(s => s.textContent)')
        pg.keyboard.press('Escape')
        check('picture_turns_on_screen_only_no_delete', [before_shape, shape('#pageCanvas'), sha(D / 'photo.jpg') == KEPT['photo.jpg'], any('删除' in m for m in menu)] == ['wide', 'tall', True, False],
              [before_shape, shape('#pageCanvas'), menu])
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
