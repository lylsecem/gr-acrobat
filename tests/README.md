# 测试

所有测试都驱动**真实的程序**（Electron 窗口，通过调试端口用 Playwright 操作），不是模拟。

## 端到端测试（Windows、Linux、macOS 都能跑）

```
npm ci
pip install -r tests/requirements.txt
npm test                         # = python3 tests/run.py
python3 tests/run.py split       # 只跑文件名含 split 的
python3 tests/run.py --skip ocr  # 跳过文字识别（第一次要从 jsDelivr 下载约 17 MB 组件，存在 tests/.cache/）
```

测试文件由 `tests/make_fixtures.py` 生成到 `tests/.fixtures/`（它只会清空这个文件夹），测试过程中的文件、截图在
`tests/.out/`（都不进 git）。生成测试文件要用中文、泰文字体：Windows 自带；Linux 上装
`fonts-wqy-zenhei fonts-noto-cjk fonts-thai-tlwg`，另外需要 `xvfb`（没有显示器时自动开一个）。

| 文件 | 内容 |
|---|---|
| `e2e/test_viewer.py` | 鼠标滚轮 / 触控板翻页、↑↓ 键、Ctrl+滚轮和双指缩放、页面边缘的处理；没有嵌入字体的中文（宋体等，靠 Adobe 字符表）能显示 |
| `e2e/test_tabs_images.py` | 同时打开多个文档（标签页）：再打开不关旧的、同一文件不重复、切换记住页码缩放、×/中键/Ctrl+W/右键菜单关闭、Ctrl+Tab；直接打开图片；「导出为图片」直接存成图片文件（不覆盖、只写在原文档旁边）；图片加入合并拆分 |
| `e2e/test_resident.py` | 开机后台预加载：关闭窗口后程序在后台、忘记打开的文档和合并拆分里的内容，下一次右键合并只有这次的文件（只在 Windows 上，用 WM_CLOSE 关窗口） |
| `e2e/test_ai.py` | AI 识别（用 `tools/ai_stand_in.py` 代替 AI 服务，不需要密钥、不花钱）：设置窗口、测试按钮、密钥加密保存不再显示、框选结果窗口里选本机或某个模型（换了重新识别并记住）、只发送框住的图片、Claude 请求的模型 / effort / fallbacks、兼容 OpenAI 的服务、错误的密钥、清除密钥 |
| `e2e/test_rotate.py` | 查看时向左 / 向右旋转只转那一页（工具栏转正在看的页，缩略图右键转那一页），缩略图和可选的文字跟着转，自动存进 PDF（连点只存一次、马上关闭也会存），打印按各页的方向；删除第 n 页先问、只删那一页、其余页和未存的旋转都保留；图片也自动存（JPG 只改方向标记、图像数据一字不变，PNG / BMP 按转好的像素重写）；有密码的 PDF 和 GIF 只在屏幕上转，图片不能删页 |
| `e2e/test_annotate.py` | 查看里的批注：在左栏，点开选好工具、鼠标是铅笔，切到别的功能就收起；▾ 里彩虹七色、大小、透明度；五种工具做的批注先画在页面上，按「保存」才写成带外观的标准 PDF 批注；旋转照旧自动保存且不带上批注；点开批注查看和修改；右键删除（已保存的和没保存的）；Ctrl+Z 一步步撤销（含已保存的），一直退回到打开时的原文件；关闭标签、关闭窗口（Windows）、打印前会问；有密码的 PDF 不能加，图片没有批注按钮 |
| `e2e/test_split_all.py` | 合并拆分的「一键拆分」：先问拆成 PDF 还是图片、取消不写文件、在原文档旁新建同名文件夹（已有时加「 (2)」）、每页一个文件、按合并拆分里的顺序和旋转、删掉的页不拆、选中页面时只拆那个文档、原文件不变 |
| `e2e/test_recover.py` | 程序的页面意外退出后自己重新载入，之后双击打开的文件照样能打开（3.2.3 之前只弹出空窗口） |
| `e2e/test_box_split.py` | 合并拆分的大图里框选后「拆分到新页面」：框住的成为下一页、原页面留下其余部分、框在中间时盖白、Esc、导出的裁剪框、拆分成文件存在原文档旁边、撤销 |
| `e2e/test_select_text.py` | 查看时选中复制文字：拖过一行选中、右键「复制」和 Ctrl+C、Ctrl+A 只选页面文字、放大后文字仍在原处、空白处仍能拖动页面；扫描件提示不能选；图片和文字识别没有文字层 |
| `e2e/test_print_all.py` | 右键「合并打印」：多个 PDF 按文件名顺序进入打印（不论传来的顺序）、不开标签页、有密码的先问密码、打不开的跳过并说明 |
| `e2e/test_convert.py` | 转换：图片转 PDF（马上弹出保存窗口、按文件名顺序、页面大小、取消、坏图片、生成后打开）；PDF 转图片（选择窗口：格式、清晰度、页码、保存位置；多页进新文件夹、一页直接存；有密码的 PDF）；两个框和资源管理器右键菜单两种入口。保存窗口和文件夹窗口由 `GR_TEST_DIALOGS` 回答 |
| `e2e/test_password_hand_tool.py` | 有密码的 PDF：输错重输、取消、中文/泰文密码、只限打印的 PDF、导出与合并走无密码副本、大文件分块读取只问一次；放大后左键拖动 |
| `e2e/test_merge_split.py` | 合并拆分：拖到文档栏拆分、`原名_N.pdf` 取第一个空号、删除/保留原文档页面（打开着的标签跟着更新）、旋转保留、有密码的原文档、第二次启动加入文件、撤销、合并下载 |
| `e2e/test_language.py` | 中文 / English / ไทย：英文、泰文下每个界面、弹窗、菜单都没有中文残留；选择被记住；主进程消息跟随 |
| `e2e/test_print_pdf.py` | 打印窗口：打印机列表、预览（张数、翻页）；打印出来的是真正的文字、没有整页图片；页码范围、仅奇数页、逆序；每张都是纸的大小；横向页面自动转过来铺满（或「纵向」时缩小放上）；适合打印边距 / 实际大小 / 自定义比例的位置；A3 缩到 A4；一张两页、小册子的页序；一张多页时批注也打出来；图片；有密码的 PDF；交给打印机的份数、灰度、双面（小册子短边翻转）。打印机由 `GR_TEST_DIALOGS` 的 `print` 代替（打印结果存成 PDF，要交给打印机的设置存在旁边的 .json） |
| `e2e/test_top_bar_print.py` | 右上角打印按钮、Ctrl+O、打印窗口（到系统打印窗口为止）；深浅两种主题截图 |
| `e2e/test_update.py` | 自动更新：本地服务器代替 GitHub，提示、校验不对的下载、找不到的下载、同版本 / 旧版本不提示 |
| `e2e/test_ocr.py` | 框选识别文字（没装时提示安装、框住一行中文和英文、改过再复制、Esc 退出）；文字识别：首次提示、从本地镜像安装（逐个校验，坏文件不装）、生成可搜索 PDF / 文字、泰文、旋转和偏移的页面、有密码的 PDF、移除 |

有密码的 PDF 导出时要用 `GRAcrobatUnlock.exe`。Windows 上测试直接用 `build/thumbs/x64` 里真正的 exe；
Linux 上有 Wine 时用 Wine 运行它，否则用 `tools/unlock_stand_in.py`（pikepdf）做同样的事、返回同样的退出码。

更新测试在 Windows 上不会走到「安装」这一步（那会真的请求管理员权限运行下载的文件），这一步只在 Linux 上测
（程序会回答「只能在 Windows 上安装」）。

## Windows 组件（在 Windows 上）

```
python tests/windows/test_components.py
```

按资源管理器的方式调用 `GRAcrobatThumbs.dll`（`windows/thumbs.py`，64 位；多线程同时要缩略图），按程序的方式运行
`GRAcrobatUnlock.exe`（64 位和 32 位，各种密码和出错情况）。32 位的缩略图组件要 32 位的调用者：PATH 里有
`i686-w64-mingw32-gcc` 时自动编译 `windows/thumbtest.c` 来测，否则跳过。

安装包（`npm run dist` 生成）没有自动测试：它会改写这台电脑的注册表和已安装的 GR Acrobat。要测就在虚拟机或
Windows 沙盒里安装，检查：右键菜单、「打开方式」里的 PDF 和图片、默认应用里能选 GR Acrobat、缩略图、覆盖安装、卸载。
