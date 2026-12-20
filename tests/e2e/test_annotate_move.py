# 批注 clicked, moved and deleted in 查看: a click on one puts a dashed frame round it (with any tool picked, or none), a
# drag moves it, 删除 or the Delete key deletes it, a click elsewhere or Esc lets it go; nothing is drawn by such a click.
# The same for one already in the file: it leaves its old place on the page at once, 保存 writes the new place (its own
# picture of itself untouched), and Ctrl+Z goes back step by step, before and after saving. 文字批注 show their words on
# the page: while typing, once made, once saved; the old ones (an icon in the file) and other programs' notes too.
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject
from helpers import App, FIX, Report, display, out_dir

D = out_dir('annotate-move')
DOC, NOTES, TURNED = D / 'doc.pdf', D / 'notes.pdf', D / 'turned.pdf'


def obj(**kw):
    conv = lambda v: v if hasattr(v, 'write_to_stream') else NameObject(v) if isinstance(v, str) else NumberObject(v) if isinstance(v, int) \
        else ArrayObject(FloatObject(x) for x in v)
    return DictionaryObject({NameObject('/' + k): conv(v) for k, v in kw.items()})


def make(path, *notes, turn=0):
    w = PdfWriter(clone_from=str(FIX / 'doc1.pdf'))
    page = w.pages[0]
    if turn: page.rotate(turn)
    for n, alone in notes:
        page.setdefault(NameObject('/Annots'), ArrayObject()).append(n if alone else w._add_object(n))
    w.write(str(path))


make(DOC)
make(TURNED, turn=90)
note = lambda text, rect, color, **kw: obj(Type='/Annot', Subtype='/Text', Rect=rect, C=color, Contents=TextStringObject(text), F=4, **kw)
make(NOTES,
     (note('旧的批注 โน้ตเก่า', [300, 300, 320, 320], [0.984, 0.82, 0.25], Name='/Comment'), False),   # as this program made them up to 3.4
     (note('Foreign note', [300, 200, 318, 218], [1.0, 1.0, 0.0], Name='/Note'), False),
     (note('No number of its own', [300, 120, 318, 138], [1.0, 1.0, 0.0], Name='/Note'), True),
     (obj(Type='/Annot', Subtype='/Square', Rect=[0.0, 0.0, 595.0, 842.0], C=[1.0, 0.0, 0.0], F=4), False))      # round the whole page


def annots(path=DOC):
    """the highlights first, then drawings, then notes (one put back by Ctrl+Z goes to the end of the file's list)"""
    return sorted((a.get_object() for a in PdfReader(str(path)).pages[0].get('/Annots') or []),
                  key=lambda a: ['/Highlight', '/Ink', '/FreeText', '/Text', '/Square'].index(a['/Subtype']))


def nums(a):
    return [round(float(v), 1) for v in a]


r = Report()
check = r.check

with display(), sync_playwright() as pw:
    app = App('annotate-move')
    app.start(DOC)
    try:
        b, pg = app.page(pw)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        ev = pg.evaluate
        pg.wait_for_function('state.pdfDoc && settingsSeen', timeout=30000)
        ev('() => { localStorage.setItem("ocrOffered", "1"); ocrCard({ title: "" }); closeOcrCard(); }')
        layer = 'document.querySelectorAll("#textLayer span").length > 10 && !!document.querySelector("#annLayer")'
        pg.wait_for_function(layer, timeout=30000)
        at = lambda: ev('(() => { const r = $("#pageCanvas").getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()')
        cx, cy, cw, ch = at()
        X, Y = (lambda f: cx + cw * f), (lambda f: cy + ch * f)
        pt = ev('annView.vp.scale')                             # CSS pixels a point
        kinds = lambda: ev('(activeDoc().annOps || []).map(o => o.kind)')
        tool = lambda name: pg.click(f'#annBar .ann-btn[data-tool="{name}"]') if ev('annTool') != name else None

        def frame():
            return ev('(() => { const f = document.querySelector(".ann-sel"); if (!f) return null; const r = f.getBoundingClientRect(); return [r.left + 5, r.top + 5, r.width - 10, r.height - 10]; })()')

        def drag(a, z, hold=False):
            pg.mouse.move(*a); pg.mouse.down()
            pg.mouse.move(*z, steps=6)
            if not hold: pg.mouse.up(); pg.wait_for_timeout(120)

        def near(a, z, by=1.5):
            return a is not None and z is not None and all(abs(p - q) <= by for p, q in zip(a, z))

        def save():
            pg.keyboard.press('Control+s')
            pg.wait_for_function('!(activeDoc().annOps || []).length && !activeDoc().savingRot', timeout=30000)
            pg.wait_for_function(layer + ' && annList.length', timeout=30000)
            pg.wait_for_timeout(300)

        def seen(fx, fy):
            """the page's own picture there (not what is drawn over it)"""
            return ev('([x, y]) => { const c = $("#pageCanvas"); return [...c.getContext("2d").getImageData(Math.round(x * c.width), Math.round(y * c.height), 1, 1).data].slice(0, 3); }', [fx, fy])

        # ---- made: an area, a drawing (a ring), a note
        pg.click('#annBtn')
        tool('area'); drag((X(.1), Y(.60)), (X(.4), Y(.66)))
        tool('ink')
        pg.mouse.move(X(.6), Y(.60)); pg.mouse.down()
        for p in ((.8, .60), (.8, .75), (.6, .75), (.6, .61)): pg.mouse.move(X(p[0]), Y(p[1]), steps=4)
        pg.mouse.up()
        tool('note'); pg.mouse.click(X(.15), Y(.8)); pg.wait_for_selector('#annBoxEdit')
        pg.keyboard.type('核对 ตรวจ')
        small = ev('$("#annBoxEdit").offsetWidth')
        pg.keyboard.type(' 一二三四五六七八九十')
        check('grows_with_the_words', ev('$("#annBoxEdit").offsetWidth') > small + 20)
        typed = ev('(() => { const r = $("#annBoxEdit").getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()')
        pg.keyboard.press('Control+Enter'); pg.wait_for_timeout(100)
        words = lambda: ev('document.querySelector("#annLayer .ann-pend").textContent')
        check('words_stay_on_the_page', words() == '核对 ตรวจ 一二三四五六七八九十', words())
        check('three_made_none_framed', [kinds(), frame()] == [['add'] * 3, None])

        # ---- a click picks one, whatever the tool, and draws nothing
        pg.mouse.click(X(.17), Y(.805))
        check('note_framed_where_it_was_typed', near(frame(), typed, 2.5), [frame(), typed])
        for t in ('area', 'ink', 'box', 'note'):
            tool(t)
            pg.mouse.click(X(.25), Y(.63)); on = frame()
            pg.mouse.click(X(.5), Y(.9))
            check('click_with_' + t, near(on, [X(.1), Y(.60), cw * .3, ch * .06], 2) and frame() is None and kinds() == ['add'] * 3 and not ev('!!$("#annBoxEdit")'), [on, frame(), kinds()])
        pg.keyboard.press('Escape')                             # the tool down
        pg.mouse.click(X(.7), Y(.68))
        check('inside_a_ring_is_not_on_it', frame() is None)
        pg.mouse.click(X(.7), Y(.60))
        check('on_its_line_is', frame() is not None)
        style = ev('(() => { const s = getComputedStyle(document.querySelector(".ann-sel")); return [s.borderTopStyle, s.cursor]; })()')
        check('dashed_and_movable', style == ['dashed', 'move'], style)

        # ---- moved, before it is saved; Ctrl+Z; not off the page
        pg.mouse.click(X(.25), Y(.63)); f0 = frame()
        drag((X(.25), Y(.63)), (X(.35), Y(.53)))
        check('moved', near(frame(), [f0[0] + cw * .1, f0[1] - ch * .1, f0[2], f0[3]]) and kinds() == ['add'] * 3, [f0, frame()])
        check('moved_mark_is_drawn_there', ev('([x, y]) => { const r = document.querySelector("#annMul polygon").getBoundingClientRect(); return Math.abs(r.left - x) < 2 && Math.abs(r.top - y) < 2; }', [f0[0] + cw * .1, f0[1] - ch * .1]))
        pg.keyboard.press('Control+z')
        check('undone', near(ev('(() => { const r = document.querySelector("#annMul polygon").getBoundingClientRect(); return [r.left, r.top]; })()'), f0[:2]) and kinds() == ['add'] * 3)
        pg.keyboard.press('Escape'); pg.mouse.click(X(.25), Y(.63))
        drag((X(.25), Y(.63)), (X(-.5), Y(.63)))
        check('stays_on_the_page', near(frame(), [cx, f0[1], f0[2], f0[3]]), frame())
        pg.keyboard.press('Control+z'); pg.keyboard.press('Escape'); pg.mouse.click(X(.25), Y(.63))
        drag((X(.25), Y(.63)), (X(.3), Y(.7)), hold=True); pg.keyboard.press('Escape'); pg.mouse.up(); pg.wait_for_timeout(100)
        check('esc_while_dragging', near(frame(), f0), [f0, frame()])

        # ---- deleted with the Delete key and with 删除; Ctrl+Z brings it back
        pg.keyboard.press('Delete')
        check('delete_key', [kinds(), frame()] == [['add'] * 2, None])
        pg.keyboard.press('Control+z')
        pg.mouse.click(X(.17), Y(.805))
        pg.click('.ann-sel button.danger')
        check('delete_button', [kinds(), frame(), words()] == [['add'] * 2, None, ''], [kinds(), frame(), words()])
        pg.keyboard.press('Control+z')
        check('both_back', kinds() == ['add'] * 3)
        # a note written again before it is saved
        pg.mouse.click(X(.17), Y(.805)); pg.click('.ann-sel button >> nth=0'); pg.wait_for_selector('#annBoxEdit')
        pg.fill('#annBoxEdit', '改过'); pg.keyboard.press('Control+Enter'); pg.wait_for_timeout(100)
        check('written_again', [words(), kinds()] == ['改过', ['add'] * 3], words())
        save()
        file0 = annots()
        check('saved', [a['/Subtype'] for a in file0] == ['/Highlight', '/Ink', '/FreeText'] and file0[2]['/Contents'] == '改过', [a['/Subtype'] for a in file0])
        check('saved_note_still_sharp', words() == '改过', words())

        # ---- in the file now: framed, moved, gone from its old place on the page at once
        pg.wait_for_timeout(200)
        check('area_in_the_picture', seen(.25, .63)[2] < 200, seen(.25, .63))
        pg.mouse.click(X(.25), Y(.63)); pg.wait_for_function('!!annLifted', timeout=10000)
        check('saved_one_framed', near(frame(), [X(.1), Y(.60), cw * .3, ch * .06], 2), frame())
        drag((X(.25), Y(.63)), (X(.35), Y(.53)), hold=True)
        colour = ev('document.querySelector("#annMul polygon").getAttribute("fill")')
        check('left_its_old_place', seen(.15, .65) == [255, 255, 255], seen(.15, .65))
        check('in_its_own_colour', colour == 'rgb(254,236,154)' or near([int(v) for v in colour[4:-1].split(',')], [254, 236, 154], 4), colour)
        pg.mouse.up(); pg.wait_for_timeout(600)
        check('waits_for_save', [kinds(), nums(annots()[0]['/Rect'])] == [['move'], nums(file0[0]['/Rect'])], kinds())
        check('stays_away_when_drawn_again', seen(.15, .65) == [255, 255, 255], seen(.15, .65))
        pg.mouse.click(X(.5), Y(.9))
        pg.mouse.click(X(.7), Y(.60))                            # the ring: let go before it is ready
        drag((X(.7), Y(.60)), (X(.65), Y(.65))); pg.wait_for_timeout(600)
        pg.mouse.click(X(.5), Y(.9)); pg.mouse.click(X(.16), Y(.805)); pg.wait_for_function('!!annLifted', timeout=10000)
        drag((X(.16), Y(.805)), (X(.26), Y(.855))); pg.wait_for_timeout(600)
        check('three_moves', [kinds(), words()] == [['move'] * 3, '改过'], [kinds(), words()])
        save()
        file1 = annots()
        dx, dy = [cw * .1 / pt, -cw * .05 / pt, cw * .1 / pt], [ch * .1 / pt, -ch * .05 / pt, -ch * .05 / pt]
        want = [[x0 + dx[i], y0 + dy[i], x1 + dx[i], y1 + dy[i]] for i, (x0, y0, x1, y1) in enumerate(nums(a['/Rect']) for a in file0)]
        check('new_places_in_the_file', all(near(nums(a['/Rect']), w, 1.5) for a, w in zip(file1, want)), [[nums(a['/Rect']) for a in file1], want])
        by = [nums(b['/Rect'])[i] - nums(a['/Rect'])[i] for a, b in zip(file0, file1) for i in (0, 1)]
        check('their_lines_too', near(nums(file1[0]['/QuadPoints']), [v + by[i % 2] for i, v in enumerate(nums(file0[0]['/QuadPoints']))], .3) and
              near(nums(file1[1]['/InkList'][0]), [v + by[2 + i % 2] for i, v in enumerate(nums(file0[1]['/InkList'][0]))], .3))
        check('looks_untouched', all(a['/AP']['/N'].get_object().get_data() == b['/AP']['/N'].get_object().get_data() for a, b in zip(file0, file1)))
        check('drawn_at_the_new_place', [seen(.15, .65), seen(.35, .53)[2] < 200] == [[255, 255, 255], True], [seen(.15, .65), seen(.35, .53)])

        # ---- a saved note written again; deleted; then everything back with Ctrl+Z
        pg.mouse.dblclick(X(.26), Y(.855)); pg.wait_for_selector('#annBoxEdit')
        pg.fill('#annBoxEdit', '再改 แก้อีก'); pg.keyboard.press('Control+Enter'); pg.wait_for_timeout(500)
        check('saved_note_written_again', [kinds(), words()] == [['edit'], '再改 แก้อีก'], [kinds(), words()])
        pg.mouse.click(X(.35), Y(.53)); pg.wait_for_timeout(300); pg.keyboard.press('Delete'); pg.wait_for_timeout(500)
        check('saved_one_deleted', [kinds(), seen(.35, .53)] == [['edit', 'del'], [255, 255, 255]], [kinds(), seen(.35, .53)])
        save()
        check('in_the_file', [[a['/Subtype'], str(a.get('/Contents', ''))] for a in annots()] == [['/Ink', ''], ['/FreeText', '再改 แก้อีก']])
        for _ in range(6): pg.keyboard.press('Control+z'); pg.wait_for_timeout(250)     # delete, edit, three moves, the first writing again
        save()
        back = annots()
        check('back_where_they_were', len(back) == 3 and all(near(nums(a['/Rect']), nums(z['/Rect']), 0.2) for a, z in zip(back[:2], file0)) and
              back[2]['/Contents'] == '核对 ตรวจ 一二三四五六七八九十', [[nums(a['/Rect']) for a in back], str(back[-1].get('/Contents'))])
        for _ in range(12): pg.keyboard.press('Control+z'); pg.wait_for_timeout(120)
        check('nothing_left', ev('annUndo()') is False)
        pg.keyboard.press('Control+s'); pg.wait_for_function('!(activeDoc().annOps || []).length && !activeDoc().savingRot', timeout=30000)
        check('back_to_the_original', annots() == [], [a['/Subtype'] for a in annots()])

        # ---- the notes of earlier versions: the words on the page; other programs': when clicked
        app.start(NOTES); pg.wait_for_function('state.fileName === "notes.pdf" && annList.length === 4', timeout=30000); pg.wait_for_timeout(300)
        shown = lambda: ev('[...document.querySelectorAll(".ann-words")].map(e => e.textContent)')
        check('old_note_shows_its_words', shown() == ['旧的批注 โน้ตเก่า'], shown())
        spot = lambda x, y: ev('([x, y]) => { const r = $("#pageCanvas").getBoundingClientRect(), p = annView.vp.convertToViewportPoint(x, y); return [r.left + p[0], r.top + p[1]]; }', [x, y])
        pg.mouse.click(*spot(309, 209)); pg.wait_for_timeout(200)
        check('other_note_shows_them_when_clicked', sorted(shown()) == ['Foreign note', '旧的批注 โน้ตเก่า'] and frame() is not None, shown())
        pg.mouse.click(*spot(309, 129)); pg.wait_for_timeout(200)
        check('one_that_cannot_change', 'No number of its own' in shown() and ev('document.querySelectorAll(".ann-sel button").length') == 0, shown())
        pg.mouse.click(*spot(100, 60)); pg.wait_for_timeout(200)
        check('a_frame_round_the_page_is_not_picked', frame() is None and shown() == ['旧的批注 โน้ตเก่า'], [frame(), shown()])
        pg.click('.ann-words'); pg.wait_for_timeout(500)
        a, z = spot(310, 310), spot(350, 340)
        drag(a, z); pg.wait_for_timeout(400)
        pg.click('.ann-sel button >> nth=0'); pg.wait_for_selector('#annBoxEdit')
        check('old_note_opens', pg.input_value('#annBoxEdit') == '旧的批注 โน้ตเก่า')
        pg.fill('#annBoxEdit', '新的字'); pg.keyboard.press('Control+Enter'); pg.wait_for_timeout(300)
        check('old_note_changed', shown() == ['新的字'], shown())
        save()
        old = annots(NOTES)[0]
        check('old_note_saved', [old['/Contents'], old['/Subtype']] == ['新的字', '/Text'] and near(nums(old['/Rect']), [340, 330, 360, 350], 1.5), [str(old['/Contents']), nums(old['/Rect'])])

        # ---- a page that is turned: a note stands upright, moves the way the mouse goes
        app.start(TURNED); pg.wait_for_function('state.fileName === "turned.pdf" && ' + layer, timeout=30000); pg.wait_for_timeout(300)
        cx, cy, cw, ch = at()
        pg.click('#annBtn') if ev('$("#annBar").hidden') else None
        tool('note'); pg.mouse.click(X(.5), Y(.5)); pg.wait_for_selector('#annBoxEdit'); pg.keyboard.type('横着的页面'); pg.keyboard.press('Control+Enter'); pg.wait_for_timeout(100)
        pg.keyboard.press('Escape')
        pg.keyboard.press('Control+s'); pg.wait_for_function('!(activeDoc().annOps || []).length && !activeDoc().savingRot && annList.length === 1', timeout=30000); pg.wait_for_timeout(300)
        pg.mouse.click(X(.5) + 10, Y(.5) + 6); pg.wait_for_timeout(500); f0 = frame()
        check('upright_on_a_turned_page', f0 is not None and f0[2] > f0[3] * 2, f0)
        drag((X(.5) + 10, Y(.5) + 6), (X(.5) + 90, Y(.5) + 56)); pg.wait_for_timeout(500)
        check('moves_with_the_mouse', near(frame(), [f0[0] + 80, f0[1] + 50, f0[2], f0[3]]), [f0, frame()])
        before = nums(annots(TURNED)[0]['/Rect'])
        pg.keyboard.press('Control+s'); pg.wait_for_function('!(activeDoc().annOps || []).length && !activeDoc().savingRot && annList.length === 1', timeout=30000); pg.wait_for_timeout(400)
        pg.mouse.click(X(.5) + 90, Y(.5) + 56); pg.wait_for_timeout(300)
        check('saved_there', near(frame(), [f0[0] + 80, f0[1] + 50, f0[2], f0[3]], 2) and nums(annots(TURNED)[0]['/Rect']) != before, [f0, frame()])

        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
r.finish()
