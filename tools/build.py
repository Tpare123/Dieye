import sys,subprocess,shutil,json,os
from pathlib import Path
import importlib.metadata as metadata
root=Path(__file__).resolve().parents[1]
import re
ver=re.search(r'^VERSION = "(\d+\.\d+\.\d+)"',(root/'src/about.py').read_text('utf8'),re.M)[1]
parts=tuple(map(int,ver.split('.')))+(0,)
build_env=os.environ.copy()
# Qt uses the Windows ICU ABI. Broad developer PATHs can introduce incompatible
# ICU DLLs from Poppler/LibreOffice; only Python and Windows are build search roots.
build_env['PATH']=os.pathsep.join([str(Path(sys.executable).parent),str(Path(os.environ['SystemRoot'])/'System32'),os.environ['SystemRoot']])
build_env.pop('PYTHONPATH',None)
stage=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else root/'发行版'
if (stage/'叠页').exists():raise SystemExit('请指定空的打包目录，避免覆盖现有程序。')
stage.mkdir(parents=True,exist_ok=True)
resource=stage/'version.txt'
resource.write_text(f'''VSVersionInfo(ffi=FixedFileInfo(filevers={parts},prodvers={parts},mask=63,flags=0,OS=262148,fileType=1,subtype=0,date=(0,0)),kids=[StringFileInfo([StringTable('040904B0',[StringStruct('CompanyName','Tpare123'),StringStruct('ProductName','Dieye'),StringStruct('FileDescription','叠页 · Dieye'),StringStruct('ProductVersion','{ver}'),StringStruct('FileVersion','{ver}')])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])''',encoding='utf8')
subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--windowed','--onedir',
    '--clean','--version-file',str(resource),
    '--name','叠页','--icon',str(root/'assets/dieye.ico'),
    '--distpath',str(stage),'--workpath',str(stage/'work'),
    '--specpath',str(stage/'work'),'--paths',str(root/'src'),
    '--collect-all','pymupdf','--collect-binaries','onnxruntime','--hidden-import','onnxruntime.capi._pybind_state','--exclude-module','torch','--exclude-module','matplotlib','--exclude-module','scipy',str(root/'src/app.py')],cwd=root,env=build_env,check=True)
target=stage/'叠页'
for name in ('runtime','assets','src','tests','tools'):
    shutil.copytree(root/name,target/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','.filee-component','.codex-backups','Dieye-preview-*','*.pdb','*.pyc','*.log','*.lnk','*.report.json','last-render.bin','验收记录.json'))
shutil.copy2(root/'目录说明.txt',target/'目录说明.txt')
shutil.copy2(root/'使用说明.md',target/'使用说明.md')
licenses=target/'LICENSES';licenses.mkdir(exist_ok=True)
shutil.copy2(root/'LICENSE',licenses/'Dieye-AGPL.txt')
shutil.copy2(root/'licenses/NOTICE.md',licenses/'NOTICE.md')
shutil.copy2(Path(sys.base_prefix)/'LICENSE.txt',licenses/'Python.txt')
shutil.copy2(root/'requirements.txt',licenses/'requirements.txt')
versions={}
for package in ('PySide6','shiboken6','PyMuPDF','Pillow','PyInstaller','numpy','onnxruntime','pywin32'):
    dist=metadata.distribution(package);versions[package]=dist.version
    for file in dist.files or []:
        if 'license' in str(file).lower() or 'copying' in str(file).lower() or 'thirdpartynotices' in str(file).lower():
            original=dist.locate_file(file)
            if original.is_file():
                output=licenses/package/str(file);output.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(original,output)
(target/'组件版本.json').write_text(json.dumps(versions,indent=2),encoding='utf-8')
(licenses/'来源说明.txt').write_text('叠页程序源代码与图标随附。\nRapidAI/RapidOCR 中文 PP-OCRv4 识别模型，Apache 2.0，见 assets/ocr/LICENSE，来自 rapidocr-onnxruntime 1.4.4，https://github.com/RapidAI/RapidOCR/blob/main/python/MODEL_LICENSES.md 。\nONNX Runtime (MIT) https://github.com/microsoft/onnxruntime ，NumPy https://numpy.org/ ，许可证随附。\nLibreOffice：The Document Foundation，来自本机已安装的独立运行引擎，完整许可证位于 runtime/libreoffice/LICENSE.html、license.txt、NOTICE。源码：https://www.libreoffice.org/download/download-libreoffice/\nPyMuPDF / MuPDF：https://github.com/pymupdf/PyMuPDF ，AGPL；对应组件许可证随附。\nPySide6 / Qt：https://www.qt.io/qt-for-python ，组件许可证随附。\nPillow：https://python-pillow.org/ ，组件许可证随附。\nPython：https://www.python.org/ ，运行库许可随 PyInstaller 打包。\n叠页新增应用代码以 GNU AGPL v3 或更新版本提供，允许查看、修改、再分发；无需购买许可即可本地使用。\n',encoding='utf-8')
# A fresh stage only. Never distribute the running application's directory.
allowed={'叠页.exe','_internal','src','tests','tools','runtime','assets','LICENSES','组件版本.json','使用说明.md','目录说明.txt'}
if {p.name for p in target.iterdir()} != allowed:
    raise SystemExit('发行目录不干净或组件缺失，请在空目录重新构建')
for path in ('_internal/PySide6/plugins/platforms/qwindows.dll','runtime/libreoffice/program/soffice.com',
             'assets/ocr/ch_PP-OCRv4_rec_infer.onnx','_internal/PySide6/MSVCP140_1.dll'):
    if not (target/path).is_file():raise SystemExit('缺少运行组件 '+path)
print(str(target/'叠页.exe'))
