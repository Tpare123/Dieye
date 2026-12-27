# 叠页 Dieye

[English](README.en.md) · [下载 Windows 便携版](https://github.com/Tpare123/Dieye/releases/latest) · [反馈问题](https://github.com/Tpare123/Dieye/issues) · [个人网站](https://tpare123.github.io/)

<img src="assets/dieye.png" width="64" alt="Dieye">

![Windows x64](https://img.shields.io/badge/Windows-x64-1464ce) ![Version](https://img.shields.io/badge/version-1.0.0-1464ce) ![License](https://img.shields.io/badge/license-AGPL--3.0--or--later-128275)

在打印店按面付费时，把多页 PDF 或 Word 资料排到同一面纸上，先对照原件，再打印或另存。

![叠页预览与排版设置，演示数据为虚构内容](docs/preview.png)

## 第一次使用

1. 在 Releases 下载 **Dieye-v1.0.0-Windows-x64.zip**。请下载成品，不要选 Source code。完整解压到可写目录，运行叠页.exe。无需安装 Office、Python 或管理员权限。
2. 拖入 PDF、DOCX 或 DOC。例如打印讲义，先选每面 2 页，检查字号，按需去白边。可在指定范围内让图表页单独打印。智能排页的结果也能手动修改。
3. 切换“原件”核对内容。打印前查看最终版面，打印机驱动中每面保持 1 页，避免再次缩小。也可导出 PDF 或 Word，默认保存在原文件旁。
4. 只需转换格式时选“仅转换格式”。图片压缩默认关闭。PDF 转可编辑 Word 涉及文字识别，可能出错，重要内容请使用保真模式并人工复核。

## 隐私与限制

文件在本机处理。保留原件，导出与打印执行完整性检查。预览估算可能与最终重排不同，校验不能保证 OCR 无误。报告可能含文件路径，缓存与报告请勿分享。程序优先使用安装目录下的 cache，写入失败时可选其他目录。只有手动检查更新才查询 GitHub 正式版接口，外部链接在浏览器中打开。不会向更新接口提交文档、路径或打印记录。

本版面向 Windows x64，已在 Windows 11 测试。Windows 10、ARM、特殊字体与不同打印机驱动尚未全面验证。未做代码签名。升级前关闭旧版，解压到新目录，验证后再移除旧版。可用 PowerShell 的 Get-FileHash 核对 SHA256SUMS.txt。点击右上角章鱼猫查看版本与更新。若 GitHub 访问失败仍可离线排版。

## 开发与贡献

参见[构建说明](docs/build.md)、[更新记录](CHANGELOG.md)与[第三方许可](licenses/NOTICE.md)。应用代码采用 [AGPL-3.0-or-later](LICENSE)。制作与维护由 Tpare123 负责，使用 OpenAI Codex 辅助开发。感谢 PySide6、PyMuPDF、LibreOffice 和 RapidOCR。

如果叠页帮你节省了纸张，欢迎 [Star](https://github.com/Tpare123/Dieye)。欢迎提供可复现的 [Issue](https://github.com/Tpare123/Dieye/issues) 或 Pull Request。请用虚构文档复现，移除个人信息。
