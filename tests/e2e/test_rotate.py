# 向左 / 向右旋转 and 删除第 n 页 in 查看 in the real program. A turn is for one page (the one shown, or the one whose thumbnail
# was right-clicked): the page, its thumbnail and its selectable words turn, the other pages stay, and the turn is
# written into the PDF a moment later without asking (closing the tab at once still saves it). Deleting asks first, takes
# that one page out of the file and keeps the others (and turns not saved yet). A password-protected PDF and a picture
# turn on screen only; they can't lose pages here, nor can the last page go. A JPG, PNG or BMP picture's turn is saved too:
# a JPG keeps its image data byte for byte (only the Exif orientation changes, added when it has none), PNG and BMP are
# written again turned, pixel for pixel. A GIF turns on screen only.
import hashlib, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from PIL import Image, ImageChops, ImageOps
from pypdf import PdfReader
from helpers import App, FIX, Report, display, out_dir

D = out_dir('rotate-files')
for n in ('doc1.pdf', 'doc2.pdf', 'landscape.pdf', 'locked.pdf'):
    shutil.copy(FIX / n, D / n)
for n in ('photo.jpg', 'diagram.png', 'pic.bmp', 'small.gif'):
    shutil.copy(FIX / 'img' / n, D / n)
ORIG = {n: Image.open(FIX / 'img' / n).copy() for n in ('diagram.png', 'pic.bmp')}
base = Image.open(FIX / 'img' / 'photo.jpg')
ex = Image.Exif(); ex[0x0112] = 6; base.save(D / 'photo6.jpg', quality=92, exif=ex)          # shown tall
ex = Image.Exif(); ex[0x010F] = 'GR test camera'; base.save(D / 'make.jpg', quality=92, exif=ex)   # Exif, no orientation
scan = lambda p: Path(p).read_bytes()[Path(p).read_bytes().index(b'\xff\xda'):]   # the compressed image itself
orient = lambda p: Image.open(p).getexif().get(0x0112)
shown = lambda p: ImageOps.exif_transpose(Image.open(p)).size
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
turns = lambda p: [pg.rotation for pg in PdfReader(str(p)).pages]
heads = lambda p: [(pg.extract_text() or '').split('\n')[0].strip() for pg in PdfReader(str(p)).pages]
KEPT = {n: sha(D / n) for n in ('doc2.pdf', 'locked.pdf', 'small.gif')}
SCAN = {n: scan(D / n) for n in ('photo.jpg', 'photo6.jpg', 'make.jpg')}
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
        def picture(name, clicks):
            app.start(D / name); pg.wait_for_function(f'state.fileName === "{name}"', timeout=30000); pg.wait_for_timeout(500)
            for c in clicks: pg.click(c)
            pg.wait_for_function(saved, timeout=30000); pg.wait_for_timeout(500)
            return shape('#pageCanvas')
        # JPG: right once → orientation 6 added; image data untouched; shown tall here and by other programs
        on = picture('photo.jpg', ['#rotR'])
        check('jpg_saved_without_recompressing', [on, orient(D / 'photo.jpg'), shown(D / 'photo.jpg'), scan(D / 'photo.jpg') == SCAN['photo.jpg']] == ['tall', 6, (800, 1200), True],
              [on, orient(D / 'photo.jpg'), shown(D / 'photo.jpg')])
        pg.click('#pageWrap', button='right')
        menu = ev('[...document.querySelectorAll(".ctx .ctx-item span")].map(s => s.textContent)')
        pg.keyboard.press('Escape')
        check('picture_no_delete', not any('删除' in m for m in menu), menu)
        on = picture('photo6.jpg', ['#rotL'])          # already turned by the camera: back to upright
        check('jpg_orientation_changed_in_place', [on, orient(D / 'photo6.jpg'), scan(D / 'photo6.jpg') == SCAN['photo6.jpg']] == ['wide', 1, True], [on, orient(D / 'photo6.jpg')])
        on = picture('make.jpg', ['#rotR', '#rotR'])  # Exif without an orientation: added, the camera name kept
        ex = Image.open(D / 'make.jpg').getexif()
        check('jpg_orientation_added_to_exif', [on, ex.get(0x0112), ex.get(0x010F), scan(D / 'make.jpg') == SCAN['make.jpg']] == ['wide', 3, 'GR test camera', True],
              [on, dict(ex)])
        # PNG (transparent background) and BMP: written again turned, pixel for pixel
        on = picture('diagram.png', ['#rotR'])
        now, want = Image.open(D / 'diagram.png').convert('RGBA'), ORIG['diagram.png'].convert('RGBA').transpose(Image.ROTATE_270)
        solid = want.getchannel('A').point(lambda a: 255 if a == 255 else 0)
        same = now.size == want.size and not ImageChops.difference(now.getchannel('A'), want.getchannel('A')).getbbox() and \
            not ImageChops.difference(Image.composite(now, want, solid), want).getbbox()   # colours where it is solid
        check('png_written_turned', [on, now.size, bool(same)] == ['tall', (480, 640), True], [on, now.size])
        on = picture('pic.bmp', ['#rotL'])
        now = Image.open(D / 'pic.bmp')
        check('bmp_written_turned', [on, now.format, now.size, not ImageChops.difference(now.convert('RGB'), ORIG['pic.bmp'].convert('RGB').transpose(Image.ROTATE_90)).getbbox()] == ['tall', 'BMP', (90, 120), True],
              [on, now.format, now.size])
        app.start(D / 'small.gif'); pg.wait_for_function('state.fileName === "small.gif"', timeout=30000); pg.wait_for_timeout(500)
        pg.click('#rotR'); pg.wait_for_timeout(1500)
        check('gif_turns_on_screen_only', [ev('state.pageRot'), shape('#pageCanvas'), sha(D / 'small.gif') == KEPT['small.gif']] == [{'1': 90}, 'tall', True])
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
