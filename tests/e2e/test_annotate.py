# 批注 in 查看 in the real program. 批注 sits under 查看 in the left column; it opens its tools (高亮文本, 区域高亮, 随意画,
# 文字批注, 文本框) with a tool picked and a pencil for a pointer, and another screen folds them away. Each tool's ▾ has the
# seven rainbow colours, 大小 and 透明度. What is made shows on the page at once but goes into the file only with 保存
# (Ctrl+S): real PDF annotations with their own appearance (so other programs show them). A turn is still saved on its
# own and leaves the unsaved 批注 alone. A note's words stand on the page, a double-click changes them; right-click deletes
# one (saved or not); Ctrl+Z takes back the last change (clicking, moving and deleting: test_annotate_move). Closing the tab or the window with unsaved 批注 asks first.
# A password-protected PDF can't take them; a picture has no 批注 button.
import os, shutil, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from pypdf import PdfReader
from helpers import App, FIX, Report, display, out_dir

D = out_dir('annotate-files')
for n in ('doc1.pdf', 'locked.pdf'):
    shutil.copy(FIX / n, D / n)
shutil.copy(FIX / 'img' / 'photo.jpg', D / 'photo.jpg')
DOC = D / 'doc1.pdf'


def annots(page=0):
    """The annotations of a page of the file: [(subtype, contents, has appearance, the dict)]"""
    pg = PdfReader(str(DOC)).pages[page]
    out = []
    for a in pg.get('/Annots') or []:
        a = a.get_object()
        out.append((a['/Subtype'], str(a.get('/Contents', '')), '/AP' in a, a))
    return out


def kinds():
    return [(s, c) for s, c, _, _ in annots()]


def subs():
    return [s for s, *_ in annots()]


def alpha(a):
    return float(a['/AP']['/N'].get_object()['/Resources']['/ExtGState']['/GS0']['/ca'])


r = Report()
check = r.check

with display(), sync_playwright() as pw:
    app = App('annotate')
    app.start(DOC)
    try:
        b, pg = app.page(pw)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        ev = pg.evaluate
        pg.wait_for_function('state.pdfDoc && settingsSeen', timeout=30000)
        ev('() => { localStorage.setItem("ocrOffered", "1"); ocrCard({ title: "" }); closeOcrCard(); }')
        layer = 'document.querySelectorAll("#textLayer span").length > 10 && !!document.querySelector("#annLayer")'
        idle = '!activeDoc().savingRot && !activeDoc().rotTimer'
        pg.wait_for_function(layer, timeout=30000)
        hidden = lambda sel: ev(f'$({sel!r}).hidden')
        check('in_the_left_column', ev('!!$("#side #annBtn") && !!$("#side #annBar") && !!$("#side #boxOcrBtn")'))
        check('closed_at_first', [hidden('#annBtn'), hidden('#annBar'), hidden('#saveBtn'), ev('$("#saveBtn").disabled')] == [False, True, False, True])
        # 框选识别文字 is there on a page with words too, not only on scans; on the next page and on another screen as well
        check('box_reading_on_a_text_page', hidden('#boxOcrBtn') is False)
        pg.click('#nextPage'); pg.wait_for_function('state.currentPage === 2 && ' + layer, timeout=30000)
        check('box_reading_after_turning', hidden('#boxOcrBtn') is False)
        pg.click('#prevPage'); pg.wait_for_function('state.currentPage === 1 && ' + layer, timeout=30000)
        pg.click('.tab-btn[data-mode=merge]')
        check('box_reading_from_another_screen', hidden('#boxOcrBtn') is False)
        ev('() => { $("#ocrToggle").dataset.on = "1"; }')       # as if text recognition were installed: no install question
        pg.click('#boxOcrBtn'); pg.wait_for_selector('#boxLayer')
        check('box_reading_goes_to_view', [ev('state.mode'), ev('$("#boxOcrBtn").classList.contains("primary")')] == ['view', True])
        pg.click('#boxOcrBtn')
        check('box_reading_off_again', ev('!$("#boxLayer")'))
        ev('() => { delete $("#ocrToggle").dataset.on; }')
        pg.wait_for_function(layer, timeout=30000)
        pg.click('#annBtn')
        labels = ev('[...document.querySelectorAll("#annBar .ann-btn")].map(b => b.textContent.trim())')
        check('five_tools', labels == ['高亮文本', '区域高亮', '随意画', '文字批注', '文本框'], labels)
        check('opens_with_the_pen_and_a_pencil', [ev('annTool'), ev('$("#stage").classList.contains("annotating")'),
               ev('getComputedStyle(document.querySelector("#annLayer")).cursor.startsWith("url(")')] == ['ink', True, True])

        # ---- another screen folds the tools away; 批注 opens them again
        pg.click('.tab-btn[data-mode=merge]')
        pg.click('.tab-btn[data-mode=view]'); pg.wait_for_function(layer, timeout=30000)
        check('other_screen_folds', [hidden('#annBar'), ev('annTool')] == [True, None])
        pg.click('#annBtn')
        check('opens_again', [hidden('#annBar'), ev('annTool')] == [False, 'ink'])

        def box_of(sel):
            return ev(f'(() => {{ const r = document.querySelector({sel!r}).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }})()')

        def span(text):
            return ev('(t) => { const s = [...document.querySelectorAll("#textLayer span")].find(x => x.textContent === t); const r = s.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }', text)

        def pending():
            return ev('(activeDoc().annOps || []).length')

        def save():
            pg.keyboard.press('Control+s')
            pg.wait_for_function('!(activeDoc().annOps || []).length && ' + idle, timeout=30000)
            pg.wait_for_function(layer, timeout=30000)
            pg.wait_for_timeout(300)

        def pixel(fx, fy):
            return ev('([fx, fy]) => { const c = $("#pageCanvas"); return [...c.getContext("2d").getImageData(Math.round(fx * c.width), Math.round(fy * c.height), 1, 1).data].slice(0, 3); }', [fx, fy])

        # ---- the ▾ window: seven colours, 大小 and 透明度
        pg.click('#annBar .ann-more[data-tool="ink"]')
        colours = ev('[...document.querySelectorAll("#annPop .ann-color")].map(b => b.dataset.color)')
        check('seven_rainbow_colours', colours == ['#e53935', '#fb8c00', '#fdd835', '#43a047', '#00acc1', '#1e88e5', '#8e24aa'], colours)
        check('size_and_transparency', [ev('!!$("#annSize")'), ev('!!$("#annClear")')] == [True, True])
        ev('() => { const s = $("#annSize"); s.value = 6; s.dispatchEvent(new Event("input", { bubbles: true })); s.dispatchEvent(new Event("change", { bubbles: true })); }')
        pg.click('#annPop .ann-color[data-color="#1e88e5"]')
        check('stays_open_while_changed', not hidden('#annPop'))
        pg.mouse.click(5, 5)
        check('closes_on_a_click_elsewhere', hidden('#annPop'))
        pg.click('#annBar .ann-more[data-tool="hl"]')
        check('highlight_has_no_size', [ev('!!$("#annSize")'), ev('!!$("#annClear")')] == [False, True])
        pg.keyboard.press('Escape')

        # ---- 高亮文本: the tool on, then words selected
        pg.click('#annBar .ann-btn[data-tool="hl"]')
        x, y, w, h = span('DOC1 line 1 of page 1.')
        pg.mouse.move(x + 1, y + h / 2); pg.mouse.down(); pg.mouse.move(x + w - 1, y + h / 2, steps=8); pg.mouse.up()
        pg.wait_for_timeout(300)
        check('highlight_waits_for_save', [pending(), len(annots()), ev('$("#saveBtn").disabled'), ev('!!document.querySelector(".doc-tab.unsaved")')] == [1, 0, False, True])

        # ---- 区域高亮: green, 30% see-through, in the empty lower part
        cx, cy, cw, ch = box_of('#pageCanvas')
        pg.click('#annBar .ann-more[data-tool="area"]'); pg.click('#annPop .ann-color[data-color="#43a047"]')
        ev('() => { const s = $("#annClear"); s.value = 30; s.dispatchEvent(new Event("input", { bubbles: true })); }')
        pg.keyboard.press('Escape')
        check('colour_picks_the_tool', ev('annTool') == 'area')
        pg.mouse.move(cx + cw * 0.1, cy + ch * 0.70); pg.mouse.down(); pg.mouse.move(cx + cw * 0.4, cy + ch * 0.78, steps=6); pg.mouse.up()

        # ---- 随意画 (blue, 6 pt)
        pg.click('#annBar .ann-btn[data-tool="ink"]')
        pg.mouse.move(cx + cw * 0.6, cy + ch * 0.70); pg.mouse.down()
        for k in range(1, 11):
            pg.mouse.move(cx + cw * (0.6 + k * 0.02), cy + ch * (0.70 + (k % 2) * 0.03))
        pg.mouse.up()

        # ---- 文字批注: click, write (its words are on the page as they are typed), keep
        pg.click('#annBar .ann-btn[data-tool="note"]')
        pg.mouse.click(cx + cw * 0.8, cy + ch * 0.2)
        pg.wait_for_selector('#annBoxEdit')
        pg.keyboard.type('请复核 ตรวจสอบ')
        pg.keyboard.press('Control+Enter')
        check('note_words_on_the_page', ev('document.querySelector("#annLayer .ann-pend").textContent') == '请复核 ตรวจสอบ')

        # ---- 文本框: click, type, Ctrl+Enter
        pg.click('#annBar .ann-btn[data-tool="box"]')
        pg.mouse.click(cx + cw * 0.1, cy + ch * 0.86)
        pg.wait_for_selector('#annBoxEdit')
        pg.keyboard.type('文本框 Text box')
        pg.keyboard.press('Control+Enter')
        check('nothing_in_the_file_yet', [pending(), len(annots())] == [5, 0], [pending(), kinds()])
        check('drawn_over_the_page', ev('document.querySelectorAll("#annLayer .ann-pend > g, #annMul .ann-pend > g").length') == 5)

        # ---- a turn is saved on its own and leaves them alone
        pg.click('#rotR'); pg.wait_for_timeout(900); pg.wait_for_function(idle, timeout=30000); pg.wait_for_timeout(300)
        rot = PdfReader(str(DOC)).pages[0].get('/Rotate', 0)
        check('turn_saved_alone', [rot, len(annots()), pending()] == [90, 0, 5], [rot, kinds(), pending()])
        pg.click('#rotL'); pg.wait_for_timeout(900); pg.wait_for_function(idle, timeout=30000); pg.wait_for_function(layer, timeout=30000)
        check('turned_back', [PdfReader(str(DOC)).pages[0].get('/Rotate', 0), pending()] == [0, 5])

        # ---- 保存
        save()
        check('saved_on_save', subs() == ['/Highlight', '/Highlight', '/Ink', '/FreeText', '/FreeText'] and all(ap for _, _, ap, _ in annots()), kinds())
        check('save_button_done', [ev('$("#saveBtn").disabled'), ev('!!document.querySelector(".doc-tab.unsaved")')] == [True, False])
        hl, area, ink, note, box = [a for *_, a in annots()]
        check('highlight_is_yellow_half', [[round(float(v), 3) for v in hl['/C']], len(hl['/QuadPoints']) % 8, alpha(hl)] == [[0.992, 0.847, 0.208], 0, 0.5],
              [list(hl['/C']), alpha(hl)])
        check('area_see_through', alpha(area) == 0.7, alpha(area))
        check('ink_blue_and_thick', [[round(float(v), 3) for v in ink['/C']], float(ink['/BS']['/W']), len(ink['/InkList'][0]) >= 20] == [[0.118, 0.533, 0.898], 6.0, True], [list(ink['/C']), ink['/BS']])
        check('note_is_words_on_yellow', [note['/Contents'], [round(float(v), 2) for v in note['/C']], len(note['/AP']['/N'].get_object()['/Resources']['/XObject'])] == ['请复核 ตรวจสอบ', [1.0, 0.95, 0.66], 1], [note['/Contents'], list(note['/C'])])
        xo = box['/AP']['/N'].get_object()['/Resources']['/XObject']
        check('box_is_a_pdf_freetext', [box['/Contents'], len(xo)] == ['文本框 Text box', 1])
        cx, cy, cw, ch = box_of('#pageCanvas')
        col = pixel(0.25, 0.74)
        check('area_drawn_green', col[1] > col[0] + 30 and col[1] > col[2] + 30 and col[0] > 90, col)
        dark = ev('''(() => { const c = $("#pageCanvas"), g = c.getContext("2d"); const d = g.getImageData(Math.round(c.width * 0.1), Math.round(c.height * 0.86), Math.round(c.width * 0.25), Math.round(c.height * 0.03)).data;
                    let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] > 150 && d[i + 1] < 100) n++; return n; })()''')
        check('box_words_drawn_in_red', dark > 30, dark)

        # ---- the note: a click frames it, a double-click writes it again, saved with 保存
        pg.keyboard.press('Escape')                             # tool off
        check('esc_puts_the_tool_down', ev('annTool') is None)
        pg.mouse.click(cx + cw * 0.8 + 12, cy + ch * 0.2 + 8)
        pg.wait_for_selector('.ann-sel')
        check('note_framed', ev('[...document.querySelectorAll(".ann-sel button")].map(b => b.textContent)') == ['编辑', '删除'])
        pg.keyboard.press('Escape')
        check('esc_lets_it_go', ev('!document.querySelector(".ann-sel")'))
        pg.wait_for_timeout(600)
        pg.mouse.dblclick(cx + cw * 0.8 + 12, cy + ch * 0.2 + 8)
        pg.wait_for_selector('#annBoxEdit')
        check('note_opens', pg.input_value('#annBoxEdit') == '请复核 ตรวจสอบ', pg.input_value('#annBoxEdit'))
        pg.fill('#annBoxEdit', '已复核')
        pg.keyboard.press('Control+Enter')
        pg.wait_for_timeout(300)
        notes = lambda: [c for s, c in kinds() if s == '/FreeText' and '文本框' not in c]
        check('note_change_waits', [notes(), ev('document.querySelector("#annLayer .ann-pend").textContent')] == [['请复核 ตรวจสอบ'], '已复核'])
        pg.click('#saveBtn')
        pg.wait_for_function('!(activeDoc().annOps || []).length && ' + idle, timeout=30000); pg.wait_for_function(layer, timeout=30000)
        check('note_changed', notes() == ['已复核'], kinds())

        # ---- right-click the drawing: 删除这个批注 hides it at once, gone from the file with 保存
        pg.mouse.click(cx + cw * 0.7, cy + ch * 0.715, button='right')
        menu = ev('[...document.querySelectorAll(".ctx .ctx-item span")].map(s => s.textContent)')
        check('menu_offers_delete', menu[:1] == ['删除这个批注'], menu)
        ev('() => { [...document.querySelectorAll(".ctx .ctx-item")].find(b => b.textContent.includes("删除这个批注")).click(); }')
        pg.wait_for_timeout(800)
        col = pixel(0.7, 0.715)
        check('deleted_hidden_before_save', ['/Ink' in subs(), ev('annItems().some(it => it.a && it.a.subtype === "Ink")')] == [True, False], [subs(), col])
        save()
        check('deleted_from_file', '/Ink' not in subs(), subs())

        # ---- a mark not saved yet: right-click deletes it from the page
        pg.click('#annBar .ann-btn[data-tool="ink"]')
        pg.mouse.move(cx + cw * 0.6, cy + ch * 0.5); pg.mouse.down(); pg.mouse.move(cx + cw * 0.75, cy + ch * 0.5, steps=6); pg.mouse.up()
        check('one_pending', pending() == 1)
        pg.mouse.click(cx + cw * 0.68, cy + ch * 0.5, button='right')
        ev('() => { [...document.querySelectorAll(".ctx .ctx-item")].find(b => b.textContent.includes("删除这个批注")).click(); }')
        check('pending_deleted', [pending(), ev('$("#saveBtn").disabled')] == [0, True])

        # ---- Ctrl+Z, a step at a time, back to the file as it was opened (saved steps undone with the next 保存)
        pg.keyboard.press('Escape')
        pg.mouse.click(cx + cw * 0.5, cy + ch * 0.5)
        pg.keyboard.press('Control+z')
        check('undo_brings_back_a_deleted_mark', pending() == 1)
        pg.keyboard.press('Control+z')
        check('undo_takes_back_the_mark', [pending(), ev('$("#saveBtn").disabled')] == [0, True])
        pg.keyboard.press('Control+z')                          # the drawing deleted and saved: back, on the page at once
        pg.wait_for_timeout(500)
        check('saved_delete_undone_on_screen', [ev('document.querySelectorAll("#annLayer .ann-pend image").length'), '/Ink' in subs()] == [1, False])
        pg.keyboard.press('Control+z')                          # the note's change
        pg.wait_for_timeout(500)
        check('note_change_undone_on_screen', '请复核 ตรวจสอบ' in ev('document.querySelector("#annLayer .ann-pend").textContent'))
        save()
        check('undone_into_the_file', kinds() == [('/Highlight', ''), ('/Highlight', ''), ('/FreeText', '请复核 ตรวจสอบ'), ('/FreeText', '文本框 Text box'), ('/Ink', '')], kinds())
        for _ in range(5):                                      # the five made at first, last first
            pg.keyboard.press('Control+z'); pg.wait_for_timeout(150)
        check('nothing_left_to_undo', ev('annUndo()') is False)
        save()
        check('back_to_the_original', annots() == [], kinds())
        check('other_pages_untouched', all(not PdfReader(str(DOC)).pages[i].get('/Annots') for i in range(1, 10)))

        # ---- closing the tab with 批注 not saved asks: 取消 keeps it open, 保存 saves and closes
        pg.click('#annBtn') if hidden('#annBar') else None
        pg.click('#annBar .ann-btn[data-tool="ink"]') if ev('annTool') != 'ink' else None
        pg.mouse.move(cx + cw * 0.6, cy + ch * 0.5); pg.mouse.down(); pg.mouse.move(cx + cw * 0.75, cy + ch * 0.55, steps=6); pg.mouse.up()
        pg.keyboard.press('Control+w')
        pg.wait_for_selector('#askDlg:not([hidden])', timeout=10000)
        check('close_asks', pg.text_content('#askTitle') == '保存批注吗？', pg.text_content('#askTitle'))
        ev('() => { [...document.querySelectorAll("#askActions button")].find(b => b.textContent === "取消").click(); }')
        pg.wait_for_timeout(300)
        check('cancel_keeps_it', [ev('docs.length'), pending()] == [1, 1])
        pg.keyboard.press('Control+p')                          # printing prints the file: asks first
        pg.wait_for_selector('#askDlg:not([hidden])', timeout=10000)
        check('print_asks', pg.text_content('#askTitle') == '批注还没有保存', pg.text_content('#askTitle'))
        ev('() => { [...document.querySelectorAll("#askActions button")].find(b => b.textContent === "取消").click(); }')
        pg.wait_for_timeout(300)
        check('print_cancelled', [hidden('#printDlg'), pending()] == [True, 1])
        # the window too (as its × does: Windows' close message; a page's own window.close() is not the same)
        if os.name == 'nt':
            subprocess.run(['powershell', '-NoProfile', '-Command', f'(Get-Process -Id {app.proc.pid}).CloseMainWindow() | Out-Null'], capture_output=True)
            pg.wait_for_selector('#askDlg:not([hidden])', timeout=10000)
            check('window_close_asks', pg.text_content('#askTitle') == '保存批注吗？')
            ev('() => { [...document.querySelectorAll("#askActions button")].find(b => b.textContent === "取消").click(); }')
            pg.wait_for_timeout(500)
            check('window_stays', ev('docs.length') == 1)
        pg.keyboard.press('Control+w')
        pg.wait_for_selector('#askDlg:not([hidden])', timeout=10000)
        ev('() => { [...document.querySelectorAll("#askActions button")].find(b => b.textContent === "保存").click(); }')
        pg.wait_for_function('docs.length === 0', timeout=30000)
        check('save_and_close', subs() == ['/Ink'], subs())

        # ---- a protected PDF can't; a picture has no button
        app.start(D / 'locked.pdf'); pg.wait_for_selector('#pwDlg:not([hidden])', timeout=30000)
        pg.fill('#pwInput', '1234'); pg.keyboard.press('Enter'); pg.wait_for_function('state.fileName === "locked.pdf"', timeout=30000); pg.wait_for_timeout(500)
        pg.click('#annBtn')
        pg.wait_for_selector('#msgDlg:not([hidden])', timeout=10000)
        check('protected_cannot', [pg.text_content('#msgTitle'), ev('annTool'), hidden('#annBar')] == ['不能加批注', None, True], [pg.text_content('#msgTitle'), ev('annTool')])
        pg.click('#msgOk')
        app.start(D / 'photo.jpg'); pg.wait_for_function('state.fileName === "photo.jpg"', timeout=30000); pg.wait_for_timeout(500)
        check('picture_has_no_button', [hidden('#annBtn'), hidden('#annBar'), hidden('#saveBtn')] == [True, True, True])
        check('picture_has_box_reading', hidden('#boxOcrBtn') is False)
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
