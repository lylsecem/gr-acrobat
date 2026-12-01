# Selecting a page's text in 查看 in the real program: dragging over a line selects its words, Ctrl+C and the right-click
# 复制 put them on the clipboard, Ctrl+A takes the page's words and nothing of the window, zooming keeps the text in place;
# a press beside the words still moves a zoomed page. A scanned page has no words: the toolbar says so. Pictures and
# 文字识别 have no text layer.
import shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from helpers import App, FIX, Report, display, out_dir

D = out_dir('select-text-files')
for n in ('doc1.pdf', 'scan_zh_en.pdf'):
    shutil.copy(FIX / n, D / n)
shutil.copy(FIX / 'img' / 'photo.jpg', D / 'photo.jpg')
r = Report()
check = r.check

with display(), sync_playwright() as pw:
    app = App('select-text')
    app.start(D / 'doc1.pdf')
    try:
        b, pg = app.page(pw)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        ev = pg.evaluate
        pg.wait_for_function('state.pdfDoc && settingsSeen', timeout=30000)
        ev('() => { localStorage.setItem("ocrOffered", "1"); ocrCard({ title: "" }); closeOcrCard(); }')
        layer_ready = 'document.querySelectorAll("#textLayer span").length > 10'
        pg.wait_for_function(layer_ready, timeout=30000)
        pg.wait_for_timeout(1000)                    # the window settles (a refit draws the page again)
        pg.wait_for_function(layer_ready, timeout=30000)
        check('words_over_the_page', 'DOC1 PAGE 1' in ev('$("#textLayer").textContent') and ev('$("#noTextNote").hidden'),
              [ev('$("#textLayer").textContent')[:60], ev('$("#noTextNote").hidden')])

        def line_box(text):
            return ev('''(t) => { const s = [...document.querySelectorAll("#textLayer span")].find(x => x.textContent === t);
                          const b = s.getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; }''', text)

        x, y, w, h = line_box('DOC1 line 1 of page 1.')
        pg.mouse.move(x + 1, y + h / 2); pg.mouse.down(); pg.mouse.move(x + w - 1, y + h / 2, steps=8); pg.mouse.up()
        check('drag_selects_the_line', ev('selectedPageText()') == 'DOC1 line 1 of page 1.', ev('getSelection().toString()'))

        ev('navigator.clipboard.writeText("")')
        pg.mouse.click(x + w / 2, y + h / 2, button='right')
        menu = ev('[...document.querySelectorAll(".ctx .ctx-item span")].map(s => s.textContent)')
        check('menu_offers_copy', menu[:1] == ['复制'], menu)
        pg.click('.ctx .ctx-item:has-text("复制")'); pg.wait_for_timeout(300)
        check('menu_copy', ev('navigator.clipboard.readText()') == 'DOC1 line 1 of page 1.', ev('navigator.clipboard.readText()'))

        pg.keyboard.press('Escape'); ev('getSelection().removeAllRanges()')   # a press on selected words would drag them
        x2, y2, w2, h2 = line_box('DOC1 line 3 of page 1.')
        pg.mouse.move(x + 1, y + h / 2); pg.mouse.down(); pg.mouse.move(x2 + w2 - 1, y2 + h2 / 2, steps=10); pg.mouse.up()
        ev('navigator.clipboard.writeText("")')
        pg.keyboard.press('Control+c'); pg.wait_for_timeout(300)
        copied = ev('navigator.clipboard.readText()')
        check('ctrl_c_copies_lines', [l.strip() for l in copied.splitlines()] == ['DOC1 line 1 of page 1.', 'DOC1 line 2 of page 1.', 'DOC1 line 3 of page 1.'], copied)

        pg.mouse.click(x + w / 2, y + h * 3)          # clears the selection
        pg.keyboard.press('Control+a')
        everything = ev('getSelection().toString()')
        check('ctrl_a_takes_only_the_page', 'DOC1 line 30 of page 1.' in everything and '合并拆分' not in everything and '打印' not in everything, everything[-80:])

        # ---- zoomed in: the words are made again at the new size, over the same place; beside them the page moves
        pg.click('#zoomIn'); pg.click('#zoomIn'); pg.wait_for_timeout(600)
        pg.wait_for_function(layer_ready, timeout=30000)
        fit = ev('''(() => { const c = document.querySelector("#pageCanvas").getBoundingClientRect();
                    const s = [...document.querySelectorAll("#textLayer span")].find(x => x.textContent === "DOC1 PAGE 1").getBoundingClientRect();
                    return [(s.left - c.left) / c.width, (s.top - c.top) / c.height]; })()''')
        sb = pg.locator('#stage').bounding_box(); pg.mouse.move(sb['x'] + 20, sb['y'] + 20); pg.mouse.move(sb['x'] + 30, sb['y'] + 30)
        cursors = ev('''(() => { const s = [...document.querySelectorAll("#textLayer span")].find(x => x.textContent === "DOC1 line 1 of page 1.");
                       return [stageEl.classList.contains("can-pan"), getComputedStyle(s).cursor, getComputedStyle(document.querySelector("#pageCanvas")).cursor]; })()''')
        check('i_beam_over_words_hand_elsewhere', cursors == [True, 'text', 'grab'], cursors)
        check('zoomed_words_in_place', abs(fit[0] - 60 / 595.28) < 0.01 and abs(fit[1] - (200 - 40 * 0.9) / 841.89) < 0.02, fit)
        ev('getSelection().removeAllRanges()')
        before = ev('[stageEl.scrollLeft, stageEl.scrollTop]')
        c = pg.locator('#pageCanvas').bounding_box()
        sx, sy = c['x'] + c['width'] * 0.9, max(c['y'], 200) + 120   # right of the words: empty paper
        pg.mouse.move(sx, sy); pg.mouse.down(); pg.mouse.move(sx - 80, sy - 60, steps=6); pg.mouse.up()
        check('beside_the_words_the_page_moves', ev('[stageEl.scrollLeft, stageEl.scrollTop]') != before and not ev('getSelection().toString()'),
              [before, ev('[stageEl.scrollLeft, stageEl.scrollTop]')])

        # ---- a scan: no words to select, and the toolbar says why
        app.start(D / 'scan_zh_en.pdf'); pg.wait_for_function('state.fileName === "scan_zh_en.pdf"', timeout=30000)
        pg.wait_for_function('!$("#noTextNote").hidden', timeout=30000)
        check('scan_says_no_text', [ev('!!$("#textLayer")'), pg.text_content('#noTextNote')] == [False, '这一页是扫描的图片，不能直接选文字'],
              [ev('!!$("#textLayer")'), pg.text_content('#noTextNote')])
        # ---- a picture: no text layer and no note
        app.start(D / 'photo.jpg'); pg.wait_for_function('state.fileName === "photo.jpg"', timeout=30000); pg.wait_for_timeout(800)
        check('picture_no_text_layer', [ev('!!$("#textLayer")'), ev('$("#noTextNote").hidden')] == [False, True], [ev('!!$("#textLayer")'), ev('$("#noTextNote").hidden')])
        # ---- 文字识别 picks pages: no text layer there
        pg.click('.doc-tab:has-text("doc1.pdf") .doc-tab-name'); pg.wait_for_function(layer_ready, timeout=30000)
        ev('setMode("ocr")'); pg.wait_for_timeout(800)
        check('no_text_layer_in_ocr', not ev('!!$("#textLayer")'))
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
