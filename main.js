// GR Acrobat — main process. 龙禹良制作
const { app, BrowserWindow, ipcMain, nativeTheme, Tray, Menu, protocol, net, shell, dialog, safeStorage } = require('electron');
const { pathToFileURL } = require('url');
const path = require('path');
const fs = require('fs');

const APP_NAME = 'GR Acrobat';
const APP_ID = 'com.lylsecem.gracrobat';
const PERF = !!process.env.GR_PERF;                 // GR_PERF=1 prints startup timings
const T0 = Date.now();
let bytesRead = 0;                                  // counted for the GR_PERF log only
const perf = (label) => { if (PERF) console.log(`[perf] ${label} +${Date.now() - T0}ms, read ${(bytesRead / 1048576).toFixed(1)} MB`); };

// The page is served from app://gr/ rather than file://, so pdf.js can run its parser in a real
// background thread (Chromium refuses workers on file:// pages, which pushes parsing onto the UI thread).
protocol.registerSchemesAsPrivileged([
  { scheme: 'app', privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true } },
]);
function serveApp() {
  protocol.handle('app', (request) => {
    let rel = decodeURIComponent(new URL(request.url).pathname).replace(/^\/+/, '');
    // app://gr/ocr/… is the text recognition add-on, kept in the user's data folder.
    const root = rel.startsWith('ocr/') ? ocrDir() : path.resolve(__dirname);
    if (rel.startsWith('ocr/')) rel = rel.slice(4);
    const file = path.resolve(root, rel || 'index.html');
    if (!file.startsWith(root + path.sep)) return new Response('not found', { status: 404 });
    return net.fetch(pathToFileURL(file).toString());
  });
}

// Each window shows the whole program. A document tab dragged out of a window (查看, as in WPS) opens in a window of
// its own; mainWindow gets the files opened from Explorer and, in resident mode, hides instead of closing.
let mainWindow = null;
let tray = null;
let quitting = false;
// Every window, the most recently used last: { ready (its page asked for its launches), pending (launches that
// arrived before), unsaved (批注 not saved yet in it), quitAfterAsk, timer (watchPending) }
const wins = new Map();
const recOf = (wc) => wins.get(BrowserWindow.fromWebContents(wc));
let spare = null, spareTimer = null;                // a window made ahead, hidden, for a tab being dragged (win:prepare)

/* ---------- Settings (userData/settings.json) ---------- */
const settingsPath = () => path.join(app.getPath('userData'), 'settings.json');
function readSettings() {
  try { return JSON.parse(fs.readFileSync(settingsPath(), 'utf8')); } catch { return {}; }
}
function writeSettings(change) {
  fs.mkdirSync(path.dirname(settingsPath()), { recursive: true });
  fs.writeFileSync(settingsPath(), JSON.stringify({ ...readSettings(), ...change }));
}

/* ---------- Language: 中文, English, ไทย ---------- */
// Chosen in the window's bottom-left corner and kept in settings.json; until then Windows' display language
// (Chinese or Thai, anything else English). The window gets it in its address (index.html?lang=…).
const LANGS = ['zh', 'en', 'th'];
let lang = 'zh';
function systemLang() {
  const l = String((app.getPreferredSystemLanguages && app.getPreferredSystemLanguages()[0]) || app.getLocale() || '').toLowerCase();
  return l.startsWith('zh') ? 'zh' : l.startsWith('th') ? 'th' : 'en';
}
// Messages the main process shows are written in Chinese; mt() gives the chosen language ({name} marks a value).
const MESSAGES = {
  '密码不对。': ['Wrong password.', 'รหัสผ่านไม่ถูกต้อง'],
  '缺少解除密码保护的组件，请重新安装 GR Acrobat。': ['A component for unlocking PDFs is missing. Please reinstall GR Acrobat.', 'ไม่พบส่วนประกอบสำหรับปลดรหัสผ่าน PDF โปรดติดตั้ง GR Acrobat ใหม่'],
  '无法解除这个 PDF 的密码保护。': ["Couldn't remove this PDF's password protection.", 'ปลดรหัสผ่านของ PDF นี้ไม่ได้'],
  '不知道原文档在哪个文件夹。': ["The original document's folder isn't known.", 'ไม่ทราบว่าเอกสารต้นฉบับอยู่ในโฟลเดอร์ใด'],
  '没能保存到原文档所在的文件夹，这个文件夹可能不允许写入（{code}）。': ["Couldn't save in the original document's folder. The folder may not allow writing ({code}).", 'บันทึกในโฟลเดอร์ของเอกสารต้นฉบับไม่ได้ โฟลเดอร์อาจไม่อนุญาตให้เขียนไฟล์ ({code})'],
  '原文档的文件夹里同名的拆分文件太多了。': ['There are too many split files with this name in the folder.', 'ในโฟลเดอร์มีไฟล์ที่แยกออกมาชื่อเดียวกันมากเกินไป'],
  '找不到原文档。': ["The original document can't be found.", 'ไม่พบเอกสารต้นฉบับ'],
  '原文档可能正被别的程序打开，或者它所在的文件夹不允许写入。关掉别的程序后再试。': ["The original may be open in another program, or its folder doesn't allow writing. Close the other program and try again.", 'เอกสารต้นฉบับอาจเปิดอยู่ในโปรแกรมอื่น หรือโฟลเดอร์ไม่อนุญาตให้เขียนไฟล์ ปิดโปรแกรมอื่นแล้วลองอีกครั้ง'],
  '没能改写原文档（{code}）。': ["Couldn't rewrite the original document ({code}).", 'เขียนทับเอกสารต้นฉบับไม่ได้ ({code})'],
  '文件夹里同名的文件太多了。': ['There are too many files with this name in the folder.', 'ในโฟลเดอร์มีไฟล์ชื่อเดียวกันมากเกินไป'],
  '没能保存，这个文件夹可能不允许写入（{code}）。': ["Couldn't save. The folder may not allow writing ({code}).", 'บันทึกไม่ได้ โฟลเดอร์อาจไม่อนุญาตให้เขียนไฟล์ ({code})'],
  '不知道要保存到哪里。': ["Where to save it isn't known.", 'ไม่ทราบว่าจะบันทึกไว้ที่ใด'],
  '保存 PDF': ['Save PDF', 'บันทึก PDF'],
  '选择保存图片的文件夹': ['Choose a folder for the images', 'เลือกโฟลเดอร์สำหรับเก็บรูปภาพ'],
  '下载失败（{status}），请检查网络后重试': ['Download failed ({status}). Check the network and try again.', 'ดาวน์โหลดไม่สำเร็จ ({status}) โปรดตรวจสอบเครือข่ายแล้วลองอีกครั้ง'],
  '下载的文件不完整，请重试': ['The download was incomplete. Please try again.', 'ไฟล์ที่ดาวน์โหลดไม่สมบูรณ์ โปรดลองอีกครั้ง'],
  '下载中断，请检查网络后重试': ['The download was interrupted. Check the network and try again.', 'การดาวน์โหลดหยุดกลางคัน โปรดตรวจสอบเครือข่ายแล้วลองอีกครั้ง'],
  '只能在 Windows 上安装': ['Can only be installed on Windows.', 'ติดตั้งได้บน Windows เท่านั้น'],
  '没有开始安装：Windows 询问时选了「否」': ['Not installed: "No" was chosen when Windows asked.', 'ไม่ได้ติดตั้ง: เลือก “ไม่” เมื่อ Windows ถาม'],
  '打开 {app}': ['Open {app}', 'เปิด {app}'],
  '退出': ['Quit', 'ออก'],
  '还没有填 AI 的密钥。': ["The AI key hasn't been filled in yet.", 'ยังไม่ได้ใส่คีย์ AI'],
  'AI 接口地址不对。': ['The AI address is not right.', 'ที่อยู่ AI ไม่ถูกต้อง'],
  '连不上 AI 服务，请检查网络和接口地址。': ["Couldn't reach the AI service. Check the internet connection and the address.", 'เชื่อมต่อบริการ AI ไม่ได้ ตรวจสอบอินเทอร์เน็ตและที่อยู่'],
  'AI 密钥不对，或者没有使用这个模型的权限。': ["The AI key is wrong, or it may not use this model.", 'คีย์ AI ไม่ถูกต้อง หรือไม่มีสิทธิ์ใช้โมเดลนี้'],
  '没有这个模型：{model}': ['There is no such model: {model}', 'ไม่มีโมเดลนี้: {model}'],
  'AI 服务太忙，或者账户额度用完了，请稍后再试。': ['The AI service is busy, or the account has run out of credit. Try again later.', 'บริการ AI ไม่ว่าง หรือเครดิตในบัญชีหมด ลองใหม่ภายหลัง'],
  'AI 服务返回错误（{code}）：{msg}': ['The AI service returned an error ({code}): {msg}', 'บริการ AI แจ้งข้อผิดพลาด ({code}): {msg}'],
  'AI 不肯识别这张图片。': ['The AI declined to read this picture.', 'AI ปฏิเสธที่จะอ่านรูปนี้'],
  'AI 识别没有完成：{msg}': ["AI recognition didn't finish: {msg}", 'การอ่านด้วย AI ไม่สำเร็จ: {msg}'],
};
function mt(zh, vars) {
  const tr = MESSAGES[zh];
  const text = (lang !== 'zh' && tr && tr[lang === 'en' ? 0 : 1]) || zh;
  return vars ? text.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m)) : text;
}
// An error whose message is meant for the person (the others are replaced by a general one).
const shownError = (message) => Object.assign(new Error(message), { shown: true });
// Resident mode: start hidden at login and stay in the tray, so opening a PDF never pays the cold start.
// Windows keeps it as a login item; elsewhere (development only) the settings file stands in.
// GR_TEST_RESIDENT (the tests) acts as if it were on, without adding the program to Windows' startup list.
function residentEnabled() {
  if (process.env.GR_TEST_RESIDENT) return true;
  if (process.platform !== 'win32') return !!readSettings().resident;
  // executableWillLaunchAtLogin: the entry the installer writes (Electron's own openAtLogin and launchItems see only
  // entries also listed under StartupApproved, which only Electron's setLoginItemSettings adds). It is false when the
  // entry is switched off in Task Manager.
  const items = app.getLoginItemSettings({ path: process.execPath, args: ['--background'] });
  return items.openAtLogin || items.executableWillLaunchAtLogin || items.launchItems.some((i) => i.name === APP_NAME && i.enabled);
}
function setResident(on) {
  if (process.platform === 'win32') {
    app.setLoginItemSettings({ openAtLogin: on, path: process.execPath, args: ['--background'], name: APP_NAME });
  } else {
    writeSettings({ resident: on });
  }
  updateTray(on);
}

/* ---------- Launch arguments ---------- */
// Actions come from double-click / 打开方式 (open) and from the Explorer right-click menu. Open takes PDFs and
// pictures (the window shows both); 转为 PDF takes pictures and 转为图片 PDFs (both in 转换); the others take PDFs.
const ACTIONS = { '--merge': 'merge', '--split': 'split', '--pdf2img': 'pdf2img', '--print': 'print', '--printall': 'printall', '--img2pdf': 'img2pdf' };
const IMG_EXT = /\.(jpe?g|png|gif|bmp|webp|tiff?)$/i;
function parseArgs(argv) {
  let action = 'open';
  let background = false;
  const files = [];
  for (const a of argv.slice(1)) {
    if (ACTIONS[a]) action = ACTIONS[a];
    else if (a === '--background') background = true;
    else if (!a.startsWith('-') && (/\.pdf$/i.test(a) || IMG_EXT.test(a))) {
      try { if (fs.statSync(a).isFile()) files.push(path.resolve(a)); } catch {}
    }
  }
  if (action === 'img2pdf') return { action, background, files: files.filter((f) => IMG_EXT.test(f)) };
  if (action === 'open') return { action, background, files };
  return { action, background, files: files.filter((f) => /\.pdf$/i.test(f)) };
}

/* ---------- File access for the page ---------- */
// The page may only read files that were handed to it through a launch.
const allowed = new Set();
const prefetched = new Map();                       // path -> Promise<Buffer>, started at launch
const SMALL = 8 * 1024 * 1024;                      // files up to 8 MB are read whole; bigger ones on demand
const PREFETCH = 512 * 1024;

const handles = new Map();                          // path -> Promise<FileHandle>, a few kept open
function handleFor(p) {
  if (!handles.has(p)) {
    if (handles.size >= 8) { const [k, h] = handles.entries().next().value; handles.delete(k); h.then((x) => x.close()).catch(() => {}); }
    handles.set(p, fs.promises.open(p, 'r'));
  }
  return handles.get(p);
}
async function readRange(p, start, end) {
  const fh = await handleFor(p);
  const len = Math.max(0, end - start);
  const buf = Buffer.allocUnsafe(len);
  let off = 0;
  while (off < len) {
    const { bytesRead } = await fh.read(buf, off, len - off, start + off);
    if (!bytesRead) break;
    off += bytesRead;
  }
  bytesRead += off;
  return off === len ? buf : buf.subarray(0, off);
}
const readWhole = (p) => fs.promises.readFile(p).then((b) => { bytesRead += b.length; return b; });
const warmed = new Set();
function prefetch(p, size) {
  if (warmed.has(p)) return;
  warmed.add(p);
  if (size <= SMALL) {
    prefetched.set(p, readWhole(p));
  } else {
    // Warm the start and the end of a large file: the cross-reference table and the first page live there.
    readRange(p, 0, PREFETCH).catch(() => {});
    readRange(p, Math.max(0, size - PREFETCH), size).catch(() => {});
  }
}
function describe(files) {
  const out = [];
  for (const p of files) {
    try {
      const size = fs.statSync(p).size;
      allowed.add(p);
      prefetch(p, size);
      out.push({ path: p, name: path.basename(p), size });
    } catch {}
  }
  return out;
}

ipcMain.handle('file:read', async (_e, p) => {
  if (!allowed.has(p)) throw new Error('not allowed');
  const pending = prefetched.get(p);
  prefetched.delete(p);
  return pending || readWhole(p);
});
ipcMain.handle('file:range', (_e, p, start, end) => {
  if (!allowed.has(p)) throw new Error('not allowed');
  return readRange(p, start, end);
});

/* ---------- Delivering launches to the page ---------- */
// Explorer starts one process per selected file; their requests are gathered for a moment
// so that "合并" on five files opens one merge with five documents (合并打印 and 转为 PDF the same).
let batch = null;
const GATHERED = ['merge', 'printall', 'img2pdf'];
function queueLaunch(parsed) {
  if (!parsed.files.length) return;
  if (batch && batch.action === parsed.action && GATHERED.includes(parsed.action)) {
    batch.files.push(...parsed.files);
    clearTimeout(batch.timer);
  } else {
    if (batch) { clearTimeout(batch.timer); flush(); }
    batch = { action: parsed.action, files: [...parsed.files] };
  }
  const gather = GATHERED.includes(batch.action) ? 350 : 0;
  batch.timer = setTimeout(flush, gather);
}
function flush() {
  if (!batch) return;
  const { action, files } = batch;
  batch = null;
  const launch = { action, files: describe([...new Set(files)]) };
  if (!launch.files.length) return;
  const fresh = !mainWindow;
  if (fresh) createWindow({ show: true });
  deliver(mainWindow, launch);
  if (!fresh) showWindow();
}
// To the window's page now, or when it is ready (app:ready).
function deliver(win, launch) {
  const r = wins.get(win);
  if (r.ready) win.webContents.send('launch', launch);
  else { r.pending.push(launch); watchPending(win); }
}
// A launch must never wait for good: if the page has finished loading and still hasn't asked for its launches
// 20 s later, it is stuck, and it is loaded again.
function watchPending(win) {
  const r = wins.get(win);
  if (!r || r.timer) return;
  r.timer = setTimeout(() => {
    r.timer = null;
    if (r.ready || !r.pending.length || win.isDestroyed()) return;
    if (win.webContents.isLoading()) { watchPending(win); return; }
    perf('page never ready: loaded again');
    win.webContents.reload();
    watchPending(win);
  }, 20000);
}

ipcMain.handle('app:ready', (e) => {
  const r = recOf(e.sender);
  if (!r) return [];
  r.ready = true;
  perf('page ready');
  return r.pending.splice(0);
});
ipcMain.on('perf', (e, label) => {
  perf(label);
  if (label === 'first page shown') showWithDoc(BrowserWindow.fromWebContents(e.sender));   // a window a tab went to (win:new)
});
// 批注 not saved yet in a window's page: closing that window (or quitting) asks it first, and closes only on its answer.
ipcMain.on('app:unsaved', (e, on) => { const r = recOf(e.sender); if (r) r.unsaved = !!on; });
ipcMain.on('app:close-anyway', (e) => {
  const win = BrowserWindow.fromWebContents(e.sender), r = wins.get(win);
  if (!r) return;
  r.unsaved = false;
  if (r.quitAfterAsk) { r.quitAfterAsk = false; app.quit(); } else win.close();
});
// 查看: a document tab dragged out of a window opens in a window of its own, as in WPS, so two documents can sit side by
// side. at: the point on the screen where the tab was let go, and grab: that point in the page, so the new window's tab
// lands under the mouse; without them (the tab's right-click menu) the window opens a little below the first one. A
// file the program may read is opened there from disk (as fast as a double-click); any other is sent as its bytes, which
// the page is asked for first ({ needBytes }). page: the page it was showing; password: a protected PDF's, not asked again.
// As soon as a tab starts being dragged (or 在新窗口中打开 in its menu is pointed at) a window is made ahead, hidden, at the
// dragging window's size: by the time the tab is let go its page has loaded, and win:new only puts it in place and shows
// it with the document (otherwise the person waits for the page to load: a quarter of a second, more on an old PC).
// Unused, it goes after a minute (memory, on old PCs).
ipcMain.on('win:prepare', (e) => {
  clearTimeout(spareTimer);
  if (!spare || spare.isDestroyed()) {
    const src = BrowserWindow.fromWebContents(e.sender);
    const was = src ? src.getNormalBounds() : null;
    spare = createWindow({ show: false, spare: true, bounds: was ? { width: was.width, height: was.height } : undefined });
  }
  spareTimer = setTimeout(() => { if (spare && !spare.isDestroyed()) spare.destroy(); }, 60000);
});
// A document a page hands to another window (win:new, tab:move-doc): a file the program may read goes as its path, any
// other only with its bytes (null: ask the page for them).
function docForWindow(o) {
  const known = typeof o.path === 'string' && allowed.has(o.path) && describe([o.path])[0];
  if (!known && !(o.bytes instanceof Uint8Array)) return null;
  const file = known || { path: isDocPath(o.path) ? o.path : null, name: String(o.name || ''), size: o.bytes.length, bytes: o.bytes };
  file.page = Math.max(1, Math.floor(Number(o.page)) || 1);
  file.password = typeof o.password === 'string' ? o.password : '';
  return file;
}
ipcMain.handle('win:new', (e, o) => {
  o = o || {};
  const file = docForWindow(o);
  if (!file) return { needBytes: true };
  const src = BrowserWindow.fromWebContents(e.sender);
  const was = src ? src.getNormalBounds() : { x: 80, y: 60, width: 1320, height: 880 };
  const num = (v) => (Number.isFinite(v) ? Math.round(v) : null);
  const at = o.at && num(o.at.x) !== null && num(o.at.y) !== null ? { x: num(o.at.x), y: num(o.at.y) } : null;
  const grab = { x: num(o.grab && o.grab.x) || 0, y: num(o.grab && o.grab.y) || 0 };
  const area = require('electron').screen.getDisplayNearestPoint(at || { x: was.x + 40, y: was.y + 40 }).workArea;
  const width = Math.min(was.width, area.width), height = Math.min(was.height, area.height);
  let win = spare && !spare.isDestroyed() ? spare : null;          // the one made ahead (win:prepare)
  if (win) { spare = null; clearTimeout(spareTimer); } else win = createWindow({ show: false, bounds: { width, height } });
  const frame = win.getBounds(), inner = win.getContentBounds();   // the title bar and borders around the page
  let x = at ? at.x - grab.x - (inner.x - frame.x) : was.x + 40;
  let y = at ? at.y - grab.y - (inner.y - frame.y) : was.y + 40;
  x = Math.max(area.x, Math.min(x, area.x + area.width - width));   // all of it on the screen
  y = Math.max(area.y, Math.min(y, area.y + area.height - height));
  win.setBounds({ x, y, width, height });
  // On screen at once, but see-through until the document is drawn in it (the page's 'first page shown'): so the empty
  // window never shows for a moment. Not hidden meanwhile: a hidden window's page doesn't draw (pdf.js draws in animation
  // frames, which only a window on screen gets). A page slow to draw (large photos, an old PC) shows as it draws after
  // 0.4 s at most: longer with nothing on the screen after letting go of the tab feels like the program is stuck.
  wins.get(win).showOnDoc = true;
  win.setOpacity(0);
  win.show();
  setTimeout(() => showWithDoc(win), 400);
  deliver(win, { action: 'open', files: [file] });
  return { ok: true };
});
function showWithDoc(win) {
  const r = win && wins.get(win);
  if (!r || !r.showOnDoc || win.isDestroyed()) return;
  r.showOnDoc = false;
  win.setOpacity(1);
}
// 查看: a tab dragged onto another window's tab bar goes into that window, as in WPS (two documents back in one window).
// The page dragging it says where the mouse is on the screen (tab:drag); the window under it, if its title bar, top bar
// or tab bar is there, shows the tab will go in (tab:hover) and gets the document when the tab is let go (tab:drag-end,
// then tab:move-doc). A window's lone document has no other tab to stay with (lone): its tab drags the whole window, as in
// WPS (grab: the point of the page held); over another window it goes see-through, so that window shows where it goes. A
// maximized one stays as it is (Windows doesn't let it down while the mouse button is held) and the tab is dragged over
// it; the window under the mouse comes in front of it to show where the tab goes. With no other window to go to, a lone
// tab doesn't drag. The windows are taken from the most recently used: the one on top.
let tabDragging = null;   // { src, name, start, max, off, target, edges: Map(window → bottom of its drop strip in its page) }
const otherWindows = (src) => [...wins.keys()].reverse()
  .filter((w) => w !== src && w !== spare && !w.isDestroyed() && w.isVisible() && !w.isMinimized());
ipcMain.handle('tab:others', (e) => {
  const src = BrowserWindow.fromWebContents(e.sender);
  return { others: otherWindows(src).length, maximized: !!src && src.isMaximized() };
});
ipcMain.on('tab:drag', (e, o) => {
  const src = BrowserWindow.fromWebContents(e.sender);
  const x = Number(o && o.x), y = Number(o && o.y);
  if (!src || !Number.isFinite(x) || !Number.isFinite(y)) return;
  let g = tabDragging;
  if (!g || g.src !== src) {
    g = tabDragging = { src, name: String(o.name || ''), start: src.getBounds(), max: src.isMaximized(), off: null, target: null, edges: new Map() };
    for (const w of otherWindows(src)) w.webContents.send('tab:edge-ask');   // answered long before the mouse gets there
  }
  const grab = o.grab && Number.isFinite(o.grab.x) && Number.isFinite(o.grab.y) ? o.grab : null;
  if (grab) {
    if (!g.off) {
      const f = src.getBounds(), c = src.getContentBounds();
      g.off = { x: c.x - f.x + grab.x, y: c.y - f.y + grab.y };
    }
    src.setPosition(Math.round(x - g.off.x), Math.round(y - g.off.y));
  }
  const inside = (b) => x >= b.x && x < b.x + b.width && y >= b.y && y < b.y + b.height;
  let target = null;
  if (grab || o.lone || !inside(src.getBounds())) {    // over its own window the page decides (a new window, or nothing)
    for (const w of otherWindows(src)) {
      if (!inside(w.getBounds())) continue;
      const edge = g.edges.get(w);
      if (edge !== undefined && y < w.getContentBounds().y + edge) target = w;
      break;                                            // the window on top there hides those under it
    }
  }
  if (target === g.target) return;
  if (g.target && !g.target.isDestroyed()) g.target.webContents.send('tab:hover', null);
  g.target = target;
  if (target) {
    target.moveTop();                                   // in front of anything covering its tab bar
    target.webContents.send('tab:hover', { name: g.name });
  }
  if (grab) src.setOpacity(target ? 0 : 1);
  if (!target) src.moveTop();                           // back in front of the window it was over
});
ipcMain.on('tab:edge', (e, edge) => {
  const w = BrowserWindow.fromWebContents(e.sender);
  if (tabDragging && w && Number.isFinite(edge)) tabDragging.edges.set(w, edge);
});
// The tab let go (or Esc): the window it goes to (its id), or 0. cancel: a window that followed the mouse goes back.
// keepHidden: a window going see-through stays so until it closes (its lone document left it), not to flash meanwhile.
ipcMain.handle('tab:drag-end', (e, o) => {
  const src = BrowserWindow.fromWebContents(e.sender), g = tabDragging;
  if (!g || g.src !== src) return 0;
  tabDragging = null;
  if (g.target && !g.target.isDestroyed()) g.target.webContents.send('tab:hover', null);
  const to = !(o && o.cancel) && g.target && !g.target.isDestroyed() ? g.target : null;
  if (o && o.cancel && g.off) {
    src.setBounds(g.start);
    if (g.max) src.maximize();
  }
  if (!(to && o && o.keepHidden)) src.setOpacity(1);
  return to ? to.id : 0;
});
ipcMain.on('win:opaque', (e) => { const w = BrowserWindow.fromWebContents(e.sender); if (w) w.setOpacity(1); });
ipcMain.handle('tab:move-doc', (e, o) => {
  o = o || {};
  const to = BrowserWindow.fromId(Math.floor(Number(o.to)) || 0);
  if (!to || to.isDestroyed() || !wins.has(to) || to === spare || to === BrowserWindow.fromWebContents(e.sender)) return { ok: false };
  const file = docForWindow(o);
  if (!file) return { needBytes: true };
  deliver(to, { action: 'open', files: [file] });
  if (to.isMinimized()) to.restore();
  to.focus();
  return { ok: true };
});
ipcMain.handle('settings:get', () => ({
  resident: residentEnabled(), platform: process.platform, version: app.getVersion(), ocr: ocrInstalled(),
  update: update && !update.busy ? { state: 'available', version: update.version, notes: update.notes } : null,
}));
ipcMain.handle('settings:set-resident', (_e, on) => { setResident(!!on); return residentEnabled(); });
ipcMain.handle('settings:set-lang', (_e, value) => {
  if (!LANGS.includes(value)) return lang;
  lang = value;
  writeSettings({ lang });
  if (spare && !spare.isDestroyed()) spare.destroy();   // made in the old language
  if (tray) updateTray(true);
  return lang;
});

// What 打印 asks of the printer, checked: with a printer named it prints straight to it (silent), without one
// Windows' print window opens.
const PAGE_SIZES = ['A3', 'A4', 'A5', 'Legal', 'Letter'];
function printOptions(o) {
  o = o || {};
  const device = typeof o.deviceName === 'string' ? o.deviceName : '';
  if (!device) return { silent: false, printBackground: true };
  const size = o.pageSize;
  return {
    silent: true, printBackground: true, deviceName: device,
    copies: Math.min(999, Math.max(1, Math.floor(Number(o.copies) || 1))), collate: true,
    color: o.color !== false,
    duplexMode: ['simplex', 'longEdge', 'shortEdge'].includes(o.duplexMode) ? o.duplexMode : 'simplex',
    pageSize: PAGE_SIZES.includes(size) ? size
      : size && Number(size.width) > 0 && Number(size.height) > 0 ? { width: Math.round(size.width), height: Math.round(size.height) } : 'A4',
  };
}
async function printerList() {
  const list = mainWindow ? await mainWindow.webContents.getPrintersAsync() : [];
  return list.map((p) => ({ name: p.name, displayName: p.displayName || p.name,
    isDefault: !!(p.isDefault || (p.options && p.options['printer-is-default'] === 'true')) }));
}
ipcMain.handle('print:printers', () => printerList().catch(() => []));
// 属性: the printer's own settings window (Windows' printing preferences), for a printer in the list only.
ipcMain.handle('print:props', async (_e, name) => {
  if (!(await printerList()).some((p) => p.name === name)) return false;
  require('child_process').spawn('rundll32.exe', ['printui.dll,PrintUIEntry', '/e', '/n', name], { detached: true, stdio: 'ignore' }).unref();
  return true;
});

// The page lays out the pages to print with print CSS, then prints them. (Used only when the PDF way below cannot be.)
ipcMain.handle('print', (event, opts) => new Promise((resolve) => {
  event.sender.print(printOptions(opts), (success, failureReason) => resolve({ success, failureReason }));
}));

// Printing as WPS and Acrobat do: the page builds a PDF of just the pages to print (pdf-lib), and Chromium's own PDF
// viewer (PDFium) sends its text and lines to the printer as they are. Pictures of the pages instead come out grey
// and dotted on laser printers. The PDF is shown in a hidden window; Chromium prints a blank page if asked before the
// viewer has the document, so this waits for the viewer to say it has loaded it all. { success, failureReason },
// or { unready } when the viewer never got ready (the page then prints pictures of the pages, as before).
// GR_TEST_DIALOGS' { print } names a file the tests get the printout in, as a PDF, instead of the printer (and next to
// it, in .json, what the printer would have been asked).
ipcMain.handle('print:pdf', async (_e, bytes, name, opts) => {
  const dir = fs.mkdtempSync(path.join(app.getPath('temp'), 'gr-print-'));
  const safe = String(name || 'print').replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').replace(/\.pdf$/i, '').slice(0, 120) || 'print';
  const file = path.join(dir, safe + '.pdf');            // its name is the print job's name in the printer queue
  let win = null;
  try {
    fs.writeFileSync(file, Buffer.from(bytes));
    win = new BrowserWindow({
      show: false, parent: mainWindow || undefined,
      webPreferences: { plugins: true, contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false },
    });
    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    await win.loadFile(file);
    const url = pathToFileURL(file).toString();
    const viewer = () => require('electron').webContents.getAllWebContents().find((wc) =>
      !wc.isDestroyed() && wc.mainFrame && wc.mainFrame.framesInSubtree.some((f) => f.url === url) && wc !== win.webContents);
    const until = Date.now() + 30000;
    let ready = false, v = null;
    while (!ready && Date.now() < until) {
      v = viewer();
      if (v && !v.isLoading()) {
        ready = await v.executeJavaScript('(() => { const e = document.querySelector("pdf-viewer"); return !!e && e.loadProgress_ === 100; })()')
          .catch(() => false);
      }
      if (!ready) await new Promise((r) => setTimeout(r, 30));
    }
    if (!ready) return { unready: true };
    const out = process.env.GR_TEST_DIALOGS && testAnswer('print');
    if (out) {
      fs.writeFileSync(out, await win.webContents.printToPDF({ preferCSSPageSize: true }));
      fs.writeFileSync(out + '.json', JSON.stringify(printOptions(opts)));     // what the printer would have been asked
      return { success: true };
    }
    // Asked of the viewer itself: asked of the window around it, the answer (printed, cancelled) never comes.
    return await new Promise((resolve) => {
      v.print(printOptions(opts), (success, failureReason) => resolve({ success, failureReason }));
    });
  } finally {
    if (win && !win.isDestroyed()) win.destroy();
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

// Saving pages from a password-protected PDF needs an unprotected copy (pdf-lib reads only unprotected PDFs).
// GRAcrobatUnlock.exe makes it with PDFium; it is installed with the thumbnail component and gets the password
// on its standard input. The copy passes through a temporary folder that is removed at once: { bytes } or { error }.
const unlockExe = () => process.env.GR_UNLOCK ||
  path.join(path.dirname(process.execPath), 'thumbs', app.getVersion(), 'GRAcrobatUnlock.exe');
ipcMain.handle('pdf:unlock', async (_e, bytes, password) => {
  const dir = fs.mkdtempSync(path.join(app.getPath('temp'), 'gr-'));
  const src = path.join(dir, 'in.pdf'), out = path.join(dir, 'out.pdf');
  try {
    fs.writeFileSync(src, bytes);
    const code = await new Promise((resolve) => {
      const p = require('child_process').spawn(unlockExe(), [src, out], { windowsHide: true, stdio: ['pipe', 'ignore', 'ignore'] });
      p.on('error', () => resolve(-1));
      p.on('close', resolve);
      p.stdin.on('error', () => {});
      p.stdin.end(String(password || ''), 'utf8');
    });
    if (code === 0) return { bytes: fs.readFileSync(out) };
    return { error: mt(code === 2 ? '密码不对。' : code === -1 ? '缺少解除密码保护的组件，请重新安装 GR Acrobat。' : '无法解除这个 PDF 的密码保护。') };
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

/* ---------- Splitting in 合并拆分 ---------- */
// Pages split off a document are saved beside it as <name>_1.pdf, <name>_2.pdf, … (the first free name: an
// existing file is never overwritten). { path, name } or { error }.
const isPdfPath = (p) => typeof p === 'string' && path.isAbsolute(p) && /\.pdf$/i.test(p);
ipcMain.handle('pdf:save-beside', (_e, srcPath, bytes) => {
  if (!isPdfPath(srcPath)) return { error: mt('不知道原文档在哪个文件夹。') };
  const dir = path.dirname(srcPath), base = path.basename(srcPath).replace(/\.pdf$/i, '');
  for (let n = 1; n < 10000; n++) {
    const p = path.join(dir, `${base}_${n}.pdf`);
    try {
      fs.writeFileSync(p, bytes, { flag: 'wx' });
      allowed.add(p);
      return { path: p, name: path.basename(p) };
    } catch (err) {
      if (err.code !== 'EEXIST') return { error: mt('没能保存到原文档所在的文件夹，这个文件夹可能不允许写入（{code}）。', { code: err.code || err.message }) };
    }
  }
  return { error: mt('原文档的文件夹里同名的拆分文件太多了。') };
});
// The original rewritten (pages split off it, a page deleted or turned; a picture opened here, turned): written beside
// it first, then put in its place, so a failure leaves the original as it was. { ok } or { error }.
ipcMain.handle('pdf:replace', async (_e, filePath, bytes) => {
  const ok = isPdfPath(filePath) || (allowed.has(filePath) && IMG_EXT.test(filePath));
  if (!ok || !fs.existsSync(filePath)) return { error: mt('找不到原文档。') };
  const open = handles.get(filePath);               // a large file read in pieces has a handle kept open
  if (open) { handles.delete(filePath); await open.then((h) => h.close()).catch(() => {}); }
  prefetched.delete(filePath);
  const tmp = filePath + '.gr-new';
  try {
    fs.writeFileSync(tmp, bytes);
    fs.renameSync(tmp, filePath);
    return { ok: true };
  } catch (err) {
    fs.rmSync(tmp, { force: true });
    return { error: ['EBUSY', 'EPERM', 'EACCES'].includes(err.code)
      ? mt('原文档可能正被别的程序打开，或者它所在的文件夹不允许写入。关掉别的程序后再试。')
      : mt('没能改写原文档（{code}）。', { code: err.code || err.message }) };
  }
});

/* ---------- Pictures of pages (转换, 导出为图片) ---------- */
// Pages saved as pictures go where their document is, or into a folder picked in 转换: one picture right there,
// several in a new folder there (<name>_图片, or <name>_图片 (2)… when that is taken). A taken file name becomes
// <name> (2).png, (3)…: nothing is overwritten. The page may write only there, and show in Explorer only what it saved.
const isDocPath = (p) => typeof p === 'string' && path.isAbsolute(p) && (/\.pdf$/i.test(p) || IMG_EXT.test(p));
const isPlainName = (n) => typeof n === 'string' && n.length > 0 && n.length < 200 && n === path.basename(n) &&
  !/[<>:"/\\|?*\x00-\x1f]/.test(n) && !/^\.+$/.test(n);
const exportDirs = new Set();                       // folders made here or picked in the folder window
const exported = new Set();
const writeFailed = (err) => ({ error: mt('没能保存，这个文件夹可能不允许写入（{code}）。', { code: err.code || err.message }) });
// parent: a folder picked in 转换, or null for beside srcPath. { dir, name } or { error }
ipcMain.handle('export:folder', (_e, srcPath, name, parent) => {
  const where = parent ? (exportDirs.has(parent) ? parent : null) : (isDocPath(srcPath) ? path.dirname(srcPath) : null);
  if (!where || !isPlainName(name)) return { error: mt('不知道原文档在哪个文件夹。') };
  for (let n = 1; n < 1000; n++) {
    const dir = path.join(where, n === 1 ? name : `${name} (${n})`);
    try {
      fs.mkdirSync(dir);
      exportDirs.add(dir);
      return { dir, name: path.basename(dir) };
    } catch (err) {
      if (err.code !== 'EEXIST') return writeFailed(err);
    }
  }
  return { error: mt('文件夹里同名的文件太多了。') };
});
// dir: a folder made by export:folder or picked in 转换, or null for beside srcPath. { path, name } or { error }.
// Pictures of pages, and the one-page PDFs of 一键拆分 (only into a folder made for them).
ipcMain.handle('export:image', (_e, srcPath, dir, name, bytes) => {
  const where = dir ? (exportDirs.has(dir) ? dir : null) : (isDocPath(srcPath) ? path.dirname(srcPath) : null);
  const kind = /\.(png|jpe?g)$/i.test(name) || (dir && /\.pdf$/i.test(name));
  if (!where || !isPlainName(name) || !kind) return { error: mt('不知道原文档在哪个文件夹。') };
  const ext = path.extname(name), stem = name.slice(0, -ext.length);
  for (let n = 1; n < 1000; n++) {
    const p = path.join(where, n === 1 ? name : `${stem} (${n})${ext}`);
    try {
      fs.writeFileSync(p, bytes, { flag: 'wx' });
      exported.add(p);
      return { path: p, name: path.basename(p) };
    } catch (err) {
      if (err.code !== 'EEXIST') return writeFailed(err);
    }
  }
  return { error: mt('文件夹里同名的文件太多了。') };
});
ipcMain.handle('export:show', (_e, p) => { if (exported.has(p)) shell.showItemInFolder(p); });

/* ---------- 转换: Windows' save and folder windows ---------- */
// Where a PDF made from pictures goes, and the folder for pictures of pages, are picked in Windows' own windows; the
// page may then write only there. The PDF may replace a file the person picked: the save window has asked about that.
// GR_TEST_DIALOGS (the tests) names a JSON file whose { save, folder } answer instead of the windows (null: cancelled).
const chosenPdfs = new Set();
const testAnswer = (key) => {
  try { return JSON.parse(fs.readFileSync(process.env.GR_TEST_DIALOGS, 'utf8'))[key] || null; } catch { return null; }
};
const startIn = (p) => (typeof p === 'string' && path.isAbsolute(p) ? p : undefined);
// The chosen path, or null when the window was cancelled.
// The windows belong to the program window that asked (another may be hidden: resident mode).
ipcMain.handle('convert:pdf-path', async (e, suggested) => {
  let file;
  if (process.env.GR_TEST_DIALOGS) file = testAnswer('save');
  else {
    const r = await dialog.showSaveDialog(BrowserWindow.fromWebContents(e.sender) || mainWindow, { title: mt('保存 PDF'), defaultPath: startIn(suggested),
      filters: [{ name: 'PDF', extensions: ['pdf'] }] });
    file = r.canceled ? null : r.filePath;
  }
  if (!file) return null;
  if (!/\.pdf$/i.test(file)) file += '.pdf';
  chosenPdfs.add(file);
  return file;
});
// Written beside it first, then put in its place. { path, name } or { error }; the page may then open it.
ipcMain.handle('convert:write-pdf', (_e, file, bytes) => {
  if (!chosenPdfs.has(file)) return { error: mt('不知道要保存到哪里。') };
  chosenPdfs.delete(file);
  const tmp = file + '.gr-new';
  try {
    fs.writeFileSync(tmp, bytes);
    fs.renameSync(tmp, file);
  } catch (err) {
    fs.rmSync(tmp, { force: true });
    return writeFailed(err);
  }
  allowed.add(file);
  exported.add(file);
  return { path: file, name: path.basename(file) };
});
// The chosen folder, or null when the window was cancelled.
ipcMain.handle('convert:folder', async (e, start) => {
  let dir;
  if (process.env.GR_TEST_DIALOGS) dir = testAnswer('folder');
  else {
    const r = await dialog.showOpenDialog(BrowserWindow.fromWebContents(e.sender) || mainWindow, { title: mt('选择保存图片的文件夹'), defaultPath: startIn(start),
      properties: ['openDirectory', 'createDirectory'] });
    dir = r.canceled ? null : r.filePaths[0];
  }
  if (!dir) return null;
  exportDirs.add(dir);
  return dir;
});

/* ---------- Updates ---------- */
// New versions are GitHub releases of lylsecem/gr-acrobat: the two installers and latest.json
// ({ version, notes, notes_en, notes_th, files: { x64, ia32: { name, url, size, sha512 } } }). A little after starting, and every
// 6 hours while it runs, the program reads latest.json and the page offers a newer version. 立即更新
// downloads the installer, checks it and starts it with /S /UPDATE; Windows asks for administrator rights,
// and the installer replaces the program and starts it again.
const UPDATE_URL = process.env.GR_UPDATE_URL || 'https://github.com/lylsecem/gr-acrobat/releases/latest/download/latest.json';
const updateDir = () => path.join(app.getPath('temp'), 'GR Acrobat 更新');
let update = null;                                  // { version, notes, file, ready, busy } once a newer version is out
const sendUpdate = (msg) => { for (const w of wins.keys()) if (!w.isDestroyed()) w.webContents.send('update', msg); };
function isNewer(a, b) {
  const x = String(a).split('.').map(Number), y = String(b).split('.').map(Number);
  for (let i = 0; i < 3; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0);
  return false;
}
async function checkForUpdate() {
  if (update && update.busy) return;
  try {
    const res = await net.fetch(UPDATE_URL, { cache: 'no-store' });
    if (!res.ok) return;
    const info = await res.json();
    const file = info.files && info.files[process.arch === 'ia32' ? 'ia32' : 'x64'];
    if (!file || !isNewer(info.version, app.getVersion())) {
      fs.rm(updateDir(), { recursive: true, force: true }, () => {});   // the installer left by the last update
      return;
    }
    if (!update || update.version !== info.version) update = { version: info.version, notes: { zh: info.notes || '', en: info.notes_en, th: info.notes_th }, file };
    sendUpdate({ state: 'available', version: update.version, notes: update.notes });
  } catch {}                                        // offline, or GitHub out of reach: try again later
}
// Downloads a file from the first address that works, reporting the bytes received, and keeps it
// only if its size and SHA-512 checksum are right.
async function downloadVerified(urls, target, size, sha512, onBytes) {
  let lastError;
  for (const url of [].concat(urls)) {
    try {
      const res = await net.fetch(url, { cache: 'no-store' });
      if (!res.ok) throw shownError(mt('下载失败（{status}），请检查网络后重试', { status: res.status }));
      const hash = require('crypto').createHash('sha512');
      const fh = await fs.promises.open(target, 'w');
      let got = 0;
      try {
        for await (const chunk of res.body) {
          hash.update(chunk);
          await fh.write(chunk);
          got += chunk.length;
          onBytes(got);
        }
      } finally {
        await fh.close();
      }
      if (got !== size || hash.digest('base64') !== sha512) throw shownError(mt('下载的文件不完整，请重试'));
      return;
    } catch (err) {
      lastError = err.shown ? err : shownError(mt('下载中断，请检查网络后重试'));
    }
  }
  throw lastError;
}
async function downloadUpdate() {
  const { file, version } = update;
  const dir = updateDir();
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });
  const target = path.join(dir, path.basename(file.name));
  let shown = -1;
  await downloadVerified(file.url, target, file.size, file.sha512, (got) => {
    const percent = Math.min(100, Math.floor(got * 100 / file.size));
    if (percent !== shown) { shown = percent; sendUpdate({ state: 'downloading', version, percent }); }
  });
  return target;
}
// The installer needs administrator rights. PowerShell's Start-Process -Verb RunAs shows Windows'
// confirmation and exits with an error when it is refused.
function startInstaller(file) {
  return new Promise((resolve, reject) => {
    if (process.platform !== 'win32') { reject(new Error(mt('只能在 Windows 上安装'))); return; }
    const ps = require('child_process').spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
      `Start-Process -FilePath '${file.replace(/'/g, "''")}' -ArgumentList '/S','/UPDATE' -Verb RunAs`], { windowsHide: true });
    ps.on('error', reject);
    ps.on('exit', (code) => (code === 0 ? resolve() : reject(new Error(mt('没有开始安装：Windows 询问时选了「否」')))));
  });
}
ipcMain.handle('update:install', async () => {
  if (!update || update.busy) return;
  update.busy = true;
  try {
    if (!update.ready || !fs.existsSync(update.ready)) update.ready = await downloadUpdate();
    sendUpdate({ state: 'installing', version: update.version });
    await startInstaller(update.ready);
    app.quit();                                     // the installer replaces the program's files, then starts it again
  } catch (err) {
    sendUpdate({ state: 'error', version: update.version, message: err.message });
  } finally {
    update.busy = false;
  }
});

/* ---------- Text recognition (OCR) add-on ---------- */
// Optional, and only installed when the user asks for it. The Tesseract engine (tesseract.js) and its
// Simplified Chinese, English and Thai models are downloaded from the npm mirrors on jsDelivr or unpkg
// into the user's data folder, each file checked against the size and checksum below. Nothing of it is
// read at start-up: the page loads it only when 文字识别 runs.
const OCR_VERSION = '1';
const OCR_FILES = [                                 // [file, path on the npm mirrors, size, sha512]
  ['tesseract.min.js', 'tesseract.js@7.0.0/dist/tesseract.min.js', 62961, 'kMjICPeuRYAQ5KvL0+s/ln7a+96IKohiAtfaXKg37aSLmzfP0nFweeaE7lDRN01XIjn0jUfYT5kSFM4XmcTThQ=='],
  ['worker.min.js', 'tesseract.js@7.0.0/dist/worker.min.js', 111307, 'EP+LbGLOFbGWC1aKAVdZ93LHibWGTETmv9WFn/cCOcPbHX/KwufvSB0MoKqUEOlgg81FuWyiPld1swTTRCVroQ=='],
  // The engine in three builds; the page picks the fastest one this computer's processor can run.
  ['tesseract-core-relaxedsimd-lstm.wasm.js', 'tesseract.js-core@7.0.0/tesseract-core-relaxedsimd-lstm.wasm.js', 3905767, 'MyG1ftBec6coMz6xGRd7zpNsZE3jqcX/LvyJUjPFr1VlAdke7jznyLNTj60xTTKW4dNanEY89maVSTcZH7U0eQ=='],
  ['tesseract-core-simd-lstm.wasm.js', 'tesseract.js-core@7.0.0/tesseract-core-simd-lstm.wasm.js', 3899472, '0yT2Wuwh97tRTT/WNdD2MIWIe+6OkBKbJajPowZxVeHOaTwrFEkRJkNdCU75o90zFPvYetVZm08iO6GHHss7Ng=='],
  ['tesseract-core-lstm.wasm.js', 'tesseract.js-core@7.0.0/tesseract-core-lstm.wasm.js', 3896484, '/P145+qizqSAgL2ExxYKGYp9pb+GMhNT0XPeDaXKfo1reWgXeO1DaXBMRcgpjZzZcj7MjO7Of03A8h58LChDhw=='],
  ['chi_sim.traineddata.gz', '@tesseract.js-data/chi_sim@1.0.0/4.0.0_best_int/chi_sim.traineddata.gz', 1718768, 'B20daP4TVCa1Ymg2tXkC12k2UUfaG7bgnQT9+kaWR4s5y+QSpjtncE1zRdfqXDeDCPtP62pGKoGeaL3TVBogiA=='],
  ['eng.traineddata.gz', '@tesseract.js-data/eng@1.0.0/4.0.0_best_int/eng.traineddata.gz', 2952873, 'P4DNceb+ok3w/jqI2gAI1ZuDNiQ56wqUJD0a+lewm5MzFNY5vWW70SEUfyU4ZDBn+gDy76lD8kdRz2t+5Srfeg=='],
  ['tha.traineddata.gz', '@tesseract.js-data/tha@1.0.0/4.0.0_best_int/tha.traineddata.gz', 896631, 'Kr2SHeKDn+AlrgRXMDqtf5+6h70072ixI7ZIukki6XMvBb8ez/Dfa4/sFNhJvhs5q182Enbs3iODYHURs2BkwA=='],
];
const OCR_MIRRORS = process.env.GR_OCR_MIRROR ? [process.env.GR_OCR_MIRROR] : ['https://cdn.jsdelivr.net/npm/', 'https://unpkg.com/'];
const ocrDir = () => path.join(app.getPath('userData'), 'ocr');
const ocrInstalled = () => {
  try { return fs.readFileSync(path.join(ocrDir(), 'installed'), 'utf8') === OCR_VERSION; } catch { return false; }
};
let ocrBusy = false;
ipcMain.handle('ocr:install', async (event) => {
  if (ocrBusy || ocrInstalled()) return ocrInstalled();
  ocrBusy = true;
  const send = (msg) => { if (!event.sender.isDestroyed()) event.sender.send('ocr', msg); };
  const tmp = ocrDir() + '-download';
  try {
    fs.rmSync(tmp, { recursive: true, force: true });
    fs.mkdirSync(tmp, { recursive: true });
    const total = OCR_FILES.reduce((n, f) => n + f[2], 0);
    let done = 0, shown = -1;
    for (const [name, npmPath, size, sha512] of OCR_FILES) {
      await downloadVerified(OCR_MIRRORS.map((m) => m + npmPath), path.join(tmp, name), size, sha512, (got) => {
        const percent = Math.floor((done + got) * 100 / total);
        if (percent !== shown) { shown = percent; send({ state: 'downloading', percent }); }
      });
      done += size;
    }
    fs.writeFileSync(path.join(tmp, 'installed'), OCR_VERSION);
    fs.rmSync(ocrDir(), { recursive: true, force: true });
    fs.renameSync(tmp, ocrDir());                   // complete, or not there at all
    return true;
  } catch (err) {
    fs.rmSync(tmp, { recursive: true, force: true });
    send({ state: 'error', message: err.message });
    return false;
  } finally {
    ocrBusy = false;
  }
});
ipcMain.handle('ocr:remove', () => { fs.rmSync(ocrDir(), { recursive: true, force: true }); return ocrInstalled(); });

/* ---------- Window and tray ---------- */
// bounds: the size of a window a tab was dragged into (win:new). The first window made is mainWindow; the spare one made
// ahead for a dragged tab (win:prepare) never is.
function createWindow({ show, bounds, spare: isSpare }) {
  const win = new BrowserWindow({
    width: 1320,
    height: 880,
    ...bounds,
    minWidth: 760,
    minHeight: 480,
    show: false,
    title: APP_NAME,
    backgroundColor: nativeTheme.shouldUseDarkColors ? '#0e0e0e' : '#f2f5f4',
    icon: path.join(__dirname, 'icon.ico'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      spellcheck: false,
      backgroundThrottling: false,                  // a pre-loaded hidden window stays ready
    },
  });
  // showOnDoc: a window a tab was dragged into, shown when the document is drawn in it (win:new)
  const r = { ready: false, pending: [], unsaved: false, quitAfterAsk: false, timer: null, showOnDoc: false };
  wins.set(win, r);
  if (!mainWindow && !isSpare) mainWindow = win;
  win.setMenuBarVisibility(false);
  win.loadURL(`app://gr/index.html?lang=${lang}`);
  win.once('ready-to-show', () => { perf('ready-to-show'); if (show) win.show(); });
  win.on('focus', () => { wins.delete(win); wins.set(win, r); });   // the most recently used last
  win.on('close', (e) => {
    if (r.unsaved && r.ready) {
      e.preventDefault();
      r.quitAfterAsk = quitting;                    // 退出 in the tray: quits after the answer
      quitting = false;
      if (!win.isVisible()) win.show();
      win.focus();
      win.webContents.send('close-request');
      return;
    }
    // In resident mode closing the main window hides it; the tray's 退出 really quits. Hidden, the page starts afresh,
    // as it would if the program had quit: no document, no 合并拆分 board, nothing half done comes back with the next
    // file. Launches arriving meanwhile wait for the new page (app:ready). A window a tab was dragged into just closes.
    if (!quitting && win === mainWindow && residentEnabled()) {
      e.preventDefault();
      win.hide();
      r.ready = false;
      r.unsaved = false;
      win.webContents.reload();
    }
  });
  win.on('closed', () => {
    wins.delete(win);
    if (win === spare) spare = null;
    // The main window closed while another stays open: the most recently used one gets the files from now on.
    if (win === mainWindow) mainWindow = [...wins.keys()].filter((w) => w !== spare).pop() || null;
    // Only the hidden spare left: it goes too, so the program quits as it did (window-all-closed).
    if (spare && wins.size === 1) spare.destroy();
  });
  // A page that died (out of memory on an old PC, a graphics driver fault) left the window empty and deaf: files
  // opened afterwards brought up the window and nothing else. It starts afresh; launches wait for it (app:ready).
  win.webContents.on('render-process-gone', (_e, details) => {
    perf('page gone: ' + details.reason);
    if (quitting || win.isDestroyed()) return;
    r.ready = false;
    r.unsaved = false;
    win.webContents.reload();
  });
  return win;
}
function showWindow() {
  if (!mainWindow) { createWindow({ show: true }); return; }
  if (mainWindow.isMinimized()) mainWindow.restore();
  if (!mainWindow.isVisible()) mainWindow.show();
  mainWindow.focus();
}
function updateTray(on) {
  if (!on) { if (tray) { tray.destroy(); tray = null; } return; }
  if (!tray) {
    tray = new Tray(path.join(__dirname, 'icon.ico'));
    tray.setToolTip(APP_NAME);
    tray.on('click', showWindow);
  }
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: mt('打开 {app}', { app: APP_NAME }), click: showWindow },
    { type: 'separator' },
    { label: mt('退出'), click: () => app.quit() },
  ]));
}

/* ---------- AI 识别 (optional) ---------- */
// A box in 框选识别 can be read by an AI service the person set up (AI 识别设置): Anthropic's Claude through its official
// SDK, or any service with an OpenAI-style chat interface (an address, a key and a model name). The program goes online
// only when AI is picked in the box's window, and sends only the picture of the box. The key is kept encrypted by Windows
// (safeStorage) in settings.json and never reaches the page. GR_AI_ANTHROPIC_URL (the tests) points Claude at a stand-in.
const AI_PROMPT = 'Transcribe all of the text in this image exactly as it is written, keeping its line breaks. It may be in Thai, ' +
  'Chinese, English or a mix, with numbers, printed or handwritten. Reply with the text only: no introduction, notes or ' +
  'translation. Where a character is hard to read, give your best reading.';
function aiSettings() {
  const a = readSettings().ai || {};
  return { provider: a.provider === 'openai' ? 'openai' : 'anthropic', model: a.model || 'claude-opus-5-5', baseUrl: a.baseUrl || '', key: a.key || '', plainKey: !!a.plainKey };
}
function aiKey(a) {
  if (!a.key) return '';
  try { return a.plainKey ? a.key : safeStorage.decryptString(Buffer.from(a.key, 'base64')); } catch { return ''; }
}
ipcMain.handle('ai:get', () => { const a = aiSettings(); return { provider: a.provider, model: a.model, baseUrl: a.baseUrl, hasKey: !!aiKey(a) }; });
// { provider, model, baseUrl, apiKey (empty: keep the saved one), clearKey }
ipcMain.handle('ai:set', (_e, v) => {
  const cur = readSettings().ai || {};
  const next = { provider: v.provider === 'openai' ? 'openai' : 'anthropic', model: String(v.model || '').trim().slice(0, 200), baseUrl: String(v.baseUrl || '').trim().slice(0, 500) };
  const typed = String(v.apiKey || '').trim();
  if (v.clearKey) Object.assign(next, { key: '', plainKey: false });
  else if (!typed) Object.assign(next, { key: cur.key || '', plainKey: !!cur.plainKey });
  else if (safeStorage.isEncryptionAvailable()) Object.assign(next, { key: safeStorage.encryptString(typed).toString('base64'), plainKey: false });
  else Object.assign(next, { key: typed, plainKey: true });   // no encryption on this system (development on Linux)
  writeSettings({ ai: next });
  return true;
});
// png: the picture to read, or null for a connection test (a one-word reply). → its text; an Error for the person otherwise
async function aiAsk(png, model) {
  const a = aiSettings();
  const key = aiKey(a);
  if (!key) throw shownError(mt('还没有填 AI 的密钥。'));
  model = model || a.model;
  const data = png ? Buffer.from(png).toString('base64') : null;
  const ask = data ? AI_PROMPT : 'Reply with the single word OK.';
  if (a.provider === 'openai') {
    if (!/^https?:\/\/\S+$/i.test(a.baseUrl)) throw shownError(mt('AI 接口地址不对。'));
    let res;
    try {
      res = await net.fetch(a.baseUrl.replace(/\/+$/, '') + '/chat/completions', {
        method: 'POST',
        headers: { 'content-type': 'application/json', authorization: `Bearer ${key}` },
        body: JSON.stringify({ model, messages: [{ role: 'user', content: data
          ? [{ type: 'text', text: ask }, { type: 'image_url', image_url: { url: `data:image/png;base64,${data}` } }] : ask }] }),
      });
    } catch { throw shownError(mt('连不上 AI 服务，请检查网络和接口地址。')); }
    const body = await res.json().catch(() => ({}));
    if (res.status === 401 || res.status === 403) throw shownError(mt('AI 密钥不对，或者没有使用这个模型的权限。'));
    if (!res.ok) throw shownError(mt('AI 服务返回错误（{code}）：{msg}', { code: res.status, msg: (body.error && body.error.message) || res.statusText }));
    const text = body.choices && body.choices[0] && body.choices[0].message && body.choices[0].message.content;
    return typeof text === 'string' ? text : Array.isArray(text) ? text.map((part) => part.text || '').join('') : '';
  }
  const Anthropic = require('@anthropic-ai/sdk').default;   // loaded on first use, not at start-up
  const client = new Anthropic({ apiKey: key, baseURL: process.env.GR_AI_ANTHROPIC_URL || undefined, timeout: 120000 });
  // Claude Opus 5.5 and Sonnet 5.5: a declined request is answered by a fallback model instead of failing
  const fallback = model === 'claude-opus-5-5' || model === 'claude-sonnet-5-5';
  let msg;
  try {
    msg = await client.beta.messages.create({
      model,
      max_tokens: 16000,
      output_config: { effort: 'low' },               // copying text needs no long thinking: faster and cheaper
      ...(fallback ? { betas: ['server-side-fallback-2026-07-01'], fallbacks: 'default' } : {}),
      messages: [{ role: 'user', content: data
        ? [{ type: 'image', source: { type: 'base64', media_type: 'image/png', data } }, { type: 'text', text: ask }] : ask }],
    });
  } catch (err) {
    if (err instanceof Anthropic.AuthenticationError || err instanceof Anthropic.PermissionDeniedError) throw shownError(mt('AI 密钥不对，或者没有使用这个模型的权限。'));
    if (err instanceof Anthropic.NotFoundError) throw shownError(mt('没有这个模型：{model}', { model }));
    if (err instanceof Anthropic.RateLimitError) throw shownError(mt('AI 服务太忙，或者账户额度用完了，请稍后再试。'));
    if (err instanceof Anthropic.APIConnectionError) throw shownError(mt('连不上 AI 服务，请检查网络和接口地址。'));
    if (err instanceof Anthropic.APIError) throw shownError(mt('AI 服务返回错误（{code}）：{msg}', { code: err.status || '', msg: err.message }));
    throw err;
  }
  if (msg.stop_reason === 'refusal') throw shownError(mt('AI 不肯识别这张图片。'));
  return msg.content.filter((b) => b.type === 'text').map((b) => b.text).join('');
}
const aiAnswer = (job) => job.then((text) => ({ text: text.trim() }), (err) => ({ error: err.shown ? err.message : mt('AI 识别没有完成：{msg}', { msg: err.message }) }));
ipcMain.handle('ai:read', (_e, png, model) => aiAnswer(aiAsk(png, model)));
ipcMain.handle('ai:test', () => aiAnswer(aiAsk(null)));

/* ---------- Single instance ---------- */
const startup = parseArgs(process.argv);
// The second process hands its own argv over unchanged (Chromium may reorder the argv it reports).
const gotLock = app.requestSingleInstanceLock({ argv: process.argv });
if (!gotLock) {
  app.quit();
} else {
  if (process.platform === 'win32') app.setAppUserModelId(APP_ID);
  // Start reading the file at once, in parallel with Chromium starting up.
  if (startup.files.length) for (const f of startup.files) { try { prefetch(f, fs.statSync(f).size); } catch {} }

  app.on('second-instance', (_event, argv, _cwd, data) => {
    const parsed = parseArgs((data && Array.isArray(data.argv)) ? data.argv : argv);
    if (parsed.files.length) queueLaunch(parsed);
    else showWindow();
  });

  app.whenReady().then(() => {
    perf('app ready');
    serveApp();
    const saved = readSettings().lang;
    lang = LANGS.includes(saved) ? saved : systemLang();
    createWindow({ show: !startup.background });
    if (residentEnabled()) updateTray(true);
    if (startup.files.length) queueLaunch(startup);
    setTimeout(checkForUpdate, 8000);               // after the first file is on screen, not competing with it
    setInterval(checkForUpdate, 6 * 3600 * 1000);
  });
}

app.on('before-quit', () => { quitting = true; });
// In resident mode the program stays in the tray even if its window is gone; showWindow() makes a new one.
app.on('window-all-closed', () => { if (!residentEnabled()) app.quit(); });
