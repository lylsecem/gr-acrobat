# 一键拆分 in 合并拆分 in the real program: every page of a document becomes a file of its own, PDF or PNG as picked, in a
# new folder named like the document beside it (a taken name gets " (2)"; nothing is overwritten, the original stays).
# The pages as on the board: its order, its turns, without pages deleted there. With pages selected only their documents
# are split, otherwise every document on the board. Cancelling writes nothing.
import hashlib, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from PIL import Image
from pypdf import PdfReader
from helpers import App, FIX, Report, display, out_dir

D = out_dir('split-all-files')
for n in ('doc1.pdf', 'doc2.pdf'):
    shutil.copy(FIX / n, D / n)
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
KEPT = {n: sha(D / n) for n in ('doc1.pdf', 'doc2.pdf')}
head = lambda p: (PdfReader(str(p)).pages[0].extract_text() or '').split('\n')[0].strip()
folders = lambda: sorted(x.name for x in D.iterdir() if x.is_dir())
r = Report()
check = r.check

with display(), sync_playwright() as pw:
    app = App('split-all')
    app.start('--merge', D / 'doc1.pdf', D / 'doc2.pdf')
    try:
        b, pg = app.page(pw)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        ev = pg.evaluate
        pg.wait_for_function('typeof org === "object" && org.sources.size === 2 && org.pages.length === 13', timeout=30000)
        ev('() => { localStorage.setItem("ocrOffered", "1"); ocrCard({ title: "" }); closeOcrCard(); }')
        check('button_there', [pg.text_content('#orgSplitAll'), ev('$("#orgSplitAll").disabled')] == ['一键拆分', False])
        # on the board: doc1's page 2 turned right, its page 3 deleted; one of doc1's pages selected
        ev('''() => { const d1 = [...org.sources.values()].find(s => s.name === "doc1.pdf").id;
                      const mine = org.pages.filter(p => p.src === d1);
                      mine[1].rot = 90; org.pages.splice(org.pages.indexOf(mine[2]), 1);
                      org.selected.clear(); org.selected.add(mine[4].uid); renderOrg(); }''')
        answer = lambda label: ev(f'() => {{ [...document.querySelectorAll("#askActions button")].find(b => b.textContent === "{label}").click(); }}')

        # ---- cancelled: nothing written
        pg.click('#orgSplitAll'); pg.wait_for_selector('#askDlg:not([hidden])')
        text = pg.text_content('#askText')
        check('asks_format_for_selected_document', '「doc1.pdf」' in text and 'doc2' not in text and '9 个' in text and
              [b.strip() for b in ev('[...document.querySelectorAll("#askActions button")].map(b => b.textContent)')][:2] == ['PDF', '图片（PNG）'], text)
        answer('取消'); pg.wait_for_timeout(500)
        check('cancel_writes_nothing', folders() == [], folders())

        # ---- PDF, only the selected page's document: its 9 pages as on the board
        pg.click('#orgSplitAll'); pg.wait_for_selector('#askDlg:not([hidden])'); answer('PDF')
        pg.wait_for_function('document.querySelector("#askTitle").textContent === "已拆分为 9 个文件"', timeout=60000)
        files = sorted((D / 'doc1').glob('*.pdf'), key=lambda p: int(p.stem.split('第')[1].rstrip('页')))
        check('pdf_folder_named_like_the_document', [folders(), len(files)] == [['doc1'], 9], [folders(), [f.name for f in files]])
        check('one_page_each_in_board_order', [len(PdfReader(str(f)).pages) for f in files] == [1] * 9 and
              [head(f) for f in files] == [f'DOC1 PAGE {n}' for n in (1, 2, 4, 5, 6, 7, 8, 9, 10)], [head(f) for f in files])
        check('turn_kept', [PdfReader(str(f)).pages[0].rotation for f in files[:3]] == [0, 90, 0])
        check('names', files[0].name == 'doc1_第1页.pdf', files[0].name)
        check('tells_where', str(D / 'doc1') in pg.text_content('#askText'), pg.text_content('#askText'))
        answer('知道了')

        # ---- PNG, nothing selected: every document, each into its own folder ("doc1" is taken now)
        ev('() => { org.selected.clear(); renderOrg(); }')
        pg.click('#orgSplitAll'); pg.wait_for_selector('#askDlg:not([hidden])'); answer('图片（PNG）')
        pg.wait_for_function('document.querySelector("#askTitle").textContent === "已拆分为 12 个文件"', timeout=90000)
        pngs1, pngs2 = sorted((D / 'doc1 (2)').glob('*.png')), sorted((D / 'doc2').glob('*.png'))
        check('png_every_document', [folders(), len(pngs1), len(pngs2)] == [['doc1', 'doc1 (2)', 'doc2'], 9, 3], [folders(), len(pngs1), len(pngs2)])
        w1, h1 = Image.open(D / 'doc1 (2)' / 'doc1_第1页.png').size
        w2, h2 = Image.open(D / 'doc1 (2)' / 'doc1_第2页.png').size
        check('png_turned_as_on_board', h1 > w1 and w2 > h2, [(w1, h1), (w2, h2)])
        answer('知道了')
        check('originals_untouched', {n: sha(D / n) for n in KEPT} == KEPT)
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
