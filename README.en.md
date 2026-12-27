# Dieye · 叠页

[简体中文](README.md) · [Download for Windows](https://github.com/Tpare123/Dieye/releases/latest) · [Issues](https://github.com/Tpare123/Dieye/issues) · [Website](https://tpare123.github.io/en/)

<img src="assets/dieye.png" width="64" alt="Dieye">

![Windows x64](https://img.shields.io/badge/Windows-x64-1464ce) ![Version](https://img.shields.io/badge/version-1.0.0-1464ce) ![License](https://img.shields.io/badge/license-AGPL--3.0--or--later-128275)

Print several PDF or Word pages on one side of paper. Compare the original and the layout before printing or exporting a separate file.

![Print preview and layout options with synthetic sample pages](docs/preview.png)

## Quick start

1. Download **Dieye-v1.0.0-Windows-x64.zip** from Releases. Extract the complete archive into a writable folder and open 叠页.exe. No Office, Python or administrator account required. The interface is in Simplified Chinese.
2. Drop a PDF, DOCX or DOC file. Start with two pages per side, trim margins and give illustrations their own range settings. Adjust automatic suggestions manually.
3. Review the original and final print preview. Leave the printer driver at one page per side. Alternatively export PDF or Word next to the source or to another folder.
4. For conversion only, choose 仅转换格式. Image compression is off by default. Editable Word output may involve OCR. Check it manually or use fidelity mode.

## Privacy and limits

Processing is local. Dieye keeps the original and checks content before export and printing. Estimates can change after reflow. Checks cannot guarantee OCR accuracy. Keep reports and cache private as they may contain paths or content. Cache defaults to the app folder with a selectable fallback. A manual update check contacts GitHub for stable releases without sending documents, file paths or print records. Links open in your browser. Document tools work offline.

Tested on Windows 11 x64. Windows 10, ARM, unusual fonts and printer drivers have limited coverage. The package is unsigned. Compare Get-FileHash with SHA256SUMS.txt, close the old app and extract into a new directory. Keep the old version for rollback. Open the GitHub icon at the top right to check for updates.

## Contributing

See [build instructions](docs/build.md), [changes](CHANGELOG.md), [credits](licenses/NOTICE.md) and [AGPL-3.0-or-later](LICENSE). Created and maintained by Tpare123 with assistance from OpenAI Codex. Thanks to PySide6, PyMuPDF, LibreOffice and RapidOCR.

[Stars](https://github.com/Tpare123/Dieye), [issues](https://github.com/Tpare123/Dieye/issues) and pull requests welcome. Use synthetic reproductions and remove private information.
