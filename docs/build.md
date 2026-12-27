# 从源码构建 / Build from source

Windows x64 · Python 3.12 · PowerShell

从 [LibreOffice](https://www.libreoffice.org/download/download-libreoffice/) 安装 Windows x64 版，复制完整程序目录到 runtime/libreoffice，确保 program/soffice.com 存在。本版使用 26.2.6.3。也可从已核实的对应便携包中取得 runtime 子目录。依赖版本见 requirements.txt。仅从干净工作区构建。

Install LibreOffice x64 and copy its installation folder to runtime/libreoffice, including program/soffice.com, or use the runtime folder from the verified corresponding ZIP. This release uses 26.2.6.3. Use a fresh checkout with a new output directory.

    py -3.12 -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    .venv\Scripts\python -B -m unittest discover -s tests
    .venv\Scripts\python -B tools/build.py dist

保留完整 dist/叠页 目录，使用虚构样本验收。不要上传使用过的目录。 / Keep the whole dist/叠页 directory. Test a copy with synthetic inputs. Never redistribute a used installation.
