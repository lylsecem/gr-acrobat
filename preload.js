// GR Acrobat — bridge between the page and the main process. 龙禹良制作
const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('electronAPI', {
  // { action: 'open'|'merge'|'split'|'pdf2img'|'print'|'img2pdf', files: [{ path, name, size }] }
  onLaunch: (callback) => ipcRenderer.on('launch', (_event, launch) => callback(launch)),
  ready: () => ipcRenderer.invoke('app:ready'),
  readFile: (p) => ipcRenderer.invoke('file:read', p),
  readRange: (p, start, end) => ipcRenderer.invoke('file:range', p, start, end),
  print: (opts) => ipcRenderer.invoke('print', opts),
  printPdf: (bytes, name, opts) => ipcRenderer.invoke('print:pdf', bytes, name, opts),
  printers: () => ipcRenderer.invoke('print:printers'),
  printerProps: (name) => ipcRenderer.invoke('print:props', name),
  // An unprotected copy of a password-protected PDF, for saving pages from it: { bytes } or { error }
  unlockPdf: (bytes, password) => ipcRenderer.invoke('pdf:unlock', bytes, password),
  // Where a file picked or dropped in the page is on disk ('' when it isn't a file on this computer)
  pathOf: (file) => webUtils.getPathForFile(file),
  // 合并拆分: save split-off pages beside their document ({ path, name } or { error }), rewrite the original
  saveBeside: (srcPath, bytes) => ipcRenderer.invoke('pdf:save-beside', srcPath, bytes),
  replaceFile: (filePath, bytes) => ipcRenderer.invoke('pdf:replace', filePath, bytes),
  // Pictures of pages: a new folder beside the document or in a picked folder (parent) ({ dir, name } or { error });
  // a picture saved beside the document (dir null) or in such a folder ({ path, name } or { error }); a saved file
  // shown in Explorer
  makeFolder: (srcPath, name, parent) => ipcRenderer.invoke('export:folder', srcPath, name, parent),
  saveImage: (srcPath, dir, name, bytes) => ipcRenderer.invoke('export:image', srcPath, dir, name, bytes),
  showInFolder: (p) => ipcRenderer.invoke('export:show', p),
  // 转换: Windows' save window for a PDF made from pictures (the path picked, or null), writing the PDF there
  // ({ path, name } or { error }), and Windows' folder window for pictures (the folder picked, or null)
  choosePdfPath: (suggested) => ipcRenderer.invoke('convert:pdf-path', suggested),
  writePdf: (file, bytes) => ipcRenderer.invoke('convert:write-pdf', file, bytes),
  chooseFolder: (start) => ipcRenderer.invoke('convert:folder', start),
  // 查看: a document tab dragged out opens in a window of its own ({ path, name, password, page, at, grab, bytes? }):
  // { ok }, or { needBytes } when the program may not read the file itself and wants its bytes
  newWindow: (o) => ipcRenderer.invoke('win:new', o),
  // A tab has started being dragged: the window it may go to is made ahead, hidden, so it shows at once
  prepareWindow: () => ipcRenderer.send('win:prepare'),
  // A tab dragged onto another window's tab bar goes into that window (see tab:drag in main.js). otherWindows: { others:
  // how many it could go to, maximized: this window }; tabDrag({ x, y, name, lone, grab? }): the mouse on the screen (lone:
  // the window's only document; grab: the window follows it); tabDragEnd
  // ({ cancel, keepHidden }): the id of the window it goes to, or 0; moveDoc({ to, path, name, password, page, bytes? }):
  // as newWindow; showSelf: a window gone see-through shows again
  otherWindows: () => ipcRenderer.invoke('tab:others'),
  tabDrag: (o) => ipcRenderer.send('tab:drag', o),
  tabDragEnd: (o) => ipcRenderer.invoke('tab:drag-end', o),
  moveDoc: (o) => ipcRenderer.invoke('tab:move-doc', o),
  showSelf: () => ipcRenderer.send('win:opaque'),
  // The window under a tab dragged from another: asked how far down its drop strip goes, then told to show the tab
  // will go in (h: { name }, or null)
  onTabEdgeAsk: (callback) => ipcRenderer.on('tab:edge-ask', () => callback()),
  tabEdge: (y) => ipcRenderer.send('tab:edge', y),
  onTabHover: (callback) => ipcRenderer.on('tab:hover', (_event, h) => callback(h)),
  getSettings: () => ipcRenderer.invoke('settings:get'),
  // AI 识别: its settings (the key never comes back: hasKey only), saving them ({ provider, model, baseUrl, apiKey,
  // clearKey }), reading a picture (PNG bytes; model optional) and a connection test: { text } or { error }
  aiGet: () => ipcRenderer.invoke('ai:get'),
  aiSet: (v) => ipcRenderer.invoke('ai:set', v),
  aiRead: (png, model) => ipcRenderer.invoke('ai:read', png, model),
  aiTest: () => ipcRenderer.invoke('ai:test'),
  setResident: (on) => ipcRenderer.invoke('settings:set-resident', on),
  setLang: (lang) => ipcRenderer.invoke('settings:set-lang', lang),
  perf: (label) => ipcRenderer.send('perf', label),
  // 批注 not saved yet: closing the window asks the page first (onCloseRequest), which answers closeAnyway() to close
  setUnsaved: (on) => ipcRenderer.send('app:unsaved', !!on),
  onCloseRequest: (callback) => ipcRenderer.on('close-request', () => callback()),
  closeAnyway: () => ipcRenderer.send('app:close-anyway'),
  // { state: 'available'|'downloading'|'installing'|'error', version, notes?, percent?, message? }
  onUpdate: (callback) => ipcRenderer.on('update', (_event, u) => callback(u)),
  installUpdate: () => ipcRenderer.invoke('update:install'),
  // Text recognition add-on: { state: 'downloading', percent } or { state: 'error', message } while installing
  onOcr: (callback) => ipcRenderer.on('ocr', (_event, m) => callback(m)),
  installOcr: () => ipcRenderer.invoke('ocr:install'),
  removeOcr: () => ipcRenderer.invoke('ocr:remove'),
});
