# 叠页 Dieye · PDF 与 Word 分段缩印

[English](README.en.md) · **[下载 Windows x64 便携版](https://github.com/Tpare123/Dieye/releases/latest)** · [虚构样例 PDF](docs/weather.pdf) · [个人网站](https://tpare123.github.io/) · [反馈问题](https://github.com/Tpare123/Dieye/issues)

<img src="assets/dieye.png" width="48" alt="叠页"> ![Windows x64](https://img.shields.io/badge/Windows-x64-1464ce) ![v1.0.0](https://img.shields.io/badge/version-1.0.0-1464ce) ![AGPL](https://img.shields.io/badge/license-AGPL--3.0--or--later-128275)

**想把讲义四合一打印，又怕其中一张表格缩小后看不清？** 用叠页给同一份 PDF、DOCX 或 DOC 的不同页码设置不同的每面页数。预览后直接打印，或生成一份排好版的 PDF 交给打印店，对方无需再设拼版参数。

免费开源，中文界面，文档可离线处理。Windows 便携包内置排版引擎，不用安装 Office 或 Python。

## 12 页讲义，怎样排成 4 面还让第 9 页单独打印？

下图来自 **v1.0.0 实际导出**。蓝色是图解，绿色是查数用的表格，紫色是练习。

![第 1 面放原页 1–4，第 2 面放 5–8，第 3 面只放第 9 页表格，第 4 面放 10–12](docs/page-map.png)

**[打开 12 页原件](docs/weather.pdf) · [打开 4 面成品](docs/weather-4-sides.pdf)**　两份都是虚构气象数据，可直接下载试排。

| 同一份文件 | 打印面数 | 第 9 页表格 |
|---|---:|---|
| 原件每面 1 页 | 12 | 独占一面 |
| 全文每面 2 页 | 6 | 与另一页平分 |
| 全文每面 4 页 | 3 | 只占四个位置之一 |
| **分段混排** | **4** | **独占一面，练习仍按原顺序紧跟在后** |

在这份样例里，比统一四合一多用 1 面，查表时就不用读缩到四分之一版面的数字。比统一二合一少用 2 面。这里按纸的一侧计一面，4 面连续双面打印通常用 2 张纸。实际价格由打印店决定。

### 复现步骤

1. 解压整个 ZIP，打开 **叠页.exe**。拖入 [weather.pdf](docs/weather.pdf)，在「每面打印几页」选 **4 页**。
2. 在「单独打印的原页」填 **9**。展开「分段设置」→「添加区间」，填 **10 到 12，每面 3 页**。未指定的第 1–8 页自动沿用全局设置。
3. 要与样例一致，使用自动方向、7 mm 页边距和 2 mm 页面间隔。关闭「裁掉纸张四周的空白」「缩短页面内部的大段留白」和「缩小文字，重新分行」。
4. 切换「原件」检查小字，导出 PDF。打开成品的第 3 面，应只看到绿色表格。要单独补打这张表，在叠页打印窗口选**第 3 面**。设置分段用原页码，选择打印范围用成品面号。

> **交给打印店时说**　这份 PDF 已经拼好版，请按 A4、每面 1 页打印。单双面另选。再选四合一会把内容缩小第二次。

## 什么情况下值得用叠页？

| 你需要完成的事 | 推荐做法 |
|---|---|
| 全文都按同样比例缩印一次 | 如果打印对话框已有「每张纸打印多页」，直接用它最省事。 |
| 手动旋转、重排、合并 PDF 页面 | [PDF Arranger](https://github.com/pdfarranger/pdfarranger) 提供可视化页面编辑。 |
| 在脚本里批量处理固定网格的 PDF | 可考虑 [pdfcpu 的 N-up](https://github.com/pdfcpu/pdfcpu/blob/master/pkg/api/nup.go)。 |
| 一份资料里有密集的表格、稀疏的幻灯片和正文，最后还要异地打印 | 用叠页按原页码分配密度，原件和效果来回看，导出一个按阅读顺序排好的文件。 |
| 只有 Word，电脑没装 Office，目录还有自动页码和链接 | 直接导入 Word，在本机生成原版预览。先尝试保留分行的缩印，在支持的文档上还可尝试重排并核对页码、链接。 |

![叠页中文界面，左侧文件列表，中间为原件和省页预览，右侧为排版与输出设置](docs/preview.png)

## 不确定每面放几页？先看字，再看面数

- **长文档**　点「智能排页」，程序综合全篇的字号、方向、边距、间隔和面数给出可修改的建议。它会保留指定区间和单独打印页，并关闭重新分行。看不清时可改成每面 1、2、4、6、9 页或自定义 1–99 页。手动指定不会保证小字可读。
- **讲义白边大**　先裁四周空白，同一个格子里内容能放得更大。若段落之间仍有大片空白，再尝试缩短内部留白。两项都保留原分行。
- **纯文字页太多**　「缩小文字，重新分行」可配合行距、分栏调整正文，实际分页可能变化。为保护原页码对应关系，启用分段或单独打印页时无法重排。需要精确引用原页时用整页拼版。
- **多份资料**　批量导出会把相同规则应用到每份原件。各份页数不同时，先检查区间。默认另存到各自源文件夹，也可以统一指定输出目录。

## 校验了什么？什么时候还需要自己核对？

预览里的「预计」是排版估算。导出或打印前，程序按处理方式检查原件和预览的哈希、正文顺序、图片、页面映射等。支持的带自动页码或超链接的 Word 转 PDF 会在副本上逐页核对，重排未通过时可回退到通过检查的原页拼版。无法安全处理的文件可能被拦截。

文字校验会忽略换行等排版空白，图像回读允许渲染差异。**请复核公式、上下标、页眉页脚、链接和扫描文字**。密码、修订、批注或不支持的复杂域可能需要先在原应用确认打印范围并另存 PDF。保留源文件用于编辑和归档。

[分段算法](src/planning.py) · [Word 域处理](src/word_fields.py) · [打印前校验](src/preflight.py) · [安全测试](tests/test_safety.py)

## 常见问题

**PDF 多页合一、Word 缩印和减小文件体积有什么区别？**

拼版减少打印面数，文件字节数可能增加。只需 Word 转 PDF 或 PDF 转 Word 时，选「仅转换格式」。图片压缩默认关闭，需要时再启用。

**需要可搜索文字或可编辑 Word，应该怎么选？**

原件有文本层时优先「导出 PDF」，经 Windows 虚拟打印机生成的结果会图像化。保真 Word 用整页图像保留打印外观，不能逐字编辑。可编辑模式可能重新分页，扫描件 OCR 可能误识别，保存前请对照原件。

**资料会传到网上吗？**

排版、转换和 OCR 在本机完成。缓存优先放在程序旁的 cache 目录，不可写时可选其他位置。校验报告可能含本地路径，请只分享要打印的成品。手动检查更新会访问 GitHub，不发送文档、路径或打印记录。外部链接由浏览器打开。

**适合哪些电脑？怎样升级？**

Windows x64，已在 Windows 11 测试。Windows 10、ARM、纯净系统和不同实体打印机尚未全面验证。便携包约 532 MiB，含 LibreOffice 等运行组件，未签名。下载 Releases 下的 Windows x64 ZIP，使用 PowerShell 的 `Get-FileHash` 与 `SHA256SUMS.txt` 核对。关闭旧版，将新版解压到新的可写目录，验证后再清理旧版。点右上角章鱼猫手动检查更新。

## 开发与反馈

[使用手册](使用说明.md) · [从源码构建](docs/build.md) · [更新日志](CHANGELOG.md) · [第三方声明](licenses/NOTICE.md) · [AGPL-3.0-or-later](LICENSE)

制作与维护由 [Tpare123](https://github.com/Tpare123) 负责，使用 OpenAI Codex 辅助开发。感谢 PySide6、PyMuPDF、LibreOffice 和 RapidOCR。

如果它帮你省下了打印费，欢迎点个 Star。遇到排版问题，请在 [Issues](https://github.com/Tpare123/Dieye/issues) 写下原页数、区间、预期和实际面数，附虚构样例。请勿上传私人文件或完整校验报告。欢迎提交 Pull Request。

**English** · Dieye is an offline Windows app for PDF and Word (DOCX/DOC) N-up printing. Choose different pages per sheet by page range, give tables their own side, then export one print-ready PDF. [English guide and sample files](README.en.md).
