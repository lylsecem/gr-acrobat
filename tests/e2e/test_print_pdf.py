# 打印 sends the pages as a PDF to Chromium's own PDF printing, so text and lines reach the printer as text and lines
# (as WPS prints them), not as pictures of the pages. GR_TEST_DIALOGS' { print } gets the printout as a PDF instead of
# Windows' print window: what is in it is checked here — real text, no page pictures, the pages chosen, landscape pages
# turned, a page larger than A4 shrunk to A4, a smaller one left at its size, a picture filling A4, a protected PDF.
import json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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
r = Report()
check = r.check
A4 = (595.28, 841.89)


def shown(page):
    """The page's size as it is seen (its turn applied), rounded."""
    w, h = float(page.mediabox.width), float(page.mediabox.height)
    if (page.get('/Rotate') or 0) % 180:
        w, h = h, w
    return [round(w), round(h)]


def has_pictures(page):
    xo = page.get('/Resources', {}).get('/XObject') or {}
    return any(x.get_object().get('/Subtype') == '/Image' for x in xo.values())


with display(), sync_playwright() as pw:
    app = App('print-pdf', env={'GR_TEST_DIALOGS': str(ANSWERS)})
    app.start()
    try:
        b, pg = app.page(pw)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        ev = pg.evaluate
        pg.wait_for_function('typeof state === "object" && settingsSeen', timeout=30000)
        ev('() => { localStorage.setItem("ocrOffered", "1"); ocrCard({ title: "" }); closeOcrCard(); }')

        def open_file(path, name):
            app.start(path)
            pg.wait_for_function(f'state.fileName === {json.dumps(name)} && document.querySelector("#pageCanvas").width > 0', timeout=30000)

        def print_out(out, rng=None, turn=True):
            """Prints the shown document (all pages, or the range) and returns the printout."""
            out = D / out
            ANSWERS.write_text(json.dumps({'print': str(out)}))
            pg.keyboard.press('Control+p'); pg.wait_for_selector('#printDlg:not([hidden])')
            if rng:
                pg.check('input[name=pdRange][value=custom]'); pg.fill('#pdCustom', rng)
            pg.set_checked('#pdAutoRot', turn)
            pg.click('#pdGo')
            pg.wait_for_function('document.querySelector("#printDlg").hidden', timeout=60000)
            return PdfReader(str(out)) if out.exists() else None

        open_file(D / 'report.pdf', 'report.pdf')
        got = print_out('report.pdf', '2-3,7')
        texts = [p.extract_text() for p in got.pages] if got else []
        check('chosen_pages_as_text', [('DOC1 PAGE %d' % n) in t for n, t in zip((2, 3, 7), texts)] == [True] * 3 and len(texts) == 3,
              [t[:30] for t in texts])
        check('no_page_pictures', got is not None and not any(has_pictures(p) for p in got.pages))
        check('a4_stays_a4', got is not None and all(shown(p) == [595, 842] for p in got.pages), got and [shown(p) for p in got.pages])
        check('says_preparing_in_chinese', ev('t("正在准备打印…")') == '正在准备打印…')

        open_file(D / 'wide.pdf', 'wide.pdf')
        turned = print_out('wide-turned.pdf')
        flat = print_out('wide-flat.pdf', turn=False)
        check('landscape_turned_to_fill_portrait', turned is not None and all(s[0] < s[1] for s in map(shown, turned.pages)),
              turned and [shown(p) for p in turned.pages])
        check('landscape_kept_when_asked', flat is not None and all(s[0] > s[1] for s in map(shown, flat.pages)),
              flat and [shown(p) for p in flat.pages])

        open_file(D / 'sizes.pdf', 'sizes.pdf')
        sizes = print_out('sizes-out.pdf')
        check('larger_than_a4_shrunk_smaller_kept', sizes is not None and [shown(p) for p in sizes.pages] == [[595, 842], [420, 595]],
              sizes and [shown(p) for p in sizes.pages])

        open_file(D / 'photo.jpg', 'photo.jpg')
        photo = print_out('photo-out.pdf')
        s = shown(photo.pages[0]) if photo else None
        check('picture_fills_a4', s is not None and (s[0] == 595 or s[1] == 842) and s[0] <= 595 and s[1] <= 842, s)

        app.start(D / 'locked.pdf')
        pg.wait_for_selector('#pwDlg:not([hidden])', timeout=30000)
        pg.fill('#pwInput', '1234'); pg.keyboard.press('Enter')
        pg.wait_for_function('state.fileName === "locked.pdf" && document.querySelector("#pageCanvas").width > 0', timeout=30000)
        locked = print_out('locked-out.pdf')
        check('protected_pdf_prints', locked is not None and len(locked.pages) == 3 and not has_pictures(locked.pages[0]),
              locked and len(locked.pages))
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
