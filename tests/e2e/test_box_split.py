# 拆分到新页面 in 合并拆分's page preview in the real program: a box dragged over the page (two receipts side by side, as
# a scan often has them); its content becomes a page of its own right after, and the page keeps the rest (cut, not
# shrunk). A box in the middle of a page: the rest keeps everything around it, the box itself covered white. Undo,
# Esc, exporting, and splitting such a page off as a file (saved beside the original).
import shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from pypdf import PdfReader
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from helpers import App, CATCH_DOWNLOADS, Report, display, out_dir, take_download

D = out_dir('box-split-files')
W, H = landscape(A4)
c = canvas.Canvas(str(D / 'receipts.pdf'), pagesize=(W, H))
c.setFillColor(HexColor('#f4b4b4')); c.rect(20, 20, W / 2 - 40, H - 40, stroke=0, fill=1)      # left receipt: red
c.setFillColor(HexColor('#b4c8f4')); c.rect(W / 2 + 20, 20, W / 2 - 40, H - 40, stroke=0, fill=1)   # right receipt: blue
c.showPage()
c.setFillColor(HexColor('#b4f4c0')); c.rect(W / 2 - 80, H / 2 - 60, 160, 120, stroke=0, fill=1)   # a green note in the middle
c.setFillColor(HexColor('#f4e4a4')); c.rect(20, 20, 120, 80, stroke=0, fill=1)                    # a yellow corner
c.showPage()
c.save()
r = Report()
check = r.check

with display(), sync_playwright() as pw:
    app = App('box-split')
    app.start('--split', D / 'receipts.pdf')
    try:
        b, pg = app.page(pw)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        ev = pg.evaluate
        pg.wait_for_function('typeof org === "object" && org.pages.length === 2 && !org.collapsed.size', timeout=30000)
        ev('() => { localStorage.setItem("ocrOffered", "1"); ocrCard({ title: "" }); closeOcrCard(); }')

        def drag_box(fx0, fy0, fx1, fy1):
            x, y, w, h = ev('(() => { const r = $("#pvCanvas").getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()')
            pg.mouse.move(x + fx0 * w, y + fy0 * h); pg.mouse.down(); pg.mouse.move(x + fx1 * w, y + fy1 * h, steps=8); pg.mouse.up()

        def colour(fx, fy):
            """The preview's colour at that fraction of the page: 'red', 'blue', 'green', 'yellow' or 'white'."""
            px = ev('([fx, fy]) => { const c = $("#pvCanvas"); return [...c.getContext("2d").getImageData(Math.round(fx * (c.width - 1)), Math.round(fy * (c.height - 1)), 1, 1).data]; }', [fx, fy])
            r_, g, b_ = px[:3]
            if min(r_, g, b_) > 235: return 'white'
            if r_ > 200 and g > 200 and b_ < 190: return 'yellow'
            return 'green' if g > r_ and g > b_ else 'red' if r_ > b_ else 'blue'

        drawn = lambda: ev('org.previewTask ? org.previewTask.promise.then(() => true, () => true) : true')
        ev('() => { orgOpenPreview(org.pages[0].uid); }'); pg.wait_for_timeout(300); drawn(); pg.wait_for_timeout(300)
        check('button_waits_for_a_box', [pg.text_content('#pvSplit'), ev('$("#pvSplit").disabled')] == ['拆分到新页面', True])
        drag_box(0.01, 0.01, 0.5, 0.99)
        check('box_drawn', [ev('$("#pvSplit").disabled'), ev('$("#pvBox").hidden')] == [False, False])
        pg.keyboard.press('Escape')
        check('esc_drops_the_box_first', [ev('$("#pvSplit").disabled'), ev('$("#orgPreview").hidden')] == [True, False])

        # ---- the left receipt to a page of its own; the page keeps the right one
        drag_box(0.01, 0.01, 0.5, 0.99)
        pg.click('#pvSplit')
        pg.wait_for_function('org.pages.length === 3', timeout=30000); pg.wait_for_timeout(300); drawn(); pg.wait_for_timeout(300)
        rest = [colour(0.5, 0.5), ev('(() => { const c = $("#pvCanvas"); return c.width < c.height; })()')]
        check('page_keeps_the_rest', rest == ['blue', True], rest)        # only the right half, standing
        ev('() => orgPreviewStep(1)'); pg.wait_for_timeout(300); drawn(); pg.wait_for_timeout(300)
        check('box_is_the_next_page', [colour(0.5, 0.5), ev('org.pages.findIndex(p => p.uid === org.previewUid)')] == ['red', 1], [colour(0.5, 0.5), ev('org.pages.findIndex(p => p.uid === org.previewUid)')])
        check('status_says_so', ev('$("#orgStatus").textContent') == '已把框住的内容拆分到新的一页（第 2 页）', ev('$("#orgStatus").textContent'))

        # ---- a box in the middle: the rest keeps what is around it, the box covered white
        ev('() => orgPreviewStep(1)'); pg.wait_for_timeout(300); drawn(); pg.wait_for_timeout(300)
        drag_box(0.35, 0.3, 0.65, 0.7)
        pg.click('#pvSplit'); pg.wait_for_function('org.pages.length === 4', timeout=30000); pg.wait_for_timeout(300); drawn(); pg.wait_for_timeout(300)
        check('middle_box_covered_white', [colour(0.5, 0.5), colour(0.08, 0.9)] == ['white', 'yellow'], [colour(0.5, 0.5), colour(0.08, 0.9)])
        ev('() => orgPreviewStep(1)'); pg.wait_for_timeout(300); drawn(); pg.wait_for_timeout(300)
        check('middle_box_on_its_own', colour(0.5, 0.5) == 'green', colour(0.5, 0.5))
        pg.keyboard.press('Escape'); pg.wait_for_timeout(200)

        # ---- exported: four pages, cut by their crop boxes
        ev(CATCH_DOWNLOADS)
        pg.click('#orgExport')
        take_download(pg, D / 'out.pdf')
        boxes = [[round(float(v)) for v in p.cropbox] for p in PdfReader(str(D / 'out.pdf')).pages]
        check('exported', len(boxes) == 4 and boxes[0][0] > 400 and boxes[1][2] < 440, boxes)   # right half, then left half

        # ---- a page made this way split off as a file: beside the original, which is not touched
        before = (D / 'receipts.pdf').read_bytes()
        ev('() => { orgSplit([org.pages[1].uid]); }')
        pg.wait_for_function('org.pages.length === 5', timeout=30000); pg.wait_for_timeout(500)
        check('split_off_beside_original', [(D / 'receipts_1.pdf').exists(), (D / 'receipts.pdf').read_bytes() == before, ev('$("#askDlg").hidden')] == [True, True, True],
              [(D / 'receipts_1.pdf').exists(), ev('$("#askDlg").hidden')])

        # ---- undo goes back step by step
        for _ in range(3): pg.keyboard.press('Control+z')
        check('undo', ev('org.pages.length') == 2, ev('org.pages.length'))
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
