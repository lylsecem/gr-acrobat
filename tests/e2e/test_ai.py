# AI 识别 in the real program, against a stand-in AI service (tools/ai_stand_in.py), so no key or money is needed:
# the settings window (Claude or another service, the key kept encrypted and never shown again, 测试), the box window's
# choice between this computer and an AI model (remembered; the same box read again when it changes), what is sent
# (only the picture of the box, the model picked, low effort, server-side fallback for Opus / Sonnet 5.5), a wrong key,
# and AI without the text recognition add-on.
import base64, io, json, os, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image
from playwright.sync_api import sync_playwright
from helpers import App, FIX, Report, display, out_dir
from tools.ai_stand_in import ANSWER, serve

D = out_dir('ai-files')
shutil.copy(FIX / 'scan_th.pdf', D / 'scan_th.pdf')
r = Report()
check = r.check
base, server, got = serve()

with display(), sync_playwright() as pw:
    app = App('ai', env={'GR_AI_ANTHROPIC_URL': base})
    app.start(D / 'scan_th.pdf')
    try:
        b, pg = app.page(pw)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        ev = pg.evaluate
        pg.wait_for_function('state.pdfDoc && settingsSeen', timeout=30000)
        ev('() => { localStorage.setItem("ocrOffered", "1"); ocrCard({ title: "" }); closeOcrCard(); }')
        pg.wait_for_function('!$("#aiRow").hidden && $("#aiState").textContent', timeout=10000)
        check('side_bar_row', [pg.text_content('#aiRow span').strip(), pg.text_content('#aiSetBtn')] == ['AI 识别未设置', '设置'], [pg.text_content('#aiRow span'), pg.text_content('#aiSetBtn')])

        # ---- the settings window: Claude, a key, the default model
        pg.click('#aiSetBtn'); pg.wait_for_selector('#aiDlg:not([hidden])')
        check('settings_start_with_claude', [ev('$("#aiProvider").value'), ev('$("#aiModel").value'), ev('$("#aiUrlGroup").hidden'), ev('[...$("#aiModels").options].map(o => o.value)')]
              == ['anthropic', 'claude-opus-5-5', True, ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5']],
              [ev('$("#aiProvider").value'), ev('$("#aiModel").value'), ev('$("#aiUrlGroup").hidden')])
        pg.fill('#aiKey', 'sk-test-key')
        pg.click('#aiTest'); pg.wait_for_function('/连接正常|AI/.test($("#aiMsg").textContent) && !$("#aiMsg").textContent.includes("正在")', timeout=30000)
        check('test_button', pg.text_content('#aiMsg') == f'连接正常：claude-opus-5-5 回答了“{ANSWER}”', pg.text_content('#aiMsg'))
        check('test_sent_text_only', got[-1]['key'] == 'sk-test-key' and got[-1]['body']['model'] == 'claude-opus-5-5' and isinstance(got[-1]['body']['messages'][0]['content'], str), got[-1])
        saved = json.loads((app.profile / 'settings.json').read_text())
        # Windows encrypts the key; a Linux test machine may have no key store (then it is kept as typed, and says so)
        check('key_not_kept_as_typed', ('sk-test-key' not in json.dumps(saved) and not saved['ai']['plainKey']) if os.name == 'nt' else bool(saved['ai']['key']), saved.get('ai'))
        check('key_never_shown_again', [ev('$("#aiKey").value'), ev('$("#aiKey").placeholder')] == ['', '已保存（不显示）；要换就填新的'], [ev('$("#aiKey").value'), ev('$("#aiKey").placeholder')])
        pg.click('#aiForm button[type=submit]'); pg.wait_for_function('$("#aiDlg").hidden')
        check('side_bar_says_set_up', pg.text_content('#aiState') == '已设置')

        # ---- a box read by Claude, without the text recognition add-on installed
        pg.wait_for_function('!$("#boxOcrBtn").hidden', timeout=30000)
        pg.click('#boxOcrBtn')
        check('no_add_on_needed_with_ai', ev('!!$("#boxLayer") && $("#askDlg").hidden'))
        x, y, w, h = ev('(() => { const r = $("#pageWrap").getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()')
        n = len(got)
        pg.mouse.move(x + 0.06 * w, y + 0.10 * h); pg.mouse.down(); pg.mouse.move(x + 0.9 * w, y + 0.17 * h, steps=8); pg.mouse.up()
        pg.wait_for_function('!$("#boxDlg").hidden && !$("#boxText").readOnly', timeout=60000)
        check('read_by_ai', [ev('$("#boxText").value'), ev('$("#boxEngine").value')] == [ANSWER, 'ai:claude-opus-5-5'], [ev('$("#boxText").value'), ev('$("#boxEngine").value')])
        req = got[n]
        content = req['body']['messages'][0]['content']
        image = next(c for c in content if c['type'] == 'image')
        pic = Image.open(io.BytesIO(base64.b64decode(image['source']['data'])))
        check('sends_only_the_box', pic.width > pic.height * 4 and max(pic.size) <= 2000, pic.size)   # one line, not the page
        check('request_as_meant', [req['body']['model'], req['body']['output_config'], req['body'].get('fallbacks'), 'server-side-fallback-2026-07-01' in (req['beta'] or '')]
              == ['claude-opus-5-5', {'effort': 'low'}, 'default', True], [req['body'].get('model'), req['body'].get('output_config'), req['body'].get('fallbacks'), req['beta']])
        options = ev('[...$("#boxEngine").options].map(o => o.textContent)')
        check('choice_of_models', options == ['本机识别（离线）', 'AI：Claude Opus 5.5（最准）', 'AI：Claude Sonnet 5.5', 'AI：Claude Haiku 5.5（最便宜）'], options)
        # another model: the same box is read again by it (Haiku: no fallback), and the choice is kept
        n = len(got)
        pg.select_option('#boxEngine', 'ai:claude-haiku-5-5')
        pg.wait_for_function(f'!$("#boxText").readOnly && {n} >= 0', timeout=60000); pg.wait_for_timeout(500)
        check('model_switch_reads_again', [got[-1]['body']['model'], 'fallbacks' in got[-1]['body'], ev('localStorage.getItem("boxEngine")')] == ['claude-haiku-5-5', False, 'ai:claude-haiku-5-5'],
              [got[-1]['body'].get('model'), list(got[-1]['body']), ev('localStorage.getItem("boxEngine")')])
        pg.click('#boxClose')

        # ---- another service (OpenAI-style), and a wrong key
        pg.click('#aiSetBtn'); pg.wait_for_selector('#aiDlg:not([hidden])')
        pg.select_option('#aiProvider', 'openai')
        check('other_service_asks_address', [ev('$("#aiUrlGroup").hidden'), ev('$("#aiModel").value')] == [False, ''])
        pg.click('#aiForm button[type=submit]')
        check('address_required', pg.text_content('#aiMsg') == '请填写接口地址，例如 https://api.example.com/v1', pg.text_content('#aiMsg'))
        pg.fill('#aiUrl', base + '/v1'); pg.fill('#aiModel', 'my-vision-model'); pg.fill('#aiKey', 'sk-other')
        pg.click('#aiTest'); pg.wait_for_function('!$("#aiMsg").textContent.includes("正在")', timeout=30000)
        check('other_service_test', [pg.text_content('#aiMsg'), got[-1]['path'], got[-1]['key']] == [f'连接正常：my-vision-model 回答了“{ANSWER}”', '/v1/chat/completions', 'sk-other'],
              [pg.text_content('#aiMsg'), got[-1]['path'], got[-1]['key']])
        pg.fill('#aiKey', 'bad'); pg.click('#aiTest'); pg.wait_for_function('!$("#aiMsg").textContent.includes("正在")', timeout=30000)
        check('wrong_key_said_plainly', pg.text_content('#aiMsg') == 'AI 密钥不对，或者没有使用这个模型的权限。', pg.text_content('#aiMsg'))
        pg.fill('#aiKey', 'sk-other'); pg.click('#aiForm button[type=submit]'); pg.wait_for_function('$("#aiDlg").hidden')
        pg.click('#boxOcrBtn')
        pg.mouse.move(x + 0.06 * w, y + 0.10 * h); pg.mouse.down(); pg.mouse.move(x + 0.9 * w, y + 0.17 * h, steps=8); pg.mouse.up()
        pg.wait_for_function('!$("#boxDlg").hidden && !$("#boxText").readOnly', timeout=60000)
        image_part = next(c for c in got[-1]['body']['messages'][0]['content'] if c['type'] == 'image_url')
        check('other_service_reads_the_box', [ev('$("#boxText").value'), ev('$("#boxEngine").value'), image_part['image_url']['url'][:22]] == [ANSWER, 'ai:my-vision-model', 'data:image/png;base64,'],
              [ev('$("#boxText").value'), ev('$("#boxEngine").value')])
        # back to this computer: without the add-on it offers to install it
        pg.select_option('#boxEngine', 'local'); pg.wait_for_timeout(800)
        check('local_without_add_on_says_so', ev('$("#boxNote").textContent') == '识别没有完成：本机识别要先安装「文字识别」（左下角的「安装」），或者在上面选 AI 识别。', ev('$("#boxNote").textContent'))
        pg.click('#boxClose')

        # ---- the key removed: AI no longer offered as ready
        pg.click('#aiSetBtn'); pg.click('#aiClearKey'); pg.wait_for_function('$("#aiMsg").textContent === "密钥已清除"')
        pg.click('#aiCancel')
        check('key_removed', [pg.text_content('#aiState'), json.loads((app.profile / 'settings.json').read_text())['ai']['key']] == ['未设置', ''])
        check('no_page_errors', not errs, errs)
        b.close()
    finally:
        app.stop()
        server.shutdown()
r.finish()
