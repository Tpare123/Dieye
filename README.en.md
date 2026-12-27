# Dieye · Mixed N-up printing for PDF and Word

[简体中文](README.md) · **[Download for Windows x64](https://github.com/Tpare123/Dieye/releases/latest)** · [Synthetic sample PDF](docs/weather.pdf) · [Website](https://tpare123.github.io/en/) · [Report an issue](https://github.com/Tpare123/Dieye/issues)

<img src="assets/dieye.png" width="48" alt="Dieye"> ![Windows x64](https://img.shields.io/badge/Windows-x64-1464ce) ![v1.1.0](https://img.shields.io/badge/version-1.1.0-1464ce) ![AGPL](https://img.shields.io/badge/license-AGPL--3.0--or--later-128275)

**How do you print four slides per sheet but give a dense table a whole side?** Dieye lets you choose different pages per sheet by page range in one PDF, DOCX or DOC file. Compare the preview with the original, then print directly or send one print-ready PDF to a copy shop.

Free and open source. Documents stay local and the app works offline. The portable ZIP includes the layout engine. You don't need Office or Python. The interface is in Simplified Chinese, with the relevant button labels translated below.

## Try it with a 12-page handout

These four sides came from the v1.0.0 export. The blue pages show charts, the green page is a reference table and the purple pages contain exercises.

![Pages 1–4 on side one, 5–8 on side two, page 9 alone on side three and exercises 10–12 on side four](docs/page-map.png)

**[Original 12-page PDF](docs/weather.pdf) · [Finished 4-side PDF](docs/weather-4-sides.pdf)** · Both use fictional weather data.

| Layout | Printed sides | Space for the table on page 9 |
|---|---:|---|
| Original, 1-up | 12 | One side |
| Uniform 2-up | 6 | One of two slots |
| Uniform 4-up | 3 | One of four slots |
| **Mixed 4-up, 1-up and 3-up** | **4** | **Its own side, followed by all three exercises** |

Compared with uniform 4-up, one extra side buys a much larger reference table. Compared with 2-up, you save two sides. Four printed sides normally fit on two physical sheets when printed duplex. Copy shops set their own prices.

### Reproduce the example

1. Extract the entire ZIP and open **叠页.exe**. Drop in [weather.pdf](docs/weather.pdf). Under 每面打印几页 (pages per side), choose **4 页**.
2. Enter **9** in 单独打印的原页 (pages to print alone). Open 分段设置 (ranges) → 添加区间 (add range). Set the first page to **10**, the last to **12** and the count to **3**. Pages 1–8 inherit the global 4-up setting.
3. Use automatic orientation, 7 mm margins and 2 mm gaps. Turn off outer trimming, internal whitespace reduction and text reflow.
4. Click 原件 to check the original, then 导出 PDF to export. Open side 3 in the result. It should show only the green table. To reprint that table, select **side 3** in the print dialog. Layout rules refer to source pages, while the print range refers to output sides.

> **At the copy shop** ask for A4, one PDF page per side, and choose single-sided or duplex printing separately. Applying 4-up again will shrink the handout a second time.

## When should I choose Dieye?

| Task | Suggested approach |
|---|---|
| Use the same density once throughout a file | The printer's built-in pages-per-sheet setting may be enough. |
| Rotate, rearrange and merge PDF pages visually | Try [PDF Arranger](https://github.com/pdfarranger/pdfarranger). |
| Automate a fixed PDF grid in a script | Consider [pdfcpu N-up](https://github.com/pdfcpu/pdfcpu/blob/master/pkg/api/nup.go). |
| Mix dense tables, slides and text for printing elsewhere | Use Dieye to assign densities by source page, inspect the result and save a single PDF in reading order. |
| Prepare a Word file with page numbers or links without Office | Drop the file into Dieye, review the rendered original and start with whole-page placement. Supported files can also use checked reflow for PDF output. |

![Dieye showing the file list, original and layout preview tabs, and layout controls](docs/preview.png)

## Choosing a readable layout

- **Long documents** · 智能排页 suggests a reading size, page density, orientation, margins and gaps based on the document. It preserves explicit ranges and single pages and turns off text reflow. Adjust the result with 1, 2, 4, 6, 9 or a custom 1–99 pages per side. Manual choices can make print too small.
- **Wide borders** · Trim the outside first to enlarge the contents of each slot. Close large internal gaps if needed. Both options retain line breaks.
- **Dense prose** · 缩小文字，重新分行 enables text reflow. Adjust line spacing and columns where supported. Reflow can change pagination, so it is disabled with explicit page ranges or single-page exceptions.
- **Batch export** · The same rules apply to each input. Check the ranges when lengths differ. Save new files next to their sources or select a common output folder.

## What does Dieye check?

The initial preview is an estimate. Before export or printing, applicable checks cover input and preview hashes, text order, images and page mapping. For supported Word files with automatic page numbers or links, Dieye checks the reflowed copy page by page. It can fall back to checked whole-page placement or stop if it cannot produce a safe result.

Text checks ignore layout whitespace. Image comparisons tolerate rendering differences. **Review formulas, subscripts, headers, links and OCR text yourself.** Passwords, tracked changes, annotations and complex fields can block processing. Confirm the print scope in the original application and export a PDF first if necessary. Keep the source for editing and archiving.

[Range planning](src/planning.py) · [Word fields](src/word_fields.py) · [Print checks](src/preflight.py) · [Safety tests](tests/test_safety.py)

## FAQ

**Will fewer pages mean a smaller file?**

N-up printing reduces printed sides. File size may increase. For Word to PDF or PDF to Word without imposition, choose 仅转换格式. Image compression is optional and off by default.

**What if I need searchable text or an editable Word file?**

For a source with a text layer, prefer direct PDF export. Windows virtual printing rasterizes the result. Fidelity-mode Word uses page images. Editable Word can repaginate, and OCR can misread scanned text. Compare with the source before saving.

**Does Dieye upload my documents?**

Layout, conversion and OCR run locally. Open 存储位置与缓存 to view or change storage. Export preferences persist immediately. Cache changes apply on restart and leave old files in place. Settings and cache prefer the app directory on a writable data drive, then another fixed data drive. See the [folder guide](目录说明.txt). Starting with source version 1.1.1, matching PDF layouts reuse background checks. Review the report in the app without a JSON sidecar. After export, Dieye selects the files in Explorer, reusing an open folder when available. Manual update checks contact GitHub without sending documents, paths or print history. Links open in the browser.

**What is supported and how do I upgrade?**

Windows x64, tested on Windows 11. Windows 10, ARM, clean installations and physical printer drivers have limited coverage. The unsigned portable ZIP is about 532 MiB and includes LibreOffice. Compare PowerShell `Get-FileHash` with `SHA256SUMS.txt`. Close the old version, extract into a new writable folder and keep the old one until verified. On the same PC and account, copy the 配置 folder to retain settings and check the paths. Use the GitHub icon at the top right to check for updates.

## Development and feedback

[Chinese manual](使用说明.md) · [Build instructions](docs/build.md) · [Changes](CHANGELOG.md) · [Third-party notices](licenses/NOTICE.md) · [AGPL-3.0-or-later](LICENSE)

Created and maintained by [Tpare123](https://github.com/Tpare123) with assistance from OpenAI Codex. Thanks to PySide6, PyMuPDF, LibreOffice and RapidOCR.

If Dieye saved you a trip to the copy shop, a Star is welcome. For [issues](https://github.com/Tpare123/Dieye/issues), include the page count, ranges, expected and actual results, and a synthetic example. Please keep private documents and full reports out of public posts. Pull requests welcome.
