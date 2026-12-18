# 打印 sends the sheets as a PDF to Chromium's own PDF printing, so text and lines reach the printer as text and lines
# (as WPS prints them), not as pictures of the pages. GR_TEST_DIALOGS' { print } gets the printout as a PDF instead of
# the printer, and next to it what the printer would be asked. Checked here: real text, no page pictures, the pages
# chosen, odd pages, reverse order; every sheet the paper's size and upright on it; landscape pages turned to fill it
# (纸张方向 自动) or shrunk onto it (纵向); 适合打印边距, 实际大小 and 自定义比例; A3 onto A4; several pages on a
# sheet and a booklet's order; a note kept on a shared sheet; a picture; a protected PDF; copies, grey and two-sided.
import json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pikepdf
from playwright.sync_api import sync_playwright
from pypdf import PdfReader, PdfWriter
from helpers import App, FIX, Report, display, out_dir

D = out_dir('print-pdf-files')
ANSWERS = D / 'answers.json'
shutil.copy(FIX / 'doc1.pdf', D / 'report.pdf')
shutil.copy(FIX / 'landscape.pdf', D / 'wide.pdf')
shutil.copy(FIX / 'pw' / 'pw_aes128.pdf', D / 'locked.pdf')
shutil.copy(FIX / 'img' / 'photo.jpg', D / 'photo.jpg')
w = PdfWriter()
w.add_blank_page(842, 1191)                              # A3
w.add_blank_page(420, 595)                               # A5
w.write(D / 'sizes.pdf')
with pikepdf.open(FIX / 'doc2.pdf') as pdf:              # page 1 with a note as 批注 saves them: a red square, printable
    look = pikepdf.Stream(pdf, b'1 0 0 rg 0 0 100 100 re f')
    look.Type, look.Subtype, look.BBox = pikepdf.Name.XObject, pikepdf.Name.Form, [0, 0, 100, 100]
    pdf.pages[0].Annots = pdf.make_indirect([pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Square, Rect=[100, 300, 300, 500], F=4, AP=pikepdf.Dictionary(N=look)))])
    pdf.save(D / 'noted.pdf')
r = Report()
check = r.check
A4 = [595, 842]


def shown(page):
    """The page's size as it is seen (its turn applied), rounded."""
    w, h = float(page.mediabox.width), float(page.mediabox.height)
    if (page.get('/Rotate') or 0) % 180:
        w, h = h, w
    return [round(w), round(h)]


def has_pictures(page):
    xo = page.get('/Resources', {}).get('/XObject') or {}
    return any(x.get_object().get('/Subtype') == '/Image' for x in xo.values())


def text_x(page, word):
    """Where on the sheet (pt from its left edge) the text starting with word is."""
    found = []

    def visit(text, cm, tm, font, size):
        if text.startswith(word):
            found.append(tm[4] * cm[0] + tm[5] * cm[2] + cm[4])
    page.extract_text(visitor_text=visit)
    return round(found[0] - float(page.mediabox.left)) if found else None


with display(), sync_playwright() as pw:
    app = App('print-pdf', env={'GR_TEST_DIALOGS': str(ANSWERS)})
    app.start()
    try:
        b, pg = app.page(pw)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        ev = pg.evaluate
        pg.wait_for_function('typeof state === "object" && settingsSeen', timeout=30000)
        ev('() => { localStorage.setItem("ocrOffered", "1"); localStorage.removeItem("printPrefs"); ocrCard({ title: "" }); closeOcrCard(); }')

        def open_file(path, name):
            app.start(path)
            pg.wait_for_function(f'state.fileName === {json.dumps(name)} && document.querySelector("#pageCanvas").width > 0', timeout=30000)

        def open_dialog(rng=None):
            pg.keyboard.press('Control+p'); pg.wait_for_selector('#printDlg:not([hidden])')
            pg.wait_for_function('document.querySelector("#pdPrinter").options.length > 0')
            if rng:
                pg.check('input[name=pdRange][value=custom]'); pg.fill('#pdCustom', rng)

        def print_out(out, rng=None, orient='auto', scale='fit', mode=None, setup=None):
            """Prints the shown document (all pages, or the range) and returns the printout and what the printer was asked."""
            out = D / out
            ANSWERS.write_text(json.dumps({'print': str(out)}))
            open_dialog(rng)
            pg.check(f'input[name=pdOrient][value={orient}]')
            pg.check(f'input[name=pdScale][value={scale}]')
            if mode:
                pg.click(f'#pdMode button[data-mode={mode}]')
            if setup:
                setup()
            pg.click('#pdGo')
            pg.wait_for_function('document.querySelector("#printDlg").hidden', timeout=60000)
            asked = Path(str(out) + '.json')
            return (PdfReader(str(out)) if out.exists() else None), (json.loads(asked.read_text()) if asked.exists() else None)

        open_file(D / 'report.pdf', 'report.pdf')
        open_dialog()
        check('printer_list_filled', ev('document.querySelector("#pdPrinter").options.length') >= 1)
        printers = ev('printers.map((p) => p.name)')
        pg.wait_for_timeout(500)
        check('preview_drawn', ev('document.querySelector("#pdCanvas").width') > 100 and pg.text_content('#pdSheets') == '10',
              [ev('document.querySelector("#pdCanvas").width'), pg.text_content('#pdSheets')])
        pg.click('#pdMode button[data-mode=nup]'); pg.wait_for_timeout(300)
        check('preview_counts_sheets', pg.text_content('#pdSheets') == '3', pg.text_content('#pdSheets'))
        pg.click('#pdNext'); pg.wait_for_timeout(300)
        check('preview_turns', ev('document.querySelector("#pdSheet").value') == '2', ev('document.querySelector("#pdSheet").value'))
        pg.click('#pdCancel')

        got, asked = print_out('report.pdf', '2-3,7')
        texts = [p.extract_text() for p in got.pages] if got else []
        check('chosen_pages_as_text', [('DOC1 PAGE %d' % n) in t for n, t in zip((2, 3, 7), texts)] == [True] * 3 and len(texts) == 3,
              [t[:30] for t in texts])
        check('no_page_pictures', got is not None and not any(has_pictures(p) for p in got.pages))
        check('a4_stays_a4', got is not None and all(shown(p) == A4 for p in got.pages), got and [shown(p) for p in got.pages])
        check('fit_to_printable_area', got is not None and text_x(got.pages[0], 'DOC1') == 70, got and text_x(got.pages[0], 'DOC1'))
        check('printer_asked_as_chosen', asked is not None and (asked.get('deviceName') in printers if printers else asked.get('silent') is False),
              [asked, printers])
        check('says_preparing_in_chinese', ev('t("正在准备打印…")') == '正在准备打印…')

        actual, _ = print_out('report-actual.pdf', '1', scale='actual')
        check('actual_size', actual is not None and text_x(actual.pages[0], 'DOC1') == 60, actual and text_x(actual.pages[0], 'DOC1'))
        half, _ = print_out('report-half.pdf', '1', scale='custom', setup=lambda: pg.fill('#pdPct', '50'))
        check('custom_scale', half is not None and text_x(half.pages[0], 'DOC1') == 179, half and text_x(half.pages[0], 'DOC1'))

        def odd_reversed():
            pg.select_option('#pdParity', 'odd'); pg.check('#pdReverse')
            pg.fill('#pdCopies', '2'); pg.check('#pdGray'); pg.check('#pdDuplex')
        odd, asked = print_out('report-odd.pdf', '1-6', setup=odd_reversed)
        check('odd_pages_reversed', odd is not None and [t.split('PAGE ')[1][:1] for t in (p.extract_text() for p in odd.pages)] == ['5', '3', '1'],
              odd and [p.extract_text()[:20] for p in odd.pages])
        if printers:
            check('copies_grey_two_sided_asked', asked is not None and [asked['copies'], asked['color'], asked['duplexMode'], asked['pageSize']] == [2, False, 'longEdge', 'A4'], asked)

        two, _ = print_out('report-2up.pdf', '1-4', mode='nup', setup=lambda: pg.select_option('#pdPerSheet', '2'))
        t2 = [p.extract_text() for p in two.pages] if two else []
        check('two_per_sheet', len(t2) == 2 and 'PAGE 1' in t2[0] and 'PAGE 2' in t2[0] and 'PAGE 3' in t2[1] and 'PAGE 4' in t2[1]
              and all(shown(p) == A4 for p in two.pages) and not any(has_pictures(p) for p in two.pages), [t[:60] for t in t2])
        book, asked = print_out('report-booklet.pdf', '1-4', mode='booklet')
        tb = [p.extract_text() for p in book.pages] if book else []
        order = lambda t: [int(x[:2].strip()) for x in t.split('PAGE ')[1:]]
        check('booklet_order', [order(t) for t in tb] == [[4, 1], [2, 3]], [t[:60] for t in tb])
        if printers:
            check('booklet_two_sided_short_edge', asked is not None and asked['duplexMode'] == 'shortEdge', asked)

        open_file(D / 'wide.pdf', 'wide.pdf')
        turned, _ = print_out('wide-turned.pdf')
        flat, _ = print_out('wide-flat.pdf', orient='portrait')
        upright = lambda p: (p.get('/Rotate') or 0) % 180 == 0        # the printout keeps the sheet's own turn
        check('landscape_turned_to_fill_portrait', turned is not None and all(shown(p) == A4 and not upright(p) for p in turned.pages),
              turned and [[shown(p), upright(p)] for p in turned.pages])
        check('landscape_shrunk_onto_portrait_when_asked', flat is not None and all(shown(p) == A4 and upright(p) for p in flat.pages),
              flat and [[shown(p), upright(p)] for p in flat.pages])

        open_file(D / 'sizes.pdf', 'sizes.pdf')
        sizes, _ = print_out('sizes-out.pdf', scale='shrink')
        check('every_sheet_is_the_paper', sizes is not None and [shown(p) for p in sizes.pages] == [A4, A4], sizes and [shown(p) for p in sizes.pages])

        open_file(D / 'noted.pdf', 'noted.pdf')
        open_dialog()
        pg.click('#pdMode button[data-mode=nup]')
        red = ev('''async () => {
          const s = printSettings(), sheets = [];
          for (const sh of planSheets(printList(s), s)) sheets.push({ ...(await placeSheet(sh, s)), single: false });
          const d = await pdfjsLib.getDocument({ data: await printPdfBytes(sheets) }).promise;
          const p = await d.getPage(1), vp = p.getViewport({ scale: 1 }), c = document.createElement('canvas');
          c.width = vp.width; c.height = vp.height;
          await p.render({ canvasContext: c.getContext('2d'), viewport: vp }).promise;
          const px = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0;
          for (let i = 0; i < px.length; i += 4) if (px[i] > 200 && px[i + 1] < 60 && px[i + 2] < 60) n++;
          return { n, annots: (await p.getAnnotations()).length };
        }''')
        check('note_kept_on_shared_sheet', red['n'] > 500 and red['annots'] == 0, red)
        pg.click('#pdCancel')

        open_file(D / 'photo.jpg', 'photo.jpg')
        photo, _ = print_out('photo-out.pdf')
        check('picture_prints_on_a4', photo is not None and shown(photo.pages[0]) == A4, photo and shown(photo.pages[0]))

        app.start(D / 'locked.pdf')
        pg.wait_for_selector('#pwDlg:not([hidden])', timeout=30000)
        pg.fill('#pwInput', '1234'); pg.keyboard.press('Enter')
        pg.wait_for_function('state.fileName === "locked.pdf" && document.querySelector("#pageCanvas").width > 0', timeout=30000)
        locked, _ = print_out('locked-out.pdf')
        check('protected_pdf_prints', locked is not None and len(locked.pages) == 3 and not has_pictures(locked.pages[0]),
              locked and len(locked.pages))
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
